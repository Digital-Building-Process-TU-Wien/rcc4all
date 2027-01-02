<script setup lang="ts">
import type {
  CmsFileEntryDto,
  CmsFileRevisionDto,
  CmsFileType,
  CmsProjectDto,
  CmsWorkflowTemplateDto,
} from '../../../../shared/types/cms'

definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
const router = useRouter()
const cms = useCms()
const { t, locale } = useI18n()
const toast = useToast()
const ctx = useProjectWorkspaceContext()

const project = ctx.project
const entries = ctx.files
const canManage = computed(() => Boolean(project.value?.canManage && !project.value.deletedAt))

const uploadOpen = ref(false)
const uploadPresetType = ref<CmsFileType>('Workflow JSON')
const uploadPresetEntry = ref<CmsFileEntryDto | null>(null)

const expandedEntryIds = ref<Set<number>>(new Set())

const workflows = computed(() => entries.value.filter(entry => entry.type === 'Workflow JSON'))
const hasIfc = computed(() => entries.value.some(entry => entry.type === 'IFC'))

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

const loginRedirect = computed(() => route.fullPath)

// Save as template modal
const templateOpen = ref(false)
const templateTarget = ref<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto } | null>(null)
const templateForm = reactive({ name: '', description: '' })
const savingTemplate = ref(false)
const templateError = ref('')

// Copy to project modal
const copyOpen = ref(false)
const copyTarget = ref<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto } | null>(null)
const copyProjects = ref<CmsProjectDto[]>([])
const copyProjectsLoading = ref(false)
const copyProjectsError = ref('')
const copyForm = reactive({ targetProjectId: undefined as number | undefined, entryKey: '' })
const copying = ref(false)
const copyError = ref('')

// Add from template modal
const addTemplateOpen = ref(false)
const templates = ref<CmsWorkflowTemplateDto[]>([])
const templatesLoading = ref(false)
const templatesError = ref('')
const selectedTemplateId = ref<number | undefined>(undefined)
const addTemplateEntryKey = ref('')
const addingTemplate = ref(false)
const addTemplateError = ref('')

function editorRoute(revisionIdValue?: number) {
  return {
    path: '/node-demo',
    query: {
      project: String(ctx.projectId.value),
      projectTitle: project.value?.title ?? '',
      ...(revisionIdValue ? { workflow: String(revisionIdValue) } : {}),
    },
  }
}

