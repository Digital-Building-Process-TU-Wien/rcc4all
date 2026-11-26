import type {
  EditorFileDescriptor,
  EditorFileKind,
  EditorFileSource,
  EditorSourceContext,
  WorkflowStorageProvider,
} from '#shared/contracts/editor-sources'
import { DEFAULT_WORKFLOW_DIR, DEV_FILES_LABEL } from '#shared/types/workflow-files'
import { parseLocalUploadRef } from '#shared/utils/local-upload-ref'
import { useWorkflowFiles } from '~/composables/useWorkflowFiles'

export const LOCAL_DISK_SOURCE_ID = 'local-disk'
export const BROWSER_UPLOAD_SOURCE_ID = 'browser-upload'
export const BROWSER_FILE_PROVIDER_ID = 'browser-file'

const fileSources = shallowRef<EditorFileSource[]>([])
const workflowProviders = shallowRef<WorkflowStorageProvider[]>([])
let builtInsInitialized = false

function sortByPriority<T extends { priority?: number }>(items: T[]): T[] {
  return [...items].sort((left, right) => (right.priority ?? 0) - (left.priority ?? 0))
}

function parseFlag(value: unknown): boolean {
  if (typeof value === 'boolean')
    return value
  if (typeof value === 'string')
    return value.toLowerCase() === 'true' || value === '1'
  return false
}

export function useLocalFilesEnabled() {
  const runtimeConfig = useRuntimeConfig()
  return useState<boolean>('local-files-enabled', () =>
    import.meta.dev || parseFlag(runtimeConfig.public.localFilesEnabled))
}

export function registerFileSource(source: EditorFileSource): void {
  const remaining = fileSources.value.filter(entry => entry.id !== source.id)
  fileSources.value = sortByPriority([...remaining, source])
}

export function unregisterFileSource(id: string): void {
  fileSources.value = fileSources.value.filter(entry => entry.id !== id)
}

export function registerWorkflowProvider(provider: WorkflowStorageProvider): void {
  const remaining = workflowProviders.value.filter(entry => entry.id !== provider.id)
  workflowProviders.value = sortByPriority([...remaining, provider])
}

export function unregisterWorkflowProvider(id: string): void {
  workflowProviders.value = workflowProviders.value.filter(entry => entry.id !== id)
}

function ensureBuiltInSources(): void {
  if (builtInsInitialized)
    return
  builtInsInitialized = true

  const { listDirectory, loadWorkflow, saveWorkflow } = useWorkflowFiles()

  registerFileSource({
    id: LOCAL_DISK_SOURCE_ID,
    labelKey: 'editorSources.localDisk',
    icon: 'i-lucide-hard-drive',
    kinds: ['ifc', 'ids'],
    priority: 10,
    isAvailable: () => useLocalFilesEnabled().value,
    async listFiles(kind) {
      try {
        if (kind === 'ifc') {
          const result = await $fetch<{ files: string[] }>('/api/dev-files')
          return (result?.files ?? [])
            .filter(file => file.toLowerCase().endsWith('.ifc'))
            .map(file => ({
              ref: file,
              label: file,
              subtitle: DEV_FILES_LABEL,
            }))
        }
        const result = await $fetch<{ files: string[] }>('/api/ids-files')
        return (result?.files ?? []).map(file => ({
          ref: file,
          label: file,
          subtitle: DEV_FILES_LABEL,
        }))
      }
      catch (cause: unknown) {
        const status = typeof cause === 'object' && cause !== null && 'statusCode' in cause
          ? (cause as { statusCode?: unknown }).statusCode
          : null
        if (status === 404)
          return []
        throw cause
      }
    },
    async hashFile(ref) {
      try {
        const result = await $fetch<{ hash: string }>('/api/dev-file-hash', {
          query: { name: ref },
        })
        return result?.hash ?? ''
      }
      catch {
        return ''
      }
    },
  })

  registerFileSource({
    id: BROWSER_UPLOAD_SOURCE_ID,
    labelKey: 'editorSources.fromComputer',
    icon: 'i-lucide-upload',
    kinds: ['ifc', 'ids'],
    priority: 5,
    isAvailable: () => true,
    async uploadLocalFile(kind, file): Promise<EditorFileDescriptor> {
      const formData = new FormData()
      formData.append('kind', kind)
      formData.append('file', file)
      const uploaded = await $fetch<{
        ref: string
        label: string
        hash: string
        size: number
      }>('/api/local-upload', {
        method: 'POST',
        body: formData,
      })
      return {
        ref: uploaded.ref,
        label: uploaded.label,
        hash: uploaded.hash,
      }
    },
    formatRefLabel(ref) {
      const parsed = parseLocalUploadRef(ref)
      return parsed ? parsed.filename : null
    },
  })

  registerWorkflowProvider({
    id: LOCAL_DISK_SOURCE_ID,
    labelKey: 'editorSources.localDisk',
    icon: 'i-lucide-hard-drive',
    mode: 'browse',
    priority: 10,
    supportsDirectories: true,
    defaultDir: DEFAULT_WORKFLOW_DIR,
    rootLabel: DEV_FILES_LABEL,
    isAvailable: () => useLocalFilesEnabled().value,
    async list(dir) {
      const listing = await listDirectory(dir)
      return {
        dir: listing.dir,
        parent: listing.parent,
        directories: listing.directories,
        files: listing.files.map(entry => ({
          ref: entry.path,
          name: entry.name,
          modifiedAt: entry.modifiedAt,
        })),
      }
    },
    async load(ref) {
      const loaded = await loadWorkflow(ref)
      return {
        ref: loaded.path,
        label: loaded.path,
        workflow: loaded.workflow,
      }
    },
    async save({ ref, workflow, overwrite }) {
      const saved = await saveWorkflow({
        path: ref,
        workflow: {
          files: (workflow.files ?? []) as never,
          nodes: (workflow.nodes ?? []) as never,
          edges: (workflow.edges ?? []) as never,
        },
        overwrite,
      })
      return {
        ref: saved.path,
        label: saved.path,
      }
    },
  })

  registerWorkflowProvider({
    id: BROWSER_FILE_PROVIDER_ID,
    labelKey: 'editorSources.fromComputerJson',
    icon: 'i-lucide-laptop',
    mode: 'browser-file',
    priority: 5,
    isAvailable: () => true,
  })
}

export function useEditorSources() {
  ensureBuiltInSources()

  function getFileSources(
    kind: EditorFileKind,
    context?: EditorSourceContext | null,
  ): EditorFileSource[] {
    return fileSources.value.filter(
      source => source.kinds.includes(kind) && source.isAvailable(context),
    )
  }

  function getWorkflowProviders(
    context?: EditorSourceContext | null,
  ): WorkflowStorageProvider[] {
    return workflowProviders.value.filter(provider => provider.isAvailable(context))
  }

  function getWorkflowProvider(
    id: string,
    context?: EditorSourceContext | null,
  ): WorkflowStorageProvider | undefined {
    return workflowProviders.value.find(
      provider => provider.id === id && provider.isAvailable(context),
    )
  }

  function formatRefLabel(ref: string): string {
    if (!ref)
      return ''
    for (const source of fileSources.value) {
      const formatted = source.formatRefLabel?.(ref)
      if (formatted)
        return formatted
    }
    return ref
  }

  return {
    fileSources,
    workflowProviders,
    getFileSources,
    getWorkflowProviders,
    getWorkflowProvider,
    formatRefLabel,
    registerFileSource,
    unregisterFileSource,
    registerWorkflowProvider,
    unregisterWorkflowProvider,
  }
}
