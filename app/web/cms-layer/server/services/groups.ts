import type {
  CmsGroupDto,
  CmsGroupMembershipRole,
  CmsInheritedAdminDto,
  CmsReassignResultDto,
  CmsUserDto,
} from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsGroupRecord, CmsUserRecord } from '../db/schema'
import { and, asc, eq, inArray, isNull, ne } from 'drizzle-orm'
import { groupMemberships, groups, projects, users } from '../db/schema'
import {
  canManageGroup,
  getAccessibleGroupIds,
  getAdminGroupIds,
  getDescendantGroupIds,
  getGroupDepth,
  getSharedGroupUserIds,
  getSubtreeHeight,
  isSuperAdmin,
  MAX_GROUP_DEPTH,
} from '../utils/access'
import { toUserDto } from '../utils/auth'
import { CmsServiceError } from '../utils/errors'
import { ensureGroupAdminRole } from './users'

async function assertUniqueGroupTitle(
  db: Pick<CmsDb, 'select'>,
  title: string,
  parentId: number | null,
  excludeGroupId?: number,
): Promise<void> {
  const conditions = [
    eq(groups.title, title),
    parentId === null ? isNull(groups.parentId) : eq(groups.parentId, parentId),
  ]
  if (excludeGroupId !== undefined) {
    conditions.push(ne(groups.id, excludeGroupId))
  }

  const existing = await db
    .select({ id: groups.id })
    .from(groups)
    .where(and(...conditions))
    .limit(1)

  if (existing[0]) {
    throw new CmsServiceError(409, `A group named "${title}" already exists under this parent`)
  }
}

async function hydrateGroups(
  db: CmsDb,
  actor: CmsUserRecord | null,
  targetGroupIds: number[],
): Promise<CmsGroupDto[]> {
  if (targetGroupIds.length === 0)
    return []

  const [allGroups, allMemberships, allProjects] = await Promise.all([
    db.select().from(groups).orderBy(asc(groups.title), asc(groups.id)),
    db.select().from(groupMemberships),
    db.select({ id: projects.id, groupId: projects.groupId }).from(projects),
  ])

  const groupById = new Map<number, CmsGroupRecord>()
  const subgroupCountById = new Map<number, number>()
  for (const group of allGroups) {
    groupById.set(group.id, group)
    if (group.parentId !== null) {
      subgroupCountById.set(group.parentId, (subgroupCountById.get(group.parentId) ?? 0) + 1)
    }
  }

  const projectCountByGroupId = new Map<number, number>()
  for (const project of allProjects) {
    projectCountByGroupId.set(
      project.groupId,
      (projectCountByGroupId.get(project.groupId) ?? 0) + 1,
    )
  }

  const directAdminsByGroupId = new Map<number, number[]>()
  const directUsersByGroupId = new Map<number, number[]>()
  const neededUserIds = new Set<number>()

  for (const membership of allMemberships) {
    neededUserIds.add(membership.userId)
    if (membership.role === 'admin') {
      const list = directAdminsByGroupId.get(membership.groupId) ?? []
      list.push(membership.userId)
      directAdminsByGroupId.set(membership.groupId, list)
    }
    else {
      const list = directUsersByGroupId.get(membership.groupId) ?? []
      list.push(membership.userId)
      directUsersByGroupId.set(membership.groupId, list)
    }
  }

  const userById = new Map<number, CmsUserDto>()
  if (neededUserIds.size > 0) {
    const userRecords = await db
      .select()
      .from(users)
      .where(inArray(users.id, Array.from(neededUserIds)))
    for (const record of userRecords) {
      userById.set(record.id, toUserDto(record))
    }
  }

  const actorIsSuper = isSuperAdmin(actor)
  const adminGroupSet = new Set(
    actor && !actorIsSuper ? await getAdminGroupIds(db, actor.id) : [],
  )

  const targetSet = new Set(targetGroupIds)

  function computeDepth(groupId: number): number {
    let depth = 0
    let cursor: number | null = groupId
    const visited = new Set<number>()
    while (cursor !== null && !visited.has(cursor)) {
      visited.add(cursor)
      const current = groupById.get(cursor)
      if (!current)
        break
      depth += 1
      cursor = current.parentId
    }
    return depth
  }

  function computeInheritedAdmins(groupId: number): CmsInheritedAdminDto[] {
    const directAdminSet = new Set(directAdminsByGroupId.get(groupId) ?? [])
    const seenInherited = new Set<number>()
    const result: CmsInheritedAdminDto[] = []

    let cursor = groupById.get(groupId)?.parentId ?? null
    const visited = new Set<number>([groupId])

    while (cursor !== null && !visited.has(cursor)) {
      visited.add(cursor)
      const ancestor = groupById.get(cursor)
      if (!ancestor)
        break

      const ancestorAdminIds = directAdminsByGroupId.get(ancestor.id) ?? []
      for (const adminId of ancestorAdminIds) {
        if (directAdminSet.has(adminId) || seenInherited.has(adminId))
          continue
        const userDto = userById.get(adminId)
        if (!userDto)
          continue
        seenInherited.add(adminId)
        result.push({
          user: userDto,
          fromGroupId: ancestor.id,
          fromGroupTitle: ancestor.title,
        })
      }

      cursor = ancestor.parentId
    }

    return result
  }

  return allGroups
    .filter(group => targetSet.has(group.id))
    .map((group): CmsGroupDto => {
      // Never expose user PII (emails, names, roles) to unauthenticated callers.
      const adminUsers = actor
        ? (directAdminsByGroupId.get(group.id) ?? [])
            .map(id => userById.get(id))
            .filter((item): item is CmsUserDto => Boolean(item))
        : []
      const memberUsers = actor
        ? (directUsersByGroupId.get(group.id) ?? [])
            .map(id => userById.get(id))
            .filter((item): item is CmsUserDto => Boolean(item))
        : []

      return {
        id: group.id,
        title: group.title,
        parentId: group.parentId,
        depth: computeDepth(group.id),
        admins: adminUsers,
        users: memberUsers,
        inheritedAdmins: actor ? computeInheritedAdmins(group.id) : [],
        canManage: actorIsSuper || adminGroupSet.has(group.id),
        subgroupCount: subgroupCountById.get(group.id) ?? 0,
        projectCount: projectCountByGroupId.get(group.id) ?? 0,
        createdAt: group.createdAt,
        updatedAt: group.updatedAt,
      }
    })
}

