<script lang="ts" setup>
import type { NodeProps } from '@vue-flow/core'
import type { NodeData } from '~/utils/nodes'
import { Handle, Position } from '@vue-flow/core'
import { useNodeSockets } from '~/composables/useNodeSockets'
import { usePortLabel } from '~/composables/usePortLabel'
import { useWorkflowWarnings } from '~/composables/useWorkflowWarnings'
import { getNodeInputs, getNodeOutputs } from '~/schemas'
import { useFlowStore } from '~/stores/flow'

const props = defineProps<NodeProps<NodeData>>()
const store = useFlowStore()
const { t } = useI18n()
const { getPortLabel } = usePortLabel()
const { nodeWarningCounts } = useWorkflowWarnings()
const showConfirm = ref(false)

const warningCount = computed(() => nodeWarningCounts.value[props.id] ?? 0)
const { inputSocket, outputSocket } = useNodeSockets(() => props.data)

const inputTitle = computed(() => {
  const inputName = getNodeInputs({ data: props.data })[0] ?? 'input'
  return getPortLabel(props.data?.nodeName, inputName, t('editor.inputPort'))
})

const outputTitle = computed(() => {
  const outputName = getNodeOutputs({ data: props.data })[0] ?? 'output'
  return getPortLabel(props.data?.nodeName, outputName, t('editor.outputPort'))
})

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
      v-if="inputSocket"
      id="input-hitbox"
      type="target"
      :position="Position.Left"
      :title="inputTitle"
      class="node-hitbox"
      @click.stop
    />

    <component
      :is="inputSocket"
      v-if="inputSocket"
      id="input"
      type="target"
      :position="Position.Left"
      :connectable="false"
      :warning="warningCount > 0"
      :title="inputTitle"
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
    <component
      :is="outputSocket"
      v-if="outputSocket"
      id="output"
      type="source"
      :position="Position.Right"
      :title="outputTitle"
    />
  </div>
</template>

<style scoped>
.vue-flow__handle.node-hitbox {
  position: absolute;
  inset: 0;
  width: 100% !important;
  height: 100% !important;
  transform: none;
  border: none;
  background: transparent;
  opacity: 0;
  z-index: 1;
  pointer-events: none;
}
</style>
