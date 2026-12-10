<script setup lang="ts">
import type { SchemaNodeType } from '~/schemas'
import InputBindingRow from '~/components/nodes/InputBindingRow.vue'
import { useScopedNode } from '~/composables/useScopedNode'
import FootprintDiagram from './FootprintDiagram.vue'

type GetElementCreationPositionDoorNode = SchemaNodeType<'get_element_creation_position_door'>

// The schema data omits the editor-only binding bookkeeping; add it so the
// component can read whether the Spaces input is bound.
type DoorNodeData = GetElementCreationPositionDoorNode['data'] & {
  input_bindings?: Record<string, string>
}
type DoorNode = Omit<GetElementCreationPositionDoorNode, 'data'> & { data: DoorNodeData }

const props = defineProps<{
  node: GetElementCreationPositionDoorNode
}>()

const node = useScopedNode<DoorNode>(props.node.id)
const { t } = useI18n()

if (!node.value.data.settings) {
  node.value.data.settings = { point_index: 7, space_surface: 'facing_space' }
}
else if (node.value.data.settings.space_surface === undefined) {
  // Workflows saved before the space_surface setting existed omit the field;
  // materialize the runner default so the select has a value.
  node.value.data.settings.space_surface = 'facing_space'
}

const pointOptions = [
  { value: 7, label: t('node.getElementCreationPositionDoor.p7Center') },
  { value: 1, label: t('node.getElementCreationPositionDoor.p1Corner') },
  { value: 2, label: t('node.getElementCreationPositionDoor.p2Corner') },
  { value: 3, label: t('node.getElementCreationPositionDoor.p3Corner') },
  { value: 4, label: t('node.getElementCreationPositionDoor.p4Corner') },
  { value: 5, label: t('node.getElementCreationPositionDoor.p5Midpoint') },
  { value: 6, label: t('node.getElementCreationPositionDoor.p6Midpoint') },
]

const footprintSides = [
  { value: 'facing_space', label: t('node.getElementCreationPositionDoor.footprintSideFacing') },
  { value: 'opposite', label: t('node.getElementCreationPositionDoor.footprintSideOpposite') },
]

// The setting is inert until the Spaces input is bound.
const isSpaceBound = computed(() => !!node.value.data.input_bindings?.space_express_ids)
</script>

<template>
  <div class="px-2">
    <div class="text-sm font-bold text-slate-800 mb-2 uppercase tracking-wide">
      {{ t('node.getElementCreationPositionDoor.title') }}
    </div>
    <p class="mt-1 mb-3 text-xs text-slate-500">
      {{ t('node.getElementCreationPositionDoor.description') }}
    </p>
  </div>

  <div class="flex flex-col gap-3 px-2 pb-2">
    <div class="flex flex-col">
      <InputBindingRow
        :node-id="node.id"
        input-name="express_ids"
        :label="t('node.getElementCreationPositionDoor.elementsInput')"
      />
    </div>

    <div class="flex flex-col gap-1">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
        {{ t('node.getElementCreationPositionDoor.choosePoint') }}
      </label>
      <select
        v-model.number="node.data.settings!.point_index"
        class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
      >
        <option
          v-for="option in pointOptions"
          :key="option.value"
          :value="option.value"
        >
          {{ option.label }}
        </option>
      </select>
      <FootprintDiagram :selected-point-index="node.data.settings!.point_index" />
    </div>

    <div class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3">
      <div class="flex flex-col gap-1">
        <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
          {{ t('node.getElementCreationPositionDoor.spaceSectionTitle') }}
        </label>
      </div>

      <div class="flex flex-col">
        <InputBindingRow
          :node-id="node.id"
          input-name="space_express_ids"
          :label="t('node.getElementCreationPositionDoor.spaceInputLabel')"
        />
      </div>

      <div
        class="flex flex-col gap-1"
        :class="{ 'opacity-50 grayscale': !isSpaceBound }"
      >
        <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
          {{ t('node.getElementCreationPositionDoor.footprintSide') }}
        </label>
        <select
          v-model="node.data.settings!.space_surface"
          :disabled="!isSpaceBound"
          class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm disabled:cursor-not-allowed"
        >
          <option
            v-for="side in footprintSides"
            :key="side.value"
            :value="side.value"
          >
            {{ side.label }}
          </option>
        </select>
        <p v-if="!isSpaceBound" class="text-xs text-slate-400 italic">
          {{ t('node.getElementCreationPositionDoor.footprintSideDisabledHint') }}
        </p>
        <p v-else class="text-xs text-slate-400">
          {{ t('node.getElementCreationPositionDoor.footprintSideHelp') }}
        </p>
      </div>
    </div>
  </div>
</template>
