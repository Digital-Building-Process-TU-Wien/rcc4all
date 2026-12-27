<script setup lang="ts">
import type { CmsGroupDto, CmsProjectDto, CmsUserDto } from '../../shared/types/cms'
import { MAX_GROUP_DEPTH } from '../../shared/utils/group-tree'

definePageMeta({
  middleware: ['cms-enabled'],
})

const cms = useCms()
const { t, locale } = useI18n()
const toast = useToast()

const groups = ref<CmsGroupDto[]>([])
const allUsers = ref<CmsUserDto[]>([])
const groupProjects = ref<CmsProjectDto[]>([])
const activeGroupId = ref<number | null>(null)
const expandedIds = ref<Set<number>>(new Set())
const treeSearch = ref('')
const activeTab = ref<'overview' | 'members' | 'projects'>('overview')

const isLoading = ref(false)
const loadError = ref('')
const loadingProjects = ref(false)

// Modal states
const formModalOpen = ref(false)
const formModalMode = ref<'create-root' | 'create-subgroup' | 'rename'>('create-root')
const formModalGroup = ref<CmsGroupDto | null>(null)

const moveModalOpen = ref(false)
const moveModalGroup = ref<CmsGroupDto | null>(null)

const deleteModalOpen = ref(false)
const deleteModalGroup = ref<CmsGroupDto | null>(null)

const userDrawerOpen = ref(false)
const drawerEditUser = ref<CmsUserDto | null>(null)

const newProjectModalOpen = ref(false)
const newProjectTitle = ref('')
const newProjectDescription = ref('')
const creatingProject = ref(false)
const newProjectError = ref('')

const groupsById = computed(() => {
  const map = new Map<number, CmsGroupDto>()
  for (const group of groups.value) {
    map.set(group.id, group)
  }
  return map
})

const filteredGroups = computed(() => {
  const q = treeSearch.value.trim().toLowerCase()
  if (!q)
    return groups.value

  const included = new Set<number>()
  for (const group of groups.value) {
    if (!group.title.toLowerCase().includes(q))
      continue
    let cursor: number | null = group.id
    const visited = new Set<number>()
    while (cursor !== null && !visited.has(cursor)) {
      visited.add(cursor)
      included.add(cursor)
      cursor = groupsById.value.get(cursor)?.parentId ?? null
    }
  }

  return groups.value.filter(group => included.has(group.id))
})

const childrenMap = computed(() => {
  const map = new Map<number | null, CmsGroupDto[]>()
  const visibleIds = new Set(filteredGroups.value.map(group => group.id))

  for (const group of filteredGroups.value) {
    // If a user only has access to a subgroup (not its parent), surface it as a root in their sidebar!
    const effectiveParentId = group.parentId !== null && visibleIds.has(group.parentId)
      ? group.parentId
      : null
    const list = map.get(effectiveParentId) ?? []
    list.push(group)
    map.set(effectiveParentId, list)
  }

  for (const [key, list] of map.entries()) {
    map.set(key, [...list].sort((a, b) => a.title.localeCompare(b.title)))
  }

  return map
})

const rootGroups = computed(() => childrenMap.value.get(null) ?? [])

const activeGroup = computed<CmsGroupDto | null>(() =>
  activeGroupId.value !== null ? (groupsById.value.get(activeGroupId.value) ?? null) : null,
)

const activeSubgroups = computed(() => {
  if (!activeGroup.value)
    return []
  return groups.value
    .filter(group => group.parentId === activeGroup.value!.id)
    .sort((a, b) => a.title.localeCompare(b.title))
})

const breadcrumbTrail = computed<CmsGroupDto[]>(() => {
  if (!activeGroup.value)
    return []
  const trail: CmsGroupDto[] = []
  let cursor: number | null = activeGroup.value.id
  const visited = new Set<number>()
  while (cursor !== null && !visited.has(cursor)) {
    visited.add(cursor)
    const entry = groupsById.value.get(cursor)
    if (!entry)
      break
    trail.unshift(entry)
    cursor = entry.parentId
  }
  return trail
})

const canCreateProjectInActiveGroup = computed(() => {
  const group = activeGroup.value
  const currentUser = cms.user.value
  if (!group || !currentUser)
    return false
  if (cms.isSuperAdmin.value || group.canManage)
    return true
  return group.users.some(member => member.id === currentUser.id)
})

