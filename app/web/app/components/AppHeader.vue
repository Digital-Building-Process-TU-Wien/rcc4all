<script setup lang="ts">
interface Props {
  compact?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  compact: false,
})

const { t } = useI18n()
const route = useRoute()
const cmsEnabled = useCmsEnabled()
const cms = useCms()

const navItems = computed(() => {
  const items: Array<{ to: string, label: string, exact?: boolean }> = [
    { to: '/', label: t('nav.start'), exact: true },
    { to: '/node-demo', label: t('nav.nodeEditor') },
  ]
  if (cmsEnabled) {
    items.push({ to: '/workspaces', label: t('nav.workspaces') })
    if (cms.user.value && cms.canManageUsers.value)
      items.push({ to: '/users', label: t('nav.users') })
    if (cms.user.value)
      items.push({ to: '/templates', label: t('nav.templates') })
  }
  return items
})

function isActive(item: { to: string, exact?: boolean }): boolean {
  if (item.exact)
    return route.path === item.to
  return route.path === item.to || route.path.startsWith(`${item.to}/`)
}
</script>

<template>
  <header
    class="sticky top-0 z-50 border-b border-default bg-default/95 backdrop-blur"
    :class="props.compact ? 'shadow-none' : ''"
  >
    <div
      class="mx-auto flex w-full max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-6"
      :class="props.compact ? 'py-2' : 'py-3'"
    >
      <NuxtLink
        to="/"
        class="text-lg font-semibold tracking-wide text-primary-500"
      >
        {{ t('app.title') }}
      </NuxtLink>
      <nav class="flex flex-1 flex-wrap items-center gap-x-4 gap-y-1 text-sm font-medium text-toned">
        <NuxtLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="rounded px-1 py-0.5 transition hover:text-highlighted"
          :class="isActive(item) ? 'font-semibold text-highlighted' : ''"
        >
          {{ item.label }}
        </NuxtLink>
      </nav>
      <div class="flex items-center gap-2">
        <LocaleSwitcher />
        <CmsHeaderAuth v-if="cmsEnabled" />
      </div>
    </div>
  </header>
</template>
