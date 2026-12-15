import type { CmsProjectDto } from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsProjectRecord, CmsUserRecord } from '../db/schema'
import { and, desc, eq, inArray, isNull } from 'drizzle-orm'
import { groups, projects } from '../db/schema'
import {
  getAccessibleGroupIds,
  getAdminGroupIds,
  getMemberGroupIds,
  isSuperAdmin,
} from '../utils/access'
import { CmsServiceError } from '../utils/errors'

function toProjectDto(project: CmsProjectRecord, groupTitle?: string): CmsProjectDto {
  return {
    id: project.id,
    title: project.title,
    description: project.description,
    groupId: project.groupId,
    groupTitle,
    creatorId: project.creatorId,
    titleImageRevisionId: project.titleImageRevisionId,
    deletedAt: project.deletedAt,
    createdAt: project.createdAt,
    updatedAt: project.updatedAt,
  }
}

export async function canManageProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  project: CmsProjectRecord,
): Promise<boolean> {
  if (!actor)
    return false
  if (isSuperAdmin(actor))
    return true
  const adminGroupIds = await getAdminGroupIds(db, actor.id)
  if (adminGroupIds.includes(project.groupId))
    return true
  if (project.creatorId !== null && project.creatorId === actor.id) {
    const memberGroupIds = await getMemberGroupIds(db, actor.id)
    return memberGroupIds.includes(project.groupId)
  }
  return false
}

export async function listProjects(
  db: CmsDb,
  actor: CmsUserRecord | null,
  options: { groupId?: number, includeDeleted?: boolean } = {},
): Promise<CmsProjectDto[]> {
  const accessibleGroupIds = await getAccessibleGroupIds(db, actor)
  if (accessibleGroupIds.length === 0)
    return []

  let scopedGroupIds = accessibleGroupIds
  if (options.groupId !== undefined) {
    if (!accessibleGroupIds.includes(options.groupId))
      return []
    scopedGroupIds = [options.groupId]
  }

  const conditions = [inArray(projects.groupId, scopedGroupIds)]
  if (!options.includeDeleted) {
    conditions.push(isNull(projects.deletedAt))
  }

  const [rows, groupRows] = await Promise.all([
    db
      .select()
      .from(projects)
      .where(and(...conditions))
      .orderBy(desc(projects.updatedAt), desc(projects.id)),
    db
      .select({ id: groups.id, title: groups.title })
      .from(groups)
      .where(inArray(groups.id, scopedGroupIds)),
  ])

  const groupTitles = new Map(groupRows.map(group => [group.id, group.title]))

  const visibleRows: CmsProjectRecord[] = []
  for (const row of rows) {
    if (row.deletedAt && !(await canManageProject(db, actor, row)))
      continue
    visibleRows.push(row)
  }

  return visibleRows.map(row => toProjectDto(row, groupTitles.get(row.groupId)))
}

export async function getProjectById(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  options: { includeDeleted?: boolean } = {},
): Promise<CmsProjectDto> {
  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const project = found[0]
  if (!project) {
    throw new CmsServiceError(404, 'Project not found')
  }

  const accessibleGroupIds = await getAccessibleGroupIds(db, actor)
  if (!accessibleGroupIds.includes(project.groupId)) {
    throw new CmsServiceError(403, 'You are not allowed to access this project')
  }

  if (project.deletedAt) {
    if (!options.includeDeleted || !(await canManageProject(db, actor, project))) {
      throw new CmsServiceError(404, 'Project not found')
    }
  }

  const groupRows = await db
    .select({ title: groups.title })
    .from(groups)
    .where(eq(groups.id, project.groupId))
    .limit(1)

  return toProjectDto(project, groupRows[0]?.title)
}

export interface CreateProjectInput {
  title: string
  description?: string | null
  groupId: number
}

/**
 * Regular group members CAN create projects in any group they belong to,
 * as well as group admins (in their admin subtree) and super-admins.
 */
