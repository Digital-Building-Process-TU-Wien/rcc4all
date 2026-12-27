<script setup lang="ts">
import type { NodeSocketProps } from '~/composables/useNodeSockets'
import { Handle } from '@vue-flow/core'

const props = withDefaults(defineProps<NodeSocketProps>(), {
  connectable: true,
  warning: false,
})
</script>

<template>
  <Handle
    :id="props.id"
    :type="props.type"
    :position="props.position"
    :connectable="props.connectable"
    :title="props.title"
    class="node-socket border-2! border-white! shadow-sm"
    :class="[
      props.warning
        ? 'bg-amber-500!'
        : props.type === 'target'
          ? 'bg-blue-600!'
          : 'bg-green-600!',
      $slots.default
        ? 'inline-flex! items-center! justify-center! w-auto! h-5! px-1.5!'
        : 'w-5! h-5!',
    ]"
    @click.stop
  >
    <slot />
  </Handle>
</template>

<style scoped>
.node-socket {
  border-radius: 6px;
}

.node-socket::before {
  content: '';
  position: absolute;
  inset: -6px;
  border-radius: 8px;
}

.node-socket.vue-flow__handle-left {
  left: -6px;
  transform: translate(-100%, -50%);
}

.node-socket.vue-flow__handle-right {
  right: -6px;
  transform: translate(100%, -50%);
}
</style>
