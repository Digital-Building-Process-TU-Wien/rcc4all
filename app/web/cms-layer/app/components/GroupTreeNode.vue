<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'
import type { CmsGroupDto } from '../../shared/types/cms'
import { MAX_GROUP_DEPTH } from '../../shared/utils/group-tree'

interface Props {
  group: CmsGroupDto
  childrenMap: Map<number | null, CmsGroupDto[]>
  activeGroupId: number | null
  expandedIds: Set<number>
}

const props = defineProps<Props>()

const emit = defineEmits<{
  select: [groupId: number]
  toggle: [groupId: number]
  addSubgroup: [group: CmsGroupDto]
  move: [group: CmsGroupDto]
  rename: [group: CmsGroupDto]
  delete: [group: CmsGroupDto]
}>()

const { t } = useI18n()

const children = computed(() => props.childrenMap.get(props.group.id) ?? [])
const hasChildren = computed(() => children.value.length > 0)
const isExpanded = computed(() => props.expandedIds.has(props.group.id))
const isActive = computed(() => props.activeGroupId === props.group.id)
const isPublic = computed(() => props.group.title === 'public')

const menuItems = computed<DropdownMenuItem[][]>(() => [
  [
    {
      label: t('groups.addSubgroup'),
      icon: 'i-lucide-folder-plus',
      disabled: props.group.depth >= MAX_GROUP_DEPTH,
      onSelect: () => emit('addSubgroup', props.group),
    },
    {
      label: t('groups.moveGroup'),
      icon: 'i-lucide-folder-input',
      onSelect: () => emit('move', props.group),
    },
    {
      label: t('groups.renameGroup'),
      icon: 'i-lucide-pencil',
      onSelect: () => emit('rename', props.group),
    },
  ],
  [
    {
      label: t('groups.deleteGroup'),
      icon: 'i-lucide-trash-2',
      color: 'error',
      onSelect: () => emit('delete', props.group),
    },
  ],
])
</script>

<template>
  <div>
    <div
      class="group flex items-center gap-1 rounded-xl px-2 py-1.5 text-sm transition-colors"
      :class="isActive
        ? 'bg-primary/10 font-semibold text-primary'
        : 'text-default hover:bg-elevated'"
    >
      <button
        v-if="hasChildren"
        type="button"
        class="flex size-6 shrink-0 items-center justify-center rounded-md text-muted transition-colors hover:bg-default hover:text-highlighted"
        :aria-label="isExpanded ? t('groups.collapseGroup') : t('groups.expandGroup')"
        @click.stop="emit('toggle', group.id)"
      >
        <UIcon
          :name="isExpanded ? 'i-lucide-chevron-down' : 'i-lucide-chevron-right'"
          class="size-4"
        />
      </button>
      <span v-else class="size-6 shrink-0" />

      <button
        type="button"
        class="flex min-w-0 flex-1 items-center gap-2 text-left"
        @click="emit('select', group.id)"
      >
        <UIcon
          :name="isPublic ? 'i-lucide-globe' : hasChildren ? 'i-lucide-folder-tree' : 'i-lucide-folder'"
          class="size-4 shrink-0"
          :class="isActive ? 'text-primary' : 'text-muted'"
        />
        <span class="truncate">{{ group.title }}</span>
        <UBadge
          v-if="isPublic"
          color="neutral"
          variant="subtle"
          size="xs"
        >
          {{ t('groups.publicBadge') }}
        </UBadge>
      </button>

      <span v-if="group.subgroupCount > 0" class="text-xs text-muted">
        {{ group.subgroupCount }}
      </span>

      <UDropdownMenu
        v-if="group.canManage"
        :items="menuItems"
      >
        <UButton
          color="neutral"
          variant="ghost"
          size="xs"
          icon="i-lucide-ellipsis-vertical"
          :aria-label="t('groups.groupActions')"
          @click.stop
        />
      </UDropdownMenu>
    </div>

    <div
      v-if="hasChildren && isExpanded"
      class="ml-4 mt-0.5 space-y-0.5 border-l border-default pl-2"
    >
      <GroupTreeNode
        v-for="child in children"
        :key="child.id"
        :group="child"
        :children-map="childrenMap"
        :active-group-id="activeGroupId"
        :expanded-ids="expandedIds"
        @select="emit('select', $event)"
        @toggle="emit('toggle', $event)"
        @add-subgroup="emit('addSubgroup', $event)"
        @move="emit('move', $event)"
        @rename="emit('rename', $event)"
        @delete="emit('delete', $event)"
      />
    </div>
  </div>
</template>
