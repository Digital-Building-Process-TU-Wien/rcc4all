<script setup lang="ts">
import type { SchemaNodeType } from '~/schemas'

type CollisionMode = NonNullable<SchemaNodeType<'collision'>['data']['settings']['mode']>

interface Props {
  mode?: CollisionMode
}

const props = defineProps<Props>()

const { t } = useI18n()

const mode = computed<CollisionMode>(() => props.mode ?? 'boolean')

const ARIA_KEYS: Record<CollisionMode, string> = {
  boolean: 'node.collision.diagramBooleanAria',
  intersection_mesh: 'node.collision.diagramIntersectionMeshAria',
  difference_a_mesh: 'node.collision.diagramDifferenceAMeshAria',
  difference_b_mesh: 'node.collision.diagramDifferenceBMeshAria',
  non_overlapping_mesh: 'node.collision.diagramNonOverlappingMeshAria',
  union_mesh: 'node.collision.diagramUnionMeshAria',
}

const CAPTION_KEYS: Record<CollisionMode, string> = {
  boolean: 'node.collision.diagramBooleanCaption',
  intersection_mesh: 'node.collision.diagramIntersectionMeshCaption',
  difference_a_mesh: 'node.collision.diagramDifferenceAMeshCaption',
  difference_b_mesh: 'node.collision.diagramDifferenceBMeshCaption',
  non_overlapping_mesh: 'node.collision.diagramNonOverlappingMeshCaption',
  union_mesh: 'node.collision.diagramUnionMeshCaption',
}

// Rear, bottom, and left edges that are hidden from the front-top-right view.
// Each straight edge is its own subpath so the dash pattern restarts at every corner.
// The A-only solid, the union's left/bottom edge, and cuboid A all share the same hidden corner.
const HIDDEN_EDGES_A = 'M72 70 L72 130 M72 130 L160 130 M72 130 L52 142'
const HIDDEN_EDGES_B = 'M116 42 L116 102 M116 102 L204 102 M116 102 L96 114'
const HIDDEN_EDGES_OVERLAP = 'M116 70 L116 102 M116 102 L160 102 M116 102 L96 114'
const HIDDEN_EDGES_B_ONLY = 'M116 42 L116 70 M116 70 L160 70 M160 70 L160 102 M160 102 L204 102 M116 70 L96 82 M160 70 L140 82 M160 102 L140 114'
const HIDDEN_EDGES_UNION_LEFT = 'M116 42 L116 70 M160 102 L204 102'

// Parts of a result outline occluded by another result face in the two-result modes.
const HIDDEN_EDGES_NON_OVERLAP_OCCLUDED = 'M96 70 L116 70 M116 70 L116 82 M140 102 L160 102 M160 102 L160 114'
const HIDDEN_EDGES_UNION_OCCLUDED = 'M96 70 L116 70 M116 70 L96 82 M140 114 L160 102 M160 102 L160 114'
const HIDDEN_EDGES_NON_OVERLAP = `${HIDDEN_EDGES_A} ${HIDDEN_EDGES_B_ONLY} ${HIDDEN_EDGES_NON_OVERLAP_OCCLUDED}`
const HIDDEN_EDGES_UNION = `${HIDDEN_EDGES_A} ${HIDDEN_EDGES_UNION_LEFT} ${HIDDEN_EDGES_UNION_OCCLUDED}`

// In Boolean and Intersection modes these parts of A's visible outline sit behind B
// and are therefore hidden rather than solid.
const SCENE_HIDDEN_EDGES_A = 'M96 70 L116 70 M160 102 L160 114'
const HIDDEN_EDGES_A_OCCLUDED = `${HIDDEN_EDGES_A} ${SCENE_HIDDEN_EDGES_A}`
</script>

