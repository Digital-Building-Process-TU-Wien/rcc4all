<script setup lang="ts">
import type { CmsGroupDto } from '../../shared/types/cms'
import {
  buildGroupMaps,
  buildGroupPath,
  collectDescendantIds,
  computeSubtreeHeight,
  MAX_GROUP_DEPTH,
} from '../../shared/utils/group-tree'

interface Props {
  open: boolean
  group: CmsGroupDto | null
  allGroups: CmsGroupDto[]
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  'deleted': [deletedGroupId: number, fallbackGroupId: number | null]
}>()

const cms = useCms()
const { t } = useI18n()
const toast = useToast()

const selectedTargetId = ref<number | undefined>(undefined)
const deleting = ref(false)
const errorMessage = ref('')

const isOpen = computed({
  get: () => props.open,
  set: (value: boolean) => emit('update:open', value),
})

const hasContents = computed(() =>
  Boolean(props.group && (props.group.subgroupCount > 0 || props.group.projectCount > 0)),
)

const groupMaps = computed(() => buildGroupMaps(props.allGroups))

const reassignTargets = computed(() => {
  const source = props.group
  if (!source)
    return []

  const { byId, childrenByParentId } = groupMaps.value
  const descendants = collectDescendantIds(childrenByParentId, source.id)
  const directChildren = childrenByParentId.get(source.id) ?? []
  const maxChildHeight = directChildren.length > 0
    ? Math.max(...directChildren.map(child => computeSubtreeHeight(childrenByParentId, child.id)))
    : 0

  return props.allGroups
    .filter((candidate) => {
      if (!candidate.canManage)
        return false
      if (candidate.id === source.id)
        return false
      if (source.subgroupCount > 0 && descendants.has(candidate.id))
        return false
      if (maxChildHeight > 0 && candidate.depth + maxChildHeight > MAX_GROUP_DEPTH)
        return false
      return true
    })
    .map(candidate => ({
      value: candidate.id,
      label: buildGroupPath(byId, candidate.id),
    }))
    .sort((left, right) => left.label.localeCompare(right.label))
})

watch(
  () => [props.open, props.group?.id],
  () => {
    if (!props.open)
      return
    errorMessage.value = ''
    selectedTargetId.value = props.group?.parentId && reassignTargets.value.some(t => t.value === props.group?.parentId)
      ? props.group.parentId
      : reassignTargets.value[0]?.value
  },
  { immediate: true },
)

async function confirmDelete() {
  if (!props.group)
    return

  deleting.value = true
  errorMessage.value = ''
  try {
    if (hasContents.value) {
      if (!selectedTargetId.value) {
        errorMessage.value = t('groups.reassignTargetRequired')
        return
      }
      await cms.reassignGroupChildren(props.group.id, {
        targetGroupId: selectedTargetId.value,
        moveSubgroups: props.group.subgroupCount > 0,
        moveProjects: props.group.projectCount > 0,
        deleteAfter: true,
      })
      toast.add({
        title: t('groups.reassignedAndDeletedToast'),
        description: props.group.title,
        color: 'success',
      })
      isOpen.value = false
      emit('deleted', props.group.id, selectedTargetId.value)
    }
    else {
      await cms.deleteGroup(props.group.id)
      toast.add({
        title: t('groups.deletedToast'),
        description: props.group.title,
        color: 'success',
      })
      isOpen.value = false
      emit('deleted', props.group.id, props.group.parentId)
    }
  }
  catch (cause) {
    errorMessage.value = localizedCmsError(cause, t('groups.deleteFailed'), t)
  }
  finally {
    deleting.value = false
  }
}
</script>

<template>
  <UModal
    v-model:open="isOpen"
    :title="t('groups.deleteModalTitle')"
    :description="t('groups.deleteModalDescription', { name: group?.title ?? '' })"
  >
    <template #body>
      <div v-if="group" class="space-y-4">
        <template v-if="hasContents">
          <UAlert
            color="warning"
            variant="subtle"
            icon="i-lucide-alert-triangle"
            :title="t('groups.deleteBlockedTitle')"
            :description="t('groups.deleteBlockedDescription', { subgroups: group.subgroupCount, projects: group.projectCount })"
          />

          <UFormField
            :label="t('groups.reassignDestinationLabel')"
            :help="t('groups.reassignDestinationHint')"
          >
            <USelect
              v-if="reassignTargets.length"
              v-model="selectedTargetId"
              :items="reassignTargets"
              value-key="value"
              label-key="label"
              class="w-full"
            />
            <p v-else class="text-sm text-error">
              {{ t('groups.noValidDestinations') }}
            </p>
          </UFormField>
        </template>

        <p v-else class="text-sm text-toned">
          {{ t('groups.deleteEmptyConfirm', { name: group.title }) }}
        </p>

        <UAlert v-if="errorMessage" color="error" variant="subtle" :title="errorMessage" />
      </div>
    </template>
    <template #footer="{ close }">
      <UButton
        color="neutral"
        variant="outline"
        :label="t('groups.cancel')"
        @click="close"
      />
      <UButton
        color="error"
        icon="i-lucide-trash-2"
        :label="hasContents ? t('groups.moveContentsAndDelete') : t('groups.deleteGroup')"
        :loading="deleting"
        :disabled="hasContents && !selectedTargetId"
        @click="confirmDelete"
      />
    </template>
  </UModal>
</template>
