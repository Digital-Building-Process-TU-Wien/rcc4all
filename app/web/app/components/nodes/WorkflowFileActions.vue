<script setup lang="ts">
import type { CmsWorkflowTemplateDto } from '~~/cms-layer/shared/types/cms'
import type { WorkflowPayload } from '#shared/types/workflow-files'
import { parsePositiveInt } from '~~/cms-layer/shared/utils/cms-refs'
import {
  DEFAULT_WORKFLOW_DIR,
  DEV_FILES_LABEL,
  isWorkflowPayload,
  WORKFLOW_FILE_EXTENSION,
} from '#shared/types/workflow-files'
import { parentDirectory } from '#shared/utils/posix-paths'
import WorkflowFileBrowser from '~/components/nodes/WorkflowFileBrowser.vue'
import {
  isWorkflowFileConflict,
  workflowFileErrorMessage,
} from '~/composables/useWorkflowFiles'
import { useWorkflowSaveForm } from '~/composables/useWorkflowSaveForm'
import { useWorkflowWarnings } from '~/composables/useWorkflowWarnings'
import { useFlowStore } from '~/stores/flow'
import { cloneStarterWorkflow, STARTER_TEMPLATES } from '~/utils/starter-templates'

type WorkflowSourceId = 'local' | 'cms' | 'browser'

interface WorkflowSourceOption {
  id: WorkflowSourceId
  labelKey: string
  icon: string
}

const emit = defineEmits<{
  loaded: []
  saved: [payload: { source: WorkflowSourceId, label: string, revisionId: number | null }]
  saveCancelled: []
}>()

const store = useFlowStore()
const { hasNodes } = storeToRefs(store)
const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const toast = useToast()
const cmsEnabled = useCmsEnabled()
const cms = useCms()
const { loadWorkflow, saveWorkflow } = useWorkflowFiles()
const { warnings } = useWorkflowWarnings()

const availableSources = computed<WorkflowSourceOption[]>(() => {
  const options: WorkflowSourceOption[] = []
  if (cmsEnabled) {
    if (store.cmsProject) {
      options.push({
        id: 'cms',
        labelKey: 'editorSources.cmsProjectWorkflows',
        icon: 'i-lucide-folder-kanban',
      })
    }
  }
  else {
    options.push({
      id: 'local',
      labelKey: 'editorSources.localDisk',
      icon: 'i-lucide-hard-drive',
    })
  }
  options.push({
    id: 'browser',
    labelKey: 'editorSources.fromComputerJson',
    icon: 'i-lucide-laptop',
  })
  return options
})

const activeLoadSource = ref<WorkflowSourceId>('browser')
const activeSaveSource = ref<WorkflowSourceId>('browser')

const resolvedLoadSource = computed<WorkflowSourceId>(() =>
  availableSources.value.some(s => s.id === activeLoadSource.value)
    ? activeLoadSource.value
    : availableSources.value[0]!.id,
)

const resolvedSaveSource = computed<WorkflowSourceId>(() =>
  availableSources.value.some(s => s.id === activeSaveSource.value)
    ? activeSaveSource.value
    : availableSources.value[0]!.id,
)

const isLocalSave = computed(() => resolvedSaveSource.value === 'local')
const isCmsSave = computed(() => resolvedSaveSource.value === 'cms')

const {
  name: saveName,
  folder: saveDir,
  overwrite,
  selectedExistingPath,
  error: saveError,
  normalizedName,
  nameError,
  folderIsSafe,
  targetPath,
  reset: resetSaveForm,
  selectExistingFile,
  applyFolder,
  markConflict,
} = useWorkflowSaveForm({
  supportsDirectories: () => isLocalSave.value,
  defaultDir: () => DEFAULT_WORKFLOW_DIR,
})

const loadOpen = ref(false)
const loadDir = ref(DEFAULT_WORKFLOW_DIR)
const loadRefreshToken = ref(0)
const selectedPath = ref('')
const loadError = ref('')
const loadingFile = ref(false)

// Client-side JSON import state (always works without server disk access).
const importInputRef = ref<HTMLInputElement | null>(null)
const importedFileName = ref('')
const importedWorkflow = ref<WorkflowPayload | null>(null)
const isDraggingJson = ref(false)

const activeWorkflowDisplayName = computed(() => {
  if (!store.activeWorkflowPath)
    return ''
  return store.activeWorkflowPath.split('/').pop() ?? store.activeWorkflowPath
})