<template>
  <div class="flex flex-col gap-1 rounded-lg border border-slate-200 bg-slate-50 p-2">
    <svg
      viewBox="0 0 300 160"
      class="h-auto w-full"
      role="img"
      :aria-label="t(ARIA_KEYS[mode])"
    >
      <g v-if="mode === 'boolean' || mode === 'intersection_mesh'">
        <g opacity="0.2">
          <path d="M140 142 L160 130 L160 70 L140 82 Z" fill="#1d4ed8" stroke="#1d4ed8" stroke-width="0.5" />
          <path d="M52 82 L140 82 L160 70 L72 70 Z" fill="#93c5fd" stroke="#93c5fd" stroke-width="0.5" />
          <path d="M52 142 L140 142 L140 82 L52 82 Z" fill="#3b82f6" stroke="#3b82f6" stroke-width="0.5" />
        </g>
        <path
          d="M52 142 L140 142 L140 82 L52 82 Z M52 82 L72 70 L96 70 M140 142 L160 130 L160 114"
          fill="none"
          stroke="#60a5fa"
          stroke-width="1.25"
          stroke-linejoin="round"
        />
        <g opacity="0.2">
          <path d="M184 114 L204 102 L204 42 L184 54 Z" fill="#b45309" stroke="#b45309" stroke-width="0.5" />
          <path d="M96 54 L184 54 L204 42 L116 42 Z" fill="#fcd34d" stroke="#fcd34d" stroke-width="0.5" />
          <path d="M96 114 L184 114 L184 54 L96 54 Z" fill="#f59e0b" stroke="#f59e0b" stroke-width="0.5" />
        </g>
        <path
          d="M96 114 L184 114 L184 54 L96 54 Z M96 54 L184 54 L204 42 L116 42 Z M184 114 L204 102 L204 42 L184 54 Z"
          fill="none"
          stroke="#fbbf24"
          stroke-width="1.25"
          stroke-linejoin="round"
        />
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_A_OCCLUDED"
            stroke="#60a5fa"
            stroke-width="1.15"
            stroke-opacity="0.9"
          />
          <path
            :d="HIDDEN_EDGES_B"
            stroke="#fbbf24"
            stroke-width="1.15"
            stroke-opacity="0.95"
          />
        </g>
        <path d="M140 114 L160 102 L160 70 L140 82 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path d="M96 82 L140 82 L160 70 L116 70 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path d="M96 114 L140 114 L140 82 L96 82 Z" fill="#8b5cf6" stroke="#8b5cf6" stroke-width="0.5" />
        <path
          d="M96 114 L140 114 L140 82 L96 82 Z M96 82 L140 82 L160 70 L116 70 Z M140 114 L160 102 L160 70 L140 82 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_OVERLAP"
            stroke="#334155"
            stroke-width="1.25"
          />
        </g>
      </g>

      <g v-else-if="mode === 'difference_a_mesh'">
        <g opacity="0.2">
          <path d="M184 114 L204 102 L204 42 L184 54 Z" fill="#b45309" stroke="#b45309" stroke-width="0.5" />
          <path d="M96 54 L184 54 L204 42 L116 42 Z" fill="#fcd34d" stroke="#fcd34d" stroke-width="0.5" />
          <path d="M96 114 L184 114 L184 54 L96 54 Z" fill="#f59e0b" stroke="#f59e0b" stroke-width="0.5" />
        </g>
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_B"
            stroke="#fbbf24"
            stroke-width="1.15"
            stroke-opacity="0.95"
          />
        </g>
        <path d="M140 142 L160 130 L160 102 L140 114 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path d="M96 114 L116 102 L116 70 L96 82 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path d="M96 114 L140 114 L160 102 L116 102 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path d="M52 82 L96 82 L116 70 L72 70 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path
          d="M52 142 L140 142 L140 114 L96 114 L96 82 L52 82 Z"
          fill="#8b5cf6"
          stroke="#8b5cf6"
          stroke-width="0.5"
        />
        <path
          d="M96 114 L184 114 L184 54 L96 54 Z M96 54 L184 54 L204 42 L116 42 Z M184 114 L204 102 L204 42 L184 54 Z"
          fill="none"
          stroke="#fbbf24"
          stroke-width="1.25"
          stroke-linejoin="round"
        />
        <path
          d="M52 142 L140 142 L140 114 L96 114 L96 82 L52 82 Z M140 142 L160 130 L160 102 L140 114 Z M96 114 L116 102 L116 70 L96 82 Z M96 114 L140 114 L160 102 L116 102 Z M52 82 L96 82 L116 70 L72 70 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_A"
            stroke="#334155"
            stroke-width="1.25"
          />
        </g>
      </g>

      <g v-else-if="mode === 'difference_b_mesh'">
        <g opacity="0.2">
          <path d="M140 142 L160 130 L160 70 L140 82 Z" fill="#1d4ed8" stroke="#1d4ed8" stroke-width="0.5" />
          <path d="M52 82 L140 82 L160 70 L72 70 Z" fill="#93c5fd" stroke="#93c5fd" stroke-width="0.5" />
          <path d="M52 142 L140 142 L140 82 L52 82 Z" fill="#3b82f6" stroke="#3b82f6" stroke-width="0.5" />
        </g>
        <path
          d="M52 142 L140 142 L140 82 L52 82 Z M52 82 L140 82 L160 70 L72 70 Z M140 142 L160 130 L160 70 L140 82 Z"
          fill="none"
          stroke="#60a5fa"
          stroke-width="1.25"
          stroke-linejoin="round"
        />
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_A"
            stroke="#60a5fa"
            stroke-width="1.15"
            stroke-opacity="0.9"
          />
        </g>
        <path d="M184 114 L204 102 L204 42 L184 54 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path d="M96 54 L184 54 L204 42 L116 42 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path
          d="M96 82 L96 54 L184 54 L184 114 L140 114 L140 82 Z"
          fill="#8b5cf6"
          stroke="#8b5cf6"
          stroke-width="0.5"
        />
        <path
          d="M96 82 L96 54 L184 54 L184 114 L140 114 L140 82 Z M184 114 L204 102 L204 42 L184 54 Z M96 54 L184 54 L204 42 L116 42 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_B_ONLY"
            stroke="#334155"
            stroke-width="1.25"
          />
        </g>
      </g>

      <g v-else-if="mode === 'non_overlapping_mesh'">
        <path
          d="M96 114 L140 114 L140 82 L96 82 Z M96 82 L140 82 L160 70 L116 70 Z M140 114 L160 102 L160 70 L140 82 Z"
          fill="none"
          stroke="#a78bfa"
          stroke-width="1.25"
          stroke-dasharray="4 3"
          stroke-linejoin="round"
        />
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_OVERLAP"
            stroke="#a78bfa"
            stroke-width="1.15"
            stroke-opacity="0.95"
          />
        </g>
        <path d="M140 142 L160 130 L160 102 L140 114 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path d="M96 114 L116 102 L116 70 L96 82 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path d="M96 114 L140 114 L160 102 L116 102 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path d="M52 82 L96 82 L116 70 L72 70 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path
          d="M52 142 L140 142 L140 114 L96 114 L96 82 L52 82 Z"
          fill="#8b5cf6"
          stroke="#8b5cf6"
          stroke-width="0.5"
        />
        <path
          d="M52 142 L140 142 L140 114 L96 114 L96 82 L52 82 Z M140 142 L160 130 L160 102 L140 114 Z M96 114 L116 102 L116 70 L96 82 Z M96 114 L140 114 L160 102 L116 102 Z M52 82 L96 82 L116 70 L72 70 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <path d="M184 114 L204 102 L204 42 L184 54 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path d="M96 54 L184 54 L204 42 L116 42 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path
          d="M96 82 L96 54 L184 54 L184 114 L140 114 L140 82 Z"
          fill="#8b5cf6"
          stroke="#8b5cf6"
          stroke-width="0.5"
        />
        <path
          d="M96 82 L96 54 L184 54 L184 114 L140 114 L140 82 Z M184 114 L204 102 L204 42 L184 54 Z M96 54 L184 54 L204 42 L116 42 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_NON_OVERLAP"
            stroke="#334155"
            stroke-width="1.25"
          />
        </g>
      </g>

      <g v-else-if="mode === 'union_mesh'">
        <path d="M52 82 L96 82 L116 70 L72 70 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path
          d="M52 82 L96 82 L116 70 L72 70 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <path d="M96 54 L184 54 L204 42 L116 42 Z" fill="#c4b5fd" stroke="#c4b5fd" stroke-width="0.5" />
        <path
          d="M96 54 L184 54 L204 42 L116 42 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <path d="M140 142 L160 130 L160 102 L140 114 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path
          d="M140 142 L160 130 L160 102 L140 114 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <path d="M184 114 L204 102 L204 42 L184 54 Z" fill="#6d28d9" stroke="#6d28d9" stroke-width="0.5" />
        <path
          d="M184 114 L204 102 L204 42 L184 54 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <path
          d="M52 142 L140 142 L140 114 L184 114 L184 54 L96 54 L96 82 L52 82 Z"
          fill="#8b5cf6"
          stroke="#8b5cf6"
          stroke-width="0.5"
        />
        <path
          d="M52 142 L140 142 L140 114 L184 114 L184 54 L96 54 L96 82 L52 82 Z"
          fill="none"
          stroke="#334155"
          stroke-width="1.5"
          stroke-linejoin="round"
        />
        <g
          fill="none"
          stroke-linecap="round"
          stroke-dasharray="4 3"
          aria-hidden="true"
        >
          <path
            :d="HIDDEN_EDGES_UNION"
            stroke="#334155"
            stroke-width="1.25"
          />
        </g>
      </g>

      <text
        x="32"
        y="128"
        font-size="12"
        font-weight="600"
        fill="#64748b"
        font-family="sans-serif"
        text-anchor="middle"
      >
        A
      </text>
      <text
        x="226"
        y="88"
        font-size="12"
        font-weight="600"
        fill="#64748b"
        font-family="sans-serif"
        text-anchor="middle"
      >
        B
      </text>
    </svg>

    <div class="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] leading-tight text-slate-500">
      <span class="inline-flex items-center gap-1">
        <span class="h-2.5 w-2.5 rounded-sm border border-blue-400 bg-blue-500/25" aria-hidden="true" />
        {{ t('node.collision.diagramLegendA') }}
      </span>
      <span class="inline-flex items-center gap-1">
        <span class="h-2.5 w-2.5 rounded-sm bg-violet-500" aria-hidden="true" />
        {{ t('node.collision.diagramLegendResult') }}
      </span>
      <span class="inline-flex items-center gap-1">
        <span class="h-2.5 w-2.5 rounded-sm border border-amber-400 bg-amber-500/25" aria-hidden="true" />
        {{ t('node.collision.diagramLegendB') }}
      </span>
      <span class="inline-flex items-center gap-1">
        <span class="h-2.5 w-3.5 rounded-sm border border-dashed border-violet-400" aria-hidden="true" />
        {{ t('node.collision.diagramLegendNotInResult') }}
      </span>
    </div>

    <p class="text-xs text-slate-500">
      {{ t(CAPTION_KEYS[mode]) }}
    </p>
  </div>
</template>
