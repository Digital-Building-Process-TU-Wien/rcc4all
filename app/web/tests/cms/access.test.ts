import type { CmsDbHandle } from '../../cms-layer/server/db'
import type { CmsUserRecord } from '../../cms-layer/server/db/schema'
import assert from 'node:assert/strict'
import { after, before, describe, it } from 'node:test'
import { eq } from 'drizzle-orm'
import { createCmsDb } from '../../cms-layer/server/db'
import { users } from '../../cms-layer/server/db/schema'
import {
  addGroupMember,
  createGroup,
  deleteGroup,
  getGroupById,
  listGroups,
  reassignGroupChildren,
  removeGroupMember,
  updateGroup,
} from '../../cms-layer/server/services/groups'
import {
  createProject,
  hardDeleteProject,
  listProjects,
  restoreProject,
  softDeleteProject,
  updateProject,
} from '../../cms-layer/server/services/projects'
import { createUser, updateOwnAccount } from '../../cms-layer/server/services/users'
import {
  authenticateCredentials,
  createSession,
  getSessionUser,
  hashPassword,
  revokeSession,
} from '../../cms-layer/server/utils/auth'
import { shouldBlockCmsRequest } from '../../cms-layer/server/utils/config'
import { isCmsServiceError } from '../../cms-layer/server/utils/errors'

async function expectCmsError(fn: () => Promise<unknown>, expectedStatus: number) {
  let caught: unknown
  try {
    await fn()
  }
  catch (error) {
    caught = error
  }
  assert.ok(isCmsServiceError(caught), `Expected CmsServiceError(${expectedStatus}), got ${String(caught)}`)
  assert.equal(caught.statusCode, expectedStatus, `Expected status ${expectedStatus}, got ${caught.statusCode}: ${caught.message}`)
  return caught
}

