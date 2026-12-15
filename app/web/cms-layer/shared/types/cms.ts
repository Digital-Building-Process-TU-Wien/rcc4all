export type CmsRole = 'super-admin' | 'group-admin' | 'user'

export type CmsGroupMembershipRole = 'admin' | 'member'

export type CmsFileType = 'IFC' | 'IDS' | 'CSV' | 'Image' | 'Workflow JSON' | 'Report'

export type CmsWorkflowRunStatus = 'pending' | 'running' | 'completed' | 'failed'

export interface CmsUserDto {
  id: number
  email: string
  name: string
  roles: CmsRole[]
  createdAt: string
  updatedAt: string
}

export interface CmsInheritedAdminDto {
  user: CmsUserDto
  fromGroupId: number
  fromGroupTitle: string
}

export interface CmsGroupDto {
  id: number
  title: string
  parentId: number | null
  depth: number
  admins: CmsUserDto[]
  users: CmsUserDto[]
  inheritedAdmins: CmsInheritedAdminDto[]
  canManage: boolean
  subgroupCount: number
  projectCount: number
  createdAt: string
  updatedAt: string
}

export interface CmsProjectDto {
  id: number
  title: string
  description: string | null
  groupId: number
  groupTitle?: string
  creatorId: number | null
  titleImageRevisionId: number | null
  deletedAt: string | null
  createdAt: string
  updatedAt: string
}

export interface CmsFileRevisionDto {
  id: number
  fileEntryId: number
  revisionNumber: number
  filename: string
  mimeType: string
  filesize: number
  sha256: string
  meta: Record<string, unknown> | null
  createdAt: string
}

export interface CmsFileEntryDto {
  id: number
  projectId: number
  entryKey: string
  type: CmsFileType
  meta: Record<string, unknown> | null
  latestRevisionId: number | null
  latestRevision?: CmsFileRevisionDto | null
  revisions?: CmsFileRevisionDto[]
  createdAt: string
  updatedAt: string
}

export interface CmsWorkflowRunDto {
  id: number
  name: string
  timestamp: string
  projectId: number
  status: CmsWorkflowRunStatus
  exitCode: number | null
  inputRevisionIds: number[]
  outputRevisionIds: number[]
  createdAt: string
  updatedAt: string
}

export interface CmsSessionResponse {
  user: CmsUserDto | null
}

export interface CmsReassignResultDto {
  movedSubgroups: number
  movedProjects: number
  deletedSourceGroup: boolean
}
