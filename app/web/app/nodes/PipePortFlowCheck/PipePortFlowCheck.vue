<script setup lang="ts">
import type { FlowDirection, PipePortFlowCheckNode } from './types'
import { useScopedNode } from '~/composables/useScopedNode'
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
        <!-- Rising preview -->
        <svg
          v-if="flowDirection === 'rising'"
          viewBox="0 0 280 150"
          class="mx-auto block h-36 w-full max-w-md"
          preserveAspectRatio="xMidYMid meet"
          role="img"
          :aria-label="t('node.pipePortFlowCheck.rising')"
        >
          <defs>
            <clipPath id="rising-pipe-interior">
              <polygon points="31.63,80.28 203.63,38.28 208.37,57.72 36.37,99.72" />
            </clipPath>
            <linearGradient id="rising-fume-gradient" x1="0" y1="1" x2="1" y2="0">
              <stop offset="0%" stop-color="#cbd5e1" />
              <stop offset="55%" stop-color="#e2e8f0" />
              <stop offset="100%" stop-color="#f8fafc" />
            </linearGradient>
          </defs>

          <!-- Pipe: outline, wall, interior -->
          <line
            x1="34"
            y1="90"
            x2="206"
            y2="48"
            stroke="#94a3b8"
            stroke-width="34"
            stroke-linecap="butt"
          />
          <line
            x1="34"
            y1="90"
            x2="206"
            y2="48"
            stroke="#e2e8f0"
            stroke-width="28"
            stroke-linecap="butt"
          />
          <line
            x1="34"
            y1="90"
            x2="206"
            y2="48"
            stroke="#f8fafc"
            stroke-width="20"
            stroke-linecap="butt"
          />

          <!-- Flanges -->
          <line
            x1="28.8"
            y1="68.6"
            x2="39.2"
            y2="111.4"
            stroke="#64748b"
            stroke-width="6"
            stroke-linecap="round"
          />
          <line
            x1="200.8"
            y1="26.6"
            x2="211.2"
            y2="69.4"
            stroke="#64748b"
            stroke-width="6"
            stroke-linecap="round"
          />

          <!-- Fume filling the top half of the pipe -->
          <g clip-path="url(#rising-pipe-interior)">
            <path
              d="M 24 94 C 46 86 64 88 86 79 C 108 70 128 72 150 63 C 172 54 192 55 214 47 L 214 0 L 24 0 Z"
              fill="url(#rising-fume-gradient)"
            />
            <path
              d="M 24 94 C 46 86 64 88 86 79 C 108 70 128 72 150 63 C 172 54 192 55 214 47"
              fill="none"
              stroke="#94a3b8"
              stroke-width="2.5"
              stroke-linecap="round"
            />
            <path
              d="M 42 81 C 64 75 82 74 104 66 C 126 58 146 57 168 50"
              fill="none"
              stroke="#94a3b8"
              stroke-width="2"
              stroke-linecap="round"
              opacity="0.75"
            />
            <path
              d="M 64 73 C 82 69 100 63 118 58"
              fill="none"
              stroke="#f8fafc"
              stroke-width="2"
              stroke-linecap="round"
              opacity="0.9"
            />
          </g>

          <!-- Large flow arrow inside the pipe -->
          <line
            x1="86"
            y1="77.3"
            x2="146.5"
            y2="62.6"
            stroke="#334155"
            stroke-width="6"
            stroke-linecap="round"
          />
          <polygon
            points="164,58.3 148.4,70.3 144.6,54.8"
            fill="#334155"
          />

          <!-- Fume plume rising quickly above the outlet -->
          <path
            d="M 200 44 C 201 34 205 27 210 22 C 206 16 211 9 219 10 C 224 4 235 4 241 9 C 249 8 255 14 254 22 C 259 27 258 35 252 39 C 250 45 243 48 237 45 C 232 49 224 48 220 43 C 216 47 210 48 206 47 Z"
            fill="url(#rising-fume-gradient)"
            stroke="#94a3b8"
            stroke-width="2.5"
            stroke-linejoin="round"
          />
          <path
            d="M 207 38 C 209 30 214 23 220 18"
            fill="none"
            stroke="#94a3b8"
            stroke-width="2"
            stroke-linecap="round"
          />
          <path
            d="M 224 41 C 228 35 234 31 241 29"
            fill="none"
            stroke="#94a3b8"
            stroke-width="2"
            stroke-linecap="round"
          />
        </svg>

        <!-- Falling preview -->
        <svg
          v-else
          viewBox="0 0 280 150"
          class="mx-auto block h-36 w-full max-w-md"
          preserveAspectRatio="xMidYMid meet"
          role="img"
          :aria-label="t('node.pipePortFlowCheck.falling')"
        >
          <defs>
            <clipPath id="falling-pipe-interior">
              <polygon points="36.37,42.28 208.37,84.28 203.63,103.72 31.63,61.72" />
            </clipPath>
            <linearGradient id="falling-water-gradient" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#7dd3fc" />
              <stop offset="100%" stop-color="#0284c7" />
            </linearGradient>
          </defs>

          <!-- Pipe: outline, wall, interior -->
          <line
            x1="34"
            y1="52"
            x2="206"
            y2="94"
            stroke="#94a3b8"
            stroke-width="34"
            stroke-linecap="butt"
          />
          <line
            x1="34"
            y1="52"
            x2="206"
            y2="94"
            stroke="#e2e8f0"
            stroke-width="28"
            stroke-linecap="butt"
          />
          <line
            x1="34"
            y1="52"
            x2="206"
            y2="94"
            stroke="#f8fafc"
            stroke-width="20"
            stroke-linecap="butt"
          />

          <!-- Flanges -->
          <line
            x1="39.2"
            y1="30.6"
            x2="28.8"
            y2="73.4"
            stroke="#64748b"
            stroke-width="6"
            stroke-linecap="round"
          />
          <line
            x1="211.2"
            y1="72.6"
            x2="200.8"
            y2="115.4"
            stroke="#64748b"
            stroke-width="6"
            stroke-linecap="round"
          />

          <!-- Water filling the bottom half of the pipe -->
          <g clip-path="url(#falling-pipe-interior)">
            <path
              d="M 20 49 C 44 58 64 57 86 65 C 108 73 130 70 152 78 C 174 86 194 86 218 95 L 218 150 L 20 150 Z"
              fill="url(#falling-water-gradient)"
            />
            <path
              d="M 20 49 C 44 58 64 57 86 65 C 108 73 130 70 152 78 C 174 86 194 86 218 95"
              fill="none"
              stroke="#bae6fd"
              stroke-width="2.5"
              stroke-linecap="round"
            />
            <circle cx="64" cy="66" r="2" fill="#e0f2fe" opacity="0.95" />
            <circle cx="96" cy="72" r="2.5" fill="#e0f2fe" opacity="0.95" />
            <circle cx="128" cy="79" r="2" fill="#e0f2fe" opacity="0.95" />
            <circle cx="160" cy="87" r="2.5" fill="#e0f2fe" opacity="0.95" />
            <circle cx="186" cy="93" r="2" fill="#e0f2fe" opacity="0.95" />
          </g>

          <!-- Large flow arrow inside the pipe -->
          <line
            x1="86"
            y1="64.7"
            x2="146.5"
            y2="79.5"
            stroke="#075985"
            stroke-width="6"
            stroke-linecap="round"
          />
          <polygon
            points="164,83.7 144.6,87.2 148.4,71.7"
            fill="#075985"
          />

          <!-- Big water drop -->
          <path
            d="M 209 102 C 223 122 223 142 209 142 C 195 142 195 122 209 102 Z"
            fill="url(#falling-water-gradient)"
          />
          <path
            d="M 206 116 C 204 123 205 130 208 136"
            fill="none"
            stroke="#e0f2fe"
            stroke-width="2.5"
            stroke-linecap="round"
            opacity="0.9"
          />
        </svg>
      </div>

      <p class="text-xs text-slate-500">
        {{ t(flowDirection === 'rising'
          ? 'node.pipePortFlowCheck.flowDirectionHelpRising'
          : 'node.pipePortFlowCheck.flowDirectionHelpFalling') }}
      </p>
    </div>
  </div>
</template>
