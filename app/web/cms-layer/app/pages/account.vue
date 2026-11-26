<script setup lang="ts">
import { getCmsErrorMessage } from '../adapters/http-cms-adapter'

definePageMeta({
  middleware: ['cms-enabled'],
})

const cms = useCms()
const { t } = useI18n()
const toast = useToast()

const profileForm = reactive({
  name: cms.user.value?.name ?? '',
  email: cms.user.value?.email ?? '',
})

const passwordForm = reactive({
  currentPassword: '',
  newPassword: '',
  confirmPassword: '',
})

const savingProfile = ref(false)
const profileError = ref('')
const savingPassword = ref(false)
const passwordError = ref('')

watch(
  () => cms.user.value,
  (current) => {
    if (current) {
      profileForm.name = current.name
      profileForm.email = current.email
    }
  },
  { immediate: true },
)

function roleLabel(role: string): string {
  if (role === 'super-admin')
    return t('cms.roles.superAdmin')
  if (role === 'group-admin')
    return t('cms.roles.groupAdmin')
  return t('cms.roles.user')
}

async function saveProfile() {
  profileError.value = ''
  if (!profileForm.name.trim() || !profileForm.email.trim()) {
    profileError.value = t('account.profileValidationError')
    return
  }

  savingProfile.value = true
  try {
    await cms.updateAccount({
      name: profileForm.name.trim(),
      email: profileForm.email.trim(),
    })
    toast.add({
      title: t('account.profileSaved'),
      color: 'success',
    })
  }
  catch (cause) {
    profileError.value = getCmsErrorMessage(cause, t('account.profileSaveFailed'))
  }
  finally {
    savingProfile.value = false
  }
}

async function changePassword() {
  passwordError.value = ''
  if (!passwordForm.currentPassword || !passwordForm.newPassword) {
    passwordError.value = t('account.passwordFieldsRequired')
    return
  }
  if (passwordForm.newPassword.length < 4) {
    passwordError.value = t('account.passwordTooShort')
    return
  }
  if (passwordForm.newPassword !== passwordForm.confirmPassword) {
    passwordError.value = t('account.passwordMismatch')
    return
  }

  savingPassword.value = true
  try {
    await cms.updateAccount({
      currentPassword: passwordForm.currentPassword,
      newPassword: passwordForm.newPassword,
    })
    passwordForm.currentPassword = ''
    passwordForm.newPassword = ''
    passwordForm.confirmPassword = ''
    toast.add({
      title: t('account.passwordSaved'),
      color: 'success',
    })
  }
  catch (cause) {
    passwordError.value = getCmsErrorMessage(cause, t('account.passwordSaveFailed'))
  }
  finally {
    savingPassword.value = false
  }
}
</script>

<template>
  <div v-if="!cms.user.value" class="mx-auto max-w-lg py-12 text-center">
    <UCard>
      <div class="space-y-4">
        <UIcon name="i-lucide-lock" class="mx-auto size-8 text-muted" />
        <p class="text-sm text-muted">
          {{ t('account.signInRequired') }}
        </p>
        <UButton to="/login" color="primary">
          {{ t('nav.login') }}
        </UButton>
      </div>
    </UCard>
  </div>

  <div v-else class="space-y-8">
    <UCard>
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="text-xs font-semibold uppercase tracking-widest text-muted">
            {{ t('account.user') }}
          </p>
          <h1 class="mt-2 text-3xl font-semibold text-highlighted">
            {{ t('account.title') }}
          </h1>
          <p class="mt-2 max-w-2xl text-sm text-muted">
            {{ t('account.liveIntro') }}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <UBadge
            v-for="role in cms.user.value.roles"
            :key="role"
            :color="role === 'super-admin' ? 'error' : role === 'group-admin' ? 'primary' : 'neutral'"
            variant="subtle"
          >
            {{ roleLabel(role) }}
          </UBadge>
        </div>
      </div>
    </UCard>

    <section class="grid gap-6 lg:grid-cols-2">
      <UCard>
        <h2 class="text-xl font-semibold text-highlighted">
          {{ t('account.profile') }}
        </h2>
        <p class="mt-1 text-sm text-muted">
          {{ t('account.profileIntro') }}
        </p>
        <form class="mt-6 space-y-4" @submit.prevent="saveProfile">
          <UFormField :label="t('account.fullName')" name="name">
            <UInput
              id="account-full-name"
              v-model="profileForm.name"
              :placeholder="t('account.fullNamePlaceholder')"
              class="w-full"
            />
          </UFormField>

          <UFormField :label="t('account.email')" name="email">
            <UInput
              id="account-email"
              v-model="profileForm.email"
              type="email"
              class="w-full"
            />
          </UFormField>

          <UAlert v-if="profileError" color="error" variant="subtle" :title="profileError" />

          <UButton type="submit" color="primary" :loading="savingProfile">
            {{ t('account.save') }}
          </UButton>
        </form>
      </UCard>

      <UCard>
        <h2 class="text-xl font-semibold text-highlighted">
          {{ t('account.password') }}
        </h2>
        <p class="mt-1 text-sm text-muted">
          {{ t('account.passwordIntro') }}
        </p>
        <form class="mt-6 space-y-4" @submit.prevent="changePassword">
          <UFormField :label="t('account.currentPassword')" name="currentPassword">
            <UInput
              id="account-current-password"
              v-model="passwordForm.currentPassword"
              type="password"
              autocomplete="current-password"
              class="w-full"
            />
          </UFormField>

          <UFormField :label="t('account.newPassword')" name="newPassword">
            <UInput
              id="account-new-password"
              v-model="passwordForm.newPassword"
              type="password"
              autocomplete="new-password"
              :placeholder="t('account.newPasswordPlaceholder')"
              class="w-full"
            />
          </UFormField>

          <UFormField :label="t('account.confirmPassword')" name="confirmPassword">
            <UInput
              id="account-confirm-password"
              v-model="passwordForm.confirmPassword"
              type="password"
              autocomplete="new-password"
              :placeholder="t('account.confirmPasswordPlaceholder')"
              class="w-full"
            />
          </UFormField>

          <UAlert v-if="passwordError" color="error" variant="subtle" :title="passwordError" />

          <UButton type="submit" color="primary" :loading="savingPassword">
            {{ t('account.changePassword') }}
          </UButton>
        </form>
      </UCard>
    </section>
  </div>
</template>
