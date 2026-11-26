import type { H3Event } from 'h3'
import type {
  ExecutionCompletionPayload,
  ExecutionFileRefKind,
  ExecutionFileResolver,
  ExecutionResultSink,
} from '../../shared/contracts/execution-hooks'
import type { WorkflowPayload } from '../../shared/types/workflow-files'
import { resolveRelativeIn } from '../../shared/utils/dev-paths'
import { isLocalUploadRef } from '../../shared/utils/local-upload-ref'
import { DEV_FILES_DIRECTORY, isLocalFilesEnabled } from './dev-files'
import { resolveLocalUploadPath } from './local-uploads'

export interface ExecutionRegistryOptions {
  devFilesDir?: string
  localUploadDir?: string
  localFilesEnabled?: () => boolean
}

export interface ExecutionRegistry {
  registerFileResolver: (resolver: ExecutionFileResolver) => void
  unregisterFileResolver: (id: string) => void
  registerResultSink: (sink: ExecutionResultSink) => void
  unregisterResultSink: (id: string) => void
  resolveFileRef: (ref: string, kind: ExecutionFileRefKind, event: H3Event) => Promise<string>
  resolveWorkflowRefs: (workflow: WorkflowPayload, event: H3Event) => Promise<WorkflowPayload>
  notifyComplete: (payload: ExecutionCompletionPayload, event: H3Event) => Promise<void>
}

export function createExecutionRegistry(options: ExecutionRegistryOptions = {}): ExecutionRegistry {
  const resolvers: ExecutionFileResolver[] = []
  const sinks: ExecutionResultSink[] = []

  const devFilesDir = options.devFilesDir ?? DEV_FILES_DIRECTORY
  const checkLocalFilesEnabled = options.localFilesEnabled ?? isLocalFilesEnabled

  function registerFileResolver(resolver: ExecutionFileResolver): void {
    const index = resolvers.findIndex(entry => entry.id === resolver.id)
    if (index >= 0)
      resolvers.splice(index, 1, resolver)
    else
      resolvers.push(resolver)
  }

  function unregisterFileResolver(id: string): void {
    const index = resolvers.findIndex(entry => entry.id === id)
    if (index >= 0)
      resolvers.splice(index, 1)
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

  async function resolveFileRef(
    ref: string,
    kind: ExecutionFileRefKind,
    event: H3Event,
  ): Promise<string> {
    const trimmed = ref.trim()
    if (!trimmed)
      return trimmed

    // 1. Custom resolvers registered by optional layers (e.g. `cms:rev:<id>`).
    for (const resolver of resolvers) {
      if (resolver.matches(trimmed)) {
        return await resolver.resolve(trimmed, kind, event)
      }
    }

    // 2. Built-in ephemeral browser uploads (`local-upload:<token>/<name>`).
    if (isLocalUploadRef(trimmed)) {
      const uploadDir = options.localUploadDir
        ?? (typeof useRuntimeConfig === 'function'
          ? (useRuntimeConfig().localUploadDir as string | undefined) || undefined
          : undefined)
      const resolvedUpload = await resolveLocalUploadPath(trimmed, uploadDir)
      if (!resolvedUpload) {
        throw new Error(`Uploaded file reference not found: ${trimmed}`)
      }
      return resolvedUpload
    }

    // 3. Built-in local disk `.dev-files` relative path.
    if (!checkLocalFilesEnabled()) {
      throw new Error(`Local disk file references are disabled: ${trimmed}`)
    }

    const resolvedDisk = resolveRelativeIn(devFilesDir, trimmed)
    if (!resolvedDisk) {
      throw new Error(`Invalid local file reference: ${trimmed}`)
    }
    return resolvedDisk.absolute
  }

  async function resolveNodesRecursively(
    nodes: unknown[],
    event: H3Event,
  ): Promise<unknown[]> {
    const result: unknown[] = []

    for (const entry of nodes) {
      if (!entry || typeof entry !== 'object' || Array.isArray(entry)) {
        result.push(entry)
        continue
      }

      const node = { ...(entry as Record<string, unknown>) }

      if (
        node.type === 'ids_checker'
        && node.settings
        && typeof node.settings === 'object'
        && !Array.isArray(node.settings)
      ) {
        const settings = { ...(node.settings as Record<string, unknown>) }
        if (typeof settings.ids_file === 'string' && settings.ids_file.trim()) {
          settings.ids_file = await resolveFileRef(settings.ids_file, 'ids', event)
        }
        node.settings = settings
      }

      if (
        node.subworkflow
        && typeof node.subworkflow === 'object'
        && !Array.isArray(node.subworkflow)
      ) {
        const subworkflow = { ...(node.subworkflow as Record<string, unknown>) }
        if (Array.isArray(subworkflow.nodes)) {
          subworkflow.nodes = await resolveNodesRecursively(subworkflow.nodes, event)
        }
        node.subworkflow = subworkflow
      }

      result.push(node)
    }

    return result
  }

  async function resolveWorkflowRefs(
    workflow: WorkflowPayload,
    event: H3Event,
  ): Promise<WorkflowPayload> {
    const resolvedFiles = Array.isArray(workflow.files)
      ? await Promise.all(
          workflow.files.map(async (entry) => {
            if (!entry || typeof entry !== 'object' || Array.isArray(entry))
              return entry
            const file = { ...(entry as Record<string, unknown>) }
            if (typeof file.path === 'string' && file.path.trim()) {
              file.path = await resolveFileRef(file.path, 'model', event)
            }
            return file
          }),
        )
      : workflow.files

    const resolvedNodes = Array.isArray(workflow.nodes)
      ? await resolveNodesRecursively(workflow.nodes, event)
      : workflow.nodes

    return {
      ...workflow,
      files: resolvedFiles,
      nodes: resolvedNodes,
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
    registerFileResolver,
    unregisterFileResolver,
    registerResultSink,
    unregisterResultSink,
    resolveFileRef,
    resolveWorkflowRefs,
    notifyComplete,
  }
}

export const executionRegistry = createExecutionRegistry()

export function registerExecutionFileResolver(resolver: ExecutionFileResolver): void {
  executionRegistry.registerFileResolver(resolver)
}

export function unregisterExecutionFileResolver(id: string): void {
  executionRegistry.unregisterFileResolver(id)
}

export function registerExecutionResultSink(sink: ExecutionResultSink): void {
  executionRegistry.registerResultSink(sink)
}

export function unregisterExecutionResultSink(id: string): void {
  executionRegistry.unregisterResultSink(id)
}
