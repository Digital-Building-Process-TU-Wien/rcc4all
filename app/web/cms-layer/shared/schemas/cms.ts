import { z } from 'zod'

export const cmsRoleSchema = z.enum(['super-admin', 'group-admin', 'user'])
export const cmsGroupMembershipRoleSchema = z.enum(['admin', 'member'])
export const cmsFileTypeSchema = z.enum(['IFC', 'IDS', 'CSV', 'Image', 'Workflow JSON', 'Report'])
export const cmsWorkflowRunStatusSchema = z.enum(['pending', 'running', 'completed', 'failed'])

export type CmsRole = z.infer<typeof cmsRoleSchema>
export type CmsGroupMembershipRole = z.infer<typeof cmsGroupMembershipRoleSchema>
export type CmsFileType = z.infer<typeof cmsFileTypeSchema>
export type CmsWorkflowRunStatus = z.infer<typeof cmsWorkflowRunStatusSchema>

export const loginSchema = z.object({
  email: z.string().trim().email(),
  password: z.string().min(1),
})

export const updateAccountSchema = z.object({
  name: z.string().trim().min(1).max(200).optional(),
  email: z.string().trim().email().optional(),
  currentPassword: z.string().min(1).optional(),
  newPassword: z.string().min(4).max(200).optional(),
})

export const createUserSchema = z.object({
  name: z.string().trim().min(1).max(200),
  email: z.string().trim().email(),
  password: z.string().min(4).max(200),
  roles: z.array(cmsRoleSchema).min(1).optional(),
  groupId: z.number().int().positive().optional(),
  membershipRole: cmsGroupMembershipRoleSchema.optional(),
})

export const updateUserSchema = z.object({
  name: z.string().trim().min(1).max(200).optional(),
  email: z.string().trim().email().optional(),
  password: z.string().min(4).max(200).optional(),
  roles: z.array(cmsRoleSchema).min(1).optional(),
})

export const createGroupSchema = z.object({
  title: z.string().trim().min(1).max(200),
  parentId: z.number().int().positive().nullable().optional(),
  adminIds: z.array(z.number().int().positive()).optional(),
  userIds: z.array(z.number().int().positive()).optional(),
})

export const updateGroupSchema = z.object({
  title: z.string().trim().min(1).max(200).optional(),
  parentId: z.number().int().positive().nullable().optional(),
})

export const groupMemberMutationSchema = z.object({
  userId: z.number().int().positive(),
  role: cmsGroupMembershipRoleSchema,
})

export const reassignGroupChildrenSchema = z.object({
  targetGroupId: z.number().int().positive(),
  moveSubgroups: z.boolean().optional().default(true),
  moveProjects: z.boolean().optional().default(true),
  deleteAfter: z.boolean().optional().default(false),
})

export const createProjectSchema = z.object({
  title: z.string().trim().min(1).max(200),
  description: z.string().max(4000).nullable().optional(),
  groupId: z.number().int().positive(),
})

export const updateProjectSchema = z.object({
  title: z.string().trim().min(1).max(200).optional(),
  description: z.string().max(4000).nullable().optional(),
  groupId: z.number().int().positive().optional(),
})

export const uploadWorkflowJsonSchema = z.object({
  entryKey: z.string().trim().min(1).max(200),
  filename: z.string().trim().min(1).max(200).optional(),
  type: cmsFileTypeSchema.optional().default('Workflow JSON'),
  workflow: z.record(z.string(), z.unknown()),
  meta: z.record(z.string(), z.unknown()).nullable().optional(),
})

export const createTemplateSchema = z.object({
  name: z.string().trim().min(1).max(200),
  description: z.string().trim().max(1000).nullable().optional(),
  workflow: z.record(z.string(), z.unknown()).optional(),
  sourceRevisionId: z.number().int().positive().optional(),
}).refine(value => value.workflow !== undefined || value.sourceRevisionId !== undefined, {
  message: 'Provide a workflow or a source revision',
})

export const addTemplateToProjectSchema = z.object({
  projectId: z.number().int().positive(),
  entryKey: z.string().trim().min(1).max(200).optional(),
})

export const copyWorkflowRevisionSchema = z.object({
  sourceRevisionId: z.number().int().positive(),
  entryKey: z.string().trim().min(1).max(200).optional(),
})

export type LoginInput = z.input<typeof loginSchema>
export type UpdateAccountInput = z.input<typeof updateAccountSchema>
export type CreateUserInput = z.input<typeof createUserSchema>
export type UpdateUserInput = z.input<typeof updateUserSchema>
export type CreateGroupInput = z.input<typeof createGroupSchema>
export type UpdateGroupInput = z.input<typeof updateGroupSchema>
export type ReassignGroupChildrenInput = z.input<typeof reassignGroupChildrenSchema>
export type CreateProjectInput = z.input<typeof createProjectSchema>
export type UpdateProjectInput = z.input<typeof updateProjectSchema>
export type CreateTemplateInput = z.input<typeof createTemplateSchema>
export type AddTemplateToProjectInput = z.input<typeof addTemplateToProjectSchema>
export type CopyWorkflowRevisionInput = z.input<typeof copyWorkflowRevisionSchema>
