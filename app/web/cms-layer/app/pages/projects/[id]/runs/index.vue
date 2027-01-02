<script setup lang="ts">
import type { CmsWorkflowRunDto } from '../../../../../shared/types/cms'

definePageMeta({
  middleware: ['cms-enabled'],
})

const { t, locale } = useI18n()
const ctx = useProjectWorkspaceContext()
const project = ctx.project
const runs = ctx.runs
const entries = ctx.files

const revisionIndex = computed(() => buildRevisionIndex(entries.value))
const workflowCount = computed(() => entries.value.filter(entry => entry.type === 'Workflow JSON').length)

function formatDate(value: string): string {
  return formatCmsDate(value, locale.value)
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

function revisionLabel(revisionId: number): string {
  const indexed = revisionIndex.value.get(revisionId)
  if (!indexed)
    return `Rev #${revisionId}`
  return indexed.revision.filename
}

function editorRouteForRun(run: CmsWorkflowRunDto) {
  const workflowRevisionId = findWorkflowRevisionIdForRun(run, entries.value)
  return {
    path: '/node-demo',
    query: {
      project: String(ctx.projectId.value),
      projectTitle: project.value?.title ?? '',
      ...(workflowRevisionId ? { workflow: String(workflowRevisionId) } : {}),
    },
  }
}

function runDetailRoute(run: CmsWorkflowRunDto) {
  return `/projects/${ctx.projectId.value}/runs/${run.id}`
}

function newWorkflowRoute() {
  return {
    path: '/node-demo',
    query: {
      project: String(ctx.projectId.value),
      projectTitle: project.value?.title ?? '',
    },
  }
}
</script>

<template>
  <section class="space-y-4">
    <UCard v-if="runs.length">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 class="text-xl font-semibold text-highlighted">
            {{ t('projects.runsTitle') }}
          </h2>
          <p class="mt-1 text-sm text-muted">
            {{ t('projects.runsIntro') }}
          </p>
        </div>
        <UButton
          v-if="!project?.deletedAt"
          :to="newWorkflowRoute()"
          color="primary"
          variant="soft"
          icon="i-lucide-workflow"
          :label="t('projects.openInEditor')"
        />
      </div>
    </UCard>

    <UCard v-if="!runs.length">
      <div class="space-y-4 py-8 text-center">
        <UIcon name="i-lucide-play-circle" class="mx-auto size-10 text-muted" />
        <div class="mx-auto max-w-lg space-y-1">
          <p class="text-base font-semibold text-highlighted">
            {{ t('projects.noRunsTitle') }}
          </p>
          <p class="text-sm text-muted">
            {{ workflowCount ? t('projects.noRunsDescription') : t('projects.noRunsWithoutWorkflow') }}
          </p>
        </div>
        <div class="flex flex-wrap justify-center gap-2">
          <UButton
            v-if="!project?.deletedAt"
            :to="newWorkflowRoute()"
            color="primary"
            icon="i-lucide-workflow"
            :label="t('projects.openInEditor')"
          />
          <UButton
            v-if="!workflowCount"
            :to="`/projects/${ctx.projectId.value}/workflows`"
            color="neutral"
            variant="outline"
            icon="i-lucide-plus"
            :label="t('projects.createWorkflow')"
          />
        </div>
      </div>
    </UCard>

    <div v-else class="space-y-3">
      <UCard v-for="run in runs" :key="run.id">
        <div class="flex flex-wrap items-start justify-between gap-4">
          <div class="min-w-0 space-y-2">
            <div class="flex flex-wrap items-center gap-2">
              <h3 class="break-all text-base font-semibold text-highlighted">
                {{ run.name }}
              </h3>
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
              {{ formatDate(run.timestamp) }}
            </p>

            <div class="flex flex-wrap gap-x-6 gap-y-2 pt-1 text-xs">
              <div v-if="run.inputRevisionIds.length" class="space-y-1">
                <p class="font-semibold uppercase tracking-wide text-muted">
                  {{ t('projects.runInputs') }} ({{ run.inputRevisionIds.length }})
                </p>
                <div class="flex flex-wrap gap-1.5">
                  <span
                    v-for="revId in run.inputRevisionIds"
                    :key="`in-${revId}`"
                    class="inline-flex items-center gap-1 rounded-md border border-default bg-elevated px-2 py-0.5 text-default"
                  >
                    <UIcon name="i-lucide-file-input" class="size-3 text-muted" />
                    {{ revisionLabel(revId) }}
                  </span>
                </div>
              </div>
              <div v-if="run.outputRevisionIds.length" class="space-y-1">
                <p class="font-semibold uppercase tracking-wide text-muted">
                  {{ t('projects.runOutputs') }} ({{ run.outputRevisionIds.length }})
                </p>
                <div class="flex flex-wrap gap-1.5">
                  <span
                    v-for="revId in run.outputRevisionIds"
                    :key="`out-${revId}`"
                    class="inline-flex items-center gap-1 rounded-md border border-primary/30 bg-primary/5 px-2 py-0.5 text-primary"
                  >
                    <UIcon name="i-lucide-file-output" class="size-3" />
                    {{ revisionLabel(revId) }}
                  </span>
                </div>
              </div>
            </div>
          </div>

          <div class="flex shrink-0 flex-col gap-2">
            <UButton
              :to="runDetailRoute(run)"
              color="primary"
              variant="soft"
              size="sm"
              icon="i-lucide-eye"
              :label="t('projects.viewRun')"
            />
            <UButton
              v-if="!project?.deletedAt"
              :to="editorRouteForRun(run)"
              color="neutral"
              variant="outline"
              size="sm"
              icon="i-lucide-workflow"
              :label="t('projects.openWorkflow')"
            />
          </div>
        </div>
      </UCard>
    </div>
  </section>
</template>
