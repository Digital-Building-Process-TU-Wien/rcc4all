import type {
  CmsFileEntryDto,
  CmsFileRevisionDto,
  CmsGroupDto,
  CmsProjectDto,
  CmsReassignResultDto,
  CmsSessionResponse,
  CmsUserDto,
  CmsWorkflowRunDto,
} from '../../shared/types/cms'
import type { CmsBackendAdapter } from './cms-adapter'

function buildRequestHeaders(): Record<string, string> | undefined {
  if (import.meta.server) {
    return useRequestHeaders(['cookie']) as Record<string, string>
  }
  return undefined
}

export function createHttpCmsAdapter(): CmsBackendAdapter {
  return {
    async getSession() {
      const response = await $fetch<CmsSessionResponse>('/api/cms/auth/me', {
        headers: buildRequestHeaders(),
      })
      return response.user
    },

    async login(input) {
      const response = await $fetch<{ user: CmsUserDto }>('/api/cms/auth/login', {
        method: 'POST',
        body: input,
      })
      return response.user
    },

    async logout() {
      await $fetch('/api/cms/auth/logout', {
        method: 'POST',
      })
    },

    async updateAccount(input) {
      const response = await $fetch<{ user: CmsUserDto }>('/api/cms/account', {
        method: 'PATCH',
        body: input,
      })
      return response.user
    },

    async listUsers(search) {
      const response = await $fetch<{ docs: CmsUserDto[] }>('/api/cms/users', {
        headers: buildRequestHeaders(),
        query: search ? { search } : undefined,
      })
      return response.docs
    },

    async createUser(input) {
      const response = await $fetch<{ user: CmsUserDto }>('/api/cms/users', {
        method: 'POST',
        body: input,
      })
      return response.user
    },

    async updateUser(userId, input) {
      const response = await $fetch<{ user: CmsUserDto }>(`/api/cms/users/${userId}`, {
        method: 'PATCH',
        body: input,
      })
      return response.user
    },

    async deleteUser(userId) {
      return await $fetch<{ id: number }>(`/api/cms/users/${userId}`, {
        method: 'DELETE',
      })
    },

    async listGroups() {
      const response = await $fetch<{ docs: CmsGroupDto[] }>('/api/cms/groups', {
        headers: buildRequestHeaders(),
      })
      return response.docs
    },

    async createGroup(input) {
      const response = await $fetch<{ group: CmsGroupDto }>('/api/cms/groups', {
        method: 'POST',
        body: input,
      })
      return response.group
    },

    async updateGroup(groupId, input) {
      const response = await $fetch<{ group: CmsGroupDto }>(`/api/cms/groups/${groupId}`, {
        method: 'PATCH',
        body: input,
      })
      return response.group
    },

    async deleteGroup(groupId) {
      return await $fetch<{ id: number }>(`/api/cms/groups/${groupId}`, {
        method: 'DELETE',
      })
    },

    async reassignGroupChildren(groupId, input) {
      return await $fetch<CmsReassignResultDto>(`/api/cms/groups/${groupId}/reassign-children`, {
        method: 'POST',
        body: input,
      })
    },

    async addGroupMember(groupId, userId, role) {
      const response = await $fetch<{ group: CmsGroupDto }>(`/api/cms/groups/${groupId}/members`, {
        method: 'POST',
        body: { userId, role },
      })
      return response.group
    },

    async removeGroupMember(groupId, userId, role) {
      const response = await $fetch<{ group: CmsGroupDto }>(`/api/cms/groups/${groupId}/members`, {
        method: 'DELETE',
        body: { userId, role },
      })
      return response.group
    },

    async listProjects(options) {
      const response = await $fetch<{ docs: CmsProjectDto[] }>('/api/cms/projects', {
        headers: buildRequestHeaders(),
        query: options
          ? {
              ...(options.groupId !== undefined ? { groupId: options.groupId } : {}),
              ...(options.includeDeleted ? { includeDeleted: 'true' } : {}),
            }
          : undefined,
      })
      return response.docs
    },

    async getProject(projectId, options) {
      const response = await $fetch<{ project: CmsProjectDto }>(`/api/cms/projects/${projectId}`, {
        headers: buildRequestHeaders(),
        query: options?.includeDeleted ? { includeDeleted: 'true' } : undefined,
      })
      return response.project
    },

    async createProject(input) {
      const response = await $fetch<{ project: CmsProjectDto }>('/api/cms/projects', {
        method: 'POST',
        body: input,
      })
      return response.project
    },

    async updateProject(projectId, input) {
      const response = await $fetch<{ project: CmsProjectDto }>(`/api/cms/projects/${projectId}`, {
        method: 'PATCH',
        body: input,
      })
      return response.project
    },

    async softDeleteProject(projectId) {
      const response = await $fetch<{ project: CmsProjectDto }>(`/api/cms/projects/${projectId}`, {
        method: 'DELETE',
      })
      return response.project
    },

    async restoreProject(projectId) {
      const response = await $fetch<{ project: CmsProjectDto }>(`/api/cms/projects/${projectId}/restore`, {
        method: 'POST',
      })
      return response.project
    },

    async hardDeleteProject(projectId) {
      return await $fetch<{ id: number }>(`/api/cms/projects/${projectId}`, {
        method: 'DELETE',
        query: { permanent: 'true' },
      })
    },

    async listProjectFiles(projectId, options) {
      const response = await $fetch<{ docs: CmsFileEntryDto[] }>(`/api/cms/projects/${projectId}/files`, {
        headers: buildRequestHeaders(),
        query: options?.type ? { type: options.type } : undefined,
      })
      return response.docs
    },

    async uploadProjectFile(projectId, input) {
      const formData = new FormData()
      formData.append('type', input.type)
      if (input.entryKey)
        formData.append('entryKey', input.entryKey)
      formData.append('file', input.file)

      return await $fetch<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }>(
        `/api/cms/projects/${projectId}/files`,
        {
          method: 'POST',
          body: formData,
        },
      )
    },

    async saveProjectWorkflowJson(projectId, input) {
      return await $fetch<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }>(
        `/api/cms/projects/${projectId}/files`,
        {
          method: 'POST',
          body: {
            entryKey: input.entryKey,
            filename: input.filename,
            type: 'Workflow JSON',
            workflow: input.workflow,
          },
        },
      )
    },

    getFileRevisionDownloadUrl(revisionId) {
      return `/api/cms/files/revisions/${revisionId}/download`
    },

    async listProjectWorkflowRuns(projectId) {
      const response = await $fetch<{ docs: CmsWorkflowRunDto[] }>(
        `/api/cms/projects/${projectId}/workflow-runs`,
        {
          headers: buildRequestHeaders(),
        },
      )
      return response.docs
    },

    async createProjectWorkflowRun(projectId, input) {
      const response = await $fetch<{ run: CmsWorkflowRunDto }>(
        `/api/cms/projects/${projectId}/workflow-runs`,
        {
          method: 'POST',
          body: input,
        },
      )
      return response.run
    },
  }
}

interface HttpErrorShape {
  statusCode?: number
  statusMessage?: string
  message?: string
  data?: {
    statusMessage?: string
    message?: string
    data?: Record<string, unknown>
  }
}

export function getCmsErrorMessage(error: unknown, fallback: string): string {
  if (!error || typeof error !== 'object')
    return fallback
  const candidate = error as HttpErrorShape
  return (
    candidate.data?.statusMessage
    || candidate.data?.message
    || candidate.statusMessage
    || candidate.message
    || fallback
  )
}

export function getCmsErrorStatus(error: unknown): number | null {
  if (!error || typeof error !== 'object')
    return null
  const status = (error as HttpErrorShape).statusCode
  return typeof status === 'number' ? status : null
}
