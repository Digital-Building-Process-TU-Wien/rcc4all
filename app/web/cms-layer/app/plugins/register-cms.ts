import { CMS_PROJECT_SOURCE_ID } from '../../shared/utils/cms-refs'
import CmsHeaderAuth from '../components/CmsHeaderAuth.vue'
import CmsProjectContextPicker from '../components/CmsProjectContextPicker.vue'
import {
  createCmsProjectFileSource,
  createCmsProjectWorkflowProvider,
} from '../utils/editor-providers'

function parseFlag(value: unknown): boolean {
  if (typeof value === 'boolean')
    return value
  if (typeof value === 'string') {
    const normalized = value.trim().toLowerCase()
    return normalized === 'true' || normalized === '1'
  }
  return false
}

export default defineNuxtPlugin(async () => {
  const runtimeConfig = useRuntimeConfig()
  const cmsEnabled = useCmsEnabled()

  if (import.meta.server) {
    cmsEnabled.value = parseFlag(runtimeConfig.cmsEnabled)
      || parseFlag(runtimeConfig.public.cmsEnabled)
  }
  else if (!cmsEnabled.value) {
    cmsEnabled.value = parseFlag(runtimeConfig.public.cmsEnabled)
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
    order: 10,
    landingCard: {
      actionLabelKey: 'cms.landing.openProjects',
      descriptionKey: 'cms.landing.projectsDescription',
      icon: 'i-lucide-folder-kanban',
      order: 10,
    },
  })

  registerAppNavItem({
    id: 'cms-groups',
    to: '/groups',
    labelKey: 'nav.groups',
    order: 20,
    landingCard: {
      actionLabelKey: 'cms.landing.openGroups',
      descriptionKey: 'cms.landing.groupsDescription',
      icon: 'i-lucide-users',
      order: 20,
    },
  })

  registerAppNavItem({
    id: 'cms-account',
    to: '/account',
    labelKey: 'nav.account',
    order: 30,
    visible: () => Boolean(cms.user.value),
  })

  registerAppNavItem({
    id: 'cms-login',
    to: '/login',
    labelKey: 'nav.login',
    order: 40,
    visible: () => !cms.user.value,
    landingCard: {
      actionLabelKey: 'cms.landing.openLogin',
      descriptionKey: 'cms.landing.loginDescription',
      icon: 'i-lucide-key-round',
      order: 30,
    },
  })

  registerHeaderWidget({
    id: 'cms-header-auth',
    order: 50,
    component: CmsHeaderAuth,
  })

  registerEditorToolbarWidget({
    id: 'cms-project-context-picker',
    order: 10,
    handlesSourceId: CMS_PROJECT_SOURCE_ID,
    component: CmsProjectContextPicker,
  })

  const { registerFileSource, registerWorkflowProvider } = useEditorSources()
  registerFileSource(createCmsProjectFileSource(cms, () => cmsEnabled.value))
  registerWorkflowProvider(createCmsProjectWorkflowProvider(cms, () => cmsEnabled.value))

  if (!cms.sessionLoaded.value) {
    await cms.refreshSession()
  }
})
