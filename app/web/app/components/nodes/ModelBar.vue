<script setup lang="ts">
import type { EditorFileItem } from '~~/cms-layer/app/utils/editor-providers'
import type { ModelFile } from '~/stores/flow'
import { DEV_FILES_LABEL } from '#shared/types/workflow-files'
import { useFlowStore } from '~/stores/flow'

// Keep in sync with the runner validator:
// app/runner/src/rcc4all_runner/workflow/model.py (MODEL_SLUG_PATTERN).
const MODEL_SLUG_RE = /^[a-z0-9][a-z0-9-_]*$/

const { t, locale } = useI18n()
const store = useFlowStore()
const cmsEnabled = useCmsEnabled()

const hasActiveSource = computed(() => !cmsEnabled || store.cmsProject !== null)

const isOpen = ref(false)
const query = ref('')
const sourceFiles = ref<EditorFileItem[]>([])
const loadingFiles = ref(false)
const loadFilesError = ref('')
const selectedItem = ref<EditorFileItem | null>(null)
const isMain = ref(false)
const nameInput = ref('')
const error = ref('')
const adding = ref(false)
// Empty when adding a new model; the slug being replaced otherwise.
const editingSlug = ref('')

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
  return path || t('library.noFileAssigned')
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024)
    return `${bytes} B`
  if (bytes < 1024 * 1024)
    return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime()))
    return ''
  return new Intl.DateTimeFormat(locale.value, { dateStyle: 'short' }).format(date)
}

function itemSubtitle(item: EditorFileItem): string {
  if (item.revisionNumber === undefined)
    return item.subtitle ?? ''
  const parts = [`Rev ${item.revisionNumber}`]
  if (item.createdAt)
    parts.push(formatDate(item.createdAt))
  if (item.fileSize !== undefined)
    parts.push(formatFileSize(item.fileSize))
  if (item.subtitle)
    parts.push(item.subtitle)
  return parts.join(' · ')
}

function revisionMeta(path: string): string {
  const info = store.cmsRevisionInfo[path]
  if (!info)
    return ''
  return `Rev ${info.number} · ${formatDate(info.createdAt)}`
}

// The reserved `main` slot is pinned to the left; added models follow it.
const orderedFiles = computed(() => [
  ...store.files.filter(file => file.slug === 'main'),
  ...store.files.filter(file => file.slug !== 'main'),
])

async function fetchSourceFiles() {
  if (!hasActiveSource.value) {
    sourceFiles.value = []
    loadFilesError.value = ''
    return
  }

  loadingFiles.value = true
  loadFilesError.value = ''
  try {
    if (cmsEnabled) {
      sourceFiles.value = await listCmsEditorFiles(store.cmsProject!.id, 'ifc')
    }
    else {
      const result = await $fetch<{ files: string[] }>('/api/dev-files')
      sourceFiles.value = (result?.files ?? [])
        .filter(file => file.toLowerCase().endsWith('.ifc'))
        .map(file => ({
          key: file,
          ref: file,
          label: file,
          subtitle: DEV_FILES_LABEL,
        }))
    }
  }
  catch (cause: unknown) {
    sourceFiles.value = []
    loadFilesError.value = cause instanceof Error ? cause.message : t('modelBar.loadFilesFailed')
  }
  finally {
    loadingFiles.value = false
  }
}

function open() {
  // The first assigned file defaults to main; later files default to a named
  // slot. The main slot always exists as an (empty) placeholder, so "first
  // file" means the main slot has not been assigned a path yet.
  editingSlug.value = ''
  isMain.value = !store.files.find(file => file.slug === 'main')?.path
  nameInput.value = isMain.value ? 'main' : ''
  query.value = ''
  selectedItem.value = null
  error.value = ''
  isOpen.value = true
  fetchSourceFiles()
}