function newWorkflow() {
  return {
    path: '/node-demo',
    query: {
      project: String(ctx.projectId.value),
      projectTitle: project.value?.title ?? '',
      new: '1',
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

function openUpload(presetType: CmsFileType, presetEntry: CmsFileEntryDto | null = null) {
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

function openSaveTemplate(entry: CmsFileEntryDto, revision?: CmsFileRevisionDto) {
  const targetRevision = revision ?? entry.latestRevision ?? entry.revisions?.[0]
  if (!targetRevision)
    return
  templateTarget.value = { entry, revision: targetRevision }
  templateForm.name = stripJsonExtension(entry.entryKey)
  templateForm.description = ''
  templateError.value = ''
  templateOpen.value = true
}

async function submitSaveTemplate() {
  if (!templateTarget.value || !templateForm.name.trim()) {
    templateError.value = t('templates.nameRequired')
    return
  }
  savingTemplate.value = true
  templateError.value = ''
  try {
    await cms.createTemplate({
      name: templateForm.name.trim(),
      description: templateForm.description.trim() || null,
      sourceRevisionId: templateTarget.value.revision.id,
    })
    templateOpen.value = false
    toast.add({
      title: t('templates.savedFromWorkflowToast'),
      description: templateForm.name.trim(),
      color: 'success',
    })
  }
  catch (cause) {
    templateError.value = localizedCmsError(cause, t('templates.createFailed'), t)
  }
  finally {
    savingTemplate.value = false
  }
}

async function openCopyToProject(entry: CmsFileEntryDto) {
  const rev = entry.latestRevision ?? entry.revisions?.[0]
  if (!rev)
    return
  copyTarget.value = { entry, revision: rev }
  copyForm.targetProjectId = undefined
  copyForm.entryKey = entry.entryKey
  copyError.value = ''
  copyOpen.value = true
  copyProjectsLoading.value = true
  copyProjectsError.value = ''
  try {
    const docs = await cms.listProjects()
    copyProjects.value = docs.filter(projectDoc =>
      projectDoc.id !== ctx.projectId.value && projectDoc.canManage && !projectDoc.deletedAt,
    )
  }
  catch (cause) {
    copyProjects.value = []
    copyProjectsError.value = localizedCmsError(cause, t('projects.loadFailed'), t)
  }
  finally {
    copyProjectsLoading.value = false
  }
}

const copyProjectOptions = computed(() =>
  copyProjects.value.map(projectDoc => ({
    value: projectDoc.id,
    label: projectDoc.groupTitle ? `${projectDoc.title} (${projectDoc.groupTitle})` : projectDoc.title,
  })),
)

async function submitCopyToProject() {
  if (!copyTarget.value || !copyForm.targetProjectId) {
    copyError.value = t('projects.copyTargetRequired')
    return
  }
  copying.value = true
  copyError.value = ''
  try {
    const target = copyProjects.value.find(projectDoc => projectDoc.id === copyForm.targetProjectId)
    await cms.copyWorkflowRevisionToProject(copyForm.targetProjectId, {
      sourceRevisionId: copyTarget.value.revision.id,
      entryKey: copyForm.entryKey.trim() || undefined,
    })
    copyOpen.value = false
    toast.add({
      title: t('projects.copiedWorkflowToast'),
      description: target ? `${copyForm.entryKey.trim() || copyTarget.value.entry.entryKey} → ${target.title}` : undefined,
      color: 'success',
    })
  }
  catch (cause) {
    copyError.value = localizedCmsError(cause, t('projects.copyWorkflowFailed'), t)
  }
  finally {
    copying.value = false
  }
}

async function openAddFromTemplate() {
  addTemplateOpen.value = true
  selectedTemplateId.value = undefined
  addTemplateEntryKey.value = ''
  addTemplateError.value = ''
  templatesLoading.value = true
  templatesError.value = ''
  try {
    templates.value = await cms.listTemplates()
  }
  catch (cause) {
    templates.value = []
    templatesError.value = localizedCmsError(cause, t('templates.loadFailed'), t)
  }
  finally {
    templatesLoading.value = false
  }
}

function selectTemplate(template: CmsWorkflowTemplateDto) {
  selectedTemplateId.value = template.id
  addTemplateEntryKey.value = stripJsonExtension(template.name)
}

async function submitAddFromTemplate() {
  if (!selectedTemplateId.value) {
    addTemplateError.value = t('templates.selectRequired')
    return
  }
  addingTemplate.value = true
  addTemplateError.value = ''
  try {
    const templateName = templates.value.find(template => template.id === selectedTemplateId.value)?.name ?? ''
    await cms.addTemplateToProject(selectedTemplateId.value, {
      projectId: ctx.projectId.value,
      entryKey: addTemplateEntryKey.value.trim() || undefined,
    })
    addTemplateOpen.value = false
    toast.add({
      title: t('templates.addedToProjectToast'),
      description: templateName,
      color: 'success',
    })
    await ctx.reloadFiles()
  }
  catch (cause) {
    addTemplateError.value = localizedCmsError(cause, t('templates.addToProjectFailed'), t)
  }
  finally {
    addingTemplate.value = false
  }
}
</script>

<template>
  <section class="space-y-4">
    <UCard>
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div class="max-w-2xl">
          <h2 class="text-xl font-semibold text-highlighted">
            {{ t('projects.workflowHubTitle') }}
          </h2>
          <p class="mt-1 text-sm text-muted">
            {{ t('projects.workflowHubIntro') }}
          </p>
        </div>
        <div v-if="!project?.deletedAt" class="flex flex-wrap items-center gap-2">
          <UButton
            :to="newWorkflow()"
            color="primary"
            icon="i-lucide-plus"
            :label="t('projects.newWorkflow')"
          />
          <UButton
            v-if="canManage"
            color="neutral"
            variant="outline"
            icon="i-lucide-upload"
            :label="t('projects.uploadWorkflow')"
            @click="openUpload('Workflow JSON')"
          />
          <UButton
            v-if="cms.isAuthenticated.value && canManage"
            color="neutral"
            variant="outline"
            icon="i-lucide-layout-template"
            :label="t('projects.addFromTemplate')"
            @click="openAddFromTemplate"
          />
        </div>
      </div>

      <UAlert
        v-if="!cms.isAuthenticated.value"
        class="mt-4"
        color="info"
        variant="subtle"
        icon="i-lucide-log-in"
        :title="t('projects.signInToSaveWorkflows')"
      >
        <template #actions>
          <UButton
            :to="{ path: '/login', query: { redirect: loginRedirect } }"
            size="xs"
            color="primary"
            variant="soft"
            :label="t('nav.login')"
          />
        </template>
      </UAlert>

      <UAlert
        v-if="!hasIfc && !project?.deletedAt"
        class="mt-4"
        color="warning"
        variant="subtle"
        icon="i-lucide-file-warning"
        :title="t('projects.noIfcTitle')"
        :description="t('projects.noIfcDescription')"
      >
        <template #actions>
          <UButton
            v-if="canManage"
            size="xs"
            color="warning"
            variant="soft"
            icon="i-lucide-upload"
            :label="t('projects.uploadIfc')"
            @click="openUpload('IFC')"
          />
        </template>
      </UAlert>
    </UCard>

    <UCard v-if="!workflows.length">
      <div class="space-y-5 py-6 text-center">
        <UIcon name="i-lucide-workflow" class="mx-auto size-10 text-muted" />
        <div class="mx-auto max-w-lg space-y-1">
          <p class="text-base font-semibold text-highlighted">
            {{ t('projects.noWorkflowsTitle') }}
          </p>
          <p class="text-sm text-muted">
            {{ t('projects.noWorkflowsDescription') }}
          </p>
        </div>
        <div v-if="!project?.deletedAt" class="flex flex-wrap justify-center gap-2">
          <UButton
            :to="newWorkflow()"
            color="primary"
            icon="i-lucide-plus"
            :label="t('projects.createFirstWorkflow')"
          />
          <UButton
            v-if="canManage"
            color="neutral"
            variant="outline"
            icon="i-lucide-upload"
            :label="t('projects.uploadWorkflow')"
            @click="openUpload('Workflow JSON')"
          />
          <UButton
            v-if="cms.isAuthenticated.value && canManage"
            color="neutral"
            variant="outline"
            icon="i-lucide-layout-template"
            :label="t('projects.addFromTemplate')"
            @click="openAddFromTemplate"
          />
        </div>
        <div class="mx-auto grid max-w-2xl gap-2 text-left text-xs text-muted sm:grid-cols-3">
          <div class="rounded-lg border border-default bg-elevated/40 p-3">
            <span class="font-semibold text-default">1.</span> {{ t('projects.workflowStepOne') }}
          </div>
          <div class="rounded-lg border border-default bg-elevated/40 p-3">
            <span class="font-semibold text-default">2.</span> {{ t('projects.workflowStepTwo') }}
          </div>
          <div class="rounded-lg border border-default bg-elevated/40 p-3">
            <span class="font-semibold text-default">3.</span> {{ t('projects.workflowStepThree') }}
          </div>
        </div>
      </div>
    </UCard>

    <div v-else class="space-y-3">
      <UCard v-for="entry in workflows" :key="entry.id">
        <div class="space-y-3">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="min-w-0 space-y-1">
              <div class="flex flex-wrap items-center gap-2">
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
                v-if="!project?.deletedAt"
                :to="editorRoute(entry.latestRevision?.id ?? entry.revisions?.[0]?.id)"
                color="primary"
                variant="soft"
                size="xs"
                icon="i-lucide-workflow"
                :label="t('projects.openInEditor')"
              />
              <UButton
                v-if="entry.latestRevision"
                color="neutral"
                variant="outline"
                size="xs"
                icon="i-lucide-eye"
                :label="t('projects.viewJson')"
                @click="openRevisionViewer(entry.latestRevision.id)"
              />
              <UButton
                v-if="cms.isAuthenticated.value && entry.latestRevision"
                color="neutral"
                variant="outline"
                size="xs"
                icon="i-lucide-layout-template"
                :label="t('templates.saveAsTemplate')"
                @click="openSaveTemplate(entry)"
              />
              <UButton
                v-if="cms.isAuthenticated.value && entry.latestRevision"
                color="neutral"
                variant="outline"
                size="xs"
                icon="i-lucide-copy"
                :label="t('projects.copyToProject')"
                @click="openCopyToProject(entry)"
              />
              <UButton
                v-if="entry.latestRevision"
                :to="cms.getFileRevisionDownloadUrl(entry.latestRevision.id)"
                external
                target="_blank"
                color="neutral"
                variant="ghost"
                size="xs"
                icon="i-lucide-download"
                :aria-label="t('projects.download')"
                :title="t('projects.download')"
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
                <span class="text-muted">{{ formatDate(rev.createdAt) }}</span>
              </div>
              <div class="flex flex-wrap items-center gap-1">
                <UButton
                  color="neutral"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-eye"
                  :label="t('projects.viewJson')"
                  @click="openRevisionViewer(rev.id)"
                />
                <UButton
                  v-if="!project?.deletedAt"
                  :to="editorRoute(rev.id)"
                  color="primary"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-workflow"
                  :label="t('projects.openInEditor')"
                />
                <UButton
                  v-if="cms.isAuthenticated.value"
                  color="neutral"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-layout-template"
                  :label="t('templates.saveAsTemplate')"
                  @click="openSaveTemplate(entry, rev)"
                />
                <UButton
                  :to="cms.getFileRevisionDownloadUrl(rev.id)"
                  external
                  target="_blank"
                  color="neutral"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-download"
                  :aria-label="t('projects.download')"
                  :title="t('projects.download')"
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

    <UModal
      v-model:open="templateOpen"
      :title="t('templates.saveAsTemplate')"
      :description="t('templates.saveAsTemplateDescription', { name: templateTarget?.entry.entryKey ?? '' })"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitSaveTemplate">
          <UFormField :label="t('templates.nameLabel')">
            <UInput v-model="templateForm.name" class="w-full" autofocus />
          </UFormField>
          <UFormField :label="t('templates.descriptionLabel')">
            <UTextarea v-model="templateForm.description" class="w-full" :placeholder="t('templates.descriptionPlaceholder')" />
          </UFormField>
          <p class="text-xs text-muted">
            {{ t('templates.personalHint') }}
          </p>
          <UAlert v-if="templateError" color="error" variant="subtle" :title="templateError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          icon="i-lucide-save"
          :label="t('templates.save')"
          :loading="savingTemplate"
          :disabled="!templateForm.name.trim()"
          @click="submitSaveTemplate"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="copyOpen"
      :title="t('projects.copyToProject')"
      :description="t('projects.copyToProjectDescription', { name: copyTarget?.entry.entryKey ?? '' })"
    >
      <template #body>
        <div class="space-y-4">
          <div v-if="copyProjectsLoading" class="flex items-center gap-2 py-4 text-sm text-muted">
            <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
            {{ t('workflowFiles.loading') }}
          </div>
          <UAlert v-else-if="copyProjectsError" color="error" variant="subtle" :title="copyProjectsError" />
          <UAlert
            v-else-if="!copyProjectOptions.length"
            color="info"
            variant="subtle"
            :title="t('projects.noCopyTargets')"
            :description="t('projects.noCopyTargetsHint')"
          />
          <template v-else>
            <UFormField :label="t('projects.targetProjectLabel')" :help="t('projects.copyRequiresManageHint')">
              <USelect
                v-model="copyForm.targetProjectId"
                :items="copyProjectOptions"
                value-key="value"
                label-key="label"
                :placeholder="t('projects.selectProjectPlaceholder')"
                class="w-full"
              />
            </UFormField>
            <UFormField :label="t('projects.entryKeyLabel')" :help="t('projects.copyEntryKeyHint')">
              <UInput v-model="copyForm.entryKey" class="w-full" />
            </UFormField>
            <UAlert v-if="copyError" color="error" variant="subtle" :title="copyError" />
          </template>
        </div>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          icon="i-lucide-copy"
          :label="t('projects.copyToProject')"
          :loading="copying"
          :disabled="!copyForm.targetProjectId || copyProjectsLoading"
          @click="submitCopyToProject"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="addTemplateOpen"
      :title="t('projects.addFromTemplate')"
      :description="t('templates.addToProjectDescription', { project: project?.title ?? '' })"
      :ui="{ content: 'sm:max-w-2xl' }"
    >
      <template #body>
        <div class="space-y-4">
          <div v-if="templatesLoading" class="flex items-center gap-2 py-4 text-sm text-muted">
            <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
            {{ t('workflowFiles.loading') }}
          </div>
          <UAlert v-else-if="templatesError" color="error" variant="subtle" :title="templatesError" />
          <UAlert
            v-else-if="!templates.length"
            color="info"
            variant="subtle"
            :title="t('templates.noTemplatesTitle')"
            :description="t('templates.noTemplatesHint')"
          >
            <template #actions>
              <UButton
                to="/templates"
                size="xs"
                color="info"
                variant="soft"
                icon="i-lucide-layout-template"
                :label="t('nav.templates')"
              />
            </template>
          </UAlert>
          <template v-else>
            <div class="max-h-64 space-y-2 overflow-y-auto">
              <button
                v-for="template in templates"
                :key="template.id"
                type="button"
                class="flex w-full items-start gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors"
                :class="selectedTemplateId === template.id
                  ? 'border-primary bg-primary/10'
                  : 'border-default bg-elevated/30 hover:bg-elevated'"
                @click="selectTemplate(template)"
              >
                <UIcon
                  :name="selectedTemplateId === template.id ? 'i-lucide-check-circle' : 'i-lucide-layout-template'"
                  class="mt-0.5 size-4 shrink-0"
                  :class="selectedTemplateId === template.id ? 'text-primary' : 'text-muted'"
                />
                <span class="min-w-0">
                  <span class="block truncate text-sm font-medium text-highlighted">{{ template.name }}</span>
                  <span v-if="template.description" class="mt-0.5 block text-xs text-muted">{{ template.description }}</span>
                  <span class="mt-0.5 block text-xs text-muted">{{ formatDate(template.updatedAt) }}</span>
                </span>
              </button>
            </div>
            <UFormField :label="t('projects.entryKeyLabel')" :help="t('projects.copyEntryKeyHint')">
              <UInput v-model="addTemplateEntryKey" class="w-full" />
            </UFormField>
            <UAlert v-if="addTemplateError" color="error" variant="subtle" :title="addTemplateError" />
          </template>
        </div>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          icon="i-lucide-plus"
          :label="t('templates.addToProject')"
          :loading="addingTemplate"
          :disabled="!selectedTemplateId"
          @click="submitAddFromTemplate"
        />
      </template>
    </UModal>
  </section>
</template>
