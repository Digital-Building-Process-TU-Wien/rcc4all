<script setup lang="ts">
import type {
  CmsGroupDto,
  CmsGroupMembershipRole,
  CmsRole,
  CmsUserDto,
} from '../../shared/types/cms'

definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
const cms = useCms()
const { t, locale } = useI18n()
const toast = useToast()

const users = ref<CmsUserDto[]>([])
const groups = ref<CmsGroupDto[]>([])
const isLoading = ref(true)
const loadError = ref('')
const search = ref('')
const roleFilter = ref<'all' | CmsRole>('all')

const createOpen = ref(false)
const createForm = reactive({
  name: '',
  email: '',
  password: '',
  role: 'user' as CmsRole,
  groupId: undefined as number | undefined,
  membershipRole: 'member' as CmsGroupMembershipRole,
})
const creating = ref(false)
const createError = ref('')

const editOpen = ref(false)
const editTarget = ref<CmsUserDto | null>(null)
const editForm = reactive({
  name: '',
  email: '',
  password: '',
  role: 'user' as CmsRole,
})
const savingEdit = ref(false)
const editError = ref('')

const deleteTarget = ref<CmsUserDto | null>(null)
const deleteOpen = computed({
  get: () => deleteTarget.value !== null,
  set: (open: boolean) => {
    if (!open)
      deleteTarget.value = null
  },
})
const deleting = ref(false)
const deleteError = ref('')

const roleFilterOptions = computed(() => [
  { value: 'all' as const, label: t('users.allRoles') },
  { value: 'super-admin' as const, label: t('cms.roles.superAdmin') },
  { value: 'group-admin' as const, label: t('cms.roles.groupAdmin') },
  { value: 'user' as const, label: t('cms.roles.user') },
])

const roleOptions = computed(() => {
  const options: Array<{ value: CmsRole, label: string }> = [
    { value: 'user', label: t('cms.roles.user') },
    { value: 'group-admin', label: t('cms.roles.groupAdmin') },
  ]
  if (cms.isSuperAdmin.value)
    options.push({ value: 'super-admin', label: t('cms.roles.superAdmin') })
  return options
})

const manageableGroups = computed(() =>
  groups.value.filter(group => cms.isSuperAdmin.value || group.canManage),
)

const groupOptions = computed(() => [
  { value: 0, label: t('users.noGroup') },
  ...manageableGroups.value.map(group => ({ value: group.id, label: group.title })),
])

const membershipRoleOptions = computed(() => [
  { value: 'member' as const, label: t('groups.roleMember') },
  { value: 'admin' as const, label: t('groups.roleAdmin') },
])

const filteredUsers = computed(() => {
  const q = search.value.trim().toLowerCase()
  return users.value.filter((user) => {
    if (roleFilter.value !== 'all' && !user.roles.includes(roleFilter.value))
      return false
    if (!q)
      return true
    return (
      user.name.toLowerCase().includes(q)
      || user.email.toLowerCase().includes(q)
      || (user.memberships ?? []).some(m => m.groupTitle.toLowerCase().includes(q))
    )
  })
})

function roleLabel(role: string): string {
  return t(roleTranslationKey(role))
}

function roleColor(role: string): 'error' | 'primary' | 'neutral' {
  if (role === 'super-admin')
    return 'error'
  if (role === 'group-admin')
    return 'primary'
  return 'neutral'
}

function canEditUser(target: CmsUserDto): boolean {
  if (target.id === cms.user.value?.id)
    return false
  if (cms.isSuperAdmin.value)
    return true
  if (!cms.isGroupAdmin.value)
    return false
  return !target.roles.includes('super-admin') && !target.roles.includes('group-admin')
}

function formatDate(value: string): string {
  return formatCmsDate(value, locale.value)
}

async function loadData() {
  if (!cms.user.value || !cms.canManageUsers.value) {
    users.value = []
    isLoading.value = false
    return
  }
  isLoading.value = true
  loadError.value = ''
  try {
    const [fetchedUsers, fetchedGroups] = await Promise.all([
      cms.listUsers(),
      cms.listGroups().catch(() => []),
    ])
    users.value = fetchedUsers
    groups.value = fetchedGroups
    applyEditQuery()
  }
  catch (cause) {
    loadError.value = localizedCmsError(cause, t('cms.users.loadFailed'), t)
    users.value = []
  }
  finally {
    isLoading.value = false
  }
}

