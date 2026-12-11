<script setup lang="ts">
import type { SchemaNodeType } from '~/schemas'
import InputBindingRow from '~/components/nodes/InputBindingRow.vue'
import { useScopedNode } from '~/composables/useScopedNode'

type OpeningSurfaceNode = SchemaNodeType<'opening_surface'>

// The schema data omits the editor-only binding bookkeeping; add it so the
// component can read and clear the Spaces input binding.
type OpeningSurfaceNodeData = OpeningSurfaceNode['data'] & {
  input_bindings?: Record<string, string>
}
type OpeningSurfaceScopedNode = Omit<OpeningSurfaceNode, 'data'> & { data: OpeningSurfaceNodeData }

interface Props {
  node: OpeningSurfaceNode
}

const props = defineProps<Props>()

const node = useScopedNode<OpeningSurfaceScopedNode>(props.node.id)

const { t } = useI18n()

if (!node.value.data.settings) {
  node.value.data.settings = { output_type: 'envelope', space_surface: 'facing_space' }
}
else {
  // A newly hydrated node (or one saved with an empty/partial settings object)
  // may carry only some of the fields; pad the missing ones so the selects are
  // never blank.
  node.value.data.settings.output_type ??= 'envelope'
  node.value.data.settings.space_surface ??= 'facing_space'
}

// Space selection is only allowed for the "caps" output type
// (app/runner .../opening_surface/opening_surface.py). Switching away from
// "caps" disables the space-binding row, so drop any stale binding rather than
// leaving the workflow to fail on a still-bound input.
watch(() => node.value.data.settings?.output_type, (outputType) => {
  if (outputType !== 'caps') {
    const bindings = { ...node.value.data.input_bindings }
    if (bindings.space_express_ids) {
      delete bindings.space_express_ids
      node.value.data.input_bindings = bindings
    }
  }
})

const outputTypes = [
  { value: 'envelope', labelKey: 'node.openingSurface.typeEnvelope' },
  { value: 'caps', labelKey: 'node.openingSurface.typeCaps' },
  { value: 'ring', labelKey: 'node.openingSurface.typeRing' },
]

const spaceSurfaces = [
  { value: 'facing_space', labelKey: 'node.openingSurface.spaceSurfaceFacing' },
  { value: 'opposite', labelKey: 'node.openingSurface.spaceSurfaceOpposite' },
]

const isCaps = computed(() => node.value.data.settings?.output_type === 'caps')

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
  </div>

  <div class="flex flex-col gap-3 px-2 pb-2">
    <div class="flex flex-col">
      <InputBindingRow
        :node-id="node.id"
        input-name="express_ids"
        :label="t('node.openingSurface.hostInput')"
      />
      <p class="mt-2 text-xs text-slate-400">
        {{ t('node.openingSurface.bindHint') }}
      </p>
    </div>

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

    <div
      class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3 transition-opacity"
      :class="{ 'opacity-50 grayscale pointer-events-none': !isCaps }"
    >
      <div class="flex flex-col gap-1">
        <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.openingSurface.spaceSectionTitle') }}</label>
        <p class="text-xs text-slate-400">
          {{ t('node.openingSurface.spaceSectionHelp') }}
        </p>
        <p v-if="!isCaps" class="text-xs text-slate-400 italic">
          {{ t('node.openingSurface.spaceSectionDisabledHint') }}
        </p>
      </div>

      <div class="flex flex-col">
        <InputBindingRow
          :node-id="node.id"
          input-name="space_express_ids"
          :label="t('node.openingSurface.spaceInputLabel')"
          :disabled="!isCaps"
        />
      </div>

      <div class="flex flex-col gap-1">
        <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.openingSurface.spaceSurface') }}</label>
        <select
          v-model="node.data.settings!.space_surface"
          :disabled="!isCaps"
          class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
        >
          <option
            v-for="surf in spaceSurfaces"
            :key="surf.value"
            :value="surf.value"
          >
            {{ t(surf.labelKey) }}
          </option>
        </select>
        <p class="text-xs text-slate-400">
          {{ t('node.openingSurface.spaceSurfaceHelp') }}
        </p>
      </div>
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