function expandAncestors(groupId: number) {
  const next = new Set(expandedIds.value)
  let cursor = groupsById.value.get(groupId)?.parentId ?? null
  const visited = new Set<number>()
  while (cursor !== null && !visited.has(cursor)) {
    visited.add(cursor)
    next.add(cursor)
    cursor = groupsById.value.get(cursor)?.parentId ?? null
  }
  expandedIds.value = next
}

function toggleExpand(groupId: number) {
  const next = new Set(expandedIds.value)
  if (next.has(groupId))
    next.delete(groupId)
  else
    next.add(groupId)
  expandedIds.value = next
}

function expandAll() {
  expandedIds.value = new Set(groups.value.map(group => group.id))
}

function collapseAll() {
  expandedIds.value = new Set()
}

function selectGroup(groupId: number) {
  activeGroupId.value = groupId
  expandAncestors(groupId)
}

function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime()))
    return value
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

async function loadProjectsForActiveGroup() {
  const group = activeGroup.value
  if (!group) {
    groupProjects.value = []
    return
  }
  loadingProjects.value = true
  try {
    groupProjects.value = await cms.listProjects({ groupId: group.id })
  }
  catch {
    groupProjects.value = []
  }
  finally {
    loadingProjects.value = false
  }
}

async function loadAll(preferredGroupId?: number | null) {
  isLoading.value = true
  loadError.value = ''
  try {
    const [fetchedGroups, fetchedUsers] = await Promise.all([
      cms.listGroups(),
      cms.user.value ? cms.listUsers().catch(() => []) : Promise.resolve([]),
    ])
    groups.value = fetchedGroups
    allUsers.value = fetchedUsers

    if (expandedIds.value.size === 0) {
      expandedIds.value = new Set(fetchedGroups.filter(g => g.parentId === null).map(g => g.id))
    }

    const candidateId = preferredGroupId !== undefined ? preferredGroupId : activeGroupId.value
    if (candidateId !== null && fetchedGroups.some(g => g.id === candidateId)) {
      activeGroupId.value = candidateId
      expandAncestors(candidateId)
    }
    else {
      activeGroupId.value = rootGroups.value[0]?.id ?? fetchedGroups[0]?.id ?? null
    }
  }
  catch (cause) {
    loadError.value = getCmsErrorMessage(cause, t('groups.loadFailed'))
    groups.value = []
  }
  finally {
    isLoading.value = false
  }
}

watch(
  () => cms.user.value?.id,
  () => {
    if (import.meta.server)
      return
    void loadAll()
  },
  { immediate: true },
)

watch(
  () => activeGroup.value?.id,
  () => {
    if (import.meta.server)
      return
    void loadProjectsForActiveGroup()
  },
  { immediate: true },
)

function openCreateRoot() {
  formModalMode.value = 'create-root'
  formModalGroup.value = null
  formModalOpen.value = true
}

function openAddSubgroup(group: CmsGroupDto) {
  formModalMode.value = 'create-subgroup'
  formModalGroup.value = group
  formModalOpen.value = true
}

function openRename(group: CmsGroupDto) {
  formModalMode.value = 'rename'
  formModalGroup.value = group
  formModalOpen.value = true
}

function openMove(group: CmsGroupDto) {
  moveModalGroup.value = group
  moveModalOpen.value = true
}

function openDelete(group: CmsGroupDto) {
  deleteModalGroup.value = group
  deleteModalOpen.value = true
}

function openUserDirectory(userToEdit?: CmsUserDto) {
  drawerEditUser.value = userToEdit ?? null
  userDrawerOpen.value = true
}

async function handleGroupSaved(saved: CmsGroupDto) {
  await loadAll(saved.id)
}

async function handleGroupMoved(moved: CmsGroupDto) {
  await loadAll(moved.id)
}

async function handleGroupDeleted(_deletedId: number, fallbackId: number | null) {
  await loadAll(fallbackId)
}

async function handleMemberUpdated(updated: CmsGroupDto) {
  await loadAll(updated.id)
}

function openNewProjectModal() {
  newProjectTitle.value = ''
  newProjectDescription.value = ''
  newProjectError.value = ''
  newProjectModalOpen.value = true
}

