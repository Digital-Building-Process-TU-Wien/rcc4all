<script setup lang="ts">
const emit = defineEmits<{
  openTemplates: []
}>()

const { t } = useI18n()
</script>

<template>
  <div class="pointer-events-none absolute inset-x-0 top-6 z-20 flex justify-center px-4">
    <div class="pointer-events-auto max-w-md rounded-xl border border-dashed border-default bg-default/90 px-4 py-3 text-center shadow-sm backdrop-blur">
      <p class="text-sm font-medium text-highlighted">
        {{ t('editor.emptyCanvas') }}
      </p>
      <p class="mt-1 text-xs text-muted">
        {{ t('editor.emptyCanvasHint') }}
      </p>
      <UButton
        class="mt-3"
        size="xs"
        color="primary"
        variant="soft"
        icon="i-lucide-layout-template"
        :label="t('editor.emptyCanvasStartTemplate')"
        @click="emit('openTemplates')"
      />
    </div>
  </div>
</template>