const saveOpen = ref(false)
const saving = ref(false)
const saveRefreshToken = ref(0)
const browseOpen = ref(false)
let saveSucceeded = false

watch(saveOpen, (open) => {
  if (open)
    return
  if (saveSucceeded) {
    saveSucceeded = false
    return
  }
  emit('saveCancelled')
})

function syncWorkflowRouteQuery(revisionId: number | null) {
  const current = route.query.workflow
  if (revisionId !== null && current === String(revisionId) && !('new' in route.query))
    return
  if (revisionId === null && current === undefined && !('new' in route.query))
    return
  const nextQuery = { ...route.query }
  if (revisionId !== null)
    nextQuery.workflow = String(revisionId)
  else
    delete nextQuery.workflow
  delete nextQuery.new
  void router.replace({ query: nextQuery })
}
const browseDir = ref(DEFAULT_WORKFLOW_DIR)

const hasMainModel = computed(() =>
  store.files.some(file => file.slug === 'main' && !!file.path),
)

const warningCount = computed(() => warnings.value.length)

function resolveDefaultSource(): WorkflowSourceId {
  if (
    store.activeWorkflowSource
    && availableSources.value.some(s => s.id === store.activeWorkflowSource)
  ) {
    return store.activeWorkflowSource
  }
  return availableSources.value[0]!.id
}

function activeLocalDirectory(source: WorkflowSourceId): string {
  if (source !== 'local')
    return ''
  if (store.activeWorkflowPath)
    return parentDirectory(store.activeWorkflowPath) ?? ''
  return DEFAULT_WORKFLOW_DIR
}

const personalTemplates = ref<CmsWorkflowTemplateDto[]>([])
const templatesLoading = ref(false)

async function loadPersonalTemplates() {
  if (!cmsEnabled || !cms.user.value)
    return
  templatesLoading.value = true
  try {
    personalTemplates.value = await cms.listTemplates()
  }
  catch {
    personalTemplates.value = []
  }
  finally {
    templatesLoading.value = false
  }
}

function openLoad() {
  activeLoadSource.value = resolveDefaultSource()
  selectedPath.value = ''
  importedFileName.value = ''
  importedWorkflow.value = null
  loadError.value = ''
  loadDir.value = activeLocalDirectory(resolvedLoadSource.value)
  loadRefreshToken.value += 1
  loadOpen.value = true
  void loadPersonalTemplates()
}

function applyWorkflowTemplate(workflow: unknown, label: string | null) {
  store.hydrate(workflow)
  store.setActiveWorkflowPath(label)
  store.setActiveWorkflowSource(null)
  store.setActiveWorkflowRevisionId(null)
  syncWorkflowRouteQuery(null)
  store.markWorkflowSaved()
  loadOpen.value = false
  selectedPath.value = ''
  importedWorkflow.value = null
  emit('loaded')
}

function applyStarterTemplate(template: (typeof STARTER_TEMPLATES)[number]) {
  applyWorkflowTemplate(cloneStarterWorkflow(template), null)
  toast.add({
    title: t('templates.loadedToast'),
    description: t(template.nameKey),
    color: 'success',
  })
}

function applyPersonalTemplate(template: CmsWorkflowTemplateDto) {
  applyWorkflowTemplate(template.workflow, null)
  toast.add({
    title: t('templates.loadedToast'),
    description: template.name,
    color: 'success',
  })
}

function selectLoadSource(sourceId: WorkflowSourceId) {
  if (activeLoadSource.value === sourceId)
    return
  activeLoadSource.value = sourceId
  selectedPath.value = ''
  importedFileName.value = ''
  importedWorkflow.value = null
  loadError.value = ''
  loadDir.value = activeLocalDirectory(sourceId)
  loadRefreshToken.value += 1
}

function openSave() {
  activeSaveSource.value = resolveDefaultSource()
  resetSaveForm()
  saveRefreshToken.value += 1
  saveOpen.value = true
}

function selectSaveSource(sourceId: WorkflowSourceId) {
  if (activeSaveSource.value === sourceId)
    return
  activeSaveSource.value = sourceId
  resetSaveForm()
  saveRefreshToken.value += 1
}

function openBrowse() {
  browseDir.value = saveDir.value.trim()
  browseOpen.value = true
}

function chooseFolder() {
  applyFolder(browseDir.value)
  browseOpen.value = false
}

function triggerJsonImport() {
  importInputRef.value?.click()
}

