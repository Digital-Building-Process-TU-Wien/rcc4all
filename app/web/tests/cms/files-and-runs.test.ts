import type { CmsDbHandle } from '../../cms-layer/server/db'
import type { CmsUserRecord } from '../../cms-layer/server/db/schema'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, before, describe, it } from 'node:test'
import { eq } from 'drizzle-orm'
import { createCmsDb } from '../../cms-layer/server/db'
import { users } from '../../cms-layer/server/db/schema'
import {
  getAccessibleFileRevision,
  listProjectFileEntries,
  resolveAccessibleFileRevisionPath,
  uploadProjectFile,
} from '../../cms-layer/server/services/files'
import { createGroup } from '../../cms-layer/server/services/groups'
import { createProject } from '../../cms-layer/server/services/projects'
import { createUser } from '../../cms-layer/server/services/users'
import {
  createWorkflowRun,
  listProjectWorkflowRuns,
} from '../../cms-layer/server/services/workflow-runs'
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

describe('CMS Versioned File Storage & Workflow Runs', () => {
  let handle: CmsDbHandle
  let tempDir: string

  let superAdmin: CmsUserRecord
  let groupAdmin: CmsUserRecord
  let memberUser: CmsUserRecord
  let strangerUser: CmsUserRecord

  let publicProjectId: number
  let adminProjectId: number
  let memberProjectId: number

  async function fetchUser(id: number): Promise<CmsUserRecord> {
    const rows = await handle.db.select().from(users).where(eq(users.id, id)).limit(1)
    return rows[0]!
  }

  before(async () => {
    handle = await createCmsDb(':memory:')
    tempDir = await mkdtemp(join(tmpdir(), 'rcc4all-cms-files-test-'))

    const now = new Date().toISOString()
    const [sa] = await handle.db
      .insert(users)
      .values({
        name: 'Super Admin',
        email: 'files-super@test.com',
        passwordHash: await hashPassword('password123'),
        roles: ['super-admin'],
        createdAt: now,
        updatedAt: now,
      })
      .returning()
    superAdmin = sa!

    groupAdmin = await fetchUser((await createUser(handle.db, superAdmin, {
      name: 'Group Admin',
      email: 'files-ga@test.com',
      password: 'password123',
      roles: ['group-admin'],
    })).id)

    memberUser = await fetchUser((await createUser(handle.db, superAdmin, {
      name: 'Member User',
      email: 'files-member@test.com',
      password: 'password123',
      roles: ['user'],
    })).id)

    strangerUser = await fetchUser((await createUser(handle.db, superAdmin, {
      name: 'Stranger User',
      email: 'files-stranger@test.com',
      password: 'password123',
      roles: ['user'],
    })).id)

    const rootGroup = await createGroup(handle.db, superAdmin, {
      title: 'Team Root',
      adminIds: [groupAdmin.id],
    })
    const childGroup = await createGroup(handle.db, superAdmin, {
      title: 'Team Child',
      parentId: rootGroup.id,
      userIds: [memberUser.id],
    })
    const publicGroup = await createGroup(handle.db, superAdmin, {
      title: 'public',
    })

    publicProjectId = (await createProject(handle.db, superAdmin, {
      title: 'Public Project',
      groupId: publicGroup.id,
    })).id

    adminProjectId = (await createProject(handle.db, groupAdmin, {
      title: 'Admin Project',
      groupId: childGroup.id,
    })).id

    memberProjectId = (await createProject(handle.db, memberUser, {
      title: 'Member Project',
      groupId: childGroup.id,
    })).id
  })

  after(async () => {
    handle.close()
    await rm(tempDir, { recursive: true, force: true })
  })

  it('uploads immutable revisions with auto-incrementing revisionNumber, SHA-256, and disk storage', async () => {
    const rev1Data = new TextEncoder().encode('ISO-10303-21;\n/* v1 */\nEND-ISO-10303-21;\n')
    const rev2Data = new TextEncoder().encode('ISO-10303-21;\n/* v2 */\nEND-ISO-10303-21;\n')

    const r1 = await uploadProjectFile(handle.db, memberUser, memberProjectId, {
      entryKey: 'arch-model.ifc',
      type: 'IFC',
      filename: 'arch-v1.ifc',
      mimeType: 'application/octet-stream',
      data: rev1Data,
    }, tempDir)

    assert.equal(r1.revision.revisionNumber, 1)
    assert.equal(r1.entry.latestRevisionId, r1.revision.id)
    assert.equal(r1.revision.sha256, createHash('sha256').update(rev1Data).digest('hex'))

    // Uploading again under the same entryKey creates immutable Rev 2
    const r2 = await uploadProjectFile(handle.db, memberUser, memberProjectId, {
      entryKey: 'arch-model.ifc',
      type: 'IFC',
      filename: 'arch-v2.ifc',
      mimeType: 'application/octet-stream',
      data: rev2Data,
    }, tempDir)

    assert.equal(r2.revision.revisionNumber, 2)
    assert.equal(r2.entry.latestRevisionId, r2.revision.id)
    assert.equal(r2.entry.revisions?.length, 2)

    // Both revisions remain readable on disk
    const resolved1 = await resolveAccessibleFileRevisionPath(handle.db, memberUser, r1.revision.id, tempDir)
    const resolved2 = await resolveAccessibleFileRevisionPath(handle.db, memberUser, r2.revision.id, tempDir)
    assert.equal(await readFile(resolved1.absolutePath, 'utf-8'), new TextDecoder().decode(rev1Data))
    assert.equal(await readFile(resolved2.absolutePath, 'utf-8'), new TextDecoder().decode(rev2Data))

    // Conflicting file type on same entryKey returns 409
    await expectCmsError(
      () => uploadProjectFile(handle.db, memberUser, memberProjectId, {
        entryKey: 'arch-model.ifc',
        type: 'IDS',
        filename: 'wrong.ids',
        mimeType: 'application/xml',
        data: rev1Data,
      }, tempDir),
      409,
    )

    // Empty file returns 400
    await expectCmsError(
      () => uploadProjectFile(handle.db, memberUser, memberProjectId, {
        type: 'IFC',
        filename: 'empty.ifc',
        mimeType: 'application/octet-stream',
        data: new Uint8Array(0),
      }, tempDir),
      400,
    )
  })

  it('enforces RBAC on file listing, uploading, and revision downloads', async () => {
    const publicUpload = await uploadProjectFile(handle.db, superAdmin, publicProjectId, {
      entryKey: 'public.ifc',
      type: 'IFC',
      filename: 'public.ifc',
      mimeType: 'application/octet-stream',
      data: new TextEncoder().encode('public-ifc'),
    }, tempDir)

    const adminUpload = await uploadProjectFile(handle.db, groupAdmin, adminProjectId, {
      entryKey: 'admin-only.ids',
      type: 'IDS',
      filename: 'admin-only.ids',
      mimeType: 'application/xml',
      data: new TextEncoder().encode('<ids />'),
    }, tempDir)

    // Anonymous can read public files, but not private files
    const anonPublicFiles = await listProjectFileEntries(handle.db, null, publicProjectId)
    assert.equal(anonPublicFiles.length, 1)
    assert.equal((await getAccessibleFileRevision(handle.db, null, publicUpload.revision.id)).revision.id, publicUpload.revision.id)
    await expectCmsError(() => listProjectFileEntries(handle.db, null, adminProjectId), 403)
    await expectCmsError(() => getAccessibleFileRevision(handle.db, null, adminUpload.revision.id), 403)

    // Regular member can read adminProjectId (same group), but cannot upload to it
    const memberReadAdminFiles = await listProjectFileEntries(handle.db, memberUser, adminProjectId)
    assert.equal(memberReadAdminFiles.length, 1)
    await expectCmsError(
      () => uploadProjectFile(handle.db, memberUser, adminProjectId, {
        type: 'IFC',
        filename: 'sneaky.ifc',
        mimeType: 'application/octet-stream',
        data: new TextEncoder().encode('nope'),
      }, tempDir),
      403,
    )

    // Stranger cannot read or download private files
    await expectCmsError(() => listProjectFileEntries(handle.db, strangerUser, memberProjectId), 403)
    await expectCmsError(() => getAccessibleFileRevision(handle.db, strangerUser, adminUpload.revision.id), 403)

    // Inherited group admin CAN upload to memberUser's project in child group
    const gaUpload = await uploadProjectFile(handle.db, groupAdmin, memberProjectId, {
      entryKey: 'ga-check.json',
      type: 'Workflow JSON',
      filename: 'ga-check.json',
      mimeType: 'application/json',
      data: new TextEncoder().encode('{"nodes":[],"edges":[]}'),
    }, tempDir)
    assert.equal(gaUpload.revision.revisionNumber, 1)
  })

  it('enforces project-scoped file revisions on WorkflowRuns', async () => {
    const memberInput = await uploadProjectFile(handle.db, memberUser, memberProjectId, {
      entryKey: 'run-input.ifc',
      type: 'IFC',
      filename: 'run-input.ifc',
      mimeType: 'application/octet-stream',
      data: new TextEncoder().encode('input-ifc'),
    }, tempDir)

    const memberOutput = await uploadProjectFile(handle.db, memberUser, memberProjectId, {
      entryKey: 'run-output.json',
      type: 'Workflow JSON',
      filename: 'run-output.json',
      mimeType: 'application/json',
      data: new TextEncoder().encode('{"ok":true}'),
    }, tempDir)

    const otherProjectFile = await uploadProjectFile(handle.db, superAdmin, publicProjectId, {
      entryKey: 'cross-project.ifc',
      type: 'IFC',
      filename: 'cross-project.ifc',
      mimeType: 'application/octet-stream',
      data: new TextEncoder().encode('other-project'),
    }, tempDir)

    // Same-project revisions succeed
    const run = await createWorkflowRun(handle.db, memberUser, memberProjectId, {
      name: 'Baseline Check',
      status: 'completed',
      exitCode: 0,
      workflowRevisionId: memberOutput.revision.id,
      durationMs: 1234,
      inputRevisionIds: [memberInput.revision.id],
      outputRevisionIds: [memberOutput.revision.id],
    })
    assert.equal(run.name, 'Baseline Check')
    assert.equal(run.workflowRevisionId, memberOutput.revision.id)
    assert.equal(run.durationMs, 1234)
    assert.deepEqual(run.inputRevisionIds, [memberInput.revision.id])
    assert.deepEqual(run.outputRevisionIds, [memberOutput.revision.id])

    const listed = await listProjectWorkflowRuns(handle.db, memberUser, memberProjectId)
    assert.equal(listed.length, 1)
    assert.equal(listed[0]?.id, run.id)
    assert.equal(listed[0]?.workflowRevisionId, memberOutput.revision.id)
    assert.equal(listed[0]?.durationMs, 1234)

    // A workflow revision from another project is rejected (400)
    await expectCmsError(
      () => createWorkflowRun(handle.db, memberUser, memberProjectId, {
        name: 'Cross-project workflow',
        workflowRevisionId: otherProjectFile.revision.id,
      }),
      400,
    )

    // Cross-project input revision is rejected (400)
    await expectCmsError(
      () => createWorkflowRun(handle.db, memberUser, memberProjectId, {
        name: 'Cross-project input',
        inputRevisionIds: [otherProjectFile.revision.id],
      }),
      400,
    )

    // Cross-project output revision is rejected (400)
    await expectCmsError(
      () => createWorkflowRun(handle.db, memberUser, memberProjectId, {
        name: 'Cross-project output',
        outputRevisionIds: [otherProjectFile.revision.id],
      }),
      400,
    )

    // Non-existent revision ID is rejected (400)
    await expectCmsError(
      () => createWorkflowRun(handle.db, memberUser, memberProjectId, {
        name: 'Missing rev',
        inputRevisionIds: [999999],
      }),
      400,
    )

    // Regular member cannot create a run on another user's project (403)
    await expectCmsError(
      () => createWorkflowRun(handle.db, memberUser, adminProjectId, {
        name: 'Unauthorized run',
      }),
      403,
    )
  })

  it('stores concurrent revision uploads under unique non-colliding paths without overwriting bytes', async () => {
    const v1Bytes = new TextEncoder().encode('concurrent-payload-alpha')
    const v2Bytes = new TextEncoder().encode('concurrent-payload-beta')

    const [first, second] = await Promise.all([
      uploadProjectFile(handle.db, memberUser, memberProjectId, {
        entryKey: 'concurrent.ifc',
        type: 'IFC',
        filename: 'concurrent.ifc',
        mimeType: 'application/octet-stream',
        data: v1Bytes,
      }, tempDir),
      uploadProjectFile(handle.db, memberUser, memberProjectId, {
        entryKey: 'concurrent.ifc',
        type: 'IFC',
        filename: 'concurrent.ifc',
        mimeType: 'application/octet-stream',
        data: v2Bytes,
      }, tempDir),
    ])

    const revNumbers = [first.revision.revisionNumber, second.revision.revisionNumber].sort((a, b) => a - b)
    assert.deepEqual(revNumbers, [1, 2])

    const resolvedFirst = await resolveAccessibleFileRevisionPath(handle.db, memberUser, first.revision.id, tempDir)
    const resolvedSecond = await resolveAccessibleFileRevisionPath(handle.db, memberUser, second.revision.id, tempDir)
    assert.notEqual(resolvedFirst.absolutePath, resolvedSecond.absolutePath)
    assert.equal(await readFile(resolvedFirst.absolutePath, 'utf-8'), 'concurrent-payload-alpha')
    assert.equal(await readFile(resolvedSecond.absolutePath, 'utf-8'), 'concurrent-payload-beta')
  })
})
