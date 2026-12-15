<script setup lang="ts">
import type { EditorFileDescriptor, EditorFileSource } from '#shared/contracts/editor-sources'
import type { SchemaNodeType } from '~/schemas'
import { LOCAL_DISK_SOURCE_ID } from '~/composables/useEditorSources'
import { useScopedNode } from '~/composables/useScopedNode'
import { useFlowStore } from '~/stores/flow'

type IdsCheckerNode = SchemaNodeType<'ids_checker'>

interface Props {
  node: IdsCheckerNode
}

const props = defineProps<Props>()

const node = useScopedNode<IdsCheckerNode>(props.node.id)
const store = useFlowStore()
const { t } = useI18n()
const { getFileSources, formatRefLabel } = useEditorSources()

if (!node.value.data.settings) {
  node.value.data.settings = { ids_file: '', generate_detailed_report: false, report_format: null }
}

const availableSources = computed(() => getFileSources('ids', store.sourceContext))
const activeSourceId = ref('')
const search = ref('')
const idsFiles = ref<EditorFileDescriptor[]>([])
const pending = ref(false)
const loadError = ref('')
const uploading = ref(false)
const uploadError = ref('')
const uploadInputRef = ref<HTMLInputElement | null>(null)

const activeSource = computed<EditorFileSource | undefined>(() =>
  availableSources.value.find(source => source.id === activeSourceId.value) ?? availableSources.value[0],
)

const isLocalDiskSource = computed(() => activeSource.value?.id === LOCAL_DISK_SOURCE_ID)

const selectedFileRef = computed(() => node.value.data?.settings?.ids_file ?? '')
const selectedFileLabel = computed(() => {
  const refValue = selectedFileRef.value
  if (!refValue)
    return ''
  return store.getFileDisplayLabel(refValue) ?? formatRefLabel(refValue)
})

const filteredFiles = computed(() => {
  const query = search.value.trim().toLowerCase()
  if (!query)
    return idsFiles.value
  return idsFiles.value.filter(file =>
    file.label.toLowerCase().includes(query)
    || file.ref.toLowerCase().includes(query),
  )
})

async function refresh() {
  const source = activeSource.value
  if (!source?.listFiles) {
    idsFiles.value = []
    loadError.value = ''
    return
  }

  pending.value = true
  loadError.value = ''
  try {
    idsFiles.value = await source.listFiles('ids', store.sourceContext)
  }
  catch (cause: unknown) {
    idsFiles.value = []
    loadError.value = cause instanceof Error ? cause.message : t('node.idsChecker.fileList.loadFailed')
  }
  finally {
    pending.value = false
  }
}

watch(
  [availableSources, () => store.sourceContext?.contextId],
  () => {
    const contextSourceId = store.sourceContext?.sourceId
    if (
      !activeSourceId.value
      || !availableSources.value.some(source => source.id === activeSourceId.value)
    ) {
      if (contextSourceId && availableSources.value.some(source => source.id === contextSourceId))
        activeSourceId.value = contextSourceId
      else
        activeSourceId.value = availableSources.value[0]?.id ?? ''
    }
    refresh()
  },
  { immediate: true },
)

function selectSource(sourceId: string) {
  if (activeSourceId.value === sourceId)
    return
  activeSourceId.value = sourceId
  search.value = ''
  uploadError.value = ''
  refresh()
}

function clearSelection() {
  node.value.data.settings!.ids_file = ''
}

function descriptorKey(descriptor: EditorFileDescriptor): string {
  return descriptor.id ?? descriptor.ref
}

function isFileSelected(descriptor: EditorFileDescriptor): boolean {
  if (selectedFileRef.value !== descriptor.ref)
    return false
  const currentBinding = store.fileBindings[descriptor.ref]
  const revId = descriptor.executionBinding?.cmsRevisionId
  if (revId !== undefined && currentBinding?.cmsRevisionId !== undefined) {
    return currentBinding.cmsRevisionId === revId
  }
  return true
}

function selectFile(descriptor: EditorFileDescriptor) {
  if (descriptor.label && descriptor.label !== descriptor.ref) {
    store.setFileDisplayLabel(descriptor.ref, descriptor.label)
  }
  if (descriptor.executionBinding) {
    store.setFileBinding(descriptor.ref, descriptor.executionBinding)
  }
  else {
    store.clearFileBinding(descriptor.ref)
  }
  node.value.data.settings!.ids_file = descriptor.ref
}

function triggerUpload() {
  uploadInputRef.value?.click()
}

async function handleFileUpload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !activeSource.value?.uploadLocalFile)
    return

  uploading.value = true
  uploadError.value = ''
  try {
    const uploaded = await activeSource.value.uploadLocalFile('ids', file, store.sourceContext)
    selectFile(uploaded)
  }
  catch (cause: unknown) {
    uploadError.value = cause instanceof Error ? cause.message : t('node.idsChecker.fileList.uploadFailed')
  }
  finally {
    uploading.value = false
  }
}

const reportFormat = computed({
  get: () => node.value.data.settings!.report_format || undefined,
  set: (val: string | undefined) => {
    node.value.data.settings!.report_format = (val as 'json' | 'html' | 'bcf') || null
  },
})
</script>

