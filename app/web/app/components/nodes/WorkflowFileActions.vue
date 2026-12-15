<script setup lang="ts">
import type { WorkflowStorageProvider } from '#shared/contracts/editor-sources'
import type { WorkflowPayload } from '#shared/types/workflow-files'
import { DEFAULT_WORKFLOW_DIR, WORKFLOW_FILE_EXTENSION } from '#shared/types/workflow-files'
import { parentDirectory } from '#shared/utils/posix-paths'
import WorkflowFileBrowser from '~/components/nodes/WorkflowFileBrowser.vue'
import {
  isWorkflowFileConflict,
  workflowFileErrorMessage,
} from '~/composables/useWorkflowFiles'
import { useWorkflowSaveForm } from '~/composables/useWorkflowSaveForm'
import { useWorkflowWarnings } from '~/composables/useWorkflowWarnings'
import { useFlowStore } from '~/stores/flow'

const emit = defineEmits<{
  loaded: []
}>()

const store = useFlowStore()
const { hasNodes } = storeToRefs(store)
const { t } = useI18n()
const toast = useToast()
const { getWorkflowProviders } = useEditorSources()
const { warnings } = useWorkflowWarnings()

const availableProviders = computed(() => getWorkflowProviders(store.sourceContext))
const activeLoadProviderId = ref('')
const activeSaveProviderId = ref('')

const activeLoadProvider = computed<WorkflowStorageProvider | undefined>(() =>
  availableProviders.value.find(provider => provider.id === activeLoadProviderId.value)
  ?? availableProviders.value[0],
)

const activeSaveProvider = computed<WorkflowStorageProvider | undefined>(() =>
  availableProviders.value.find(provider => provider.id === activeSaveProviderId.value)
  ?? availableProviders.value[0],
)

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
  supportsDirectories: () => activeSaveProvider.value?.supportsDirectories === true,
  defaultDir: () => activeSaveProvider.value?.defaultDir ?? DEFAULT_WORKFLOW_DIR,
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

const isVersionedSaveProvider = computed(() => activeSaveProvider.value?.versioned === true)

const saveOpen = ref(false)
const saving = ref(false)
const saveRefreshToken = ref(0)
const browseOpen = ref(false)
const browseDir = ref(DEFAULT_WORKFLOW_DIR)

const hasMainModel = computed(() =>
  store.files.some(file => file.slug === 'main' && !!file.path),
)

const warningCount = computed(() => warnings.value.length)

function isValidWorkflowJson(value: unknown): value is WorkflowPayload {
  if (!value || typeof value !== 'object' || Array.isArray(value))
    return false
  const candidate = value as Record<string, unknown>
  if (!Array.isArray(candidate.nodes) || !Array.isArray(candidate.edges))
    return false
  if (candidate.files !== undefined && !Array.isArray(candidate.files))
    return false
  return true
}

function resolveDefaultProviderId(): string {
  const contextSourceId = store.sourceContext?.sourceId
  if (contextSourceId && availableProviders.value.some(provider => provider.id === contextSourceId))
    return contextSourceId
  if (
    store.activeWorkflowSourceId
    && availableProviders.value.some(provider => provider.id === store.activeWorkflowSourceId)
  ) {
    return store.activeWorkflowSourceId
  }
  return availableProviders.value[0]?.id ?? ''
}

function activeDirectory(provider?: WorkflowStorageProvider): string {
  if (!provider?.supportsDirectories)
    return ''
  if (store.activeWorkflowPath && !store.activeWorkflowPath.includes(':'))
    return parentDirectory(store.activeWorkflowPath) ?? ''
  return provider.defaultDir ?? DEFAULT_WORKFLOW_DIR
}

function openLoad() {
  activeLoadProviderId.value = resolveDefaultProviderId()
  selectedPath.value = ''
  importedFileName.value = ''
  importedWorkflow.value = null
  loadError.value = ''
  loadDir.value = activeDirectory(activeLoadProvider.value)
  loadRefreshToken.value += 1
  loadOpen.value = true
}

function selectLoadProvider(providerId: string) {
  if (activeLoadProviderId.value === providerId)
    return
  activeLoadProviderId.value = providerId
  selectedPath.value = ''
  importedFileName.value = ''
  importedWorkflow.value = null
  loadError.value = ''
  loadDir.value = activeDirectory(activeLoadProvider.value)
  loadRefreshToken.value += 1
}

function openSave() {
  activeSaveProviderId.value = resolveDefaultProviderId()
  resetSaveForm()
  saveRefreshToken.value += 1
  saveOpen.value = true
}

function selectSaveProvider(providerId: string) {
  if (activeSaveProviderId.value === providerId)
    return
  activeSaveProviderId.value = providerId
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
    if (!isValidWorkflowJson(parsed)) {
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
  if (activeLoadProvider.value?.mode === 'browser-file')
    return Boolean(importedWorkflow.value)
  return Boolean(selectedPath.value)
})

