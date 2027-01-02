<script setup lang="ts">
import type { CmsGroupDto, CmsGroupMembershipRole, CmsUserDto } from '../../shared/types/cms'

interface Props {
  group: CmsGroupDto
  allUsers: CmsUserDto[]
  canManageUsers: boolean
}

const props = defineProps<Props>()

const emit = defineEmits<{
  updated: [group: CmsGroupDto]
  userCreated: []
  editUser: [user: CmsUserDto]
}>()

const cms = useCms()
const { t } = useI18n()
const toast = useToast()

const selectedUserId = ref<number | undefined>(undefined)
const selectedRole = ref<CmsGroupMembershipRole>('member')
const mutating = ref(false)
const actionError = ref('')

const confirmTarget = ref<{
  user: CmsUserDto
  action: 'remove-admin' | 'remove-member' | 'promote'
} | null>(null)
const confirmOpen = computed({
  get: () => confirmTarget.value !== null,
  set: (open: boolean) => {
    if (!open)
      confirmTarget.value = null
  },
})

const confirmTitle = computed(() => {
  const target = confirmTarget.value
  if (!target)
    return ''
  if (target.action === 'remove-admin')
    return t('groups.confirmRemoveAdminTitle')
  if (target.action === 'remove-member')
    return t('groups.confirmRemoveMemberTitle')
  return t('groups.confirmPromoteTitle')
})

const confirmDescription = computed(() => {
  const target = confirmTarget.value
  if (!target)
    return ''
  const name = target.user.name
  const group = props.group.title
  if (target.action === 'remove-admin')
    return t('groups.confirmRemoveAdminDescription', { name, group })
  if (target.action === 'remove-member')
    return t('groups.confirmRemoveMemberDescription', { name, group })
  return t('groups.confirmPromoteDescription', { name, group })
})

// Inline "Create & Assign New User" modal state
const createModalOpen = ref(false)
const creatingUser = ref(false)
const createUserError = ref('')
const newUserForm = reactive({
  name: '',
  email: '',
  password: '',
  membershipRole: 'member' as CmsGroupMembershipRole,
})

const directAdminIds = computed(() => new Set(props.group.admins.map(u => u.id)))
const directMemberIds = computed(() => new Set(props.group.users.map(u => u.id)))

const candidateUsers = computed(() => {
  const takenSet = selectedRole.value === 'admin' ? directAdminIds.value : directMemberIds.value
  return props.allUsers
    .filter(user => !takenSet.has(user.id))
    // Super-admins already have implicit access and cannot be explicit group members.
    .filter(user => !user.roles.includes('super-admin'))
    .map(user => ({
      value: user.id,
      label: `${user.name} (${user.email})`,
    }))
})

const roleOptions = computed(() => [
  { value: 'member' as const, label: t('groups.roleMember') },
  { value: 'admin' as const, label: t('groups.roleAdmin') },
])

watch([() => props.group.id, selectedRole], () => {
  selectedUserId.value = undefined
  actionError.value = ''
})

function canEditTargetUser(target: CmsUserDto): boolean {
  if (target.roles.includes('super-admin'))
    return false
  if (cms.isSuperAdmin.value)
    return true
  if (!cms.isGroupAdmin.value)
    return false
  return !target.roles.includes('group-admin')
}

async function assignSelectedUser() {
  if (!selectedUserId.value)
    return

  mutating.value = true
  actionError.value = ''
  try {
    const updated = await cms.addGroupMember(props.group.id, selectedUserId.value, selectedRole.value)
    selectedUserId.value = undefined
    emit('updated', updated)
    toast.add({ title: t('groups.memberAddedToast'), color: 'success' })
  }
  catch (cause) {
    actionError.value = localizedCmsError(cause, t('groups.memberUpdateFailed'), t)
  }
  finally {
    mutating.value = false
  }
}

function requestRemoveAdmin(admin: CmsUserDto) {
  confirmTarget.value = { user: admin, action: 'remove-admin' }
}

function requestRemoveMember(member: CmsUserDto) {
  confirmTarget.value = { user: member, action: 'remove-member' }
}

function requestPromote(member: CmsUserDto) {
  confirmTarget.value = { user: member, action: 'promote' }
}

async function runConfirmedAction() {
  const target = confirmTarget.value
  if (!target)
    return
  mutating.value = true
  actionError.value = ''
  try {
    let updated: CmsGroupDto
    if (target.action === 'remove-admin') {
      updated = await cms.removeGroupMember(props.group.id, target.user.id, 'admin')
      toast.add({ title: t('groups.memberRemovedToast'), color: 'success' })
    }
    else if (target.action === 'remove-member') {
      updated = await cms.removeGroupMember(props.group.id, target.user.id, 'member')
      toast.add({ title: t('groups.memberRemovedToast'), color: 'success' })
    }
    else {
      updated = await cms.addGroupMember(props.group.id, target.user.id, 'admin')
      toast.add({ title: t('groups.memberPromotedToast'), color: 'success' })
    }
    confirmTarget.value = null
    emit('updated', updated)
  }
  catch (cause) {
    confirmTarget.value = null
    actionError.value = localizedCmsError(cause, t('groups.memberUpdateFailed'), t)
  }
  finally {
    mutating.value = false
  }
}

