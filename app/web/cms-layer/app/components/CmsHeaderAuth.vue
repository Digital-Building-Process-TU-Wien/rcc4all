<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'

const cms = useCms()
const router = useRouter()
const { t } = useI18n()

const displayName = computed(() =>
  cms.user.value?.name || cms.user.value?.email || t('account.user'),
)

const menuItems = computed<DropdownMenuItem[][]>(() => {
  const items: DropdownMenuItem[][] = [
    [
      {
        label: t('nav.account'),
        icon: 'i-lucide-user-round',
        to: '/account',
      },
      {
        label: t('nav.templates'),
        icon: 'i-lucide-layout-template',
        to: '/templates',
      },
    ],
  ]
  if (cms.canManageUsers.value) {
    items[0]!.push({
      label: t('nav.users'),
      icon: 'i-lucide-users',
      to: '/users',
    })
  }
  items.push([
    {
      label: t('nav.logout'),
      icon: 'i-lucide-log-out',
      color: 'error',
      onSelect: handleLogout,
    },
  ])
  return items
})

async function handleLogout() {
  await cms.logout()
  await router.push('/')
}
</script>

<template>
  <div v-if="cms.user.value" class="flex items-center gap-2">
    <UDropdownMenu :items="menuItems">
      <UButton
        color="neutral"
        variant="outline"
        size="sm"
        icon="i-lucide-user-round"
        trailing-icon="i-lucide-chevron-down"
      >
        <span class="max-w-32 truncate">{{ displayName }}</span>
      </UButton>
    </UDropdownMenu>
  </div>
  <UButton
    v-else
    to="/login"
    color="primary"
    variant="soft"
    size="sm"
    icon="i-lucide-log-in"
    :label="t('nav.login')"
  />
</template>
