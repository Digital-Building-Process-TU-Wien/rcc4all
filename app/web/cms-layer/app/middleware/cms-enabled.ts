export default defineNuxtRouteMiddleware(() => {
  const cmsEnabled = useCmsEnabled()
  if (!cmsEnabled.value) {
    return navigateTo('/')
  }
})
