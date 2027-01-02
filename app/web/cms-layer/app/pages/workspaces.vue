<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'
import type { CmsGroupDto, CmsProjectDto, CmsUserDto } from '../../shared/types/cms'
import { MAX_GROUP_DEPTH } from '../../shared/utils/group-tree'

definePageMeta({
  middleware: ['cms-enabled'],
})

const cms = useCms()
const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const toast = useToast()

const groups = ref<CmsGroupDto[]>([])
const projects = ref<CmsProjectDto[]>([])
const allUsers = ref<CmsUserDto[]>([])
const isLoading = ref(true)
const loadError = ref('')
const mutatingId = ref<number | null>(null)

const treeSearch = ref('')
const search = ref(typeof route.query.q === 'string' ? route.query.q : '')
const showDeleted = ref(route.query.trash === '1' || route.query.trash === 'true')
let suppressTrashQuerySync = false
const expandedIds = ref<Set<number>>(new Set())

// Modals
const createOpen = ref(false)
const createForm = reactive({
  title: '',
  description: '',
  groupId: undefined as number | undefined,
})
const creating = ref(false)
const createError = ref('')

const formModalOpen = ref(false)
const formModalMode = ref<'create-root' | 'create-subgroup' | 'rename'>('create-root')
const formModalGroup = ref<CmsGroupDto | null>(null)

const moveModalOpen = ref(false)
const moveModalGroup = ref<CmsGroupDto | null>(null)

const deleteModalOpen = ref(false)
const deleteModalGroup = ref<CmsGroupDto | null>(null)

const hardDeleteTarget = ref<CmsProjectDto | null>(null)
const hardDeleteOpen = computed({
  get: () => hardDeleteTarget.value !== null,
  set: (open: boolean) => {
    if (!open)
      hardDeleteTarget.value = null
  },
})

const selectedGroupId = computed<number | null>(() => {
  const raw = route.query.group
  const value = Array.isArray(raw) ? raw[0] : raw
  const parsed = Number(value)
  return typeof value === 'string' && Number.isInteger(parsed) && parsed > 0 ? parsed : null
})

const activeTab = computed<'projects' | 'members' | 'subgroups'>(() => {
  const raw = route.query.tab
  const value = Array.isArray(raw) ? raw[0] : raw
  if (value === 'members' || value === 'subgroups' || value === 'projects')
    return value
  return 'projects'
})

const groupsById = computed(() => {
  const map = new Map<number, CmsGroupDto>()
  for (const group of groups.value)
    map.set(group.id, group)
  return map
})

const activeGroup = computed<CmsGroupDto | null>(() => {
  if (selectedGroupId.value === null)
    return null
  return groupsById.value.get(selectedGroupId.value) ?? null
})

const groupNotFound = computed(() =>
  !isLoading.value && !loadError.value && selectedGroupId.value !== null && !activeGroup.value,
)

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
    const effectiveParentId = group.parentId !== null && visibleIds.has(group.parentId)
      ? group.parentId
      : null
    const list = map.get(effectiveParentId) ?? []
    list.push(group)
    map.set(effectiveParentId, list)
  }
  for (const [key, list] of map.entries())
    map.set(key, [...list].sort((a, b) => a.title.localeCompare(b.title)))
  return map
})

const rootGroups = computed(() => childrenMap.value.get(null) ?? [])

const activeSubgroups = computed(() => {
  const group = activeGroup.value
  if (!group)
    return []
  return groups.value
    .filter(candidate => candidate.parentId === group.id)
    .sort((a, b) => a.title.localeCompare(b.title))
})

