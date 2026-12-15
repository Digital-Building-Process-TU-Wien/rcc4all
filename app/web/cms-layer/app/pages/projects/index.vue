<script setup lang="ts">
import type { CmsGroupDto, CmsProjectDto } from '../../../shared/types/cms'
import { getCmsErrorMessage } from '../../adapters/http-cms-adapter'

definePageMeta({
  middleware: ['cms-enabled'],
})

const cms = useCms()
const { t, locale } = useI18n()
const toast = useToast()

const projects = ref<CmsProjectDto[]>([])
const groups = ref<CmsGroupDto[]>([])
const search = ref('')
const selectedGroupId = ref<number>(0)
const showDeleted = ref(false)
const isLoading = ref(false)
const loadError = ref('')

// Create modal state
const createOpen = ref(false)
const createForm = reactive({
  title: '',
  description: '',
  groupId: undefined as number | undefined,
})
const creating = ref(false)
const createError = ref('')
const mutatingId = ref<number | null>(null)
const hardDeleteTarget = ref<CmsProjectDto | null>(null)
const hardDeleteOpen = computed({
  get: () => hardDeleteTarget.value !== null,
  set: (open: boolean) => {
    if (!open)
      hardDeleteTarget.value = null
  },
})

const manageableGroupIds = computed(() => new Set(
  groups.value.filter(group => group.canManage).map(group => group.id),
))

const creatableGroups = computed(() => {
  const currentUser = cms.user.value
  if (!currentUser)
    return []
  return groups.value.filter((group) => {
    if (cms.isSuperAdmin.value || group.canManage)
      return true
    return group.users.some(member => member.id === currentUser.id)
  })
})

const groupFilterOptions = computed(() => [
  { value: 0, label: t('projects.allGroups') },
  ...groups.value.map(group => ({
    value: group.id,
    label: group.title,
  })),
])

const createGroupOptions = computed(() =>
  creatableGroups.value.map(group => ({
    value: group.id,
    label: group.title,
  })),
)

const filteredProjects = computed(() => {
  const q = search.value.trim().toLowerCase()
  return projects.value.filter((project) => {
    if (selectedGroupId.value !== 0 && project.groupId !== selectedGroupId.value)
      return false
    if (!q)
      return true
    return (
      project.title.toLowerCase().includes(q)
      || (project.description?.toLowerCase().includes(q) ?? false)
      || (project.groupTitle?.toLowerCase().includes(q) ?? false)
    )
  })
})

