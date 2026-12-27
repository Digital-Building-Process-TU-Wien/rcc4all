<script setup lang="ts">
import type { CmsProjectDto, CmsWorkflowTemplateDto } from '../../shared/types/cms'
import { isWorkflowPayload } from '#shared/types/workflow-files'
import { cloneStarterWorkflow, STARTER_TEMPLATES } from '~/utils/starter-templates'

definePageMeta({
  middleware: ['cms-enabled'],
})

const cms = useCms()
const { t, locale } = useI18n()
const toast = useToast()

const templates = ref<CmsWorkflowTemplateDto[]>([])
const isLoading = ref(true)
const loadError = ref('')

const createOpen = ref(false)
const createForm = reactive({
  name: '',
  description: '',
})
const createFile = ref<File | null>(null)
const creating = ref(false)
const createError = ref('')

const deleteTarget = ref<CmsWorkflowTemplateDto | null>(null)
const deleteOpen = computed({
  get: () => deleteTarget.value !== null,
  set: (open: boolean) => {
    if (!open)
      deleteTarget.value = null
  },
})
const deleting = ref(false)
const deleteError = ref('')

const addTarget = ref<CmsWorkflowTemplateDto | null>(null)
const addOpen = computed({
  get: () => addTarget.value !== null,
  set: (open: boolean) => {
    if (!open)
      addTarget.value = null
  },
})
const addProjects = ref<CmsProjectDto[]>([])
const addProjectsLoading = ref(false)
const addProjectsError = ref('')
const addForm = reactive({
  projectId: undefined as number | undefined,
  entryKey: '',
})
const adding = ref(false)
const addError = ref('')
const savingStarterId = ref<string | null>(null)

async function saveStarterAsTemplate(starter: (typeof STARTER_TEMPLATES)[number]) {
  if (!cms.user.value)
    return
  savingStarterId.value = starter.id
  try {
    await cms.createTemplate({
      name: t(starter.nameKey),
      description: t(starter.descriptionKey),
      workflow: cloneStarterWorkflow(starter) as unknown as Record<string, unknown>,
    })
    toast.add({
      title: t('templates.builtInSavedToast'),
      description: t(starter.nameKey),
      color: 'success',
    })
    await loadTemplates()
  }
  catch (cause) {
    toast.add({
      title: t('templates.builtInSaveFailed'),
      description: localizedCmsError(cause, t('templates.createFailed'), t),
      color: 'error',
    })
  }
  finally {
    savingStarterId.value = null
  }
}