const breadcrumbTrail = computed<CmsGroupDto[]>(() => {
  const group = activeGroup.value
  if (!group)
    return []
  const trail: CmsGroupDto[] = []
  let cursor: number | null = group.id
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

const creatableGroups = computed(() => {
  const currentUser = cms.user.value
  if (!currentUser)
    return []
  return groups.value.filter((group) => {
    if (cms.isSuperAdmin.value || group.canManage)
      return true
    return group.users.some(member => member.id === currentUser.id)
  })
})

const createGroupOptions = computed(() =>
  creatableGroups.value.map(group => ({ value: group.id, label: group.title })),
)

const canCreateInActiveGroup = computed(() => {
  const group = activeGroup.value
  return Boolean(group && creatableGroups.value.some(candidate => candidate.id === group.id))
})

const visibleProjects = computed(() => {
  const q = search.value.trim().toLowerCase()
  return projects.value.filter((project) => {
    if (selectedGroupId.value !== null && project.groupId !== selectedGroupId.value)
      return false
    if (!q)
      return true
    return (
      project.title.toLowerCase().includes(q)
      || (project.description?.toLowerCase().includes(q) ?? false)
      || (project.groupTitle?.toLowerCase().includes(q) ?? false)
    )
  })
})

const groupTabs = computed(() => {
  const group = activeGroup.value
  if (!group)
    return []
  const projectCount = projects.value.filter(project => project.groupId === group.id && !project.deletedAt).length
  const memberCount = group.admins.length + group.users.length
  return [
    {
      id: 'projects' as const,
      label: `${t('groups.tabProjects')} (${projectCount})`,
      icon: 'i-lucide-folder-kanban',
      to: { path: '/workspaces', query: { group: String(group.id), tab: 'projects' } },
    },
    {
      id: 'members' as const,
      label: `${t('groups.tabMembers')} (${memberCount})`,
      icon: 'i-lucide-users',
      to: { path: '/workspaces', query: { group: String(group.id), tab: 'members' } },
    },
    {
      id: 'subgroups' as const,
      label: `${t('groups.tabSubgroups')} (${activeSubgroups.value.length})`,
      icon: 'i-lucide-folder-tree',
      to: { path: '/workspaces', query: { group: String(group.id), tab: 'subgroups' } },
    },
  ]
})

const groupManageMenu = computed<DropdownMenuItem[][]>(() => [
  [
    {
      label: t('groups.addSubgroup'),
      icon: 'i-lucide-folder-plus',
      disabled: !activeGroup.value || activeGroup.value.depth >= MAX_GROUP_DEPTH,
      onSelect: () => {
        if (activeGroup.value)
          openAddSubgroup(activeGroup.value)
      },
    },
    {
      label: t('groups.moveGroup'),
      icon: 'i-lucide-folder-input',
      onSelect: () => {
        if (activeGroup.value)
          openMove(activeGroup.value)
      },
    },
    {
      label: t('groups.renameGroup'),
      icon: 'i-lucide-pencil',
      onSelect: () => {
        if (activeGroup.value)
          openRename(activeGroup.value)
      },
    },
  ],
  [
    {
      label: t('groups.deleteGroup'),
      icon: 'i-lucide-trash-2',
      color: 'error',
      onSelect: () => {
        if (activeGroup.value)
          openDelete(activeGroup.value)
      },
    },
  ],
])

function workspaceRouteQuery(extra: Record<string, string | undefined> = {}) {
  const query: Record<string, string> = {}
  for (const [key, value] of Object.entries(extra)) {
    if (value !== undefined && value !== '')
      query[key] = value
  }
  return { path: '/workspaces', query }
}

function selectGroup(groupId: number) {
  void router.push(workspaceRouteQuery({ group: String(groupId), tab: activeTab.value, q: search.value.trim() || undefined, trash: showDeleted.value ? '1' : undefined }))
}

function showAllProjects() {
  void router.push(workspaceRouteQuery({ q: search.value.trim() || undefined, trash: showDeleted.value ? '1' : undefined }))
}

function setTab(tab: 'projects' | 'members' | 'subgroups') {
  if (!activeGroup.value)
    return
  void router.push({ path: '/workspaces', query: { group: String(activeGroup.value.id), tab } })
}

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

function formatDate(value: string): string {
  return formatCmsDate(value, locale.value)
}

async function loadData() {
  isLoading.value = true
  loadError.value = ''
  try {
    const [fetchedProjects, fetchedGroups, fetchedUsers] = await Promise.all([
      cms.listProjects({ includeDeleted: showDeleted.value }),
      cms.listGroups(),
      cms.user.value ? cms.listUsers().catch(() => []) : Promise.resolve([]),
    ])
    projects.value = fetchedProjects
    groups.value = fetchedGroups
    allUsers.value = fetchedUsers

    if (expandedIds.value.size === 0)
      expandedIds.value = new Set(fetchedGroups.filter(g => g.parentId === null).map(g => g.id))

    if (selectedGroupId.value !== null && fetchedGroups.some(g => g.id === selectedGroupId.value))
      expandAncestors(selectedGroupId.value)
  }
  catch (cause) {
    loadError.value = localizedCmsError(cause, t('projects.loadFailed'), t)
    projects.value = []
    groups.value = []
  }
  finally {
    isLoading.value = false
  }
}

watch(
  [() => cms.user.value?.id, showDeleted],
  () => {
    if (import.meta.server)
      return
    void loadData()
  },
  { immediate: true },
)

watch(
  () => route.query.q,
  (raw) => {
    const next = typeof raw === 'string' ? raw : ''
    if (next !== search.value)
      search.value = next
  },
)

watch(
  () => route.query.trash,
  (raw) => {
    if (suppressTrashQuerySync)
      return
    const next = raw === '1' || raw === 'true'
    if (next !== showDeleted.value)
      showDeleted.value = next
  },
)

let searchTimer: ReturnType<typeof setTimeout> | null = null
watch(search, (value) => {
  if (import.meta.server)
    return
  if (searchTimer)
    clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    searchTimer = null
    const trimmed = value.trim()
    if (trimmed === (typeof route.query.q === 'string' ? route.query.q : ''))
      return
    void router.replace({
      path: '/workspaces',
      query: {
        ...route.query,
        ...(trimmed ? { q: trimmed } : { q: undefined }),
      },
    })
  }, 250)
})

