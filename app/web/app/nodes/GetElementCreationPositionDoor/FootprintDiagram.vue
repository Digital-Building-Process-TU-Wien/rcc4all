<script setup lang="ts">
interface Props {
  /** Which selection mode the diagram visualizes. */
  mode: 'center' | 'door_side' | 'room_side'
  /** Which edge of the opening the leaf hinges on (visual only). */
  orientation?: 'left' | 'right'
  /** Whether the points are clickable/hoverable, or an inert illustration. */
  interactive?: boolean
  /** Optional caption shown underneath the diagram. */
  caption?: string
  selectedPointIndex?: number
}

const props = withDefaults(defineProps<Props>(), {
  orientation: 'left',
  interactive: true,
  caption: undefined,
  selectedPointIndex: undefined,
})

const emit = defineEmits<{
  selectPoint: [index: number]
}>()

const { t } = useI18n()

interface Point {
  x: number
  y: number
}

const p1 = { x: 70, y: 130 }
const p2 = { x: 170, y: 130 }
const p3 = { x: 170, y: 200 }
const p4 = { x: 70, y: 200 }
const p5 = { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 }
const p6 = { x: (p3.x + p4.x) / 2, y: (p3.y + p4.y) / 2 }
const p7 = { x: 120, y: 165 }

const points: Record<number, Point> = {
  1: p1,
  2: p2,
  3: p3,
  4: p4,
  5: p5,
  6: p6,
  7: p7,
}

function getPoint(index: number): Point {
  return points[index] ?? p7
}

const doorWidth = p2.x - p1.x

// The leaf hinges on the opening's left edge by default; with orientation
// 'right' it hinges on the right edge instead. The points/wall stay identical.
const hinge = computed(() => (props.orientation === 'right' ? p2 : p1))
const arcStart = computed(() => (props.orientation === 'right' ? p1 : p2))
const arcSweep = computed(() => (props.orientation === 'right' ? 1 : 0))

// Tooltip labels reuse the point description keys of this node.
const tooltipKeys = [
  'p1Corner',
  'p2Corner',
  'p3Corner',
  'p4Corner',
  'p5Midpoint',
  'p6Midpoint',
  'p7Center',
]

function getPointTooltip(index: number): string {
  return t(`node.getElementCreationPositionDoor.${tooltipKeys[index - 1]}`)
}

const hoveredIndex = ref<number | null>(null)

// In center mode the side points belong to the other modes; they are fully
// inert (no click, no hover, no tooltip) and visually de-emphasized.
function isSidePointDisabled(index: number): boolean {
  return props.mode === 'center' && index !== 7
}

function getPointClass(index: number) {
  if (props.selectedPointIndex === index) {
    return 'fill-blue-500 stroke-blue-700 stroke-2'
  }
  if (hoveredIndex.value === index) {
    return 'fill-blue-300 stroke-blue-500 stroke-1'
  }
  if (isSidePointDisabled(index)) {
    return 'fill-slate-300 stroke-slate-400 stroke-1'
  }
  return 'fill-slate-400 stroke-slate-600 stroke-1'
}

function getLabelClass(index: number) {
  if (props.selectedPointIndex === index) {
    return 'fill-blue-700 font-bold'
  }
  if (isSidePointDisabled(index)) {
    return 'fill-slate-400'
  }
  return 'fill-slate-600'
}

// An inert (non-interactive) illustration has no hover/click and de-emphasizes
// the group so it never captures pointer events or shows a cursor.
function getPointGroupClass(index: number): string {
  if (!props.interactive) {
    return 'pointer-events-none'
  }
  return isSidePointDisabled(index) ? 'pointer-events-none' : 'cursor-pointer'
}

function onPointEnter(index: number) {
  if (props.interactive) {
    hoveredIndex.value = index
  }
}

function onPointLeave() {
  if (props.interactive) {
    hoveredIndex.value = null
  }
}

function onPointClick(index: number) {
  if (props.interactive) {
    emit('selectPoint', index)
  }
}

// Room mode needs vertical room for the space zones above and below the wall.
const viewBox = computed(() => (props.mode === 'room_side' ? '0 0 240 300' : '0 0 240 220'))
</script>

