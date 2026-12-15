import type { CmsUserDto } from '../../shared/types/cms'
import type { CmsBackendAdapter } from '../adapters/cms-adapter'
import { createHttpCmsAdapter } from '../adapters/http-cms-adapter'

let activeAdapter: CmsBackendAdapter | null = null

export function setCmsBackendAdapter(adapter: CmsBackendAdapter): void {
  activeAdapter = adapter
}

export function getCmsBackendAdapter(): CmsBackendAdapter {
  if (!activeAdapter) {
    activeAdapter = createHttpCmsAdapter()
  }
  return activeAdapter
}

export function useCmsEnabled() {
  return useState<boolean>('cms-enabled', () => false)
}

export function useCms() {
  const isEnabled = useCmsEnabled()
  const user = useState<CmsUserDto | null>('cms-user', () => null)
  const sessionLoaded = useState<boolean>('cms-session-loaded', () => false)
  const adapter = getCmsBackendAdapter()

  const isAuthenticated = computed(() => Boolean(user.value))
  const isSuperAdmin = computed(() => Boolean(user.value?.roles.includes('super-admin')))
  const isGroupAdmin = computed(() => Boolean(user.value?.roles.includes('group-admin')))
  const canManageUsers = computed(() => isSuperAdmin.value || isGroupAdmin.value)

  async function refreshSession(): Promise<CmsUserDto | null> {
    if (!isEnabled.value) {
      user.value = null
      sessionLoaded.value = true
      return null
    }
    try {
      const current = await adapter.getSession()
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
    const loggedIn = await adapter.login({ email, password })
    user.value = loggedIn
    sessionLoaded.value = true
    return loggedIn
  }

  async function logout(): Promise<void> {
    await adapter.logout()
    user.value = null
  }

  async function updateAccount(input: Parameters<CmsBackendAdapter['updateAccount']>[0]): Promise<CmsUserDto> {
    const updated = await adapter.updateAccount(input)
    user.value = updated
    return updated
  }

  return {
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
    listUsers: adapter.listUsers,
    createUser: adapter.createUser,
    updateUser: adapter.updateUser,
    deleteUser: adapter.deleteUser,
    listGroups: adapter.listGroups,
    createGroup: adapter.createGroup,
    updateGroup: adapter.updateGroup,
    deleteGroup: adapter.deleteGroup,
    reassignGroupChildren: adapter.reassignGroupChildren,
    addGroupMember: adapter.addGroupMember,
    removeGroupMember: adapter.removeGroupMember,
    listProjects: adapter.listProjects,
    getProject: adapter.getProject,
    createProject: adapter.createProject,
    updateProject: adapter.updateProject,
    softDeleteProject: adapter.softDeleteProject,
    restoreProject: adapter.restoreProject,
    hardDeleteProject: adapter.hardDeleteProject,
    listProjectFiles: adapter.listProjectFiles,
    uploadProjectFile: adapter.uploadProjectFile,
    saveProjectWorkflowJson: adapter.saveProjectWorkflowJson,
    getFileRevisionDownloadUrl: adapter.getFileRevisionDownloadUrl,
    listProjectWorkflowRuns: adapter.listProjectWorkflowRuns,
    createProjectWorkflowRun: adapter.createProjectWorkflowRun,
  }
}