export async function createProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  input: CreateProjectInput,
): Promise<CmsProjectDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const groupRows = await db
    .select({ id: groups.id, title: groups.title })
    .from(groups)
    .where(eq(groups.id, input.groupId))
    .limit(1)

  const targetGroup = groupRows[0]
  if (!targetGroup) {
    throw new CmsServiceError(404, 'Group not found')
  }

  if (!isSuperAdmin(actor)) {
    const [memberGroupIds, adminGroupIds] = await Promise.all([
      getMemberGroupIds(db, actor.id),
      getAdminGroupIds(db, actor.id),
    ])
    const allowedGroupIds = new Set([...memberGroupIds, ...adminGroupIds])
    if (!allowedGroupIds.has(input.groupId)) {
      throw new CmsServiceError(403, 'You can only create projects in groups you belong to or administer')
    }
  }

  const now = new Date().toISOString()
  const [created] = await db
    .insert(projects)
    .values({
      title: input.title.trim(),
      description: input.description ?? null,
      groupId: input.groupId,
      creatorId: actor.id,
      createdAt: now,
      updatedAt: now,
    })
    .returning()

  if (!created) {
    throw new CmsServiceError(500, 'Failed to create project')
  }

  return toProjectDto(created, targetGroup.title)
}

export interface UpdateProjectInput {
  title?: string
  description?: string | null
  groupId?: number
  titleImageRevisionId?: number | null
}

export async function updateProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  input: UpdateProjectInput,
): Promise<CmsProjectDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const existing = found[0]
  if (!existing) {
    throw new CmsServiceError(404, 'Project not found')
  }

  if (!(await canManageProject(db, actor, existing))) {
    throw new CmsServiceError(403, 'You are not allowed to update this project')
  }

  let nextGroupId = existing.groupId
  if (input.groupId !== undefined && input.groupId !== existing.groupId) {
    const targetGroup = await db
      .select({ id: groups.id })
      .from(groups)
      .where(eq(groups.id, input.groupId))
      .limit(1)
    if (!targetGroup[0]) {
      throw new CmsServiceError(404, 'Target group not found')
    }

    if (!isSuperAdmin(actor)) {
      const adminGroupIds = await getAdminGroupIds(db, actor.id)
      const memberGroupIds = await getMemberGroupIds(db, actor.id)
      const allowedTargetIds = new Set([...adminGroupIds, ...memberGroupIds])
      if (!allowedTargetIds.has(input.groupId)) {
        throw new CmsServiceError(403, 'You cannot move a project to that group')
      }
    }
    nextGroupId = input.groupId
  }

  const [updated] = await db
    .update(projects)
    .set({
      title: input.title !== undefined ? input.title.trim() : existing.title,
      description: input.description !== undefined ? input.description : existing.description,
      groupId: nextGroupId,
      titleImageRevisionId: input.titleImageRevisionId !== undefined
        ? input.titleImageRevisionId
        : existing.titleImageRevisionId,
      updatedAt: new Date().toISOString(),
    })
    .where(eq(projects.id, projectId))
    .returning()

  const groupRows = await db
    .select({ title: groups.title })
    .from(groups)
    .where(eq(groups.id, updated!.groupId))
    .limit(1)

  return toProjectDto(updated!, groupRows[0]?.title)
}

export async function softDeleteProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
): Promise<CmsProjectDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const existing = found[0]
  if (!existing) {
    throw new CmsServiceError(404, 'Project not found')
  }

  if (!(await canManageProject(db, actor, existing))) {
    throw new CmsServiceError(403, 'You are not allowed to delete this project')
  }

  const now = new Date().toISOString()
  const [updated] = await db
    .update(projects)
    .set({ deletedAt: now, updatedAt: now })
    .where(eq(projects.id, projectId))
    .returning()

  return toProjectDto(updated!)
}

export async function restoreProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
): Promise<CmsProjectDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const existing = found[0]
  if (!existing) {
    throw new CmsServiceError(404, 'Project not found')
  }

  if (!(await canManageProject(db, actor, existing))) {
    throw new CmsServiceError(403, 'You are not allowed to restore this project')
  }

  const [updated] = await db
    .update(projects)
    .set({ deletedAt: null, updatedAt: new Date().toISOString() })
    .where(eq(projects.id, projectId))
    .returning()

  return toProjectDto(updated!)
}

export async function hardDeleteProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
): Promise<{ id: number }> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }
  if (!isSuperAdmin(actor)) {
    throw new CmsServiceError(403, 'Only super-admins can permanently delete projects')
  }

  const found = await db.select({ id: projects.id }).from(projects).where(eq(projects.id, projectId)).limit(1)
  if (!found[0]) {
    throw new CmsServiceError(404, 'Project not found')
  }

  await db.delete(projects).where(eq(projects.id, projectId))
  return { id: projectId }
}
