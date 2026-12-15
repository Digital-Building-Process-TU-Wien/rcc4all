import type { CmsRole } from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsUserRecord } from '../db/schema'
import { and, eq, inArray, isNull, sql } from 'drizzle-orm'
import { groupMemberships, groups } from '../db/schema'

export const MAX_GROUP_DEPTH = 5
export const PUBLIC_GROUP_TITLE = 'public'

type DbOrTx = Pick<CmsDb, 'all' | 'select'>

export function hasRole(user: CmsUserRecord | null | undefined, role: CmsRole): boolean {
  return Boolean(user?.roles?.includes(role))
}

export function isSuperAdmin(user: CmsUserRecord | null | undefined): boolean {
  return hasRole(user, 'super-admin')
}

export function isGroupAdmin(user: CmsUserRecord | null | undefined): boolean {
  return hasRole(user, 'group-admin')
}

/**
 * Returns all group IDs where `userId` is a direct OR inherited admin
 * (using a single SQLite recursive CTE down the group hierarchy).
 */
export async function getAdminGroupIds(db: DbOrTx, userId: number): Promise<number[]> {
  const rows = await db.all<{ id: number }>(sql`
    WITH RECURSIVE admin_tree(id) AS (
      SELECT group_id FROM group_memberships WHERE user_id = ${userId} AND role = 'admin'
      UNION
      SELECT g.id FROM groups g INNER JOIN admin_tree at ON g.parent_id = at.id
    )
    SELECT id FROM admin_tree
  `)
  return rows.map(row => Number(row.id))
}

/** Returns direct member group IDs for `userId`. */
export async function getMemberGroupIds(db: DbOrTx, userId: number): Promise<number[]> {
  const rows = await db
    .select({ groupId: groupMemberships.groupId })
    .from(groupMemberships)
    .where(and(eq(groupMemberships.userId, userId), eq(groupMemberships.role, 'member')))

  return Array.from(new Set(rows.map(row => row.groupId)))
}

export async function getPublicGroupIds(db: DbOrTx): Promise<number[]> {
  const rows = await db
    .select({ id: groups.id })
    .from(groups)
    .where(and(eq(groups.title, PUBLIC_GROUP_TITLE), isNull(groups.parentId)))

  return rows.map(row => row.id)
}

/** Returns all group IDs where `userId` has any direct membership (member or admin). */
export async function getUserMembershipGroupIds(db: DbOrTx, userId: number): Promise<number[]> {
  const rows = await db
    .select({ groupId: groupMemberships.groupId })
    .from(groupMemberships)
    .where(eq(groupMemberships.userId, userId))

  return Array.from(new Set(rows.map(row => row.groupId)))
}

/** Returns all group IDs readable by `actor` (including anonymous `'public'`). */
export async function getAccessibleGroupIds(
  db: DbOrTx,
  actor: CmsUserRecord | null,
): Promise<number[]> {
  if (isSuperAdmin(actor)) {
    const allGroups = await db.select({ id: groups.id }).from(groups)
    return allGroups.map(group => group.id)
  }

  const publicIds = await getPublicGroupIds(db)
  if (!actor)
    return publicIds

  const [memberIds, adminIds] = await Promise.all([
    getMemberGroupIds(db, actor.id),
    getAdminGroupIds(db, actor.id),
  ])

  return Array.from(new Set([...publicIds, ...memberIds, ...adminIds]))
}

/** Returns all descendant group IDs strictly below `groupId`. */
export async function getDescendantGroupIds(db: DbOrTx, groupId: number): Promise<number[]> {
  const rows = await db.all<{ id: number }>(sql`
    WITH RECURSIVE descendants(id) AS (
      SELECT id FROM groups WHERE parent_id = ${groupId}
      UNION
      SELECT g.id FROM groups g INNER JOIN descendants d ON g.parent_id = d.id
    )
    SELECT id FROM descendants
  `)
  return rows.map(row => Number(row.id))
}

/** Returns the 1-based depth of `groupId` (root group = 1). */
export async function getGroupDepth(db: DbOrTx, groupId: number): Promise<number> {
  const rows = await db.all<{ depth: number | null }>(sql`
    WITH RECURSIVE ancestors(id, parent_id, depth) AS (
      SELECT id, parent_id, 1 FROM groups WHERE id = ${groupId}
      UNION ALL
      SELECT g.id, g.parent_id, a.depth + 1
      FROM groups g INNER JOIN ancestors a ON g.id = a.parent_id
      WHERE a.depth < 32
    )
    SELECT MAX(depth) AS depth FROM ancestors
  `)
  return Number(rows[0]?.depth ?? 0)
}

/** Returns the height of the subtree rooted at `groupId` (leaf = 1). */
export async function getSubtreeHeight(db: DbOrTx, groupId: number): Promise<number> {
  const rows = await db.all<{ height: number | null }>(sql`
    WITH RECURSIVE subtree(id, height) AS (
      SELECT id, 1 FROM groups WHERE id = ${groupId}
      UNION ALL
      SELECT g.id, s.height + 1
      FROM groups g INNER JOIN subtree s ON g.parent_id = s.id
      WHERE s.height < 32
    )
    SELECT MAX(height) AS height FROM subtree
  `)
  return Number(rows[0]?.height ?? 0)
}

/** Returns all user IDs that belong to any of the given `groupIds`. */
export async function getUserIdsInGroups(db: DbOrTx, groupIds: number[]): Promise<number[]> {
  if (groupIds.length === 0)
    return []

  const rows = await db
    .select({ userId: groupMemberships.userId })
    .from(groupMemberships)
    .where(inArray(groupMemberships.groupId, groupIds))

  return Array.from(new Set(rows.map(row => row.userId)))
}

/** Returns all user IDs visible to `actor` (shared groups + self). */
export async function getSharedGroupUserIds(
  db: DbOrTx,
  actor: CmsUserRecord,
): Promise<number[]> {
  const [memberIds, adminIds] = await Promise.all([
    getMemberGroupIds(db, actor.id),
    getAdminGroupIds(db, actor.id),
  ])
  const groupIds = Array.from(new Set([...memberIds, ...adminIds]))
  const peers = await getUserIdsInGroups(db, groupIds)
  return Array.from(new Set([actor.id, ...peers]))
}

export async function canManageGroup(
  db: DbOrTx,
  actor: CmsUserRecord | null,
  groupId: number,
): Promise<boolean> {
  if (!actor)
    return false
  if (isSuperAdmin(actor))
    return true
  const adminIds = await getAdminGroupIds(db, actor.id)
  return adminIds.includes(groupId)
}
