import type { CreateUserInput, UpdateAccountInput, UpdateUserInput } from '../../shared/schemas/cms'
import type { CmsRole, CmsUserDto } from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsUserRecord } from '../db/schema'
import { asc, eq, inArray } from 'drizzle-orm'
import { groupMemberships, groups, users } from '../db/schema'
import {
  getAdminGroupIds,
  getSharedGroupUserIds,
  getUserMembershipGroupIds,
  isGroupAdmin,
  isSuperAdmin,
} from '../utils/access'
import {
  hashPassword,
  normalizeEmail,
  revokeUserSessions,
  toUserDto,
  verifyPassword,
} from '../utils/auth'
import { CmsServiceError } from '../utils/errors'

function dedupeRoles(roles: CmsRole[]): CmsRole[] {
  return Array.from(new Set(roles))
}

function rolesEqual(left: CmsRole[], right: CmsRole[]): boolean {
  const a = [...new Set(left)].sort()
  const b = [...new Set(right)].sort()
  return a.length === b.length && a.every((role, index) => role === b[index])
}

export async function ensureGroupAdminRole(db: CmsDb, userIds: number[]): Promise<void> {
  if (userIds.length === 0)
    return

  const records = await db
    .select()
    .from(users)
    .where(inArray(users.id, userIds))

  const now = new Date().toISOString()
  for (const record of records) {
    if (record.roles.includes('super-admin') || record.roles.includes('group-admin'))
      continue
    const nextRoles = dedupeRoles([...record.roles, 'group-admin'])
    await db
      .update(users)
      .set({ roles: nextRoles, updatedAt: now })
      .where(eq(users.id, record.id))
  }
}

export async function listUsers(
  db: CmsDb,
  actor: CmsUserRecord | null,
  search?: string,
): Promise<CmsUserDto[]> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  let rows: CmsUserRecord[]
  if (isSuperAdmin(actor)) {
    rows = await db.select().from(users).orderBy(asc(users.name), asc(users.email))
  }
  else {
    const visibleIds = await getSharedGroupUserIds(db, actor)
    rows = visibleIds.length > 0
      ? await db
          .select()
          .from(users)
          .where(inArray(users.id, visibleIds))
          .orderBy(asc(users.name), asc(users.email))
      : []
  }

  const query = search?.trim().toLowerCase()
  const filtered = query
    ? rows.filter(user =>
        user.name.toLowerCase().includes(query) || user.email.toLowerCase().includes(query),
      )
    : rows

  const membershipsByUserId = new Map<number, { groupId: number, groupTitle: string, role: 'admin' | 'member' }[]>()
  // Membership listing is always attached for the full user directory view.
  const userIds = filtered.map(user => user.id)
  if (userIds.length > 0) {
    const membershipRows = await db
      .select({
        userId: groupMemberships.userId,
        groupId: groupMemberships.groupId,
        role: groupMemberships.role,
        groupTitle: groups.title,
      })
      .from(groupMemberships)
      .innerJoin(groups, eq(groupMemberships.groupId, groups.id))
      .where(inArray(groupMemberships.userId, userIds))

    for (const row of membershipRows) {
      const list = membershipsByUserId.get(row.userId) ?? []
      list.push({ groupId: row.groupId, groupTitle: row.groupTitle, role: row.role })
      membershipsByUserId.set(row.userId, list)
    }
    for (const list of membershipsByUserId.values()) {
      list.sort((left, right) => left.groupTitle.localeCompare(right.groupTitle))
    }
  }

  return filtered.map(user => ({
    ...toUserDto(user),
    memberships: membershipsByUserId.get(user.id) ?? [],
  }))
}

