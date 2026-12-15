<script setup lang="ts">
import type {
  CmsFileEntryDto,
  CmsFileRevisionDto,
  CmsFileType,
  CmsGroupDto,
  CmsProjectDto,
  CmsWorkflowRunDto,
} from '../../../shared/types/cms'

definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
const router = useRouter()
const cms = useCms()
const { t, locale } = useI18n()
const toast = useToast()

const projectId = computed(() => Number(route.params.id))

const project = ref<CmsProjectDto | null>(null)
const groups = ref<CmsGroupDto[]>([])
const fileEntries = ref<CmsFileEntryDto[]>([])
const workflowRuns = ref<CmsWorkflowRunDto[]>([])
const isLoading = ref(false)
const loadError = ref('')

const activeTab = ref<'files' | 'runs'>('files')
const fileTypeFilter = ref<'ALL' | CmsFileType>('ALL')
const expandedEntryIds = ref<Set<number>>(new Set())

// Edit project modal
const editOpen = ref(false)
const editForm = reactive({
  title: '',
  description: '',
  groupId: undefined as number | undefined,
})
const savingEdit = ref(false)
const editError = ref('')

// Upload file / revision modal
const uploadOpen = ref(false)
const uploadType = ref<CmsFileType>('IFC')
const uploadEntryKey = ref('')
const uploadFile = ref<File | null>(null)
const uploadInputRef = ref<HTMLInputElement | null>(null)
const uploading = ref(false)
const uploadError = ref('')

const fileTypeOptions: Array<{ value: CmsFileType, label: string }> = [
  { value: 'IFC', label: 'IFC' },
  { value: 'IDS', label: 'IDS' },
  { value: 'Workflow JSON', label: 'Workflow JSON' },
  { value: 'Report', label: 'Report' },
  { value: 'CSV', label: 'CSV' },
  { value: 'Image', label: 'Image' },
]

const fileTypeFilterOptions = computed(() => [
  { value: 'ALL' as const, label: t('projects.allFileTypes') },
  ...fileTypeOptions,
])

const canManage = computed(() => {
  const currentProject = project.value
  const currentUser = cms.user.value
  if (!currentProject || !currentUser)
    return false
  if (cms.isSuperAdmin.value)
    return true
  if (currentProject.creatorId === currentUser.id)
    return true
  return groups.value.some(group => group.id === currentProject.groupId && group.canManage)
})

const filteredEntries = computed(() => {
  if (fileTypeFilter.value === 'ALL')
    return fileEntries.value
  return fileEntries.value.filter(entry => entry.type === fileTypeFilter.value)
})

const revisionsById = computed(() => {
  const map = new Map<number, CmsFileRevisionDto>()
  for (const entry of fileEntries.value) {
    for (const rev of entry.revisions ?? []) {
      map.set(rev.id, rev)
    }
  }
  return map
})

const editorRoute = computed(() => {
  if (!project.value)
    return '/node-demo'
  return {
    path: '/node-demo',
    query: {
      source: 'cms-project',
      context: String(project.value.id),
      contextLabel: project.value.title,
    },
  }
})

function editorRouteForWorkflow(entry: CmsFileEntryDto) {
  const revisionId = entry.latestRevision?.id ?? entry.revisions?.[0]?.id
  return {
    path: '/node-demo',
    query: {
      source: 'cms-project',
      context: String(projectId.value),
      contextLabel: project.value?.title ?? '',
      ...(revisionId ? { workflow: String(revisionId) } : {}),
    },
  }
}

function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime()))
    return value
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