export async function listGroups(
  db: CmsDb,
  actor: CmsUserRecord | null,
): Promise<CmsGroupDto[]> {
  const accessibleIds = await getAccessibleGroupIds(db, actor)
  return await hydrateGroups(db, actor, accessibleIds)
}

export async function getGroupById(
  db: CmsDb,
  actor: CmsUserRecord | null,
  groupId: number,
): Promise<CmsGroupDto> {
  const accessibleIds = await getAccessibleGroupIds(db, actor)
  if (!accessibleIds.includes(groupId)) {
    throw new CmsServiceError(403, 'You are not allowed to access this group')
  }
  const list = await hydrateGroups(db, actor, [groupId])
  const group = list[0]
  if (!group) {
    throw new CmsServiceError(404, 'Group not found')
  }
  return group
}

export interface CreateGroupInput {
  title: string
  parentId?: number | null
  adminIds?: number[]
  userIds?: number[]
}

export async function createGroup(
  db: CmsDb,
  actor: CmsUserRecord | null,
  input: CreateGroupInput,
): Promise<CmsGroupDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const parentId = input.parentId ?? null
  const actorIsSuper = isSuperAdmin(actor)

  if (parentId === null) {
    if (!actorIsSuper) {
      throw new CmsServiceError(403, 'Only super-admins can create root groups')
    }
  }
  else {
    const parentRows = await db.select().from(groups).where(eq(groups.id, parentId)).limit(1)
    if (!parentRows[0]) {
      throw new CmsServiceError(404, 'Parent group not found')
    }
    if (!(await canManageGroup(db, actor, parentId))) {
      throw new CmsServiceError(403, 'You cannot create subgroups under this group')
    }
    const parentDepth = await getGroupDepth(db, parentId)
    if (parentDepth + 1 > MAX_GROUP_DEPTH) {
      throw new CmsServiceError(400, `Maximum group nesting depth (${MAX_GROUP_DEPTH}) exceeded`)
    }
  }

  const title = input.title.trim()
  await assertUniqueGroupTitle(db, title, parentId)

  const adminIds = Array.from(new Set(input.adminIds ?? []))
  const userIds = Array.from(new Set(input.userIds ?? []))
  const allUserIds = Array.from(new Set([...adminIds, ...userIds]))

  if (allUserIds.length > 0) {
    const existingUsers = await db
      .select({ id: users.id })
      .from(users)
      .where(inArray(users.id, allUserIds))
    if (existingUsers.length !== allUserIds.length) {
      throw new CmsServiceError(400, 'One or more user IDs do not exist')
    }
    if (!actorIsSuper) {
      const visibleIds = new Set(await getSharedGroupUserIds(db, actor))
      if (!allUserIds.every(id => visibleIds.has(id))) {
        throw new CmsServiceError(403, 'You can only add users who share a group with you')
      }
    }
  }

  const now = new Date().toISOString()
  const [created] = await db
    .insert(groups)
    .values({
      title,
      parentId,
      createdAt: now,
      updatedAt: now,
    })
    .returning()

  if (!created) {
    throw new CmsServiceError(500, 'Failed to create group')
  }

  if (adminIds.length > 0) {
    await db
      .insert(groupMemberships)
      .values(adminIds.map(userId => ({ groupId: created.id, userId, role: 'admin' as const })))
      .onConflictDoNothing()
    await ensureGroupAdminRole(db, adminIds)
  }

  if (userIds.length > 0) {
    await db
      .insert(groupMemberships)
      .values(userIds.map(userId => ({ groupId: created.id, userId, role: 'member' as const })))
      .onConflictDoNothing()
  }

  const [dto] = await hydrateGroups(db, actor, [created.id])
  return dto!
}