export async function createUser(
  db: CmsDb,
  actor: CmsUserRecord | null,
  input: CreateUserInput,
): Promise<CmsUserDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const actorIsSuper = isSuperAdmin(actor)
  const actorAdminGroupIds = actorIsSuper ? [] : await getAdminGroupIds(db, actor.id)
  const actorIsGroupAdmin = isGroupAdmin(actor) && actorAdminGroupIds.length > 0
  if (!actorIsSuper && !actorIsGroupAdmin) {
    throw new CmsServiceError(403, 'You are not allowed to create users')
  }

  let roles: CmsRole[] = dedupeRoles(input.roles?.length ? input.roles : ['user'])

  if (!actorIsSuper && roles.includes('super-admin')) {
    throw new CmsServiceError(403, 'Group admins cannot create super-admin users')
  }

  if (input.groupId !== undefined) {
    const targetGroup = await db
      .select({ id: groups.id })
      .from(groups)
      .where(eq(groups.id, input.groupId))
      .limit(1)
    if (!targetGroup[0]) {
      throw new CmsServiceError(404, 'Group not found')
    }

    if (!actorIsSuper && !actorAdminGroupIds.includes(input.groupId)) {
      throw new CmsServiceError(403, 'You cannot assign users to this group')
    }

    if (input.membershipRole === 'admin' && !roles.includes('super-admin') && !roles.includes('group-admin')) {
      roles = dedupeRoles([...roles, 'group-admin'])
    }
  }

  const email = normalizeEmail(input.email)
  const existing = await db.select({ id: users.id }).from(users).where(eq(users.email, email)).limit(1)
  if (existing[0]) {
    throw new CmsServiceError(409, 'A user with this email already exists')
  }

  const passwordHash = await hashPassword(input.password)
  const now = new Date().toISOString()

  const [created] = await db
    .insert(users)
    .values({
      email,
      name: input.name.trim(),
      passwordHash,
      roles,
      createdAt: now,
      updatedAt: now,
    })
    .returning()

  if (!created) {
    throw new CmsServiceError(500, 'Failed to create user')
  }

  if (input.groupId !== undefined) {
    const membershipRole = input.membershipRole ?? 'member'
    await db
      .insert(groupMemberships)
      .values({
        groupId: input.groupId,
        userId: created.id,
        role: membershipRole,
      })
      .onConflictDoNothing()
  }

  return toUserDto(created)
}

