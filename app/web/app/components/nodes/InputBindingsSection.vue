<script setup lang="ts">
import type { Node } from '@vue-flow/core'
import type { NodeData } from '~/utils/nodes'
import InputBindingRow from '~/components/nodes/InputBindingRow.vue'
import { useScopedNode } from '~/composables/useScopedNode'
import { getNodeInputs } from '~/schemas'

interface Props {
  nodeId: string
}

const props = defineProps<Props>()
const node = useScopedNode<Node<NodeData>>(props.nodeId)
const { t } = useI18n()

const nodeInputs = computed(() => getNodeInputs(node.value))
</script>

<template>
  <div v-if="nodeInputs.length > 0" class="border-t border-default pt-4 mt-4">
    <h3 class="text-sm font-semibold text-highlighted mb-3">
      {{ t('bindings.title') }}
    </h3>

    <InputBindingRow
      v-for="inputName in nodeInputs"
      :key="inputName"
      :node-id="nodeId"
      :input-name="inputName"
      class="mb-4"
    />
  </div>

  <div v-else class="border-t border-default pt-4 mt-4">
    <p class="text-sm text-muted italic">
      {{ t('bindings.noConfigurableInputs') }}
    </p>
  </div>
</template>
