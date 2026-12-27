<script setup lang="ts">
import type { Connection, Node } from '@vue-flow/core'
import type { WorkflowExecutionMeta } from '#shared/types/workflow-files'
import type { EditorDraftRecord } from '~/utils/editor-drafts'
import type { AvailableNode, NodeData, SupportedLocale } from '~/utils/nodes'
import { nanoid } from 'nanoid'
import { parsePositiveInt } from '~~/cms-layer/shared/utils/cms-refs'
import SlideOver from '~/components/nodes/Slideover.vue'
import SubworkflowBreadcrumbs from '~/components/nodes/SubworkflowBreadcrumbs.vue'
import WorkflowFileActions from '~/components/nodes/WorkflowFileActions.vue'
import WorkflowNode from '~/components/nodes/WorkflowNode.vue'
import { openNodeSettingsKey } from '~/composables/useNodeSettings'
import GetElementCreationPositionDoorNode from '~/nodes/GetElementCreationPositionDoor/GetElementCreationPositionDoorNode.vue'
import OpeningSurfaceNode from '~/nodes/OpeningSurface/OpeningSurfaceNode.vue'
import SubworkflowInput from '~/nodes/SubworkflowInput/SubworkflowInput.vue'
import SubworkflowNode from '~/nodes/SubworkflowNode/SubworkflowNode.vue'
import SubworkflowOutput from '~/nodes/SubworkflowOutput/SubworkflowOutput.vue'
import { useFlowStore } from '~/stores/flow'
import {
  applyBcfContextToWorkflow,
  resolveBcfContextDefaults,
} from '~/utils/bcf-defaults'
import {
  buildDraftKey,
  clearEditorDraft,
  loadEditorDraft,
  saveEditorDraft,
  workflowHasContent,
} from '~/utils/editor-drafts'
import { findVisibleNodePosition } from '~/utils/node-layout'
import {
  createNodeData,
  getAvailableNodeNames,
  getAvailableNodes,
} from '~/utils/nodes'
import { cloneStarterWorkflow, getStarterTemplate } from '~/utils/starter-templates'

import '@vue-flow/core/dist/style.css'
import '@vue-flow/core/dist/theme-default.css'

definePageMeta({
  layout: 'empty',
})

const { locale, t } = useI18n()

const availableNodes = computed(() => {
  const nodes = getAvailableNodes(locale.value as SupportedLocale)
  nodes.push({
    nodeName: 'JsonOutput',
    label: t('node.jsonOutput.title'),
    categories: ['Other'],
    description: t('node.jsonOutput.description'),
  })
  nodes.push({
    nodeName: 'subworkflow',
    label: t('node.subworkflow.title'),
    categories: ['Other'],
    description: t('node.subworkflow.description'),
  })
  return nodes
})

const nodeTypes: Record<string, any> = {
  custom: markRaw(WorkflowNode),
  subworkflow: markRaw(SubworkflowNode),
  subworkflow_input: markRaw(SubworkflowInput),
  subworkflow_output: markRaw(SubworkflowOutput),
}
for (const nodeName of getAvailableNodeNames())
  nodeTypes[nodeName] = markRaw(WorkflowNode)
nodeTypes.JsonOutput = markRaw(WorkflowNode)
nodeTypes.opening_surface = markRaw(OpeningSurfaceNode)
nodeTypes.get_element_creation_position_door = markRaw(GetElementCreationPositionDoorNode)

const overlay = useOverlay()
const slideover = overlay.create(SlideOver)

function openNodeSettings(nodeId: string) {
  slideover.open({
    isOpen: true,
    nodeId,
  })
}

provide(openNodeSettingsKey, openNodeSettings)

const route = useRoute()
const router = useRouter()
const store = useFlowStore()
const toast = useToast()
const cmsEnabled = useCmsEnabled()
const cms = useCms()

