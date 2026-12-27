import type { CmsDb } from '../server/db'
import type { CmsGroupRecord, CmsProjectRecord, CmsUserRecord } from '../server/db/schema'
import type { CmsRole } from '../shared/types/cms'
import process from 'node:process'
import { and, eq, inArray, isNull } from 'drizzle-orm'
import { createCmsDb } from '../server/db'
import {
  fileEntries,
  fileRevisions,
  groupMemberships,
  groups,
  projects,
  sessions,
  users,
  workflowRunFiles,
  workflowRuns,
  workflowTemplates,
} from '../server/db/schema'
import { hashPassword, normalizeEmail } from '../server/utils/auth'
import { getCmsDbUrl } from '../server/utils/config'

async function ensureUser(
  db: CmsDb,
  args: { name: string, email: string, password: string, roles: CmsRole[] },
): Promise<CmsUserRecord> {
  const email = normalizeEmail(args.email)
  const existing = await db.select().from(users).where(eq(users.email, email)).limit(1)
  if (existing[0]) {
    const current = existing[0]
    const rolesMatch = current.roles.length === args.roles.length
      && args.roles.every(role => current.roles.includes(role))
    if (!rolesMatch || current.name !== args.name) {
      const [updated] = await db
        .update(users)
        .set({
          name: args.name,
          roles: args.roles,
          updatedAt: new Date().toISOString(),
        })
        .where(eq(users.id, current.id))
        .returning()
      return updated ?? current
    }
    return current
  }

  const now = new Date().toISOString()
  const [created] = await db
    .insert(users)
    .values({
      name: args.name,
      email,
      passwordHash: await hashPassword(args.password),
      roles: args.roles,
      createdAt: now,
      updatedAt: now,
    })
    .returning()

  return created!
}

async function ensureGroup(
  db: CmsDb,
  args: { title: string, parentId?: number | null, adminIds?: number[], userIds?: number[] },
): Promise<CmsGroupRecord> {
  const parentId = args.parentId ?? null
  const existing = await db
    .select()
    .from(groups)
    .where(
      and(
        eq(groups.title, args.title),
        parentId === null ? isNull(groups.parentId) : eq(groups.parentId, parentId),
      ),
    )
    .limit(1)

  let group = existing[0]
  if (!group) {
    const now = new Date().toISOString()
    const [created] = await db
      .insert(groups)
      .values({
        title: args.title,
        parentId,
        createdAt: now,
        updatedAt: now,
      })
      .returning()
    group = created!
  }

  for (const userId of args.adminIds ?? []) {
    await db
      .insert(groupMemberships)
      .values({ groupId: group.id, userId, role: 'admin' })
      .onConflictDoNothing()
  }

  for (const userId of args.userIds ?? []) {
    await db
      .insert(groupMemberships)
      .values({ groupId: group.id, userId, role: 'member' })
      .onConflictDoNothing()
  }

  return group
}

async function ensureProject(
  db: CmsDb,
  args: { title: string, description: string, groupId: number, creatorId: number },
): Promise<CmsProjectRecord> {
  const existing = await db
    .select()
    .from(projects)
    .where(and(eq(projects.title, args.title), eq(projects.groupId, args.groupId)))
    .limit(1)
  if (existing[0])
    return existing[0]

  const now = new Date().toISOString()
  const [created] = await db
    .insert(projects)
    .values({
      title: args.title,
      description: args.description,
      groupId: args.groupId,
      creatorId: args.creatorId,
      createdAt: now,
      updatedAt: now,
    })
    .returning()

  return created!
}

async function resetCmsDatabase(db: CmsDb): Promise<void> {
  await db.delete(workflowRunFiles)
  await db.delete(workflowRuns)
  await db.delete(workflowTemplates)
  await db.delete(fileRevisions)
  await db.delete(fileEntries)
  await db.delete(projects)
  await db.delete(groupMemberships)
  await db.delete(groups)
  await db.delete(sessions)
  await db.delete(users)
}

export async function seedCmsDatabase(db: CmsDb, options: { reset?: boolean } = {}): Promise<void> {
  if (options.reset)
    await resetCmsDatabase(db)

  await ensureUser(db, {
    name: 'Super Admin',
    email: 'super@test.com',
    password: '1234',
    roles: ['super-admin'],
  })

  const demoAdmin = await ensureUser(db, {
    name: 'Demo Admin',
    email: 'admin@test.com',
    password: '1234',
    roles: ['group-admin'],
  })

  const groupAdmin = await ensureUser(db, {
    name: 'Group Admin',
    email: 'group@test.com',
    password: '1234',
    roles: ['group-admin'],
  })

  const groupUser = await ensureUser(db, {
    name: 'Group User',
    email: 'user@test.com',
    password: '1234',
    roles: ['user'],
  })

  // Super-admins have implicit access to all groups and must not be listed as
  // explicit members. Clean up stale memberships from older seeds as well.
  const allUserRows = await db.select({ id: users.id, roles: users.roles }).from(users)
  const superAdminIds = allUserRows
    .filter(user => user.roles.includes('super-admin'))
    .map(user => user.id)
  if (superAdminIds.length > 0) {
    await db
      .delete(groupMemberships)
      .where(inArray(groupMemberships.userId, superAdminIds))
  }

  const testGroup = await ensureGroup(db, {
    title: 'test',
    adminIds: [demoAdmin.id, groupAdmin.id],
  })

  const testSubA = await ensureGroup(db, {
    title: 'test-sub-a',
    parentId: testGroup.id,
    userIds: [groupUser.id],
  })

  await ensureGroup(db, {
    title: 'test-sub-a-child',
    parentId: testSubA.id,
    userIds: [groupUser.id],
  })

  await ensureGroup(db, {
    title: 'test-sub-b',
    parentId: testGroup.id,
  })

  const publicGroup = await ensureGroup(db, {
    title: 'public',
    adminIds: [demoAdmin.id],
  })

  await ensureProject(db, {
    title: 'Public Seed Project',
    description: 'Public test project seeded for development.',
    groupId: publicGroup.id,
    creatorId: demoAdmin.id,
  })

  await ensureProject(db, {
    title: 'Private Seed Project',
    description: 'Private subgroup project seeded for development.',
    groupId: testSubA.id,
    creatorId: groupAdmin.id,
  })
}

async function main(): Promise<void> {
  const url = getCmsDbUrl()
  const reset = process.argv.includes('--reset')
  const handle = await createCmsDb(url)
  try {
    await seedCmsDatabase(handle.db, { reset })
    process.stdout.write(`${reset ? 'Reset and seeded' : 'Seeded'} CMS database at ${url}\n`)
  }
  finally {
    handle.close()
  }
}

main().catch((error) => {
  console.error('Failed to seed CMS database:', error)
  process.exitCode = 1
})
