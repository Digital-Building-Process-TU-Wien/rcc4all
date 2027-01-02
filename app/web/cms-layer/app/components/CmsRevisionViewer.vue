<script setup lang="ts">
import type { CmsRevisionContentDto } from '../../shared/types/cms'

const props = withDefaults(defineProps<{
  revisionId: number | null
  showHeader?: boolean
}>(), {
  showHeader: true,
})

const cms = useCms()
const { t } = useI18n()
const toast = useToast()

const content = ref<CmsRevisionContentDto | null>(null)
const loading = ref(false)
const error = ref('')
const copied = ref(false)

const isJson = computed(() => {
  if (!content.value || content.value.kind !== 'text')
    return false
  const mime = content.value.mimeType.toLowerCase()
  const name = content.value.revision.filename.toLowerCase()
  const trimmed = (content.value.content ?? '').trimStart()
  return mime.includes('json') || name.endsWith('.json') || trimmed.startsWith('{') || trimmed.startsWith('[')
})

const displayContent = computed(() => {
  const raw = content.value?.content ?? ''
  if (isJson.value) {
    try {
      return JSON.stringify(JSON.parse(raw), null, 2)
    }
    catch {
      return raw
    }
  }
  return raw
})

async function loadRevision(revisionId: number | null) {
  content.value = null
  error.value = ''
  copied.value = false
  if (revisionId === null) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    content.value = await cms.getFileRevisionContent(revisionId)
  }
  catch (cause) {
    error.value = localizedCmsError(cause, t('viewer.loadFailed'), t)
  }
  finally {
    loading.value = false
  }
}

watch(
  () => props.revisionId,
  (revisionId) => {
    if (import.meta.server)
      return
    void loadRevision(revisionId)
  },
  { immediate: true },
)

async function copyContent() {
  if (!content.value || content.value.kind !== 'text')
    return
  try {
    await navigator.clipboard.writeText(displayContent.value)
    copied.value = true
    toast.add({ title: t('viewer.copied'), color: 'success' })
    setTimeout(() => {
      copied.value = false
    }, 2000)
  }
  catch {
    toast.add({ title: t('viewer.copyFailed'), color: 'error' })
  }
}
</script>

<template>
  <div class="space-y-3">
    <div
      v-if="showHeader && content"
      class="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-default bg-elevated/50 px-3 py-2"
    >
      <div class="min-w-0">
        <p class="truncate text-sm font-semibold text-highlighted">
          {{ content.revision.filename }}
        </p>
        <p class="text-xs text-muted">
          Rev {{ content.revision.revisionNumber }}
          · {{ formatCmsBytes(content.filesize) }}
          · {{ content.mimeType || 'application/octet-stream' }}
        </p>
      </div>
      <div class="flex shrink-0 items-center gap-2">
        <UButton
          v-if="content.kind === 'text'"
          color="neutral"
          variant="outline"
          size="xs"
          :icon="copied ? 'i-lucide-check' : 'i-lucide-copy'"
          :label="copied ? t('viewer.copied') : t('viewer.copy')"
          @click="copyContent"
        />
        <UButton
          :to="cms.getFileRevisionDownloadUrl(content.revision.id)"
          external
          target="_blank"
          color="neutral"
          variant="outline"
          size="xs"
          icon="i-lucide-download"
          :label="t('projects.download')"
        />
      </div>
    </div>

    <div v-if="loading" class="flex items-center gap-2 px-3 py-6 text-sm text-muted">
      <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
      {{ t('workflowFiles.loading') }}
    </div>

    <UAlert
      v-else-if="error"
      color="error"
      variant="subtle"
      :title="error"
    >
      <template #actions>
        <UButton
          size="xs"
          color="error"
          variant="ghost"
          icon="i-lucide-refresh-cw"
          :label="t('workflowFiles.retry')"
          @click="loadRevision(revisionId)"
        />
      </template>
    </UAlert>

    <template v-else-if="content">
      <pre
        v-if="content.kind === 'text'"
        class="max-h-[60vh] overflow-auto rounded-lg border border-default bg-elevated p-3 font-mono text-xs leading-relaxed text-default"
      >{{ displayContent }}</pre>

      <div v-else-if="content.kind === 'image'" class="rounded-lg border border-default bg-elevated p-3">
        <img
          :src="content.dataUrl"
          :alt="content.revision.filename"
          class="mx-auto max-h-[60vh] rounded object-contain"
        >
      </div>

      <UAlert
        v-else-if="content.kind === 'too-large'"
        color="warning"
        variant="subtle"
        icon="i-lucide-file-warning"
        :title="t('viewer.tooLargeTitle')"
        :description="t('viewer.tooLargeDescription')"
      />

      <UAlert
        v-else
        color="neutral"
        variant="subtle"
        icon="i-lucide-file"
        :title="t('viewer.unsupportedTitle')"
        :description="t('viewer.unsupportedDescription')"
      />
    </template>
  </div>
</template>