async function processImportedJsonFile(file: File) {
  loadError.value = ''
  try {
    const raw = await file.text()
    const parsed: unknown = JSON.parse(raw)
    if (!isWorkflowPayload(parsed)) {
      importedFileName.value = ''
      importedWorkflow.value = null
      loadError.value = t('workflowFiles.invalidJsonWorkflow')
      return
    }
    importedFileName.value = file.name
    importedWorkflow.value = parsed
  }
  catch {
    importedFileName.value = ''
    importedWorkflow.value = null
    loadError.value = t('workflowFiles.invalidJsonWorkflow')
  }
}

async function handleJsonImportChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file)
    return
  await processImportedJsonFile(file)
}

async function handleJsonDrop(event: DragEvent) {
  isDraggingJson.value = false
  const file = event.dataTransfer?.files?.[0]
  if (!file)
    return
  await processImportedJsonFile(file)
}

const canConfirmLoad = computed(() => {
  if (resolvedLoadSource.value === 'browser')
    return Boolean(importedWorkflow.value)
  return Boolean(selectedPath.value)
})

async function confirmLoad() {
  const source = resolvedLoadSource.value

  if (source === 'browser') {
    if (!importedWorkflow.value)
      return
    store.hydrate(importedWorkflow.value)
    store.setActiveWorkflowPath(importedFileName.value || null)
    store.setActiveWorkflowSource('browser')
    store.setActiveWorkflowRevisionId(null)
    syncWorkflowRouteQuery(null)
    loadOpen.value = false
    emit('loaded')
    toast.add({
      title: t('workflowFiles.loaded'),
      description: importedFileName.value,
      color: 'success',
    })
    return
  }

  if (!selectedPath.value)
    return

  loadingFile.value = true
  loadError.value = ''
  try {
    let label: string
    let workflow: unknown
    let loadedRevisionId: number | null = null

    if (source === 'cms') {
      const revisionId = parsePositiveInt(selectedPath.value)
      if (revisionId === null)
        throw new Error(`Invalid CMS workflow revision ID: ${selectedPath.value}`)
      const loaded = await loadCmsWorkflowFile(store.cmsProject?.id ?? null, revisionId)
      label = loaded.label
      workflow = loaded.workflow
      loadedRevisionId = revisionId
    }
    else {
      const loaded = await loadWorkflow(selectedPath.value)
      label = loaded.path
      workflow = loaded.workflow
    }

    store.hydrate(workflow)
    store.setActiveWorkflowPath(label)
    store.setActiveWorkflowSource(source)
    store.setActiveWorkflowRevisionId(loadedRevisionId)
    syncWorkflowRouteQuery(loadedRevisionId)
    loadOpen.value = false
    emit('loaded')
    toast.add({
      title: t('workflowFiles.loaded'),
      description: label,
      color: 'success',
    })
  }
  catch (cause) {
    loadError.value = workflowFileErrorMessage(cause, t('workflowFiles.loadFailed'))
  }
  finally {
    loadingFile.value = false
  }
}

