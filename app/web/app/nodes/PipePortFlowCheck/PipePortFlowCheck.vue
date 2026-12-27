<script setup lang="ts">
import type { FlowDirection, PipePortFlowCheckNode } from './types'
import { useScopedNode } from '~/composables/useScopedNode'
import pipeFallingSvg from './pipe-falling.svg'
import pipeRisingSvg from './pipe-rising.svg'
import { FLOW_DIRECTION_OPTIONS } from './types'

interface Props {
  node: PipePortFlowCheckNode
}

const props = defineProps<Props>()
const node = useScopedNode<PipePortFlowCheckNode>(props.node.id)
const { t } = useI18n()

if (!node.value.data.settings) {
  node.value.data.settings = {
    flow_direction: 'rising',
  }
}

if (!node.value.data.settings.flow_direction)
  node.value.data.settings.flow_direction = 'rising'

const flowDirection = computed<FlowDirection>(
  () => node.value.data.settings?.flow_direction ?? 'rising',
)
</script>

<template>
  <div class="flex flex-col gap-3 px-2">
    <div>
      <div class="text-sm font-bold text-slate-800 uppercase tracking-wide">
        {{ t('node.pipePortFlowCheck.title') }}
      </div>
      <p class="mt-1 text-xs text-slate-500">
        {{ t('node.pipePortFlowCheck.description') }}
      </p>
    </div>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">
        {{ t('node.pipePortFlowCheck.flowDirection') }}
      </label>
      <select
        v-model="node.data.settings!.flow_direction"
        class="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm text-slate-800"
      >
        <option
          v-for="option in FLOW_DIRECTION_OPTIONS"
          :key="option.value"
          :value="option.value"
        >
          {{ t(option.labelKey) }}
        </option>
      </select>

      <div class="flex items-center justify-center overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
        <img
          v-if="flowDirection === 'rising'"
          :src="pipeRisingSvg"
          :alt="t('node.pipePortFlowCheck.rising')"
          class="mx-auto block h-36 w-full max-w-md"
        >
        <img
          v-else
          :src="pipeFallingSvg"
          :alt="t('node.pipePortFlowCheck.falling')"
          class="mx-auto block h-36 w-full max-w-md"
        >
      </div>

      <p class="text-xs text-slate-500">
        {{ t(flowDirection === 'rising'
          ? 'node.pipePortFlowCheck.flowDirectionHelpRising'
          : 'node.pipePortFlowCheck.flowDirectionHelpFalling') }}
      </p>
    </div>
  </div>
</template>
