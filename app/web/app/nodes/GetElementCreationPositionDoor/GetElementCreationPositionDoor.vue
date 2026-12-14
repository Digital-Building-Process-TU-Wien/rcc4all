<script setup lang="ts">
import type { SchemaNodeType } from '~/schemas'
import InputBindingRow from '~/components/nodes/InputBindingRow.vue'
import { useScopedNode } from '~/composables/useScopedNode'
import { useFlowStore } from '~/stores/flow'
import { splitReference } from '~/utils/workflow-bindings'
import FootprintDiagram from './FootprintDiagram.vue'

type GetElementCreationPositionDoorNode = SchemaNodeType<'get_element_creation_position_door'>

// The schema data omits the editor-only binding bookkeeping; add it so the
// component can read whether the Spaces input is bound.
type DoorNodeData = GetElementCreationPositionDoorNode['data'] & {
  input_bindings?: Record<string, string>
}
type DoorNode = Omit<GetElementCreationPositionDoorNode, 'data'> & { data: DoorNodeData }

/** The three ways a footprint point can be selected. */
type SelectionMode = 'center' | 'door_side' | 'room_side'

interface Props {
  node: GetElementCreationPositionDoorNode
}

const props = defineProps<Props>()

const node = useScopedNode<DoorNode>(props.node.id)
const store = useFlowStore()
const { t } = useI18n()

if (!node.value.data.settings) {
  node.value.data.settings = { point_index: 7, space_surface: 'facing_space' }
}
else if (node.value.data.settings.space_surface === undefined) {
  // Workflows saved before the space_surface setting existed omit the field;
  // materialize the runner default.
  node.value.data.settings.space_surface = 'facing_space'
}

// The "opposite" footprint side is no longer offered in the UI: with the space
// fixed on one diagram side, P1/P2/P5 vs P3/P4/P6 already encode which side a
// point describes. Remap legacy "opposite" data to the physically identical
// facing_space point (front/back corners and midpoints swap).
const OPPOSITE_TO_FACING: Record<1 | 2 | 3 | 4 | 5 | 6 | 7, 1 | 2 | 3 | 4 | 5 | 6 | 7> = {
  1: 4,
  2: 3,
  3: 2,
  4: 1,
  5: 6,
  6: 5,
  7: 7,
}

if (node.value.data.settings.space_surface === 'opposite') {
  node.value.data.settings.point_index = OPPOSITE_TO_FACING[node.value.data.settings.point_index ?? 7]
  node.value.data.settings.space_surface = 'facing_space'
}

// --- Selection mode -------------------------------------------------------
// The mode is derived from existing node data: P7 means center, P1-P6 mean a
// side point (door-based without a bound space input, room-based with one).
const isSpaceBound = computed(() => !!node.value.data.input_bindings?.space_express_ids)

const derivedMode = computed<SelectionMode>(() => {
  const pointIndex = node.value.data.settings?.point_index ?? 7
  if (pointIndex === 7) {
    return 'center'
  }
  return isSpaceBound.value ? 'room_side' : 'door_side'
})

// While the panel is open, remember an explicitly selected mode even before
// the node data reflects it (e.g. room mode chosen before a space is bound).
// It clears itself once the derived mode matches again.
const pendingMode = ref<SelectionMode | null>(null)

const activeMode = computed<SelectionMode>(() => pendingMode.value ?? derivedMode.value)

watch(derivedMode, (mode) => {
  if (pendingMode.value === mode) {
    pendingMode.value = null
  }
})

function selectMode(mode: SelectionMode) {
  pendingMode.value = mode
  const settings = node.value.data.settings!
  if (mode === 'center' && settings.point_index !== 7) {
    settings.point_index = 7
  }
  else if (mode !== 'center' && settings.point_index === 7) {
    // Default to the midpoint of the leaf side.
    settings.point_index = 5
  }
}

function selectPoint(index: number) {
  node.value.data.settings!.point_index = index as 1 | 2 | 3 | 4 | 5 | 6 | 7
  // P7 always means center mode, whatever the pending selection was.
  if (index === 7) {
    pendingMode.value = null
  }
}

function handleModeChange(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  if (value === 'center' || value === 'door_side' || value === 'room_side') {
    selectMode(value)
  }
}

const modes: { value: SelectionMode, label: string }[] = [
  { value: 'center', label: t('node.getElementCreationPositionDoor.modeCenter') },
  { value: 'door_side', label: t('node.getElementCreationPositionDoor.modeDoorSide') },
  { value: 'room_side', label: t('node.getElementCreationPositionDoor.modeRoomSide') },
]

