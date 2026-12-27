<script setup lang="ts">
import type { LimitUnit } from './types'

interface Props {
  modelValue?: LimitUnit
  disabledPercent?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  modelValue: 'deg',
  disabledPercent: false,
})

const emit = defineEmits<{
  'update:modelValue': [value: LimitUnit]
}>()

const { t } = useI18n()

const tooltipText = computed(() =>
  props.disabledPercent
    ? t('node.tiltOfComponents.limitUnitVerticalError')
    : t('node.tiltOfComponents.limitUnitHelp'),
)

function select(unit: LimitUnit) {
  if (unit === props.modelValue)
    return
  if (unit === 'slope_percent' && props.disabledPercent)
    return
  emit('update:modelValue', unit)
}
</script>

<template>
  <UTooltip :text="tooltipText">
    <div
      role="radiogroup"
      :aria-label="t('node.tiltOfComponents.limitUnit')"
      class="flex shrink-0 items-center gap-0.5 rounded-md border border-slate-200 bg-slate-50 p-0.5"
    >
      <button
        type="button"
        role="radio"
        :aria-checked="modelValue === 'deg'"
        :aria-label="t('node.tiltOfComponents.limitUnitDegrees')"
        class="rounded px-2 py-0.5 text-xs leading-tight transition-colors"
        :class="modelValue === 'deg'
          ? 'bg-white font-semibold text-slate-900 shadow-sm'
          : 'text-slate-500 hover:text-slate-700'"
        @click="select('deg')"
      >
        °
      </button>
      <button
        type="button"
        role="radio"
        :aria-checked="modelValue === 'slope_percent'"
        :aria-label="t('node.tiltOfComponents.limitUnitPercentSlope')"
        :disabled="disabledPercent"
        class="rounded px-2 py-0.5 text-xs leading-tight transition-colors disabled:cursor-not-allowed disabled:opacity-40"
        :class="modelValue === 'slope_percent'
          ? 'bg-white font-semibold text-slate-900 shadow-sm'
          : 'text-slate-500 hover:text-slate-700'"
        @click="select('slope_percent')"
      >
        %
      </button>
    </div>
  </UTooltip>
</template>
