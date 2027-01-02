<script setup lang="ts">
import type { CmsGroupDto, CmsProjectDto } from '../../shared/types/cms'
import { useFlowStore } from '~/stores/flow'

const cms = useCms()
const store = useFlowStore()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const modalOpen = ref(false)
const projects = ref<CmsProjectDto[]>([])
const groups = ref<CmsGroupDto[]>([])
const loading = ref(false)
const loadError = ref('')
const search = ref('')

const showCreateForm = ref(false)
const newProjectTitle = ref('')
const newProjectGroupId = ref<number | undefined>(undefined)
const creatingProject = ref(false)
const createProjectError = ref('')

const activeProjectId = computed(() => store.cmsProject?.id ?? null)
const activeProjectLabel = computed(() => {
  if (!store.cmsProject)
    return ''
  return store.cmsProject.title || `#${store.cmsProject.id}`
})

const creatableGroups = computed(() => {
  if (!cms.user.value)
    return []
  if (cms.isSuperAdmin.value)
    return groups.value
  const userId = cms.user.value.id
  return groups.value.filter(group =>
    group.canManage
    || group.users.some(member => member.id === userId)
    || group.admins.some(admin => admin.id === userId),
  )
})

const groupOptions = computed(() =>
  creatableGroups.value.map(group => ({
    label: group.title,
    value: group.id,
  })),
)

const filteredProjects = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q)
    return projects.value
  return projects.value.filter(project =>
    project.title.toLowerCase().includes(q)
    || (project.groupTitle?.toLowerCase().includes(q) ?? false)
    || (project.description?.toLowerCase().includes(q) ?? false),
  )
})

async function loadProjects() {
  loading.value = true
  loadError.value = ''
  try {
    const [fetchedProjects, fetchedGroups] = await Promise.all([
      cms.listProjects(),
      cms.isAuthenticated.value ? cms.listGroups().catch(() => []) : Promise.resolve([]),
    ])
    projects.value = fetchedProjects
    groups.value = fetchedGroups
    // Only preselect when there is no ambiguity; otherwise force an explicit choice.
    if (
      newProjectGroupId.value === undefined
      && creatableGroups.value.length === 1
      && creatableGroups.value[0]
    ) {
      newProjectGroupId.value = creatableGroups.value[0].id
    }
  }
  catch (cause) {
    loadError.value = localizedCmsError(cause, t('projects.loadFailed'), t)
    projects.value = []
  }
  finally {
    loading.value = false
  }
}

function openPicker() {
  search.value = ''
  showCreateForm.value = false
  newProjectTitle.value = ''
  createProjectError.value = ''
  modalOpen.value = true
  loadProjects()
}

function selectProject(project: CmsProjectDto) {
  store.setCmsProject({ id: project.id, title: project.title })
  const { workflow: _workflow, ...restQuery } = route.query
  router.replace({
    query: {
      ...restQuery,
      project: String(project.id),
      projectTitle: project.title,
    },
  })
  modalOpen.value = false
}

async function submitQuickCreateProject() {
  createProjectError.value = ''
  const title = newProjectTitle.value.trim()
  if (!title) {
    createProjectError.value = t('groups.projectTitleRequired')
    return
  }
  if (!newProjectGroupId.value) {
    createProjectError.value = t('projects.groupRequired')
    return
  }

  creatingProject.value = true
  try {
    const created = await cms.createProject({
      title,
      groupId: newProjectGroupId.value,
    })
    projects.value = [created, ...projects.value]
    showCreateForm.value = false
    newProjectTitle.value = ''
    selectProject(created)
  }
  catch (cause) {
    createProjectError.value = localizedCmsError(cause, t('groups.projectCreateFailed'), t)
  }
  finally {
    creatingProject.value = false
  }
}

function detachProject() {
  store.setCmsProject(null)
  const nextQuery = { ...route.query }
  delete nextQuery.project
  delete nextQuery.projectTitle
  delete nextQuery.workflow
  router.replace({ query: nextQuery })
  modalOpen.value = false
}
</script>