describe('CMS Access Control, Group Hierarchy & Guard Tests', () => {
  let handle: CmsDbHandle
  let superAdmin: CmsUserRecord
  let rootAdmin: CmsUserRecord
  let unrelatedAdmin: CmsUserRecord
  let regularUser: CmsUserRecord
  let strangerUser: CmsUserRecord

  let rootGroupId: number
  let childGroupId: number
  let publicGroupId: number
  let unrelatedGroupId: number

  let childProjectId: number
  let publicProjectId: number
  let ownerProjectId: number

  async function fetchUserRecord(id: number): Promise<CmsUserRecord> {
    const rows = await handle.db.select().from(users).where(eq(users.id, id)).limit(1)
    return rows[0]!
  }

  before(async () => {
    handle = await createCmsDb(':memory:')
    const now = new Date().toISOString()

    // Bootstrap first super-admin directly in DB
    const [sa] = await handle.db
      .insert(users)
      .values({
        name: 'Super Admin',
        email: 'super-admin@test.com',
        passwordHash: await hashPassword('password123'),
        roles: ['super-admin'],
        createdAt: now,
        updatedAt: now,
      })
      .returning()
    superAdmin = sa!

    const raDto = await createUser(handle.db, superAdmin, {
      name: 'Root Admin',
      email: 'root-admin@test.com',
      password: 'password123',
      roles: ['group-admin'],
    })
    rootAdmin = await fetchUserRecord(raDto.id)

    const uaDto = await createUser(handle.db, superAdmin, {
      name: 'Unrelated Admin',
      email: 'unrelated-admin@test.com',
      password: 'password123',
      roles: ['group-admin'],
    })
    unrelatedAdmin = await fetchUserRecord(uaDto.id)

    const ruDto = await createUser(handle.db, superAdmin, {
      name: 'Regular User',
      email: 'regular-user@test.com',
      password: 'password123',
      roles: ['user'],
    })
    regularUser = await fetchUserRecord(ruDto.id)

    const suDto = await createUser(handle.db, superAdmin, {
      name: 'Stranger User',
      email: 'stranger-user@test.com',
      password: 'password123',
      roles: ['user'],
    })
    strangerUser = await fetchUserRecord(suDto.id)

    const rootGroup = await createGroup(handle.db, superAdmin, {
      title: 'Root Group',
      adminIds: [rootAdmin.id],
    })
    rootGroupId = rootGroup.id

    const childGroup = await createGroup(handle.db, superAdmin, {
      title: 'Child Group',
      parentId: rootGroupId,
      userIds: [regularUser.id],
    })
    childGroupId = childGroup.id

    const unrelatedGroup = await createGroup(handle.db, superAdmin, {
      title: 'Unrelated Group',
      adminIds: [unrelatedAdmin.id],
    })
    unrelatedGroupId = unrelatedGroup.id

    const publicGroup = await createGroup(handle.db, superAdmin, {
      title: 'public',
    })
    publicGroupId = publicGroup.id

    const childProject = await createProject(handle.db, rootAdmin, {
      title: 'Child Project',
      groupId: childGroupId,
    })
    childProjectId = childProject.id

    const publicProject = await createProject(handle.db, superAdmin, {
      title: 'Public Project',
      groupId: publicGroupId,
    })
    publicProjectId = publicProject.id

    const ownerProject = await createProject(handle.db, regularUser, {
      title: 'Owner Project',
      groupId: childGroupId,
    })
    ownerProjectId = ownerProject.id
  })

  after(() => {
    handle.close()
  })

  it('CMS guard blocks /api/cms/** when disabled and allows non-CMS routes', () => {
    assert.equal(shouldBlockCmsRequest('/api/cms/auth/me', false), true)
    assert.equal(shouldBlockCmsRequest('/api/cms/groups?foo=1', false), true)
    assert.equal(shouldBlockCmsRequest('/api/cms', false), true)
    assert.equal(shouldBlockCmsRequest('/api/dev-files', false), false)
    assert.equal(shouldBlockCmsRequest('/api/dev-files', false), false)
    assert.equal(shouldBlockCmsRequest('/api/cms/groups', true), false)
  })

  it('Auth & sessions: verifies credentials, manages sessions, and enforces current password on account update', async () => {
    const authed = await authenticateCredentials(handle.db, 'ROOT-ADMIN@test.com', 'password123')
    assert.equal(authed?.id, rootAdmin.id)
    assert.equal(await authenticateCredentials(handle.db, 'root-admin@test.com', 'wrong'), null)

    const session = await createSession(handle.db, rootAdmin.id, 1)
    const sessionUser = await getSessionUser(handle.db, session.token)
    assert.equal(sessionUser?.id, rootAdmin.id)

    await revokeSession(handle.db, session.token)
    assert.equal(await getSessionUser(handle.db, session.token), null)

    await expectCmsError(
      () => updateOwnAccount(handle.db, strangerUser, { currentPassword: 'wrong', newPassword: 'newpassword123' }),
      400,
    )

    const updatedAccount = await updateOwnAccount(handle.db, strangerUser, {
      name: 'Stranger Updated',
      currentPassword: 'password123',
      newPassword: 'newpassword123',
    })
    assert.equal(updatedAccount.name, 'Stranger Updated')
    const reauthed = await authenticateCredentials(handle.db, 'stranger-user@test.com', 'newpassword123')
    assert.equal(reauthed?.id, strangerUser.id)
  })

  it('Inheritance: Root Group Admin can update Child Group and appears in inheritedAdmins', async () => {
    const updated = await updateGroup(handle.db, rootAdmin, childGroupId, {
      title: 'Child Group Updated by Root',
    })
    assert.equal(updated.title, 'Child Group Updated by Root')
    assert.equal(updated.canManage, true)
    assert.equal(updated.inheritedAdmins.length, 1)
    assert.equal(updated.inheritedAdmins[0]?.user.id, rootAdmin.id)
    assert.equal(updated.inheritedAdmins[0]?.fromGroupId, rootGroupId)
  })

  it('Isolation: Unrelated Group Admin cannot update Child Group', async () => {
    await expectCmsError(
      () => updateGroup(handle.db, unrelatedAdmin, childGroupId, { title: 'Manipulated' }),
      403,
    )
    const unchanged = await getGroupById(handle.db, superAdmin, childGroupId)
    assert.notEqual(unchanged.title, 'Manipulated')
  })

  it('Scoping & Public Access: regular user, stranger, and anonymous read rules', async () => {
    const regularProjects = await listProjects(handle.db, regularUser)
    assert.ok(regularProjects.some(p => p.id === childProjectId))
    assert.ok(regularProjects.some(p => p.id === publicProjectId))

    const strangerProjects = await listProjects(handle.db, strangerUser)
    assert.equal(strangerProjects.some(p => p.id === childProjectId), false)
    assert.ok(strangerProjects.some(p => p.id === publicProjectId))

    const anonProjects = await listProjects(handle.db, null)
    assert.deepEqual(anonProjects.map(p => p.id), [publicProjectId])

    const anonGroups = await listGroups(handle.db, null)
    assert.deepEqual(anonGroups.map(g => g.id), [publicGroupId])
  })

  it('Authorization: regular user cannot update group or another user project, but CAN create & manage own project', async () => {
    await expectCmsError(
      () => updateGroup(handle.db, regularUser, childGroupId, { title: 'Nope' }),
      403,
    )
    await expectCmsError(
      () => updateProject(handle.db, regularUser, childProjectId, { title: 'Nope' }),
      403,
    )

    // Regular user CANNOT create a project in an unrelated group
    await expectCmsError(
      () => createProject(handle.db, regularUser, { title: 'Unauthorized', groupId: unrelatedGroupId }),
      403,
    )

    // Regular user CAN create & update a project in their own member group
    const created = await createProject(handle.db, regularUser, {
      title: 'Member Created Project',
      groupId: childGroupId,
    })
    assert.equal(created.creatorId, regularUser.id)
    const edited = await updateProject(handle.db, regularUser, created.id, {
      title: 'Member Edited Project',
    })
    assert.equal(edited.title, 'Member Edited Project')
  })

  it('Soft Delete & Hard Delete: owner soft-deletes/restores; only super-admin permanently deletes', async () => {
    const softDeleted = await softDeleteProject(handle.db, regularUser, ownerProjectId)
    assert.ok(softDeleted.deletedAt)

    const visibleAfterSoftDelete = await listProjects(handle.db, regularUser)
    assert.equal(visibleAfterSoftDelete.some(p => p.id === ownerProjectId), false)

    const restored = await restoreProject(handle.db, regularUser, ownerProjectId)
    assert.equal(restored.deletedAt, null)

    await expectCmsError(
      () => hardDeleteProject(handle.db, rootAdmin, ownerProjectId),
      403,
    )

    const hardDeleted = await hardDeleteProject(handle.db, superAdmin, ownerProjectId)
    assert.equal(hardDeleted.id, ownerProjectId)
  })

  it('Group moves: enforces cycle prevention, max depth 5, and permission scoping', async () => {
    // Build a 4-level chain under rootGroup (depths: root=1, a=2, b=3, c=4, d=5)
    const gA = await createGroup(handle.db, rootAdmin, { title: 'Depth-A', parentId: rootGroupId })
    const gB = await createGroup(handle.db, rootAdmin, { title: 'Depth-B', parentId: gA.id })
    const gC = await createGroup(handle.db, rootAdmin, { title: 'Depth-C', parentId: gB.id })
    const gD = await createGroup(handle.db, rootAdmin, { title: 'Depth-D', parentId: gC.id })
    assert.equal(gD.depth, 5)

    // Depth 6 creation is blocked
    await expectCmsError(
      () => createGroup(handle.db, rootAdmin, { title: 'Depth-E', parentId: gD.id }),
      400,
    )

    // Self-parenting & descendant cycles are blocked
    await expectCmsError(
      () => updateGroup(handle.db, rootAdmin, gA.id, { parentId: gA.id }),
      400,
    )
    await expectCmsError(
      () => updateGroup(handle.db, rootAdmin, gA.id, { parentId: gC.id }),
      400,
    )

    // Subtree height check on move: moving gB (height 3: B->C->D) under gC or under a depth-3 node fails
    const siblingL2 = await createGroup(handle.db, rootAdmin, { title: 'Sibling-L2', parentId: rootGroupId })
    const siblingL3 = await createGroup(handle.db, rootAdmin, { title: 'Sibling-L3', parentId: siblingL2.id })
    await expectCmsError(
      () => updateGroup(handle.db, rootAdmin, gB.id, { parentId: siblingL3.id }),
      400,
    )

    // Moving gB (height 3) under siblingL2 (depth 2) gives max depth 2 + 3 = 5 → allowed!
    const moved = await updateGroup(handle.db, rootAdmin, gB.id, { parentId: siblingL2.id })
    assert.equal(moved.parentId, siblingL2.id)
    assert.equal(moved.depth, 3)

    // Group admin cannot move into an unmanaged group or promote to root
    await expectCmsError(
      () => updateGroup(handle.db, rootAdmin, gA.id, { parentId: unrelatedGroupId }),
      403,
    )
    await expectCmsError(
      () => updateGroup(handle.db, rootAdmin, gA.id, { parentId: null }),
      403,
    )

    // Super admin CAN promote to root
    const promoted = await updateGroup(handle.db, superAdmin, gA.id, { parentId: null })
    assert.equal(promoted.parentId, null)
    assert.equal(promoted.depth, 1)
  })

  it('Blocked delete (409) & atomic reassign-children + deleteAfter', async () => {
    const source = await createGroup(handle.db, rootAdmin, { title: 'Reassign Source', parentId: rootGroupId })
    const target = await createGroup(handle.db, rootAdmin, { title: 'Reassign Target', parentId: rootGroupId })
    const sub = await createGroup(handle.db, rootAdmin, { title: 'Moving Sub', parentId: source.id })
    const proj = await createProject(handle.db, rootAdmin, { title: 'Moving Proj', groupId: source.id })

    // Deleting non-empty group fails with 409 and counts
    const conflict = await expectCmsError(() => deleteGroup(handle.db, rootAdmin, source.id), 409)
    assert.deepEqual(conflict.data, { subgroupCount: 1, projectCount: 1 })

    // Cannot reassign subgroups into own descendant
    await expectCmsError(
      () => reassignGroupChildren(handle.db, rootAdmin, source.id, {
        targetGroupId: sub.id,
        moveSubgroups: true,
        moveProjects: true,
        deleteAfter: true,
      }),
      400,
    )

    // Atomic reassign + deleteAfter succeeds
    const result = await reassignGroupChildren(handle.db, rootAdmin, source.id, {
      targetGroupId: target.id,
      moveSubgroups: true,
      moveProjects: true,
      deleteAfter: true,
    })
    assert.deepEqual(result, {
      movedSubgroups: 1,
      movedProjects: 1,
      deletedSourceGroup: true,
    })

    const movedSub = await getGroupById(handle.db, rootAdmin, sub.id)
    assert.equal(movedSub.parentId, target.id)
    const targetProjects = await listProjects(handle.db, rootAdmin, { groupId: target.id })
    assert.ok(targetProjects.some(p => p.id === proj.id))

    // Empty group deletes cleanly
    const emptyGroup = await createGroup(handle.db, rootAdmin, { title: 'Empty Leaf', parentId: rootGroupId })
    const deleted = await deleteGroup(handle.db, rootAdmin, emptyGroup.id)
    assert.equal(deleted.id, emptyGroup.id)
  })

  it('Assigning a plain group member as group admin auto-ensures group-admin role', async () => {
    const plainDto = await createUser(handle.db, rootAdmin, {
      name: 'Plain Member',
      email: 'plain-member@test.com',
      password: 'password123',
      roles: ['user'],
      groupId: childGroupId,
      membershipRole: 'member',
    })

    await addGroupMember(handle.db, rootAdmin, childGroupId, plainDto.id, 'admin')
    const updatedUser = await fetchUserRecord(plainDto.id)
    assert.ok(updatedUser.roles.includes('group-admin'))
  })

  it('Super-admins are implicit-only and cannot be added as explicit group members', async () => {
    await addGroupMember(handle.db, superAdmin, publicGroupId, regularUser.id, 'member')

    const rejected = await expectCmsError(
      () => addGroupMember(handle.db, superAdmin, publicGroupId, superAdmin.id, 'admin'),
      400,
    )
    assert.match(rejected.message, /Super-admins/)

    const created = await createGroup(handle.db, superAdmin, {
      title: 'Super Admin Filtered',
      adminIds: [superAdmin.id, rootAdmin.id],
      userIds: [superAdmin.id, regularUser.id],
    })
    assert.deepEqual(created.admins.map(user => user.id), [rootAdmin.id])
    assert.deepEqual(created.users.map(user => user.id), [regularUser.id])

    const allGroups = await listGroups(handle.db, superAdmin)
    for (const group of allGroups) {
      assert.ok(!group.admins.some(user => user.id === superAdmin.id))
      assert.ok(!group.users.some(user => user.id === superAdmin.id))
      assert.ok(!group.inheritedAdmins.some(item => item.user.id === superAdmin.id))
    }
  })

  it('Anonymous group reads hide user PII and private subgroups named "public" stay private', async () => {
    const anonGroups = await listGroups(handle.db, null)
    const anonPublic = anonGroups.find(g => g.id === publicGroupId)
    assert.ok(anonPublic)
    assert.deepEqual(anonPublic.admins, [])
    assert.deepEqual(anonPublic.users, [])
    assert.deepEqual(anonPublic.inheritedAdmins, [])

    // A subgroup titled "public" under a private parent must NOT be visible to anonymous callers
    const nestedPublic = await createGroup(handle.db, rootAdmin, {
      title: 'public',
      parentId: rootGroupId,
    })
    const nestedProj = await createProject(handle.db, rootAdmin, {
      title: 'Private Nested Public Project',
      groupId: nestedPublic.id,
    })

    const anonGroupsAfter = await listGroups(handle.db, null)
    assert.ok(!anonGroupsAfter.some(g => g.id === nestedPublic.id))
    const anonProjects = await listProjects(handle.db, null)
    assert.ok(!anonProjects.some(p => p.id === nestedProj.id))
  })

  it('Removed project creator loses edit and move rights on their former project', async () => {
    const tempMemberDto = await createUser(handle.db, rootAdmin, {
      name: 'Evicted Creator',
      email: 'evicted-creator@test.com',
      password: 'password123',
      roles: ['user'],
      groupId: childGroupId,
      membershipRole: 'member',
    })
    const otherGroup = await createGroup(handle.db, superAdmin, {
      title: 'Evicted Creator Other Group',
      userIds: [tempMemberDto.id],
    })
    const tempMember = await fetchUserRecord(tempMemberDto.id)

    const proj = await createProject(handle.db, tempMember, {
      title: 'Creator Project',
      groupId: childGroupId,
    })

    // While a member, creator can update their project
    const edited = await updateProject(handle.db, tempMember, proj.id, { title: 'Edited Once' })
    assert.equal(edited.title, 'Edited Once')

    // Remove creator from childGroupId
    await removeGroupMember(handle.db, rootAdmin, childGroupId, tempMember.id, 'member')

    // Evicted creator can no longer edit, move out to another group, or soft-delete the project
    await expectCmsError(
      () => updateProject(handle.db, tempMember, proj.id, { title: 'After Removal' }),
      403,
    )
    await expectCmsError(
      () => updateProject(handle.db, tempMember, proj.id, { groupId: otherGroup.id }),
      403,
    )
    await expectCmsError(
      () => softDeleteProject(handle.db, tempMember, proj.id),
      403,
    )
  })
})