function formatBytes(bytes: number): string {
  if (bytes < 1024)
    return `${bytes} B`
  if (bytes < 1024 * 1024)
    return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function toggleHistory(entryId: number) {
  const next = new Set(expandedEntryIds.value)
  if (next.has(entryId))
    next.delete(entryId)
  else
    next.add(entryId)
  expandedEntryIds.value = next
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

async function loadAll() {
  if (!Number.isInteger(projectId.value) || projectId.value <= 0) {
    loadError.value = t('projects.invalidId')
    return
  }

  isLoading.value = true
  loadError.value = ''
  try {
    const [loadedProject, loadedGroups, loadedFiles, loadedRuns] = await Promise.all([
      cms.getProject(projectId.value, { includeDeleted: true }),
      cms.listGroups(),
      cms.listProjectFiles(projectId.value),
      cms.listProjectWorkflowRuns(projectId.value),
    ])
    project.value = loadedProject
    groups.value = loadedGroups
    fileEntries.value = loadedFiles
    workflowRuns.value = loadedRuns
  }
  catch (cause) {
    loadError.value = getCmsErrorMessage(cause, t('projects.loadFailed'))
    project.value = null
  }
  finally {
    isLoading.value = false
  }
}

watch([projectId, () => cms.user.value?.id], () => {
  loadAll()
}, { immediate: true })

function openEditModal() {
  if (!project.value)
    return
  editForm.title = project.value.title
  editForm.description = project.value.description ?? ''
  editForm.groupId = project.value.groupId
  editError.value = ''
  editOpen.value = true
}

async function submitEdit() {
  if (!project.value || !editForm.title.trim()) {
    editError.value = t('groups.projectTitleRequired')
    return
  }

  savingEdit.value = true
  editError.value = ''
  try {
    project.value = await cms.updateProject(project.value.id, {
      title: editForm.title.trim(),
      description: editForm.description.trim() || null,
      groupId: editForm.groupId,
    })
    editOpen.value = false
    toast.add({ title: t('projects.updatedToast'), color: 'success' })
  }
  catch (cause) {
    editError.value = getCmsErrorMessage(cause, t('projects.updateFailed'))
  }
  finally {
    savingEdit.value = false
  }
}

const isUploadingNewVersion = computed(() => {
  const key = uploadEntryKey.value.trim()
  if (!key)
    return false
  return fileEntries.value.some(entry => entry.type === uploadType.value && entry.entryKey === key)
})

function openUploadModal(existingEntry?: CmsFileEntryDto) {
  uploadType.value = existingEntry?.type ?? 'IFC'
  uploadEntryKey.value = existingEntry?.entryKey ?? ''
  uploadFile.value = null
  uploadError.value = ''
  uploadOpen.value = true
}

function triggerFilePicker() {
  uploadInputRef.value?.click()
}

function handleFileSelection(event: Event) {
  const input = event.target as HTMLInputElement
  const picked = input.files?.[0] ?? null
  uploadFile.value = picked
  if (picked && !uploadEntryKey.value.trim()) {
    uploadEntryKey.value = picked.name
  }
}

async function submitUpload() {
  if (!project.value || !uploadFile.value) {
    uploadError.value = t('projects.uploadFileRequired')
    return
  }

  uploading.value = true
  uploadError.value = ''
  try {
    const result = await cms.uploadProjectFile(project.value.id, {
      file: uploadFile.value,
      type: uploadType.value,
      entryKey: uploadEntryKey.value.trim() || undefined,
    })
    uploadOpen.value = false
    toast.add({
      title: t('projects.uploadedToast'),
      description: `${result.entry.entryKey} (Rev ${result.revision.revisionNumber})`,
      color: 'success',
    })
    await loadAll()
  }
  catch (cause) {
    uploadError.value = getCmsErrorMessage(cause, t('projects.uploadFailed'))
  }
  finally {
    uploading.value = false
  }
}

async function handleSoftDelete() {
  if (!project.value)
    return
  try {
    project.value = await cms.softDeleteProject(project.value.id)
    toast.add({ title: t('projects.movedToTrashToast'), color: 'success' })
  }
  catch (cause) {
    toast.add({ title: getCmsErrorMessage(cause, t('projects.deleteFailed')), color: 'error' })
  }
}

async function handleRestore() {
  if (!project.value)
    return
  try {
    project.value = await cms.restoreProject(project.value.id)
    toast.add({ title: t('projects.restoredToast'), color: 'success' })
  }
  catch (cause) {
    toast.add({ title: getCmsErrorMessage(cause, t('projects.restoreFailed')), color: 'error' })
  }
}

const hardDeleteOpen = ref(false)
const deletingPermanently = ref(false)

async function handleHardDelete() {
  if (!project.value)
    return
  deletingPermanently.value = true
  try {
    await cms.hardDeleteProject(project.value.id)
    hardDeleteOpen.value = false
    toast.add({ title: t('projects.permanentlyDeletedToast'), color: 'success' })
    await router.push('/projects')
  }
  catch (cause) {
    toast.add({ title: getCmsErrorMessage(cause, t('projects.deleteFailed')), color: 'error' })
  }
  finally {
    deletingPermanently.value = false
  }
}
</script>

<template>
  <div class="space-y-8">
    <div>
      <UButton
        to="/projects"
        color="neutral"
        variant="ghost"
        size="sm"
        icon="i-lucide-arrow-left"
        :label="t('projects.backToProjects')"
      />
    </div>

    <div v-if="isLoading" class="flex items-center gap-2 py-8 text-sm text-muted">
      <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
      {{ t('workflowFiles.loading') }}
    </div>

    <UAlert v-else-if="loadError" color="error" variant="subtle" :title="loadError" />

    <template v-else-if="project">
      <UCard>
        <div class="flex flex-wrap items-start justify-between gap-4">
          <div class="space-y-2">
            <div class="flex flex-wrap items-center gap-2">
              <UBadge color="neutral" variant="subtle" size="xs">
                {{ project.groupTitle || `#${project.groupId}` }}
              </UBadge>
              <UBadge v-if="project.deletedAt" color="warning" variant="subtle" size="xs">
                {{ t('projects.inTrashBadge') }}
              </UBadge>
            </div>
            <h1 class="text-3xl font-semibold text-highlighted">
              {{ project.title }}
            </h1>
            <p class="max-w-2xl text-sm text-toned">
              {{ project.description || t('projects.noDescription') }}
            </p>
            <p class="text-xs text-muted">
              {{ t('projects.lastUpdated') }}: {{ formatDate(project.updatedAt) }}
            </p>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <UButton
              v-if="!project.deletedAt"
              :to="editorRoute"
              color="primary"
              icon="i-lucide-workflow"
              :label="t('projects.openInEditor')"
            />
            <template v-if="canManage">
              <UButton
                color="neutral"
                variant="outline"
                icon="i-lucide-pencil"
                :label="t('projects.editProject')"
                @click="openEditModal"
              />
              <UButton
                v-if="!project.deletedAt"
                color="error"
                variant="soft"
                icon="i-lucide-trash-2"
                :label="t('projects.moveToTrash')"
                @click="handleSoftDelete"
              />
              <template v-else>
                <UButton
                  color="primary"
                  variant="soft"
                  icon="i-lucide-rotate-ccw"
                  :label="t('projects.restore')"
                  @click="handleRestore"
                />
                <UButton
                  v-if="cms.isSuperAdmin.value"
                  color="error"
                  variant="solid"
                  icon="i-lucide-trash-2"
                  :label="t('projects.permanentDelete')"
                  @click="hardDeleteOpen = true"
                />
              </template>
            </template>
          </div>
        </div>
      </UCard>

      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex flex-wrap gap-2">
          <UButton
            size="sm"
            icon="i-lucide-files"
            :color="activeTab === 'files' ? 'primary' : 'neutral'"
            :variant="activeTab === 'files' ? 'solid' : 'outline'"
            :label="`${t('projects.files')} (${fileEntries.length})`"
            @click="activeTab = 'files'"
          />
          <UButton
            size="sm"
            icon="i-lucide-play-circle"
            :color="activeTab === 'runs' ? 'primary' : 'neutral'"
            :variant="activeTab === 'runs' ? 'solid' : 'outline'"
            :label="`${t('projects.workflowRuns')} (${workflowRuns.length})`"
            @click="activeTab = 'runs'"
          />
        </div>

        <div v-if="activeTab === 'files'" class="flex flex-wrap items-center gap-2">
          <USelect
            v-model="fileTypeFilter"
            :items="fileTypeFilterOptions"
            value-key="value"
            label-key="label"
            size="sm"
            class="w-44"
          />
          <UButton
            v-if="canManage && !project.deletedAt"
            size="sm"
            color="primary"
            icon="i-lucide-upload"
            :label="t('projects.upload')"
            @click="openUploadModal()"
          />
        </div>
      </div>

      <section v-if="activeTab === 'files'" class="space-y-3">
        <UCard v-if="!filteredEntries.length">
          <p class="py-8 text-center text-sm text-muted">
            {{ t('projects.noFilesYet') }}
          </p>
        </UCard>

        <UCard
          v-for="entry in filteredEntries"
          :key="entry.id"
        >
          <div class="space-y-3">
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div class="min-w-0 space-y-1">
                <div class="flex flex-wrap items-center gap-2">
                  <UBadge color="primary" variant="subtle" size="xs">
                    {{ entry.type }}
                  </UBadge>
                  <h3 class="truncate text-base font-semibold text-highlighted">
                    {{ entry.entryKey }}
                  </h3>
                  <UBadge v-if="entry.latestRevision" color="neutral" variant="outline" size="xs">
                    Rev {{ entry.latestRevision.revisionNumber }}
                  </UBadge>
                </div>
                <p v-if="entry.latestRevision" class="text-xs text-muted">
                  {{ entry.latestRevision.filename }} · {{ formatBytes(entry.latestRevision.filesize) }}
                  · {{ formatDate(entry.latestRevision.createdAt) }}
                </p>
              </div>

              <div class="flex flex-wrap items-center gap-2">
                <UButton
                  v-if="entry.type === 'Workflow JSON' && !project.deletedAt"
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
                  v-if="canManage && !project.deletedAt"
                  color="neutral"
                  variant="outline"
                  size="xs"
                  icon="i-lucide-upload"
                  :label="t('projects.newVersion')"
                  @click="openUploadModal(entry)"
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
                  <span class="text-muted">{{ formatBytes(rev.filesize) }}</span>
                  <span class="font-mono text-muted">{{ rev.sha256.slice(0, 12) }}</span>
                </div>
                <div class="flex items-center gap-2">
                  <span class="text-muted">{{ formatDate(rev.createdAt) }}</span>
                  <UButton
                    :to="cms.getFileRevisionDownloadUrl(rev.id)"
                    external
                    target="_blank"
                    color="neutral"
                    variant="ghost"
                    size="xs"
                    icon="i-lucide-download"
                  />
                </div>
              </div>
            </div>
          </div>
        </UCard>
      </section>

      <section v-else class="space-y-3">
        <UCard v-if="!workflowRuns.length">
          <p class="py-8 text-center text-sm text-muted">
            {{ t('projects.noWorkflowRunsYet') }}
          </p>
        </UCard>

        <UCard
          v-for="run in workflowRuns"
          :key="run.id"
        >
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="space-y-1.5">
              <div class="flex flex-wrap items-center gap-2">
                <h3 class="text-base font-semibold text-highlighted">
                  {{ run.name }}
                </h3>
                <UBadge :color="runStatusColor(run.status)" variant="subtle" size="xs">
                  {{ run.status }}
                </UBadge>
                <UBadge v-if="run.exitCode !== null" color="neutral" variant="outline" size="xs">
                  {{ t('execution.exitCode', { code: run.exitCode }) }}
                </UBadge>
              </div>
              <p class="text-xs text-muted">
                {{ formatDate(run.timestamp) }}
              </p>

              <div v-if="run.inputRevisionIds.length || run.outputRevisionIds.length" class="flex flex-wrap gap-2 pt-1">
                <a
                  v-for="revId in run.inputRevisionIds"
                  :key="`in-${revId}`"
                  :href="cms.getFileRevisionDownloadUrl(revId)"
                  target="_blank"
                  class="inline-flex items-center gap-1 rounded-md border border-default bg-elevated px-2 py-0.5 text-xs text-default hover:border-primary/40"
                >
                  <UIcon name="i-lucide-arrow-right-circle" class="size-3 text-muted" />
                  {{ revisionsById.get(revId)?.filename ?? `Rev #${revId}` }}
                </a>
                <a
                  v-for="revId in run.outputRevisionIds"
                  :key="`out-${revId}`"
                  :href="cms.getFileRevisionDownloadUrl(revId)"
                  target="_blank"
                  class="inline-flex items-center gap-1 rounded-md border border-primary/30 bg-primary/5 px-2 py-0.5 text-xs text-primary hover:bg-primary/10"
                >
                  <UIcon name="i-lucide-file-output" class="size-3" />
                  {{ revisionsById.get(revId)?.filename ?? `Rev #${revId}` }}
                </a>
              </div>
            </div>
          </div>
        </UCard>
      </section>
    </template>

    <UModal
      v-model:open="editOpen"
      :title="t('projects.editProject')"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitEdit">
          <UFormField :label="t('groups.projectTitleLabel')">
            <UInput v-model="editForm.title" class="w-full" />
          </UFormField>
          <UFormField :label="t('groups.projectDescriptionLabel')">
            <UTextarea v-model="editForm.description" class="w-full" />
          </UFormField>
          <UAlert v-if="editError" color="error" variant="subtle" :title="editError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton color="primary" :label="t('groups.save')" :loading="savingEdit" @click="submitEdit" />
      </template>
    </UModal>

    <UModal
      v-model:open="uploadOpen"
      :title="isUploadingNewVersion ? t('projects.newVersion') : t('projects.upload')"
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
            <UInput v-model="uploadEntryKey" class="w-full" />
          </UFormField>

          <UFormField :label="t('projects.chooseFileLabel')">
            <input
              ref="uploadInputRef"
              type="file"
              class="hidden"
              @change="handleFileSelection"
            >
            <div class="flex items-center gap-2">
              <UButton
                color="neutral"
                variant="outline"
                icon="i-lucide-folder-open"
                :label="t('projects.chooseFileButton')"
                @click="triggerFilePicker"
              />
              <span class="truncate text-sm text-muted">
                {{ uploadFile?.name || t('projects.noFileChosen') }}
              </span>
            </div>
          </UFormField>

          <UAlert v-if="uploadError" color="error" variant="subtle" :title="uploadError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          icon="i-lucide-upload"
          :label="t('projects.upload')"
          :loading="uploading"
          :disabled="!uploadFile"
          @click="submitUpload"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="hardDeleteOpen"
      :title="t('projects.permanentDeleteTitle')"
      :description="t('projects.permanentDeleteConfirm', { title: project?.title ?? '' })"
    >
      <template #body>
        <UAlert
          color="error"
          variant="subtle"
          icon="i-lucide-alert-triangle"
          :title="t('projects.permanentDeleteWarning')"
        />
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="error"
          icon="i-lucide-trash-2"
          :label="t('projects.permanentDelete')"
          :loading="deletingPermanently"
          @click="handleHardDelete"
        />
      </template>
    </UModal>
  </div>
</template>
