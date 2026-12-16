<script setup lang="ts">
import type { SchemaNodeType } from '~/schemas'
import InputBindingRow from '~/components/nodes/InputBindingRow.vue'
import { useScopedNode } from '~/composables/useScopedNode'
import horizontalAngleSvg from './horizontal-angle.svg'
import overhangSvg from './overhang.svg'
import roomDepthSvg from './room-depth.svg'
import verticalAngleSvg from './vertical-angle.svg'

type LightExposureNode = SchemaNodeType<'light_exposure'>
type LightExposureSettings = NonNullable<LightExposureNode['data']['settings']>
type SettingKey = keyof LightExposureSettings
type NumericSettingKey = {
  [K in SettingKey]: NonNullable<LightExposureSettings[K]> extends number ? K : never
}[SettingKey]
type LightExposureResult = NonNullable<LightExposureNode['data']['result']>
type PerRoom = NonNullable<LightExposureResult['elements']>[number]
type RoomCheck = NonNullable<PerRoom['checks']>[number]

interface Props {
  node: LightExposureNode
}

const props = defineProps<Props>()

const node = useScopedNode<LightExposureNode>(props.node.id)

const { t } = useI18n()

if (!node.value.data.settings) {
  node.value.data.settings = {
    clear_view_distance: 2.0,
    light_incidence_distance: 75.0,
    vertical_angle: 45.0,
    horizontal_angle: 30.0,
    angle_step: 1.0,
    required_ratio: 0.12,
    overhang_bonus_enabled: true,
    overhang_bound1: 1.5,
    overhang_bound2: 3.0,
    overhang_ratio2: 0.15,
    overhang_extra_distance: 1.0,
    overhang_extra_ratio: 0.02,
    room_depth_increase_enabled: true,
    room_depth_limit: 5.0,
    room_depth_interval: 1.0,
    room_depth_extra_ratio: 0.01,
    planar_clear_view_enabled: true,
    planar_clear_view_height: 1.2,
    planar_clear_view_distance: 6.0,
    planar_min_passed_windows: 1,
    room_shape_coefficient_enabled: false,
    room_shape_coefficient: 0.7,
  }
}
else {
  // Pre-existing nodes keep both bonuses and the planar check enabled until the user opts out.
  node.value.data.settings.overhang_bonus_enabled ??= true
  node.value.data.settings.room_depth_increase_enabled ??= true
  node.value.data.settings.planar_clear_view_enabled ??= true
  node.value.data.settings.planar_clear_view_height ??= 1.2
  node.value.data.settings.planar_clear_view_distance ??= 6.0
  node.value.data.settings.planar_min_passed_windows ??= 1
  // The room shape coefficient check is opt-in (off by default); backfill its
  // Java-rule default threshold for nodes saved before the feature existed.
  node.value.data.settings.room_shape_coefficient_enabled ??= false
  node.value.data.settings.room_shape_coefficient ??= 0.7
}

interface NumericField {
  key: NumericSettingKey
  labelKey: string
  step: number
  min?: number
  max?: number
  integer?: boolean
}

const clearViewFields: NumericField[] = [
  { key: 'clear_view_distance', labelKey: 'node.lightExposure.clearViewDistance', step: 0.5, min: 0 },
]

const lightFields: NumericField[] = [
  { key: 'light_incidence_distance', labelKey: 'node.lightExposure.lightIncidenceDistance', step: 5, min: 0 },
  { key: 'vertical_angle', labelKey: 'node.lightExposure.verticalAngle', step: 5, min: 0, max: 90 },
  { key: 'horizontal_angle', labelKey: 'node.lightExposure.horizontalAngle', step: 5, min: 0, max: 85 },
  { key: 'angle_step', labelKey: 'node.lightExposure.angleStep', step: 1, min: 0 },
]

const requiredRatioFields: NumericField[] = [
  { key: 'required_ratio', labelKey: 'node.lightExposure.requiredRatio', step: 0.005, min: 0, max: 1 },
]

const roomDepthFields: NumericField[] = [
  { key: 'room_depth_limit', labelKey: 'node.lightExposure.roomDepthLimit', step: 0.5, min: 0 },
  { key: 'room_depth_interval', labelKey: 'node.lightExposure.roomDepthInterval', step: 0.5, min: 0 },
  { key: 'room_depth_extra_ratio', labelKey: 'node.lightExposure.roomDepthExtraRatio', step: 0.005, min: 0 },
]

