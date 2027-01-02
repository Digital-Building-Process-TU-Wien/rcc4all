import type {
  AddTemplateToProjectInput,
  CopyWorkflowRevisionInput,
  CreateGroupInput,
  CreateProjectInput,
  CreateTemplateInput,
  CreateUserInput,
  LoginInput,
  ReassignGroupChildrenInput,
  UpdateAccountInput,
  UpdateGroupInput,
  UpdateProjectInput,
  UpdateUserInput,
} from '../../shared/schemas/cms'
import type {
  CmsFileEntryDto,
  CmsFileRevisionDto,
  CmsFileType,
  CmsGroupDto,
  CmsGroupMembershipRole,
  CmsProjectDto,
  CmsReassignResultDto,
  CmsRevisionContentDto,
  CmsUserDto,
  CmsWorkflowRunDto,
  CmsWorkflowTemplateDto,
} from '../../shared/types/cms'

function buildRequestHeaders(): Record<string, string> | undefined {
  if (import.meta.server) {
    return useRequestHeaders(['cookie']) as Record<string, string>
  }
  return undefined
}

export const cmsApi = {
  async getSession(): Promise<CmsUserDto | null> {
    const response = await $fetch<{ user: CmsUserDto | null }>('/api/cms/auth/me', {
      headers: buildRequestHeaders(),
    })
    return response.user
  },

  async login(input: LoginInput): Promise<CmsUserDto> {
    const response = await $fetch<{ user: CmsUserDto }>('/api/cms/auth/login', {
      method: 'POST',
      body: input,
    })
    return response.user
  },

  async logout(): Promise<void> {
    await $fetch('/api/cms/auth/logout', { method: 'POST' })
  },

  async updateAccount(input: UpdateAccountInput): Promise<CmsUserDto> {
    const response = await $fetch<{ user: CmsUserDto }>('/api/cms/account', {
      method: 'PATCH',
      body: input,
    })
    return response.user
  },

  async listUsers(search?: string): Promise<CmsUserDto[]> {
    const response = await $fetch<{ docs: CmsUserDto[] }>('/api/cms/users', {
      headers: buildRequestHeaders(),
      query: search ? { search } : undefined,
    })
    return response.docs
  },

  async createUser(input: CreateUserInput): Promise<CmsUserDto> {
    const response = await $fetch<{ user: CmsUserDto }>('/api/cms/users', {
      method: 'POST',
      body: input,
    })
    return response.user
  },

  async updateUser(userId: number, input: UpdateUserInput): Promise<CmsUserDto> {
    const response = await $fetch<{ user: CmsUserDto }>(`/api/cms/users/${userId}`, {
      method: 'PATCH',
      body: input,
    })
    return response.user
  },

  async deleteUser(userId: number): Promise<{ id: number }> {
    return await $fetch<{ id: number }>(`/api/cms/users/${userId}`, {
      method: 'DELETE',
    })
  },

  async listGroups(): Promise<CmsGroupDto[]> {
    const response = await $fetch<{ docs: CmsGroupDto[] }>('/api/cms/groups', {
      headers: buildRequestHeaders(),
    })
    return response.docs
  },

  async createGroup(input: CreateGroupInput): Promise<CmsGroupDto> {
    const response = await $fetch<{ group: CmsGroupDto }>('/api/cms/groups', {
      method: 'POST',
      body: input,
    })
    return response.group
  },

  async updateGroup(groupId: number, input: UpdateGroupInput): Promise<CmsGroupDto> {
    const response = await $fetch<{ group: CmsGroupDto }>(`/api/cms/groups/${groupId}`, {
      method: 'PATCH',
      body: input,
    })
    return response.group
  },

  async deleteGroup(groupId: number): Promise<{ id: number }> {
    return await $fetch<{ id: number }>(`/api/cms/groups/${groupId}`, {
      method: 'DELETE',
    })
  },

  async reassignGroupChildren(groupId: number, input: ReassignGroupChildrenInput): Promise<CmsReassignResultDto> {
    return await $fetch<CmsReassignResultDto>(`/api/cms/groups/${groupId}/reassign-children`, {
      method: 'POST',
      body: input,
    })
  },

  async addGroupMember(groupId: number, userId: number, role: CmsGroupMembershipRole): Promise<CmsGroupDto> {
    const response = await $fetch<{ group: CmsGroupDto }>(`/api/cms/groups/${groupId}/members`, {
      method: 'POST',
      body: { userId, role },
    })
    return response.group
  },

  async removeGroupMember(groupId: number, userId: number, role: CmsGroupMembershipRole): Promise<CmsGroupDto> {
    const response = await $fetch<{ group: CmsGroupDto }>(`/api/cms/groups/${groupId}/members`, {
      method: 'DELETE',
      body: { userId, role },
    })
    return response.group
  },

  async listProjects(options?: { groupId?: number, includeDeleted?: boolean }): Promise<CmsProjectDto[]> {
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

  async getProject(projectId: number, options?: { includeDeleted?: boolean }): Promise<CmsProjectDto> {
    const response = await $fetch<{ project: CmsProjectDto }>(`/api/cms/projects/${projectId}`, {
      headers: buildRequestHeaders(),
      query: options?.includeDeleted ? { includeDeleted: 'true' } : undefined,
    })
    return response.project
  },

  async createProject(input: CreateProjectInput): Promise<CmsProjectDto> {
    const response = await $fetch<{ project: CmsProjectDto }>('/api/cms/projects', {
      method: 'POST',
      body: input,
    })
    return response.project
  },

  async updateProject(projectId: number, input: UpdateProjectInput): Promise<CmsProjectDto> {
    const response = await $fetch<{ project: CmsProjectDto }>(`/api/cms/projects/${projectId}`, {
      method: 'PATCH',
      body: input,
    })
    return response.project
  },

  async softDeleteProject(projectId: number): Promise<CmsProjectDto> {
    const response = await $fetch<{ project: CmsProjectDto }>(`/api/cms/projects/${projectId}`, {
      method: 'DELETE',
    })
    return response.project
  },

  async restoreProject(projectId: number): Promise<CmsProjectDto> {
    const response = await $fetch<{ project: CmsProjectDto }>(`/api/cms/projects/${projectId}/restore`, {
      method: 'POST',
    })
    return response.project
  },

  async hardDeleteProject(projectId: number): Promise<{ id: number }> {
    return await $fetch<{ id: number }>(`/api/cms/projects/${projectId}`, {
      method: 'DELETE',
      query: { permanent: 'true' },
    })
  },

  async listProjectFiles(projectId: number, options?: { type?: CmsFileType }): Promise<CmsFileEntryDto[]> {
    const response = await $fetch<{ docs: CmsFileEntryDto[] }>(`/api/cms/projects/${projectId}/files`, {
      headers: buildRequestHeaders(),
      query: options?.type ? { type: options.type } : undefined,
    })
    return response.docs
  },

  async uploadProjectFile(
    projectId: number,
    input: { file: File, type: CmsFileType, entryKey?: string },
  ): Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }> {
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

  async saveProjectWorkflowJson(
    projectId: number,
    input: { entryKey: string, filename?: string, workflow: Record<string, unknown> },
  ): Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }> {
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

  getFileRevisionDownloadUrl(revisionId: number): string {
    return `/api/cms/files/revisions/${revisionId}/download`
  },

  async listProjectWorkflowRuns(projectId: number): Promise<CmsWorkflowRunDto[]> {
    const response = await $fetch<{ docs: CmsWorkflowRunDto[] }>(
      `/api/cms/projects/${projectId}/workflow-runs`,
      { headers: buildRequestHeaders() },
    )
    return response.docs
  },

  async getFileRevisionContent(revisionId: number): Promise<CmsRevisionContentDto> {
    return await $fetch<CmsRevisionContentDto>(
      `/api/cms/files/revisions/${revisionId}/content`,
      { headers: buildRequestHeaders() },
    )
  },

  async listTemplates(): Promise<CmsWorkflowTemplateDto[]> {
    const response = await $fetch<{ docs: CmsWorkflowTemplateDto[] }>('/api/cms/templates', {
      headers: buildRequestHeaders(),
    })
    return response.docs
  },

  async createTemplate(input: CreateTemplateInput): Promise<CmsWorkflowTemplateDto> {
    const response = await $fetch<{ template: CmsWorkflowTemplateDto }>('/api/cms/templates', {
      method: 'POST',
      body: input,
    })
    return response.template
  },

  async deleteTemplate(templateId: number): Promise<{ id: number }> {
    return await $fetch<{ id: number }>(`/api/cms/templates/${templateId}`, {
      method: 'DELETE',
    })
  },

  async addTemplateToProject(
    templateId: number,
    input: AddTemplateToProjectInput,
  ): Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }> {
    return await $fetch<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }>(
      `/api/cms/templates/${templateId}/add-to-project`,
      {
        method: 'POST',
        body: input,
      },
    )
  },

  async copyWorkflowRevisionToProject(
    projectId: number,
    input: CopyWorkflowRevisionInput,
  ): Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto, projectId: number }> {
    return await $fetch<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto, projectId: number }>(
      `/api/cms/projects/${projectId}/workflows/copy`,
      {
        method: 'POST',
        body: input,
      },
    )
  },
}