function openCreateAndAssign() {
  newUserForm.name = ''
  newUserForm.email = ''
  newUserForm.password = ''
  newUserForm.membershipRole = 'member'
  createUserError.value = ''
  createModalOpen.value = true
}

async function submitCreateAndAssign() {
  createUserError.value = ''
  if (!newUserForm.name.trim() || !newUserForm.email.trim() || newUserForm.password.length < 4) {
    createUserError.value = t('cms.users.formValidationError')
    return
  }

  creatingUser.value = true
  try {
    await cms.createUser({
      name: newUserForm.name.trim(),
      email: newUserForm.email.trim(),
      password: newUserForm.password,
      roles: [newUserForm.membershipRole === 'admin' ? 'group-admin' : 'user'],
      groupId: props.group.id,
      membershipRole: newUserForm.membershipRole,
    })
    createModalOpen.value = false
    emit('userCreated')
    toast.add({ title: t('cms.users.createdAndAssignedToast'), color: 'success' })
  }
  catch (cause) {
    createUserError.value = localizedCmsError(cause, t('cms.users.createFailed'), t)
  }
  finally {
    creatingUser.value = false
  }
}
</script>

<template>
  <div class="space-y-4">
    <UCard v-if="group.canManage" class="bg-elevated/60">
      <div class="space-y-3">
        <div class="grid gap-3 md:grid-cols-3">
          <UFormField :label="t('groups.assignExistingUser')" class="md:col-span-2">
            <USelectMenu
              v-model="selectedUserId"
              :items="candidateUsers"
              value-key="value"
              label-key="label"
              :placeholder="t('groups.selectUserPlaceholder')"
              :search-input="{ placeholder: t('groups.searchUsersPlaceholder') }"
              class="w-full"
            />
          </UFormField>

          <UFormField :label="t('groups.assignmentRole')">
            <USelect
              v-model="selectedRole"
              :items="roleOptions"
              value-key="value"
              label-key="label"
              class="w-full"
            />
          </UFormField>
        </div>

        <p v-if="!candidateUsers.length" class="text-xs text-muted">
          {{ t('groups.noCandidateUsers') }}
        </p>

        <div class="flex flex-wrap items-center justify-end gap-2">
          <UButton
            v-if="canManageUsers"
            color="neutral"
            variant="outline"
            icon="i-lucide-plus"
            :label="t('groups.createAndAssign')"
            @click="openCreateAndAssign"
          />
          <UButton
            color="primary"
            icon="i-lucide-user-plus"
            :label="t('groups.assignButton')"
            :loading="mutating"
            :disabled="!selectedUserId"
            @click="assignSelectedUser"
          />
        </div>
      </div>

      <UAlert v-if="actionError" class="mt-3" color="error" variant="subtle" :title="actionError" />
    </UCard>

    <UAlert v-else-if="actionError" color="error" variant="subtle" :title="actionError" />

    <UCard>
      <div class="flex items-center justify-between gap-2">
        <div>
          <h3 class="text-sm font-semibold uppercase tracking-wider text-muted">
            {{ t('groups.directAdmins') }}
          </h3>
          <p class="mt-0.5 text-xs text-muted">
            {{ t('groups.directAdminsHint') }}
          </p>
        </div>
        <UBadge color="primary" variant="subtle" size="xs">
          {{ group.admins.length }}
        </UBadge>
      </div>

      <div v-if="group.admins.length" class="mt-3 space-y-2">
        <div
          v-for="admin in group.admins"
          :key="admin.id"
          class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-default bg-default px-3 py-2"
        >
          <div class="min-w-0 flex-1">
            <p class="truncate text-sm font-medium text-highlighted">
              {{ admin.name }}
            </p>
            <p class="truncate text-xs text-muted">
              {{ admin.email }}
            </p>
          </div>
          <div v-if="group.canManage" class="flex shrink-0 items-center gap-1">
            <UButton
              color="error"
              variant="ghost"
              size="xs"
              icon="i-lucide-user-minus"
              :label="t('groups.removeAdmin')"
              :disabled="mutating"
              @click="requestRemoveAdmin(admin)"
            />
          </div>
        </div>
      </div>
      <p v-else class="mt-3 text-sm text-muted">
        {{ t('groups.noAdmins') }}
      </p>

      <div v-if="group.inheritedAdmins.length" class="mt-5 border-t border-default pt-4">
        <h4 class="text-xs font-semibold uppercase tracking-wider text-muted">
          {{ t('groups.inheritedAdmins') }}
        </h4>
        <div class="mt-2 space-y-2">
          <div
            v-for="item in group.inheritedAdmins"
            :key="`${item.fromGroupId}-${item.user.id}`"
            class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-dashed border-default bg-elevated/40 px-3 py-2"
          >
            <div class="min-w-0 flex-1">
              <p class="truncate text-sm font-medium text-default">
                {{ item.user.name }}
              </p>
              <p class="truncate text-xs text-muted">
                {{ item.user.email }}
              </p>
            </div>
            <UBadge color="neutral" variant="soft" size="xs" class="shrink-0">
              {{ t('groups.inheritedFrom', { group: item.fromGroupTitle }) }}
            </UBadge>
          </div>
        </div>
        <p class="mt-2 text-xs text-muted">
          {{ t('groups.inheritedAdminsHint') }}
        </p>
      </div>
    </UCard>

    <UCard>
      <div class="flex items-center justify-between gap-2">
        <div>
          <h3 class="text-sm font-semibold uppercase tracking-wider text-muted">
            {{ t('groups.members') }}
          </h3>
          <p class="mt-0.5 text-xs text-muted">
            {{ t('groups.membersHint') }}
          </p>
        </div>
        <UBadge color="neutral" variant="subtle" size="xs">
          {{ group.users.length }}
        </UBadge>
      </div>

      <div v-if="group.users.length" class="mt-3 space-y-2">
        <div
          v-for="member in group.users"
          :key="member.id"
          class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-default bg-default px-3 py-2"
        >
          <div class="min-w-0 flex-1">
            <p class="truncate text-sm font-medium text-highlighted">
              {{ member.name }}
            </p>
            <p class="truncate text-xs text-muted">
              {{ member.email }}
            </p>
          </div>
          <div v-if="group.canManage" class="flex shrink-0 flex-wrap items-center gap-1">
            <UButton
              v-if="!directAdminIds.has(member.id)"
              color="primary"
              variant="ghost"
              size="xs"
              icon="i-lucide-shield-plus"
              :label="t('groups.promoteToAdmin')"
              :disabled="mutating"
              @click="requestPromote(member)"
            />
            <UButton
              v-if="canEditTargetUser(member)"
              color="neutral"
              variant="ghost"
              size="xs"
              icon="i-lucide-pencil"
              :label="t('cms.users.editUser')"
              @click="emit('editUser', member)"
            />
            <UButton
              color="error"
              variant="ghost"
              size="xs"
              icon="i-lucide-user-minus"
              :label="t('groups.removeMember')"
              :disabled="mutating"
              @click="requestRemoveMember(member)"
            />
          </div>
        </div>
      </div>
      <p v-else class="mt-3 text-sm text-muted">
        {{ t('groups.noUsers') }}
      </p>
    </UCard>
  </div>

  <UModal
    v-model:open="confirmOpen"
    :title="confirmTitle"
    :description="confirmDescription"
  >
    <template #body>
      <UAlert
        v-if="confirmTarget?.action !== 'promote'"
        color="warning"
        variant="subtle"
        icon="i-lucide-alert-triangle"
        :title="t('groups.removeConfirmWarning')"
      />
      <UAlert
        v-else
        color="info"
        variant="subtle"
        icon="i-lucide-shield-check"
        :title="t('groups.promoteConfirmHint')"
      />
    </template>
    <template #footer="{ close }">
      <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
      <UButton
        :color="confirmTarget?.action === 'promote' ? 'primary' : 'error'"
        :icon="confirmTarget?.action === 'promote' ? 'i-lucide-shield-plus' : 'i-lucide-user-minus'"
        :label="confirmTarget?.action === 'promote' ? t('groups.promoteToAdmin') : t('groups.removeMember')"
        :loading="mutating"
        @click="runConfirmedAction"
      />
    </template>
  </UModal>

  <UModal
    v-model:open="createModalOpen"
    :title="t('groups.createAndAssignTitle')"
    :description="t('groups.createAndAssignDescription', { group: group.title })"
  >
    <template #body>
      <form class="space-y-4" @submit.prevent="submitCreateAndAssign">
        <UFormField :label="t('cms.users.nameLabel')" name="new-user-name">
          <UInput v-model="newUserForm.name" class="w-full" />
        </UFormField>

        <UFormField :label="t('cms.users.emailLabel')" name="new-user-email">
          <UInput v-model="newUserForm.email" type="email" class="w-full" />
        </UFormField>

        <UFormField :label="t('cms.users.passwordLabel')" name="new-user-password">
          <UInput v-model="newUserForm.password" type="password" class="w-full" />
        </UFormField>

        <UFormField :label="t('groups.assignmentRole')" name="new-user-role">
          <USelect
            v-model="newUserForm.membershipRole"
            :items="roleOptions"
            value-key="value"
            label-key="label"
            class="w-full"
          />
        </UFormField>

        <UAlert v-if="createUserError" color="error" variant="subtle" :title="createUserError" />
      </form>
    </template>
    <template #footer="{ close }">
      <UButton color="neutral" variant="outline" :label="t('groups.cancel')" @click="close" />
      <UButton
        color="primary"
        :label="t('groups.createAndAssign')"
        :loading="creatingUser"
        @click="submitCreateAndAssign"
      />
    </template>
  </UModal>
</template>
