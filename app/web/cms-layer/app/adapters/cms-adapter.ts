import type {
  CmsFileEntryDto,
  CmsFileRevisionDto,
  CmsFileType,
  CmsGroupDto,
  CmsGroupMembershipRole,
  CmsProjectDto,
  CmsReassignResultDto,
  CmsRole,
  CmsUserDto,
  CmsWorkflowRunDto,
  CmsWorkflowRunStatus,
} from '../../shared/types/cms'

export interface CmsLoginInput {
  email: string
  password: string
}

export interface CmsUpdateAccountInput {
  name?: string
  email?: string
  currentPassword?: string
  newPassword?: string
}

export interface CmsCreateUserInput {
  name: string
  email: string
  password: string
  roles?: CmsRole[]
  groupId?: number
  membershipRole?: CmsGroupMembershipRole
}

export interface CmsUpdateUserInput {
  name?: string
  email?: string
  password?: string
  roles?: CmsRole[]
}

export interface CmsCreateGroupInput {
  title: string
  parentId?: number | null
  adminIds?: number[]
  userIds?: number[]
}

export interface CmsUpdateGroupInput {
  title?: string
  parentId?: number | null
}

export interface CmsReassignGroupInput {
  targetGroupId: number
  moveSubgroups?: boolean
  moveProjects?: boolean
  deleteAfter?: boolean
}

export interface CmsCreateProjectInput {
  title: string
  description?: string | null
  groupId: number
}

export interface CmsUpdateProjectInput {
  title?: string
  description?: string | null
  groupId?: number
  titleImageRevisionId?: number | null
}

export interface CmsUploadFileInput {
  file: File
  type: CmsFileType
  entryKey?: string
}

export interface CmsSaveWorkflowJsonInput {
  entryKey: string
  filename?: string
  workflow: Record<string, unknown>
}

export interface CmsCreateWorkflowRunInput {
  name: string
  timestamp?: string
  status?: CmsWorkflowRunStatus
  exitCode?: number | null
  inputRevisionIds?: number[]
  outputRevisionIds?: number[]
}

/**
 * Narrow client-side persistence/auth contract for the CMS layer.
 * All CMS UI pages and components talk strictly through this interface so
 * swapping the underlying backend (Drizzle/SQLite, Postgres, Directus, etc.)
 * requires zero UI rewrites.
 */
export interface CmsBackendAdapter {
  getSession: () => Promise<CmsUserDto | null>
  login: (input: CmsLoginInput) => Promise<CmsUserDto>
  logout: () => Promise<void>
  updateAccount: (input: CmsUpdateAccountInput) => Promise<CmsUserDto>

  listUsers: (search?: string) => Promise<CmsUserDto[]>
  createUser: (input: CmsCreateUserInput) => Promise<CmsUserDto>
  updateUser: (userId: number, input: CmsUpdateUserInput) => Promise<CmsUserDto>
  deleteUser: (userId: number) => Promise<{ id: number }>

  listGroups: () => Promise<CmsGroupDto[]>
  createGroup: (input: CmsCreateGroupInput) => Promise<CmsGroupDto>
  updateGroup: (groupId: number, input: CmsUpdateGroupInput) => Promise<CmsGroupDto>
  deleteGroup: (groupId: number) => Promise<{ id: number }>
  reassignGroupChildren: (groupId: number, input: CmsReassignGroupInput) => Promise<CmsReassignResultDto>
  addGroupMember: (groupId: number, userId: number, role: CmsGroupMembershipRole) => Promise<CmsGroupDto>
  removeGroupMember: (groupId: number, userId: number, role: CmsGroupMembershipRole) => Promise<CmsGroupDto>

  listProjects: (options?: { groupId?: number, includeDeleted?: boolean }) => Promise<CmsProjectDto[]>
  getProject: (projectId: number, options?: { includeDeleted?: boolean }) => Promise<CmsProjectDto>
  createProject: (input: CmsCreateProjectInput) => Promise<CmsProjectDto>
  updateProject: (projectId: number, input: CmsUpdateProjectInput) => Promise<CmsProjectDto>
  softDeleteProject: (projectId: number) => Promise<CmsProjectDto>
  restoreProject: (projectId: number) => Promise<CmsProjectDto>
  hardDeleteProject: (projectId: number) => Promise<{ id: number }>

  listProjectFiles: (projectId: number, options?: { type?: CmsFileType }) => Promise<CmsFileEntryDto[]>
  uploadProjectFile: (projectId: number, input: CmsUploadFileInput) => Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }>
  saveProjectWorkflowJson: (projectId: number, input: CmsSaveWorkflowJsonInput) => Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }>
  getFileRevisionDownloadUrl: (revisionId: number) => string

  listProjectWorkflowRuns: (projectId: number) => Promise<CmsWorkflowRunDto[]>
  createProjectWorkflowRun: (projectId: number, input: CmsCreateWorkflowRunInput) => Promise<CmsWorkflowRunDto>
}