function downloadStarterJson(starter: (typeof STARTER_TEMPLATES)[number]) {
  const json = `${JSON.stringify(cloneStarterWorkflow(starter), null, 2)}\n`
  const blob = new Blob([json], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${starter.id}.json`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

const addProjectOptions = computed(() =>
  addProjects.value.map(projectDoc => ({
    value: projectDoc.id,
    label: projectDoc.groupTitle ? `${projectDoc.title} (${projectDoc.groupTitle})` : projectDoc.title,
  })),
)

function formatDate(value: string): string {
  return formatCmsDate(value, locale.value)
}

async function loadTemplates() {
  if (!cms.user.value) {
    templates.value = []
    isLoading.value = false
    return
  }
  isLoading.value = true
  loadError.value = ''
  try {
    templates.value = await cms.listTemplates()
  }
  catch (cause) {
    loadError.value = localizedCmsError(cause, t('templates.loadFailed'), t)
    templates.value = []
  }
  finally {
    isLoading.value = false
  }
}

watch(
  () => cms.user.value?.id,
  () => {
    if (import.meta.server)
      return
    void loadTemplates()
  },
  { immediate: true },
)

function openCreate() {
  createForm.name = ''
  createForm.description = ''
  createFile.value = null
  createError.value = ''
  createOpen.value = true
}

watch(createFile, (file) => {
  if (file && !createForm.name.trim())
    createForm.name = stripJsonExtension(file.name)
})

async function submitCreate() {
  createError.value = ''
  if (!createForm.name.trim()) {
    createError.value = t('templates.nameRequired')
    return
  }
  if (!createFile.value) {
    createError.value = t('templates.fileRequired')
    return
  }

  creating.value = true
  try {
    let parsed: unknown
    try {
      parsed = JSON.parse(await createFile.value.text())
    }
    catch {
      createError.value = t('templates.invalidJson')
      return
    }
    if (!isWorkflowPayload(parsed)) {
      createError.value = t('templates.invalidWorkflow')
      return
    }
    await cms.createTemplate({
      name: createForm.name.trim(),
      description: createForm.description.trim() || null,
      workflow: parsed as Record<string, unknown>,
    })
    createOpen.value = false
    toast.add({ title: t('templates.createdToast'), description: createForm.name.trim(), color: 'success' })
    await loadTemplates()
  }
  catch (cause) {
    createError.value = localizedCmsError(cause, t('templates.createFailed'), t)
  }
  finally {
    creating.value = false
  }
}

function requestDelete(template: CmsWorkflowTemplateDto) {
  deleteTarget.value = template
  deleteError.value = ''
}

async function confirmDelete() {
  const target = deleteTarget.value
  if (!target)
    return
  deleting.value = true
  deleteError.value = ''
  try {
    await cms.deleteTemplate(target.id)
    deleteTarget.value = null
    toast.add({ title: t('templates.deletedToast'), description: target.name, color: 'success' })
    await loadTemplates()
  }
  catch (cause) {
    deleteError.value = localizedCmsError(cause, t('templates.deleteFailed'), t)
  }
  finally {
    deleting.value = false
  }
}

async function openAddToProject(template: CmsWorkflowTemplateDto) {
  addTarget.value = template
  addForm.projectId = undefined
  addForm.entryKey = template.name
  addError.value = ''
  addProjectsError.value = ''
  addProjectsLoading.value = true
  try {
    const docs = await cms.listProjects()
    addProjects.value = docs.filter(projectDoc => projectDoc.canManage && !projectDoc.deletedAt)
  }
  catch (cause) {
    addProjects.value = []
    addProjectsError.value = localizedCmsError(cause, t('projects.loadFailed'), t)
  }
  finally {
    addProjectsLoading.value = false
  }
}

async function submitAddToProject() {
  const template = addTarget.value
  if (!template)
    return
  addError.value = ''
  if (!addForm.projectId) {
    addError.value = t('templates.selectProjectRequired')
    return
  }
  adding.value = true
  try {
    const targetProject = addProjects.value.find(projectDoc => projectDoc.id === addForm.projectId)
    await cms.addTemplateToProject(template.id, {
      projectId: addForm.projectId,
      entryKey: addForm.entryKey.trim() || undefined,
    })
    addTarget.value = null
    toast.add({
      title: t('templates.addedToProjectToast'),
      description: targetProject
        ? `${template.name} → ${targetProject.title}`
        : template.name,
      color: 'success',
    })
  }
  catch (cause) {
    addError.value = localizedCmsError(cause, t('templates.addToProjectFailed'), t)
  }
  finally {
    adding.value = false
  }
}
</script>

<template>
  <div class="space-y-6">
    <UCard>
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="text-xs font-semibold uppercase tracking-widest text-muted">
            {{ t('nav.templates') }}
          </p>
          <h1 class="mt-2 text-3xl font-semibold text-highlighted">
            {{ t('templates.title') }}
          </h1>
          <p class="mt-2 max-w-2xl text-sm text-muted">
            {{ t('templates.intro') }}
          </p>
        </div>
        <UButton
          v-if="cms.user.value"
          color="primary"
          icon="i-lucide-plus"
          :label="t('templates.newTemplate')"
          @click="openCreate"
        />
      </div>
    </UCard>

    <UCard>
      <div class="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 class="text-lg font-semibold text-highlighted">
            {{ t('templates.builtInTitle') }}
          </h2>
          <p class="mt-1 max-w-3xl text-sm text-muted">
            {{ t('templates.builtInDescription') }}
          </p>
        </div>
        <UBadge color="primary" variant="subtle">
          {{ t('templates.builtInBadge') }}
        </UBadge>
      </div>
      <div class="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <div
          v-for="starter in STARTER_TEMPLATES"
          :key="starter.id"
          class="flex flex-col gap-2 rounded-lg border border-default bg-elevated/30 p-3"
        >
          <div class="flex items-start gap-2">
            <UIcon name="i-lucide-layout-template" class="mt-0.5 size-4 shrink-0 text-primary" />
            <h3 class="text-sm font-semibold text-highlighted">
              {{ t(starter.nameKey) }}
            </h3>
          </div>
          <p class="text-xs leading-relaxed text-muted">
            {{ t(starter.descriptionKey) }}
          </p>
          <div class="mt-auto flex flex-wrap gap-1.5 pt-1">
            <UButton
              :to="{ path: '/node-demo', query: { template: starter.id } }"
              color="primary"
              variant="soft"
              size="xs"
              icon="i-lucide-workflow"
              :label="t('templates.openInEditor')"
            />
            <UButton
              v-if="cms.user.value"
              color="neutral"
              variant="outline"
              size="xs"
              icon="i-lucide-bookmark-plus"
              :label="t('templates.saveBuiltInAsTemplate')"
              :loading="savingStarterId === starter.id"
              @click="saveStarterAsTemplate(starter)"
            />
            <UButton
              color="neutral"
              variant="ghost"
              size="xs"
              icon="i-lucide-download"
              :label="t('templates.downloadJson')"
              @click="downloadStarterJson(starter)"
            />
          </div>
        </div>
      </div>
    </UCard>

    <UCard v-if="!cms.user.value">
      <div class="space-y-4 py-8 text-center">
        <UIcon name="i-lucide-lock" class="mx-auto size-8 text-muted" />
        <p class="text-sm text-muted">
          {{ t('templates.signInRequired') }}
        </p>
        <UButton
          :to="{ path: '/login', query: { redirect: '/templates' } }"
          color="primary"
          icon="i-lucide-log-in"
          :label="t('nav.login')"
        />
      </div>
    </UCard>

    <div v-else-if="isLoading" class="flex items-center gap-2 py-10 text-sm text-muted">
      <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
      {{ t('workflowFiles.loading') }}
    </div>

    <UAlert v-else-if="loadError" color="error" variant="subtle" :title="loadError">
      <template #actions>
        <UButton
          size="xs"
          color="error"
          variant="ghost"
          icon="i-lucide-refresh-cw"
          :label="t('workflowFiles.retry')"
          @click="loadTemplates"
        />
      </template>
    </UAlert>

    <UCard v-else-if="!templates.length">
      <div class="space-y-4 py-8 text-center">
        <UIcon name="i-lucide-layout-template" class="mx-auto size-10 text-muted" />
        <div class="mx-auto max-w-lg space-y-1">
          <p class="text-base font-semibold text-highlighted">
            {{ t('templates.emptyTitle') }}
          </p>
          <p class="text-sm text-muted">
            {{ t('templates.emptyDescription') }}
          </p>
        </div>
        <div class="flex flex-wrap justify-center gap-2">
          <UButton
            color="primary"
            icon="i-lucide-plus"
            :label="t('templates.newTemplate')"
            @click="openCreate"
          />
          <UButton
            to="/workspaces"
            color="neutral"
            variant="outline"
            icon="i-lucide-folders"
            :label="t('nav.workspaces')"
          />
        </div>
      </div>
    </UCard>

    <div v-else class="space-y-3">
      <UCard v-for="template in templates" :key="template.id">
        <div class="flex flex-wrap items-start justify-between gap-4">
          <div class="min-w-0 flex-1 space-y-1.5">
            <div class="flex flex-wrap items-center gap-2">
              <UIcon name="i-lucide-layout-template" class="size-4 shrink-0 text-primary" />
              <h2 class="break-words text-base font-semibold text-highlighted">
                {{ template.name }}
              </h2>
            </div>
            <p v-if="template.description" class="text-sm text-toned">
              {{ template.description }}
            </p>
            <p class="text-xs text-muted">
              {{ t('templates.updatedLabel') }}: {{ formatDate(template.updatedAt) }}
            </p>
          </div>

          <div class="flex shrink-0 flex-wrap items-center gap-2">
            <UButton
              color="primary"
              variant="soft"
              size="xs"
              icon="i-lucide-folder-plus"
              :label="t('templates.addToProject')"
              @click="openAddToProject(template)"
            />
            <UButton
              color="error"
              variant="ghost"
              size="xs"
              icon="i-lucide-trash-2"
              :label="t('templates.deleteTemplate')"
              @click="requestDelete(template)"
            />
          </div>
        </div>
      </UCard>
    </div>

    <UModal
      v-model:open="createOpen"
      :title="t('templates.newTemplate')"
      :description="t('templates.createDescription')"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitCreate">
          <UFormField :label="t('templates.nameLabel')">
            <UInput v-model="createForm.name" class="w-full" autofocus />
          </UFormField>
          <UFormField :label="t('templates.descriptionLabel')">
            <UTextarea
              v-model="createForm.description"
              class="w-full"
              :placeholder="t('templates.descriptionPlaceholder')"
            />
          </UFormField>
          <UFormField :label="t('templates.workflowFileLabel')" :help="t('templates.workflowFileHint')">
            <CmsFileDropzone
              v-model="createFile"
              accept=".json,application/json"
              :label="t('templates.chooseJsonButton')"
              :hint="t('templates.dropJsonHint')"
              :disabled="creating"
            />
          </UFormField>
          <p class="text-xs text-muted">
            {{ t('templates.personalHint') }}
          </p>
          <UAlert v-if="createError" color="error" variant="subtle" :title="createError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          icon="i-lucide-save"
          :label="t('templates.save')"
          :loading="creating"
          :disabled="!createForm.name.trim() || !createFile"
          @click="submitCreate"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="deleteOpen"
      :title="t('templates.deleteTemplate')"
      :description="t('templates.deleteConfirm', { name: deleteTarget?.name ?? '' })"
    >
      <template #body>
        <div class="space-y-3">
          <UAlert
            color="warning"
            variant="subtle"
            icon="i-lucide-alert-triangle"
            :title="t('templates.deleteHintTitle')"
            :description="t('templates.deleteHintDescription')"
          />
          <UAlert v-if="deleteError" color="error" variant="subtle" :title="deleteError" />
        </div>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="error"
          icon="i-lucide-trash-2"
          :label="t('templates.deleteTemplate')"
          :loading="deleting"
          @click="confirmDelete"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="addOpen"
      :title="t('templates.addToProject')"
      :description="t('templates.addToProjectDescription', { name: addTarget?.name ?? '' })"
    >
      <template #body>
        <div class="space-y-4">
          <div v-if="addProjectsLoading" class="flex items-center gap-2 py-4 text-sm text-muted">
            <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
            {{ t('workflowFiles.loading') }}
          </div>
          <UAlert v-else-if="addProjectsError" color="error" variant="subtle" :title="addProjectsError" />
          <UAlert
            v-else-if="!addProjectOptions.length"
            color="info"
            variant="subtle"
            :title="t('templates.noProjectsTitle')"
            :description="t('templates.noProjectsDescription')"
          >
            <template #actions>
              <UButton
                to="/workspaces"
                size="xs"
                color="info"
                variant="soft"
                icon="i-lucide-folders"
                :label="t('nav.workspaces')"
              />
            </template>
          </UAlert>
          <template v-else>
            <UFormField :label="t('templates.targetProjectLabel')">
              <USelect
                v-model="addForm.projectId"
                :items="addProjectOptions"
                value-key="value"
                label-key="label"
                :placeholder="t('projects.selectProjectPlaceholder')"
                class="w-full"
              />
            </UFormField>
            <UFormField :label="t('projects.entryKeyLabel')" :help="t('templates.entryKeyHint')">
              <UInput v-model="addForm.entryKey" class="w-full" />
            </UFormField>
            <UAlert v-if="addError" color="error" variant="subtle" :title="addError" />
          </template>
        </div>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          icon="i-lucide-folder-plus"
          :label="t('templates.addToProject')"
          :loading="adding"
          :disabled="!addForm.projectId || addProjectsLoading"
          @click="submitAddToProject"
        />
      </template>
    </UModal>
  </div>
</template>
