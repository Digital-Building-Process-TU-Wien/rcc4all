<script setup lang="ts">
import type { AvailableNode } from '~/utils/nodes'

interface Props {
  node: AvailableNode
  draggable?: boolean
}

withDefaults(defineProps<Props>(), {
  draggable: false,
})

const emit = defineEmits<{
  dragStart: [event: DragEvent, node: AvailableNode]
  dragEnd: []
  add: [node: AvailableNode]
}>()
</script>

<template>
  <div
    class="group flex items-start gap-2 rounded-md border border-transparent bg-transparent px-2 py-1.5 text-sm text-default transition-colors hover:border-default hover:bg-elevated/60"
    :class="draggable ? 'cursor-grab active:cursor-grabbing' : ''"
    :draggable="draggable"
    :title="node.description ? `${node.label}: ${node.description}` : node.label"
    @dragstart="(e: DragEvent) => emit('dragStart', e, node)"
    @dragend="emit('dragEnd')"
  >
    <UIcon name="i-lucide-box" class="mt-0.5 size-4 shrink-0 text-muted" />
    <button
      type="button"
      class="min-w-0 flex-1 text-left"
      @click="emit('add', node)"
    >
      <span class="block truncate font-medium text-highlighted">{{ node.label }}</span>
      <span v-if="node.description" class="mt-0.5 line-clamp-2 block text-xs leading-snug text-muted">
        {{ node.description }}
      </span>
    </button>
    <UButton
      color="neutral"
      variant="ghost"
      size="xs"
      icon="i-lucide-plus"
      :aria-label="node.label"
      :title="node.label"
      class="shrink-0 opacity-60 group-hover:opacity-100"
      @click="emit('add', node)"
    />
  </div>
</template>