const planarFields: NumericField[] = [
  { key: 'planar_clear_view_height', labelKey: 'node.lightExposure.planarHeight', step: 0.1, min: 0 },
  { key: 'planar_clear_view_distance', labelKey: 'node.lightExposure.planarDistance', step: 0.5, min: 0 },
  { key: 'planar_min_passed_windows', labelKey: 'node.lightExposure.planarMinWindows', step: 1, min: 1, integer: true },
]

const shapeThreshold: NumericField = {
  key: 'room_shape_coefficient',
  labelKey: 'node.lightExposure.shapeThreshold',
  step: 0.01,
  min: 0,
  max: 1,
}

function updateSetting(key: NumericSettingKey, value: string) {
  const parsed = Number.parseFloat(value)
  if (!Number.isNaN(parsed)) {
    node.value.data.settings![key] = parsed
  }
}

function updateIntegerSetting(key: NumericSettingKey, value: string) {
  const parsed = Number.parseInt(value, 10)
  if (!Number.isNaN(parsed)) {
    node.value.data.settings![key] = parsed
  }
}

const result = computed(() => node.value.data.result)
const roomsChecked = computed(() => result.value?.summary_space_count)
const roomsPassed = computed(() => result.value?.summary_passed_count)
const roomsFailed = computed(() => result.value?.summary_failed_count)
const roomsPlanarPassed = computed(() => result.value?.summary_planar_passed_count)
const roomsPlanarFailed = computed(() => result.value?.summary_planar_failed_count)
const planarRan = computed(
  () => (roomsPlanarPassed.value ?? 0) + (roomsPlanarFailed.value ?? 0) > 0,
)
const errorCount = computed(() => result.value?.errors?.length ?? 0)

function formatPercent(value: number | undefined): string {
  if (value === undefined)
    return '–'
  return `${Math.round(value * 10000) / 100}%`
}

function formatCoefficient(value: number): string {
  return value.toFixed(2)
}

function checkFor(room: PerRoom, key: string): RoomCheck | undefined {
  return room.checks?.find(check => check.key === key)
}

function actualNumber(room: PerRoom, key: string): number | undefined {
  const value = checkFor(room, key)?.actual_value
  return typeof value === 'number' ? value : undefined
}

function expectedNumber(room: PerRoom, key: string): number | undefined {
  const value = checkFor(room, key)?.expected_value
  return typeof value === 'number' ? value : undefined
}

function passedOf(room: PerRoom, key: string): boolean | undefined {
  return checkFor(room, key)?.passed
}
</script>