<template>
  <div class="flex items-center gap-1">
    <UButton
      v-if="activeProjectId !== null"
      color="primary"
      variant="soft"
      size="sm"
      icon="i-lucide-folder-kanban"
      :title="t('cms.editor.switchProject')"
      @click="openPicker"
    >
      <span class="max-w-36 truncate">{{ activeProjectLabel }}</span>
    </UButton>
    <UButton
      v-else
      color="neutral"
      variant="outline"
      size="sm"
      icon="i-lucide-folder-kanban"
      :label="t('cms.editor.selectProject')"
      @click="openPicker"
    />
    <UButton
      v-if="activeProjectId !== null"
      color="neutral"
      variant="ghost"
      size="xs"
      icon="i-lucide-x"
      :title="t('editorSources.clearContext')"
      @click="detachProject"
    />

    <UModal
      v-model:open="modalOpen"
      :title="t('cms.editor.pickerTitle')"
      :description="t('cms.editor.pickerDescription')"
    >
      <template #body>
        <div class="space-y-3">
          <div class="flex items-center gap-2">
            <UInput
              v-model="search"
              icon="i-lucide-search"
              :placeholder="t('projects.searchPlaceholder')"
              autofocus
              clearable
              class="flex-1"
            />
            <UButton
              v-if="creatableGroups.length > 0"
              size="sm"
              :color="showCreateForm ? 'neutral' : 'primary'"
              :variant="showCreateForm ? 'ghost' : 'soft'"
              :icon="showCreateForm ? 'i-lucide-x' : 'i-lucide-plus'"
              :label="showCreateForm ? t('workflowFiles.cancel') : t('cms.editor.newProject')"
              @click="showCreateForm = !showCreateForm"
            />
          </div>

          <div v-if="showCreateForm" class="space-y-3 rounded-lg border border-default bg-surface/60 p-3">
            <UFormField :label="t('projects.titleLabel')">
              <UInput
                v-model="newProjectTitle"
                :placeholder="t('projects.titlePlaceholder')"
                class="w-full"
                @keydown.enter="submitQuickCreateProject"
              />
            </UFormField>
            <UFormField :label="t('projects.groupLabel')" :help="groupOptions.length > 1 ? t('projects.groupSelectHint') : undefined">
              <USelect
                v-model="newProjectGroupId"
                :items="groupOptions"
                value-key="value"
                label-key="label"
                :placeholder="t('projects.selectGroupPlaceholder')"
                class="w-full"
              />
            </UFormField>
            <UAlert v-if="createProjectError" color="error" variant="subtle" :title="createProjectError" />
            <div class="flex justify-end">
              <UButton
                size="sm"
                color="primary"
                icon="i-lucide-folder-plus"
                :label="t('cms.editor.createAndAttach')"
                :loading="creatingProject"
                @click="submitQuickCreateProject"
              />
            </div>
          </div>

          <div class="max-h-72 overflow-y-auto rounded-lg border border-default bg-surface/50">
            <div v-if="loading" class="flex items-center justify-center gap-2 px-3 py-6 text-sm text-muted">
              <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
              {{ t('workflowFiles.loading') }}
            </div>

            <div v-else-if="loadError" class="flex flex-col items-center gap-2 px-3 py-6 text-center">
              <p class="text-sm text-error">
                {{ loadError }}
              </p>
              <UButton
                size="xs"
                variant="ghost"
                color="neutral"
                :label="t('workflowFiles.retry')"
                @click="loadProjects"
              />
            </div>

            <div v-else-if="!filteredProjects.length" class="px-3 py-6 text-center text-sm text-muted">
              {{ t('projects.emptyList') }}
            </div>

            <div v-else class="flex flex-col">
              <button
                v-for="project in filteredProjects"
                :key="project.id"
                type="button"
                class="flex items-center gap-2 px-3 py-2.5 text-left text-sm transition-colors hover:bg-elevated"
                :class="activeProjectId === project.id ? 'bg-primary/10 font-medium text-primary' : 'text-default'"
                @click="selectProject(project)"
              >
                <UIcon name="i-lucide-folder-kanban" class="size-4 shrink-0 text-muted" />
                <span class="min-w-0 flex-1">
                  <span class="block truncate">{{ project.title }}</span>
                  <span class="block truncate text-xs text-muted">
                    {{ project.groupTitle || `#${project.groupId}` }}
                  </span>
                </span>
                <UIcon
                  v-if="activeProjectId === project.id"
                  name="i-lucide-check"
                  class="size-4 shrink-0 text-primary"
                />
              </button>
            </div>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
            <UButton
              to="/workspaces"
              color="neutral"
              variant="link"
              size="xs"
              icon="i-lucide-external-link"
              :label="t('cms.editor.manageProjects')"
            />
            <UButton
              v-if="activeProjectId !== null"
              :to="`/projects/${activeProjectId}/files`"
              color="neutral"
              variant="link"
              size="xs"
              icon="i-lucide-folder-open"
              :label="t('cms.editor.openActiveProject')"
            />
          </div>
        </div>
      </template>

      <template #footer="{ close }">
        <UButton
          v-if="activeProjectId !== null"
          color="neutral"
          variant="soft"
          icon="i-lucide-unlink"
          :label="t('cms.editor.detachProject')"
          @click="detachProject"
        />
        <UButton
          color="neutral"
          variant="outline"
          :label="t('workflowFiles.cancel')"
          @click="close"
        />
      </template>
    </UModal>
  </div>
</template>
