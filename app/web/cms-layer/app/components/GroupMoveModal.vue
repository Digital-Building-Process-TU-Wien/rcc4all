<script setup lang="ts">
import type { CmsGroupDto } from '../../shared/types/cms'
import { getCmsErrorMessage } from '../adapters/http-cms-adapter'

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  'moved': [group: CmsGroupDto]
}>()

const MAX_GROUP_DEPTH = 5

interface Props {
  open: boolean
  group: CmsGroupDto | null
  allGroups: CmsGroupDto[]
}

const cms = useCms()
const { t } = useI18n()
const toast = useToast()

const query = ref('')
const selectedParentId = ref<number | null | undefined>(undefined)
const moving = ref(false)
const errorMessage = ref('')

const isOpen = computed({
  get: () => props.open,
  set: (value: boolean) => emit('update:open', value),
})

const groupsById = computed(() => {
  const map = new Map<number, CmsGroupDto>()
  for (const item of props.allGroups) {
    map.set(item.id, item)
  }
  return map
})

const childrenMap = computed(() => {
  const map = new Map<number | null, CmsGroupDto[]>()
  for (const item of props.allGroups) {
    const list = map.get(item.parentId) ?? []
    list.push(item)
    map.set(item.parentId, list)
  }
  return map
})

function buildPath(groupId: number | null): string {
  if (groupId === null)
    return t('groups.topLevelRoot')
  const parts: string[] = []
  let cursor: number | null = groupId
  const visited = new Set<number>()
  while (cursor !== null && !visited.has(cursor)) {
    visited.add(cursor)
    const entry = groupsById.value.get(cursor)
    if (!entry)
      break
    parts.unshift(entry.title)
    cursor = entry.parentId
  }
  return parts.join(' / ')
}

function collectDescendantIds(groupId: number): Set<number> {
  const result = new Set<number>()
  const queue = [...(childrenMap.value.get(groupId) ?? [])]
  while (queue.length > 0) {
    const current = queue.shift()!
    if (result.has(current.id))
      continue
    result.add(current.id)
    queue.push(...(childrenMap.value.get(current.id) ?? []))
  }
  return result
}

function computeSubtreeHeight(groupId: number): number {
  const children = childrenMap.value.get(groupId) ?? []
  if (children.length === 0)
    return 1
  return 1 + Math.max(...children.map(child => computeSubtreeHeight(child.id)))
}

interface DestinationOption {
  parentId: number | null
  label: string
  path: string
  depth: number
}

const destinationOptions = computed<DestinationOption[]>(() => {
  const target = props.group
  if (!target)
    return []

  const descendants = collectDescendantIds(target.id)
  const height = computeSubtreeHeight(target.id)
  const options: DestinationOption[] = []

  if (cms.isSuperAdmin.value && target.parentId !== null) {
    options.push({
      parentId: null,
      label: t('groups.topLevelRoot'),
      path: t('groups.topLevelRoot'),
      depth: 0,
    })
  }

  for (const candidate of props.allGroups) {
    if (!candidate.canManage)
      continue
    if (candidate.id === target.id || candidate.id === target.parentId)
      continue
    if (descendants.has(candidate.id))
      continue
    if (candidate.depth + height > MAX_GROUP_DEPTH)
      continue

    options.push({
      parentId: candidate.id,
      label: candidate.title,
      path: buildPath(candidate.id),
      depth: candidate.depth,
    })
  }

  return options.sort((left, right) => left.path.localeCompare(right.path))
})

const filteredOptions = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q)
    return destinationOptions.value
  return destinationOptions.value.filter(option =>
    option.label.toLowerCase().includes(q) || option.path.toLowerCase().includes(q),
  )
})

const currentPath = computed(() => (props.group ? buildPath(props.group.id) : ''))
const nextPathPreview = computed(() => {
  if (!props.group || selectedParentId.value === undefined)
    return ''
  if (selectedParentId.value === null)
    return props.group.title
  return `${buildPath(selectedParentId.value)} / ${props.group.title}`
})

watch(
  () => [props.open, props.group?.id],
  () => {
    if (!props.open)
      return
    query.value = ''
    selectedParentId.value = undefined
    errorMessage.value = ''
  },
  { immediate: true },
)

async function confirmMove() {
  if (!props.group || selectedParentId.value === undefined)
    return

  moving.value = true
  errorMessage.value = ''
  try {
    const moved = await cms.updateGroup(props.group.id, {
      parentId: selectedParentId.value,
    })
    toast.add({
      title: t('groups.movedToast'),
      description: nextPathPreview.value || moved.title,
      color: 'success',
    })
    isOpen.value = false
    emit('moved', moved)
  }
  catch (cause) {
    errorMessage.value = getCmsErrorMessage(cause, t('groups.moveFailed'))
  }
  finally {
    moving.value = false
  }
}
</script>

<template>
  <UModal
    v-model:open="isOpen"
    :title="t('groups.moveModalTitle')"
    :description="t('groups.moveModalDescription', { name: group?.title ?? '' })"
  >
    <template #body>
      <div class="space-y-4">
        <div v-if="group" class="rounded-lg border border-default bg-elevated px-3 py-2.5 text-xs">
          <p class="font-semibold uppercase tracking-wider text-muted">
            {{ t('groups.pathPreview') }}
          </p>
          <p class="mt-1 font-mono text-default">
            {{ currentPath }}
            <template v-if="nextPathPreview">
              <span class="mx-1.5 text-primary">→</span>
              <span class="font-semibold text-primary">{{ nextPathPreview }}</span>
            </template>
          </p>
        </div>

        <UInput
          v-model="query"
          icon="i-lucide-search"
          :placeholder="t('groups.searchDestination')"
          class="w-full"
          clearable
        />

        <div class="max-h-64 overflow-y-auto rounded-lg border border-default bg-surface/50">
          <div v-if="!filteredOptions.length" class="px-3 py-6 text-center text-sm text-muted">
            {{ t('groups.noValidDestinations') }}
          </div>
          <div v-else class="flex flex-col">
            <button
              v-for="option in filteredOptions"
              :key="option.parentId ?? 'root'"
              type="button"
              class="flex items-center gap-2 px-3 py-2 text-left text-sm transition-colors hover:bg-elevated"
              :class="selectedParentId === option.parentId
                ? 'bg-primary/10 font-medium text-primary'
                : 'text-default'"
              @click="selectedParentId = option.parentId"
            >
              <UIcon
                :name="option.parentId === null ? 'i-lucide-home' : 'i-lucide-folder'"
                class="size-4 shrink-0 text-muted"
              />
              <span class="min-w-0 flex-1 truncate">{{ option.path }}</span>
              <UIcon
                v-if="selectedParentId === option.parentId"
                name="i-lucide-check"
                class="size-4 shrink-0 text-primary"
              />
            </button>
          </div>
        </div>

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
        color="primary"
        icon="i-lucide-folder-input"
        :label="t('groups.confirmMove')"
        :loading="moving"
        :disabled="selectedParentId === undefined"
        @click="confirmMove"
      />
    </template>
  </UModal>
</template>