async function submitNewProject() {
  if (!activeGroup.value || !newProjectTitle.value.trim()) {
    newProjectError.value = t('groups.projectTitleRequired')
    return
  }

  creatingProject.value = true
  newProjectError.value = ''
  try {
    await cms.createProject({
      title: newProjectTitle.value.trim(),
      description: newProjectDescription.value.trim() || null,
      groupId: activeGroup.value.id,
    })
    newProjectModalOpen.value = false
    toast.add({ title: t('groups.projectCreatedToast'), color: 'success' })
    await loadAll(activeGroup.value.id)
    await loadProjectsForActiveGroup()
  }
  catch (cause) {
    newProjectError.value = getCmsErrorMessage(cause, t('groups.projectCreateFailed'))
  }
  finally {
    creatingProject.value = false
  }
}
</script>

<template>
  <div class="space-y-8">
    <UCard>
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="text-xs font-semibold uppercase tracking-widest text-muted">
            {{ t('groups.groups') }}
          </p>
          <h1 class="mt-2 text-3xl font-semibold text-highlighted">
            {{ t('groups.title') }}
          </h1>
          <p class="mt-2 max-w-2xl text-sm text-muted">
            {{ t('groups.managementIntro') }}
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <UButton
            v-if="cms.canManageUsers.value"
            color="neutral"
            variant="outline"
            icon="i-lucide-users"
            :label="t('cms.users.directoryTitle')"
            @click="openUserDirectory()"
          />
          <UButton
            v-if="cms.isSuperAdmin.value"
            color="primary"
            icon="i-lucide-folder-plus"
            :label="t('groups.newRootGroup')"
            @click="openCreateRoot"
          />
          <UButton
            v-if="!cms.user.value"
            to="/login"
            color="primary"
            icon="i-lucide-log-in"
            :label="t('nav.login')"
          />
        </div>
      </div>
    </UCard>

    <section class="grid gap-6 lg:grid-cols-12">
      <UCard class="lg:col-span-4">
        <div class="space-y-3">
          <div class="flex items-center justify-between gap-2">
            <p class="text-xs font-semibold uppercase tracking-widest text-muted">
              {{ t('groups.hierarchy') }}
            </p>
            <div class="flex items-center gap-1">
              <UButton
                color="neutral"
                variant="ghost"
                size="xs"
                icon="i-lucide-chevrons-up-down"
                :title="t('groups.expandAll')"
                @click="expandAll"
              />
              <UButton
                color="neutral"
                variant="ghost"
                size="xs"
                icon="i-lucide-chevrons-down-up"
                :title="t('groups.collapseAll')"
                @click="collapseAll"
              />
            </div>
          </div>

          <UInput
            v-model="treeSearch"
            icon="i-lucide-search"
            size="sm"
            :placeholder="t('groups.searchGroups')"
            class="w-full"
            clearable
          />

          <div v-if="isLoading" class="flex items-center gap-2 py-6 text-sm text-muted">
            <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
            {{ t('groups.loading') }}
          </div>

          <UAlert v-else-if="loadError" color="error" variant="subtle" :title="loadError" />

          <p v-else-if="!rootGroups.length" class="rounded-xl border border-default bg-elevated/50 px-3 py-4 text-sm text-muted">
            {{ t('groups.none') }}
          </p>

          <div v-else class="space-y-1">
            <GroupTreeNode
              v-for="root in rootGroups"
              :key="root.id"
              :group="root"
              :children-map="childrenMap"
              :active-group-id="activeGroupId"
              :expanded-ids="expandedIds"
              @select="selectGroup"
              @toggle="toggleExpand"
              @add-subgroup="openAddSubgroup"
              @move="openMove"
              @rename="openRename"
              @delete="openDelete"
            />
          </div>
        </div>
      </UCard>

      <UCard class="lg:col-span-8">
        <div v-if="!activeGroup" class="py-12 text-center text-sm text-muted">
          {{ t('groups.noSelectionDetails') }}
        </div>

        <div v-else class="space-y-6">
          <div class="flex flex-wrap items-center gap-1.5 text-xs text-muted">
            <template v-for="(crumb, index) in breadcrumbTrail" :key="crumb.id">
              <span v-if="index > 0">/</span>
              <button
                type="button"
                class="rounded px-1.5 py-0.5 transition-colors hover:bg-elevated hover:text-highlighted"
                :class="crumb.id === activeGroup.id ? 'font-semibold text-highlighted' : ''"
                @click="selectGroup(crumb.id)"
              >
                {{ crumb.title }}
              </button>
            </template>
          </div>

          <div class="flex flex-wrap items-start justify-between gap-4 border-b border-default pb-4">
            <div>
              <div class="flex flex-wrap items-center gap-2">
                <h2 class="text-2xl font-semibold text-highlighted">
                  {{ activeGroup.title }}
                </h2>
                <UBadge v-if="activeGroup.title === 'public'" color="neutral" variant="subtle" size="xs">
                  {{ t('groups.publicBadge') }}
                </UBadge>
                <UBadge color="neutral" variant="outline" size="xs">
                  {{ t('groups.depthBadge', { depth: activeGroup.depth }) }}
                </UBadge>
              </div>
              <p class="mt-2 text-xs text-muted">
                {{ t('groups.createdAt') }} {{ formatDate(activeGroup.createdAt) }}
                · {{ t('groups.updatedAt') }} {{ formatDate(activeGroup.updatedAt) }}
              </p>
            </div>

            <div v-if="activeGroup.canManage" class="flex flex-wrap items-center gap-2">
              <UButton
                size="xs"
                color="primary"
                variant="soft"
                icon="i-lucide-folder-plus"
                :label="t('groups.addSubgroup')"
                :disabled="activeGroup.depth >= MAX_GROUP_DEPTH"
                @click="openAddSubgroup(activeGroup)"
              />
              <UButton
                size="xs"
                color="neutral"
                variant="outline"
                icon="i-lucide-folder-input"
                :label="t('groups.moveGroup')"
                @click="openMove(activeGroup)"
              />
              <UButton
                size="xs"
                color="neutral"
                variant="outline"
                icon="i-lucide-pencil"
                :label="t('groups.renameGroup')"
                @click="openRename(activeGroup)"
              />
              <UButton
                size="xs"
                color="error"
                variant="soft"
                icon="i-lucide-trash-2"
                :label="t('groups.deleteGroup')"
                @click="openDelete(activeGroup)"
              />
            </div>
          </div>

          <div class="flex flex-wrap gap-2">
            <UButton
              size="sm"
              icon="i-lucide-folder-tree"
              :color="activeTab === 'overview' ? 'primary' : 'neutral'"
              :variant="activeTab === 'overview' ? 'solid' : 'outline'"
              :label="`${t('groups.tabOverview')} (${activeSubgroups.length})`"
              @click="activeTab = 'overview'"
            />
            <UButton
              size="sm"
              icon="i-lucide-users"
              :color="activeTab === 'members' ? 'primary' : 'neutral'"
              :variant="activeTab === 'members' ? 'solid' : 'outline'"
              :label="`${t('groups.tabMembers')} (${activeGroup.admins.length + activeGroup.users.length})`"
              @click="activeTab = 'members'"
            />
            <UButton
              size="sm"
              icon="i-lucide-folder-kanban"
              :color="activeTab === 'projects' ? 'primary' : 'neutral'"
              :variant="activeTab === 'projects' ? 'solid' : 'outline'"
              :label="`${t('groups.tabProjects')} (${activeGroup.projectCount})`"
              @click="activeTab = 'projects'"
            />
          </div>

          <div v-if="activeTab === 'overview'" class="space-y-4">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-sm font-semibold uppercase tracking-wider text-muted">
                {{ t('groups.subgroups') }}
              </h3>
            </div>

            <div v-if="activeSubgroups.length" class="grid gap-3 sm:grid-cols-2">
              <div
                v-for="sub in activeSubgroups"
                :key="sub.id"
                class="flex items-center justify-between gap-2 rounded-xl border border-default bg-elevated/40 p-3 transition-colors hover:border-primary/40"
              >
                <button
                  type="button"
                  class="min-w-0 flex-1 text-left"
                  @click="selectGroup(sub.id)"
                >
                  <p class="truncate text-sm font-semibold text-highlighted">
                    {{ sub.title }}
                  </p>
                  <p class="mt-0.5 text-xs text-muted">
                    {{ t('groups.subgroupSummary', { subgroups: sub.subgroupCount, projects: sub.projectCount }) }}
                  </p>
                </button>
                <div v-if="sub.canManage" class="flex shrink-0 items-center gap-1">
                  <UButton
                    color="neutral"
                    variant="ghost"
                    size="xs"
                    icon="i-lucide-folder-input"
                    :title="t('groups.moveGroup')"
                    @click="openMove(sub)"
                  />
                  <UButton
                    color="error"
                    variant="ghost"
                    size="xs"
                    icon="i-lucide-trash-2"
                    :title="t('groups.deleteGroup')"
                    @click="openDelete(sub)"
                  />
                </div>
              </div>
            </div>
            <p v-else class="rounded-xl border border-default bg-elevated/30 px-4 py-6 text-center text-sm text-muted">
              {{ t('groups.noSubgroups') }}
            </p>
          </div>

          <GroupMemberManager
            v-else-if="activeTab === 'members'"
            :group="activeGroup"
            :all-users="allUsers"
            :can-manage-users="cms.canManageUsers.value"
            @updated="handleMemberUpdated"
            @user-created="loadAll(activeGroup.id)"
            @edit-user="openUserDirectory($event)"
          />

          <div v-else class="space-y-4">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-sm font-semibold uppercase tracking-wider text-muted">
                {{ t('groups.tabProjects') }}
              </h3>
              <UButton
                v-if="canCreateProjectInActiveGroup"
                size="xs"
                color="primary"
                icon="i-lucide-plus"
                :label="t('projects.newProject')"
                @click="openNewProjectModal"
              />
            </div>

            <div v-if="loadingProjects" class="flex items-center gap-2 py-4 text-sm text-muted">
              <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
              {{ t('workflowFiles.loading') }}
            </div>

            <div v-else-if="groupProjects.length" class="space-y-2">
              <NuxtLink
                v-for="project in groupProjects"
                :key="project.id"
                :to="`/projects/${project.id}`"
                class="flex items-center justify-between gap-3 rounded-xl border border-default bg-default px-4 py-3 transition-colors hover:border-primary/40"
              >
                <div class="min-w-0">
                  <p class="truncate text-sm font-semibold text-highlighted">
                    {{ project.title }}
                  </p>
                  <p v-if="project.description" class="mt-0.5 truncate text-xs text-muted">
                    {{ project.description }}
                  </p>
                </div>
                <span class="shrink-0 text-xs text-muted">
                  {{ formatDate(project.updatedAt) }}
                </span>
              </NuxtLink>
            </div>

            <p v-else class="rounded-xl border border-default bg-elevated/30 px-4 py-6 text-center text-sm text-muted">
              {{ t('groups.noProjectsInGroup') }}
            </p>
          </div>
        </div>
      </UCard>
    </section>

    <GroupFormModal
      v-model:open="formModalOpen"
      :mode="formModalMode"
      :target-group="formModalGroup"
      @saved="handleGroupSaved"
    />

    <GroupMoveModal
      v-model:open="moveModalOpen"
      :group="moveModalGroup"
      :all-groups="groups"
      @moved="handleGroupMoved"
    />

    <GroupDeleteModal
      v-model:open="deleteModalOpen"
      :group="deleteModalGroup"
      :all-groups="groups"
      @deleted="handleGroupDeleted"
    />

    <UserAdminDrawer
      v-model:open="userDrawerOpen"
      :users="allUsers"
      :initial-edit-user="drawerEditUser"
      @changed="loadAll(activeGroup?.id ?? null)"
    />

    <UModal
      v-model:open="newProjectModalOpen"
      :title="t('projects.newProject')"
      :description="t('groups.newProjectInGroupDescription', { group: activeGroup?.title ?? '' })"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitNewProject">
          <UFormField :label="t('groups.projectTitleLabel')">
            <UInput v-model="newProjectTitle" class="w-full" autofocus />
          </UFormField>
          <UFormField :label="t('groups.projectDescriptionLabel')">
            <UTextarea v-model="newProjectDescription" class="w-full" />
          </UFormField>
          <UAlert v-if="newProjectError" color="error" variant="subtle" :title="newProjectError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          :label="t('groups.create')"
          :loading="creatingProject"
          :disabled="!newProjectTitle.trim()"
          @click="submitNewProject"
        />
      </template>
    </UModal>
  </div>
</template>
