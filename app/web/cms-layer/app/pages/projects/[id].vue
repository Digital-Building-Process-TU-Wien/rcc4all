<script setup lang="ts">
import type { CmsFileEntryDto, CmsGroupDto, CmsProjectDto, CmsWorkflowRunDto } from '../../../shared/types/cms'

definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
const router = useRouter()
const cms = useCms()
const { t, locale } = useI18n()
const toast = useToast()

const projectId = computed(() => {
  const raw = route.params.id
  const value = Array.isArray(raw) ? raw[0] : raw
  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 0
})

const project = ref<CmsProjectDto | null>(null)
const files = ref<CmsFileEntryDto[]>([])
const runs = ref<CmsWorkflowRunDto[]>([])
const groups = ref<CmsGroupDto[]>([])
const isLoading = ref(true)
const loadError = ref('')

const editOpen = ref(false)
const editForm = reactive({
  title: '',
  description: '',
  groupId: undefined as number | undefined,
})
const savingEdit = ref(false)
const editError = ref('')
const mutating = ref(false)
const hardDeleteOpen = ref(false)

const workflowCount = computed(() => files.value.filter(entry => entry.type === 'Workflow JSON').length)

const editorRoute = computed(() => {
  if (!project.value)
    return '/node-demo'
  return {
    path: '/node-demo',
    query: {
      project: String(project.value.id),
      projectTitle: project.value.title,
    },
  }
})

const editableGroups = computed(() => {
  const current = project.value
  const currentUser = cms.user.value
  return groups.value.filter((group) => {
    if (current && group.id === current.groupId)
      return true
    if (cms.isSuperAdmin.value || group.canManage)
      return true
    if (!currentUser)
      return false
    return group.users.some(member => member.id === currentUser.id)
      || group.admins.some(admin => admin.id === currentUser.id)
  })
})

const editGroupOptions = computed(() =>
  editableGroups.value.map(group => ({ value: group.id, label: group.title })),
)

const tabs = computed(() => {
  if (!project.value)
    return []
  return [
    {
      to: `/projects/${project.value.id}/files`,
      label: `${t('projects.files')} (${files.value.length})`,
      icon: 'i-lucide-files',
    },
    {
      to: `/projects/${project.value.id}/workflows`,
      label: `${t('projects.workflows')} (${workflowCount.value})`,
      icon: 'i-lucide-workflow',
    },
    {
      to: `/projects/${project.value.id}/runs`,
      label: `${t('projects.workflowRuns')} (${runs.value.length})`,
      icon: 'i-lucide-play-circle',
    },
  ]
})

function isTabActive(path: string): boolean {
  return route.path === path || route.path.startsWith(`${path}/`)
}

async function reloadFiles() {
  if (!projectId.value)
    return
  try {
    files.value = await cms.listProjectFiles(projectId.value)
  }
  catch (cause) {
    toast.add({
      title: localizedCmsError(cause, t('projects.filesLoadFailed'), t),
      color: 'error',
    })
  }
}

async function reloadRuns() {
  if (!projectId.value)
    return
  try {
    runs.value = await cms.listProjectWorkflowRuns(projectId.value)
  }
  catch (cause) {
    toast.add({
      title: localizedCmsError(cause, t('projects.runsLoadFailed'), t),
      color: 'error',
    })
  }
}

async function reloadProject() {
  if (!projectId.value)
    return
  const loaded = await cms.getProject(projectId.value, { includeDeleted: true })
  project.value = loaded
}