// --- Warnings ---------------------------------------------------------------

// A bound space input keeps filtering the result (and emits one entry per
// side) even when the active mode is not room-based; offer an explicit unbind.
// Center mode ignores the space input entirely, so no warning there.
const showBindingWarning = computed(
  () => isSpaceBound.value && activeMode.value !== 'room_side' && activeMode.value !== 'center',
)

function unbindSpaces() {
  const bindings = { ...node.value.data.input_bindings }
  delete bindings.space_express_ids
  node.value.data.input_bindings = bindings
}

// A bound but empty space list matches no host, so every element is skipped.
// Detect it from the upstream node's result when that node has already run.
// Center mode ignores the space input entirely, so the warning does not apply.
const isSpaceBoundEmpty = computed(() => {
  if (activeMode.value === 'center') {
    return false
  }
  const binding = node.value.data.input_bindings?.space_express_ids
  if (!binding) {
    return false
  }
  const parsed = splitReference(binding)
  if (!parsed) {
    return false
  }
  const [sourceId, outputField] = parsed
  const sourceData = store.nodesById[sourceId]?.data as { result?: Record<string, unknown> } | undefined
  const value = sourceData?.result?.[outputField]
  return Array.isArray(value) && value.length === 0
})

// --- Result preview ---------------------------------------------------------

const resultElements = computed(() => node.value.data.result?.elements ?? [])
const hasResult = computed(() => node.value.data.result !== undefined)
const isEmptyResult = computed(() => hasResult.value && resultElements.value.length === 0)

// Errors reported by the runner for elements that could not be processed.
const resultErrors = computed(() => node.value.data.result?.errors ?? [])

const ERROR_REASON_KEYS: Record<string, string> = {
  'element not found': 'node.getElementCreationPositionDoor.errorReasons.elementNotFound',
  'unsupported element type': 'node.getElementCreationPositionDoor.errorReasons.unsupportedElementType',
  'door has no associated opening': 'node.getElementCreationPositionDoor.errorReasons.doorWithoutOpening',
  'opening has no hosting wall': 'node.getElementCreationPositionDoor.errorReasons.openingWithoutWall',
  'no tessellatable geometry': 'node.getElementCreationPositionDoor.errorReasons.noTessellatableGeometry',
  'fewer than 4 bottom vertices': 'node.getElementCreationPositionDoor.errorReasons.fewerThan4BottomVertices',
  'no object placement': 'node.getElementCreationPositionDoor.errorReasons.noObjectPlacement',
}