function toggleTrash() {
  const next = !showDeleted.value
  suppressTrashQuerySync = true
  showDeleted.value = next
  void router.replace({
    path: '/workspaces',
    query: {
      ...route.query,
      trash: next ? '1' : undefined,
    },
  }).finally(() => {
    suppressTrashQuerySync = false
  })
}

function openCreateModal(presetGroupId?: number) {
  createForm.title = ''
  createForm.description = ''
  const candidates = creatableGroups.value
  if (presetGroupId && candidates.some(group => group.id === presetGroupId))
    createForm.groupId = presetGroupId
  else if (selectedGroupId.value !== null && candidates.some(group => group.id === selectedGroupId.value))
    createForm.groupId = selectedGroupId.value
  else if (candidates.length === 1)
    createForm.groupId = candidates[0]!.id
  else
    createForm.groupId = undefined
  createError.value = ''
  createOpen.value = true
}

async function submitCreate() {
  createError.value = ''
  if (!createForm.title.trim() || !createForm.groupId) {
    createError.value = t('projects.formValidationError')
    return
  }
  creating.value = true
  try {
    const created = await cms.createProject({
      title: createForm.title.trim(),
      description: createForm.description.trim() || null,
      groupId: createForm.groupId,
    })
    createOpen.value = false
    toast.add({ title: t('groups.projectCreatedToast'), color: 'success' })
    await router.push(`/projects/${created.id}/files`)
  }
  catch (cause) {
    createError.value = localizedCmsError(cause, t('groups.projectCreateFailed'), t)
  }
  finally {
    creating.value = false
  }
}

async function handleSoftDelete(project: CmsProjectDto) {
  mutatingId.value = project.id
  try {
    await cms.softDeleteProject(project.id)
    toast.add({ title: t('projects.movedToTrashToast'), description: project.title, color: 'success' })
    await loadData()
  }
  catch (cause) {
    toast.add({ title: localizedCmsError(cause, t('projects.deleteFailed'), t), color: 'error' })
  }
  finally {
    mutatingId.value = null
  }
}

