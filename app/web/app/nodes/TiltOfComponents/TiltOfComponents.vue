<script setup lang="ts">
import type {
  ComparisonMethod,
  ElementCategory,
  LimitField,
  LimitUnit,
  TiltOfComponentsNode,
} from './types'
import { useScopedNode } from '~/composables/useScopedNode'
import diagram1dSvg from './diagram-1d.svg'
import diagram2dSvg from './diagram-2d.svg'
import diagramFittingsSvg from './diagram-fittings.svg'
import LimitUnitToggle from './LimitUnitToggle.vue'
import {
  activeLimitFields,
  COMPARISON_METHOD_OPTIONS,
  ELEMENT_CATEGORY_OPTIONS,
  LIMIT_FIELDS,
  requiresExactValue,
  requiresInterval,
  requiresLowerLimit,
  requiresUpperLimit,
} from './types'

interface Props {
  node: TiltOfComponentsNode
}

const props = defineProps<Props>()
const node = useScopedNode<TiltOfComponentsNode>(props.node.id)
const { t } = useI18n()

const decimalTooltip = computed(() => t('node.tiltOfComponents.decimalTooltip'))

if (!node.value.data.settings) {
  node.value.data.settings = {
    element_category: '2d',
    comparison_method: 'greater_than_lower',
    limit_unit: 'deg',
    lower_limit: 0,
    upper_limit: 90,
    interval_lower: 0,
    interval_upper: 90,
    exact_value: 0,
    horizontal_separation_angle: 5,
    sag_tolerance: 0.001,
    tolerance: 0.1,
  }
}

if (!node.value.data.settings.element_category)
  node.value.data.settings.element_category = '2d'

if (!node.value.data.settings.comparison_method)
  node.value.data.settings.comparison_method = 'greater_than_lower'

if (!node.value.data.settings.limit_unit)
  node.value.data.settings.limit_unit = 'deg'

if (node.value.data.settings.lower_limit === undefined)
  node.value.data.settings.lower_limit = 0

if (node.value.data.settings.upper_limit === undefined)
  node.value.data.settings.upper_limit = 90

if (node.value.data.settings.interval_lower === undefined)
  node.value.data.settings.interval_lower = 0

if (node.value.data.settings.interval_upper === undefined)
  node.value.data.settings.interval_upper = 90

if (node.value.data.settings.exact_value === undefined)
  node.value.data.settings.exact_value = 0

if (node.value.data.settings.horizontal_separation_angle === undefined)
  node.value.data.settings.horizontal_separation_angle = 5

if (node.value.data.settings.sag_tolerance === undefined)
  node.value.data.settings.sag_tolerance = 0.001

if (node.value.data.settings.tolerance === undefined)
  node.value.data.settings.tolerance = 0.1

const comparisonMethod = computed<ComparisonMethod | undefined>(
  () => node.value.data.settings?.comparison_method,
)

const elementCategory = computed<ElementCategory | undefined>(
  () => node.value.data.settings?.element_category,
)

const angleLabel = computed<string>(() =>
  elementCategory.value === '2d' ? t('node.tiltOfComponents.angle2d') : 'α',
)

const measuredTerm = computed<string>(() => {
  if (elementCategory.value === '1d')
    return t('node.tiltOfComponents.termAxis')
  if (elementCategory.value === 'pipe_fittings')
    return t('node.tiltOfComponents.termPath')
  return t('node.tiltOfComponents.termSurface')
})

const diagramCaption = computed<string>(() => {
  if (elementCategory.value === '2d')
    return t('node.tiltOfComponents.diagram2dCaption')
  if (elementCategory.value === '1d')
    return t('node.tiltOfComponents.diagram1dCaption')
  return t('node.tiltOfComponents.diagramFittingsCaption')
})

// Percent slope is rise over horizontal run × 100, so 1 % ≈ 0.5729° and
// 100 % = 45°. No finite percentage reaches 90° (vertical).
function degreesToPercentSlope(degrees: number): number {
  return 100 * Math.tan((degrees * Math.PI) / 180)
}

