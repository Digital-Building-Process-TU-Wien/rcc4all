<script setup lang="ts">
import type { Node } from '@vue-flow/core'
import type { NodeData, SupportedLocale } from '~/utils/nodes'
import { Comark } from '@comark/vue'
import { useCssVar, useLocalStorage } from '@vueuse/core'
import InputBindingsSection from '~/components/nodes/InputBindingsSection.vue'
import SubworkflowPortsEditor from '~/components/nodes/SubworkflowPortsEditor.vue'
import SubworkflowSettings from '~/components/nodes/SubworkflowSettings.vue'
import { useScopedNode } from '~/composables/useScopedNode'
import { useFlowStore } from '~/stores/flow'
import { getAvailableNodes, getNodeComponent } from '~/utils/nodes'

interface Props {
  isOpen: boolean
  nodeId: string
}
const props = defineProps<Props>()
const emit = defineEmits<{
  close: []
}>()

const { locale, t } = useI18n()
const store = useFlowStore()
const node = useScopedNode<Node<NodeData>>(props.nodeId)

watch(() => store.nodesById[props.nodeId], (exists) => {
  if (!exists) {
    emit('close')
  }
}, { immediate: true })

function handleDelete() {
  store.removeNode(props.nodeId)
}

async function handleOpenSubworkflow(nodeId: string) {
  if (store.enterSubworkflow(nodeId)) {
    await nextTick()
    store.fitView(0.3)
    emit('close')
  }
}

const isPortNode = computed(() => {
  const nodeName = node.value?.data?.nodeName
  return nodeName === 'subworkflow_input' || nodeName === 'subworkflow_output'
})

/** The settings panel's title field doubles as the subworkflow's name. */
const labelModel = computed({
  get: () => node.value?.data?.label ?? '',
  set: (value: string) => {
    const current = node.value as Node<NodeData> | undefined
    if (!current?.data)
      return
    current.data.label = value
    if (current.data.subworkflow)
      current.data.subworkflow.name = value
  },
})

const component = computed(() => {
  if (!node.value?.id)
    return null
  return getNodeComponent(node.value.data!.nodeName)
})

const nodeDocs = computed(() => {
  const availableNodes = getAvailableNodes(locale.value as SupportedLocale)
  return availableNodes.find(n => n.nodeName === node.value?.data?.nodeName)
})

const slideoverTitle = computed(() => {
  const nodeName = node.value?.data?.nodeName
  if (nodeDocs.value?.label)
    return nodeDocs.value.label
  if (nodeName === 'subworkflow')
    return t('node.subworkflow.title')
  if (nodeName === 'subworkflow_input')
    return t('node.subworkflow.inputPortTitle')
  if (nodeName === 'subworkflow_output')
    return t('node.subworkflow.outputPortTitle')
  if (nodeName === 'json_output')
    return t('node.jsonOutput.title')
  return node.value?.data?.label || t('slideover.nodeDetails')
})

const slideoverDescription = computed(() => {
  const nodeName = node.value?.data?.nodeName
  if (nodeDocs.value?.description)
    return nodeDocs.value.description
  if (nodeName === 'subworkflow')
    return t('node.subworkflow.description')
  if (nodeName === 'json_output')
    return t('node.jsonOutput.description')
  return t('slideover.description')
})

const showInputBindings = computed(() => {
  const nodeName = node.value?.data?.nodeName
  return nodeName !== 'file_input'
    && nodeName !== 'subworkflow_input'
    && nodeName !== 'opening_surface'
    && nodeName !== 'get_element_creation_position_door'
    && nodeName !== 'light_exposure'
})

const PANEL_DEFAULT_WIDTH = 896
const PANEL_MIN_WIDTH = 320
const PANEL_KEYBOARD_STEP = 16

const panelWidth = useLocalStorage('node-details-panel-width', PANEL_DEFAULT_WIDTH)
const panelWidthVar = useCssVar('--node-details-panel-width')
const isResizing = ref(false)
let dragStartX = 0
let dragStartWidth = 0

watch(panelWidth, (width) => {
  panelWidthVar.value = `${width}px`
}, { immediate: true })

function clampPanelWidth(width: number) {
  return Math.min(Math.max(width, PANEL_MIN_WIDTH), window.innerWidth)
}

function handleResizeStart(event: PointerEvent) {
  isResizing.value = true
  dragStartX = event.clientX
  dragStartWidth = panelWidth.value
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}

function handleResizeMove(event: PointerEvent) {
  if (!isResizing.value)
    return
  panelWidth.value = clampPanelWidth(dragStartWidth + dragStartX - event.clientX)
}