export interface UpdateGroupInput {
  title?: string
  parentId?: number | null
}

export async function updateGroup(
  db: CmsDb,
  actor: CmsUserRecord | null,
  groupId: number,
  input: UpdateGroupInput,
): Promise<CmsGroupDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(groups).where(eq(groups.id, groupId)).limit(1)
  const existing = found[0]
  if (!existing) {
    throw new CmsServiceError(404, 'Group not found')
  }

  if (!(await canManageGroup(db, actor, groupId))) {
    throw new CmsServiceError(403, 'You are not allowed to update this group')
  }

  const nextTitle = input.title !== undefined ? input.title.trim() : existing.title
  const parentProvided = input.parentId !== undefined
  const nextParentId = parentProvided ? input.parentId! : existing.parentId

  if (parentProvided && nextParentId !== existing.parentId) {
    if (nextParentId === groupId) {
      throw new CmsServiceError(400, 'A group cannot be its own parent')
    }

    if (nextParentId === null) {
      if (!isSuperAdmin(actor)) {
        throw new CmsServiceError(403, 'Only super-admins can promote a group to root level')
      }
    }
    else {
      const targetParent = await db
        .select()
        .from(groups)
        .where(eq(groups.id, nextParentId))
        .limit(1)
      if (!targetParent[0]) {
        throw new CmsServiceError(404, 'Target parent group not found')
      }

      if (!(await canManageGroup(db, actor, nextParentId))) {
        throw new CmsServiceError(403, 'You cannot move a group into an unmanaged parent')
      }

      const descendants = await getDescendantGroupIds(db, groupId)
      if (descendants.includes(nextParentId)) {
        throw new CmsServiceError(400, 'Cannot move a group into one of its own descendants')
      }

      const [targetDepth, subtreeHeight] = await Promise.all([
        getGroupDepth(db, nextParentId),
        getSubtreeHeight(db, groupId),
      ])
      if (targetDepth + subtreeHeight > MAX_GROUP_DEPTH) {
        throw new CmsServiceError(
          400,
          `Moving this group would exceed maximum nesting depth (${MAX_GROUP_DEPTH})`,
        )
      }
    }
  }

  if (nextTitle !== existing.title || nextParentId !== existing.parentId) {
    await assertUniqueGroupTitle(db, nextTitle, nextParentId, groupId)
  }

  await db
    .update(groups)
    .set({
      title: nextTitle,
      parentId: nextParentId,
      updatedAt: new Date().toISOString(),
    })
    .where(eq(groups.id, groupId))

  const [dto] = await hydrateGroups(db, actor, [groupId])
  return dto!
}

