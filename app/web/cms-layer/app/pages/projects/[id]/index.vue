<script setup lang="ts">
definePageMeta({
  middleware: ['cms-enabled'],
})

const route = useRoute()
await navigateTo({ path: `/projects/${route.params.id}/files` }, { replace: true })
</script>

<template>
  <div />
</template>
