<script setup lang="ts">
import type { EditorFileItem } from '~~/cms-layer/app/utils/editor-providers'
import type { SchemaNodeType } from '~/schemas'
import { DEV_FILES_LABEL } from '#shared/types/workflow-files'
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
const cmsEnabled = useCmsEnabled()

if (!node.value.data.settings) {
  node.value.data.settings = { ids_file: '', generate_detailed_report: false, report_format: null }
}

const hasActiveSource = computed(() => !cmsEnabled || store.cmsProject !== null)
const search = ref('')
const idsFiles = ref<EditorFileItem[]>([])
const pending = ref(false)
const loadError = ref('')

const selectedFileRef = computed(() => node.value.data?.settings?.ids_file ?? '')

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
  if (!hasActiveSource.value) {
    idsFiles.value = []
    loadError.value = ''
    return
  }

  pending.value = true
  loadError.value = ''
  try {
    if (cmsEnabled) {
      idsFiles.value = await listCmsEditorFiles(store.cmsProject!.id, 'ids')
    }
    else {
      const result = await $fetch<{ files: string[] }>('/api/ids-files')
      idsFiles.value = (result?.files ?? []).map(file => ({
        key: file,
        ref: file,
        label: file,
        subtitle: DEV_FILES_LABEL,
      }))
    }
  }
  catch (cause: unknown) {
    idsFiles.value = []
    loadError.value = cause instanceof Error ? cause.message : t('node.idsChecker.fileList.loadFailed')
  }
  finally {
    pending.value = false
  }
}

watch(() => store.cmsProject?.id, () => {
  if (import.meta.server)
    return
  void refresh()
}, { immediate: true })

function clearSelection() {
  const previous = node.value.data.settings?.ids_file
  node.value.data.settings!.ids_file = ''
  if (previous) {
    store.clearCmsRevisionId(previous)
  }
}

function isFileSelected(file: EditorFileItem): boolean {
  if (selectedFileRef.value !== file.ref)
    return false
  const pinnedRevId = store.cmsRevisionIds[file.ref]
  if (file.cmsRevisionId !== undefined && pinnedRevId !== undefined) {
    return pinnedRevId === file.cmsRevisionId
  }
  return true
}

function selectFile(file: EditorFileItem) {
  if (file.cmsRevisionId !== undefined) {
    store.setCmsRevisionId(file.ref, file.cmsRevisionId)
  }
  else {
    store.clearCmsRevisionId(file.ref)
  }
  node.value.data.settings!.ids_file = file.ref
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
          {{ selectedFileRef || t('node.idsChecker.selectedFile.placeholder') }}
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

    <div v-if="!hasActiveSource" class="rounded-lg border border-dashed border-slate-300 bg-slate-50 px-3 py-4 text-center text-xs text-slate-500">
      {{ t('node.idsChecker.fileList.noActiveSource') }}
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
            <template v-if="!cmsEnabled">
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
              :key="file.key"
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
        :description="t('node.idsChecker.report.detailedHint')"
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
