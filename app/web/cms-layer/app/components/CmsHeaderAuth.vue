<script setup lang="ts">
const cms = useCms()
const router = useRouter()
const { t } = useI18n()

const greetingName = computed(() => cms.user.value?.name || cms.user.value?.email || t('account.user'))

async function handleLogout() {
  await cms.logout()
  await router.push('/')
}
</script>

<template>
  <div v-if="cms.user.value" class="flex items-center gap-2">
    <UBadge
      color="primary"
      variant="solid"
    >
      {{ t('nav.hello') }}, {{ greetingName }}
    </UBadge>
    <UButton
      color="neutral"
      variant="outline"
      size="xs"
      @click="handleLogout"
    >
      {{ t('nav.logout') }}
    </UButton>
  </div>
</template>
