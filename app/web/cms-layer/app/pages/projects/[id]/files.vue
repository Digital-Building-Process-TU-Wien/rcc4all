<script setup lang="ts">
import type { CmsFileEntryDto, CmsFileType } from '../../../../shared/types/cms'
import { cmsFileTypeSchema } from '../../../../shared/schemas/cms'

definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
const router = useRouter()
const cms = useCms()
const { t, locale } = useI18n()
const ctx = useProjectWorkspaceContext()

const project = ctx.project
const entries = ctx.files
const canManage = computed(() => Boolean(project.value?.canManage && !project.value.deletedAt))

const search = ref('')
const fileTypeFilter = ref<'ALL' | CmsFileType>('ALL')
const expandedEntryIds = ref<Set<number>>(new Set())

const uploadOpen = ref(false)
const uploadPresetType = ref<CmsFileType>('IFC')
const uploadPresetEntry = ref<CmsFileEntryDto | null>(null)

const fileTypeOptions = cmsFileTypeSchema.options.map(value => ({ value, label: value }))
const fileTypeFilterOptions = computed(() => [
  { value: 'ALL' as const, label: t('projects.allFileTypes') },
  ...fileTypeOptions,
])

const revisionId = computed<number | null>(() => {
  const raw = route.query.revision
  const value = Array.isArray(raw) ? raw[0] : raw
  const parsed = Number(value)
  return typeof value === 'string' && Number.isInteger(parsed) && parsed > 0 ? parsed : null
})

const viewerOpen = computed({
  get: () => revisionId.value !== null,
  set: (open: boolean) => {
    if (!open)
      void closeViewer()
  },
})

const filteredEntries = computed(() => {
  const q = search.value.trim().toLowerCase()
  return entries.value.filter((entry) => {
    if (fileTypeFilter.value !== 'ALL' && entry.type !== fileTypeFilter.value)
      return false
    if (!q)
      return true
    return (
      entry.entryKey.toLowerCase().includes(q)
      || (entry.latestRevision?.filename.toLowerCase().includes(q) ?? false)
    )
  })
})

const hasActiveFilter = computed(() => fileTypeFilter.value !== 'ALL' || Boolean(search.value.trim()))

function editorRouteForWorkflow(entry: CmsFileEntryDto) {
  const revId = entry.latestRevision?.id ?? entry.revisions?.[0]?.id
  return {
    path: '/node-demo',
    query: {
      project: String(ctx.projectId.value),
      projectTitle: project.value?.title ?? '',
      ...(revId ? { workflow: String(revId) } : {}),
    },
  }
}

function formatDate(value: string): string {
  return formatCmsDate(value, locale.value)
}

function toggleHistory(entryId: number) {
  const next = new Set(expandedEntryIds.value)
  if (next.has(entryId))
    next.delete(entryId)
  else
    next.add(entryId)
  expandedEntryIds.value = next
}

function openUpload(presetType: CmsFileType = 'IFC', presetEntry: CmsFileEntryDto | null = null) {
  uploadPresetType.value = presetEntry?.type ?? presetType
  uploadPresetEntry.value = presetEntry
  uploadOpen.value = true
}

async function handleUploaded() {
  await ctx.reloadFiles()
}

function openRevisionViewer(revId: number) {
  void router.replace({
    path: route.path,
    query: { ...route.query, revision: String(revId) },
  })
}

async function closeViewer() {
  const nextQuery = { ...route.query }
  delete nextQuery.revision
  await router.replace({ path: route.path, query: nextQuery })
}

function clearFilters() {
  search.value = ''
  fileTypeFilter.value = 'ALL'
}
</script>