export async function deleteGroup(
  db: CmsDb,
  actor: CmsUserRecord | null,
  groupId: number,
): Promise<{ id: number }> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(groups).where(eq(groups.id, groupId)).limit(1)
  if (!found[0]) {
    throw new CmsServiceError(404, 'Group not found')
  }

  if (!(await canManageGroup(db, actor, groupId))) {
    throw new CmsServiceError(403, 'You are not allowed to delete this group')
  }

  const [childGroups, groupProjects] = await Promise.all([
    db.select({ id: groups.id }).from(groups).where(eq(groups.parentId, groupId)),
    db.select({ id: projects.id }).from(projects).where(eq(projects.groupId, groupId)),
  ])

  if (childGroups.length > 0 || groupProjects.length > 0) {
    throw new CmsServiceError(
      409,
      'Group cannot be deleted while it still contains subgroups or projects',
      {
        subgroupCount: childGroups.length,
        projectCount: groupProjects.length,
      },
    )
  }

  await db.delete(groups).where(eq(groups.id, groupId))
  return { id: groupId }
}

export interface ReassignGroupChildrenInput {
  targetGroupId: number
  moveSubgroups?: boolean
  moveProjects?: boolean
  deleteAfter?: boolean
}

export async function reassignGroupChildren(
  db: CmsDb,
  actor: CmsUserRecord | null,
  sourceGroupId: number,
  input: ReassignGroupChildrenInput,
): Promise<CmsReassignResultDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const {
    targetGroupId,
    moveSubgroups = true,
    moveProjects = true,
    deleteAfter = false,
  } = input

  if (sourceGroupId === targetGroupId) {
    throw new CmsServiceError(400, 'Target group must be different from the source group')
  }

  const [sourceRows, targetRows] = await Promise.all([
    db.select().from(groups).where(eq(groups.id, sourceGroupId)).limit(1),
    db.select().from(groups).where(eq(groups.id, targetGroupId)).limit(1),
  ])

  if (!sourceRows[0]) {
    throw new CmsServiceError(404, 'Source group not found')
  }
  if (!targetRows[0]) {
    throw new CmsServiceError(404, 'Target group not found')
  }

  const [canManageSource, canManageTarget] = await Promise.all([
    canManageGroup(db, actor, sourceGroupId),
    canManageGroup(db, actor, targetGroupId),
  ])

  if (!canManageSource || !canManageTarget) {
    throw new CmsServiceError(403, 'You must be allowed to manage both the source and target groups')
  }

  return await db.transaction(async (tx) => {
    let movedSubgroups = 0
    let movedProjects = 0
    const now = new Date().toISOString()

    if (moveSubgroups) {
      const children = await tx
        .select()
        .from(groups)
        .where(eq(groups.parentId, sourceGroupId))

      if (children.length > 0) {
        const sourceDescendants = await getDescendantGroupIds(tx, sourceGroupId)
        if (sourceDescendants.includes(targetGroupId)) {
          throw new CmsServiceError(
            400,
            'Cannot move subgroups into a descendant of the source group',
          )
        }

        const targetDepth = await getGroupDepth(tx, targetGroupId)
        for (const child of children) {
          const childHeight = await getSubtreeHeight(tx, child.id)
          if (targetDepth + childHeight > MAX_GROUP_DEPTH) {
            throw new CmsServiceError(
              400,
              `Moving subgroup "${child.title}" would exceed maximum nesting depth (${MAX_GROUP_DEPTH})`,
            )
          }
          await assertUniqueGroupTitle(tx, child.title, targetGroupId, child.id)
        }

        await tx
          .update(groups)
          .set({ parentId: targetGroupId, updatedAt: now })
          .where(eq(groups.parentId, sourceGroupId))

        movedSubgroups = children.length
      }
    }

    if (moveProjects) {
      const sourceProjects = await tx
        .select({ id: projects.id })
        .from(projects)
        .where(eq(projects.groupId, sourceGroupId))

      if (sourceProjects.length > 0) {
        await tx
          .update(projects)
          .set({ groupId: targetGroupId, updatedAt: now })
          .where(eq(projects.groupId, sourceGroupId))

        movedProjects = sourceProjects.length
      }
    }

    let deletedSourceGroup = false
    if (deleteAfter) {
      const [remainingChildren, remainingProjects] = await Promise.all([
        tx.select({ id: groups.id }).from(groups).where(eq(groups.parentId, sourceGroupId)),
        tx.select({ id: projects.id }).from(projects).where(eq(projects.groupId, sourceGroupId)),
      ])

      if (remainingChildren.length > 0 || remainingProjects.length > 0) {
        throw new CmsServiceError(
          409,
          'Cannot delete group because subgroups or projects still remain',
          {
            subgroupCount: remainingChildren.length,
            projectCount: remainingProjects.length,
          },
        )
      }

      await tx.delete(groups).where(eq(groups.id, sourceGroupId))
      deletedSourceGroup = true
    }

    return {
      movedSubgroups,
      movedProjects,
      deletedSourceGroup,
    }
  })
}