async function confirmLoad() {
  const provider = activeLoadProvider.value
  if (!provider)
    return

  if (provider.mode === 'browser-file') {
    if (!importedWorkflow.value)
      return
    store.hydrate(importedWorkflow.value)
    store.setActiveWorkflowPath(importedFileName.value || null)
    store.setActiveWorkflowSourceId(provider.id)
    loadOpen.value = false
    emit('loaded')
    toast.add({
      title: t('workflowFiles.loaded'),
      description: importedFileName.value,
      color: 'success',
    })
    return
  }

  if (!selectedPath.value || !provider.load)
    return

  loadingFile.value = true
  loadError.value = ''
  try {
    const result = await provider.load(selectedPath.value, store.sourceContext)
    store.hydrate(result.workflow)
    store.setActiveWorkflowPath(result.label)
    store.setActiveWorkflowSourceId(provider.id)
    loadOpen.value = false
    emit('loaded')
    toast.add({
      title: t('workflowFiles.loaded'),
      description: result.label,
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
  const provider = activeSaveProvider.value
  if (!provider)
    return

  if (nameError.value) {
    saveError.value = nameError.value
    return
  }

  if (provider.mode === 'browser-file') {
    const filename = `${normalizedName.value}${WORKFLOW_FILE_EXTENSION}`
    downloadWorkflowJson(filename)
    store.setActiveWorkflowPath(filename)
    store.setActiveWorkflowSourceId(provider.id)
    store.markWorkflowSaved()
    saveOpen.value = false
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
  if (!provider.save)
    return

  saving.value = true
  saveError.value = ''
  try {
    const result = await provider.save({
      ref: targetPath.value,
      workflow: store.exportWorkflow(),
      overwrite: overwrite.value,
      context: store.sourceContext,
    })
    store.setActiveWorkflowPath(result.label)
    store.setActiveWorkflowSourceId(provider.id)
    store.markWorkflowSaved()
    saveOpen.value = false
    const description = result.revisionNumber
      ? `${result.label} (Rev ${result.revisionNumber})`
      : result.label
    toast.add({
      title: t('workflowFiles.saved'),
      description,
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
        class="size-2 shrink-0 rounded-full bg-warning"
        :aria-label="t('workflowFiles.unsavedChanges')"
      />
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
        <div v-if="availableProviders.length > 1" class="flex flex-wrap gap-2">
          <UButton
            v-for="provider in availableProviders"
            :key="provider.id"
            size="xs"
            :icon="provider.icon"
            :label="t(provider.labelKey)"
            :color="activeLoadProvider?.id === provider.id ? 'primary' : 'neutral'"
            :variant="activeLoadProvider?.id === provider.id ? 'soft' : 'outline'"
            @click="selectLoadProvider(provider.id)"
          />
        </div>

        <UAlert
          v-if="hasNodes"
          color="warning"
          variant="subtle"
          :title="t('workflowFiles.replaceWarning')"
        />

        <div v-if="activeLoadProvider?.mode === 'browser-file'" class="space-y-3">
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
          v-else-if="activeLoadProvider"
          v-model:dir="loadDir"
          :provider="activeLoadProvider"
          :context="store.sourceContext"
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
        <div v-if="availableProviders.length > 1" class="flex flex-wrap gap-2">
          <UButton
            v-for="provider in availableProviders"
            :key="provider.id"
            size="xs"
            :icon="provider.icon"
            :label="t(provider.labelKey)"
            :color="activeSaveProvider?.id === provider.id ? 'primary' : 'neutral'"
            :variant="activeSaveProvider?.id === provider.id ? 'soft' : 'outline'"
            @click="selectSaveProvider(provider.id)"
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

        <template v-if="activeSaveProvider?.mode === 'browse'">
          <UFormField
            v-if="activeSaveProvider.supportsDirectories"
            :label="t('workflowFiles.folderLabel')"
            :hint="t('workflowFiles.folderHint')"
          >
            <div class="flex gap-2">
              <UInput
                v-model="saveDir"
                :placeholder="activeSaveProvider.defaultDir ?? DEFAULT_WORKFLOW_DIR"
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

          <p v-if="activeSaveProvider.rootLabel" class="truncate font-mono text-xs text-muted">
            {{ activeSaveProvider.rootLabel }}/{{ targetPath }}
          </p>
        </template>

        <p v-else class="text-xs text-muted">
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

        <div v-if="activeSaveProvider?.mode === 'browse'" class="space-y-2">
          <div>
            <p class="text-sm font-medium text-default">
              {{ t('workflowFiles.existingFiles') }}
            </p>
            <p class="text-xs text-muted">
              {{ isVersionedSaveProvider ? t('workflowFiles.existingFilesVersionedHint') : t('workflowFiles.existingFilesHint') }}
            </p>
          </div>
          <WorkflowFileBrowser
            v-model:dir="saveDir"
            :provider="activeSaveProvider"
            :context="store.sourceContext"
            mode="files"
            :selected="selectedExistingPath"
            :refresh-token="saveRefreshToken"
            :latest-only="true"
            @select="selectExistingFile"
          />
        </div>

        <UAlert v-if="saveError" color="error" :title="saveError" />
        <UAlert
          v-else-if="overwrite && activeSaveProvider?.mode === 'browse'"
          :color="isVersionedSaveProvider ? 'info' : 'warning'"
          variant="subtle"
          :title="isVersionedSaveProvider ? t('workflowFiles.newRevisionHint') : t('workflowFiles.overwriteHint')"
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
        :label="activeSaveProvider?.mode === 'browser-file'
          ? t('workflowFiles.download')
          : (overwrite
            ? (isVersionedSaveProvider ? t('workflowFiles.saveNewRevision') : t('workflowFiles.overwrite'))
            : t('workflowFiles.save'))"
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
        :provider="activeSaveProvider"
        :context="store.sourceContext"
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
