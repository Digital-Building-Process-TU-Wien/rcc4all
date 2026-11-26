<script setup lang="ts">
import type { CmsRole, CmsUserDto } from '../../shared/types/cms'
import { getCmsErrorMessage } from '../adapters/http-cms-adapter'

interface Props {
  open: boolean
  users: CmsUserDto[]
  initialEditUser?: CmsUserDto | null
}

const props = withDefaults(defineProps<Props>(), {
  initialEditUser: null,
})

const emit = defineEmits<{
  'update:open': [value: boolean]
  'changed': []
}>()

const cms = useCms()
const { t } = useI18n()
const toast = useToast()

const isOpen = computed({
  get: () => props.open,
  set: (value: boolean) => emit('update:open', value),
})

const search = ref('')
const showCreateForm = ref(false)
const editingUser = ref<CmsUserDto | null>(null)
const saving = ref(false)
const errorMessage = ref('')

const createForm = reactive({
  name: '',
  email: '',
  password: '',
  role: 'user' as CmsRole,
})

const editForm = reactive({
  name: '',
  email: '',
  password: '',
  role: 'user' as CmsRole,
})

const availableRoleOptions = computed(() => {
  const options: Array<{ value: CmsRole, label: string }> = [
    { value: 'user', label: t('cms.roles.user') },
    { value: 'group-admin', label: t('cms.roles.groupAdmin') },
  ]
  if (cms.isSuperAdmin.value) {
    options.push({ value: 'super-admin', label: t('cms.roles.superAdmin') })
  }
  return options
})

const filteredUsers = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q)
    return props.users
  return props.users.filter(user =>
    user.name.toLowerCase().includes(q) || user.email.toLowerCase().includes(q),
  )
})

function primaryRole(user: CmsUserDto): CmsRole {
  if (user.roles.includes('super-admin'))
    return 'super-admin'
  if (user.roles.includes('group-admin'))
    return 'group-admin'
  return 'user'
}

function roleLabel(role: CmsRole): string {
  if (role === 'super-admin')
    return t('cms.roles.superAdmin')
  if (role === 'group-admin')
    return t('cms.roles.groupAdmin')
  return t('cms.roles.user')
}

function canEditUser(target: CmsUserDto): boolean {
  if (cms.isSuperAdmin.value)
    return true
  if (cms.user.value?.id === target.id)
    return true
  if (!cms.isGroupAdmin.value)
    return false
  return !target.roles.includes('super-admin') && !target.roles.includes('group-admin')
}

function startEdit(user: CmsUserDto) {
  showCreateForm.value = false
  editingUser.value = user
  editForm.name = user.name
  editForm.email = user.email
  editForm.password = ''
  editForm.role = primaryRole(user)
  errorMessage.value = ''
}

function cancelEdit() {
  editingUser.value = null
  errorMessage.value = ''
}

function openCreate() {
  editingUser.value = null
  createForm.name = ''
  createForm.email = ''
  createForm.password = ''
  createForm.role = 'user'
  errorMessage.value = ''
  showCreateForm.value = true
}

watch(
  () => [props.open, props.initialEditUser?.id],
  () => {
    if (!props.open)
      return
    errorMessage.value = ''
    if (props.initialEditUser) {
      startEdit(props.initialEditUser)
    }
    else {
      editingUser.value = null
      showCreateForm.value = false
    }
  },
  { immediate: true },
)

async function submitCreate() {
  errorMessage.value = ''
  if (!createForm.name.trim() || !createForm.email.trim() || createForm.password.length < 4) {
    errorMessage.value = t('cms.users.formValidationError')
    return
  }

  saving.value = true
  try {
    await cms.createUser({
      name: createForm.name.trim(),
      email: createForm.email.trim(),
      password: createForm.password,
      roles: [createForm.role],
    })
    showCreateForm.value = false
    toast.add({ title: t('cms.users.createdToast'), color: 'success' })
    emit('changed')
  }
  catch (cause) {
    errorMessage.value = getCmsErrorMessage(cause, t('cms.users.createFailed'))
  }
  finally {
    saving.value = false
  }
}

async function submitEdit() {
  if (!editingUser.value)
    return
  errorMessage.value = ''

  saving.value = true
  try {
    await cms.updateUser(editingUser.value.id, {
      name: editForm.name.trim(),
      email: editForm.email.trim(),
      ...(editForm.password ? { password: editForm.password } : {}),
      roles: [editForm.role],
    })
    editingUser.value = null
    toast.add({ title: t('cms.users.updatedToast'), color: 'success' })
    emit('changed')
  }
  catch (cause) {
    errorMessage.value = getCmsErrorMessage(cause, t('cms.users.updateFailed'))
  }
  finally {
    saving.value = false
  }
}

async function handleDelete(target: CmsUserDto) {
  saving.value = true
  errorMessage.value = ''
  try {
    await cms.deleteUser(target.id)
    if (editingUser.value?.id === target.id)
      editingUser.value = null
    toast.add({ title: t('cms.users.deletedToast'), description: target.email, color: 'success' })
    emit('changed')
  }
  catch (cause) {
    errorMessage.value = getCmsErrorMessage(cause, t('cms.users.deleteFailed'))
  }
  finally {
    saving.value = false
  }
}
</script>

