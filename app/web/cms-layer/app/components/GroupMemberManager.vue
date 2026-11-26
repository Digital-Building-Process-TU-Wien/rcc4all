<script setup lang="ts">
import type { CmsGroupDto, CmsGroupMembershipRole, CmsUserDto } from '../../shared/types/cms'
import { getCmsErrorMessage } from '../adapters/http-cms-adapter'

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
  if (cms.isSuperAdmin.value)
    return true
  if (!cms.isGroupAdmin.value)
    return false
  return !target.roles.includes('super-admin') && !target.roles.includes('group-admin')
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
    actionError.value = getCmsErrorMessage(cause, t('groups.memberUpdateFailed'))
  }
  finally {
    mutating.value = false
  }
}

async function removeMember(userId: number, role: CmsGroupMembershipRole) {
  mutating.value = true
  actionError.value = ''
  try {
    const updated = await cms.removeGroupMember(props.group.id, userId, role)
    emit('updated', updated)
    toast.add({ title: t('groups.memberRemovedToast'), color: 'success' })
  }
  catch (cause) {
    actionError.value = getCmsErrorMessage(cause, t('groups.memberUpdateFailed'))
  }
  finally {
    mutating.value = false
  }
}

async function promoteToAdmin(userId: number) {
  mutating.value = true
  actionError.value = ''
  try {
    const updated = await cms.addGroupMember(props.group.id, userId, 'admin')
    emit('updated', updated)
    toast.add({ title: t('groups.memberPromotedToast'), color: 'success' })
  }
  catch (cause) {
    actionError.value = getCmsErrorMessage(cause, t('groups.memberUpdateFailed'))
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
    createUserError.value = getCmsErrorMessage(cause, t('cms.users.createFailed'))
  }
  finally {
    creatingUser.value = false
  }
}
</script>

<template>
  <div class="space-y-6">
    <UCard v-if="group.canManage" class="bg-elevated/60">
      <div class="space-y-3">
        <div class="grid gap-3 sm:grid-cols-3">
          <UFormField :label="t('groups.assignExistingUser')" class="sm:col-span-2">
            <USelectMenu
              v-model="selectedUserId"
              :items="candidateUsers"
              value-key="value"
              label-key="label"
              :placeholder="t('groups.selectUserPlaceholder')"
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

    <div class="grid gap-4 lg:grid-cols-2">
      <UCard>
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold uppercase tracking-wider text-muted">
            {{ t('groups.directAdmins') }}
          </h3>
          <UBadge color="primary" variant="subtle" size="xs">
            {{ group.admins.length }}
          </UBadge>
        </div>

        <div v-if="group.admins.length" class="mt-3 space-y-2">
          <div
            v-for="admin in group.admins"
            :key="admin.id"
            class="flex items-center justify-between gap-2 rounded-xl border border-default bg-default px-3 py-2"
          >
            <div class="min-w-0">
              <p class="truncate text-sm font-medium text-highlighted">
                {{ admin.name }}
              </p>
              <p class="truncate text-xs text-muted">
                {{ admin.email }}
              </p>
            </div>
            <div class="flex shrink-0 items-center gap-1">
              <UButton
                v-if="group.canManage"
                color="neutral"
                variant="ghost"
                size="xs"
                icon="i-lucide-user-minus"
                :title="t('groups.removeAdmin')"
                :disabled="mutating"
                @click="removeMember(admin.id, 'admin')"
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
              class="flex items-center justify-between gap-2 rounded-xl border border-dashed border-default bg-elevated/40 px-3 py-2"
            >
              <div class="min-w-0">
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
        </div>
      </UCard>

      <UCard>
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold uppercase tracking-wider text-muted">
            {{ t('groups.members') }}
          </h3>
          <UBadge color="neutral" variant="subtle" size="xs">
            {{ group.users.length }}
          </UBadge>
        </div>

        <div v-if="group.users.length" class="mt-3 space-y-2">
          <div
            v-for="member in group.users"
            :key="member.id"
            class="flex items-center justify-between gap-2 rounded-xl border border-default bg-default px-3 py-2"
          >
            <div class="min-w-0">
              <p class="truncate text-sm font-medium text-highlighted">
                {{ member.name }}
              </p>
              <p class="truncate text-xs text-muted">
                {{ member.email }}
              </p>
            </div>
            <div v-if="group.canManage" class="flex shrink-0 items-center gap-1">
              <UButton
                v-if="!directAdminIds.has(member.id)"
                color="primary"
                variant="ghost"
                size="xs"
                icon="i-lucide-shield-plus"
                :title="t('groups.promoteToAdmin')"
                :disabled="mutating"
                @click="promoteToAdmin(member.id)"
              />
              <UButton
                v-if="canEditTargetUser(member)"
                color="neutral"
                variant="ghost"
                size="xs"
                icon="i-lucide-pencil"
                :title="t('cms.users.editUser')"
                @click="emit('editUser', member)"
              />
              <UButton
                color="error"
                variant="ghost"
                size="xs"
                icon="i-lucide-user-minus"
                :title="t('groups.removeMember')"
                :disabled="mutating"
                @click="removeMember(member.id, 'member')"
              />
            </div>
          </div>
        </div>
        <p v-else class="mt-3 text-sm text-muted">
          {{ t('groups.noUsers') }}
        </p>
      </UCard>
    </div>
  </div>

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