async function handleRestore(project: CmsProjectDto) {
  mutatingId.value = project.id
  try {
    await cms.restoreProject(project.id)
    toast.add({ title: t('projects.restoredToast'), description: project.title, color: 'success' })
    await loadData()
  }
  catch (cause) {
    toast.add({ title: localizedCmsError(cause, t('projects.restoreFailed'), t), color: 'error' })
  }
  finally {
    mutatingId.value = null
  }
}

async function confirmHardDelete() {
  const project = hardDeleteTarget.value
  if (!project)
    return
  mutatingId.value = project.id
  try {
    await cms.hardDeleteProject(project.id)
    hardDeleteTarget.value = null
    toast.add({ title: t('projects.permanentlyDeletedToast'), description: project.title, color: 'success' })
    await loadData()
  }
  catch (cause) {
    toast.add({ title: localizedCmsError(cause, t('projects.deleteFailed'), t), color: 'error' })
  }
  finally {
    mutatingId.value = null
  }
}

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

async function handleGroupSaved(saved: CmsGroupDto) {
  await loadData()
  if (!activeGroup.value || formModalMode.value !== 'rename') {
    await router.push({ path: '/workspaces', query: { group: String(saved.id), tab: activeTab.value } })
  }
}

async function handleGroupMoved(moved: CmsGroupDto) {
  await loadData()
  await router.push({ path: '/workspaces', query: { group: String(moved.id), tab: activeTab.value } })
}

async function handleGroupDeleted(_deletedId: number, fallbackId: number | null) {
  await loadData()
  if (fallbackId !== null && groups.value.some(group => group.id === fallbackId))
    await router.push({ path: '/workspaces', query: { group: String(fallbackId), tab: activeTab.value } })
  else
    await router.push({ path: '/workspaces' })
}

async function handleMemberUpdated(_group: CmsGroupDto) {
  await loadData()
}

function handleEditUser(user: CmsUserDto) {
  void router.push({ path: '/users', query: { edit: String(user.id) } })
}
</script>