function percentSlopeToDegrees(percent: number): number {
  return (Math.atan(percent / 100) * 180) / Math.PI
}

function defaultLimitValue(field: LimitField, unit: LimitUnit): number {
  if (field === 'upper_limit' || field === 'interval_upper')
    return unit === 'slope_percent' ? 100 : 90
  return 0
}

const limitUnit = computed<LimitUnit | undefined>(
  () => node.value.data.settings?.limit_unit,
)

// Percent has no finite equivalent for an active limit of 90° or more, so the
// % segment is disabled instead of silently changing the requirement.
const percentBlocked = computed<boolean>(() => {
  if (limitUnit.value !== 'deg')
    return false
  const settings = node.value.data.settings
  if (!settings)
    return false
  return activeLimitFields(comparisonMethod.value).some((field) => {
    const value = settings[field]
    return typeof value === 'number' && Number.isFinite(value) && value >= 90
  })
})

const limitUnitSuffix = computed<string>(() =>
  limitUnit.value === 'slope_percent' ? '%' : '°',
)

const limitPreview = computed<string | null>(() => {
  if (limitUnit.value !== 'slope_percent')
    return null
  const settings = node.value.data.settings
  if (!settings)
    return null
  const format = (value: number | undefined) =>
    typeof value === 'number' && Number.isFinite(value)
      ? percentSlopeToDegrees(value).toFixed(2)
      : '—'
  if (requiresInterval(comparisonMethod.value))
    return `≈ ${format(settings.interval_lower)}° – ${format(settings.interval_upper)}°`
  const field = activeLimitFields(comparisonMethod.value)[0]
  if (!field)
    return null
  return `≈ ${format(settings[field])}°`
})

function setLimitUnit(next: LimitUnit) {
  const settings = node.value.data.settings
  if (!settings)
    return
  const current = settings.limit_unit ?? 'deg'
  if (next === current)
    return

  // An active limit of 90° (or more) has no finite percent equivalent; refuse
  // the switch instead of silently changing the requirement. The toggle also
  // disables % in this case (see percentBlocked).
  if (next === 'slope_percent' && percentBlocked.value)
    return

  // Convert every stored limit so the physical thresholds do not change.
  // Inactive 90° defaults become the percent-mode default (100 %), since
  // vertical cannot be expressed as a finite percent.
  for (const field of LIMIT_FIELDS) {
    const value = settings[field]
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      settings[field] = defaultLimitValue(field, next)
      continue
    }
    if (current === 'deg' && next === 'slope_percent') {
      // Values at or beyond 90° have no finite percent equivalent; upper
      // bounds fall back to the percent-mode default (100 %), other limits
      // to 0. Active 90° limits are rejected above, before any conversion.
      settings[field] = value >= 90
        ? (field === 'upper_limit' || field === 'interval_upper' ? 100 : 0)
        : degreesToPercentSlope(value)
    }
    else if (current === 'slope_percent' && next === 'deg') {
      settings[field] = percentSlopeToDegrees(value)
    }
  }
  settings.limit_unit = next
}
</script>