async function reloadAll() {
  if (!projectId.value) {
    loadError.value = t('projects.invalidId')
    isLoading.value = false
    return
  }
  isLoading.value = true
  loadError.value = ''
  try {
    const [loadedProject, loadedFiles, loadedRuns, loadedGroups] = await Promise.all([
      cms.getProject(projectId.value, { includeDeleted: true }),
      cms.listProjectFiles(projectId.value),
      cms.listProjectWorkflowRuns(projectId.value),
      cms.listGroups().catch(() => []),
    ])
    project.value = loadedProject
    files.value = loadedFiles
    runs.value = loadedRuns
    groups.value = loadedGroups
  }
  catch (cause) {
    loadError.value = localizedCmsError(cause, t('projects.loadFailed'), t)
    project.value = null
    files.value = []
    runs.value = []
  }
  finally {
    isLoading.value = false
  }
}

function setProject(updated: CmsProjectDto) {
  project.value = updated
}

provide(PROJECT_WORKSPACE_KEY, {
  projectId,
  project,
  files,
  runs,
  groups,
  isLoading,
  loadError,
  reloadAll,
  reloadFiles,
  reloadRuns,
  reloadProject,
  setProject,
})

watch(projectId, () => {
  project.value = null
  files.value = []
  runs.value = []
}, { immediate: true })

watch(
  [projectId, () => cms.user.value?.id],
  () => {
    if (import.meta.server)
      return
    void reloadAll()
  },
  { immediate: true },
)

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
  if (!editForm.groupId) {
    editError.value = t('projects.groupRequired')
    return
  }
  savingEdit.value = true
  editError.value = ''
  try {
    const updated = await cms.updateProject(project.value.id, {
      title: editForm.title.trim(),
      description: editForm.description.trim() || null,
      groupId: editForm.groupId,
    })
    project.value = updated
    editOpen.value = false
    toast.add({ title: t('projects.updatedToast'), color: 'success' })
    void cms.listGroups().then((loaded) => {
      groups.value = loaded
    }).catch(() => {})
  }
  catch (cause) {
    editError.value = localizedCmsError(cause, t('projects.updateFailed'), t)
  }
  finally {
    savingEdit.value = false
  }
}

async function handleSoftDelete() {
  if (!project.value)
    return
  mutating.value = true
  try {
    project.value = await cms.softDeleteProject(project.value.id)
    toast.add({ title: t('projects.movedToTrashToast'), color: 'success' })
  }
  catch (cause) {
    toast.add({ title: localizedCmsError(cause, t('projects.deleteFailed'), t), color: 'error' })
  }
  finally {
    mutating.value = false
  }
}

async function handleRestore() {
  if (!project.value)
    return
  mutating.value = true
  try {
    project.value = await cms.restoreProject(project.value.id)
    toast.add({ title: t('projects.restoredToast'), color: 'success' })
  }
  catch (cause) {
    toast.add({ title: localizedCmsError(cause, t('projects.restoreFailed'), t), color: 'error' })
  }
  finally {
    mutating.value = false
  }
}

async function handleHardDelete() {
  if (!project.value)
    return
  mutating.value = true
  try {
    await cms.hardDeleteProject(project.value.id)
    hardDeleteOpen.value = false
    toast.add({ title: t('projects.permanentlyDeletedToast'), color: 'success' })
    await router.push('/workspaces')
  }
  catch (cause) {
    toast.add({ title: localizedCmsError(cause, t('projects.deleteFailed'), t), color: 'error' })
  }
  finally {
    mutating.value = false
  }
}

function formatDate(value: string): string {
  return formatCmsDate(value, locale.value)
}
</script>