let editQueryApplied = false
function applyEditQuery() {
  const raw = route.query.edit
  const value = Array.isArray(raw) ? raw[0] : raw
  if (!value || editQueryApplied)
    return
  const parsed = Number(value)
  if (!Number.isInteger(parsed) || parsed <= 0)
    return
  const match = users.value.find(user => user.id === parsed)
  if (match && canEditUser(match)) {
    editQueryApplied = true
    startEdit(match)
  }
}

watch(
  [() => cms.user.value?.id, () => cms.sessionLoaded.value],
  () => {
    if (import.meta.server)
      return
    void loadData()
  },
  { immediate: true },
)

watch(
  () => route.query.edit,
  () => {
    editQueryApplied = false
    applyEditQuery()
  },
)

function openCreate() {
  createForm.name = ''
  createForm.email = ''
  createForm.password = ''
  createForm.role = 'user'
  createForm.groupId = undefined
  createForm.membershipRole = 'member'
  createError.value = ''
  createOpen.value = true
}

async function submitCreate() {
  createError.value = ''
  if (!createForm.name.trim() || !createForm.email.trim() || createForm.password.length < 4) {
    createError.value = t('cms.users.formValidationError')
    return
  }
  creating.value = true
  try {
    await cms.createUser({
      name: createForm.name.trim(),
      email: createForm.email.trim(),
      password: createForm.password,
      roles: [createForm.role],
      ...(createForm.groupId ? { groupId: createForm.groupId, membershipRole: createForm.membershipRole } : {}),
    })
    createOpen.value = false
    toast.add({ title: t('cms.users.createdToast'), color: 'success' })
    await loadData()
  }
  catch (cause) {
    createError.value = localizedCmsError(cause, t('cms.users.createFailed'), t)
  }
  finally {
    creating.value = false
  }
}

function startEdit(user: CmsUserDto) {
  editTarget.value = user
  editForm.name = user.name
  editForm.email = user.email
  editForm.password = ''
  editForm.role = primaryRole(user.roles)
  editError.value = ''
  editOpen.value = true
}

async function submitEdit() {
  const target = editTarget.value
  if (!target)
    return
  editError.value = ''
  if (!editForm.name.trim() || !editForm.email.trim()) {
    editError.value = t('cms.users.formValidationError')
    return
  }
  if (editForm.password && editForm.password.length < 4) {
    editError.value = t('cms.users.passwordTooShort')
    return
  }
  savingEdit.value = true
  try {
    await cms.updateUser(target.id, {
      name: editForm.name.trim(),
      email: editForm.email.trim(),
      ...(editForm.password ? { password: editForm.password } : {}),
      roles: [editForm.role],
    })
    editOpen.value = false
    toast.add({ title: t('cms.users.updatedToast'), color: 'success' })
    await loadData()
  }
  catch (cause) {
    editError.value = localizedCmsError(cause, t('cms.users.updateFailed'), t)
  }
  finally {
    savingEdit.value = false
  }
}

function requestDelete(user: CmsUserDto) {
  deleteTarget.value = user
  deleteError.value = ''
}

