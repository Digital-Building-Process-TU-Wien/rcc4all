<script setup lang="ts">
import type { CmsWorkflowRunDto } from '../../../../../shared/types/cms'

definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
const { t, locale } = useI18n()
const cms = useCms()
const ctx = useProjectWorkspaceContext()
const project = ctx.project
const entries = ctx.files

const runId = computed(() => {
  const raw = route.params.runId
  const value = Array.isArray(raw) ? raw[0] : raw
  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 0
})

const run = computed<CmsWorkflowRunDto | null>(() =>
  ctx.runs.value.find(candidate => candidate.id === runId.value) ?? null,
)

const revisionIndex = computed(() => buildRevisionIndex(entries.value))

const selectedRevisionId = ref<number | null>(null)
const selectedFrom = ref<'input' | 'output' | null>(null)

const workflowRevisionId = computed(() =>
  run.value ? findWorkflowRevisionIdForRun(run.value, entries.value) : null,
)

const editorRoute = computed(() => ({
  path: '/node-demo',
  query: {
    project: String(ctx.projectId.value),
    projectTitle: project.value?.title ?? '',
    ...(workflowRevisionId.value ? { workflow: String(workflowRevisionId.value) } : {}),
  },
}))

const selectedRevisionInfo = computed(() => {
  if (selectedRevisionId.value === null)
    return null
  const indexed = revisionIndex.value.get(selectedRevisionId.value)
  if (!indexed)
    return null
  return indexed
})

watch(
  [run, () => ctx.files.value],
  () => {
    const current = run.value
    if (!current) {
      selectedRevisionId.value = null
      return
    }
    if (current.outputRevisionIds.length > 0) {
      selectedRevisionId.value = current.outputRevisionIds[0] ?? null
      selectedFrom.value = 'output'
    }
    else if (current.inputRevisionIds.length > 0) {
      selectedRevisionId.value = current.inputRevisionIds[0] ?? null
      selectedFrom.value = 'input'
    }
    else {
      selectedRevisionId.value = null
      selectedFrom.value = null
    }
  },
  { immediate: true },
)

const outputItems = computed(() => {
  const ids = run.value?.outputRevisionIds ?? []
  return ids.flatMap((revId) => {
    const indexed = revisionIndex.value.get(revId)
    return indexed ? [indexed] : []
  })
})

const bcfArtifacts = computed(() =>
  outputItems.value.filter((item) => {
    const name = item.revision.filename.toLowerCase()
    return name.endsWith('.bcf') || item.entry.entryKey.toLowerCase().endsWith('.bcf')
  }),
)

const resultRevision = computed(() => {
  const byMeta = outputItems.value.find((item) => {
    const meta = item.revision.meta as Record<string, unknown> | null | undefined
    return meta?.kind === 'workflow-run-results'
  })
  if (byMeta)
    return byMeta
  return outputItems.value.find((item) => {
    const name = item.revision.filename.toLowerCase()
    return name.endsWith('.json') && name.includes('results')
  }) ?? null
})

const savedResult = ref<unknown>(null)
const savedResultLoading = ref(false)
const savedResultError = ref('')
const savedResultUnavailable = ref(false)

async function loadSavedResult(revisionId: number | null) {
  savedResult.value = null
  savedResultError.value = ''
  savedResultUnavailable.value = false
  if (revisionId === null) {
    savedResultLoading.value = false
    return
  }
  savedResultLoading.value = true
  try {
    const content = await cms.getFileRevisionContent(revisionId)
    if (content.kind !== 'text') {
      savedResultUnavailable.value = true
      return
    }
    try {
      savedResult.value = JSON.parse(content.content ?? '')
    }
    catch (cause) {
      const message = cause instanceof Error ? cause.message : String(cause)
      savedResultError.value = t('execution.parseError', { message })
    }
  }
  catch (cause) {
    savedResultError.value = localizedCmsError(cause, t('report.loadReportFailed'), t)
  }
  finally {
    savedResultLoading.value = false
  }
}

watch(
  () => [resultRevision.value?.revision.id ?? null, run.value?.id ?? null] as const,
  ([revisionId]) => {
    if (import.meta.server)
      return
    void loadSavedResult(revisionId)
  },
  { immediate: true },
)

const reportMeta = computed(() => [
  { label: t('report.projectLabel'), value: project.value?.title ?? '' },
  { label: t('report.workflowLabel'), value: run.value?.name ?? '' },
  { label: t('report.runLabel'), value: run.value ? formatDate(run.value.timestamp) : '' },
])

function selectRevision(revisionId: number, from: 'input' | 'output') {
  selectedRevisionId.value = revisionId
  selectedFrom.value = from
}

