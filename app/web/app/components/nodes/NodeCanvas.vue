<script setup lang="ts">
import type { Connection, Edge, Node } from '@vue-flow/core'
import type { AvailableNode, NodeData } from '~/utils/nodes'
import { VueFlow } from '@vue-flow/core'
import { nanoid } from 'nanoid'
import { useWorkflowWarnings } from '~/composables/useWorkflowWarnings'
import { useFlowStore } from '~/stores/flow'
import { createNodeData } from '~/utils/nodes'

interface Props {
  nodes: Node<NodeData>[]
  edges: Edge[]
  viewport: { x: number, y: number, zoom: number }
  nodeTypes: Record<string, any>
  hasNodes: boolean
  availableNodes: AvailableNode[]
}

const props = defineProps<Props>()

const emit = defineEmits<{
  connect: [params: Connection]
  nodeClick: [params: { node: Node<NodeData>, event: MouseEvent | TouchEvent }]
  nodeDoubleClick: [params: { node: Node<NodeData> }]
  selectionStart: []
  extract: [nodeIds: string[]]
  openTemplates: []
}>()

const store = useFlowStore()
const { t } = useI18n()
const { warnings, warningCount, warnedEdgeIds } = useWorkflowWarnings()

/**
 * Edges keep their stored shape; the warning class is decoration only, so the
 * flow's `update:edges` handler strips it again before persisting.
 */
const renderedEdges = computed<Edge[]>(() =>
  props.edges.map(edge => ({
    ...edge,
    class: warnedEdgeIds.value.has(edge.id) ? 'edge-warning' : '',
  })),
)

function stripEdgeDecoration(edge: Edge): Edge {
  const plain: Edge = { ...edge }
  delete plain.class
  return plain
}

interface SelectableNode {
  id: string
  selected?: boolean
}

type InteractionMode = 'select' | 'pan'

const vueFlowRef = ref<InstanceType<typeof VueFlow> | null>(null)
const isConnecting = ref(false)
const interactionMode = ref<InteractionMode>('pan')
const isSelectMode = computed(() => interactionMode.value === 'select')
const hasSubworkflowNodes = computed(() =>
  props.nodes.some((node) => {
    const nodeName = node.data?.nodeName
    return typeof nodeName === 'string' && nodeName.startsWith('subworkflow')
  }),
)
const interactionHint = computed(() => {
  if (isConnecting.value)
    return t('editor.clickConnectHint')
  return isSelectMode.value ? t('editor.hintSelect') : t('editor.hintPan')
})
const selectedNodeIds = computed(() =>
  (props.nodes as SelectableNode[]).filter(node => node.selected).map(node => node.id),
)
const selectedEdge = computed(() =>
  selectedNodeIds.value.length > 0 ? null : vueFlowRef.value?.getSelectedEdges[0] ?? null,
)

function deleteSelectedEdge() {
  const edge = selectedEdge.value
  if (!edge)
    return
  store.syncEdges(props.edges.filter(item => item.id !== edge.id))
}

function clearSelectedEdges() {
  const flow = vueFlowRef.value
  if (flow && flow.getSelectedEdges.length > 0)
    flow.removeSelectedEdges(flow.getSelectedEdges)
}

function handleNodeClick(params: { node: Node<NodeData>, event: MouseEvent | TouchEvent }) {
  clearSelectedEdges()
  emit('nodeClick', params)
}

function handleEdgeClick() {
  const flow = vueFlowRef.value
  if (flow && flow.getSelectedNodes.length > 0)
    flow.removeSelectedNodes(flow.getSelectedNodes)
}

watch(selectedNodeIds, (ids) => {
  if (ids.length > 0)
    clearSelectedEdges()
})

function setInteractionMode(mode: InteractionMode) {
  interactionMode.value = mode
}

function fitCanvas() {
  void vueFlowRef.value?.fitView({ padding: 0.2, duration: 200 })
}

function handleDragOver(event: DragEvent) {
  event.preventDefault()
  event.dataTransfer!.dropEffect = 'copy'
}

