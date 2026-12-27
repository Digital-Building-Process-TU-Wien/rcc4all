import type { WorkflowPayload } from '../../shared/types/workflow-files'
import { constants } from 'node:fs'
import { copyFile, mkdir, stat } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { resolveRelativeIn } from '../../shared/utils/dev-paths'
import { DEV_FILES_DIRECTORY } from './dev-files'

const PATH_SEPARATOR_RE = /[/\\]/

export interface WorkflowFileReference {
  /** Plain relative path stored in workflow JSON (`files[].path` or `ids_file`). */
  path: string
  kind: 'model' | 'ids'
  /** Optional SHA-256 hash recorded on `ModelFile.hash`. */
  hash?: string
}

function collectNodeFileRefs(
  nodes: unknown[],
  seen: Set<string>,
  out: WorkflowFileReference[],
): void {
  for (const entry of nodes) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry))
      continue

    const node = entry as Record<string, unknown>

    if (
      node.type === 'ids_checker'
      && node.settings
      && typeof node.settings === 'object'
      && !Array.isArray(node.settings)
    ) {
      const idsFile = (node.settings as Record<string, unknown>).ids_file
      if (typeof idsFile === 'string' && idsFile.trim()) {
        const trimmed = idsFile.trim()
        const key = `ids:${trimmed}`
        if (!seen.has(key)) {
          seen.add(key)
          out.push({ path: trimmed, kind: 'ids' })
        }
      }
    }

    if (
      node.subworkflow
      && typeof node.subworkflow === 'object'
      && !Array.isArray(node.subworkflow)
    ) {
      const subNodes = (node.subworkflow as Record<string, unknown>).nodes
      if (Array.isArray(subNodes))
        collectNodeFileRefs(subNodes, seen, out)
    }
  }
}

export function extractWorkflowFileReferences(workflow: WorkflowPayload): WorkflowFileReference[] {
  const seen = new Set<string>()
  const refs: WorkflowFileReference[] = []

  if (Array.isArray(workflow.files)) {
    for (const entry of workflow.files) {
      if (!entry || typeof entry !== 'object' || Array.isArray(entry))
        continue
      const file = entry as Record<string, unknown>
      const filePath = typeof file.path === 'string' ? file.path.trim() : ''
      if (!filePath)
        continue
      const key = `model:${filePath}`
      if (seen.has(key))
        continue
      seen.add(key)
      refs.push({
        path: filePath,
        kind: 'model',
        hash: typeof file.hash === 'string' && file.hash.trim() ? file.hash.trim() : undefined,
      })
    }
  }

  if (Array.isArray(workflow.nodes)) {
    collectNodeFileRefs(workflow.nodes, seen, refs)
  }

  return refs
}

function normalizeNodeSettings(
  nodes: unknown[],
  workdir: string,
): unknown[] {
  return nodes.map((entry) => {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry))
      return entry

    const node = { ...(entry as Record<string, unknown>) }

    if (node.settings && typeof node.settings === 'object' && !Array.isArray(node.settings)) {
      const settings = { ...(node.settings as Record<string, unknown>) }

      if (node.type === 'ids_checker' && typeof settings.ids_file === 'string' && settings.ids_file.trim()) {
        const resolved = resolveRelativeIn(workdir, settings.ids_file)
        if (!resolved) {
          throw new Error(`Invalid workflow file path: ${settings.ids_file}`)
        }
        settings.ids_file = resolved.relative
      }

      if (typeof settings.output_filename === 'string' && settings.output_filename.trim()) {
        const outputName = settings.output_filename.trim()
        if (
          outputName.includes('\0')
          || PATH_SEPARATOR_RE.test(outputName)
          || outputName === '.'
          || outputName === '..'
        ) {
          throw new Error(`Invalid output filename: ${outputName}`)
        }
        settings.output_filename = outputName
      }

      node.settings = settings
    }

    if (node.subworkflow && typeof node.subworkflow === 'object' && !Array.isArray(node.subworkflow)) {
      const sub = { ...(node.subworkflow as Record<string, unknown>) }
      if (Array.isArray(sub.nodes)) {
        sub.nodes = normalizeNodeSettings(sub.nodes, workdir)
      }
      node.subworkflow = sub
    }

    return node
  })
}

/**
 * Returns a copy of `workflow` with all file references normalized to safe
 * workdir-relative paths and validates that node output filenames stay flat
 * within the workdir.
 */
export function normalizeWorkflowForWorkdir(
  workflow: WorkflowPayload,
  workdir: string,
): WorkflowPayload {
  const normalizedFiles = Array.isArray(workflow.files)
    ? workflow.files.map((entry) => {
        if (!entry || typeof entry !== 'object' || Array.isArray(entry))
          return entry
        const file = { ...(entry as Record<string, unknown>) }
        if (typeof file.path === 'string' && file.path.trim()) {
          const resolved = resolveRelativeIn(workdir, file.path)
          if (!resolved) {
            throw new Error(`Invalid workflow file path: ${file.path}`)
          }
          file.path = resolved.relative
        }
        return file
      })
    : workflow.files

  const normalizedNodes = Array.isArray(workflow.nodes)
    ? normalizeNodeSettings(workflow.nodes, workdir)
    : workflow.nodes

  return {
    ...workflow,
    ...(normalizedFiles !== undefined ? { files: normalizedFiles } : {}),
    ...(normalizedNodes !== undefined ? { nodes: normalizedNodes } : {}),
  }
}

/**
 * Stages a source file into `<workdir>/<relativeDest>` using copy-on-write
 * reflink when supported (falling back to regular copy) so staged workdir files
 * never share a writable inode with immutable CMS storage.
 */
export async function stageFileIntoWorkdir(
  sourceAbsolutePath: string,
  workdir: string,
  relativeDest: string,
): Promise<string> {
  const resolved = resolveRelativeIn(workdir, relativeDest)
  if (!resolved) {
    throw new Error(`Invalid workflow file path: ${relativeDest}`)
  }

  if (resolve(sourceAbsolutePath) === resolve(resolved.absolute)) {
    return resolved.absolute
  }

  await mkdir(dirname(resolved.absolute), { recursive: true })
  await copyFile(sourceAbsolutePath, resolved.absolute, constants.COPYFILE_FICLONE)

  return resolved.absolute
}

export async function stageLocalDevFile(
  ref: WorkflowFileReference,
  workdir: string,
  devFilesDir = DEV_FILES_DIRECTORY,
): Promise<boolean> {
  const resolvedDisk = resolveRelativeIn(devFilesDir, ref.path)
  if (!resolvedDisk) {
    throw new Error(`Invalid local file reference: ${ref.path}`)
  }

  try {
    const info = await stat(resolvedDisk.absolute)
    if (!info.isFile())
      return false
  }
  catch {
    return false
  }

  await stageFileIntoWorkdir(resolvedDisk.absolute, workdir, ref.path)
  return true
}
