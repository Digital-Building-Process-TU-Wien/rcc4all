<script setup lang="ts">
import type { EditorFileDescriptor, EditorFileSource } from '#shared/contracts/editor-sources'
import type { ModelFile } from '~/stores/flow'
import { useFlowStore } from '~/stores/flow'

// Keep in sync with the runner validator:
// app/runner/src/rcc4all_runner/workflow/model.py (MODEL_SLUG_PATTERN).
const MODEL_SLUG_RE = /^[a-z0-9][a-z0-9-_]*$/

const { t } = useI18n()
const store = useFlowStore()
const { getFileSources, formatRefLabel } = useEditorSources()

const availableSources = computed(() => getFileSources('ifc', store.sourceContext))
const activeSourceId = ref('')

const activeSource = computed<EditorFileSource | undefined>(() =>
  availableSources.value.find(source => source.id === activeSourceId.value) ?? availableSources.value[0],
)

const isOpen = ref(false)
const query = ref('')
const sourceFiles = ref<EditorFileDescriptor[]>([])
const loadingFiles = ref(false)
const loadFilesError = ref('')
const uploading = ref(false)
const selectedDescriptor = ref<EditorFileDescriptor | null>(null)
const isMain = ref(false)
const nameInput = ref('')
const error = ref('')
const adding = ref(false)
// Empty when adding a new model; the slug being replaced otherwise.
const editingSlug = ref('')
const uploadInputRef = ref<HTMLInputElement | null>(null)

const isEditing = computed(() => editingSlug.value !== '')

const filteredFiles = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q)
    return sourceFiles.value
  return sourceFiles.value.filter(file =>
    file.label.toLowerCase().includes(q)
    || file.ref.toLowerCase().includes(q)
    || (file.subtitle?.toLowerCase().includes(q) ?? false),
  )
})

function modelLabel(slug: string): string {
  return slug === 'main' ? t('library.modelMain') : slug
}

function fileDisplayLabel(path: string): string {
  if (!path)
    return t('library.noFileAssigned')
  return store.getFileDisplayLabel(path) ?? formatRefLabel(path)
}

// The reserved `main` slot is pinned to the left; added models follow it.
const orderedFiles = computed(() => [
  ...store.files.filter(file => file.slug === 'main'),
  ...store.files.filter(file => file.slug !== 'main'),
])

function resolveDefaultSourceId(): string {
  const contextSourceId = store.sourceContext?.sourceId
  if (contextSourceId && availableSources.value.some(source => source.id === contextSourceId))
    return contextSourceId
  return availableSources.value[0]?.id ?? ''
}

async function fetchSourceFiles() {
  const source = activeSource.value
  if (!source?.listFiles) {
    sourceFiles.value = []
    loadFilesError.value = ''
    return
  }

  loadingFiles.value = true
  loadFilesError.value = ''
  try {
    sourceFiles.value = await source.listFiles('ifc', store.sourceContext)
  }
  catch (cause: unknown) {
    sourceFiles.value = []
    loadFilesError.value = cause instanceof Error ? cause.message : t('modelBar.loadFilesFailed')
  }
  finally {
    loadingFiles.value = false
  }
}

function selectSource(sourceId: string) {
  if (activeSourceId.value === sourceId)
    return
  activeSourceId.value = sourceId
  selectedDescriptor.value = null
  query.value = ''
  error.value = ''
  fetchSourceFiles()
}

function open() {
  // The first assigned file defaults to main; later files default to a named
  // slot. The main slot always exists as an (empty) placeholder, so "first
  // file" means the main slot has not been assigned a path yet.
  editingSlug.value = ''
  isMain.value = !store.files.find(file => file.slug === 'main')?.path
  nameInput.value = isMain.value ? 'main' : ''
  query.value = ''
  selectedDescriptor.value = null
  error.value = ''
  activeSourceId.value = resolveDefaultSourceId()
  isOpen.value = true
  fetchSourceFiles()
}

function openReplace(file: ModelFile) {
  editingSlug.value = file.slug
  isMain.value = file.slug === 'main'
  nameInput.value = file.slug
  query.value = ''
  selectedDescriptor.value = file.path
    ? { ref: file.path, label: fileDisplayLabel(file.path), hash: file.hash }
    : null
  error.value = ''
  activeSourceId.value = resolveDefaultSourceId()
  isOpen.value = true
  fetchSourceFiles()
}

function onMainChange(value: boolean | 'indeterminate') {
  isMain.value = value === true
  if (isMain.value)
    nameInput.value = 'main'
}

function descriptorKey(descriptor: EditorFileDescriptor): string {
  return descriptor.id ?? descriptor.ref
}

