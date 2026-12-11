<script setup lang="ts">
import type { Node, NodeProps } from '@vue-flow/core'
import type { NodeData } from '~/utils/nodes'
import { Handle, Position } from '@vue-flow/core'
import { useScopedNode } from '~/composables/useScopedNode'
import { useWorkflowWarnings } from '~/composables/useWorkflowWarnings'
import { useFlowStore } from '~/stores/flow'

const props = defineProps<NodeProps<NodeData>>()
const { t } = useI18n()
const store = useFlowStore()
const node = useScopedNode<Node<NodeData>>(props.id)
const { nodeWarningCounts, warningsByPort } = useWorkflowWarnings()
const showConfirm = ref(false)

const warningCount = computed(() => nodeWarningCounts.value[props.id] ?? 0)
const isCaps = computed(() => node.value?.data?.settings?.output_type === 'caps')

const inputPorts = computed(() => [
  {
    name: 'express_ids',
    handle: 'input:express_ids',
    label: t('node.openingSurface.hostInput'),
    warning: warningsByPort.value[`${props.id}:express_ids`],
  },
  {
    name: 'space_express_ids',
    handle: 'input:space_express_ids',
    label: t('node.openingSurface.spaceInputLabel'),
    warning: warningsByPort.value[`${props.id}:space_express_ids`],
  },
])

function handleDeleteClick() {
  showConfirm.value = true
}

function handleConfirmDelete() {
  store.removeNode(props.id)
  showConfirm.value = false
}

function handleCancel() {
  showConfirm.value = false
}
</script>

<template>
  <div
    class="bg-white text-slate-900 border-2 border-slate-200 rounded-lg min-w-45 shadow-sm relative cursor-pointer hover:shadow-md transition-shadow"
    :class="{ 'border-amber-300': warningCount > 0 }"
  >
    <Handle
      id="output"
      type="source"
      :position="Position.Right"
      class="w-4! h-4! bg-green-600! border-2! border-white! -right-3.5! shadow-sm"
    />

    <div class="group flex items-center justify-between gap-2 px-3 py-2">
      <span class="font-medium truncate">{{ props.data.label }}</span>
      <UIcon
        v-if="warningCount > 0"
        name="i-lucide-triangle-alert"
        class="size-4 shrink-0 text-amber-500"
        :title="t('editor.warningCount', warningCount)"
      />
      <div v-if="showConfirm" class="flex items-center justify-center">
        <button
          type="button"
          class="text-xs text-red-600 hover:text-red-700 font-medium w-6"
          @click.stop="handleConfirmDelete"
        >
          <UIcon name="i-heroicons-trash" class="w-4 h-4" />
        </button>
        <button
          type="button"
          class="text-xs text-slate-400 hover:text-slate-600 w-6"
          @click.stop="handleCancel"
        >
          <UIcon name="i-heroicons-x-mark" class="w-4 h-4" />
        </button>
      </div>
      <button
        v-else
        type="button"
        class="text-slate-400 hover:text-red-600 transition-colors relative z-10 opacity-0 group-hover:opacity-100"
        @click.stop="handleDeleteClick"
      >
        <UIcon name="i-heroicons-trash" class="w-4 h-4" />
      </button>
    </div>

    <div class="border-t border-slate-100 py-1">
      <div
        v-for="port in inputPorts"
        :key="`in-${port.name}`"
        class="relative flex items-center gap-2 px-3 py-1"
      >
        <Handle
          :id="port.handle"
          type="target"
          :position="Position.Left"
          :title="port.label"
          class="w-4! h-4! border-2! border-white! -left-3.5! shadow-sm"
          :class="port.name === 'space_express_ids' && !isCaps ? 'bg-slate-300!' : 'bg-blue-600!'"
        />
        <span
          class="truncate text-xs font-medium"
          :class="port.name === 'space_express_ids' && !isCaps ? 'text-slate-400' : 'text-slate-600'"
        >{{ port.label }}</span>
        <UIcon
          v-if="port.warning"
          name="i-lucide-triangle-alert"
          class="size-3.5 shrink-0 text-amber-500"
          :title="port.warning.message"
        />
      </div>
    </div>
  </div>
</template>