const { hasNodes, nodeCount, viewport, breadcrumbs } = storeToRefs(store)
const { setNodes, setEdges, fitView } = store
const nodes = computed(() => Object.values(store.nodesById))
const fileActionsRef = ref<InstanceType<typeof WorkflowFileActions> | null>(null)

const queryError = ref<{ title: string, description?: string } | null>(null)
const leavePromptVisible = ref(false)
const clearConfirmOpen = ref(false)
const draftPromptOpen = ref(false)
const pendingDraft = ref<EditorDraftRecord | null>(null)
const pendingDraftKey = ref<string | null>(null)
let pendingLeavePath: string | null = null
let allowLeave = false
let saveBeforeLeave = false
let draftReady = false
let draftApplying = false
let draftTimer: ReturnType<typeof setTimeout> | null = null
let lastDraftKey: string | null = null
let loadedTemplateThisVisit = false
let startedNewWorkflowThisVisit = false

const leavePromptOpen = computed({
  get: () => leavePromptVisible.value,
  set: (open: boolean) => {
    if (!open && leavePromptVisible.value)
      handleStay()
    else
      leavePromptVisible.value = open
  },
})

const sidebarBackTarget = computed(() =>
  store.cmsProject ? `/projects/${store.cmsProject.id}/files` : '/',
)
const sidebarBackLabel = computed(() =>
  store.cmsProject ? t('projects.backToProject') : t('library.backHome'),
)

if (!hasNodes.value) {
  setNodes([])
  setEdges([])
}

function readSingleQueryParam(raw: unknown): string {
  if (typeof raw === 'string')
    return raw.trim()
  if (Array.isArray(raw) && typeof raw[0] === 'string')
    return raw[0].trim()
  return ''
}

function currentDraftKey(): string {
  const userId = cmsEnabled ? cms.user.value?.id ?? null : null
  const projectId = store.cmsProject?.id ?? null
  if (projectId !== null)
    return buildDraftKey({ userId, projectId, workflowRevisionId: store.activeWorkflowRevisionId })
  return buildDraftKey({ userId, projectId: null, localPath: store.activeWorkflowPath })
}

function formatDraftTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime()))
    return value
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

function persistDraft() {
  if (!import.meta.client || !draftReady || !store.isWorkflowDirty || !hasNodes.value)
    return
  const workflow = store.exportWorkflow()
  if (!workflowHasContent(workflow))
    return
  const key = currentDraftKey()
  saveEditorDraft(window.localStorage, key, {
    version: 1,
    savedAt: new Date().toISOString(),
    workflow,
    activeWorkflowPath: store.activeWorkflowPath,
    activeWorkflowSource: store.activeWorkflowSource,
    activeWorkflowRevisionId: store.activeWorkflowRevisionId,
    cmsRevisionIds: { ...store.cmsRevisionIds },
    cmsRevisionInfo: { ...store.cmsRevisionInfo },
  })
  lastDraftKey = key
}

function checkForSavedDraft() {
  if (!import.meta.client || loadedTemplateThisVisit || startedNewWorkflowThisVisit)
    return
  // Returning from the results view keeps the live workflow in the store.
  if (hasNodes.value && store.isWorkflowDirty)
    return
  const key = currentDraftKey()
  const draft = loadEditorDraft(window.localStorage, key)
  if (!draft || !workflowHasContent(draft.workflow))
    return
  pendingDraftKey.value = key
  pendingDraft.value = draft
  draftPromptOpen.value = true
}