<template>
  <div class="px-2">
    <div class="text-sm font-bold text-slate-800 mb-2 uppercase tracking-wide">
      {{ t('node.lightExposure.title') }}
    </div>
    <p class="mt-1 mb-3 text-xs text-slate-500">
      {{ t('node.lightExposure.description') }}
    </p>
  </div>

  <div class="flex flex-col gap-3 px-2 pb-2">
    <InputBindingRow
      :node-id="node.id"
      input-name="openings"
      :label="t('node.lightExposure.openingsInput')"
    />

    <div class="flex flex-col">
      <InputBindingRow
        :node-id="node.id"
        input-name="obstacles"
        :label="t('node.lightExposure.obstaclesInput')"
      />
      <p class="mt-2 text-xs text-slate-400">
        {{ t('node.lightExposure.obstaclesHint') }}
      </p>
    </div>

    <div class="flex flex-col">
      <InputBindingRow
        :node-id="node.id"
        input-name="wintergarden_spaces"
        :label="t('node.lightExposure.wintergardenSpacesInput')"
      />
      <p class="mt-2 text-xs text-slate-400">
        {{ t('node.lightExposure.wintergardenSpacesHint') }}
      </p>
    </div>

    <div class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3">
      <div class="flex flex-col gap-1">
        <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.lightExposure.clearViewSection') }}</label>
        <p class="text-xs text-slate-400">
          {{ t('node.lightExposure.clearViewHelp') }}
        </p>
      </div>
      <div
        v-for="field in clearViewFields"
        :key="field.key"
        class="flex flex-col gap-1"
      >
        <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t(field.labelKey) }}</label>
        <input
          type="number"
          :step="field.step"
          :min="field.min"
          :max="field.max"
          :value="node.data.settings?.[field.key]"
          class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
          @input="(e) => updateSetting(field.key, (e.target as HTMLInputElement).value)"
        >
      </div>
    </div>

    <div class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3">
      <div class="flex flex-col gap-1">
        <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.lightExposure.lightSection') }}</label>
        <p class="text-xs text-slate-400">
          {{ t('node.lightExposure.lightHelp') }}
        </p>
      </div>
      <div class="flex gap-2 items-start">
        <div class="flex flex-col items-center gap-1 flex-1">
          <img
            :src="verticalAngleSvg"
            :alt="t('node.lightExposure.verticalAngleDiagramAlt')"
            class="h-48 w-auto rounded border border-slate-200 bg-white"
          >
          <p class="text-[10px] text-slate-500 text-center">
            {{ t('node.lightExposure.verticalAngleTitle') }}
          </p>
        </div>
        <div class="flex flex-col items-center gap-1 flex-1">
          <img
            :src="horizontalAngleSvg"
            :alt="t('node.lightExposure.horizontalAngleDiagramAlt')"
            class="h-48 w-auto rounded border border-slate-200 bg-white"
          >
          <p class="text-[10px] text-slate-500 text-center">
            {{ t('node.lightExposure.horizontalAngleTitle') }}
          </p>
        </div>
      </div>
      <div
        v-for="field in lightFields"
        :key="field.key"
        class="flex flex-col gap-1"
      >
        <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t(field.labelKey) }}</label>
        <input
          type="number"
          :step="field.step"
          :min="field.min"
          :max="field.max"
          :value="node.data.settings?.[field.key]"
          class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
          @input="(e) => updateSetting(field.key, (e.target as HTMLInputElement).value)"
        >
      </div>
    </div>

    <div class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3">
      <div class="flex flex-col gap-1">
        <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.lightExposure.ratioSection') }}</label>
        <p class="text-xs text-slate-400">
          {{ t('node.lightExposure.ratioHelp') }}
        </p>
      </div>
      <div
        v-for="field in requiredRatioFields"
        :key="field.key"
        class="flex flex-col gap-1"
      >
        <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t(field.labelKey) }}</label>
        <input
          type="number"
          :step="field.step"
          :min="field.min"
          :max="field.max"
          :value="node.data.settings?.[field.key]"
          class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
          @input="(e) => updateSetting(field.key, (e.target as HTMLInputElement).value)"
        >
      </div>

      <div class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3">
        <div class="flex flex-col gap-1">
          <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.lightExposure.overhangSection') }}</label>
          <UCheckbox
            v-model="node.data.settings!.overhang_bonus_enabled"
            :label="t('node.lightExposure.overhangBonusEnabled')"
            :description="t('node.lightExposure.overhangHelp')"
            size="sm"
          />
        </div>
        <div
          class="flex flex-col gap-3"
          :class="{ 'opacity-50 grayscale pointer-events-none': !node.data.settings?.overhang_bonus_enabled }"
        >
          <div class="flex flex-col gap-2">
            <InputBindingRow
              :node-id="node.id"
              input-name="overhang_obstacles"
              :label="t('node.lightExposure.overhangObstaclesInput')"
            />
            <p class="text-xs text-slate-400">
              {{ t('node.lightExposure.overhangObstaclesHint') }}
            </p>
          </div>
          <div class="grid grid-cols-2 gap-x-4 gap-y-2">
            <div class="flex flex-col gap-1">
              <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t('node.lightExposure.requiredRatio') }}</label>
              <p class="bg-slate-100 border border-slate-200 rounded px-2 py-1 text-xs text-slate-800">
                {{ node.data.settings?.required_ratio }}
              </p>
            </div>
            <div class="flex flex-col gap-1">
              <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t('node.lightExposure.overhangBound1') }}</label>
              <input
                type="number"
                :step="0.5"
                :min="0"
                :value="node.data.settings?.overhang_bound1"
                class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
                @input="(e) => updateSetting('overhang_bound1', (e.target as HTMLInputElement).value)"
              >
            </div>
            <div class="flex flex-col gap-1">
              <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t('node.lightExposure.overhangRatio2') }}</label>
              <input
                type="number"
                :step="0.005"
                :min="0"
                :max="1"
                :value="node.data.settings?.overhang_ratio2"
                class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
                @input="(e) => updateSetting('overhang_ratio2', (e.target as HTMLInputElement).value)"
              >
            </div>
            <div class="flex flex-col gap-1">
              <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t('node.lightExposure.overhangBound2') }}</label>
              <input
                type="number"
                :step="0.5"
                :min="0"
                :value="node.data.settings?.overhang_bound2"
                class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
                @input="(e) => updateSetting('overhang_bound2', (e.target as HTMLInputElement).value)"
              >
            </div>
          </div>
          <p class="text-xs text-slate-400">
            {{ t('node.lightExposure.overhangIncreaseHint') }}
          </p>
          <div class="grid grid-cols-2 gap-x-4">
            <div class="flex flex-col gap-1">
              <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t('node.lightExposure.overhangExtraRatio') }}</label>
              <input
                type="number"
                :step="0.005"
                :min="0"
                :value="node.data.settings?.overhang_extra_ratio"
                class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
                @input="(e) => updateSetting('overhang_extra_ratio', (e.target as HTMLInputElement).value)"
              >
            </div>
            <div class="flex flex-col gap-1">
              <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t('node.lightExposure.overhangExtraDistance') }}</label>
              <input
                type="number"
                :step="0.5"
                :min="0"
                :value="node.data.settings?.overhang_extra_distance"
                class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
                @input="(e) => updateSetting('overhang_extra_distance', (e.target as HTMLInputElement).value)"
              >
            </div>
          </div>
          <div class="flex flex-col items-center gap-1">
            <img
              :src="overhangSvg"
              :alt="t('node.lightExposure.overhangDiagramAlt')"
              class="h-48 w-auto rounded border border-slate-200 bg-white"
            >
            <p class="text-[10px] text-slate-500 text-center">
              {{ t('node.lightExposure.overhangTitle') }}
            </p>
          </div>
        </div>
      </div>

      <div class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3">
        <div class="flex flex-col gap-1">
          <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.lightExposure.roomDepthSection') }}</label>
          <UCheckbox
            v-model="node.data.settings!.room_depth_increase_enabled"
            :label="t('node.lightExposure.roomDepthIncreaseEnabled')"
            :description="t('node.lightExposure.roomDepthHelp')"
            size="sm"
          />
        </div>
        <div
          class="flex flex-col gap-3"
          :class="{ 'opacity-50 grayscale pointer-events-none': !node.data.settings?.room_depth_increase_enabled }"
        >
          <div
            v-for="field in roomDepthFields"
            :key="field.key"
            class="flex flex-col gap-1"
          >
            <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t(field.labelKey) }}</label>
            <input
              type="number"
              :step="field.step"
              :min="field.min"
              :max="field.max"
              :value="node.data.settings?.[field.key]"
              class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
              @input="(e) => updateSetting(field.key, (e.target as HTMLInputElement).value)"
            >
          </div>
        </div>
      </div>

      <div class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3">
        <div class="flex flex-col gap-1">
          <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.lightExposure.shapeSection') }}</label>
          <UCheckbox
            v-model="node.data.settings!.room_shape_coefficient_enabled"
            :label="t('node.lightExposure.shapeEnabled')"
            :description="t('node.lightExposure.shapeHelp')"
            size="sm"
          />
        </div>
        <div
          class="flex flex-col gap-3"
          :class="{ 'opacity-50 pointer-events-none': !node.data.settings?.room_shape_coefficient_enabled }"
        >
          <div class="flex flex-col gap-1">
            <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t(shapeThreshold.labelKey) }}</label>
            <input
              type="number"
              :step="shapeThreshold.step"
              :min="shapeThreshold.min"
              :max="shapeThreshold.max"
              :value="node.data.settings?.room_shape_coefficient"
              class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
              @input="(e) => updateSetting('room_shape_coefficient', (e.target as HTMLInputElement).value)"
            >
          </div>
          <div class="flex flex-col items-center gap-1">
            <img
              :src="roomDepthSvg"
              :alt="t('node.lightExposure.roomDepthDiagramAlt')"
              class="h-48 w-auto rounded border border-slate-200 bg-white"
            >
            <p class="text-[10px] text-slate-500 text-center">
              {{ t('node.lightExposure.shapeDiagramTitle') }}
            </p>
          </div>
        </div>
      </div>
    </div>

    <div class="flex flex-col gap-3 border border-slate-200 rounded-lg p-3">
      <div class="flex flex-col gap-1">
        <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.lightExposure.planarSection') }}</label>
        <UCheckbox
          v-model="node.data.settings!.planar_clear_view_enabled"
          :label="t('node.lightExposure.planarEnabled')"
          :description="t('node.lightExposure.planarHelp')"
          size="sm"
        />
      </div>
      <div
        class="flex flex-col gap-3"
        :class="{ 'opacity-50 grayscale pointer-events-none': !node.data.settings?.planar_clear_view_enabled }"
      >
        <div
          v-for="field in planarFields"
          :key="field.key"
          class="flex flex-col gap-1"
        >
          <label class="text-[10px] text-slate-500 font-semibold tracking-tight">{{ t(field.labelKey) }}</label>
          <input
            type="number"
            :step="field.step"
            :min="field.min"
            :max="field.max"
            :value="node.data.settings?.[field.key]"
            class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
            @input="(e) => field.integer ? updateIntegerSetting(field.key, (e.target as HTMLInputElement).value) : updateSetting(field.key, (e.target as HTMLInputElement).value)"
          >
        </div>
      </div>
    </div>

    <div class="border-t border-slate-200 pt-3 flex flex-col gap-2">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">{{ t('node.lightExposure.resultsTitle') }}</label>
      <div v-if="roomsChecked === undefined" class="text-xs text-slate-400">
        {{ t('node.lightExposure.noOutputYet') }}
      </div>
      <template v-else>
        <div class="flex flex-wrap gap-2">
          <div class="rounded-full bg-slate-100 px-2 py-1 text-xs font-medium text-slate-700 w-fit">
            {{ t('node.lightExposure.roomsChecked', { count: roomsChecked }) }}
          </div>
          <div class="rounded-full bg-green-50 px-2 py-1 text-xs font-medium text-green-700 w-fit">
            {{ t('node.lightExposure.roomsPassed', { count: roomsPassed ?? 0 }) }}
          </div>
          <div class="rounded-full bg-red-50 px-2 py-1 text-xs font-medium text-red-700 w-fit">
            {{ t('node.lightExposure.roomsFailed', { count: roomsFailed ?? 0 }) }}
          </div>
          <div
            v-if="planarRan"
            class="rounded-full bg-green-50 px-2 py-1 text-xs font-medium text-green-700 w-fit"
          >
            {{ t('node.lightExposure.roomsPlanarPassed', { count: roomsPlanarPassed ?? 0 }) }}
          </div>
          <div
            v-if="planarRan"
            class="rounded-full bg-red-50 px-2 py-1 text-xs font-medium text-red-700 w-fit"
          >
            {{ t('node.lightExposure.roomsPlanarFailed', { count: roomsPlanarFailed ?? 0 }) }}
          </div>
        </div>
        <div
          v-for="(room, index) in result?.elements"
          :key="index"
          class="flex items-center gap-2 text-xs text-slate-600"
        >
          <span
            class="inline-block w-2 h-2 rounded-full"
            :class="room.failed ? 'bg-red-500' : 'bg-green-500'"
          />
          <span>
            {{ t('node.lightExposure.roomSpaces', { count: room.express_ids.length }) }}
          </span>
          <span
            v-if="actualNumber(room, 'planar_clear_view') !== undefined"
            class="text-slate-400"
          >
            {{ t('node.lightExposure.roomPlanarWindows', { passed: actualNumber(room, 'planar_clear_view'), required: expectedNumber(room, 'planar_clear_view') ?? 0 }) }}
          </span>
          <span
            v-if="actualNumber(room, 'room_shape_coefficient') !== undefined"
            :class="passedOf(room, 'room_shape_coefficient') === false ? 'text-red-600' : 'text-slate-400'"
          >
            {{ t('node.lightExposure.roomShapeCoefficient', { coefficient: formatCoefficient(actualNumber(room, 'room_shape_coefficient')!) }) }}
          </span>
          <span class="ml-auto font-medium" :class="room.failed ? 'text-red-700' : 'text-green-700'">
            {{ formatPercent(actualNumber(room, 'light_exposure_ratio')) }}
            <span class="text-slate-400 font-normal">
              {{ t('node.lightExposure.requiredAt', { required: formatPercent(expectedNumber(room, 'light_exposure_ratio')) }) }}
            </span>
          </span>
        </div>
        <div v-if="errorCount > 0" class="text-xs text-amber-700">
          {{ t('node.lightExposure.errorCount', { count: errorCount }) }}
        </div>
      </template>
    </div>
  </div>
</template>
