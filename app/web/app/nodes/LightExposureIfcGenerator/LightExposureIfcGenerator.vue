<script setup lang="ts">
import type { SchemaNodeType } from '~/schemas'
import { useScopedNode } from '~/composables/useScopedNode'

type LightExposureIfcGeneratorNode = SchemaNodeType<'light_exposure_ifc_generator'>

interface Props {
  node: LightExposureIfcGeneratorNode
}

const props = defineProps<Props>()

const node = useScopedNode<LightExposureIfcGeneratorNode>(props.node.id)
const { t } = useI18n()

if (!node.value.data.settings) {
  node.value.data.settings = {
    output_filename: 'light_exposure_model.ifc',
  }
}

const result = computed(() => node.value.data.result)
const elementCount = computed(() => result.value?.element_count)
const groupCount = computed(() => result.value?.group_count)
const storeyCount = computed(() => result.value?.storey_count)
const errorCount = computed(
  () => result.value?.elements?.filter(element => element.error).length ?? 0,
)
</script>

<template>
  <div class="flex flex-col gap-3">
    <div class="px-2">
      <div class="text-sm font-bold text-slate-800 uppercase tracking-wide">
        {{ t('node.lightExposureIfcGenerator.title') }}
      </div>
      <p class="mt-1 text-xs text-slate-500">
        {{ t('node.lightExposureIfcGenerator.description') }}
      </p>
    </div>

    <div class="px-2 flex flex-col gap-1">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
        {{ t('node.lightExposureIfcGenerator.outputFilename') }}
      </label>
      <input
        v-model="node.data.settings!.output_filename"
        :placeholder="t('node.lightExposureIfcGenerator.outputFilenamePlaceholder')"
        class="bg-white border border-slate-200 rounded px-2 py-1 text-xs focus:ring-1 focus:ring-blue-500 outline-none text-slate-800 transition-all shadow-sm"
      >
    </div>

    <div class="px-2 pb-2 flex flex-col gap-1 border-t border-slate-200 pt-3">
      <label class="text-[10px] text-slate-500 font-semibold uppercase tracking-tight">
        {{ t('node.lightExposureIfcGenerator.resultOutput') }}
      </label>
      <div v-if="elementCount === undefined" class="text-xs text-slate-400">
        {{ t('node.lightExposureIfcGenerator.noOutputYet') }}
      </div>
      <div v-else class="flex flex-col gap-1">
        <div class="rounded-full bg-green-50 px-2 py-1 text-xs font-medium text-green-700 w-fit">
          {{ t('node.lightExposureIfcGenerator.elementCount', { count: elementCount }) }}
        </div>
        <div class="text-xs text-slate-500">
          {{ t('node.lightExposureIfcGenerator.groupCount', { count: groupCount ?? 0 }) }}
        </div>
        <div class="text-xs text-slate-500">
          {{ t('node.lightExposureIfcGenerator.storeyCount', { count: storeyCount ?? 0 }) }}
        </div>
        <div v-if="errorCount" class="text-xs text-amber-700">
          {{ t('node.lightExposureIfcGenerator.errorCount', { count: errorCount }) }}
        </div>
        <div class="text-xs text-slate-400 break-all">
          {{ result?.output_path }}
        </div>
      </div>
    </div>
  </div>
</template>