async function restorePendingDraft() {
  const draft = pendingDraft.value
  if (!draft)
    return
  draftApplying = true
  try {
    store.hydrate(draft.workflow)
    store.setActiveWorkflowPath(draft.activeWorkflowPath)
    store.setActiveWorkflowSource(draft.activeWorkflowSource)
    store.setActiveWorkflowRevisionId(draft.activeWorkflowRevisionId)
    for (const [refPath, revisionId] of Object.entries(draft.cmsRevisionIds))
      store.setCmsRevisionId(refPath, revisionId)
    for (const [refPath, info] of Object.entries(draft.cmsRevisionInfo))
      store.setCmsRevisionInfo(refPath, info)
    store.markWorkflowDirty()
  }
  finally {
    pendingDraft.value = null
    pendingDraftKey.value = null
    draftPromptOpen.value = false
  }
  await handleWorkflowLoaded()
  lastDraftKey = currentDraftKey()
  draftApplying = false
  draftReady = true
  toast.add({ title: t('editor.draftRestored'), color: 'success' })
}

function discardPendingDraft() {
  clearEditorDraft(import.meta.client ? window.localStorage : null, pendingDraftKey.value)
  pendingDraft.value = null
  pendingDraftKey.value = null
  draftPromptOpen.value = false
  draftReady = true
}

async function syncProjectModelContext(options: { autoAssign: boolean, notify: boolean }) {
  if (!cmsEnabled || !store.cmsProject)
    return

  try {
    const items = await listCmsEditorFiles(store.cmsProject.id, 'ifc')
    const main = store.files.find(file => file.slug === 'main')

    if (main?.path) {
      const match = items.find(item => item.ref === main.path && (!main.hash || item.hash === main.hash))
        ?? items.find(item => item.ref === main.path)
      if (match?.revisionNumber !== undefined && match.createdAt)
        store.setCmsRevisionInfo(main.path, { number: match.revisionNumber, createdAt: match.createdAt })
      return
    }

    for (const file of store.files) {
      if (!file.path || !file.path.includes('.'))
        continue
      const match = items.find(item => item.ref === file.path && (!file.hash || item.hash === file.hash))
      if (match?.revisionNumber !== undefined && match.createdAt)
        store.setCmsRevisionInfo(file.path, { number: match.revisionNumber, createdAt: match.createdAt })
    }

    if (!options.autoAssign || main?.path)
      return

    const latest = items.find(item => item.cmsRevisionId !== undefined)
    if (!latest?.cmsRevisionId)
      return

    store.setCmsRevisionId(latest.ref, latest.cmsRevisionId)
    if (latest.revisionNumber !== undefined && latest.createdAt)
      store.setCmsRevisionInfo(latest.ref, { number: latest.revisionNumber, createdAt: latest.createdAt })
    store.setMainFile({ path: latest.ref, hash: latest.hash ?? '' })

    if (options.notify) {
      toast.add({
        title: t('editor.mainAutoAssigned'),
        description: t('editor.mainAutoAssignedDescription', {
          name: latest.label,
          rev: latest.revisionNumber ?? 1,
        }),
        color: 'info',
      })
    }
  }
  catch {
    if (options.notify) {
      toast.add({
        title: t('editor.mainAutoAssignFailed'),
        color: 'warning',
      })
    }
  }
}

