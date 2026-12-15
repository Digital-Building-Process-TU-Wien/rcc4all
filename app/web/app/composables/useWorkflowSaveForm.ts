import type { WorkflowSourceEntry } from '#shared/contracts/editor-sources'
import { DEFAULT_WORKFLOW_DIR, WORKFLOW_FILE_EXTENSION } from '#shared/types/workflow-files'
import { parentDirectory } from '#shared/utils/posix-paths'
import { useFlowStore } from '~/stores/flow'

const NAME_RE = /^[^<>:"/\\|?*]+$/
const FOLDER_RE = /^[^<>:"\\|?*]*$/
const JSON_EXTENSION_RE = /\.json$/i
const EDGE_SLASH_RE = /^\/+|\/+$/g

function formatLocalTimestamp(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}-${pad(date.getHours())}-${pad(date.getMinutes())}`
}

function hasControlCharacters(value: string): boolean {
  for (const char of value) {
    if (char.charCodeAt(0) < 32)
      return true
  }
  return false
}

export interface WorkflowSaveFormOptions {
  supportsDirectories?: () => boolean
  defaultDir?: () => string
}

/**
 * State and validation for the "save workflow" form: where the file goes and
 * whether that target is allowed. Kept out of the component so the dialog only
 * renders.
 */
export function useWorkflowSaveForm(options: WorkflowSaveFormOptions = {}) {
  const store = useFlowStore()
  const { t } = useI18n()

  const supportsDirectories = computed(() => options.supportsDirectories?.() ?? true)
  const fallbackDir = computed(() => options.defaultDir?.() ?? DEFAULT_WORKFLOW_DIR)

  const name = ref('')
  const folder = ref(DEFAULT_WORKFLOW_DIR)
  const overwrite = ref(false)
  const selectedExistingPath = ref('')
  const selectedExistingTarget = ref('')
  const error = ref('')

  const normalizedName = computed(() => name.value.trim().replace(JSON_EXTENSION_RE, ''))

  const folderIsSafe = computed(() => {
    if (!supportsDirectories.value)
      return true
    const value = folder.value.trim()
    if (!value)
      return true
    if (hasControlCharacters(value) || !FOLDER_RE.test(value))
      return false
    return !value.split('/').includes('..')
  })

  const nameError = computed(() => {
    const value = normalizedName.value
    if (!value)
      return t('workflowFiles.nameRequired')
    if (hasControlCharacters(value) || !NAME_RE.test(value) || value === '.' || value === '..')
      return t('workflowFiles.invalidName')
    return ''
  })

  const targetPath = computed(() => {
    const value = normalizedName.value
    if (!value)
      return ''
    if (!supportsDirectories.value)
      return `${value}${WORKFLOW_FILE_EXTENSION}`
    const directory = folder.value.trim().replace(EDGE_SLASH_RE, '')
    return `${directory ? `${directory}/` : ''}${value}${WORKFLOW_FILE_EXTENSION}`
  })

  function defaultName(): string {
    if (store.activeWorkflowPath) {
      const base = store.activeWorkflowPath.split('/').pop() ?? ''
      const cleaned = base.replace(JSON_EXTENSION_RE, '')
      if (cleaned && NAME_RE.test(cleaned))
        return cleaned
    }
    return `workflow-${formatLocalTimestamp(new Date())}`
  }

  function defaultFolder(): string {
    if (!supportsDirectories.value)
      return ''
    return store.activeWorkflowPath && !store.activeWorkflowPath.includes(':')
      ? parentDirectory(store.activeWorkflowPath) ?? ''
      : fallbackDir.value
  }

  /** Reset to the folder and name of the workflow that is currently open. */
  function reset() {
    name.value = defaultName()
    folder.value = defaultFolder()
    overwrite.value = false
    selectedExistingPath.value = ''
    selectedExistingTarget.value = ''
    error.value = ''
  }

  function selectExistingFile(entry: WorkflowSourceEntry) {
    selectedExistingPath.value = entry.ref
    if (supportsDirectories.value) {
      folder.value = parentDirectory(entry.ref) ?? ''
    }
    const cleanName = entry.name.replace(JSON_EXTENSION_RE, '')
    name.value = cleanName
    const normalizedDir = supportsDirectories.value
      ? folder.value.trim().replace(EDGE_SLASH_RE, '')
      : ''
    selectedExistingTarget.value = `${normalizedDir ? `${normalizedDir}/` : ''}${cleanName}${WORKFLOW_FILE_EXTENSION}`
    error.value = ''
    overwrite.value = true
  }

  function applyFolder(path: string) {
    folder.value = path
  }

  /** The server refused because the file exists: turn the next click into an overwrite. */
  function markConflict() {
    overwrite.value = true
    selectedExistingPath.value = targetPath.value
    selectedExistingTarget.value = targetPath.value
  }

  watch([name, folder], () => {
    error.value = ''
    if (targetPath.value !== selectedExistingTarget.value) {
      selectedExistingPath.value = ''
      selectedExistingTarget.value = ''
      overwrite.value = false
    }
  })

  return {
    name,
    folder,
    overwrite,
    selectedExistingPath,
    error,
    normalizedName,
    folderIsSafe,
    nameError,
    targetPath,
    reset,
    selectExistingFile,
    applyFolder,
    markConflict,
  }
}
