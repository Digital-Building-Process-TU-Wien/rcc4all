import type { UpdateAccountInput } from '../../shared/schemas/cms'
import type { CmsUserDto } from '../../shared/types/cms'

export function useCmsEnabled(): boolean {
  return Boolean(useRuntimeConfig().public.cmsEnabled)
}

export function useCms() {
  const isEnabled = useCmsEnabled()
  const user = useState<CmsUserDto | null>('cms-user', () => null)
  const sessionLoaded = useState<boolean>('cms-session-loaded', () => false)

  const isAuthenticated = computed(() => Boolean(user.value))
  const isSuperAdmin = computed(() => Boolean(user.value?.roles.includes('super-admin')))
  const isGroupAdmin = computed(() => Boolean(user.value?.roles.includes('group-admin')))
  const canManageUsers = computed(() => isSuperAdmin.value || isGroupAdmin.value)

  async function refreshSession(): Promise<CmsUserDto | null> {
    if (!isEnabled) {
      user.value = null
      sessionLoaded.value = true
      return null
    }
    try {
      const current = await cmsApi.getSession()
      user.value = current
      return current
    }
    catch {
      user.value = null
      return null
    }
    finally {
      sessionLoaded.value = true
    }
  }

  async function login(email: string, password: string): Promise<CmsUserDto> {
    const loggedIn = await cmsApi.login({ email, password })
    user.value = loggedIn
    sessionLoaded.value = true
    return loggedIn
  }

  async function logout(): Promise<void> {
    await cmsApi.logout()
    user.value = null
  }

  async function updateAccount(input: UpdateAccountInput): Promise<CmsUserDto> {
    const updated = await cmsApi.updateAccount(input)
    user.value = updated
    return updated
  }

  return {
    ...cmsApi,
    isEnabled,
    user,
    sessionLoaded,
    isAuthenticated,
    isSuperAdmin,
    isGroupAdmin,
    canManageUsers,
    refreshSession,
    login,
    logout,
    updateAccount,
  }
}
