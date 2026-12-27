import type { CreateProjectInput, UpdateProjectInput } from '../../shared/schemas/cms'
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
import { removeCmsProjectDir } from '../utils/storage'

function toProjectDto(
  project: CmsProjectRecord,
  canManage: boolean,
  groupTitle?: string,
): CmsProjectDto {
  return {
    id: project.id,
    title: project.title,
    description: project.description,
    groupId: project.groupId,
    groupTitle,
    creatorId: project.creatorId,
    deletedAt: project.deletedAt,
    createdAt: project.createdAt,
    updatedAt: project.updatedAt,
    canManage,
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

export async function assertProjectReadAccess(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  options: { includeDeleted?: boolean } = {},
): Promise<{ project: CmsProjectRecord, canManage: boolean }> {
  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const project = found[0]
  if (!project) {
    throw new CmsServiceError(404, 'Project not found')
  }

  const accessibleGroupIds = await getAccessibleGroupIds(db, actor)
  if (!accessibleGroupIds.includes(project.groupId)) {
    throw new CmsServiceError(403, 'You are not allowed to access this project')
  }

  const canManage = await canManageProject(db, actor, project)
  if (project.deletedAt && (options.includeDeleted === false || !canManage)) {
    throw new CmsServiceError(404, 'Project not found')
  }

  return { project, canManage }
}

export async function assertProjectWriteAccess(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  forbiddenMessage = 'You are not allowed to modify this project',
  options: { allowDeleted?: boolean } = {},
): Promise<CmsProjectRecord> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const project = found[0]
  if (!project) {
    throw new CmsServiceError(404, 'Project not found')
  }

  if (!(await canManageProject(db, actor, project))) {
    throw new CmsServiceError(403, forbiddenMessage)
  }

  if (project.deletedAt && !options.allowDeleted) {
    throw new CmsServiceError(409, 'Deleted projects must be restored before modification')
  }

  return project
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

  const actorIsSuper = isSuperAdmin(actor)
  const [adminGroupIds, memberGroupIds] = actor && !actorIsSuper
    ? await Promise.all([getAdminGroupIds(db, actor.id), getMemberGroupIds(db, actor.id)])
    : [[], []]
  const adminGroupSet = new Set(adminGroupIds)
  const memberGroupSet = new Set(memberGroupIds)

  function canManageRow(row: CmsProjectRecord): boolean {
    if (!actor)
      return false
    if (actorIsSuper || adminGroupSet.has(row.groupId))
      return true
    return row.creatorId !== null && row.creatorId === actor.id && memberGroupSet.has(row.groupId)
  }

  const results: CmsProjectDto[] = []
  for (const row of rows) {
    const canManage = canManageRow(row)
    if (row.deletedAt && !canManage)
      continue
    results.push(toProjectDto(row, canManage, groupTitles.get(row.groupId)))
  }

  return results
}

export async function getProjectById(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  options: { includeDeleted?: boolean } = {},
): Promise<CmsProjectDto> {
  const { project, canManage } = await assertProjectReadAccess(db, actor, projectId, {
    includeDeleted: options.includeDeleted === true,
  })

  const groupRows = await db
    .select({ title: groups.title })
    .from(groups)
    .where(eq(groups.id, project.groupId))
    .limit(1)

  return toProjectDto(project, canManage, groupRows[0]?.title)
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

  return toProjectDto(created, true, targetGroup.title)
}

export async function updateProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  input: UpdateProjectInput,
): Promise<CmsProjectDto> {
  const existing = await assertProjectWriteAccess(
    db,
    actor,
    projectId,
    'You are not allowed to update this project',
  )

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
      const [adminGroupIds, memberGroupIds] = await Promise.all([
        getAdminGroupIds(db, actor!.id),
        getMemberGroupIds(db, actor!.id),
      ])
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
      updatedAt: new Date().toISOString(),
    })
    .where(eq(projects.id, projectId))
    .returning()

  const groupRows = await db
    .select({ title: groups.title })
    .from(groups)
    .where(eq(groups.id, updated!.groupId))
    .limit(1)

  return toProjectDto(updated!, true, groupRows[0]?.title)
}

export async function softDeleteProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
): Promise<CmsProjectDto> {
  await assertProjectWriteAccess(db, actor, projectId, 'You are not allowed to delete this project')

  const now = new Date().toISOString()
  const [updated] = await db
    .update(projects)
    .set({ deletedAt: now, updatedAt: now })
    .where(eq(projects.id, projectId))
    .returning()

  return toProjectDto(updated!, true)
}

export async function restoreProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
): Promise<CmsProjectDto> {
  await assertProjectWriteAccess(
    db,
    actor,
    projectId,
    'You are not allowed to restore this project',
    { allowDeleted: true },
  )

  const [updated] = await db
    .update(projects)
    .set({ deletedAt: null, updatedAt: new Date().toISOString() })
    .where(eq(projects.id, projectId))
    .returning()

  return toProjectDto(updated!, true)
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
  await removeCmsProjectDir(projectId)
  return { id: projectId }
}