async function initializeFromRoute() {
  if (!cmsEnabled)
    return

  const rawProject = readSingleQueryParam(route.query.project)
  const projectTitle = readSingleQueryParam(route.query.projectTitle)
  const rawWorkflow = readSingleQueryParam(route.query.workflow)
  const isNewWorkflow = readSingleQueryParam(route.query.new) === '1'

  const projectId = rawProject ? parsePositiveInt(rawProject) : null
  if (rawProject && projectId === null)
    queryError.value = { title: t('editor.invalidProjectLink') }

  if (projectId !== null) {
    store.setCmsProject({
      id: projectId,
      title: projectTitle || undefined,
    })
    try {
      const loadedProject = await cms.getProject(projectId, { includeDeleted: true })
      store.setCmsProject({
        id: loadedProject.id,
        title: loadedProject.title,
      })
      if (loadedProject.deletedAt)
        queryError.value = { title: t('editor.projectInTrash') }
    }
    catch (cause) {
      queryError.value = {
        title: t('editor.projectLoadFailed'),
        description: localizedCmsError(cause, t('projects.loadFailed'), t),
      }
    }
  }

  const rawTemplate = readSingleQueryParam(route.query.template)
  if (rawTemplate) {
    const starter = getStarterTemplate(rawTemplate)
    if (!starter) {
      queryError.value = { title: t('editor.templateLoadFailed') }
    }
    else {
      loadedTemplateThisVisit = true
      store.hydrate(cloneStarterWorkflow(starter))
      store.setActiveWorkflowPath(null)
      store.setActiveWorkflowSource(null)
      store.setActiveWorkflowRevisionId(null)
      const nextQuery = { ...route.query }
      delete nextQuery.template
      delete nextQuery.new
      delete nextQuery.workflow
      void router.replace({ query: nextQuery }).catch(() => {})
      await handleWorkflowLoaded()
      if (projectId !== null && !queryError.value)
        await syncProjectModelContext({ autoAssign: true, notify: false })
      return
    }
  }

  if (isNewWorkflow) {
    startedNewWorkflowThisVisit = true
    store.clear()
    const nextQuery = { ...route.query }
    delete nextQuery.new
    delete nextQuery.workflow
    void router.replace({ query: nextQuery }).catch(() => {})
    await syncProjectModelContext({ autoAssign: true, notify: true })
    return
  }

  const workflowRevisionId = rawWorkflow ? parsePositiveInt(rawWorkflow) : null
  if (rawWorkflow && workflowRevisionId === null)
    queryError.value = { title: t('editor.invalidWorkflowLink') }

  if (workflowRevisionId !== null) {
    if (projectId === null && !queryError.value)
      queryError.value = { title: t('editor.workflowWithoutProject') }

    try {
      const loaded = await loadCmsWorkflowFile(store.cmsProject?.id ?? null, workflowRevisionId)
      store.hydrate(loaded.workflow)
      store.setActiveWorkflowPath(loaded.label)
      store.setActiveWorkflowSource('cms')
      store.setActiveWorkflowRevisionId(workflowRevisionId)
      await handleWorkflowLoaded()
      await syncProjectModelContext({ autoAssign: true, notify: false })
    }
    catch (cause) {
      const message = localizedCmsError(cause, t('workflowFiles.loadFailed'), t)
      queryError.value = {
        title: t('workflowFiles.loadFailed'),
        description: message,
      }
      toast.add({
        title: t('workflowFiles.loadFailed'),
        description: message,
        color: 'error',
      })
    }
  }

  if (projectId !== null && !queryError.value)
    await syncProjectModelContext({ autoAssign: true, notify: false })
}