function getCanvasCoordinates(event: DragEvent): { x: number, y: number } {
  const vueFlowElement = document.querySelector('.vue-flow')
  if (!vueFlowElement) {
    console.error('[getCanvasCoordinates] VueFlow element not found')
    return { x: 100, y: 100 }
  }

  const rect = vueFlowElement.getBoundingClientRect()
  const x = event.clientX - rect.left
  const y = event.clientY - rect.top

  const projected = vueFlowRef.value?.project({ x, y })

  return projected || { x, y }
}

function handleDrop(event: DragEvent) {
  event.preventDefault()
  event.stopPropagation()

  const nodeName = event.dataTransfer?.getData('application/node')

  if (!nodeName)
    return

  const availableNode = props.availableNodes.find(n => n.nodeName === nodeName)
  if (!availableNode)
    return

  const position = getCanvasCoordinates(event)

  store.addNodes({
    id: nanoid(),
    type: nodeName,
    position,
    data: createNodeData(availableNode),
  })
}
</script>

<template>
  <UDashboardPanel id="node-demo-panel" class="min-w-0">
    <div class="flex h-full min-h-0 flex-col">
      <UDashboardNavbar :toggle="false" :ui="{ root: 'h-10' }">
        <template #right>
          <span class="mr-3 hidden text-xs text-muted md:inline">
            {{ interactionHint }}
          </span>
          <UButton
            class="mr-2"
            icon="i-lucide-maximize-2"
            size="xs"
            color="neutral"
            variant="ghost"
            :aria-label="t('editor.fitView')"
            :title="t('editor.fitView')"
            :disabled="!hasNodes"
            @click="fitCanvas"
          />
          <div class="mr-3 flex items-center rounded-md border border-default p-0.5">
            <UButton
              icon="i-lucide-mouse-pointer-2"
              size="xs"
              :variant="isSelectMode ? 'soft' : 'ghost'"
              :color="isSelectMode ? 'primary' : 'neutral'"
              :aria-pressed="isSelectMode"
              :aria-label="t('editor.modeSelect')"
              :title="t('editor.modeSelect')"
              @click="setInteractionMode('select')"
            />
            <UButton
              icon="i-lucide-hand"
              size="xs"
              :variant="isSelectMode ? 'ghost' : 'soft'"
              :color="isSelectMode ? 'neutral' : 'primary'"
              :aria-pressed="!isSelectMode"
              :aria-label="t('editor.modePan')"
              :title="t('editor.modePan')"
              @click="setInteractionMode('pan')"
            />
          </div>
          <UBadge v-if="warningCount > 0" color="warning" variant="soft" class="mr-3">
            <UPopover mode="click">
              <button
                type="button"
                class="flex items-center gap-1 font-medium text-warning"
                :aria-label="t('editor.warningTitle')"
              >
                <UIcon name="i-lucide-triangle-alert" class="size-4" />
                {{ t('editor.warningCount', warningCount) }}
              </button>
              <template #content>
                <div class="max-w-sm space-y-2 p-3">
                  <p class="text-sm font-medium text-default">
                    {{ t('editor.warningTitle') }}
                  </p>
                  <ul class="space-y-1">
                    <li
                      v-for="warning in warnings"
                      :key="warning.key"
                      class="text-xs text-muted"
                    >
                      {{ warning.message }}
                    </li>
                  </ul>
                  <p class="text-xs text-muted">
                    {{ t('editor.warningHint') }}
                  </p>
                </div>
              </template>
            </UPopover>
          </UBadge>
          <UBadge color="neutral" variant="soft">
            {{ t('editor.nodeCount', nodes.length) }}
          </UBadge>
        </template>
      </UDashboardNavbar>

      <div class="relative min-h-0 flex-1 bg-default" :class="{ 'is-connecting': isConnecting }">
        <VueFlow
          id="node-demo-flow"
          ref="vueFlowRef"
          :nodes="nodes"
          :edges="renderedEdges"
          :viewport="viewport"
          :node-types="nodeTypes"
          :selection-key-code="isSelectMode ? true : undefined"
          :delete-key-code="['Delete', 'Backspace']"
          :pan-on-drag="isSelectMode ? false : [0, 1, 2]"
          :connect-on-click="true"
          class="h-full bg-default"
          @update:nodes="(newNodes: Node[]) => {
            const newById: Record<string, Node> = {}
            newNodes.forEach((node: Node) => {
              newById[node.id] = node
            })
            store.nodesById = newById
          }"
          @update:edges="(newEdges: Edge[]) => {
            store.syncEdges(newEdges.map(stripEdgeDecoration))
          }"
          @update:viewport="(newViewport: { x: number, y: number, zoom: number }) => {
            store.viewport = newViewport
          }"
          @connect="emit('connect', $event)"
          @connect-start="isConnecting = true"
          @connect-end="isConnecting = false"
          @click-connect-start="isConnecting = true"
          @click-connect-end="isConnecting = false"
          @node-click="handleNodeClick"
          @edge-click="handleEdgeClick"
          @node-double-click="emit('nodeDoubleClick', $event)"
          @selection-start="emit('selectionStart')"
          @dragover.prevent="handleDragOver"
          @drop.prevent="handleDrop"
        >
          <EmptyCanvasPrompt v-if="!hasNodes" @open-templates="emit('openTemplates')" />
        </VueFlow>

        <div
          v-if="selectedNodeIds.length > 0 || selectedEdge"
          class="absolute bottom-4 right-4 z-10 flex items-center gap-2 rounded-lg border border-default bg-elevated p-2 shadow-lg"
        >
          <template v-if="selectedEdge">
            <UBadge color="neutral" variant="soft">
              {{ t('editor.connectionSelected') }}
            </UBadge>
            <UButton
              icon="i-lucide-trash-2"
              color="error"
              variant="soft"
              :label="t('editor.deleteConnection')"
              @click="deleteSelectedEdge"
            />
          </template>
          <template v-else>
            <UBadge color="neutral" variant="soft">
              {{ t('editor.selectionCount', { count: selectedNodeIds.length }) }}
            </UBadge>
            <UButton
              v-if="hasSubworkflowNodes"
              icon="i-lucide-package-plus"
              :label="t('editor.addToSubworkflow')"
              @click="emit('extract', selectedNodeIds)"
            />
          </template>
        </div>
      </div>
    </div>
  </UDashboardPanel>
