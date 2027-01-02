<script setup lang="ts">
const props = withDefaults(defineProps<{
  modelValue: File | null
  label: string
  hint?: string
  accept?: string
  disabled?: boolean
}>(), {
  hint: '',
  accept: '',
  disabled: false,
})

const emit = defineEmits<{
  'update:modelValue': [file: File | null]
}>()

const { t } = useI18n()
const inputRef = ref<HTMLInputElement | null>(null)
const isDragging = ref(false)

function openPicker() {
  if (props.disabled)
    return
  inputRef.value?.click()
}

function selectFile(file: File | null) {
  emit('update:modelValue', file)
}

function handleInputChange(event: Event) {
  const input = event.target as HTMLInputElement
  selectFile(input.files?.[0] ?? null)
  input.value = ''
}

function handleDrop(event: DragEvent) {
  isDragging.value = false
  if (props.disabled)
    return
  selectFile(event.dataTransfer?.files?.[0] ?? null)
}

function clearSelection() {
  selectFile(null)
}
</script>

<template>
  <div class="space-y-2">
    <input
      ref="inputRef"
      type="file"
      class="hidden"
      :accept="accept || undefined"
      :disabled="disabled"
      @change="handleInputChange"
    >
    <div
      class="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed px-4 py-5 text-center transition-colors"
      :class="isDragging ? 'border-primary bg-primary/10' : 'border-default bg-elevated/40'"
      @dragover.prevent="isDragging = true"
      @dragleave="isDragging = false"
      @drop.prevent="handleDrop"
    >
      <UIcon name="i-lucide-cloud-upload" class="size-6 text-muted" />
      <p v-if="hint" class="text-xs text-muted">
        {{ hint }}
      </p>
      <UButton
        color="neutral"
        variant="outline"
        icon="i-lucide-folder-open"
        :label="label"
        :disabled="disabled"
        @click="openPicker"
      />
    </div>

    <div
      v-if="modelValue"
      class="flex items-center gap-2 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2"
    >
      <UIcon name="i-lucide-file-check" class="size-4 shrink-0 text-primary" />
      <span class="min-w-0 flex-1 truncate text-sm text-highlighted">
        {{ modelValue.name }}
      </span>
      <span class="shrink-0 text-xs text-muted">
        {{ formatCmsBytes(modelValue.size) }}
      </span>
      <UButton
        color="neutral"
        variant="ghost"
        size="xs"
        icon="i-lucide-x"
        :aria-label="t('projects.clearFile')"
        :title="t('projects.clearFile')"
        :disabled="disabled"
        @click="clearSelection"
      />
    </div>
  </div>
</template>
