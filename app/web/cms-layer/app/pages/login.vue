<script setup lang="ts">
import { resolveSafeRedirect } from '~~/cms-layer/shared/utils/cms-navigation'

definePageMeta({
  middleware: ['cms-enabled'],
})

const cms = useCms()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const email = ref('')
const password = ref('')
const isSubmitting = ref(false)
const errorMessage = ref('')

const redirectTarget = computed(() =>
  resolveSafeRedirect(route.query.redirect, '/workspaces'),
)

if (cms.user.value) {
  await navigateTo(redirectTarget.value, { replace: true })
}

async function handleLogin() {
  if (isSubmitting.value)
    return

  errorMessage.value = ''
  isSubmitting.value = true

  try {
    await cms.login(email.value, password.value)
    await router.push(redirectTarget.value)
  }
  catch (cause) {
    errorMessage.value = localizedCmsError(cause, t('auth.loginFailed'), t)
  }
  finally {
    isSubmitting.value = false
  }
}
</script>

<template>
  <UCard class="relative overflow-hidden border shadow-xl shadow-slate-200/60">
    <div class="relative grid gap-10 p-6 lg:grid-cols-2 lg:p-10">
      <div class="space-y-6">
        <div class="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white/80 px-4 py-1 text-xs uppercase tracking-widest text-slate-500">
          {{ t('auth.memberArea') }}
        </div>
        <h1 class="text-3xl font-semibold leading-relaxed text-highlighted sm:text-4xl">
          {{ t('auth.welcome', { app: t('app.title') }) }}
        </h1>
        <p class="text-sm text-muted">
          {{ t('auth.inviteOnlyHint') }}
        </p>
      </div>

      <UCard class="bg-default">
        <div class="flex items-center justify-between">
          <p class="text-sm font-semibold uppercase tracking-widest text-muted">
            {{ t('auth.login') }}
          </p>
        </div>

        <form class="mt-6 flex flex-col gap-4" @submit.prevent="handleLogin">
          <UFormField :label="t('auth.emailAddress')" name="email">
            <UInput
              id="email"
              v-model="email"
              type="email"
              autocomplete="email"
              :placeholder="t('auth.emailPlaceholder')"
              class="w-full"
            />
          </UFormField>

          <UFormField :label="t('auth.password')" name="password">
            <UInput
              id="password"
              v-model="password"
              type="password"
              autocomplete="current-password"
              :placeholder="t('auth.passwordPlaceholder')"
              class="w-full"
            />
          </UFormField>

          <UAlert
            v-if="errorMessage"
            color="error"
            variant="subtle"
            :title="errorMessage"
          />

          <UButton
            type="submit"
            color="primary"
            block
            :loading="isSubmitting"
            :disabled="isSubmitting || !email.trim() || !password"
          >
            {{ t('auth.login') }}
          </UButton>

          <p v-if="redirectTarget !== '/workspaces'" class="text-center text-xs text-muted">
            {{ t('auth.redirectHint') }}
          </p>
        </form>
      </UCard>
    </div>
  </UCard>
</template>