<template>
  <USlideover
    v-model:open="isOpen"
    :title="t('cms.users.directoryTitle')"
    :description="t('cms.users.directoryDescription')"
  >
    <template #body>
      <div class="space-y-4">
        <div class="flex items-center gap-2">
          <UInput
            v-model="search"
            icon="i-lucide-search"
            :placeholder="t('cms.users.searchPlaceholder')"
            class="flex-1"
            clearable
          />
          <UButton
            color="primary"
            icon="i-lucide-user-plus"
            :label="t('cms.users.newUser')"
            @click="openCreate"
          />
        </div>

        <UAlert v-if="errorMessage" color="error" variant="subtle" :title="errorMessage" />

        <UCard v-if="showCreateForm" class="border-primary/30 bg-elevated/60">
          <h3 class="text-sm font-semibold text-highlighted">
            {{ t('cms.users.newUser') }}
          </h3>
          <form class="mt-3 space-y-3" @submit.prevent="submitCreate">
            <UFormField :label="t('cms.users.nameLabel')">
              <UInput v-model="createForm.name" class="w-full" />
            </UFormField>
            <UFormField :label="t('cms.users.emailLabel')">
              <UInput v-model="createForm.email" type="email" class="w-full" />
            </UFormField>
            <UFormField :label="t('cms.users.passwordLabel')">
              <UInput v-model="createForm.password" type="password" class="w-full" />
            </UFormField>
            <UFormField :label="t('cms.users.roleLabel')">
              <USelect
                v-model="createForm.role"
                :items="availableRoleOptions"
                value-key="value"
                label-key="label"
                class="w-full"
              />
            </UFormField>
            <div class="flex justify-end gap-2">
              <UButton color="neutral" variant="outline" size="sm" :label="t('groups.cancel')" @click="showCreateForm = false" />
              <UButton type="submit" color="primary" size="sm" :label="t('groups.create')" :loading="saving" />
            </div>
          </form>
        </UCard>

        <UCard v-if="editingUser" class="border-primary/30 bg-elevated/60">
          <h3 class="text-sm font-semibold text-highlighted">
            {{ t('cms.users.editUser') }}: {{ editingUser.name }}
          </h3>
          <form class="mt-3 space-y-3" @submit.prevent="submitEdit">
            <UFormField :label="t('cms.users.nameLabel')">
              <UInput v-model="editForm.name" class="w-full" />
            </UFormField>
            <UFormField :label="t('cms.users.emailLabel')">
              <UInput v-model="editForm.email" type="email" class="w-full" />
            </UFormField>
            <UFormField :label="t('cms.users.newPasswordOptional')">
              <UInput v-model="editForm.password" type="password" class="w-full" />
            </UFormField>
            <UFormField :label="t('cms.users.roleLabel')">
              <USelect
                v-model="editForm.role"
                :items="availableRoleOptions"
                value-key="value"
                label-key="label"
                class="w-full"
              />
            </UFormField>
            <div class="flex justify-end gap-2">
              <UButton color="neutral" variant="outline" size="sm" :label="t('groups.cancel')" @click="cancelEdit" />
              <UButton type="submit" color="primary" size="sm" :label="t('groups.save')" :loading="saving" />
            </div>
          </form>
        </UCard>

        <div class="space-y-2">
          <div
            v-for="item in filteredUsers"
            :key="item.id"
            class="flex items-center justify-between gap-2 rounded-xl border border-default bg-default px-3 py-2.5"
          >
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <p class="truncate text-sm font-medium text-highlighted">
                  {{ item.name }}
                </p>
                <UBadge
                  :color="primaryRole(item) === 'super-admin' ? 'error' : primaryRole(item) === 'group-admin' ? 'primary' : 'neutral'"
                  variant="subtle"
                  size="xs"
                >
                  {{ roleLabel(primaryRole(item)) }}
                </UBadge>
              </div>
              <p class="truncate text-xs text-muted">
                {{ item.email }}
              </p>
            </div>
            <div class="flex shrink-0 items-center gap-1">
              <UButton
                v-if="canEditUser(item)"
                color="neutral"
                variant="ghost"
                size="xs"
                icon="i-lucide-pencil"
                :title="t('cms.users.editUser')"
                @click="startEdit(item)"
              />
              <UButton
                v-if="cms.isSuperAdmin.value && cms.user.value?.id !== item.id"
                color="error"
                variant="ghost"
                size="xs"
                icon="i-lucide-trash-2"
                :title="t('cms.users.deleteUser')"
                :disabled="saving"
                @click="handleDelete(item)"
              />
            </div>
          </div>

          <p v-if="!filteredUsers.length" class="py-6 text-center text-sm text-muted">
            {{ t('cms.users.noUsersFound') }}
          </p>
        </div>
      </div>
    </template>
  </USlideover>
</template>