<template>
  <div class="space-y-6">
    <div>
      <UButton
        to="/workspaces"
        color="neutral"
        variant="ghost"
        size="sm"
        icon="i-lucide-arrow-left"
        :label="t('projects.backToWorkspaces')"
      />
    </div>

    <div v-if="isLoading" class="flex items-center gap-2 py-10 text-sm text-muted">
      <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
      {{ t('workflowFiles.loading') }}
    </div>

    <UAlert v-else-if="loadError" color="error" variant="subtle" :title="loadError">
      <template #actions>
        <UButton
          v-if="projectId"
          size="xs"
          color="error"
          variant="ghost"
          icon="i-lucide-refresh-cw"
          :label="t('workflowFiles.retry')"
          @click="reloadAll"
        />
        <UButton
          to="/workspaces"
          size="xs"
          color="neutral"
          variant="ghost"
          icon="i-lucide-folders"
          :label="t('projects.backToWorkspaces')"
        />
      </template>
    </UAlert>

    <template v-else-if="project">
      <UCard>
        <div class="flex flex-wrap items-start justify-between gap-4">
          <div class="min-w-0 space-y-2">
            <div class="flex flex-wrap items-center gap-2">
              <NuxtLink :to="{ path: '/workspaces', query: { group: String(project.groupId), tab: 'projects' } }">
                <UBadge color="neutral" variant="subtle" size="sm" icon="i-lucide-folder" class="cursor-pointer hover:bg-elevated">
                  {{ project.groupTitle || `#${project.groupId}` }}
                </UBadge>
              </NuxtLink>
              <UBadge v-if="project.deletedAt" color="warning" variant="subtle" size="sm">
                {{ t('projects.inTrashBadge') }}
              </UBadge>
            </div>
            <h1 class="break-words text-3xl font-semibold text-highlighted">
              {{ project.title }}
            </h1>
            <p class="max-w-2xl text-sm text-toned">
              {{ project.description || t('projects.noDescription') }}
            </p>
            <p class="text-xs text-muted">
              {{ t('projects.lastUpdated') }}: {{ formatDate(project.updatedAt) }}
            </p>
            <UAlert
              v-if="project.deletedAt"
              color="warning"
              variant="subtle"
              :title="t('projects.inTrashAlertTitle')"
              :description="t('projects.inTrashAlertDescription')"
            />
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <UButton
              v-if="!project.deletedAt"
              :to="editorRoute"
              color="primary"
              icon="i-lucide-workflow"
              :label="t('projects.openInEditor')"
            />
            <template v-if="project.canManage">
              <UButton
                v-if="!project.deletedAt"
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
                :loading="mutating"
                @click="handleSoftDelete"
              />
              <template v-else>
                <UButton
                  color="primary"
                  variant="soft"
                  icon="i-lucide-rotate-ccw"
                  :label="t('projects.restore')"
                  :loading="mutating"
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

      <nav class="flex flex-wrap gap-2 border-b border-default pb-2" :aria-label="t('projects.projectSections')">
        <NuxtLink
          v-for="tab in tabs"
          :key="tab.to"
          :to="tab.to"
          class="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-colors"
          :class="isTabActive(tab.to)
            ? 'bg-primary/10 text-primary'
            : 'text-toned hover:bg-elevated hover:text-highlighted'"
        >
          <UIcon :name="tab.icon" class="size-4" />
          {{ tab.label }}
        </NuxtLink>
      </nav>

      <NuxtPage />
    </template>

    <UModal
      v-model:open="editOpen"
      :title="t('projects.editProject')"
      :description="t('projects.editModalDescription')"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitEdit">
          <UFormField :label="t('groups.projectTitleLabel')">
            <UInput v-model="editForm.title" class="w-full" autofocus />
          </UFormField>
          <UFormField :label="t('projects.groupLabel')" :help="t('projects.moveProjectHint')">
            <USelect
              v-model="editForm.groupId"
              :items="editGroupOptions"
              value-key="value"
              label-key="label"
              class="w-full"
            />
          </UFormField>
          <UFormField :label="t('groups.projectDescriptionLabel')">
            <UTextarea v-model="editForm.description" class="w-full" />
          </UFormField>
          <UAlert v-if="editError" color="error" variant="subtle" :title="editError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          :label="t('groups.save')"
          :loading="savingEdit"
          :disabled="!editForm.title.trim() || !editForm.groupId"
          @click="submitEdit"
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
          :loading="mutating"
          @click="handleHardDelete"
        />
      </template>
    </UModal>
  </div>
</template>
