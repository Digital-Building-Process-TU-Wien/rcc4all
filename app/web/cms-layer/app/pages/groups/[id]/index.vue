<script setup lang="ts">
definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
await navigateTo({
  path: '/workspaces',
  query: { group: String(route.params.id), tab: 'projects' },
}, { replace: true })
</script>

<template>
  <div />
</template>
