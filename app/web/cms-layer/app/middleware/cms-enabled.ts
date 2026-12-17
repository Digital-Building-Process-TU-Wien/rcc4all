export default defineNuxtRouteMiddleware(() => {
  if (!useCmsEnabled()) {
    return navigateTo('/')
  }
})
