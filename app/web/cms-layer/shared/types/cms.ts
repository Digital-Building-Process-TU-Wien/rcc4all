import type {
  CmsFileEntryRecord,
  CmsFileRevisionRecord,
  CmsGroupRecord,
  CmsProjectRecord,
  CmsUserRecord,
  CmsWorkflowRunRecord,
} from '../../server/db/schema'
import type { CmsGroupMembershipRole } from '../schemas/cms'

export type {
  CmsFileType,
  CmsGroupMembershipRole,
  CmsRole,
  CmsWorkflowRunStatus,
} from '../schemas/cms'

export interface CmsUserMembershipDto {
  groupId: number
  groupTitle: string
  role: CmsGroupMembershipRole
}

export interface CmsUserDto extends Omit<CmsUserRecord, 'passwordHash'> {
  memberships?: CmsUserMembershipDto[]
}

export interface CmsInheritedAdminDto {
  user: CmsUserDto
  fromGroupId: number
  fromGroupTitle: string
}

export interface CmsGroupDto extends CmsGroupRecord {
  depth: number
  admins: CmsUserDto[]
  users: CmsUserDto[]
  inheritedAdmins: CmsInheritedAdminDto[]
  canManage: boolean
  subgroupCount: number
  projectCount: number
}

export interface CmsProjectDto extends CmsProjectRecord {
  groupTitle?: string
  canManage: boolean
}

export type CmsFileRevisionDto = Omit<CmsFileRevisionRecord, 'storagePath'>

export interface CmsFileEntryDto extends CmsFileEntryRecord {
  latestRevision?: CmsFileRevisionDto | null
  revisions?: CmsFileRevisionDto[]
}

export interface CmsWorkflowRunDto extends CmsWorkflowRunRecord {
  inputRevisionIds: number[]
  outputRevisionIds: number[]
}

export interface CmsWorkflowTemplateDto {
  id: number
  ownerId: number
  name: string
  description: string | null
  sourceProjectId: number | null
  sourceRevisionId: number | null
  workflow: Record<string, unknown>
  createdAt: string
  updatedAt: string
}

export interface CmsRevisionContentDto {
  revision: CmsFileRevisionDto
  kind: 'text' | 'image' | 'unsupported' | 'too-large'
  content?: string
  dataUrl?: string
  mimeType: string
  filesize: number
}

export interface CmsReassignResultDto {
  movedSubgroups: number
  movedProjects: number
  deletedSourceGroup: boolean
}