function handleResizeKeydown(event: KeyboardEvent) {
  if (event.key === 'ArrowLeft') {
    event.preventDefault()
    panelWidth.value = clampPanelWidth(panelWidth.value + PANEL_KEYBOARD_STEP)
  }
  else if (event.key === 'ArrowRight') {
    event.preventDefault()
    panelWidth.value = clampPanelWidth(panelWidth.value - PANEL_KEYBOARD_STEP)
  }
}
</script>

<template>
  <USlideover
    :title="slideoverTitle"
    :description="slideoverDescription"
    :ui="{
      content: 'sm:w-(--node-details-panel-width) sm:max-w-full',
      body: 'p-0 sm:p-0 overflow-hidden',
    }"
    @update:open="(open: boolean) => { if (!open) emit('close') }"
    @close="emit('close')"
  >
    <template #body>
      <div class="flex flex-col h-full" :class="{ 'select-none': isResizing }">
        <div
          role="separator"
          aria-orientation="vertical"
          tabindex="0"
          :aria-label="t('slideover.resizePanel')"
          :aria-valuenow="panelWidth"
          class="hidden sm:block absolute inset-y-0 left-0 z-10 w-2 cursor-col-resize touch-none hover:bg-primary/20 focus-visible:bg-primary/20 focus:outline-none"
          :class="{ 'bg-primary/30': isResizing }"
          @pointerdown="handleResizeStart"
          @pointermove="handleResizeMove"
          @pointerup="isResizing = false"
          @pointercancel="isResizing = false"
          @keydown="handleResizeKeydown"
        />

        <div class="flex-1 overflow-y-auto px-5 py-4 space-y-5">
          <template v-if="node && component">
            <div class="flex flex-col gap-1.5 pb-4 border-b border-default">
              <label
                for="node-label-input"
                class="text-xs font-semibold uppercase tracking-wide text-muted"
              >
                {{ t('slideover.nodeLabel') }}
              </label>
              <UInput
                id="node-label-input"
                v-model="labelModel"
                name="node-label"
                :placeholder="t('slideover.customLabelPlaceholder')"
                class="w-full"
              />
            </div>

            <div class="space-y-4">
              <SubworkflowSettings
                v-if="node.data!.nodeName === 'subworkflow'"
                :node-id="node.id"
                @open="handleOpenSubworkflow"
              />

              <SubworkflowPortsEditor
                v-else-if="isPortNode"
                :node-id="node.id"
              />

              <component
                :is="component"
                v-else
                :node="node"
              />

              <InputBindingsSection
                v-if="showInputBindings"
                :node-id="node.id"
              />
            </div>

            <section
              v-if="nodeDocs?.markdownDescription"
              class="rounded-lg border border-default bg-elevated/50 p-4 space-y-3"
            >
              <div class="flex items-center gap-2 pb-2 border-b border-default/70 text-xs font-semibold uppercase tracking-wider text-muted">
                <UIcon name="i-lucide-book-open" class="size-3.5 shrink-0" />
                <h3>{{ t('slideover.help') }}</h3>
              </div>
              <Comark
                class="text-sm text-default leading-relaxed [&>*:first-child]:mt-0 [&>*:last-child]:mb-0 [&_p]:my-2 [&_h2]:text-xs [&_h2]:font-semibold [&_h2]:uppercase [&_h2]:tracking-wide [&_h2]:text-muted [&_h2]:mt-4 [&_h2]:mb-1.5 [&_h3]:text-sm [&_h3]:font-semibold [&_h3]:text-highlighted [&_h3]:mt-3 [&_h3]:mb-1 [&_ul]:my-1.5 [&_ul]:space-y-1 [&_ul]:pl-4 [&_ul]:list-disc [&_ol]:my-1.5 [&_ol]:space-y-1 [&_ol]:pl-4 [&_ol]:list-decimal [&_li]:leading-relaxed [&_strong]:font-semibold [&_strong]:text-highlighted [&_code]:rounded [&_code]:border [&_code]:border-default [&_code]:bg-default [&_code]:px-1.5 [&_code]:py-0.5 [&_code]:text-xs [&_code]:font-mono"
              >
                {{ nodeDocs.markdownDescription }}
              </Comark>
            </section>
          </template>

          <div
            v-else-if="node"
            class="text-sm text-slate-500"
          >
            <p class="font-semibold mb-2">
              {{ node?.data?.label || t('slideover.unknownNode') }}
            </p>
            <p>{{ t('slideover.componentNotFound') }}: {{ node.data!.nodeName }}</p>
          </div>

          <div
            v-else
            class="text-sm text-slate-400"
          >
            {{ t('slideover.selectNode') }}
          </div>
        </div>
      </div>
    </template>

    <template #footer>
      <UButton
        color="error"
        variant="soft"
        block
        @click="handleDelete"
      >
        {{ t('slideover.deleteNode') }}
      </UButton>
    </template>
  </USlideover>
</template>