function isDescriptorSelected(descriptor: EditorFileDescriptor): boolean {
  if (!selectedDescriptor.value)
    return false
  return descriptorKey(selectedDescriptor.value) === descriptorKey(descriptor)
}

function selectDescriptor(descriptor: EditorFileDescriptor) {
  selectedDescriptor.value = descriptor
  error.value = ''
}

function triggerLocalUpload() {
  uploadInputRef.value?.click()
}

async function handleLocalFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !activeSource.value?.uploadLocalFile)
    return

  uploading.value = true
  error.value = ''
  try {
    const uploaded = await activeSource.value.uploadLocalFile('ifc', file, store.sourceContext)
    selectedDescriptor.value = uploaded
  }
  catch (cause: unknown) {
    error.value = cause instanceof Error ? cause.message : t('modelBar.uploadFailed')
  }
  finally {
    uploading.value = false
  }
}

async function resolveHash(descriptor: EditorFileDescriptor): Promise<string> {
  if (descriptor.hash)
    return descriptor.hash
  if (!activeSource.value?.hashFile)
    return ''
  try {
    return await activeSource.value.hashFile(descriptor.ref, store.sourceContext)
  }
  catch {
    return ''
  }
}

async function confirm() {
  error.value = ''
  if (!selectedDescriptor.value?.ref) {
    error.value = t('modelBar.fileRequired')
    return
  }

  let slug: string
  if (isEditing.value) {
    // Replacing a slot keeps its slug; only the file changes.
    slug = editingSlug.value
  }
  else {
    slug = isMain.value ? 'main' : nameInput.value.trim()
    if (!isMain.value) {
      if (!MODEL_SLUG_RE.test(slug)) {
        error.value = t('library.invalidModelSlug')
        return
      }
      if (store.files.some(file => file.slug === slug)) {
        error.value = t('library.duplicateModelSlug', { slug })
        return
      }
    }
  }

  adding.value = true
  try {
    const descriptor = selectedDescriptor.value
    const hash = await resolveHash(descriptor)
    if (descriptor.label && descriptor.label !== descriptor.ref) {
      store.setFileDisplayLabel(descriptor.ref, descriptor.label)
    }
    if (descriptor.executionBinding) {
      store.setFileBinding(descriptor.ref, descriptor.executionBinding)
    }
    else {
      store.clearFileBinding(descriptor.ref)
    }
    store.addFile({ slug, path: descriptor.ref, hash })
    isOpen.value = false
  }
  finally {
    adding.value = false
  }
}
</script>