<template>
  <div class="mt-2 mb-3 border border-slate-200 rounded bg-slate-50 p-3">
    <svg :viewBox="viewBox" class="w-full h-auto">
      <!-- Raumzonen (nur im Raum-Modus); der Raum ist fix auf der P1/P2/P5-Seite -->
      <template v-if="mode === 'room_side'">
        <rect
          x="25"
          y="28"
          width="190"
          height="92"
          rx="4"
          class="fill-blue-50 stroke-blue-400 stroke-2"
        />
        <text
          x="120"
          y="76"
          text-anchor="middle"
          class="fill-blue-700 font-semibold text-xs"
        >
          {{ t('node.getElementCreationPositionDoor.diagram.space') }}
        </text>

        <rect
          x="25"
          y="210"
          width="190"
          height="80"
          rx="4"
          class="fill-white stroke-slate-300 stroke-1 stroke-dasharray-4"
        />
        <text
          x="120"
          y="254"
          text-anchor="middle"
          class="fill-slate-500 font-semibold text-xs"
        >
          {{ t('node.getElementCreationPositionDoor.diagram.oppositeSpace') }}
        </text>
      </template>

      <!-- Wand -->
      <rect
        x="10"
        y="130"
        width="220"
        height="70"
        class="fill-slate-100 stroke-slate-300 stroke-2"
        rx="2"
      />

      <!-- Türöffnung -->
      <rect
        x="70"
        y="130"
        :width="doorWidth"
        height="70"
        class="fill-white stroke-slate-400 stroke-1 stroke-dasharray-2"
        rx="2"
      />

      <!-- Lokale Placements-Achsen, durch P7 (nur im Türseiten-Modus) -->
      <g v-if="mode === 'door_side'">
        <!-- X-Achse: in Wandraichtung, +X von P7 zu P2 -->
        <line x1="120" y1="165" x2="200" y2="165" class="stroke-slate-400 stroke-2" />
        <polygon points="207,165 200,161 200,169" class="fill-slate-400" />
        <text x="212" y="168" class="fill-slate-500 font-semibold text-[9px]">X</text>
        <!-- Y-Achse: in Öffnungsrichtung zur Blattseite, +Y von P7 nach oben -->
        <line x1="120" y1="165" x2="120" y2="103" class="stroke-slate-400 stroke-2" />
        <polygon points="120,96 116,103 124,103" class="fill-slate-400" />
        <text x="127" y="100" class="fill-slate-500 font-semibold text-[9px]">Y</text>
      </g>

      <!-- Türblatt + Schwenkbogen (im Raum-Modus zugunsten der Zonen weggelassen) -->
      <template v-if="mode !== 'room_side'">
        <line
          :x1="hinge.x"
          :y1="hinge.y"
          :x2="hinge.x"
          :y2="hinge.y - doorWidth"
          class="stroke-slate-400 stroke-2 stroke-dasharray-2"
        />
        <path
          :d="`M ${arcStart.x} ${arcStart.y} A ${doorWidth} ${doorWidth} 0 0 ${arcSweep} ${hinge.x} ${hinge.y - doorWidth}`"
          class="fill-none stroke-slate-400 stroke-2 stroke-dasharray-2"
        />
      </template>

      <!-- Seiten-Labels -->
      <template v-if="mode === 'door_side'">
        <text x="120" y="10" text-anchor="middle" class="fill-slate-500 text-[9px] uppercase">
          {{ t('node.getElementCreationPositionDoor.diagram.leafSide') }}
        </text>
        <text x="120" y="213" text-anchor="middle" class="fill-slate-500 text-[9px] uppercase">
          {{ t('node.getElementCreationPositionDoor.diagram.oppositeSide') }}
        </text>
      </template>
      <template v-else-if="mode === 'center'">
        <text x="120" y="10" text-anchor="middle" class="fill-slate-400 text-[9px] uppercase opacity-60">
          {{ t('node.getElementCreationPositionDoor.diagram.front') }}
        </text>
        <text x="120" y="213" text-anchor="middle" class="fill-slate-400 text-[9px] uppercase opacity-60">
          {{ t('node.getElementCreationPositionDoor.diagram.back') }}
        </text>
      </template>

      <!-- Punkte P1-P7 (klickbar; im Zentrum-Modus sind P1-P6 deaktiviert;
           als reine Illustration ohne Interaktion) -->
      <g
        v-for="index in [1, 2, 3, 4, 5, 6, 7]"
        :key="index"
        :class="getPointGroupClass(index)"
        :role="interactive ? 'button' : undefined"
        :aria-label="interactive ? `P${index}` : undefined"
        :aria-disabled="interactive ? (isSidePointDisabled(index) || undefined) : undefined"
        @mouseenter="onPointEnter(index)"
        @mouseleave="onPointLeave"
        @click="onPointClick(index)"
      >
        <title v-if="interactive">{{ getPointTooltip(index) }}</title>
        <!-- Vergrößerter unsichtbarer Klickbereich -->
        <circle
          :cx="getPoint(index).x"
          :cy="getPoint(index).y"
          r="14"
          class="fill-transparent"
        />
        <circle
          :cx="getPoint(index).x"
          :cy="getPoint(index).y"
          :r="index === 7 ? 10 : 6"
          class="transition-all"
          :class="getPointClass(index)"
        />
        <text
          :x="getPoint(index).x"
          :y="getPoint(index).y - (index === 7 ? 15 : 10)"
          text-anchor="middle"
          class="text-[10px] font-semibold pointer-events-none"
          :class="getLabelClass(index)"
        >
          P{{ index }}
        </text>
      </g>
    </svg>
    <p
      v-if="caption"
      class="mt-2 text-center text-[10px] text-slate-500 uppercase tracking-wide"
    >
      {{ caption }}
    </p>
  </div>
</template>
