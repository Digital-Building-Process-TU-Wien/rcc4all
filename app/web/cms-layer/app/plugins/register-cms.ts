import {
  createCmsProjectFileSource,
  createCmsProjectWorkflowProvider,
} from '../utils/editor-providers'

const CMS_SESSION_COOKIE = 'rcc4all_cms_session'
const CmsHeaderAuth = defineAsyncComponent(() => import('../components/CmsHeaderAuth.vue'))
const CmsProjectContextPicker = defineAsyncComponent(() => import('../components/CmsProjectContextPicker.vue'))

export default defineNuxtPlugin(async () => {
  const cmsEnabled = useCmsEnabled()

  if (import.meta.server) {
    const raw = useRuntimeConfig().cmsEnabled
    if (typeof raw !== 'boolean') {
      throw new TypeError(`Invalid NUXT_CMS_ENABLED value: expected "true" or "false", got ${JSON.stringify(raw)}`)
    }
    cmsEnabled.value = raw
  }

  // Complete no-op when CMS is disabled — registers zero nav links, zero header widgets, zero fetches.
  if (!cmsEnabled.value)
    return

  const cms = useCms()
  const { registerAppNavItem, registerHeaderWidget, registerEditorToolbarWidget } = useAppExtensions()

  registerAppNavItem({
    id: 'cms-projects',
    to: '/projects',
    labelKey: 'nav.projects',
    landingCard: {
      actionLabelKey: 'cms.landing.openProjects',
      descriptionKey: 'cms.landing.projectsDescription',
      icon: 'i-lucide-folder-kanban',
    },
  })

  registerAppNavItem({
    id: 'cms-groups',
    to: '/groups',
    labelKey: 'nav.groups',
    landingCard: {
      actionLabelKey: 'cms.landing.openGroups',
      descriptionKey: 'cms.landing.groupsDescription',
      icon: 'i-lucide-users',
    },
  })

  registerAppNavItem({
    id: 'cms-account',
    to: '/account',
    labelKey: 'nav.account',
    visible: () => Boolean(cms.user.value),
  })

  registerAppNavItem({
    id: 'cms-login',
    to: '/login',
    labelKey: 'nav.login',
    visible: () => !cms.user.value,
    landingCard: {
      actionLabelKey: 'cms.landing.openLogin',
      descriptionKey: 'cms.landing.loginDescription',
      icon: 'i-lucide-key-round',
    },
  })

  registerHeaderWidget({
    id: 'cms-header-auth',
    component: CmsHeaderAuth,
  })

  registerEditorToolbarWidget({
    id: 'cms-project-context-picker',
    component: CmsProjectContextPicker,
  })

  const { registerFileSource, registerWorkflowProvider } = useEditorSources()
  registerFileSource(createCmsProjectFileSource(() => cmsEnabled.value))
  registerWorkflowProvider(createCmsProjectWorkflowProvider(() => cmsEnabled.value))

  if (!cms.sessionLoaded.value) {
    if (import.meta.server) {
      const cookieHeader = useRequestHeaders(['cookie']).cookie ?? ''
      if (!cookieHeader.includes(`${CMS_SESSION_COOKIE}=`)) {
        cms.user.value = null
        cms.sessionLoaded.value = true
      }
      else {
        await cms.refreshSession()
      }
    }
    else {
      await cms.refreshSession()
    }
  }
})