<template>
  <div class="flex flex-col gap-3 px-2">
    <div>
      <div class="text-sm font-bold text-slate-800 uppercase tracking-wide">
        {{ t('node.tiltOfComponents.title') }}
      </div>
      <p class="mt-1 text-xs text-slate-500">
        {{ t('node.tiltOfComponents.description') }}
      </p>
    </div>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.elementCategory') }}</label>
      <UTooltip :text="t('node.tiltOfComponents.elementCategoryHelp')">
        <select
          v-model="node.data.settings!.element_category"
          class="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm text-slate-800"
        >
          <option
            v-for="category in ELEMENT_CATEGORY_OPTIONS"
            :key="category.value"
            :value="category.value"
          >
            {{ t(category.labelKey) }}
          </option>
        </select>
      </UTooltip>
    </div>

    <div class="flex flex-col gap-1 rounded-lg border border-slate-200 bg-white p-2">
      <img
        v-if="elementCategory === '2d'"
        :src="diagram2dSvg"
        :alt="t('node.tiltOfComponents.diagram2dAria')"
        class="h-56 w-full"
      >
      <img
        v-else-if="elementCategory === '1d'"
        :src="diagram1dSvg"
        :alt="t('node.tiltOfComponents.diagram1dAria')"
        class="h-44 w-full"
      >
      <div
        v-else-if="elementCategory === 'pipe_fittings'"
        class="rounded border border-slate-100 p-1"
      >
        <img
          :src="diagramFittingsSvg"
          :alt="`${t('node.tiltOfComponents.diagramFittingsBendAria')} ${t('node.tiltOfComponents.diagramFittingsTeeAria')}`"
          class="h-auto w-full"
        >
      </div>
      <p class="text-xs text-slate-400">
        {{ diagramCaption }}
      </p>
    </div>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.comparisonMethod') }}</label>
      <select
        v-model="node.data.settings!.comparison_method"
        class="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm text-slate-800"
      >
        <option
          v-for="method in COMPARISON_METHOD_OPTIONS"
          :key="method.value"
          :value="method.value"
        >
          {{ t(method.labelKey) }}
        </option>
      </select>
    </div>

    <div class="flex flex-col gap-2 rounded-lg border border-slate-200 bg-white p-2">
      <template v-if="requiresLowerLimit(comparisonMethod)">
        <div class="flex items-center justify-between gap-2">
          <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.lowerLimit') }} ({{ limitUnitSuffix }})</label>
          <span v-if="limitPreview" class="text-xs text-slate-400">{{ limitPreview }}</span>
          <LimitUnitToggle :model-value="limitUnit ?? 'deg'" :disabled-percent="percentBlocked" @update:model-value="setLimitUnit" />
        </div>
        <UTooltip :text="decimalTooltip" class="w-full">
          <input
            v-model.number="node.data.settings!.lower_limit"
            type="number"
            step="any"
            class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
          >
        </UTooltip>
        <p class="text-xs text-slate-400">
          {{ t('node.tiltOfComponents.flaggedAbove', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
      </template>

      <template v-else-if="requiresUpperLimit(comparisonMethod)">
        <div class="flex items-center justify-between gap-2">
          <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.upperLimit') }} ({{ limitUnitSuffix }})</label>
          <span v-if="limitPreview" class="text-xs text-slate-400">{{ limitPreview }}</span>
          <LimitUnitToggle :model-value="limitUnit ?? 'deg'" :disabled-percent="percentBlocked" @update:model-value="setLimitUnit" />
        </div>
        <UTooltip :text="decimalTooltip" class="w-full">
          <input
            v-model.number="node.data.settings!.upper_limit"
            type="number"
            step="any"
            class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
          >
        </UTooltip>
        <p class="text-xs text-slate-400">
          {{ t('node.tiltOfComponents.flaggedBelow', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
      </template>

      <template v-else-if="requiresInterval(comparisonMethod)">
        <div class="flex items-center justify-between gap-2">
          <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.interval') }} ({{ limitUnitSuffix }})</label>
          <span v-if="limitPreview" class="text-xs text-slate-400">{{ limitPreview }}</span>
          <LimitUnitToggle :model-value="limitUnit ?? 'deg'" :disabled-percent="percentBlocked" @update:model-value="setLimitUnit" />
        </div>
        <div class="flex items-center gap-2">
          <UTooltip :text="decimalTooltip" class="w-full">
            <input
              v-model.number="node.data.settings!.interval_lower"
              type="number"
              step="any"
              :placeholder="t('node.tiltOfComponents.lowerPlaceholder')"
              class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
            >
          </UTooltip>
          <UTooltip :text="decimalTooltip" class="w-full">
            <input
              v-model.number="node.data.settings!.interval_upper"
              type="number"
              step="any"
              :placeholder="t('node.tiltOfComponents.upperPlaceholder')"
              class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
            >
          </UTooltip>
        </div>
        <p v-if="comparisonMethod === 'inside_interval'" class="text-xs text-slate-400">
          {{ t('node.tiltOfComponents.flaggedInside', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
        <p v-else class="text-xs text-slate-400">
          {{ t('node.tiltOfComponents.flaggedOutside', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
      </template>

      <template v-else-if="requiresExactValue(comparisonMethod)">
        <div class="flex items-center justify-between gap-2">
          <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.exactValue') }} ({{ limitUnitSuffix }})</label>
          <span v-if="limitPreview" class="text-xs text-slate-400">{{ limitPreview }}</span>
          <LimitUnitToggle :model-value="limitUnit ?? 'deg'" :disabled-percent="percentBlocked" @update:model-value="setLimitUnit" />
        </div>
        <UTooltip :text="decimalTooltip" class="w-full">
          <input
            v-model.number="node.data.settings!.exact_value"
            type="number"
            step="any"
            class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
          >
        </UTooltip>
        <p class="text-xs text-slate-400">
          {{ t('node.tiltOfComponents.flaggedExact', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
      </template>
    </div>

    <div class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.tolerance') }}</label>
      <UTooltip :text="decimalTooltip" class="w-full">
        <input
          v-model.number="node.data.settings!.tolerance"
          type="number"
          step="any"
          class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
        >
      </UTooltip>
    </div>

    <div v-if="elementCategory === '2d'" class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.separationAngle') }}</label>
      <UTooltip :text="decimalTooltip" class="w-full">
        <input
          v-model.number="node.data.settings!.horizontal_separation_angle"
          type="number"
          step="any"
          class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
        >
      </UTooltip>
      <p class="text-xs text-slate-400">
        {{ t('node.tiltOfComponents.separationAngleHelp1') }}<br>
        {{ t('node.tiltOfComponents.separationAngleHelp2') }}<br>
        {{ t('node.tiltOfComponents.separationAngleHelp3') }}<br>
        {{ t('node.tiltOfComponents.separationAngleHelp4') }}
      </p>
    </div>

    <div v-if="elementCategory === '2d'" class="flex flex-col gap-1 rounded-lg border border-slate-200 bg-white p-2">
      <svg
        viewBox="0 0 700 165"
        class="h-40 w-full"
        preserveAspectRatio="xMidYMid meet"
        role="img"
        :aria-label="t('node.tiltOfComponents.separationDiagramAria')"
      >
        <polyline
          points="40,150 125,110 280,90 420,90 575,110 660,150"
          fill="none"
          stroke="#222"
          stroke-width="3"
        />
        <polygon
          points="278,90 398,90 396,70 285,87"
          fill="#6f95c8"
          fill-opacity="0.5"
          stroke="#6f95c8"
          stroke-width="1"
        />
        <text
          x="420"
          y="78"
          font-size="26"
          font-weight="bold"
          fill="#2563eb"
          font-family="sans-serif"
        >
          S
        </text>
        <text
          x="20"
          y="26"
          font-size="15"
          fill="#475569"
          font-family="sans-serif"
        >
          {{ t('node.tiltOfComponents.topView') }}
        </text>
      </svg>
      <p class="text-xs text-slate-400">
        {{ t('node.tiltOfComponents.separationDiagramCaption') }}
      </p>
    </div>

    <div v-if="elementCategory === 'pipe_fittings'" class="flex flex-col gap-2">
      <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.sagTolerance') }}</label>
      <UTooltip :text="decimalTooltip" class="w-full">
        <input
          v-model.number="node.data.settings!.sag_tolerance"
          type="number"
          step="any"
          class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
        >
      </UTooltip>
      <p class="text-xs text-slate-400">
        {{ t('node.tiltOfComponents.sagToleranceHelp1') }}<br>
        {{ t('node.tiltOfComponents.sagToleranceHelp2') }}
      </p>
    </div>
  </div>
</template>