<template>
  <section class="space-y-4">
    <UCard>
      <div class="flex flex-col gap-3 md:flex-row md:items-center">
        <UInput
          v-model="search"
          icon="i-lucide-search"
          :placeholder="t('projects.searchFilesPlaceholder')"
          class="flex-1"
          clearable
        />
        <USelect
          v-model="fileTypeFilter"
          :items="fileTypeFilterOptions"
          value-key="value"
          label-key="label"
          class="w-full md:w-48"
        />
        <UButton
          v-if="canManage"
          color="primary"
          icon="i-lucide-upload"
          :label="t('projects.upload')"
          @click="openUpload('IFC')"
        />
      </div>
    </UCard>

    <UCard v-if="!entries.length">
      <div class="space-y-4 py-8 text-center">
        <UIcon name="i-lucide-files" class="mx-auto size-10 text-muted" />
        <div>
          <p class="text-base font-semibold text-highlighted">
            {{ t('projects.noFilesTitle') }}
          </p>
          <p class="mt-1 text-sm text-muted">
            {{ canManage ? t('projects.noFilesHintManager') : t('projects.noFilesHintReader') }}
          </p>
        </div>
        <UButton
          v-if="canManage"
          color="primary"
          icon="i-lucide-upload"
          :label="t('projects.uploadIfc')"
          @click="openUpload('IFC')"
        />
      </div>
    </UCard>

    <UCard v-else-if="!filteredEntries.length">
      <div class="space-y-3 py-6 text-center">
        <p class="text-sm text-muted">
          {{ t('projects.noFilteredFiles') }}
        </p>
        <UButton
          v-if="hasActiveFilter"
          color="neutral"
          variant="outline"
          size="sm"
          icon="i-lucide-x"
          :label="t('projects.clearFilters')"
          @click="clearFilters"
        />
      </div>
    </UCard>

    <div v-else class="space-y-3">
      <UCard v-for="entry in filteredEntries" :key="entry.id">
        <div class="space-y-3">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="min-w-0 space-y-1">
              <div class="flex flex-wrap items-center gap-2">
                <UBadge color="primary" variant="subtle" size="sm">
                  {{ entry.type }}
                </UBadge>
                <h3 class="break-all text-base font-semibold text-highlighted">
                  {{ entry.entryKey }}
                </h3>
                <UBadge v-if="entry.latestRevision" color="neutral" variant="outline" size="sm">
                  Rev {{ entry.latestRevision.revisionNumber }}
                </UBadge>
              </div>
              <p v-if="entry.latestRevision" class="text-xs text-muted">
                {{ entry.latestRevision.filename }} · {{ formatCmsBytes(entry.latestRevision.filesize) }}
                · {{ formatDate(entry.latestRevision.createdAt) }}
              </p>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <UButton
                v-if="entry.latestRevision"
                color="neutral"
                variant="soft"
                size="xs"
                icon="i-lucide-eye"
                :label="t('projects.view')"
                @click="openRevisionViewer(entry.latestRevision.id)"
              />
              <UButton
                v-if="entry.type === 'Workflow JSON' && !project?.deletedAt"
                :to="editorRouteForWorkflow(entry)"
                color="primary"
                variant="soft"
                size="xs"
                icon="i-lucide-workflow"
                :label="t('projects.openInEditor')"
              />
              <UButton
                v-if="entry.latestRevision"
                :to="cms.getFileRevisionDownloadUrl(entry.latestRevision.id)"
                external
                target="_blank"
                color="neutral"
                variant="outline"
                size="xs"
                icon="i-lucide-download"
                :label="t('projects.download')"
              />
              <UButton
                v-if="canManage"
                color="neutral"
                variant="outline"
                size="xs"
                icon="i-lucide-upload"
                :label="t('projects.newVersion')"
                @click="openUpload(entry.type, entry)"
              />
              <UButton
                v-if="(entry.revisions?.length ?? 0) > 1"
                color="neutral"
                variant="ghost"
                size="xs"
                :icon="expandedEntryIds.has(entry.id) ? 'i-lucide-chevron-up' : 'i-lucide-chevron-down'"
                :label="t('projects.historyCount', { count: entry.revisions?.length ?? 0 })"
                @click="toggleHistory(entry.id)"
              />
            </div>
          </div>

          <div
            v-if="expandedEntryIds.has(entry.id) && entry.revisions?.length"
            class="space-y-1.5 border-t border-default pt-3"
          >
            <div
              v-for="rev in entry.revisions"
              :key="rev.id"
              class="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-default bg-elevated/40 px-3 py-2 text-xs"
            >
              <div class="flex flex-wrap items-center gap-2">
                <UBadge color="neutral" variant="soft" size="xs">
                  Rev {{ rev.revisionNumber }}
                </UBadge>
                <span class="font-medium text-default">{{ rev.filename }}</span>
                <span class="text-muted">{{ formatCmsBytes(rev.filesize) }}</span>
                <span class="font-mono text-muted">{{ rev.sha256.slice(0, 12) }}</span>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-muted">{{ formatDate(rev.createdAt) }}</span>
                <UButton
                  color="neutral"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-eye"
                  :label="t('projects.view')"
                  @click="openRevisionViewer(rev.id)"
                />
                <UButton
                  v-if="entry.type === 'Workflow JSON' && !project?.deletedAt"
                  :to="{
                    path: '/node-demo',
                    query: {
                      project: String(ctx.projectId.value),
                      projectTitle: project?.title ?? '',
                      workflow: String(rev.id),
                    },
                  }"
                  color="primary"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-workflow"
                  :label="t('projects.openInEditor')"
                />
                <UButton
                  :to="cms.getFileRevisionDownloadUrl(rev.id)"
                  external
                  target="_blank"
                  color="neutral"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-download"
                  :label="t('projects.download')"
                />
              </div>
            </div>
          </div>
        </div>
      </UCard>
    </div>

    <CmsUploadModal
      v-model:open="uploadOpen"
      :project-id="ctx.projectId.value"
      :entries="entries"
      :preset-type="uploadPresetType"
      :preset-entry="uploadPresetEntry"
      @uploaded="handleUploaded"
    />

    <UModal
      v-model:open="viewerOpen"
      :title="t('viewer.title')"
      :ui="{ content: 'sm:max-w-4xl' }"
    >
      <template #body>
        <CmsRevisionViewer :revision-id="revisionId" />
      </template>
      <template #footer>
        <UButton color="neutral" variant="outline" :label="t('viewer.close')" @click="closeViewer" />
      </template>
    </UModal>
  </section>
</template>