function revisionLabel(revisionId: number): string {
  const indexed = revisionIndex.value.get(revisionId)
  if (!indexed)
    return `Rev #${revisionId}`
  return indexed.revision.filename
}

function revisionMeta(revisionId: number): string {
  const indexed = revisionIndex.value.get(revisionId)
  if (!indexed)
    return ''
  return `Rev ${indexed.revision.revisionNumber} · ${formatCmsBytes(indexed.revision.filesize)}`
}

function runStatusColor(status: CmsWorkflowRunDto['status']): 'success' | 'error' | 'primary' | 'neutral' {
  if (status === 'completed')
    return 'success'
  if (status === 'failed')
    return 'error'
  if (status === 'running')
    return 'primary'
  return 'neutral'
}

function formatDate(value: string): string {
  return formatCmsDate(value, locale.value)
}
</script>

<template>
  <section class="space-y-4">
    <div>
      <UButton
        :to="`/projects/${ctx.projectId.value}/runs`"
        color="neutral"
        variant="ghost"
        size="sm"
        icon="i-lucide-arrow-left"
        :label="t('projects.backToRuns')"
      />
    </div>

    <UCard v-if="!run">
      <div class="space-y-3 py-6 text-center">
        <UIcon name="i-lucide-search-x" class="mx-auto size-8 text-muted" />
        <p class="text-sm text-muted">
          {{ t('projects.runNotFound') }}
        </p>
        <UButton
          :to="`/projects/${ctx.projectId.value}/runs`"
          color="primary"
          variant="soft"
          icon="i-lucide-play-circle"
          :label="t('projects.backToRuns')"
        />
      </div>
    </UCard>

    <template v-else>
      <UCard>
        <div class="flex flex-wrap items-start justify-between gap-4">
          <div class="min-w-0 space-y-2">
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="break-all text-2xl font-semibold text-highlighted">
                {{ run.name }}
              </h2>
              <UBadge :color="runStatusColor(run.status)" variant="subtle" size="sm">
                {{ t(`projects.runStatus.${run.status}`) }}
              </UBadge>
              <UBadge v-if="run.exitCode !== null" color="neutral" variant="outline" size="sm">
                {{ t('execution.exitCode', { code: run.exitCode }) }}
              </UBadge>
              <UBadge v-if="run.durationMs !== null" color="neutral" variant="outline" size="sm">
                {{ formatCmsDuration(run.durationMs) }}
              </UBadge>
            </div>
            <p class="text-xs text-muted">
              {{ t('projects.runTimestamp') }}: {{ formatDate(run.timestamp) }}
            </p>
          </div>

          <div v-if="!project?.deletedAt" class="flex flex-wrap items-center gap-2">
            <UButton
              :to="editorRoute"
              color="primary"
              icon="i-lucide-workflow"
              :label="t('projects.openWorkflow')"
            />
            <UButton
              v-if="workflowRevisionId"
              :to="{ path: `/projects/${ctx.projectId.value}/workflows`, query: { revision: String(workflowRevisionId) } }"
              color="neutral"
              variant="outline"
              icon="i-lucide-file-json"
              :label="t('projects.viewWorkflowJson')"
            />
          </div>
        </div>
      </UCard>

      <UCard v-if="resultRevision || savedResultLoading || savedResultError || savedResultUnavailable">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-base font-semibold text-highlighted">
            {{ t('report.title') }}
          </h3>
          <div class="flex flex-wrap items-center gap-2">
            <UButton
              v-for="artifact in bcfArtifacts"
              :key="artifact.revision.id"
              :to="cms.getFileRevisionDownloadUrl(artifact.revision.id)"
              external
              target="_blank"
              color="primary"
              variant="soft"
              size="xs"
              icon="i-lucide-download"
              :label="`${t('report.downloadBcf')} (${artifact.revision.filename})`"
            />
          </div>
        </div>

        <div v-if="savedResultLoading" class="flex items-center gap-2 py-4 text-sm text-muted">
          <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
          {{ t('report.loadingReport') }}
        </div>
        <UAlert
          v-else-if="savedResultError"
          color="error"
          variant="subtle"
          :title="savedResultError"
        >
          <template #actions>
            <UButton
              size="xs"
              color="error"
              variant="ghost"
              icon="i-lucide-refresh-cw"
              :label="t('workflowFiles.retry')"
              @click="loadSavedResult(resultRevision?.revision.id ?? null)"
            />
          </template>
        </UAlert>
        <UAlert
          v-else-if="savedResultUnavailable"
          color="warning"
          variant="subtle"
          :title="t('report.savedResultUnavailable')"
        />
        <CheckReportView
          v-else-if="savedResult"
          :results="savedResult"
          :report-file-name="resultRevision?.revision.filename ?? null"
          :meta="reportMeta"
          show-developer-data
        />

        <UAlert
          v-if="!bcfArtifacts.length && !savedResultLoading && savedResult"
          class="mt-4"
          color="info"
          variant="subtle"
          :title="t('report.bcfMissingHint')"
        />
      </UCard>

      <div class="grid gap-4 lg:grid-cols-2">
        <UCard>
          <div class="flex items-center justify-between gap-2">
            <div>
              <h3 class="text-sm font-semibold uppercase tracking-wider text-muted">
                {{ t('projects.runInputs') }}
              </h3>
              <p class="mt-0.5 text-xs text-muted">
                {{ t('projects.runInputsHint') }}
              </p>
            </div>
            <UBadge color="neutral" variant="subtle" size="xs">
              {{ run.inputRevisionIds.length }}
            </UBadge>
          </div>
          <div v-if="run.inputRevisionIds.length" class="mt-3 space-y-2">
            <button
              v-for="revId in run.inputRevisionIds"
              :key="revId"
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left text-sm transition-colors"
              :class="selectedRevisionId === revId && selectedFrom === 'input'
                ? 'border-primary bg-primary/10'
                : 'border-default bg-default hover:bg-elevated'"
              @click="selectRevision(revId, 'input')"
            >
              <span class="min-w-0">
                <span class="block truncate font-medium text-highlighted">{{ revisionLabel(revId) }}</span>
                <span v-if="revisionMeta(revId)" class="block text-xs text-muted">{{ revisionMeta(revId) }}</span>
              </span>
              <UIcon
                :name="selectedRevisionId === revId && selectedFrom === 'input' ? 'i-lucide-check-circle' : 'i-lucide-eye'"
                class="size-4 shrink-0"
                :class="selectedRevisionId === revId && selectedFrom === 'input' ? 'text-primary' : 'text-muted'"
              />
            </button>
          </div>
          <p v-else class="mt-3 text-sm text-muted">
            {{ t('projects.noRunInputs') }}
          </p>
        </UCard>

        <UCard>
          <div class="flex items-center justify-between gap-2">
            <div>
              <h3 class="text-sm font-semibold uppercase tracking-wider text-muted">
                {{ t('projects.runOutputs') }}
              </h3>
              <p class="mt-0.5 text-xs text-muted">
                {{ t('projects.runOutputsHint') }}
              </p>
            </div>
            <UBadge color="primary" variant="subtle" size="xs">
              {{ run.outputRevisionIds.length }}
            </UBadge>
          </div>
          <div v-if="run.outputRevisionIds.length" class="mt-3 space-y-2">
            <button
              v-for="revId in run.outputRevisionIds"
              :key="revId"
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left text-sm transition-colors"
              :class="selectedRevisionId === revId && selectedFrom === 'output'
                ? 'border-primary bg-primary/10'
                : 'border-default bg-default hover:bg-elevated'"
              @click="selectRevision(revId, 'output')"
            >
              <span class="min-w-0">
                <span class="block truncate font-medium text-highlighted">{{ revisionLabel(revId) }}</span>
                <span v-if="revisionMeta(revId)" class="block text-xs text-muted">{{ revisionMeta(revId) }}</span>
              </span>
              <UIcon
                :name="selectedRevisionId === revId && selectedFrom === 'output' ? 'i-lucide-check-circle' : 'i-lucide-eye'"
                class="size-4 shrink-0"
                :class="selectedRevisionId === revId && selectedFrom === 'output' ? 'text-primary' : 'text-muted'"
              />
            </button>
          </div>
          <p v-else class="mt-3 text-sm text-muted">
            {{ t('projects.noRunOutputs') }}
          </p>
        </UCard>
      </div>

      <UCard v-if="selectedRevisionId !== null">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-base font-semibold text-highlighted">
              {{ t('viewer.title') }}
            </h3>
            <p class="text-xs text-muted">
              {{ selectedFrom === 'input' ? t('projects.runInputs') : selectedFrom === 'output' ? t('projects.runOutputs') : '' }}
              <template v-if="selectedRevisionInfo">
                · {{ selectedRevisionInfo.revision.filename }}
              </template>
            </p>
          </div>
        </div>
        <CmsRevisionViewer :revision-id="selectedRevisionId" :show-header="true" />
      </UCard>

      <UCard v-else>
        <p class="py-4 text-center text-sm text-muted">
          {{ t('viewer.noFilesForRun') }}
        </p>
      </UCard>
    </template>
  </section>
</template>