</template>

<style>
.vue-flow__node {
  background: transparent !important;
  border: none !important;
  padding: 0 !important;
}

/* Node cards render their own chrome, so the flow theme cannot show selection. */
.vue-flow__node.selected > div {
  outline: 2px solid var(--ui-primary);
  outline-offset: 2px;
}

.vue-flow__selection,
.vue-flow__nodesselection-rect {
  background: color-mix(in oklab, var(--ui-primary) 8%, transparent) !important;
  border: 1px dashed var(--ui-primary) !important;
}

.vue-flow__pane.selection {
  cursor: crosshair;
}

.vue-flow__edge-path {
  stroke: #cbd5e1 !important;
  stroke-width: 3;
}

.vue-flow__edge.selected .vue-flow__edge-path {
  stroke: var(--ui-primary) !important;
  stroke-width: 3 !important;
}

/* A wire whose bound ports have incompatible types. The editor allows it; the
   runner rejects it. */
.vue-flow__edge.edge-warning .vue-flow__edge-path {
  stroke: #d97706 !important;
  stroke-dasharray: 6 4;
}

.vue-flow__handle:not(.node-hitbox):not(.node-socket) {
  width: 12px !important;
  height: 12px !important;
}

.vue-flow__handle.node-hitbox {
  pointer-events: none !important;
}

.is-connecting .vue-flow__handle.node-hitbox {
  pointer-events: all !important;
}

/* Custom grid dots for light theme */
.vue-flow {
  background-image: radial-gradient(#e2e8f0 2px, transparent 1px);
  background-size: 48px 48px;
}

/* Drag and drop styles */
[draggable="true"] {
  user-select: none;
}

[draggable="true"]:active {
  cursor: grabbing;
}
</style>