export async function setGroupMembers(
  db: CmsDb,
  actor: CmsUserRecord | null,
  groupId: number,
  input: { adminIds: number[], userIds: number[] },
): Promise<CmsGroupDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select({ id: groups.id }).from(groups).where(eq(groups.id, groupId)).limit(1)
  if (!found[0]) {
    throw new CmsServiceError(404, 'Group not found')
  }

  if (!(await canManageGroup(db, actor, groupId))) {
    throw new CmsServiceError(403, 'You are not allowed to manage members of this group')
  }

  const adminIds = Array.from(new Set(input.adminIds))
  const userIds = Array.from(new Set(input.userIds))
  const allUserIds = Array.from(new Set([...adminIds, ...userIds]))

  if (allUserIds.length > 0) {
    const existingUsers = await db
      .select({ id: users.id })
      .from(users)
      .where(inArray(users.id, allUserIds))
    if (existingUsers.length !== allUserIds.length) {
      throw new CmsServiceError(400, 'One or more user IDs do not exist')
    }
    if (!isSuperAdmin(actor)) {
      const visibleIds = new Set(await getSharedGroupUserIds(db, actor))
      if (!allUserIds.every(id => visibleIds.has(id))) {
        throw new CmsServiceError(403, 'You can only add users who share a group with you')
      }
    }
  }

  await db.transaction(async (tx) => {
    await tx.delete(groupMemberships).where(eq(groupMemberships.groupId, groupId))

    const rows = [
      ...adminIds.map(userId => ({ groupId, userId, role: 'admin' as const })),
      ...userIds.map(userId => ({ groupId, userId, role: 'member' as const })),
    ]
    if (rows.length > 0) {
      await tx.insert(groupMemberships).values(rows).onConflictDoNothing()
    }
  })

  if (adminIds.length > 0) {
    await ensureGroupAdminRole(db, adminIds)
  }

  const [dto] = await hydrateGroups(db, actor, [groupId])
  return dto!
}

export async function addGroupMember(
  db: CmsDb,
  actor: CmsUserRecord | null,
  groupId: number,
  userId: number,
  role: CmsGroupMembershipRole,
): Promise<CmsGroupDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }
  if (!(await canManageGroup(db, actor, groupId))) {
    throw new CmsServiceError(403, 'You are not allowed to manage members of this group')
  }

  const [groupRow, userRow] = await Promise.all([
    db.select({ id: groups.id }).from(groups).where(eq(groups.id, groupId)).limit(1),
    db.select({ id: users.id }).from(users).where(eq(users.id, userId)).limit(1),
  ])
  if (!groupRow[0])
    throw new CmsServiceError(404, 'Group not found')
  if (!userRow[0])
    throw new CmsServiceError(404, 'User not found')

  if (!isSuperAdmin(actor)) {
    const visibleIds = await getSharedGroupUserIds(db, actor)
    if (!visibleIds.includes(userId)) {
      throw new CmsServiceError(403, 'You can only add users who share a group with you')
    }
  }

  await db
    .insert(groupMemberships)
    .values({ groupId, userId, role })
    .onConflictDoNothing()

  if (role === 'admin') {
    await ensureGroupAdminRole(db, [userId])
  }

  const [dto] = await hydrateGroups(db, actor, [groupId])
  return dto!
}

export async function removeGroupMember(
  db: CmsDb,
  actor: CmsUserRecord | null,
  groupId: number,
  userId: number,
  role: CmsGroupMembershipRole,
): Promise<CmsGroupDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }
  if (!(await canManageGroup(db, actor, groupId))) {
    throw new CmsServiceError(403, 'You are not allowed to manage members of this group')
  }

  await db
    .delete(groupMemberships)
    .where(
      and(
        eq(groupMemberships.groupId, groupId),
        eq(groupMemberships.userId, userId),
        eq(groupMemberships.role, role),
      ),
    )

  const [dto] = await hydrateGroups(db, actor, [groupId])
  if (!dto) {
    throw new CmsServiceError(404, 'Group not found')
  }
  return dto
}