function errorReason(error: string): string {
  const key = ERROR_REASON_KEYS[error]
  return key ? t(key) : error
}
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
    <!-- Element-Eingabe -->
    <div class="flex flex-col">
      <InputBindingRow
        :node-id="node.id"
        input-name="express_ids"
        :label="t('node.getElementCreationPositionDoor.elementsInput')"
      />
    </div>

    <!-- Auswahlmodus -->
    <div class="flex flex-col gap-1">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
        {{ t('node.getElementCreationPositionDoor.modeLabel') }}
      </label>
      <select
        :value="activeMode"
        class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
        @change="handleModeChange"
      >
        <option
          v-for="mode in modes"
          :key="mode.value"
          :value="mode.value"
        >
          {{ mode.label }}
        </option>
      </select>
    </div>

    <!-- Raum-Modus: Space-Eingabe -->
    <div v-if="activeMode === 'room_side'" class="border border-slate-200 rounded-lg p-3">
      <InputBindingRow
        :node-id="node.id"
        input-name="space_express_ids"
        :label="t('node.getElementCreationPositionDoor.spaceInputLabel')"
      />
    </div>

    <!-- Warnungen -->
    <div
      v-if="isSpaceBoundEmpty"
      class="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-700"
    >
      <Icon name="i-lucide-triangle-alert" class="size-3.5 mt-0.5 shrink-0" />
      <span>{{ t('node.getElementCreationPositionDoor.boundEmptyWarning') }}</span>
    </div>

    <div
      v-if="showBindingWarning"
      class="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-700"
    >
      <Icon name="i-lucide-triangle-alert" class="size-3.5 mt-0.5 shrink-0" />
      <div class="flex flex-col gap-1">
        <span>{{ t('node.getElementCreationPositionDoor.bindingStillActiveWarning') }}</span>
        <button
          type="button"
          class="self-start font-semibold text-amber-800 underline hover:text-amber-900"
          @click="unbindSpaces"
        >
          {{ t('node.getElementCreationPositionDoor.unbindSpaces') }}
        </button>
      </div>
    </div>

    <!-- Fehler -->
    <div v-if="resultErrors.length" class="flex flex-col gap-1">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
        {{ t('node.getElementCreationPositionDoor.errorsLabel') }}
      </label>
      <div
        v-for="(error, index) in resultErrors"
        :key="`${error.express_id}-${index}`"
        class="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
      >
        <Icon name="i-lucide-circle-alert" class="size-3.5 mt-0.5 shrink-0" />
        <div class="flex flex-col">
          <span class="font-mono">{{ error.express_id }}</span>
          <span>{{ errorReason(error.error) }}</span>
        </div>
      </div>
    </div>

    <!-- Punkt-Auswahl (interaktives Diagramm) -->
    <div class="flex flex-col gap-1">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
        {{ t('node.getElementCreationPositionDoor.choosePoint') }}
      </label>
      <!-- Im Türseiten-Modus zusätzlich die gespiegelte Ansicht: gleiche Öffnung,
           gleiche Punkte, aber die Tür öffnet nach rechts (reine Illustration). -->
      <template v-if="activeMode === 'door_side'">
        <FootprintDiagram
          :mode="activeMode"
          :selected-point-index="node.data.settings!.point_index"
          :caption="t('node.getElementCreationPositionDoor.diagram.opensLeft')"
          @select-point="selectPoint"
        />
        <FootprintDiagram
          :mode="activeMode"
          orientation="right"
          :selected-point-index="node.data.settings!.point_index"
          :interactive="false"
          :caption="t('node.getElementCreationPositionDoor.diagram.opensRight')"
        />
      </template>
      <template v-else>
        <FootprintDiagram
          :mode="activeMode"
          :selected-point-index="node.data.settings!.point_index"
          @select-point="selectPoint"
        />
        <p v-if="activeMode === 'room_side'" class="text-xs text-slate-400">
          {{ t('node.getElementCreationPositionDoor.pointSideHint') }}
        </p>
      </template>
    </div>

    <!-- Ergebnis-Vorschau -->
    <div class="border-t border-slate-200 pt-3 flex flex-col gap-2">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
        {{ t('node.getElementCreationPositionDoor.resultLabel') }}
      </label>

      <div v-if="!hasResult" class="text-xs text-slate-400">
        {{ t('node.getElementCreationPositionDoor.noResultYet') }}
      </div>

      <template v-else>
        <div v-if="isEmptyResult" class="text-xs text-slate-500">
          {{ activeMode === 'room_side'
            ? t('node.getElementCreationPositionDoor.emptyResultRoomHint')
            : activeMode === 'center'
              ? t('node.getElementCreationPositionDoor.emptyResultCenterHint')
              : t('node.getElementCreationPositionDoor.emptyResultDefaultHint') }}
        </div>

        <div
          v-for="(element, index) in resultElements"
          :key="`${element.express_id}-${element.selected_surface ?? 'none'}-${index}`"
          class="rounded-md bg-slate-50 px-3 py-2 text-xs"
        >
          <div class="flex items-center gap-2 mb-1">
            <span class="font-mono font-medium text-slate-700 truncate">{{ element.express_id }}</span>
            <span class="rounded bg-blue-100 px-1.5 py-0.5 font-semibold text-blue-700">P{{ element.point_index }}</span>
            <span
              v-if="element.selected_surface"
              class="rounded bg-slate-200 px-1.5 py-0.5 font-semibold text-slate-600"
            >
              {{ element.selected_surface === 'front'
                ? t('node.getElementCreationPositionDoor.diagram.front')
                : t('node.getElementCreationPositionDoor.diagram.back') }}
            </span>
          </div>
          <div class="font-mono text-slate-600">
            [{{ element.position?.[0]?.toFixed(3) ?? '0.000' }}, {{ element.position?.[1]?.toFixed(3) ?? '0.000' }}, {{ element.position?.[2]?.toFixed(3) ?? '0.000' }}]
          </div>
          <div v-if="element.adjacent_space_ref" class="mt-1 text-slate-500">
            {{ t('node.getElementCreationPositionDoor.adjacentSpaceLabel') }}:
            <span class="font-mono">{{ element.adjacent_space_ref }}</span>
          </div>
        </div>
      </template>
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
