import type { CmsDbHandle } from '../../cms-layer/server/db'
import type { CmsUserRecord } from '../../cms-layer/server/db/schema'
import assert from 'node:assert/strict'
import { after, before, describe, it } from 'node:test'
import { eq } from 'drizzle-orm'
import { createCmsDb } from '../../cms-layer/server/db'
import { users } from '../../cms-layer/server/db/schema'
import { addGroupMember, createGroup, setGroupMembers } from '../../cms-layer/server/services/groups'
import {
  createUser,
  deleteUser,
  listUsers,
  updateUser,
} from '../../cms-layer/server/services/users'
import { hashPassword } from '../../cms-layer/server/utils/auth'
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

describe('CMS User Collection Access Control', () => {
  let handle: CmsDbHandle
  let superAdminId: number
  let groupAdminId: number
  let anotherGroupAdminId: number
  let managedUserId: number
  let outsideUserId: number
  let managedGroupId: number
  let otherGroupId: number

  async function actorById(id: number): Promise<CmsUserRecord> {
    const rows = await handle.db.select().from(users).where(eq(users.id, id)).limit(1)
    return rows[0]!
  }

  before(async () => {
    handle = await createCmsDb(':memory:')
    const now = new Date().toISOString()

    const [sa] = await handle.db
      .insert(users)
      .values({
        name: 'Super Admin',
        email: 'ua-super@test.com',
        passwordHash: await hashPassword('password123'),
        roles: ['super-admin'],
        createdAt: now,
        updatedAt: now,
      })
      .returning()
    superAdminId = sa!.id

    const groupAdmin = await createUser(handle.db, sa!, {
      name: 'Group Admin',
      email: 'ua-groupadmin@test.com',
      password: 'password123',
      roles: ['group-admin'],
    })
    groupAdminId = groupAdmin.id

    const anotherGroupAdmin = await createUser(handle.db, sa!, {
      name: 'Another Group Admin',
      email: 'ua-anothergroupadmin@test.com',
      password: 'password123',
      roles: ['group-admin'],
    })
    anotherGroupAdminId = anotherGroupAdmin.id

    const managedUser = await createUser(handle.db, sa!, {
      name: 'Managed User',
      email: 'ua-managed@test.com',
      password: 'password123',
      roles: ['user'],
    })
    managedUserId = managedUser.id

    const outsideUser = await createUser(handle.db, sa!, {
      name: 'Outside User',
      email: 'ua-outside@test.com',
      password: 'password123',
      roles: ['user'],
    })
    outsideUserId = outsideUser.id

    const managedGroup = await createGroup(handle.db, sa!, {
      title: 'Managed Group',
      adminIds: [groupAdminId],
      userIds: [managedUserId],
    })
    managedGroupId = managedGroup.id

    const otherGroup = await createGroup(handle.db, sa!, {
      title: 'Other Group',
      adminIds: [anotherGroupAdminId],
    })
    otherGroupId = otherGroup.id
  })

  after(() => {
    handle.close()
  })

  describe('read', () => {
    it('super admin sees all users; regular user & group admin only see shared-group peers + self', async () => {
      const sa = await actorById(superAdminId)
      const ga = await actorById(groupAdminId)
      const mu = await actorById(managedUserId)

      const all = await listUsers(handle.db, sa)
      assert.equal(all.length, 5)

      const gaVisible = await listUsers(handle.db, ga)
      assert.deepEqual(gaVisible.map(u => u.id).sort(), [groupAdminId, managedUserId].sort())

      const muVisible = await listUsers(handle.db, mu)
      assert.deepEqual(muVisible.map(u => u.id).sort(), [groupAdminId, managedUserId].sort())

      await expectCmsError(() => listUsers(handle.db, null), 401)
    })
  })

  describe('create', () => {
    it('super admin and group admin can create users; regular user and anon cannot', async () => {
      const sa = await actorById(superAdminId)
      const ga = await actorById(groupAdminId)
      const mu = await actorById(managedUserId)

      const bySa = await createUser(handle.db, sa, {
        name: 'Created by SA',
        email: 'created-by-sa@test.com',
        password: 'password123',
        roles: ['user'],
      })
      assert.ok(bySa.id > 0)

      const byGa = await createUser(handle.db, ga, {
        name: 'Created by GA',
        email: 'created-by-ga@test.com',
        password: 'password123',
        roles: ['user'],
        groupId: managedGroupId,
        membershipRole: 'member',
      })
      assert.ok(byGa.id > 0)

      // Group admin cannot create and assign into an unmanaged group
      await expectCmsError(
        () => createUser(handle.db, ga, {
          name: 'Bad Group Assign',
          email: 'bad-group-assign@test.com',
          password: 'password123',
          groupId: otherGroupId,
        }),
        403,
      )

      await expectCmsError(
        () => createUser(handle.db, mu, {
          name: 'Sneaky',
          email: 'sneaky@test.com',
          password: 'password123',
        }),
        403,
      )

      await expectCmsError(
        () => createUser(handle.db, null, {
          name: 'Anon',
          email: 'anon@test.com',
          password: 'password123',
        }),
        401,
      )
    })
  })

  describe('update', () => {
    it('super admin can update regular users, group admins, and super admins', async () => {
      const sa = await actorById(superAdminId)
      assert.equal((await updateUser(handle.db, sa, managedUserId, { name: 'Managed (SA)' })).name, 'Managed (SA)')
      assert.equal((await updateUser(handle.db, sa, superAdminId, { name: 'Super (SA)' })).name, 'Super (SA)')
      assert.equal((await updateUser(handle.db, sa, groupAdminId, { name: 'GroupAdmin (SA)' })).name, 'GroupAdmin (SA)')
    })

    it('group admin can update managed user and self, but not super-admin, another group-admin, or outside user', async () => {
      const ga = await actorById(groupAdminId)
      assert.equal((await updateUser(handle.db, ga, managedUserId, { name: 'Managed (GA)' })).name, 'Managed (GA)')
      assert.equal((await updateUser(handle.db, ga, groupAdminId, { name: 'GroupAdmin (self)' })).name, 'GroupAdmin (self)')

      await expectCmsError(() => updateUser(handle.db, ga, superAdminId, { name: 'Attack' }), 403)
      await expectCmsError(() => updateUser(handle.db, ga, anotherGroupAdminId, { name: 'Attack' }), 403)
      await expectCmsError(() => updateUser(handle.db, ga, outsideUserId, { name: 'Attack' }), 403)
    })

    it('group admin cannot recruit outside users or hijack shared-group users', async () => {
      const sa = await actorById(superAdminId)
      const ga = await actorById(groupAdminId)

      // 1. Group admin cannot recruit an unseen outside user into their own group
      await expectCmsError(
        () => addGroupMember(handle.db, ga, managedGroupId, outsideUserId, 'member'),
        403,
      )
      await expectCmsError(
        () => setGroupMembers(handle.db, ga, managedGroupId, {
          adminIds: [groupAdminId],
          userIds: [managedUserId, outsideUserId],
        }),
        403,
      )
      await expectCmsError(
        () => createGroup(handle.db, ga, {
          title: 'Sneaky Subgroup',
          parentId: managedGroupId,
          userIds: [outsideUserId],
        }),
        403,
      )

      // 2. If a user belongs to BOTH managedGroup and an outside group, groupAdmin
      // cannot reset their password or edit their profile (prevents cross-group takeover)
      const sharedUser = await createUser(handle.db, sa, {
        name: 'Shared User',
        email: 'ua-shared@test.com',
        password: 'original-password',
        roles: ['user'],
      })
      await addGroupMember(handle.db, sa, managedGroupId, sharedUser.id, 'member')
      await addGroupMember(handle.db, sa, otherGroupId, sharedUser.id, 'member')

      await expectCmsError(
        () => updateUser(handle.db, ga, sharedUser.id, { password: 'hijacked-password' }),
        403,
      )
      await expectCmsError(
        () => updateUser(handle.db, ga, sharedUser.id, { email: 'hijacked@test.com' }),
        403,
      )

      // 3. A user strictly inside managedGroup's subtree CAN still have settings/password managed by ga
      const updatedManaged = await updateUser(handle.db, ga, managedUserId, {
        password: 'reset-by-group-admin',
      })
      assert.equal(updatedManaged.id, managedUserId)
    })

    it('regular user can update self, but cannot update another user', async () => {
      const mu = await actorById(managedUserId)
      assert.equal((await updateUser(handle.db, mu, managedUserId, { name: 'Managed (self)' })).name, 'Managed (self)')
      await expectCmsError(() => updateUser(handle.db, mu, outsideUserId, { name: 'Attack' }), 403)
    })
  })

  describe('privilege escalation', () => {
    it('group admin cannot escalate to super-admin or promote outside user, but can promote managed user to group-admin', async () => {
      const sa = await actorById(superAdminId)
      const ga = await actorById(groupAdminId)

      await expectCmsError(
        () => updateUser(handle.db, ga, managedUserId, { roles: ['super-admin'] }),
        403,
      )
      await expectCmsError(
        () => createUser(handle.db, ga, {
          name: 'Escalated',
          email: 'escalation-sa@test.com',
          password: 'password123',
          roles: ['super-admin'],
        }),
        403,
      )
      await expectCmsError(
        () => updateUser(handle.db, ga, outsideUserId, { roles: ['group-admin'] }),
        403,
      )

      const promoted = await updateUser(handle.db, ga, managedUserId, { roles: ['group-admin'] })
      assert.ok(promoted.roles.includes('group-admin'))
      // Restore managed user back to plain user
      await updateUser(handle.db, sa, managedUserId, { roles: ['user'] })

      const createdGa = await createUser(handle.db, ga, {
        name: 'GA Created Group Admin',
        email: 'escalation-ga@test.com',
        password: 'password123',
        roles: ['group-admin'],
      })
      assert.ok(createdGa.roles.includes('group-admin'))
    })

    it('regular user cannot escalate their own roles to group-admin or super-admin', async () => {
      const mu = await actorById(managedUserId)
      await expectCmsError(() => updateUser(handle.db, mu, managedUserId, { roles: ['super-admin'] }), 403)
      await expectCmsError(() => updateUser(handle.db, mu, managedUserId, { roles: ['group-admin'] }), 403)
    })

    it('super admin cannot demote the last super-admin', async () => {
      const sa = await actorById(superAdminId)
      await expectCmsError(() => updateUser(handle.db, sa, superAdminId, { roles: ['user'] }), 409)
    })
  })

  describe('delete', () => {
    it('only super admin can delete users, and cannot delete the last super-admin', async () => {
      const sa = await actorById(superAdminId)
      const ga = await actorById(groupAdminId)
      const mu = await actorById(managedUserId)

      const disposable = await createUser(handle.db, sa, {
        name: 'Disposable',
        email: 'disposable@test.com',
        password: 'password123',
        roles: ['user'],
      })

      await expectCmsError(() => deleteUser(handle.db, ga, managedUserId), 403)
      await expectCmsError(() => deleteUser(handle.db, ga, anotherGroupAdminId), 403)
      await expectCmsError(() => deleteUser(handle.db, mu, managedUserId), 403)
      await expectCmsError(() => deleteUser(handle.db, mu, outsideUserId), 403)
      await expectCmsError(() => deleteUser(handle.db, sa, superAdminId), 409)

      const deleted = await deleteUser(handle.db, sa, disposable.id)
      assert.equal(deleted.id, disposable.id)
    })
  })
})
