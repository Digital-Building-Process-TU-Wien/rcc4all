<script setup lang="ts">
import type { CmsGroupDto } from '../../shared/types/cms'
import { getCmsErrorMessage } from '../adapters/http-cms-adapter'

interface Props {
  open: boolean
  mode: 'create-root' | 'create-subgroup' | 'rename'
  targetGroup?: CmsGroupDto | null
}

const props = withDefaults(defineProps<Props>(), {
  targetGroup: null,
})

const emit = defineEmits<{
  'update:open': [value: boolean]
  'saved': [group: CmsGroupDto]
}>()

const cms = useCms()
const { t } = useI18n()
const toast = useToast()

const title = ref('')
const submitting = ref(false)
const errorMessage = ref('')

const isOpen = computed({
  get: () => props.open,
  set: (value: boolean) => emit('update:open', value),
})

const modalTitle = computed(() => {
  if (props.mode === 'rename')
    return t('groups.renameModalTitle')
  if (props.mode === 'create-subgroup')
    return t('groups.createSubgroupTitle')
  return t('groups.createRootTitle')
})

const modalDescription = computed(() => {
  if (props.mode === 'rename')
    return t('groups.renameModalDescription', { name: props.targetGroup?.title ?? '' })
  if (props.mode === 'create-subgroup')
    return t('groups.createSubgroupDescription', { parent: props.targetGroup?.title ?? '' })
  return t('groups.createRootDescription')
})

watch(
  () => [props.open, props.mode, props.targetGroup?.id],
  () => {
    if (!props.open)
      return
    title.value = props.mode === 'rename' ? (props.targetGroup?.title ?? '') : ''
    errorMessage.value = ''
  },
  { immediate: true },
)

async function submit() {
  const trimmed = title.value.trim()
  if (!trimmed) {
    errorMessage.value = t('groups.nameRequired')
    return
  }

  submitting.value = true
  errorMessage.value = ''
  try {
    let saved: CmsGroupDto
    if (props.mode === 'rename' && props.targetGroup) {
      saved = await cms.updateGroup(props.targetGroup.id, { title: trimmed })
      toast.add({ title: t('groups.renamedToast'), description: saved.title, color: 'success' })
    }
    else if (props.mode === 'create-subgroup' && props.targetGroup) {
      saved = await cms.createGroup({ title: trimmed, parentId: props.targetGroup.id })
      toast.add({ title: t('groups.createdToast'), description: saved.title, color: 'success' })
    }
    else {
      saved = await cms.createGroup({ title: trimmed, parentId: null })
      toast.add({ title: t('groups.createdToast'), description: saved.title, color: 'success' })
    }

    isOpen.value = false
    emit('saved', saved)
  }
  catch (cause) {
    errorMessage.value = getCmsErrorMessage(cause, t('groups.saveFailed'))
  }
  finally {
    submitting.value = false
  }
}
</script>

<template>
  <UModal
    v-model:open="isOpen"
    :title="modalTitle"
    :description="modalDescription"
  >
    <template #body>
      <form class="space-y-4" @submit.prevent="submit">
        <UFormField :label="t('groups.groupNameLabel')" name="group-title">
          <UInput
            v-model="title"
            :placeholder="t('groups.groupNamePlaceholder')"
            autofocus
            class="w-full"
          />
        </UFormField>

        <UAlert v-if="errorMessage" color="error" variant="subtle" :title="errorMessage" />
      </form>
    </template>
    <template #footer="{ close }">
      <UButton
        color="neutral"
        variant="outline"
        :label="t('groups.cancel')"
        @click="close"
      />
      <UButton
        color="primary"
        :label="mode === 'rename' ? t('groups.save') : t('groups.create')"
        :loading="submitting"
        :disabled="!title.trim()"
        @click="submit"
      />
    </template>
  </UModal>
</template>
