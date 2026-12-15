import type { WorkflowPayload } from '../../shared/types/workflow-files'
import { copyFile, link, mkdir, stat } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { resolveRelativeIn } from '../../shared/utils/dev-paths'
import { DEV_FILES_DIRECTORY } from './dev-files'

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

/**
 * Stages a source file into `<workdir>/<relativeDest>` using hardlink when
 * possible (instant, zero extra disk space) with a `copyFile` fallback.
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
  try {
    await link(sourceAbsolutePath, resolved.absolute)
  }
  catch {
    await copyFile(sourceAbsolutePath, resolved.absolute)
  }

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
