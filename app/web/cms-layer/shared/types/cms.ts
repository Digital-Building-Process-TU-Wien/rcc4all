import type {
  CmsFileEntryRecord,
  CmsFileRevisionRecord,
  CmsGroupRecord,
  CmsProjectRecord,
  CmsUserRecord,
  CmsWorkflowRunRecord,
} from '../../server/db/schema'

export type {
  CmsFileType,
  CmsGroupMembershipRole,
  CmsRole,
  CmsWorkflowRunStatus,
} from '../schemas/cms'

export type CmsUserDto = Omit<CmsUserRecord, 'passwordHash'>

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

export interface CmsReassignResultDto {
  movedSubgroups: number
  movedProjects: number
  deletedSourceGroup: boolean
}
