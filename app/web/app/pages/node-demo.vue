<script setup lang="ts">
import type { Connection, Node } from '@vue-flow/core'
import type { AvailableNode, NodeData, SupportedLocale } from '~/utils/nodes'
import { nanoid } from 'nanoid'
import { storeToRefs } from 'pinia'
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
  createNodeData,
  getAvailableNodeNames,
  getAvailableNodes,
} from '~/utils/nodes'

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
const { getWorkflowProvider } = useEditorSources()
const { editorToolbarWidgets } = useAppExtensions()

const { hasNodes, nodeCount, viewport, breadcrumbs, sourceContext } = storeToRefs(store)

const showFallbackSourceContext = computed(() => {
  if (!sourceContext.value)
    return false
  return !editorToolbarWidgets.value.some(widget => widget.handlesSourceId === sourceContext.value?.sourceId)
})
const { setNodes, setEdges, fitView } = store
const nodes = computed(() => Object.values(store.nodesById))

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

function clearSourceContext() {
  store.setSourceContext(null)
  const nextQuery = { ...route.query }
  delete nextQuery.source
  delete nextQuery.context
  delete nextQuery.contextLabel
  delete nextQuery.workflow
  router.replace({ query: nextQuery })
}

onMounted(async () => {
  const sourceId = readSingleQueryParam(route.query.source)
  const contextId = readSingleQueryParam(route.query.context)
  const contextLabel = readSingleQueryParam(route.query.contextLabel)
  const workflowRef = readSingleQueryParam(route.query.workflow)

  if (sourceId && contextId) {
    store.setSourceContext({
      sourceId,
      contextId,
      label: contextLabel || undefined,
    })
  }

  if (sourceId && workflowRef) {
    const provider = getWorkflowProvider(sourceId, store.sourceContext)
    if (provider?.load) {
      try {
        const loaded = await provider.load(workflowRef, store.sourceContext)
        store.hydrate(loaded.workflow)
        store.setActiveWorkflowPath(loaded.label)
        store.setActiveWorkflowSourceId(provider.id)
        await handleWorkflowLoaded()
      }
      catch {
        toast.add({
          title: t('workflowFiles.loadFailed'),
          color: 'error',
        })
      }
    }
  }
})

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

function getNextNodePosition() {
  const nodeIndex = nodes.value.length
  const basePosition = {
    x: window.innerWidth * 0.58,
    y: Math.max(window.innerHeight * 0.24, 180),
  }

  return {
    x: basePosition.x + (nodeIndex % 3) * 240,
    y: basePosition.y + Math.floor(nodeIndex / 3) * 120,
  }
}

function addNodeToCanvas(availableNode: AvailableNode, position?: { x: number, y: number }) {
  const shouldFitView = nodes.value.length === 0

  store.addNodes({
    id: nanoid(),
    type: availableNode.nodeName,
    position: position ?? getNextNodePosition(),
    data: createNodeData(availableNode),
  })

  if (shouldFitView && !position) {
    fitView(0.24)
  }
}

function clearCanvas() {
  store.clear()
}

async function handleWorkflowLoaded() {
  // The panel points at a node id that the loaded workflow no longer has.
  slideover.close()
  await nextTick()
  fitView(0.24)
}

async function runWorkflow() {
  store.setWorkflowData(store.exportWorkflow())
  const meta: Record<string, unknown> = {}
  if (store.sourceContext) {
    meta.sourceId = store.sourceContext.sourceId
    meta.contextId = store.sourceContext.contextId
    Object.assign(meta, store.sourceContext.meta ?? {})
  }
  if (Object.keys(store.fileBindings).length > 0) {
    meta.fileBindings = { ...store.fileBindings }
  }
  store.setExecutionMeta(Object.keys(meta).length > 0 ? meta : null)

  router.push({
    path: '/results',
  })
}
</script>

<template>
  <div class="h-screen overflow-hidden bg-default text-default">
    <UDashboardGroup class="h-full">
      <NodeLibrarySidebar
        :has-nodes="hasNodes"
        :node-count="nodeCount"
        :inside-subworkflow="insideSubworkflow"
        :has-subworkflow-output="hasSubworkflowOutput"
        @add-node="addNodeToCanvas"
        @add-input="handleAddPort('input')"
        @add-output="handleAddPort('output')"
        @run-workflow="runWorkflow"
        @clear-canvas="clearCanvas"
      />

      <UDashboardPanel class="min-w-0">
        <template #default>
          <div class="flex h-full min-h-0 flex-col">
            <div class="flex items-stretch border-b border-default bg-elevated">
              <div class="flex min-w-0 flex-1 overflow-x-auto">
                <ModelBar />
              </div>
              <div class="flex shrink-0 items-center gap-2 px-4">
                <component
                  :is="widget.component"
                  v-for="widget in editorToolbarWidgets"
                  :key="widget.id"
                />
                <div
                  v-if="showFallbackSourceContext && sourceContext"
                  class="flex items-center gap-1.5 rounded-lg border border-primary/30 bg-primary/10 px-2.5 py-1 text-xs font-medium text-primary"
                >
                  <UIcon name="i-lucide-link" class="size-3.5 shrink-0" />
                  <span class="max-w-36 truncate">{{ sourceContext.label || sourceContext.contextId }}</span>
                  <UButton
                    color="primary"
                    variant="ghost"
                    size="xs"
                    icon="i-lucide-x"
                    :title="t('editorSources.clearContext')"
                    @click="clearSourceContext"
                  />
                </div>
                <WorkflowFileActions @loaded="handleWorkflowLoaded" />
              </div>
            </div>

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
            />
          </div>
        </template>
      </UDashboardPanel>
    </UDashboardGroup>
  </div>
</template>