<template>
  <div class="flex h-20 w-full items-center gap-3 overflow-x-auto px-6">
    <div
      v-for="file in orderedFiles"
      :key="file.slug"
      class="flex h-16 w-64 shrink-0 items-center gap-2 rounded-xl border border-default bg-default px-3"
    >
      <div class="flex size-9 shrink-0 items-center justify-center rounded-lg bg-elevated">
        <Icon name="i-lucide-file" class="size-4 text-muted" />
      </div>
      <div class="min-w-0 flex-1">
        <p class="flex items-center gap-1.5 text-sm text-highlighted">
          <span class="truncate font-medium">{{ modelLabel(file.slug) }}</span>
          <UBadge
            v-if="file.slug === 'main'"
            color="primary"
            variant="subtle"
            size="xs"
          >
            {{ t('library.mainBadge') }}
          </UBadge>
        </p>
        <p class="truncate text-xs text-muted" :title="file.path || undefined">
          {{ fileDisplayLabel(file.path) }}
        </p>
      </div>
      <div class="flex shrink-0 flex-col items-center gap-1">
        <UButton
          color="neutral"
          variant="ghost"
          icon="i-lucide-trash-2"
          size="xs"
          :title="file.slug === 'main' ? t('modelBar.removeFile') : t('library.removeModel')"
          @click="store.removeFile(file.slug)"
        />
        <UButton
          color="neutral"
          variant="ghost"
          icon="i-lucide-refresh-cw"
          size="xs"
          :title="t('modelBar.replace')"
          @click="openReplace(file)"
        />
      </div>
    </div>

    <button
      type="button"
      class="group flex h-16 w-56 shrink-0 flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed border-default bg-default/60 transition-colors hover:border-primary/60 hover:bg-primary/5"
      @click="open"
    >
      <Icon name="i-lucide-plus" class="size-6 text-muted transition-colors group-hover:text-primary" />
      <span class="text-sm font-medium text-muted transition-colors group-hover:text-primary">
        {{ t('modelBar.addModel') }}
      </span>
    </button>
  </div>

  <UModal
    v-model:open="isOpen"
    :title="isEditing ? t('modelBar.replaceTitle') : t('modelBar.modalTitle')"
    :description="isEditing ? t('modelBar.replaceDescription') : t('modelBar.modalDescription')"
  >
    <template #body>
      <div class="space-y-4">
        <div v-if="availableSources.length > 1" class="flex flex-wrap gap-2">
          <UButton
            v-for="source in availableSources"
            :key="source.id"
            size="xs"
            :icon="source.icon"
            :label="t(source.labelKey)"
            :color="activeSource?.id === source.id ? 'primary' : 'neutral'"
            :variant="activeSource?.id === source.id ? 'soft' : 'outline'"
            @click="selectSource(source.id)"
          />
        </div>

        <UFormField :label="t('modelBar.fileLabel')">
          <div v-if="activeSource?.uploadLocalFile" class="space-y-3">
            <input
              ref="uploadInputRef"
              type="file"
              accept=".ifc"
              class="hidden"
              @change="handleLocalFileChange"
            >
            <div class="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-default bg-surface/50 px-4 py-6 text-center">
              <UIcon name="i-lucide-upload" class="size-6 text-muted" />
              <p class="text-sm text-muted">
                {{ t('modelBar.uploadHint') }}
              </p>
              <UButton
                color="primary"
                variant="soft"
                icon="i-lucide-folder-open"
                :label="t('modelBar.chooseLocalFile')"
                :loading="uploading"
                @click="triggerLocalUpload"
              />
            </div>

            <div
              v-if="selectedDescriptor"
              class="flex items-center gap-2 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2 text-sm text-highlighted"
            >
              <UIcon name="i-lucide-file-check" class="size-4 shrink-0 text-primary" />
              <span class="truncate">{{ selectedDescriptor.label }}</span>
            </div>
          </div>

          <div v-else class="flex flex-col gap-2">
            <UInput v-model="query" icon="i-lucide-search" :placeholder="t('modelBar.searchFiles')" clearable />

            <div class="max-h-64 overflow-y-auto rounded-lg border border-default bg-surface/50">
              <div
                v-if="loadingFiles"
                class="flex items-center justify-center gap-2 px-3 py-6 text-sm text-muted"
              >
                <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
                {{ t('workflowFiles.loading') }}
              </div>
              <div
                v-else-if="loadFilesError"
                class="flex flex-col items-center gap-2 px-3 py-6 text-center text-sm text-error"
              >
                <p>{{ loadFilesError }}</p>
                <UButton
                  size="xs"
                  color="neutral"
                  variant="ghost"
                  :label="t('workflowFiles.retry')"
                  @click="fetchSourceFiles"
                />
              </div>
              <div
                v-else-if="!filteredFiles.length"
                class="px-3 py-6 text-center text-sm text-muted"
              >
                {{ t('modelBar.noFilesFound') }}
              </div>
              <div v-else class="flex flex-col">
                <button
                  v-for="file in filteredFiles"
                  :key="descriptorKey(file)"
                  type="button"
                  class="flex items-center gap-2 px-3 py-2 text-left text-sm transition-colors hover:bg-elevated"
                  :class="isDescriptorSelected(file) ? 'bg-primary/10 font-medium text-primary' : 'text-default'"
                  @click="selectDescriptor(file)"
                >
                  <Icon name="i-lucide-file" class="size-4 shrink-0 text-muted" />
                  <span class="min-w-0 flex-1">
                    <span class="block truncate">{{ file.label }}</span>
                    <span v-if="file.subtitle" class="block truncate text-xs text-muted">
                      {{ file.subtitle }}
                    </span>
                  </span>
                  <Icon
                    v-if="isDescriptorSelected(file)"
                    name="i-lucide-check"
                    class="ml-auto size-4 shrink-0 text-primary"
                  />
                </button>
              </div>
            </div>
          </div>
        </UFormField>

        <UFormField :label="t('modelBar.isMain')">
          <UCheckbox
            :model-value="isMain"
            :label="t('modelBar.isMainHint')"
            :disabled="isEditing"
            @update:model-value="onMainChange"
          />
        </UFormField>

        <UFormField :label="t('modelBar.nameLabel')">
          <UInput
            v-model="nameInput"
            :disabled="isMain || isEditing"
            :placeholder="t('modelBar.namePlaceholder')"
          />
        </UFormField>

        <UAlert v-if="error" color="error" :title="error" />
      </div>
    </template>
    <template #footer>
      <UButton
        color="neutral"
        variant="outline"
        :label="t('modelBar.cancel')"
        @click="isOpen = false"
      />
      <UButton
        color="primary"
        :label="isEditing ? t('modelBar.save') : t('modelBar.confirm')"
        :loading="adding"
        :disabled="uploading"
        @click="confirm"
      />
    </template>
  </UModal>
</template>