function openReplace(file: ModelFile) {
  editingSlug.value = file.slug
  isMain.value = file.slug === 'main'
  nameInput.value = file.slug
  query.value = ''
  const pinnedRevId = store.cmsRevisionIds[file.path]
  selectedItem.value = file.path
    ? {
        key: pinnedRevId !== undefined ? String(pinnedRevId) : file.path,
        ref: file.path,
        label: fileDisplayLabel(file.path),
        hash: file.hash,
        cmsRevisionId: pinnedRevId,
      }
    : null
  error.value = ''
  isOpen.value = true
  fetchSourceFiles()
}

function onMainChange(value: boolean | 'indeterminate') {
  isMain.value = value === true
  if (isMain.value)
    nameInput.value = 'main'
}

function isItemSelected(item: EditorFileItem): boolean {
  return selectedItem.value?.key === item.key
}

function selectItem(item: EditorFileItem) {
  selectedItem.value = item
  error.value = ''
}

async function resolveHash(item: EditorFileItem): Promise<string> {
  if (item.hash)
    return item.hash
  if (cmsEnabled)
    return ''
  try {
    const result = await $fetch<{ hash: string }>('/api/dev-file-hash', {
      query: { name: item.ref },
    })
    return result?.hash ?? ''
  }
  catch {
    return ''
  }
}

async function confirm() {
  error.value = ''
  if (!selectedItem.value?.ref) {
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
    const item = selectedItem.value
    const hash = await resolveHash(item)
    if (item.cmsRevisionId !== undefined) {
      store.setCmsRevisionId(item.ref, item.cmsRevisionId)
    }
    else {
      store.clearCmsRevisionId(item.ref)
    }
    store.addFile({ slug, path: item.ref, hash })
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
      class="flex h-16 shrink-0 items-center gap-2 rounded-xl border border-default bg-default px-3"
      :class="file.path ? 'w-64' : 'w-72 border-dashed'"
    >
      <div class="flex size-9 shrink-0 items-center justify-center rounded-lg bg-elevated">
        <Icon :name="file.path ? 'i-lucide-file' : 'i-lucide-file-plus'" class="size-4 text-muted" />
      </div>
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-medium text-highlighted">
          {{ modelLabel(file.slug) }}
        </p>
        <template v-if="file.path">
          <p class="truncate text-xs text-muted" :title="file.path">
            {{ fileDisplayLabel(file.path) }}
          </p>
          <p v-if="revisionMeta(file.path)" class="truncate text-xs text-muted">
            {{ revisionMeta(file.path) }}
          </p>
        </template>
        <p v-else class="truncate text-xs text-muted">
          {{ t('modelBar.emptyMainHint') }}
        </p>
      </div>
      <div v-if="file.path" class="flex shrink-0 flex-col items-center gap-1">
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
      <UButton
        v-else
        color="primary"
        variant="soft"
        size="xs"
        icon="i-lucide-plus"
        :label="t('modelBar.chooseMain')"
        :title="t('modelBar.chooseMain')"
        @click="open"
      />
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
        <UFormField :label="t('modelBar.fileLabel')">
          <div v-if="!hasActiveSource" class="rounded-lg border border-dashed border-default bg-surface/50 px-4 py-6 text-center text-sm text-muted">
            {{ t('modelBar.noActiveSource') }}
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
                  :key="file.key"
                  type="button"
                  class="flex items-center gap-2 px-3 py-2 text-left text-sm transition-colors hover:bg-elevated"
                  :class="isItemSelected(file) ? 'bg-primary/10 font-medium text-primary' : 'text-default'"
                  @click="selectItem(file)"
                >
                  <Icon name="i-lucide-file" class="size-4 shrink-0 text-muted" />
                  <span class="min-w-0 flex-1">
                    <span class="block truncate">{{ file.label }}</span>
                    <span v-if="itemSubtitle(file)" class="block truncate text-xs text-muted">
                      {{ itemSubtitle(file) }}
                    </span>
                  </span>
                  <Icon
                    v-if="isItemSelected(file)"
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
        @click="confirm"
      />
    </template>
  </UModal>
</template>