function handleBeforeUnload(event: BeforeUnloadEvent) {
  if (!store.isWorkflowDirty)
    return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(async () => {
  window.addEventListener('beforeunload', handleBeforeUnload)
  await initializeFromRoute()
  await nextTick()
  checkForSavedDraft()
  if (!pendingDraft.value)
    draftReady = true
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', handleBeforeUnload)
  if (draftTimer)
    clearTimeout(draftTimer)
})

watch(
  [
    () => store.nodesById,
    () => store.edges,
    () => store.files,
    () => store.activeWorkflowPath,
    () => store.activeWorkflowSource,
    () => store.activeWorkflowRevisionId,
  ],
  () => {
    if (!draftReady || draftApplying || !import.meta.client)
      return
    if (draftTimer) {
      clearTimeout(draftTimer)
      draftTimer = null
    }
    if (!store.isWorkflowDirty) {
      clearEditorDraft(window.localStorage, lastDraftKey ?? currentDraftKey())
      lastDraftKey = null
      return
    }
    draftTimer = setTimeout(persistDraft, 350)
  },
  { deep: true },
)

onBeforeRouteLeave((to) => {
  if (allowLeave || !store.isWorkflowDirty)
    return true
  pendingLeavePath = to.fullPath
  leavePromptVisible.value = true
  return false
})

function handleStay() {
  pendingLeavePath = null
  saveBeforeLeave = false
  leavePromptVisible.value = false
}

async function handleDiscardAndLeave() {
  const target = pendingLeavePath
  pendingLeavePath = null
  saveBeforeLeave = false
  leavePromptVisible.value = false
  if (!target)
    return
  if (import.meta.client) {
    clearEditorDraft(window.localStorage, lastDraftKey)
    clearEditorDraft(window.localStorage, currentDraftKey())
  }
  lastDraftKey = null
  store.markWorkflowSaved()
  allowLeave = true
  try {
    await router.push(target)
  }
  finally {
    allowLeave = false
  }
}

function handleSaveFromPrompt() {
  saveBeforeLeave = true
  leavePromptVisible.value = false
  fileActionsRef.value?.openSave()
}

function handleWorkflowSaved() {
  if (import.meta.client) {
    clearEditorDraft(window.localStorage, lastDraftKey)
    clearEditorDraft(window.localStorage, currentDraftKey())
    if (store.cmsProject && store.activeWorkflowRevisionId !== null) {
      const userId = cmsEnabled ? cms.user.value?.id ?? null : null
      clearEditorDraft(window.localStorage, buildDraftKey({
        userId,
        projectId: store.cmsProject.id,
        workflowRevisionId: null,
      }))
    }
  }
  lastDraftKey = null
  if (!saveBeforeLeave)
    return
  saveBeforeLeave = false
  const target = pendingLeavePath
  pendingLeavePath = null
  if (!target)
    return
  allowLeave = true
  router.push(target).finally(() => {
    allowLeave = false
  })
}

function handleSaveCancelled() {
  if (!saveBeforeLeave)
    return
  saveBeforeLeave = false
  pendingLeavePath = null
}

function handleConnect(params: Connection) {
  const result = store.connectNodes(params)
  if (result.status !== 'ambiguous' && result.status !== 'incompatible')
    return

  const sourceNode = store.nodesById[params.source]
  const targetNode = store.nodesById[params.target]
  const source = sourceNode?.data?.label || sourceNode?.data?.nodeName || params.source
  const target = targetNode?.data?.label || targetNode?.data?.nodeName || params.target

  if (result.status === 'ambiguous') {
    toast.add({
      title: t('editor.autoBindAmbiguousTitle'),
      description: t('editor.autoBindAmbiguousDescription', {
        source,
        target,
        inputs: result.ambiguousInputs.join(', '),
      }),
      color: 'warning',
    })
    return
  }

  toast.add({
    title: t('editor.autoBindIncompatibleTitle'),
    description: t('editor.autoBindIncompatibleDescription', { source, target }),
    color: 'warning',
  })
}

function handleNodeClick(params: { node: Node<NodeData>, event: MouseEvent | TouchEvent }) {
  const { node, event } = params
  // Modifier clicks build a multi-selection; the panel would cover the canvas.
  if ('shiftKey' in event && (event.shiftKey || event.ctrlKey || event.metaKey)) {
    slideover.close()
    return
  }

  // A subworkflow opens on double click. Opening the modal panel on the first
  // click would swallow the second one, so its settings live behind the gear icon.
  if (node.data?.nodeName === 'subworkflow')
    return

  openNodeSettings(node.id)
}

function handleSelectionStart() {
  slideover.close()
}

async function handleNodeDoubleClick(params: { node: Node<NodeData> }) {
  if (params.node.data?.nodeName !== 'subworkflow')
    return
  slideover.close()
  if (store.enterSubworkflow(params.node.id)) {
    await nextTick()
    fitView(0.3)
  }
}

function parseScopeQuery(raw: unknown): string[] {
  if (typeof raw !== 'string' || !raw.trim())
    return []
  return raw.split(',').map(id => id.trim()).filter(Boolean)
}

function currentScopePath(): string[] {
  return breadcrumbs.value
    .slice(1)
    .map(item => item.nodeId)
    .filter((id): id is string => Boolean(id))
}

let isSyncingRouteScope = false

watch(
  () => breadcrumbs.value.map(item => item.nodeId ?? '').join(','),
  async () => {
    if (isSyncingRouteScope)
      return
    const nextPath = currentScopePath()
    const currentQueryPath = parseScopeQuery(route.query.scope)
    if (nextPath.join(',') === currentQueryPath.join(','))
      return

    isSyncingRouteScope = true
    try {
      const nextQuery = { ...route.query }
      if (nextPath.length > 0)
        nextQuery.scope = nextPath.join(',')
      else
        delete nextQuery.scope
      await router.push({ query: nextQuery })
    }
    finally {
      isSyncingRouteScope = false
    }
  },
)

watch(
  () => route.query.scope,
  async (rawScope) => {
    if (isSyncingRouteScope)
      return
    const targetPath = parseScopeQuery(rawScope)
    const currentPath = currentScopePath()
    if (targetPath.join(',') === currentPath.join(','))
      return

    isSyncingRouteScope = true
    try {
      slideover.close()
      let common = 0
      while (
        common < currentPath.length
        && common < targetPath.length
        && currentPath[common] === targetPath[common]
      ) {
        common++
      }

      if (common < currentPath.length)
        store.goToScope(common)

      for (let i = common; i < targetPath.length; i++) {
        if (!store.enterSubworkflow(targetPath[i]!))
          break
      }

      await nextTick()
      fitView(0.24)
    }
    finally {
      isSyncingRouteScope = false
    }
  },
)

async function handleBreadcrumb(index: number) {
  if (index === breadcrumbs.value.length - 1)
    return
  store.goToScope(index)
  await nextTick()
  fitView(0.24)
}

function handleBreadcrumbRename(name: string) {
  store.renameActiveSubworkflow(name)
}

const insideSubworkflow = computed(() => breadcrumbs.value.length > 1)
const hasMainModel = computed(() =>
  store.files.some(file => file.slug === 'main' && !!file.path),
)
const hasSubworkflowOutput = computed(() =>
  store.nodes.some(node => node.data?.nodeName === 'subworkflow_output'),
)

function handleAddPort(kind: 'input' | 'output') {
  store.addSubworkflowPort(kind)
}

async function handleExtract(nodeIds: string[]) {
  const result = store.extractToSubworkflow(nodeIds, t('node.subworkflow.defaultName'))
  if (!result.ok) {
    toast.add({
      title: t('editor.extractFailed'),
      description: result.reason === 'output-conflict'
        ? t('editor.extractOutputConflict', {
            references: result.details.join(', '),
          })
        : result.reason === 'meta-node'
          ? t('editor.extractMetaNode')
          : t('editor.extractEmpty'),
      color: 'error',
    })
    return
  }

  if (store.enterSubworkflow(result.nodeId)) {
    await nextTick()
    fitView(0.3)
  }
}

function getVisibleFlowBounds() {
  const canvas = document.querySelector('.vue-flow') as HTMLElement | null
  const rect = canvas?.getBoundingClientRect()
  const width = rect?.width || window.innerWidth * 0.6
  const height = rect?.height || window.innerHeight * 0.7
  const viewportState = store.viewport
  const zoom = viewportState.zoom || 1
  return {
    minX: -viewportState.x / zoom,
    maxX: (width - viewportState.x) / zoom,
    minY: -viewportState.y / zoom,
    maxY: (height - viewportState.y) / zoom,
  }
}

function getNextNodePosition() {
  return findVisibleNodePosition(
    store.nodes.map(node => ({ x: node.position.x, y: node.position.y })),
    getVisibleFlowBounds(),
  )
}

function addNodeToCanvas(availableNode: AvailableNode, position?: { x: number, y: number }) {
  const shouldFitView = nodes.value.length === 0
  const placement = position ? { position, needsFit: false } : getNextNodePosition()

  store.addNodes({
    id: nanoid(),
    type: availableNode.nodeName,
    position: placement.position,
    data: createNodeData(availableNode),
  })

  if ((shouldFitView || placement.needsFit) && !position) {
    fitView(0.24)
  }
}

function requestClearCanvas() {
  if (!hasNodes.value)
    return
  clearConfirmOpen.value = true
}

function confirmClearCanvas() {
  clearConfirmOpen.value = false
  if (import.meta.client) {
    clearEditorDraft(window.localStorage, lastDraftKey)
    clearEditorDraft(window.localStorage, currentDraftKey())
  }
  lastDraftKey = null
  store.clear()
  const nextQuery = { ...route.query }
  delete nextQuery.workflow
  delete nextQuery.new
  void router.replace({ query: nextQuery }).catch(() => {})
}

async function handleWorkflowLoaded() {
  // The panel points at a node id that the loaded workflow no longer has.
  slideover.close()
  await nextTick()
  fitView(0.24)
  if (cmsEnabled && store.cmsProject && !queryError.value)
    await syncProjectModelContext({ autoAssign: true, notify: false })
}

async function runWorkflow() {
  if (!hasNodes.value || !hasMainModel.value)
    return
  const payload = JSON.parse(JSON.stringify(store.exportWorkflow())) as ReturnType<typeof store.exportWorkflow>
  const exported = applyBcfContextToWorkflow(payload, resolveBcfContextDefaults({
    projectTitle: store.cmsProject?.title,
    userName: cms.user.value?.name,
    userEmail: cms.user.value?.email,
    workflowPath: store.activeWorkflowPath,
  }))
  store.setWorkflowData(exported)
  const meta: WorkflowExecutionMeta = {}
  if (store.cmsProject) {
    meta.cmsProjectId = store.cmsProject.id
  }
  if (store.activeWorkflowRevisionId) {
    meta.cmsWorkflowRevisionId = store.activeWorkflowRevisionId
  }
  if (Object.keys(store.cmsRevisionIds).length > 0) {
    meta.cmsRevisionIds = { ...store.cmsRevisionIds }
  }
  store.setExecutionMeta(
    meta.cmsProjectId || meta.cmsWorkflowRevisionId || meta.cmsRevisionIds ? meta : null,
  )

  allowLeave = true
  router.push({
    path: '/results',
  }).finally(() => {
    allowLeave = false
  })
}
</script>

<template>
  <div class="flex h-screen flex-col overflow-hidden bg-default text-default">
    <AppHeader compact />

    <div class="min-h-0 flex-1">
      <UDashboardGroup class="relative h-full">
        <NodeLibrarySidebar
          :has-nodes="hasNodes"
          :has-main-model="hasMainModel"
          :node-count="nodeCount"
          :inside-subworkflow="insideSubworkflow"
          :has-subworkflow-output="hasSubworkflowOutput"
          :back-target="sidebarBackTarget"
          :back-label="sidebarBackLabel"
          @add-node="addNodeToCanvas"
          @add-input="handleAddPort('input')"
          @add-output="handleAddPort('output')"
          @run-workflow="runWorkflow"
          @clear-canvas="requestClearCanvas"
        />

        <UDashboardPanel class="min-h-0 min-w-0">
          <template #default>
            <div class="flex h-full min-h-0 flex-col">
              <div class="flex items-stretch border-b border-default bg-elevated">
                <div class="flex min-w-0 flex-1 overflow-x-auto">
                  <ModelBar />
                </div>
                <div class="flex shrink-0 items-center gap-2 px-4">
                  <CmsProjectContextPicker v-if="cmsEnabled" />
                  <WorkflowFileActions
                    ref="fileActionsRef"
                    @loaded="handleWorkflowLoaded"
                    @saved="handleWorkflowSaved"
                    @save-cancelled="handleSaveCancelled"
                  />
                </div>
              </div>

              <UAlert
                v-if="queryError"
                class="mx-4 mt-3 shrink-0"
                color="error"
                variant="subtle"
                icon="i-lucide-alert-triangle"
                :title="queryError.title"
                :description="queryError.description"
              >
                <template #actions>
                  <UButton
                    v-if="!store.cmsProject"
                    to="/workspaces"
                    size="xs"
                    color="error"
                    variant="soft"
                    icon="i-lucide-folders"
                    :label="t('nav.workspaces')"
                  />
                  <UButton
                    size="xs"
                    color="neutral"
                    variant="ghost"
                    icon="i-lucide-x"
                    :aria-label="t('viewer.close')"
                    :title="t('viewer.close')"
                    @click="queryError = null"
                  />
                </template>
              </UAlert>

              <SubworkflowBreadcrumbs
                v-if="breadcrumbs.length > 1"
                :items="breadcrumbs"
                @navigate="handleBreadcrumb"
                @rename="handleBreadcrumbRename"
              />

              <NodeCanvas
                class="min-h-0 flex-1"
                :nodes="nodes"
                :edges="store.edges"
                :viewport="viewport"
                :node-types="nodeTypes"
                :has-nodes="hasNodes"
                :available-nodes="availableNodes"
                @connect="handleConnect"
                @node-click="handleNodeClick"
                @node-double-click="handleNodeDoubleClick"
                @selection-start="handleSelectionStart"
                @extract="handleExtract"
                @open-templates="fileActionsRef?.openLoad()"
              />
            </div>
          </template>
        </UDashboardPanel>
      </UDashboardGroup>
    </div>

    <UModal
      v-model:open="leavePromptOpen"
      :title="t('editor.unsavedTitle')"
      :description="t('editor.unsavedDescription')"
    >
      <template #body>
        <UAlert
          color="warning"
          variant="subtle"
          icon="i-lucide-alert-triangle"
          :title="t('editor.unsavedHint')"
        />
      </template>
      <template #footer="{ close }">
        <UButton
          color="neutral"
          variant="outline"
          :label="t('editor.stay')"
          @click="close"
        />
        <UButton
          color="error"
          variant="soft"
          icon="i-lucide-trash-2"
          :label="t('editor.discardAndLeave')"
          @click="handleDiscardAndLeave"
        />
        <UButton
          color="primary"
          icon="i-lucide-save"
          :label="t('editor.saveAndLeave')"
          @click="handleSaveFromPrompt"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="draftPromptOpen"
      :title="t('editor.draftFoundTitle')"
      :description="t('editor.draftFoundDescription', { time: pendingDraft ? formatDraftTime(pendingDraft.savedAt) : '' })"
      :dismissible="false"
      :close="false"
    >
      <template #body>
        <UAlert
          color="info"
          variant="subtle"
          icon="i-lucide-history"
          :title="t('editor.draftFoundTitle')"
        />
      </template>
      <template #footer>
        <UButton
          color="neutral"
          variant="outline"
          icon="i-lucide-trash-2"
          :label="t('editor.draftDiscard')"
          @click="discardPendingDraft"
        />
        <UButton
          color="primary"
          icon="i-lucide-history"
          :label="t('editor.draftRestore')"
          @click="restorePendingDraft"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="clearConfirmOpen"
      :title="t('editor.clearConfirmTitle')"
      :description="t('editor.clearConfirmDescription')"
    >
      <template #body>
        <UAlert
          color="warning"
          variant="subtle"
          icon="i-lucide-alert-triangle"
          :title="t('editor.clearConfirmWarning')"
        />
      </template>
      <template #footer="{ close }">
        <UButton
          color="neutral"
          variant="outline"
          :label="t('editor.stay')"
          @click="close"
        />
        <UButton
          color="error"
          icon="i-lucide-eraser"
          :label="t('library.clearCanvas')"
          @click="confirmClearCanvas"
        />
      </template>
    </UModal>
  </div>
</template>
