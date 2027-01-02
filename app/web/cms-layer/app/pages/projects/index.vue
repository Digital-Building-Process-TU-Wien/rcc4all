<script setup lang="ts">
definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
await navigateTo({ path: '/workspaces', query: route.query }, { replace: true })
</script>

<template>
  <div />
</template>