export async function updateUser(
  db: CmsDb,
  actor: CmsUserRecord | null,
  targetUserId: number,
  input: UpdateUserInput,
  options: { allowSelfPassword?: boolean } = {},
): Promise<CmsUserDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(users).where(eq(users.id, targetUserId)).limit(1)
  const target = found[0]
  if (!target) {
    throw new CmsServiceError(404, 'User not found')
  }

  const actorIsSuper = isSuperAdmin(actor)
  const actorAdminGroupIds = actorIsSuper ? [] : await getAdminGroupIds(db, actor.id)
  const actorIsGroupAdmin = isGroupAdmin(actor) && actorAdminGroupIds.length > 0
  const isSelf = actor.id === target.id

  if (!actorIsSuper) {
    if (isSelf && input.password !== undefined && !options.allowSelfPassword) {
      throw new CmsServiceError(403, 'Use the account endpoint with your current password to change your own password')
    }

    if (!isSelf) {
      if (!actorIsGroupAdmin) {
        throw new CmsServiceError(403, 'You are not allowed to update other users')
      }
      if (isSuperAdmin(target) || isGroupAdmin(target)) {
        throw new CmsServiceError(403, 'Group admins cannot update privileged users')
      }
      const targetGroupIds = await getUserMembershipGroupIds(db, target.id)
      const adminGroupSet = new Set(actorAdminGroupIds)
      if (targetGroupIds.length === 0 || !targetGroupIds.some(id => adminGroupSet.has(id))) {
        throw new CmsServiceError(403, 'You can only update users in groups you administer')
      }
      if (!targetGroupIds.every(id => adminGroupSet.has(id))) {
        throw new CmsServiceError(
          403,
          'You cannot update users who also belong to groups outside your administration',
        )
      }
    }

    if (input.roles !== undefined) {
      const requestedRoles = dedupeRoles(input.roles)
      const rolesChanged = !rolesEqual(requestedRoles, target.roles)
      if (rolesChanged) {
        if (!actorIsGroupAdmin) {
          throw new CmsServiceError(403, 'Regular users cannot modify roles')
        }
        if (requestedRoles.includes('super-admin')) {
          throw new CmsServiceError(403, 'Group admins cannot assign the super-admin role')
        }
      }
    }
  }
  else if (input.roles !== undefined) {
    const requestedRoles = dedupeRoles(input.roles)
    const removingSuperAdmin = target.roles.includes('super-admin') && !requestedRoles.includes('super-admin')
    if (removingSuperAdmin) {
      const allUsers = await db.select({ id: users.id, roles: users.roles }).from(users)
      const superAdminCount = allUsers.filter(u => u.roles.includes('super-admin')).length
      if (superAdminCount <= 1) {
        throw new CmsServiceError(409, 'Cannot remove the super-admin role from the last super-admin')
      }
    }
  }

  const updates: Partial<typeof users.$inferInsert> = {
    updatedAt: new Date().toISOString(),
  }

  if (input.name !== undefined) {
    updates.name = input.name.trim()
  }

  if (input.email !== undefined) {
    const normalized = normalizeEmail(input.email)
    if (normalized !== target.email) {
      const duplicate = await db
        .select({ id: users.id })
        .from(users)
        .where(eq(users.email, normalized))
        .limit(1)
      if (duplicate[0]) {
        throw new CmsServiceError(409, 'A user with this email already exists')
      }
      updates.email = normalized
    }
  }

  if (input.password !== undefined) {
    updates.passwordHash = await hashPassword(input.password)
  }

  const rolesChanged = input.roles !== undefined && !rolesEqual(dedupeRoles(input.roles), target.roles)
  if (input.roles !== undefined) {
    updates.roles = dedupeRoles(input.roles)
  }

  const [updated] = await db
    .update(users)
    .set(updates)
    .where(eq(users.id, target.id))
    .returning()

  if (!updated) {
    throw new CmsServiceError(500, 'Failed to update user')
  }

  if (updates.passwordHash !== undefined || rolesChanged) {
    await revokeUserSessions(db, target.id)
  }

  return toUserDto(updated)
}

export async function deleteUser(
  db: CmsDb,
  actor: CmsUserRecord | null,
  targetUserId: number,
): Promise<{ id: number }> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }
  if (!isSuperAdmin(actor)) {
    throw new CmsServiceError(403, 'Only super-admins can delete users')
  }

  const found = await db.select().from(users).where(eq(users.id, targetUserId)).limit(1)
  const target = found[0]
  if (!target) {
    throw new CmsServiceError(404, 'User not found')
  }

  if (target.roles.includes('super-admin')) {
    const allUsers = await db.select({ id: users.id, roles: users.roles }).from(users)
    const superAdminCount = allUsers.filter(u => u.roles.includes('super-admin')).length
    if (superAdminCount <= 1) {
      throw new CmsServiceError(409, 'Cannot delete the last super-admin')
    }
  }

  await db.delete(users).where(eq(users.id, target.id))
  return { id: target.id }
}

export async function updateOwnAccount(
  db: CmsDb,
  actor: CmsUserRecord | null,
  input: UpdateAccountInput,
): Promise<CmsUserDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  if (input.newPassword !== undefined) {
    if (!input.currentPassword) {
      throw new CmsServiceError(400, 'Current password is required to set a new password')
    }
    const valid = await verifyPassword(input.currentPassword, actor.passwordHash)
    if (!valid) {
      throw new CmsServiceError(400, 'Current password is incorrect')
    }
  }

  return await updateUser(db, actor, actor.id, {
    name: input.name,
    email: input.email,
    password: input.newPassword,
  }, { allowSelfPassword: true })
}
