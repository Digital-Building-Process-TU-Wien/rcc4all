<script setup lang="ts">
import type { CmsProjectDto } from '../../shared/types/cms'
import { useFlowStore } from '~/stores/flow'
import { CMS_PROJECT_SOURCE_ID, parseCmsProjectContextId } from '../../shared/utils/cms-refs'
import { getCmsErrorMessage } from '../adapters/http-cms-adapter'

const cms = useCms()
const store = useFlowStore()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const modalOpen = ref(false)
const projects = ref<CmsProjectDto[]>([])
const loading = ref(false)
const loadError = ref('')
const search = ref('')

const activeProjectId = computed(() => parseCmsProjectContextId(store.sourceContext))
const activeProjectLabel = computed(() => {
  if (activeProjectId.value === null)
    return ''
  return store.sourceContext?.label || `#${activeProjectId.value}`
})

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
    projects.value = await cms.listProjects()
  }
  catch (cause) {
    loadError.value = getCmsErrorMessage(cause, t('projects.loadFailed'))
    projects.value = []
  }
  finally {
    loading.value = false
  }
}

function openPicker() {
  search.value = ''
  modalOpen.value = true
  loadProjects()
}

function selectProject(project: CmsProjectDto) {
  store.setSourceContext({
    sourceId: CMS_PROJECT_SOURCE_ID,
    contextId: String(project.id),
    label: project.title,
  })
  const { workflow: _workflow, ...restQuery } = route.query
  router.replace({
    query: {
      ...restQuery,
      source: CMS_PROJECT_SOURCE_ID,
      context: String(project.id),
      contextLabel: project.title,
    },
  })
  modalOpen.value = false
}

function detachProject() {
  store.setSourceContext(null)
  const nextQuery = { ...route.query }
  delete nextQuery.source
  delete nextQuery.context
  delete nextQuery.contextLabel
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
          <UInput
            v-model="search"
            icon="i-lucide-search"
            :placeholder="t('projects.searchPlaceholder')"
            autofocus
            clearable
            class="w-full"
          />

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
              to="/projects"
              color="neutral"
              variant="link"
              size="xs"
              icon="i-lucide-external-link"
              :label="t('cms.editor.manageProjects')"
            />
            <UButton
              v-if="activeProjectId !== null"
              :to="`/projects/${activeProjectId}`"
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
