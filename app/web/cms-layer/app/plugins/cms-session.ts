const CMS_SESSION_COOKIE = 'rcc4all_cms_session'

export default defineNuxtPlugin(async () => {
  if (!useCmsEnabled())
    return

  const cms = useCms()
  if (cms.sessionLoaded.value)
    return

  if (import.meta.server) {
    const cookieHeader = useRequestHeaders(['cookie']).cookie ?? ''
    if (!cookieHeader.includes(`${CMS_SESSION_COOKIE}=`)) {
      cms.user.value = null
      cms.sessionLoaded.value = true
      return
    }
  }

  await cms.refreshSession()
})
