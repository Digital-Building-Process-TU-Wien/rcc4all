import type { CmsDbHandle } from '../../cms-layer/server/db'
import type { CmsUserRecord } from '../../cms-layer/server/db/schema'
import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, before, describe, it } from 'node:test'
import { eq } from 'drizzle-orm'
import { createCmsDb } from '../../cms-layer/server/db'
import { users } from '../../cms-layer/server/db/schema'
import {
  addTemplateToProject,
  copyWorkflowRevisionToProject,
  getFileRevisionPreview,
  uploadProjectFile,
} from '../../cms-layer/server/services/files'
import { createGroup } from '../../cms-layer/server/services/groups'
import { createProject } from '../../cms-layer/server/services/projects'
import {
  createTemplate,
  deleteTemplate,
  listTemplates,
} from '../../cms-layer/server/services/templates'
import { createUser } from '../../cms-layer/server/services/users'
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

const WORKFLOW_JSON = '{"nodes":[{"id":"n1"}],"edges":[]}\n'

describe('CMS Workflow Templates, Copying & File Preview', () => {
  let handle: CmsDbHandle
  let tempDir: string

  let superAdmin: CmsUserRecord
  let groupAdmin: CmsUserRecord
  let memberUser: CmsUserRecord
  let outsiderUser: CmsUserRecord

  let projectId: number
  let otherProjectByMemberId: number
  let adminProjectId: number

  let workflowRevisionId: number
  let ifcRevisionId: number

  async function fetchUser(id: number): Promise<CmsUserRecord> {
    const rows = await handle.db.select().from(users).where(eq(users.id, id)).limit(1)
    return rows[0]!
  }

  before(async () => {
    handle = await createCmsDb(':memory:')
    tempDir = await mkdtemp(join(tmpdir(), 'rcc4all-cms-templates-test-'))

    const now = new Date().toISOString()
    const [sa] = await handle.db
      .insert(users)
      .values({
        name: 'Super Admin',
        email: 'templates-super@test.com',
        passwordHash: await hashPassword('password123'),
        roles: ['super-admin'],
        createdAt: now,
        updatedAt: now,
      })
      .returning()
    superAdmin = sa!

    groupAdmin = await fetchUser((await createUser(handle.db, superAdmin, {
      name: 'Group Admin',
      email: 'templates-ga@test.com',
      password: 'password123',
      roles: ['group-admin'],
    })).id)

    memberUser = await fetchUser((await createUser(handle.db, superAdmin, {
      name: 'Member',
      email: 'templates-member@test.com',
      password: 'password123',
      roles: ['user'],
    })).id)

    outsiderUser = await fetchUser((await createUser(handle.db, superAdmin, {
      name: 'Outsider',
      email: 'templates-outsider@test.com',
      password: 'password123',
      roles: ['user'],
    })).id)

    const rootGroup = await createGroup(handle.db, superAdmin, {
      title: 'Templates Root',
      adminIds: [groupAdmin.id],
    })
    const childGroup = await createGroup(handle.db, superAdmin, {
      title: 'Templates Child',
      parentId: rootGroup.id,
      userIds: [memberUser.id],
    })

    projectId = (await createProject(handle.db, memberUser, {
      title: 'Templates Project',
      groupId: childGroup.id,
    })).id

    otherProjectByMemberId = (await createProject(handle.db, memberUser, {
      title: 'Templates Second Project',
      groupId: childGroup.id,
    })).id

    adminProjectId = (await createProject(handle.db, groupAdmin, {
      title: 'Admin Project',
      groupId: childGroup.id,
    })).id

    const uploadedWorkflow = await uploadProjectFile(handle.db, memberUser, projectId, {
      entryKey: 'base-workflow.json',
      type: 'Workflow JSON',
      filename: 'base-workflow.json',
      mimeType: 'application/json',
      data: new TextEncoder().encode(WORKFLOW_JSON),
    }, tempDir)
    workflowRevisionId = uploadedWorkflow.revision.id

    const uploadedIfc = await uploadProjectFile(handle.db, memberUser, projectId, {
      entryKey: 'model.ifc',
      type: 'IFC',
      filename: 'model.ifc',
      mimeType: 'application/octet-stream',
      data: new TextEncoder().encode('ISO-10303-21;\nEND-ISO-10303-21;\n'),
    }, tempDir)
    ifcRevisionId = uploadedIfc.revision.id
  })

  after(async () => {
    handle.close()
    await rm(tempDir, { recursive: true, force: true })
  })

  it('creates, lists, and deletes personal templates with ownership checks', async () => {
    await expectCmsError(
      () => listTemplates(handle.db, null),
      401,
    )

    const fromRevision = await createTemplate(handle.db, memberUser, {
      name: 'Revision Template',
      description: 'Built from an existing workflow',
      sourceRevisionId: workflowRevisionId,
    }, tempDir)
    assert.equal(fromRevision.name, 'Revision Template')
    assert.equal(fromRevision.ownerId, memberUser.id)
    assert.equal(fromRevision.sourceRevisionId, workflowRevisionId)
    assert.equal(fromRevision.sourceProjectId, projectId)
    assert.deepEqual(fromRevision.workflow, { nodes: [{ id: 'n1' }], edges: [] })

    const direct = await createTemplate(handle.db, memberUser, {
      name: 'Direct Template',
      workflow: { nodes: [], edges: [] },
    }, tempDir)
    assert.equal(direct.ownerId, memberUser.id)
    assert.equal(direct.sourceRevisionId, null)

    const memberTemplates = await listTemplates(handle.db, memberUser)
    assert.deepEqual(memberTemplates.map(template => template.id).sort((a, b) => (a ?? 0) - (b ?? 0)), [fromRevision.id, direct.id].sort((a, b) => a - b))

    // Templates are personal, not shared with other users.
    assert.deepEqual(await listTemplates(handle.db, groupAdmin), [])
    assert.deepEqual(await listTemplates(handle.db, superAdmin), [])

    // Non-workflow source revisions are rejected.
    await expectCmsError(
      () => createTemplate(handle.db, memberUser, {
        name: 'Bad Source',
        sourceRevisionId: ifcRevisionId,
      }, tempDir),
      400,
    )

    // Another user cannot delete or use the owner's template.
    await expectCmsError(
      () => deleteTemplate(handle.db, groupAdmin, direct.id),
      403,
    )
    await expectCmsError(
      () => addTemplateToProject(handle.db, groupAdmin, direct.id, adminProjectId, {}, tempDir),
      403,
    )

    const deleted = await deleteTemplate(handle.db, memberUser, direct.id)
    assert.equal(deleted.id, direct.id)
    await expectCmsError(
      () => deleteTemplate(handle.db, memberUser, direct.id),
      404,
    )

    const remaining = await listTemplates(handle.db, memberUser)
    assert.deepEqual(remaining.map(template => template.id), [fromRevision.id])
  })

  it('adds a template to a manageable project and versions by entry key', async () => {
    const template = await createTemplate(handle.db, memberUser, {
      name: 'Reusable Check',
      workflow: { nodes: [{ id: 'a' }], edges: [] },
    }, tempDir)

    const first = await addTemplateToProject(handle.db, memberUser, template.id, projectId, {
      entryKey: 'reusable-check',
    }, tempDir)
    assert.equal(first.entry.entryKey, 'reusable-check.json')
    assert.equal(first.entry.type, 'Workflow JSON')
    assert.equal(first.revision.revisionNumber, 1)

    const second = await addTemplateToProject(handle.db, memberUser, template.id, projectId, {
      entryKey: 'reusable-check',
    }, tempDir)
    assert.equal(second.entry.id, first.entry.id)
    assert.equal(second.revision.revisionNumber, 2)

    const preview = await getFileRevisionPreview(handle.db, memberUser, second.revision.id, tempDir)
    assert.equal(preview.kind, 'text')
    assert.match(preview.content ?? '', /"id": "a"/)

    // Members cannot add templates to projects they do not manage.
    await expectCmsError(
      () => addTemplateToProject(handle.db, memberUser, template.id, adminProjectId, {}, tempDir),
      403,
    )
  })

  it('copies workflow revisions across projects and rejects non-workflow sources', async () => {
    const copied = await copyWorkflowRevisionToProject(
      handle.db,
      memberUser,
      workflowRevisionId,
      otherProjectByMemberId,
      { entryKey: 'copied-workflow' },
      tempDir,
    )
    assert.equal(copied.projectId, otherProjectByMemberId)
    assert.equal(copied.entry.entryKey, 'copied-workflow.json')
    assert.equal(copied.entry.type, 'Workflow JSON')

    const preview = await getFileRevisionPreview(handle.db, memberUser, copied.revision.id, tempDir)
    assert.equal(preview.kind, 'text')
    assert.equal(preview.content, WORKFLOW_JSON)

    // Copying again to the same key appends a new revision.
    const again = await copyWorkflowRevisionToProject(
      handle.db,
      memberUser,
      workflowRevisionId,
      otherProjectByMemberId,
      { entryKey: 'copied-workflow' },
      tempDir,
    )
    assert.equal(again.revision.revisionNumber, 2)

    await expectCmsError(
      () => copyWorkflowRevisionToProject(handle.db, memberUser, ifcRevisionId, otherProjectByMemberId, {}, tempDir),
      400,
    )

    // Outsider cannot read the private source revision.
    await expectCmsError(
      () => copyWorkflowRevisionToProject(handle.db, outsiderUser, workflowRevisionId, otherProjectByMemberId, {}, tempDir),
      403,
    )
  })

  it('returns previews for text and images, flags unsupported and oversized files, and enforces access', async () => {
    const workflowPreview = await getFileRevisionPreview(handle.db, memberUser, workflowRevisionId, tempDir)
    assert.equal(workflowPreview.kind, 'text')
    assert.equal(workflowPreview.content, WORKFLOW_JSON)
    assert.equal(workflowPreview.revision.id, workflowRevisionId)

    const pngBytes = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])
    const png = await uploadProjectFile(handle.db, memberUser, projectId, {
      entryKey: 'tiny.png',
      type: 'Image',
      filename: 'tiny.png',
      mimeType: 'image/png',
      data: pngBytes,
    }, tempDir)
    const imagePreview = await getFileRevisionPreview(handle.db, memberUser, png.revision.id, tempDir)
    assert.equal(imagePreview.kind, 'image')
    assert.ok(imagePreview.dataUrl?.startsWith('data:image/png;base64,'))

    const binary = await uploadProjectFile(handle.db, memberUser, projectId, {
      entryKey: 'raw.bin',
      type: 'Report',
      filename: 'raw.bin',
      mimeType: 'application/octet-stream',
      data: new Uint8Array([0, 1, 2, 3]),
    }, tempDir)
    const unsupportedPreview = await getFileRevisionPreview(handle.db, memberUser, binary.revision.id, tempDir)
    assert.equal(unsupportedPreview.kind, 'unsupported')

    const oversized = await uploadProjectFile(handle.db, memberUser, projectId, {
      entryKey: 'big.csv',
      type: 'CSV',
      filename: 'big.csv',
      mimeType: 'text/csv',
      data: new Uint8Array(2 * 1024 * 1024 + 1).fill(65),
    }, tempDir)
    const tooLargePreview = await getFileRevisionPreview(handle.db, memberUser, oversized.revision.id, tempDir)
    assert.equal(tooLargePreview.kind, 'too-large')

    await expectCmsError(
      () => getFileRevisionPreview(handle.db, outsiderUser, workflowRevisionId, tempDir),
      403,
    )
  })
})
