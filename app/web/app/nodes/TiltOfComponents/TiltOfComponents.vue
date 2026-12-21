<script setup lang="ts">
import type {
  ComparisonMethod,
  ElementCategory,
  TiltOfComponentsNode,
} from './types'
import { useScopedNode } from '~/composables/useScopedNode'
import {
  COMPARISON_METHOD_OPTIONS,
  ELEMENT_CATEGORY_OPTIONS,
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
  elementCategory.value === '2d' ? 'α₁ or α₂' : 'α',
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
      <svg
        v-if="elementCategory === '2d'"
        viewBox="0 0 460 150"
        class="h-56 w-full"
        preserveAspectRatio="xMidYMid meet"
        role="img"
        :aria-label="t('node.tiltOfComponents.diagram2dAria')"
      >
        <line
          x1="12"
          y1="128"
          x2="450"
          y2="128"
          stroke="#94a3b8"
          stroke-width="1.5"
          stroke-dasharray="5 4"
        />
        <polygon
          points="44,128 64,38 88,38 68,128"
          fill="#e2e8f0"
          stroke="#cbd5e1"
          stroke-width="1.5"
        />
        <line
          x1="44"
          y1="128"
          x2="64"
          y2="38"
          stroke="#2563eb"
          stroke-width="4"
          stroke-linecap="round"
        />
        <line
          x1="68"
          y1="128"
          x2="88"
          y2="38"
          stroke="#2563eb"
          stroke-width="4"
          stroke-linecap="round"
        />
        <path
          d="M 57 128 A 13 13 0 0 0 46.8 115.3"
          fill="none"
          stroke="#64748b"
          stroke-width="1.5"
        />
        <text
          x="57.2"
          y="117.4"
          font-size="13"
          fill="#334155"
          font-family="sans-serif"
          font-style="italic"
          text-anchor="middle"
        >
          α₁
        </text>
        <path
          d="M 86 128 A 18 18 0 0 0 71.9 110.4"
          fill="none"
          stroke="#64748b"
          stroke-width="1.5"
        />
        <text
          x="86.3"
          y="113.3"
          font-size="13"
          fill="#334155"
          font-family="sans-serif"
          font-style="italic"
          text-anchor="middle"
        >
          α₂
        </text>
        <polygon
          points="253,128 270.5,38 295.5,38 297,128"
          fill="#e2e8f0"
          stroke="#cbd5e1"
          stroke-width="1.5"
        />
        <line
          x1="253"
          y1="128"
          x2="270.5"
          y2="38"
          stroke="#2563eb"
          stroke-width="4"
          stroke-linecap="round"
        />
        <line
          x1="297"
          y1="128"
          x2="295.5"
          y2="38"
          stroke="#2563eb"
          stroke-width="4"
          stroke-linecap="round"
        />
        <path
          d="M 266 128 A 13 13 0 0 0 255.4 115.2"
          fill="none"
          stroke="#64748b"
          stroke-width="1.5"
        />
        <text
          x="266"
          y="117.3"
          font-size="13"
          fill="#334155"
          font-family="sans-serif"
          font-style="italic"
          text-anchor="middle"
        >
          α₁
        </text>
        <path
          d="M 314 128 A 17 17 0 0 0 297.3 111"
          fill="none"
          stroke="#64748b"
          stroke-width="1.5"
        />
        <text
          x="312.8"
          y="112.5"
          font-size="13"
          fill="#334155"
          font-family="sans-serif"
          font-style="italic"
          text-anchor="middle"
        >
          α₂
        </text>
      </svg>

      <svg
        v-else-if="elementCategory === '1d'"
        viewBox="0 0 220 150"
        class="h-44 w-full"
        preserveAspectRatio="xMidYMid meet"
        role="img"
        :aria-label="t('node.tiltOfComponents.diagram1dAria')"
      >
        <line
          x1="18"
          y1="126"
          x2="205"
          y2="126"
          stroke="#94a3b8"
          stroke-width="1.5"
          stroke-dasharray="5 4"
        />
        <polygon
          points="92.2,124.3 112.2,32.3 127.8,35.7 107.8,127.7"
          fill="#e2e8f0"
          stroke="#cbd5e1"
          stroke-width="1.5"
        />
        <line
          x1="100"
          y1="126"
          x2="120"
          y2="34"
          stroke="#2563eb"
          stroke-width="4"
          stroke-linecap="round"
        />
        <path
          d="M 128 126 A 28 28 0 0 0 106 98.6"
          fill="none"
          stroke="#64748b"
          stroke-width="1.5"
        />
        <line
          x1="132"
          y1="113"
          x2="150"
          y2="116"
          stroke="#64748b"
          stroke-width="1"
        />
        <text
          x="152"
          y="119"
          font-size="12"
          fill="#334155"
          font-family="sans-serif"
          font-style="italic"
        >
          α
        </text>
      </svg>

      <div
        v-else-if="elementCategory === 'pipe_fittings'"
        class="rounded border border-slate-100 p-1"
      >
        <svg
          viewBox="43 29 370 101"
          class="h-auto w-full"
          preserveAspectRatio="xMidYMid meet"
          role="img"
          :aria-label="`${t('node.tiltOfComponents.diagramFittingsBendAria')} ${t('node.tiltOfComponents.diagramFittingsTeeAria')}`"
        >
          <g transform="translate(0 -25)">

            <!-- 90 degree bend body: outline, then fill -->
            <path
              d="M 62.0 90.5 A 76 76 0 0 0 167.5 111.0"
              fill="none"
              stroke="#cbd5e1"
              stroke-width="22"
              stroke-linecap="butt"
            />
            <path
              d="M 62.0 90.5 A 76 76 0 0 0 167.5 111.0"
              fill="none"
              stroke="#e2e8f0"
              stroke-width="18"
              stroke-linecap="butt"
            />

            <!-- Straight cut ends at the sockets -->
            <line
              x1="52.9"
              y1="96.7"
              x2="71.1"
              y2="84.3"
              stroke="#94a3b8"
              stroke-width="1.5"
              stroke-linecap="butt"
            />
            <line
              x1="161.3"
              y1="101.9"
              x2="173.7"
              y2="120.1"
              stroke="#94a3b8"
              stroke-width="1.5"
              stroke-linecap="butt"
            />

            <!-- Traced path centerline -->
            <path
              d="M 62.0 90.5 A 76 76 0 0 0 167.5 111.0"
              fill="none"
              stroke="#2563eb"
              stroke-width="4"
              stroke-linecap="round"
            />

            <!-- Slope: horizontal reference, socket chord, angle arc -->
            <line
              x1="62.0"
              y1="90.5"
              x2="150"
              y2="90.5"
              stroke="#94a3b8"
              stroke-width="1.5"
              stroke-dasharray="5 4"
            />
            <line
              x1="62.0"
              y1="90.5"
              x2="167.5"
              y2="111.0"
              stroke="#64748b"
              stroke-width="1.2"
              stroke-dasharray="4 3"
            />
            <path
              d="M 104.0 90.5 A 42 42 0 0 1 103.2 98.5"
              fill="none"
              stroke="#64748b"
              stroke-width="1.5"
            />
            <line
              x1="106.6"
              y1="94.5"
              x2="120"
              y2="86"
              stroke="#64748b"
              stroke-width="1"
            />
            <text
              x="122"
              y="86"
              font-size="12"
              fill="#334155"
              font-family="sans-serif"
              font-style="italic"
            >
              α
            </text>

            <!-- Sag: envelope level at the lower socket, dip depth -->
            <line
              x1="118"
              y1="111.0"
              x2="190"
              y2="111.0"
              stroke="#64748b"
              stroke-width="1"
              stroke-dasharray="4 3"
            />
            <line
              x1="125.0"
              y1="111.0"
              x2="125.0"
              y2="124.0"
              stroke="#64748b"
              stroke-width="1.2"
            />
            <line
              x1="119.0"
              y1="111.0"
              x2="131.0"
              y2="111.0"
              stroke="#64748b"
              stroke-width="1.2"
            />
            <line
              x1="119.0"
              y1="124.0"
              x2="131.0"
              y2="124.0"
              stroke="#64748b"
              stroke-width="1.2"
            />
            <text
              x="116"
              y="121"
              font-size="12"
              fill="#334155"
              font-family="sans-serif"
              font-style="italic"
              text-anchor="end"
            >
              s
            </text>
          </g>

          <g transform="translate(215 0)">

            <!-- Tee body: run outline, branch outline, run fill, branch fill -->
            <line
              x1="53.0"
              y1="88.2"
              x2="187.0"
              y2="111.8"
              stroke="#cbd5e1"
              stroke-width="22"
              stroke-linecap="butt"
            />
            <line
              x1="120"
              y1="100"
              x2="130.4"
              y2="40.9"
              stroke="#cbd5e1"
              stroke-width="22"
              stroke-linecap="butt"
            />
            <line
              x1="53.0"
              y1="88.2"
              x2="187.0"
              y2="111.8"
              stroke="#e2e8f0"
              stroke-width="18"
              stroke-linecap="butt"
            />
            <line
              x1="120"
              y1="100"
              x2="130.4"
              y2="40.9"
              stroke="#e2e8f0"
              stroke-width="18"
              stroke-linecap="butt"
            />

            <!-- Straight cut ends at the sockets -->
            <line
              x1="54.9"
              y1="77.4"
              x2="51.1"
              y2="99.0"
              stroke="#94a3b8"
              stroke-width="1.5"
              stroke-linecap="butt"
            />
            <line
              x1="188.9"
              y1="101.0"
              x2="185.1"
              y2="122.6"
              stroke="#94a3b8"
              stroke-width="1.5"
              stroke-linecap="butt"
            />
            <line
              x1="141.2"
              y1="42.8"
              x2="119.6"
              y2="39.0"
              stroke="#94a3b8"
              stroke-width="1.5"
              stroke-linecap="butt"
            />

            <!-- Traced arms from each socket to the junction -->
            <line
              x1="53.0"
              y1="88.2"
              x2="120"
              y2="100"
              stroke="#2563eb"
              stroke-width="4"
              stroke-linecap="round"
            />
            <line
              x1="120"
              y1="100"
              x2="187.0"
              y2="111.8"
              stroke="#2563eb"
              stroke-width="4"
              stroke-linecap="round"
            />
            <line
              x1="120"
              y1="100"
              x2="130.4"
              y2="40.9"
              stroke="#2563eb"
              stroke-width="4"
              stroke-linecap="round"
            />
            <circle cx="120" cy="100" r="3.5" fill="#2563eb" />

            <!-- Slope: horizontal reference at the left socket, angle arc, alpha -->
            <line
              x1="53.0"
              y1="88.2"
              x2="112"
              y2="88.2"
              stroke="#94a3b8"
              stroke-width="1.5"
              stroke-dasharray="5 4"
            />
            <path
              d="M 95 88.2 A 42 42 0 0 1 94.4 95.5"
              fill="none"
              stroke="#64748b"
              stroke-width="1.5"
            />
            <line
              x1="95.5"
              y1="87.5"
              x2="99"
              y2="82"
              stroke="#64748b"
              stroke-width="1"
            />
            <text
              x="101"
              y="81"
              font-size="12"
              fill="#334155"
              font-family="sans-serif"
              font-style="italic"
            >
              α
            </text>
          </g>
        </svg>
      </div>

      <p class="text-[10px] text-slate-400">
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
        <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.lowerLimit') }}</label>
        <UTooltip :text="decimalTooltip" class="w-full">
          <input
            v-model.number="node.data.settings!.lower_limit"
            type="number"
            step="any"
            class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
          >
        </UTooltip>
        <p class="text-[10px] text-slate-400">
          {{ t('node.tiltOfComponents.flaggedAbove', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
      </template>

      <template v-else-if="requiresUpperLimit(comparisonMethod)">
        <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.upperLimit') }}</label>
        <UTooltip :text="decimalTooltip" class="w-full">
          <input
            v-model.number="node.data.settings!.upper_limit"
            type="number"
            step="any"
            class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
          >
        </UTooltip>
        <p class="text-[10px] text-slate-400">
          {{ t('node.tiltOfComponents.flaggedBelow', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
      </template>

      <template v-else-if="requiresInterval(comparisonMethod)">
        <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.interval') }}</label>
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
        <p v-if="comparisonMethod === 'inside_interval'" class="text-[10px] text-slate-400">
          {{ t('node.tiltOfComponents.flaggedInside', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
        <p v-else class="text-[10px] text-slate-400">
          {{ t('node.tiltOfComponents.flaggedOutside', { measured: measuredTerm, angle: angleLabel }) }}
        </p>
      </template>

      <template v-else-if="requiresExactValue(comparisonMethod)">
        <label class="text-xs font-semibold uppercase tracking-tight text-slate-600">{{ t('node.tiltOfComponents.exactValue') }}</label>
        <UTooltip :text="decimalTooltip" class="w-full">
          <input
            v-model.number="node.data.settings!.exact_value"
            type="number"
            step="any"
            class="w-full rounded border border-slate-200 px-2 py-1 text-sm text-slate-800"
          >
        </UTooltip>
        <p class="text-[10px] text-slate-400">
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
      <p class="text-[10px] text-slate-400">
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
      <p class="text-[10px] text-slate-400">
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
      <p class="text-[10px] text-slate-400">
        {{ t('node.tiltOfComponents.sagToleranceHelp1') }}<br>
        {{ t('node.tiltOfComponents.sagToleranceHelp2') }}
      </p>
    </div>
  </div>
</template>
