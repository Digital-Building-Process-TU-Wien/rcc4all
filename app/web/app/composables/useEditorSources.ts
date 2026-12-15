import type { ShallowRef } from 'vue'
import type {
  EditorFileDescriptor,
  EditorFileKind,
  EditorFileSource,
  EditorSourceContext,
  WorkflowStorageProvider,
} from '#shared/contracts/editor-sources'
import { DEFAULT_WORKFLOW_DIR, DEV_FILES_LABEL } from '#shared/types/workflow-files'

export const LOCAL_DISK_SOURCE_ID = 'local-disk'
export const BROWSER_UPLOAD_SOURCE_ID = 'browser-upload'
export const BROWSER_FILE_PROVIDER_ID = 'browser-file'

interface EditorSourcesRegistry {
  fileSources: ShallowRef<EditorFileSource[]>
  workflowProviders: ShallowRef<WorkflowStorageProvider[]>
  builtInsInitialized: boolean
}

const registriesByApp = new WeakMap<object, EditorSourcesRegistry>()

function getRegistry(): EditorSourcesRegistry {
  const nuxtApp = useNuxtApp()
  let registry = registriesByApp.get(nuxtApp)
  if (!registry) {
    registry = {
      fileSources: shallowRef<EditorFileSource[]>([]),
      workflowProviders: shallowRef<WorkflowStorageProvider[]>([]),
      builtInsInitialized: false,
    }
    registriesByApp.set(nuxtApp, registry)
  }
  return registry
}

function sortByPriority<T extends { priority?: number }>(items: T[]): T[] {
  return [...items].sort((left, right) => (right.priority ?? 0) - (left.priority ?? 0))
}

function parseFlag(value: unknown): boolean {
  if (typeof value === 'boolean')
    return value
  if (typeof value === 'number')
    return value === 1
  if (typeof value === 'string') {
    const normalized = value.trim().toLowerCase()
    return normalized === 'true' || normalized === '1'
  }
  return false
}

export function useLocalFilesEnabled() {
  const runtimeConfig = useRuntimeConfig()
  return useState<boolean>('local-files-enabled', () =>
    import.meta.dev || parseFlag(runtimeConfig.public.localFilesEnabled))
}

export function registerFileSource(source: EditorFileSource): void {
  const registry = getRegistry()
  const remaining = registry.fileSources.value.filter(entry => entry.id !== source.id)
  registry.fileSources.value = sortByPriority([...remaining, source])
}

export function unregisterFileSource(id: string): void {
  const registry = getRegistry()
  registry.fileSources.value = registry.fileSources.value.filter(entry => entry.id !== id)
}

export function registerWorkflowProvider(provider: WorkflowStorageProvider): void {
  const registry = getRegistry()
  const remaining = registry.workflowProviders.value.filter(entry => entry.id !== provider.id)
  registry.workflowProviders.value = sortByPriority([...remaining, provider])
}

export function unregisterWorkflowProvider(id: string): void {
  const registry = getRegistry()
  registry.workflowProviders.value = registry.workflowProviders.value.filter(entry => entry.id !== id)
}

function ensureBuiltInSources(registry: EditorSourcesRegistry): void {
  if (registry.builtInsInitialized)
    return
  registry.builtInsInitialized = true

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
        token: string
        filename: string
        label: string
        hash: string
        size: number
      }>('/api/local-upload', {
        method: 'POST',
        body: formData,
      })
      return {
        id: `upload:${uploaded.token}`,
        ref: uploaded.filename,
        label: uploaded.label,
        hash: uploaded.hash,
        executionBinding: {
          localUploadToken: uploaded.token,
        },
      }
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
  const registry = getRegistry()
  ensureBuiltInSources(registry)

  function getFileSources(
    kind: EditorFileKind,
    context?: EditorSourceContext | null,
  ): EditorFileSource[] {
    return registry.fileSources.value.filter(
      source => source.kinds.includes(kind) && source.isAvailable(context),
    )
  }

  function getWorkflowProviders(
    context?: EditorSourceContext | null,
  ): WorkflowStorageProvider[] {
    return registry.workflowProviders.value.filter(provider => provider.isAvailable(context))
  }

  function getWorkflowProvider(
    id: string,
    context?: EditorSourceContext | null,
  ): WorkflowStorageProvider | undefined {
    return registry.workflowProviders.value.find(
      provider => provider.id === id && provider.isAvailable(context),
    )
  }

  function formatRefLabel(ref: string): string {
    if (!ref)
      return ''
    for (const source of registry.fileSources.value) {
      const formatted = source.formatRefLabel?.(ref)
      if (formatted)
        return formatted
    }
    return ref
  }

  return {
    fileSources: registry.fileSources,
    workflowProviders: registry.workflowProviders,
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
