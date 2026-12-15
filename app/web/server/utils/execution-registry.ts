import type { H3Event } from 'h3'
import type {
  ExecutionCompletionPayload,
  ExecutionResultSink,
  ExecutionWorkdirContext,
  ExecutionWorkdirStager,
  WorkflowFileReference,
} from '../../shared/contracts/execution-hooks'
import type { WorkflowPayload } from '../../shared/types/workflow-files'
import { copyFile, link, mkdir, stat } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { resolveRelativeIn } from '../../shared/utils/dev-paths'
import { DEV_FILES_DIRECTORY, isLocalFilesEnabled } from './dev-files'

export interface ExecutionRegistryOptions {
  devFilesDir?: string
  localFilesEnabled?: () => boolean
}

export interface PreparedWorkdirResult {
  references: WorkflowFileReference[]
  stagedPaths: string[]
  stagedMetadata: Record<string, Record<string, unknown>>
}

export interface ExecutionRegistry {
  registerWorkdirStager: (stager: ExecutionWorkdirStager) => void
  unregisterWorkdirStager: (id: string) => void
  registerResultSink: (sink: ExecutionResultSink) => void
  unregisterResultSink: (id: string) => void
  prepareWorkdir: (
    workdir: string,
    workflow: WorkflowPayload,
    executionMeta: Record<string, unknown> | undefined,
    event: H3Event,
  ) => Promise<PreparedWorkdirResult>
  notifyComplete: (payload: ExecutionCompletionPayload, event: H3Event) => Promise<void>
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

export function readFileBinding(
  executionMeta: Record<string, unknown> | undefined,
  relativePath: string,
): Record<string, unknown> | null {
  const rawBindings = executionMeta?.fileBindings
  if (!rawBindings || typeof rawBindings !== 'object' || Array.isArray(rawBindings))
    return null
  const binding = (rawBindings as Record<string, unknown>)[relativePath]
  if (!binding || typeof binding !== 'object' || Array.isArray(binding))
    return null
  return binding as Record<string, unknown>
}

export function createExecutionRegistry(options: ExecutionRegistryOptions = {}): ExecutionRegistry {
  const stagers: ExecutionWorkdirStager[] = []
  const sinks: ExecutionResultSink[] = []

  const devFilesDir = options.devFilesDir ?? DEV_FILES_DIRECTORY
  const checkLocalFilesEnabled = options.localFilesEnabled ?? isLocalFilesEnabled

  function registerWorkdirStager(stager: ExecutionWorkdirStager): void {
    const index = stagers.findIndex(entry => entry.id === stager.id)
    if (index >= 0)
      stagers.splice(index, 1, stager)
    else
      stagers.push(stager)
    stagers.sort((left, right) => (right.priority ?? 0) - (left.priority ?? 0))
  }

  function unregisterWorkdirStager(id: string): void {
    const index = stagers.findIndex(entry => entry.id === id)
    if (index >= 0)
      stagers.splice(index, 1)
  }

  function registerResultSink(sink: ExecutionResultSink): void {
    const index = sinks.findIndex(entry => entry.id === sink.id)
    if (index >= 0)
      sinks.splice(index, 1, sink)
    else
      sinks.push(sink)
  }

  function unregisterResultSink(id: string): void {
    const index = sinks.findIndex(entry => entry.id === id)
    if (index >= 0)
      sinks.splice(index, 1)
  }

  async function tryStageLocalDiskFile(
    ref: WorkflowFileReference,
    ctx: ExecutionWorkdirContext,
  ): Promise<boolean> {
    if (!checkLocalFilesEnabled())
      return false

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

    await stageFileIntoWorkdir(resolvedDisk.absolute, ctx.workdir, ref.path)
    return true
  }

  async function prepareWorkdir(
    workdir: string,
    workflow: WorkflowPayload,
    executionMeta: Record<string, unknown> | undefined,
    event: H3Event,
  ): Promise<PreparedWorkdirResult> {
    await mkdir(workdir, { recursive: true })
    const references = extractWorkflowFileReferences(workflow)
    const ctx: ExecutionWorkdirContext = {
      workdir,
      workflow,
      references,
      executionMeta,
      stagedMetadata: {},
    }
    const stagedPaths: string[] = []

    for (const ref of references) {
      // Every referenced file must stay strictly inside the run workdir.
      const dest = resolveRelativeIn(workdir, ref.path)
      if (!dest) {
        throw new Error(`Invalid workflow file path: ${ref.path}`)
      }

      // 1. Custom workdir stagers registered by optional layers (e.g. CMS project).
      let staged = false
      for (const stager of stagers) {
        if (await stager.stageFile(ref, ctx, event)) {
          staged = true
          break
        }
      }
      if (staged) {
        stagedPaths.push(dest.relative)
        continue
      }

      // 2. Built-in local `.dev-files` mode.
      if (await tryStageLocalDiskFile(ref, ctx)) {
        stagedPaths.push(dest.relative)
        continue
      }

      if (!checkLocalFilesEnabled()) {
        throw new Error(`Workflow file could not be staged from CMS project: ${ref.path}`)
      }
      throw new Error(`Workflow file not found in .dev-files: ${ref.path}`)
    }

    return {
      references,
      stagedPaths,
      stagedMetadata: ctx.stagedMetadata,
    }
  }

  async function notifyComplete(
    payload: ExecutionCompletionPayload,
    event: H3Event,
  ): Promise<void> {
    for (const sink of sinks) {
      try {
        await sink.onComplete(payload, event)
      }
      catch (error) {
        console.error(`[execution-registry] Result sink "${sink.id}" failed:`, error)
      }
    }
  }

  return {
    registerWorkdirStager,
    unregisterWorkdirStager,
    registerResultSink,
    unregisterResultSink,
    prepareWorkdir,
    notifyComplete,
  }
}

export const executionRegistry = createExecutionRegistry()

export function registerExecutionWorkdirStager(stager: ExecutionWorkdirStager): void {
  executionRegistry.registerWorkdirStager(stager)
}

export function unregisterExecutionWorkdirStager(id: string): void {
  executionRegistry.unregisterWorkdirStager(id)
}

export function registerExecutionResultSink(sink: ExecutionResultSink): void {
  executionRegistry.registerResultSink(sink)
}

export function unregisterExecutionResultSink(id: string): void {
  executionRegistry.unregisterResultSink(id)
}