<template>
  <div class="space-y-6">
    <UCard>
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="text-xs font-semibold uppercase tracking-widest text-muted">
            {{ t('workspaces.eyebrow') }}
          </p>
          <h1 class="mt-2 text-3xl font-semibold text-highlighted">
            {{ t('workspaces.title') }}
          </h1>
          <p class="mt-2 max-w-2xl text-sm text-muted">
            {{ t('workspaces.intro') }}
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <UButton
            v-if="creatableGroups.length"
            color="primary"
            icon="i-lucide-folder-plus"
            :label="t('projects.newProject')"
            @click="openCreateModal()"
          />
          <UButton
            v-if="cms.isSuperAdmin.value"
            color="neutral"
            variant="outline"
            icon="i-lucide-plus"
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

    <div v-if="isLoading" class="flex items-center gap-2 py-10 text-sm text-muted">
      <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
      {{ t('workspaces.loading') }}
    </div>

    <UAlert v-else-if="loadError" color="error" variant="subtle" :title="loadError">
      <template #actions>
        <UButton
          size="xs"
          color="error"
          variant="ghost"
          icon="i-lucide-refresh-cw"
          :label="t('workflowFiles.retry')"
          @click="loadData"
        />
      </template>
    </UAlert>

    <div v-else class="grid gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
      <aside class="space-y-4">
        <UCard>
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
                  :aria-label="t('groups.expandAll')"
                  @click="expandAll"
                />
                <UButton
                  color="neutral"
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-chevrons-down-up"
                  :title="t('groups.collapseAll')"
                  :aria-label="t('groups.collapseAll')"
                  @click="collapseAll"
                />
              </div>
            </div>

            <UButton
              block
              :color="selectedGroupId === null ? 'primary' : 'neutral'"
              :variant="selectedGroupId === null ? 'soft' : 'ghost'"
              icon="i-lucide-folders"
              class="justify-between"
              @click="showAllProjects"
            >
              <span class="flex-1 text-left">{{ t('workspaces.allProjects') }}</span>
              <UBadge color="neutral" variant="subtle" size="xs">
                {{ projects.filter(project => !project.deletedAt).length }}
              </UBadge>
            </UButton>

            <UInput
              v-model="treeSearch"
              icon="i-lucide-search"
              size="sm"
              :placeholder="t('groups.searchGroups')"
              class="w-full"
              clearable
            />

            <p v-if="!rootGroups.length" class="rounded-xl border border-default bg-elevated/50 px-3 py-4 text-sm text-muted">
              {{ treeSearch.trim() ? t('groups.noGroupMatches') : t('groups.none') }}
            </p>

            <div v-else class="space-y-1">
              <GroupTreeNode
                v-for="root in rootGroups"
                :key="root.id"
                :group="root"
                :children-map="childrenMap"
                :active-group-id="selectedGroupId"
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

        <UCard v-if="cms.user.value">
          <div class="space-y-2 text-sm">
            <p class="text-xs font-semibold uppercase tracking-widest text-muted">
              {{ t('workspaces.shortcutsTitle') }}
            </p>
            <UButton
              to="/node-demo"
              color="neutral"
              variant="ghost"
              icon="i-lucide-workflow"
              block
              class="justify-start"
              :label="t('nav.nodeEditor')"
            />
            <UButton
              to="/templates"
              color="neutral"
              variant="ghost"
              icon="i-lucide-layout-template"
              block
              class="justify-start"
              :label="t('nav.templates')"
            />
            <UButton
              v-if="cms.canManageUsers.value"
              to="/users"
              color="neutral"
              variant="ghost"
              icon="i-lucide-users"
              block
              class="justify-start"
              :label="t('nav.users')"
            />
          </div>
        </UCard>
      </aside>

      <section class="min-w-0 space-y-4">
        <UCard v-if="groupNotFound">
          <div class="space-y-3 py-4 text-center">
            <UIcon name="i-lucide-folder-x" class="mx-auto size-8 text-muted" />
            <p class="text-sm text-muted">
              {{ t('workspaces.groupNotFound') }}
            </p>
            <UButton
              color="primary"
              variant="soft"
              icon="i-lucide-folders"
              :label="t('workspaces.allProjects')"
              @click="showAllProjects"
            />
          </div>
        </UCard>

        <template v-else-if="activeGroup">
          <UCard>
            <div class="space-y-4">
              <nav class="flex flex-wrap items-center gap-1.5 text-xs text-muted" :aria-label="t('workspaces.breadcrumb')">
                <NuxtLink
                  to="/workspaces"
                  class="rounded px-1.5 py-0.5 transition-colors hover:bg-elevated hover:text-highlighted"
                >
                  {{ t('workspaces.allProjects') }}
                </NuxtLink>
                <template v-for="crumb in breadcrumbTrail" :key="crumb.id">
                  <span>/</span>
                  <NuxtLink
                    :to="{ path: '/workspaces', query: { group: String(crumb.id), tab: activeTab } }"
                    class="rounded px-1.5 py-0.5 transition-colors hover:bg-elevated hover:text-highlighted"
                    :class="crumb.id === activeGroup.id ? 'font-semibold text-highlighted' : ''"
                  >
                    {{ crumb.title }}
                  </NuxtLink>
                </template>
              </nav>

              <div class="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div class="flex flex-wrap items-center gap-2">
                    <h2 class="text-2xl font-semibold text-highlighted">
                      {{ activeGroup.title }}
                    </h2>
                    <UBadge v-if="activeGroup.title === 'public'" color="neutral" variant="subtle" size="sm">
                      {{ t('groups.publicBadge') }}
                    </UBadge>
                    <UBadge color="neutral" variant="outline" size="sm">
                      {{ t('groups.depthBadge', { depth: activeGroup.depth }) }}
                    </UBadge>
                  </div>
                  <p class="mt-2 text-xs text-muted">
                    {{ t('groups.createdAt') }} {{ formatDate(activeGroup.createdAt) }}
                    · {{ t('groups.updatedAt') }} {{ formatDate(activeGroup.updatedAt) }}
                  </p>
                </div>

                <div v-if="activeGroup.canManage || canCreateInActiveGroup" class="flex flex-wrap items-center gap-2">
                  <UButton
                    v-if="canCreateInActiveGroup"
                    size="sm"
                    color="primary"
                    icon="i-lucide-folder-plus"
                    :label="t('projects.newProject')"
                    @click="openCreateModal(activeGroup.id)"
                  />
                  <UButton
                    v-if="activeGroup.canManage"
                    size="sm"
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-folder-plus"
                    :label="t('groups.addSubgroup')"
                    :disabled="activeGroup.depth >= MAX_GROUP_DEPTH"
                    @click="openAddSubgroup(activeGroup)"
                  />
                  <UDropdownMenu v-if="activeGroup.canManage" :items="groupManageMenu">
                    <UButton
                      size="sm"
                      color="neutral"
                      variant="outline"
                      icon="i-lucide-ellipsis"
                      :label="t('groups.groupActions')"
                    />
                  </UDropdownMenu>
                </div>
              </div>

              <div class="flex flex-wrap gap-2 border-t border-default pt-4">
                <UButton
                  v-for="tab in groupTabs"
                  :key="tab.id"
                  size="sm"
                  :icon="tab.icon"
                  :label="tab.label"
                  :color="activeTab === tab.id ? 'primary' : 'neutral'"
                  :variant="activeTab === tab.id ? 'soft' : 'ghost'"
                  @click="setTab(tab.id)"
                />
              </div>
            </div>
          </UCard>

          <template v-if="activeTab === 'projects'">
            <UCard v-if="!visibleProjects.length">
              <div class="space-y-3 py-6 text-center">
                <UIcon name="i-lucide-folder-open" class="mx-auto size-8 text-muted" />
                <p class="text-sm text-muted">
                  {{ t('groups.noProjectsInGroup') }}
                </p>
                <UButton
                  v-if="canCreateInActiveGroup"
                  color="primary"
                  icon="i-lucide-folder-plus"
                  :label="t('projects.newProject')"
                  @click="openCreateModal(activeGroup.id)"
                />
              </div>
            </UCard>
            <div v-else class="grid gap-4 md:grid-cols-2">
              <CmsProjectCard
                v-for="project in visibleProjects"
                :key="project.id"
                :project="project"
                :mutating="mutatingId === project.id"
                @soft-delete="handleSoftDelete"
                @restore="handleRestore"
                @hard-delete="hardDeleteTarget = $event"
              />
            </div>
          </template>

          <GroupMemberManager
            v-else-if="activeTab === 'members'"
            :group="activeGroup"
            :all-users="allUsers"
            :can-manage-users="cms.canManageUsers.value"
            @updated="handleMemberUpdated"
            @user-created="loadData"
            @edit-user="handleEditUser"
          />

          <template v-else>
            <UCard v-if="!activeSubgroups.length">
              <div class="space-y-3 py-6 text-center">
                <UIcon name="i-lucide-folder-tree" class="mx-auto size-8 text-muted" />
                <p class="text-sm text-muted">
                  {{ t('groups.noSubgroups') }}
                </p>
                <UButton
                  v-if="activeGroup.canManage && activeGroup.depth < MAX_GROUP_DEPTH"
                  color="primary"
                  variant="soft"
                  icon="i-lucide-folder-plus"
                  :label="t('groups.addSubgroup')"
                  @click="openAddSubgroup(activeGroup)"
                />
              </div>
            </UCard>
            <div v-else class="grid gap-4 md:grid-cols-2">
              <UCard
                v-for="sub in activeSubgroups"
                :key="sub.id"
                class="transition-colors hover:border-primary/40"
              >
                <div class="flex items-start justify-between gap-3">
                  <button
                    type="button"
                    class="min-w-0 flex-1 text-left"
                    @click="selectGroup(sub.id)"
                  >
                    <p class="truncate text-base font-semibold text-highlighted">
                      {{ sub.title }}
                    </p>
                    <p class="mt-1 text-xs text-muted">
                      {{ t('groups.subgroupSummary', { subgroups: sub.subgroupCount, projects: sub.projectCount }) }}
                    </p>
                  </button>
                  <div v-if="sub.canManage" class="flex shrink-0 items-center gap-1">
                    <UDropdownMenu
                      :items="[
                        { label: t('groups.moveGroup'), icon: 'i-lucide-folder-input', onSelect: () => openMove(sub) },
                        { label: t('groups.renameGroup'), icon: 'i-lucide-pencil', onSelect: () => openRename(sub) },
                        { label: t('groups.deleteGroup'), icon: 'i-lucide-trash-2', color: 'error', onSelect: () => openDelete(sub) },
                      ]"
                    >
                      <UButton
                        color="neutral"
                        variant="ghost"
                        size="xs"
                        icon="i-lucide-ellipsis-vertical"
                        :aria-label="t('groups.groupActions')"
                      />
                    </UDropdownMenu>
                  </div>
                </div>
              </UCard>
            </div>
          </template>
        </template>

        <template v-else>
          <UCard>
            <div class="flex flex-col gap-3 md:flex-row md:items-center">
              <UInput
                v-model="search"
                icon="i-lucide-search"
                :placeholder="t('projects.searchPlaceholder')"
                class="flex-1"
                clearable
              />
              <UButton
                v-if="cms.user.value"
                color="neutral"
                :variant="showDeleted ? 'soft' : 'outline'"
                icon="i-lucide-trash-2"
                :label="t('projects.showTrash')"
                @click="toggleTrash"
              />
            </div>
          </UCard>

          <UCard v-if="!visibleProjects.length">
            <div class="space-y-3 py-8 text-center">
              <UIcon name="i-lucide-folder-open" class="mx-auto size-8 text-muted" />
              <p class="text-sm text-muted">
                {{ search.trim() ? t('projects.emptyList') : (showDeleted ? t('workspaces.noTrashProjects') : t('workspaces.noProjects')) }}
              </p>
              <UButton
                v-if="creatableGroups.length && !search.trim() && !showDeleted"
                color="primary"
                icon="i-lucide-folder-plus"
                :label="t('projects.newProject')"
                @click="openCreateModal()"
              />
            </div>
          </UCard>

          <div v-else class="grid gap-4 md:grid-cols-2">
            <CmsProjectCard
              v-for="project in visibleProjects"
              :key="project.id"
              :project="project"
              :mutating="mutatingId === project.id"
              @soft-delete="handleSoftDelete"
              @restore="handleRestore"
              @hard-delete="hardDeleteTarget = $event"
            />
          </div>
        </template>
      </section>
    </div>

    <UModal
      v-model:open="createOpen"
      :title="t('projects.newProject')"
      :description="t('projects.createModalDescription')"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitCreate">
          <UFormField :label="t('groups.projectTitleLabel')">
            <UInput v-model="createForm.title" class="w-full" autofocus />
          </UFormField>

          <UFormField :label="t('projects.groupLabel')" :help="t('projects.groupSelectHint')">
            <USelect
              v-model="createForm.groupId"
              :items="createGroupOptions"
              value-key="value"
              label-key="label"
              :placeholder="t('projects.selectGroupPlaceholder')"
              class="w-full"
            />
          </UFormField>

          <UFormField :label="t('groups.projectDescriptionLabel')">
            <UTextarea v-model="createForm.description" class="w-full" />
          </UFormField>

          <UAlert v-if="createError" color="error" variant="subtle" :title="createError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          icon="i-lucide-folder-plus"
          :label="t('groups.create')"
          :loading="creating"
          :disabled="!createForm.title.trim() || !createForm.groupId"
          @click="submitCreate"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="hardDeleteOpen"
      :title="t('projects.permanentDeleteTitle')"
      :description="t('projects.permanentDeleteConfirm', { title: hardDeleteTarget?.title ?? '' })"
    >
      <template #body>
        <UAlert
          color="error"
          variant="subtle"
          icon="i-lucide-alert-triangle"
          :title="t('projects.permanentDeleteWarning')"
        />
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="error"
          icon="i-lucide-trash-2"
          :label="t('projects.permanentDelete')"
          :loading="mutatingId !== null && mutatingId === hardDeleteTarget?.id"
          @click="confirmHardDelete"
        />
      </template>
    </UModal>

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
  </div>
</template>
