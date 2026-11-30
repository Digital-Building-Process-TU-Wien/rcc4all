<script setup lang="ts">
import type { SchemaNodeType } from '~/schemas'
import { useScopedNode } from '~/composables/useScopedNode'

type OpeningSurfaceNode = SchemaNodeType<'opening_surface'>

interface Props {
  node: OpeningSurfaceNode
}

const props = defineProps<Props>()

const node = useScopedNode<OpeningSurfaceNode>(props.node.id)

const { t } = useI18n()

if (!node.value.data.settings) {
  node.value.data.settings = { output_type: 'envelope' }
}

const outputTypes = [
  { value: 'envelope', labelKey: 'node.openingSurface.typeEnvelope' },
  { value: 'caps', labelKey: 'node.openingSurface.typeCaps' },
  { value: 'ring', labelKey: 'node.openingSurface.typeRing' },
]

const openingCount = computed(() => node.value.data.result?.opening_count)
const watertightCount = computed(
  () => node.value.data.result?.openings?.filter(opening => opening.watertight).length,
)
</script>

<template>
  <div class="px-2">
    <div class="text-sm font-bold text-slate-800 mb-2 uppercase tracking-wide">
      {{ t('node.openingSurface.title') }}
    </div>
    <p class="mt-1 mb-3 text-xs text-slate-500">
      {{ t('node.openingSurface.description') }}
    </p>
    <p class="text-xs text-slate-400">
      {{ t('node.openingSurface.bindHint') }}
    </p>
  </div>

  <div class="flex flex-col gap-3 px-2 pb-2">
    <div class="flex flex-col gap-1">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.openingSurface.outputType') }}</label>
      <select
        v-model="node.data.settings!.output_type"
        class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
      >
        <option
          v-for="type in outputTypes"
          :key="type.value"
          :value="type.value"
        >
          {{ t(type.labelKey) }}
        </option>
      </select>
      <p class="text-xs text-slate-400">
        {{ t('node.openingSurface.outputTypeHelp') }}
      </p>
    </div>

    <div class="border-t border-slate-200 pt-3 flex flex-col gap-1">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.openingSurface.openingsOutput') }}</label>
      <div v-if="openingCount === undefined" class="text-xs text-slate-400">
        {{ t('node.openingSurface.noOutputYet') }}
      </div>
      <template v-else>
        <div
          class="rounded-full bg-green-50 px-2 py-1 text-xs font-medium text-green-700 w-fit"
        >
          {{ t('node.openingSurface.openingCount', { count: openingCount }) }}
        </div>
        <div class="text-xs text-slate-500">
          {{ t('node.openingSurface.watertightCount', { count: watertightCount ?? 0 }) }}
        </div>
      </template>
    </div>
  </div>
</template>
