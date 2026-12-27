<script setup lang="ts">
import type { CmsFileEntryDto, CmsFileType } from '../../shared/types/cms'
import { cmsFileTypeSchema } from '../../shared/schemas/cms'

interface Props {
  open: boolean
  projectId: number
  entries: CmsFileEntryDto[]
  presetType?: CmsFileType
  presetEntry?: CmsFileEntryDto | null
}

const props = withDefaults(defineProps<Props>(), {
  presetType: 'IFC',
  presetEntry: null,
})

const emit = defineEmits<{
  'update:open': [open: boolean]
  'uploaded': [result: { entry: CmsFileEntryDto }]
}>()

const cms = useCms()
const { t } = useI18n()
const toast = useToast()

const isOpen = computed({
  get: () => props.open,
  set: (value: boolean) => emit('update:open', value),
})

const uploadType = ref<CmsFileType>('IFC')
const uploadEntryKey = ref('')
const uploadFile = ref<File | null>(null)
const uploading = ref(false)
const uploadError = ref('')

const fileTypeOptions = cmsFileTypeSchema.options.map(value => ({ value, label: value }))

const matchingEntry = computed(() => {
  const key = uploadEntryKey.value.trim()
  if (!key)
    return null
  return props.entries.find(entry => entry.entryKey === key) ?? null
})

const conflictingEntry = computed(() => {
  const entry = matchingEntry.value
  if (!entry || entry.type === uploadType.value)
    return null
  return entry
})

const isNewVersion = computed(() =>
  Boolean(matchingEntry.value && matchingEntry.value.type === uploadType.value),
)

const nextRevisionNumber = computed(() => {
  if (!isNewVersion.value || !matchingEntry.value)
    return null
  return (matchingEntry.value.latestRevision?.revisionNumber ?? 0) + 1
})

const existingKeysForType = computed(() =>
  props.entries.filter(entry => entry.type === uploadType.value).map(entry => entry.entryKey),
)

const modalTitle = computed(() =>
  isNewVersion.value ? t('projects.newVersion') : t('projects.upload'),
)

watch(
  () => [props.open, props.presetType, props.presetEntry?.id],
  () => {
    if (!props.open)
      return
    uploadType.value = props.presetEntry?.type ?? props.presetType
    uploadEntryKey.value = props.presetEntry?.entryKey ?? ''
    uploadFile.value = null
    uploadError.value = ''
  },
  { immediate: true },
)

watch(uploadType, () => {
  if (matchingEntry.value && matchingEntry.value.type !== uploadType.value) {
    uploadEntryKey.value = ''
  }
})

watch(uploadFile, (file) => {
  if (file && !props.presetEntry && !uploadEntryKey.value.trim())
    uploadEntryKey.value = file.name
})

function pickExistingKey(key: string) {
  uploadEntryKey.value = key
}

async function submitUpload() {
  if (!uploadFile.value) {
    uploadError.value = t('projects.uploadFileRequired')
    return
  }
  if (conflictingEntry.value) {
    uploadError.value = t('projects.entryTypeConflict', { key: conflictingEntry.value.entryKey })
    return
  }

  uploading.value = true
  uploadError.value = ''
  try {
    const result = await cms.uploadProjectFile(props.projectId, {
      file: uploadFile.value,
      type: uploadType.value,
      entryKey: uploadEntryKey.value.trim() || undefined,
    })
    uploadError.value = ''
    emit('uploaded', { entry: result.entry })
    isOpen.value = false
    toast.add({
      title: t('projects.uploadedToast'),
      description: `${result.entry.entryKey} (Rev ${result.entry.latestRevision?.revisionNumber ?? 1})`,
      color: 'success',
    })
  }
  catch (cause) {
    uploadError.value = localizedCmsError(cause, t('projects.uploadFailed'), t)
  }
  finally {
    uploading.value = false
  }
}
</script>

<template>
  <UModal
    v-model:open="isOpen"
    :title="modalTitle"
    :description="t('projects.uploadModalDescription')"
  >
    <template #body>
      <form class="space-y-4" @submit.prevent="submitUpload">
        <UFormField :label="t('projects.fileTypeLabel')">
          <USelect
            v-model="uploadType"
            :items="fileTypeOptions"
            value-key="value"
            label-key="label"
            class="w-full"
          />
        </UFormField>

        <UFormField :label="t('projects.entryKeyLabel')" :help="t('projects.entryKeyHint')">
          <UInput v-model="uploadEntryKey" class="w-full" :placeholder="t('projects.entryKeyPlaceholder')" />
        </UFormField>

        <div v-if="existingKeysForType.length" class="flex flex-wrap items-center gap-1.5">
          <span class="text-xs text-muted">{{ t('projects.existingEntries') }}</span>
          <UButton
            v-for="key in existingKeysForType"
            :key="key"
            size="xs"
            :color="uploadEntryKey === key ? 'primary' : 'neutral'"
            :variant="uploadEntryKey === key ? 'soft' : 'ghost'"
            :label="key"
            @click="pickExistingKey(key)"
          />
        </div>

        <UAlert
          v-if="conflictingEntry"
          color="error"
          variant="subtle"
          :title="t('projects.entryTypeConflict', { key: conflictingEntry.entryKey })"
          :description="t('projects.entryTypeConflictHint', { type: conflictingEntry.type })"
        />
        <UAlert
          v-else-if="isNewVersion && nextRevisionNumber"
          color="info"
          variant="subtle"
          :title="t('projects.newRevisionAlert', { rev: nextRevisionNumber, key: matchingEntry?.entryKey ?? '' })"
        />

        <UFormField :label="t('projects.chooseFileLabel')">
          <CmsFileDropzone
            v-model="uploadFile"
            :label="t('projects.chooseFileButton')"
            :hint="t('projects.dropFileHint')"
            :disabled="uploading"
          />
        </UFormField>

        <UAlert v-if="uploadError" color="error" variant="subtle" :title="uploadError" />
      </form>
    </template>
    <template #footer="{ close }">
      <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
      <UButton
        color="primary"
        icon="i-lucide-upload"
        :label="isNewVersion ? t('projects.uploadNewVersion') : t('projects.upload')"
        :loading="uploading"
        :disabled="!uploadFile || Boolean(conflictingEntry)"
        @click="submitUpload"
      />
    </template>
  </UModal>
</template>