<template>
  <div class="flex flex-col gap-4">
    <div class="px-2">
      <div class="text-sm font-bold text-slate-800 uppercase tracking-wide">
        {{ t('node.idsChecker.title') }}
      </div>
      <p class="mt-1 text-sm text-slate-500">
        {{ t('node.idsChecker.description') }}
      </p>
    </div>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-500">
        {{ t('node.idsChecker.selectedFile.label') }}
      </label>
      <div class="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
        <Icon name="i-lucide-file-check" class="size-4 text-slate-400" />
        <span class="flex-1 truncate" :title="selectedFileRef || undefined">
          {{ selectedFileLabel || t('node.idsChecker.selectedFile.placeholder') }}
        </span>
        <UButton
          v-if="selectedFileRef"
          color="neutral"
          variant="ghost"
          size="xs"
          :label="t('node.idsChecker.selectedFile.clear')"
          @click="clearSelection"
        />
      </div>
    </div>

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

    <div v-if="activeSource?.uploadLocalFile" class="flex flex-col gap-2">
      <input
        ref="uploadInputRef"
        type="file"
        accept=".ids"
        class="hidden"
        @change="handleFileUpload"
      >
      <div class="flex flex-col items-center gap-2 rounded-lg border border-dashed border-slate-300 bg-slate-50 px-3 py-4 text-center">
        <UIcon name="i-lucide-upload" class="size-5 text-slate-400" />
        <p class="text-xs text-slate-500">
          {{ t('node.idsChecker.fileList.uploadHint') }}
        </p>
        <UButton
          color="primary"
          variant="soft"
          size="sm"
          icon="i-lucide-folder-open"
          :label="t('node.idsChecker.fileList.chooseLocalFile')"
          :loading="uploading"
          @click="triggerUpload"
        />
      </div>
      <UAlert v-if="uploadError" color="error" :title="uploadError" />
    </div>

    <template v-else>
      <div class="flex flex-col gap-2">
        <label class="text-xs font-semibold uppercase tracking-tight text-slate-500">
          {{ t('node.idsChecker.search.label') }}
        </label>
        <UInput
          v-model="search"
          icon="i-lucide-search"
          :placeholder="t('node.idsChecker.search.placeholder')"
        />
      </div>

      <div v-if="loadError" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
        <p>{{ loadError }}</p>
        <UButton
          color="error"
          variant="ghost"
          size="sm"
          :label="t('node.idsChecker.fileList.retry')"
          class="mt-2"
          @click="refresh()"
        />
      </div>

      <div v-else class="flex flex-col gap-2">
        <div class="max-h-80 overflow-y-auto rounded-lg border border-slate-200 bg-white p-2">
          <div v-if="pending" class="px-2 py-3 text-sm text-slate-500">
            {{ t('node.idsChecker.fileList.loading') }}
          </div>

          <div v-else-if="!idsFiles.length" class="px-2 py-3 text-sm text-slate-500">
            <template v-if="isLocalDiskSource">
              {{ t('node.idsChecker.fileList.noFiles') }}<br>
              {{ t('node.idsChecker.fileList.noFilesHint') }} <span class="font-mono text-slate-700">web/.dev-files</span>
            </template>
            <template v-else>
              {{ t('node.idsChecker.fileList.noSourceFiles') }}<br>
              {{ t('node.idsChecker.fileList.noSourceFilesHint') }}
            </template>
          </div>

          <div v-else-if="!filteredFiles.length" class="px-2 py-3 text-sm text-slate-500">
            {{ t('node.idsChecker.fileList.noMatches') }}
          </div>

          <div v-else class="flex flex-col gap-2">
            <UButton
              v-for="file in filteredFiles"
              :key="descriptorKey(file)"
              color="neutral"
              :variant="isFileSelected(file) ? 'soft' : 'ghost'"
              block
              class="justify-start truncate"
              @click="selectFile(file)"
            >
              <span class="truncate">{{ file.label }}</span>
            </UButton>
          </div>
        </div>
      </div>
    </template>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-500">
        {{ t('node.idsChecker.report.detailedLabel') }}
      </label>
      <UCheckbox
        v-model="node.data.settings!.generate_detailed_report"
        :label="t('node.idsChecker.report.detailedHelp')"
        :help="t('node.idsChecker.report.detailedHint')"
      />
    </div>

    <div v-if="node.data.settings?.generate_detailed_report" class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-500">
        {{ t('node.idsChecker.report.formatLabel') }}
      </label>
      <USelect
        v-model="reportFormat"
        :items="[
          { value: 'json', label: 'JSON' },
          { value: 'html', label: 'HTML' },
          { value: 'bcf', label: 'BCF 3.0' },
        ]"
        value-key="value"
        label-key="label"
        :placeholder="t('node.idsChecker.report.formatPlaceholder')"
      />
      <p class="text-xs text-slate-500">
        {{ t('node.idsChecker.report.formatHint') }} <code class="font-mono">ids_report-{timestamp}.{{ node.data.settings?.report_format }}</code> (JSON/HTML) bzw. <code class="font-mono">ids_bcf-{timestamp}.bcf</code> (BCF) <code class="font-mono">web/.dev-files</code>.
      </p>
    </div>
  </div>
</template>