async function confirmDelete() {
  const target = deleteTarget.value
  if (!target)
    return
  deleting.value = true
  deleteError.value = ''
  try {
    await cms.deleteUser(target.id)
    deleteTarget.value = null
    toast.add({ title: t('cms.users.deletedToast'), description: target.email, color: 'success' })
    await loadData()
  }
  catch (cause) {
    deleteError.value = localizedCmsError(cause, t('cms.users.deleteFailed'), t)
  }
  finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="space-y-6">
    <UCard>
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="text-xs font-semibold uppercase tracking-widest text-muted">
            {{ t('nav.users') }}
          </p>
          <h1 class="mt-2 text-3xl font-semibold text-highlighted">
            {{ t('cms.users.directoryTitle') }}
          </h1>
          <p class="mt-2 max-w-2xl text-sm text-muted">
            {{ t('cms.users.directoryDescription') }}
          </p>
        </div>
        <UButton
          v-if="cms.canManageUsers.value && cms.user.value"
          color="primary"
          icon="i-lucide-user-plus"
          :label="t('cms.users.newUser')"
          @click="openCreate"
        />
      </div>
    </UCard>

    <UCard v-if="!cms.user.value">
      <div class="space-y-4 py-8 text-center">
        <UIcon name="i-lucide-lock" class="mx-auto size-8 text-muted" />
        <p class="text-sm text-muted">
          {{ t('cms.users.signInRequired') }}
        </p>
        <UButton
          :to="{ path: '/login', query: { redirect: route.fullPath } }"
          color="primary"
          icon="i-lucide-log-in"
          :label="t('nav.login')"
        />
      </div>
    </UCard>

    <UCard v-else-if="!cms.canManageUsers.value">
      <div class="space-y-4 py-8 text-center">
        <UIcon name="i-lucide-shield-off" class="mx-auto size-8 text-muted" />
        <p class="text-sm text-muted">
          {{ t('cms.users.permissionDenied') }}
        </p>
        <UButton
          to="/workspaces"
          color="primary"
          variant="soft"
          icon="i-lucide-folders"
          :label="t('nav.workspaces')"
        />
      </div>
    </UCard>

    <template v-else>
      <UCard>
        <div class="flex flex-col gap-3 md:flex-row md:items-center">
          <UInput
            v-model="search"
            icon="i-lucide-search"
            :placeholder="t('cms.users.searchPlaceholder')"
            class="flex-1"
            clearable
          />
          <USelect
            v-model="roleFilter"
            :items="roleFilterOptions"
            value-key="value"
            label-key="label"
            class="w-full md:w-48"
          />
        </div>
      </UCard>

      <div v-if="isLoading" class="flex items-center gap-2 py-8 text-sm text-muted">
        <UIcon name="i-lucide-loader" class="size-4 animate-spin" />
        {{ t('workflowFiles.loading') }}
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

      <UCard v-else-if="!filteredUsers.length">
        <div class="space-y-3 py-8 text-center">
          <UIcon name="i-lucide-users" class="mx-auto size-8 text-muted" />
          <p class="text-sm text-muted">
            {{ t('cms.users.noUsersFound') }}
          </p>
        </div>
      </UCard>

      <div v-else class="space-y-3">
        <UCard v-for="user in filteredUsers" :key="user.id">
          <div class="flex flex-wrap items-start justify-between gap-4">
            <div class="min-w-0 flex-1 space-y-2">
              <div class="flex flex-wrap items-center gap-2">
                <p class="truncate text-base font-semibold text-highlighted">
                  {{ user.name }}
                </p>
                <UBadge
                  v-for="role in user.roles"
                  :key="role"
                  :color="roleColor(role)"
                  variant="subtle"
                  size="sm"
                >
                  {{ roleLabel(role) }}
                </UBadge>
                <UBadge v-if="user.id === cms.user.value?.id" color="neutral" variant="outline" size="sm">
                  {{ t('users.youBadge') }}
                </UBadge>
              </div>
              <p class="truncate text-sm text-muted">
                {{ user.email }}
              </p>
              <div class="flex flex-wrap items-center gap-1.5 text-xs">
                <span class="text-muted">{{ t('users.membershipsLabel') }}:</span>
                <template v-if="user.memberships?.length">
                  <UBadge
                    v-for="membership in user.memberships"
                    :key="`${membership.groupId}-${membership.role}`"
                    color="neutral"
                    variant="subtle"
                    size="sm"
                  >
                    {{ membership.groupTitle }} · {{ membership.role === 'admin' ? t('groups.roleAdmin') : t('groups.roleMember') }}
                  </UBadge>
                </template>
                <span v-else class="text-muted">
                  {{ user.roles.includes('super-admin') ? t('users.superAdminAccessHint') : t('users.noMemberships') }}
                </span>
              </div>
              <p class="text-xs text-muted">
                {{ t('users.createdLabel') }} {{ formatDate(user.createdAt) }}
              </p>
            </div>

            <div class="flex shrink-0 flex-wrap items-center gap-2">
              <UButton
                v-if="canEditUser(user)"
                color="neutral"
                variant="outline"
                size="xs"
                icon="i-lucide-pencil"
                :label="t('cms.users.editUser')"
                @click="startEdit(user)"
              />
              <UButton
                v-if="cms.isSuperAdmin.value && user.id !== cms.user.value?.id"
                color="error"
                variant="ghost"
                size="xs"
                icon="i-lucide-trash-2"
                :label="t('cms.users.deleteUser')"
                :disabled="deleting"
                @click="requestDelete(user)"
              />
            </div>
          </div>
        </UCard>
      </div>
    </template>

    <UModal
      v-model:open="createOpen"
      :title="t('cms.users.newUser')"
      :description="t('cms.users.createDescription')"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitCreate">
          <UFormField :label="t('cms.users.nameLabel')" name="new-user-name">
            <UInput v-model="createForm.name" class="w-full" autofocus />
          </UFormField>
          <UFormField :label="t('cms.users.emailLabel')" name="new-user-email">
            <UInput v-model="createForm.email" type="email" class="w-full" />
          </UFormField>
          <UFormField :label="t('cms.users.passwordLabel')" :help="t('cms.users.passwordHint')" name="new-user-password">
            <UInput v-model="createForm.password" type="password" class="w-full" />
          </UFormField>
          <UFormField :label="t('cms.users.roleLabel')" :help="t('cms.users.roleHint')" name="new-user-role">
            <USelect
              v-model="createForm.role"
              :items="roleOptions"
              value-key="value"
              label-key="label"
              class="w-full"
            />
          </UFormField>
          <UFormField
            v-if="manageableGroups.length"
            :label="t('cms.users.assignGroupLabel')"
            :help="t('cms.users.assignGroupHint')"
          >
            <USelect
              v-model="createForm.groupId"
              :items="groupOptions"
              value-key="value"
              label-key="label"
              class="w-full"
            />
          </UFormField>
          <UFormField
            v-if="createForm.groupId"
            :label="t('groups.assignmentRole')"
          >
            <USelect
              v-model="createForm.membershipRole"
              :items="membershipRoleOptions"
              value-key="value"
              label-key="label"
              class="w-full"
            />
          </UFormField>
          <UAlert v-if="createError" color="error" variant="subtle" :title="createError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          :label="t('groups.create')"
          :loading="creating"
          :disabled="!createForm.name.trim() || !createForm.email.trim() || createForm.password.length < 4"
          @click="submitCreate"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="editOpen"
      :title="t('cms.users.editUser')"
      :description="editTarget?.email"
    >
      <template #body>
        <form class="space-y-4" @submit.prevent="submitEdit">
          <UFormField :label="t('cms.users.nameLabel')">
            <UInput v-model="editForm.name" class="w-full" autofocus />
          </UFormField>
          <UFormField :label="t('cms.users.emailLabel')">
            <UInput v-model="editForm.email" type="email" class="w-full" />
          </UFormField>
          <UFormField :label="t('cms.users.newPasswordOptional')" :help="t('cms.users.passwordHint')">
            <UInput v-model="editForm.password" type="password" class="w-full" />
          </UFormField>
          <UFormField :label="t('cms.users.roleLabel')" :help="t('cms.users.roleHint')">
            <USelect
              v-model="editForm.role"
              :items="roleOptions"
              value-key="value"
              label-key="label"
              class="w-full"
            />
          </UFormField>
          <UAlert v-if="editError" color="error" variant="subtle" :title="editError" />
        </form>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="primary"
          :label="t('groups.save')"
          :loading="savingEdit"
          :disabled="!editForm.name.trim() || !editForm.email.trim()"
          @click="submitEdit"
        />
      </template>
    </UModal>

    <UModal
      v-model:open="deleteOpen"
      :title="t('cms.users.deleteUser')"
      :description="t('cms.users.deleteConfirm', { name: deleteTarget?.name ?? '' })"
    >
      <template #body>
        <div class="space-y-3">
          <UAlert
            color="error"
            variant="subtle"
            icon="i-lucide-alert-triangle"
            :title="t('cms.users.deleteWarningTitle')"
            :description="t('cms.users.deleteWarningDescription', { email: deleteTarget?.email ?? '' })"
          />
          <UAlert v-if="deleteError" color="error" variant="subtle" :title="deleteError" />
        </div>
      </template>
      <template #footer="{ close }">
        <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
        <UButton
          color="error"
          icon="i-lucide-trash-2"
          :label="t('cms.users.deleteUser')"
          :loading="deleting"
          @click="confirmDelete"
        />
      </template>
    </UModal>
  </div>
</template>