function canManageProjectItem(project: CmsProjectDto): boolean {
  const currentUser = cms.user.value
  if (!currentUser)
    return false
  if (cms.isSuperAdmin.value)
    return true
  if (project.creatorId === currentUser.id)
    return true
  return manageableGroupIds.value.has(project.groupId)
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

function editorRouteForProject(project: CmsProjectDto) {
  return {
    path: '/node-demo',
    query: {
      source: 'cms-project',
      context: String(project.id),
      contextLabel: project.title,
    },
  }
}

async function loadData() {
  isLoading.value = true
  loadError.value = ''
  try {
    const [fetchedProjects, fetchedGroups] = await Promise.all([
      cms.listProjects({ includeDeleted: showDeleted.value }),
      cms.listGroups(),
    ])
    projects.value = fetchedProjects
    groups.value = fetchedGroups
  }
  catch (cause) {
    loadError.value = getCmsErrorMessage(cause, t('projects.loadFailed'))
    projects.value = []
  }
  finally {
    isLoading.value = false
  }
}

watch([() => cms.user.value?.id, showDeleted], () => {
  loadData()
}, { immediate: true })

function openCreateModal() {
  createForm.title = ''
  createForm.description = ''
  createForm.groupId = selectedGroupId.value && creatableGroups.value.some(g => g.id === selectedGroupId.value)
    ? selectedGroupId.value
    : creatableGroups.value[0]?.id
  createError.value = ''
  createOpen.value = true
}

async function submitCreate() {
  createError.value = ''
  if (!createForm.title.trim() || !createForm.groupId) {
    createError.value = t('projects.formValidationError')
    return
  }

  creating.value = true
  try {
    await cms.createProject({
      title: createForm.title.trim(),
      description: createForm.description.trim() || null,
      groupId: createForm.groupId,
    })
    createOpen.value = false
    toast.add({ title: t('groups.projectCreatedToast'), color: 'success' })
    await loadData()
  }
  catch (cause) {
    createError.value = getCmsErrorMessage(cause, t('groups.projectCreateFailed'))
  }
  finally {
    creating.value = false
  }
}

async function handleSoftDelete(project: CmsProjectDto) {
  mutatingId.value = project.id
  try {
    await cms.softDeleteProject(project.id)
    toast.add({ title: t('projects.movedToTrashToast'), description: project.title, color: 'success' })
    await loadData()
  }
  catch (cause) {
    toast.add({
      title: getCmsErrorMessage(cause, t('projects.deleteFailed')),
      color: 'error',
    })
  }
  finally {
    mutatingId.value = null
  }
}

async function handleRestore(project: CmsProjectDto) {
  mutatingId.value = project.id
  try {
    await cms.restoreProject(project.id)
    toast.add({ title: t('projects.restoredToast'), description: project.title, color: 'success' })
    await loadData()
  }
  catch (cause) {
    toast.add({
      title: getCmsErrorMessage(cause, t('projects.restoreFailed')),
      color: 'error',
    })
  }
  finally {
    mutatingId.value = null
  }
}

function requestHardDelete(project: CmsProjectDto) {
  hardDeleteTarget.value = project
}

async function confirmHardDelete() {
  const project = hardDeleteTarget.value
  if (!project)
    return
  mutatingId.value = project.id
  try {
    await cms.hardDeleteProject(project.id)
    hardDeleteTarget.value = null
    toast.add({ title: t('projects.permanentlyDeletedToast'), description: project.title, color: 'success' })
    await loadData()
  }
  catch (cause) {
    toast.add({
      title: getCmsErrorMessage(cause, t('projects.deleteFailed')),
      color: 'error',
    })
  }
  finally {
    mutatingId.value = null
  }
}
</script>

<template>
  <div class="space-y-8">
    <UCard>
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="text-xs font-semibold uppercase tracking-widest text-muted">
            {{ t('projects.projects') }}
          </p>
          <h1 class="mt-2 text-3xl font-semibold text-highlighted">
            {{ t('projects.title') }}
          </h1>
          <p class="mt-2 max-w-2xl text-sm text-muted">
            {{ t('projects.liveIntro') }}
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <UButton
            v-if="creatableGroups.length"
            color="primary"
            icon="i-lucide-plus"
            :label="t('projects.newProject')"
            @click="openCreateModal"
          />
          <UButton
            v-if="!cms.user.value"
            to="/login"
            color="primary"
            icon="i-lucide-log-in"
            :label="t('nav.login')"
          />
        </div>
      </div>
    </UCard>

    <UCard>
      <div class="flex flex-col gap-3 md:flex-row md:items-center">
        <UInput
          v-model="search"
          icon="i-lucide-search"
          :placeholder="t('projects.searchPlaceholder')"
          class="flex-1"
          clearable
        />
        <USelect
          v-model="selectedGroupId"
          :items="groupFilterOptions"
          value-key="value"
          label-key="label"
          class="w-full md:w-56"
        />
        <UCheckbox
          v-if="cms.user.value"
          v-model="showDeleted"
          :label="t('projects.showTrash')"
        />
      </div>
    </UCard>

    <div v-if="isLoading" class="flex items-center gap-2 py-8 text-sm text-muted">
      <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
      {{ t('workflowFiles.loading') }}
    </div>

    <UAlert v-else-if="loadError" color="error" variant="subtle" :title="loadError" />

    <UCard v-else-if="!filteredProjects.length">
      <p class="py-8 text-center text-sm text-muted">
        {{ t('projects.emptyList') }}
      </p>
    </UCard>

    <section v-else class="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
      <UCard
        v-for="project in filteredProjects"
        :key="project.id"
        class="flex flex-col"
      >
        <div class="flex h-full flex-col gap-4">
          <div class="flex items-start justify-between gap-2">
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <UBadge color="neutral" variant="subtle" size="xs">
                  {{ project.groupTitle || `#${project.groupId}` }}
                </UBadge>
                <UBadge v-if="project.deletedAt" color="warning" variant="subtle" size="xs">
                  {{ t('projects.inTrashBadge') }}
                </UBadge>
              </div>
              <h2 class="mt-2 truncate text-lg font-semibold text-highlighted">
                {{ project.title }}
              </h2>
            </div>
          </div>

          <p class="line-clamp-3 text-sm text-toned">
            {{ project.description || t('projects.noDescription') }}
          </p>

          <p class="text-xs text-muted">
            {{ t('projects.lastUpdated') }}: {{ formatDate(project.updatedAt) }}
          </p>

          <div class="mt-auto flex flex-wrap items-center gap-2 pt-2">
            <UButton
              :to="`/projects/${project.id}`"
              color="primary"
              variant="soft"
              size="xs"
              icon="i-lucide-folder-open"
              :label="t('projects.details')"
            />
            <UButton
              v-if="!project.deletedAt"
              :to="editorRouteForProject(project)"
              color="neutral"
              variant="outline"
              size="xs"
              icon="i-lucide-workflow"
              :label="t('projects.openInEditor')"
            />
            <template v-if="canManageProjectItem(project)">
              <UButton
                v-if="!project.deletedAt"
                color="error"
                variant="ghost"
                size="xs"
                icon="i-lucide-trash-2"
                :title="t('projects.moveToTrash')"
                :loading="mutatingId === project.id"
                @click="handleSoftDelete(project)"
              />
              <template v-else>
                <UButton
                  color="primary"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-rotate-ccw"
                  :label="t('projects.restore')"
                  :loading="mutatingId === project.id"
                  @click="handleRestore(project)"
                />
                <UButton
                  v-if="cms.isSuperAdmin.value"
                  color="error"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-trash-2"
                  :title="t('projects.permanentDelete')"
                  :loading="mutatingId === project.id"
                  @click="requestHardDelete(project)"
                />
              </template>
            </template>
          </div>
        </div>
      </UCard>
    </section>

    <UModal
      v-model:open="createOpen"
      :title="t('projects.newProject')"
      :description="t('projects.createModalDescription')"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitCreate">
          <UFormField :label="t('groups.projectTitleLabel')">
            <UInput v-model="createForm.title" class="w-full" autofocus />
          </UFormField>

          <UFormField :label="t('projects.groupLabel')">
            <USelect
              v-model="createForm.groupId"
              :items="createGroupOptions"
              value-key="value"
              label-key="label"
              class="w-full"
            />
          </UFormField>

          <UFormField :label="t('groups.projectDescriptionLabel')">
            <UTextarea v-model="createForm.description" class="w-full" />
          </UFormField>

          <UAlert v-if="createError" color="error" variant="subtle" :title="createError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          :label="t('groups.create')"
          :loading="creating"
          :disabled="!createForm.title.trim() || !createForm.groupId"
          @click="submitCreate"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="hardDeleteOpen"
      :title="t('projects.permanentDeleteTitle')"
      :description="t('projects.permanentDeleteConfirm', { title: hardDeleteTarget?.title ?? '' })"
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
          :loading="mutatingId !== null && mutatingId === hardDeleteTarget?.id"
          @click="confirmHardDelete"
        />
      </template>
    </UModal>
  </div>
</template>