function downloadWorkflowJson(filename: string) {
  const workflow = store.exportWorkflow()
  const json = `${JSON.stringify(workflow, null, 2)}\n`
  const blob = new Blob([json], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

async function confirmSave() {
  const source = resolvedSaveSource.value

  if (nameError.value) {
    saveError.value = nameError.value
    return
  }

  if (source === 'browser') {
    const filename = `${normalizedName.value}${WORKFLOW_FILE_EXTENSION}`
    downloadWorkflowJson(filename)
    store.setActiveWorkflowPath(filename)
    store.setActiveWorkflowSource('browser')
    store.setActiveWorkflowRevisionId(null)
    syncWorkflowRouteQuery(null)
    store.markWorkflowSaved()
    saveSucceeded = true
    saveOpen.value = false
    emit('saved', { source, label: filename, revisionId: null })
    toast.add({
      title: t('workflowFiles.downloaded'),
      description: filename,
      color: 'success',
    })
    return
  }

  if (!folderIsSafe.value) {
    saveError.value = t('workflowFiles.invalidFolder')
    return
  }

  saving.value = true
  saveError.value = ''
  try {
    let label: string
    let revisionNumber: number | undefined
    let revisionId: number | null = null

    if (source === 'cms') {
      if (!store.cmsProject)
        throw new Error('No active CMS project context selected')
      const saved = await saveCmsWorkflowFile(
        store.cmsProject.id,
        targetPath.value,
        store.exportWorkflow(),
      )
      label = saved.label
      revisionNumber = saved.revisionNumber
      revisionId = saved.revisionId
    }
    else {
      const saved = await saveWorkflow({
        path: targetPath.value,
        workflow: store.exportWorkflow(),
        overwrite: overwrite.value,
      })
      label = saved.path
    }

    store.setActiveWorkflowPath(label)
    store.setActiveWorkflowSource(source)
    store.setActiveWorkflowRevisionId(revisionId)
    syncWorkflowRouteQuery(revisionId)
    store.markWorkflowSaved()
    saveSucceeded = true
    saveOpen.value = false
    emit('saved', { source, label, revisionId })
    toast.add({
      title: t('workflowFiles.saved'),
      description: revisionNumber ? `${label} (Rev ${revisionNumber})` : label,
      color: 'success',
    })
  }
  catch (cause) {
    if (isWorkflowFileConflict(cause)) {
      markConflict()
      saveError.value = t('workflowFiles.conflict', { name: saveName.value.trim() })
    }
    else {
      saveError.value = workflowFileErrorMessage(cause, t('workflowFiles.saveFailed'))
    }
  }
  finally {
    saving.value = false
  }
}

defineExpose({
  openLoad,
  openSave,
})
</script>

<template>
  <div class="flex items-center gap-2">
    <div
      v-if="activeWorkflowDisplayName"
      class="hidden items-center gap-1.5 rounded-lg border border-default bg-surface/60 px-2.5 py-1 text-xs text-muted xl:flex"
      :title="store.isWorkflowDirty ? `${store.activeWorkflowPath} (${t('workflowFiles.unsavedChanges')})` : (store.activeWorkflowPath ?? undefined)"
    >
      <UIcon name="i-lucide-file-json" class="size-3.5 shrink-0 text-muted" />
      <span class="max-w-36 truncate font-medium text-default">{{ activeWorkflowDisplayName }}</span>
      <span
        v-if="store.isWorkflowDirty"
        class="flex shrink-0 items-center gap-1 text-xs font-medium text-warning"
      >
        <span class="size-2 rounded-full bg-warning" aria-hidden="true" />
        {{ t('workflowFiles.unsavedChanges') }}
      </span>
    </div>
    <div
      v-else-if="store.isWorkflowDirty"
      class="hidden items-center gap-1.5 rounded-lg border border-warning/40 bg-warning/10 px-2.5 py-1 text-xs font-medium text-warning xl:flex"
    >
      <span class="size-2 rounded-full bg-warning" aria-hidden="true" />
      {{ t('workflowFiles.unsavedChanges') }}
    </div>
    <UButton
      color="neutral"
      variant="outline"
      icon="i-lucide-folder-open"
      :label="t('workflowFiles.load')"
      :title="store.activeWorkflowPath ?? t('workflowFiles.load')"
      @click="openLoad"
    />
    <UButton
      color="primary"
      variant="soft"
      icon="i-lucide-save"
      :label="t('workflowFiles.save')"
      :title="store.activeWorkflowPath ?? t('workflowFiles.save')"
      :disabled="!hasNodes"
      @click="openSave"
    />
  </div>

  <UModal
    v-model:open="loadOpen"
    :title="t('workflowFiles.loadTitle')"
    :description="t('workflowFiles.loadDescription')"
  >
    <template #body>
      <div class="space-y-3">
        <div v-if="availableSources.length > 1" class="flex flex-wrap gap-2">
          <UButton
            v-for="option in availableSources"
            :key="option.id"
            size="xs"
            :icon="option.icon"
            :label="t(option.labelKey)"
            :color="resolvedLoadSource === option.id ? 'primary' : 'neutral'"
            :variant="resolvedLoadSource === option.id ? 'soft' : 'outline'"
            @click="selectLoadSource(option.id)"
          />
        </div>

        <UAlert
          v-if="hasNodes"
          color="warning"
          variant="subtle"
          :title="t('workflowFiles.replaceWarning')"
        />

        <div class="space-y-2 rounded-lg border border-default bg-elevated/30 p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-sm font-semibold text-highlighted">
              {{ t('workflowFiles.templatesTitle') }}
            </p>
            <UButton
              to="/templates"
              target="_blank"
              size="xs"
              color="neutral"
              variant="ghost"
              icon="i-lucide-external-link"
              :label="t('workflowFiles.templatesManage')"
            />
          </div>
          <p class="text-xs text-muted">
            {{ t('workflowFiles.templatesHint') }}
          </p>
          <div class="grid gap-2 sm:grid-cols-2">
            <button
              v-for="starter in STARTER_TEMPLATES"
              :key="starter.id"
              type="button"
              class="rounded-lg border border-default bg-default p-2 text-left transition-colors hover:border-primary hover:bg-primary/5"
              @click="applyStarterTemplate(starter)"
            >
              <span class="flex items-center gap-1.5">
                <UIcon name="i-lucide-layout-template" class="size-3.5 shrink-0 text-primary" />
                <span class="truncate text-xs font-medium text-highlighted">{{ t(starter.nameKey) }}</span>
              </span>
              <span class="mt-1 line-clamp-2 block text-xs text-muted">{{ t(starter.descriptionKey) }}</span>
            </button>
          </div>
          <template v-if="cms.user.value">
            <div class="flex items-center gap-2 pt-1">
              <p class="text-xs font-semibold uppercase tracking-wide text-muted">
                {{ t('templates.myTemplates') }}
              </p>
              <span v-if="templatesLoading" class="text-xs text-muted">
                {{ t('workflowFiles.loading') }}
              </span>
            </div>
            <div v-if="personalTemplates.length" class="grid gap-2 sm:grid-cols-2">
              <button
                v-for="personal in personalTemplates"
                :key="personal.id"
                type="button"
                class="rounded-lg border border-default bg-default p-2 text-left transition-colors hover:border-primary hover:bg-primary/5"
                @click="applyPersonalTemplate(personal)"
              >
                <span class="flex items-center gap-1.5">
                  <UIcon name="i-lucide-user" class="size-3.5 shrink-0 text-muted" />
                  <span class="truncate text-xs font-medium text-highlighted">{{ personal.name }}</span>
                </span>
                <span v-if="personal.description" class="mt-1 line-clamp-2 block text-xs text-muted">
                  {{ personal.description }}
                </span>
              </button>
            </div>
          </template>
        </div>

        <div v-if="resolvedLoadSource === 'browser'" class="space-y-3">
          <input
            ref="importInputRef"
            type="file"
            accept=".json,application/json"
            class="hidden"
            @change="handleJsonImportChange"
          >
          <div
            class="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed px-4 py-6 text-center transition-colors"
            :class="isDraggingJson ? 'border-primary bg-primary/10' : 'border-default bg-surface/50'"
            @dragover.prevent="isDraggingJson = true"
            @dragleave="isDraggingJson = false"
            @drop.prevent="handleJsonDrop"
          >
            <UIcon name="i-lucide-file-json" class="size-6 text-muted" />
            <p class="text-sm text-muted">
              {{ t('workflowFiles.importHint') }}
            </p>
            <UButton
              color="primary"
              variant="soft"
              icon="i-lucide-upload"
              :label="t('workflowFiles.chooseJsonFile')"
              @click="triggerJsonImport"
            />
          </div>

          <div
            v-if="importedFileName && importedWorkflow"
            class="flex items-center gap-2 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2 text-sm text-highlighted"
          >
            <UIcon name="i-lucide-file-check" class="size-4 shrink-0 text-primary" />
            <span class="truncate">{{ importedFileName }}</span>
          </div>
        </div>

        <WorkflowFileBrowser
          v-else
          v-model:dir="loadDir"
          :source="resolvedLoadSource"
          :cms-project-id="store.cmsProject?.id ?? null"
          mode="files"
          :selected="selectedPath"
          :refresh-token="loadRefreshToken"
          @select="selectedPath = $event.ref"
        />

        <UAlert v-if="loadError" color="error" :title="loadError" />
      </div>
    </template>
    <template #footer="{ close }">
      <UButton
        color="neutral"
        variant="outline"
        :label="t('workflowFiles.cancel')"
        @click="close"
      />
      <UButton
        color="primary"
        :label="t('workflowFiles.load')"
        :loading="loadingFile"
        :disabled="!canConfirmLoad"
        @click="confirmLoad"
      />
    </template>
  </UModal>

  <UModal
    v-model:open="saveOpen"
    :title="t('workflowFiles.saveTitle')"
    :description="t('workflowFiles.saveDescription')"
  >
    <template #body>
      <div class="space-y-4">
        <div v-if="availableSources.length > 1" class="flex flex-wrap gap-2">
          <UButton
            v-for="option in availableSources"
            :key="option.id"
            size="xs"
            :icon="option.icon"
            :label="t(option.labelKey)"
            :color="resolvedSaveSource === option.id ? 'primary' : 'neutral'"
            :variant="resolvedSaveSource === option.id ? 'soft' : 'outline'"
            @click="selectSaveSource(option.id)"
          />
        </div>

        <UFormField :label="t('workflowFiles.nameLabel')" :error="nameError || undefined">
          <UInput
            v-model="saveName"
            :placeholder="t('workflowFiles.namePlaceholder')"
            autofocus
            class="w-full"
            @keydown.enter="confirmSave"
          />
        </UFormField>

        <template v-if="isLocalSave">
          <UFormField
            :label="t('workflowFiles.folderLabel')"
            :hint="t('workflowFiles.folderHint')"
          >
            <div class="flex gap-2">
              <UInput
                v-model="saveDir"
                :placeholder="DEFAULT_WORKFLOW_DIR"
                class="flex-1"
              />
              <UButton
                color="neutral"
                variant="outline"
                icon="i-lucide-folder-search"
                :label="t('workflowFiles.chooseFolder')"
                @click="openBrowse"
              />
            </div>
          </UFormField>

          <p class="truncate font-mono text-xs text-muted">
            {{ DEV_FILES_LABEL }}/{{ targetPath }}
          </p>
        </template>

        <p v-else-if="resolvedSaveSource === 'browser'" class="text-xs text-muted">
          {{ t('workflowFiles.downloadHint', { filename: `${normalizedName || 'workflow'}${WORKFLOW_FILE_EXTENSION}` }) }}
        </p>

        <UAlert
          v-if="!hasMainModel"
          color="warning"
          variant="subtle"
          :title="t('workflowFiles.noModelWarning')"
        />

        <UAlert
          v-if="warningCount > 0"
          color="warning"
          variant="subtle"
          :title="t('workflowFiles.typeWarnings', warningCount)"
        />

        <div v-if="resolvedSaveSource !== 'browser'" class="space-y-2">
          <div>
            <p class="text-sm font-medium text-default">
              {{ t('workflowFiles.existingFiles') }}
            </p>
            <p class="text-xs text-muted">
              {{ isCmsSave ? t('workflowFiles.existingFilesVersionedHint') : t('workflowFiles.existingFilesHint') }}
            </p>
          </div>
          <WorkflowFileBrowser
            v-model:dir="saveDir"
            :source="resolvedSaveSource"
            :cms-project-id="store.cmsProject?.id ?? null"
            mode="files"
            :selected="selectedExistingPath"
            :refresh-token="saveRefreshToken"
            :latest-only="true"
            @select="selectExistingFile"
          />
        </div>

        <UAlert v-if="saveError" color="error" :title="saveError" />
        <UAlert
          v-else-if="overwrite && resolvedSaveSource !== 'browser'"
          :color="isCmsSave ? 'info' : 'warning'"
          variant="subtle"
          :title="isCmsSave ? t('workflowFiles.newRevisionHint') : t('workflowFiles.overwriteHint')"
        />
      </div>
    </template>
    <template #footer="{ close }">
      <UButton
        color="neutral"
        variant="outline"
        :label="t('workflowFiles.cancel')"
        @click="close"
      />
      <UButton
        color="primary"
        :label="saving
          ? t('workflowFiles.saving')
          : (resolvedSaveSource === 'browser'
            ? t('workflowFiles.download')
            : (overwrite
              ? (isCmsSave ? t('workflowFiles.saveNewRevision') : t('workflowFiles.overwrite'))
              : t('workflowFiles.save')))"
        :loading="saving"
        :disabled="!!nameError"
        @click="confirmSave"
      />
    </template>
  </UModal>

  <UModal
    v-model:open="browseOpen"
    :title="t('workflowFiles.chooseFolderTitle')"
    :description="t('workflowFiles.chooseFolderDescription')"
  >
    <template #body>
      <WorkflowFileBrowser
        v-model:dir="browseDir"
        source="local"
        mode="directories"
      />
    </template>
    <template #footer="{ close }">
      <UButton
        color="neutral"
        variant="outline"
        :label="t('workflowFiles.cancel')"
        @click="close"
      />
      <UButton
        color="primary"
        :label="t('workflowFiles.selectFolder')"
        @click="chooseFolder"
      />
    </template>
  </UModal>
</template>
