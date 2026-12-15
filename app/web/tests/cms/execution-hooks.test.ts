import type { H3Event } from 'h3'
import type { CmsDbHandle } from '../../cms-layer/server/db'
import type { CmsUserRecord } from '../../cms-layer/server/db/schema'
import type { WorkflowPayload } from '../../shared/types/workflow-files'
import assert from 'node:assert/strict'
import { Buffer } from 'node:buffer'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, before, describe, it } from 'node:test'
import { eq } from 'drizzle-orm'
import { createCmsDb } from '../../cms-layer/server/db'
import { users } from '../../cms-layer/server/db/schema'
import { listProjectFileEntries, uploadProjectFile } from '../../cms-layer/server/services/files'
import { createGroup } from '../../cms-layer/server/services/groups'
import { createProject } from '../../cms-layer/server/services/projects'
import { createUser } from '../../cms-layer/server/services/users'
import { listProjectWorkflowRuns } from '../../cms-layer/server/services/workflow-runs'
import { hashPassword } from '../../cms-layer/server/utils/auth'
import {
  createCmsExecutionFileResolver,
  createCmsExecutionResultSink,
} from '../../cms-layer/server/utils/execution-hooks'
import { createLocalCmsFileStorage } from '../../cms-layer/server/utils/storage'
import {
  buildCmsRevisionRef,
  extractCmsRevisionIdsFromWorkflow,
  formatCmsRevisionRefLabel,
  parseCmsEntryRef,
  parseCmsProjectContextId,
  parseCmsProjectIdFromMeta,
  parseCmsRevisionRef,
} from '../../cms-layer/shared/utils/cms-refs'
import { createExecutionRegistry } from '../../server/utils/execution-registry'

const fakeEvent = {} as H3Event

describe('CMS Editor Refs & Execution Hooks', () => {
  let handle: CmsDbHandle
  let tempRoot: string
  let uploadDir: string
  let devFilesDir: string

  let superAdmin: CmsUserRecord
  let memberUser: CmsUserRecord
  let outsiderUser: CmsUserRecord

  let projectId: number
  let otherProjectId: number
  let publicProjectId: number

  let ifcRevisionId: number
  let idsRevisionId: number
  let otherProjectRevisionId: number
  let publicRevisionId: number

  async function fetchUser(id: number): Promise<CmsUserRecord> {
    const rows = await handle.db.select().from(users).where(eq(users.id, id)).limit(1)
    return rows[0]!
  }

  before(async () => {
    handle = await createCmsDb(':memory:')
    tempRoot = await mkdtemp(join(tmpdir(), 'rcc4all-cms-hooks-'))
    uploadDir = join(tempRoot, 'uploads')
    devFilesDir = join(tempRoot, 'dev-files')
    const storage = createLocalCmsFileStorage(uploadDir)

    const now = new Date().toISOString()
    const [sa] = await handle.db
      .insert(users)
      .values({
        name: 'Super Admin',
        email: 'hooks-super@test.com',
        passwordHash: await hashPassword('password123'),
        roles: ['super-admin'],
        createdAt: now,
        updatedAt: now,
      })
      .returning()
    superAdmin = sa!

    const memberDto = await createUser(handle.db, superAdmin, {
      name: 'Member',
      email: 'hooks-member@test.com',
      password: 'password123',
      roles: ['user'],
    })
    memberUser = await fetchUser(memberDto.id)

    const outsiderDto = await createUser(handle.db, superAdmin, {
      name: 'Outsider',
      email: 'hooks-outsider@test.com',
      password: 'password123',
      roles: ['user'],
    })
    outsiderUser = await fetchUser(outsiderDto.id)

    const group = await createGroup(handle.db, superAdmin, {
      title: 'Hooks Group',
      userIds: [memberUser.id],
    })
    const otherGroup = await createGroup(handle.db, superAdmin, {
      title: 'Other Group',
      userIds: [memberUser.id],
    })
    const publicGroup = await createGroup(handle.db, superAdmin, {
      title: 'public',
    })

    const proj = await createProject(handle.db, memberUser, {
      title: 'Main Project',
      groupId: group.id,
    })
    projectId = proj.id

    const otherProj = await createProject(handle.db, memberUser, {
      title: 'Other Project',
      groupId: otherGroup.id,
    })
    otherProjectId = otherProj.id

    const pubProj = await createProject(handle.db, superAdmin, {
      title: 'Public Project',
      groupId: publicGroup.id,
    })
    publicProjectId = pubProj.id

    const ifcUpload = await uploadProjectFile(
      handle.db,
      memberUser,
      projectId,
      {
        entryKey: 'building.ifc',
        type: 'IFC',
        filename: 'building.ifc',
        mimeType: 'application/octet-stream',
        data: Buffer.from('ISO-10303-21;'),
      },
      storage,
    )
    ifcRevisionId = ifcUpload.revision.id

    const idsUpload = await uploadProjectFile(
      handle.db,
      memberUser,
      projectId,
      {
        entryKey: 'rules.ids',
        type: 'IDS',
        filename: 'rules.ids',
        mimeType: 'application/xml',
        data: Buffer.from('<ids />'),
      },
      storage,
    )
    idsRevisionId = idsUpload.revision.id

    const otherUpload = await uploadProjectFile(
      handle.db,
      memberUser,
      otherProjectId,
      {
        entryKey: 'other.ifc',
        type: 'IFC',
        filename: 'other.ifc',
        mimeType: 'application/octet-stream',
        data: Buffer.from('OTHER-IFC'),
      },
      storage,
    )
    otherProjectRevisionId = otherUpload.revision.id

    const pubUpload = await uploadProjectFile(
      handle.db,
      superAdmin,
      publicProjectId,
      {
        entryKey: 'public.ifc',
        type: 'IFC',
        filename: 'public.ifc',
        mimeType: 'application/octet-stream',
        data: Buffer.from('PUBLIC-IFC'),
      },
      storage,
    )
    publicRevisionId = pubUpload.revision.id
  })

  after(async () => {
    handle.close()
    await rm(tempRoot, { recursive: true, force: true })
  })

  it('parses CMS revision refs, entry refs, context IDs, and extracts workflow revisions recursively', () => {
    const refWithName = buildCmsRevisionRef(42, 'nested/path/model.ifc')
    assert.equal(refWithName, 'cms:rev:42/model.ifc')
    assert.deepEqual(parseCmsRevisionRef(refWithName), { revisionId: 42, filename: 'model.ifc' })
    assert.deepEqual(parseCmsRevisionRef('cms:rev:42'), { revisionId: 42, filename: null })
    assert.equal(parseCmsRevisionRef('cms:rev:0'), null)
    assert.equal(parseCmsRevisionRef('local-upload:abc/model.ifc'), null)
    assert.equal(formatCmsRevisionRefLabel(refWithName), 'model.ifc')
    assert.equal(formatCmsRevisionRefLabel('cms:rev:7'), 'CMS Rev #7')

    assert.equal(parseCmsEntryRef('cms:entry:15'), 15)
    assert.equal(parseCmsEntryRef('cms:entry:abc'), null)

    assert.equal(
      parseCmsProjectContextId({ sourceId: 'cms-project', contextId: '9' }),
      9,
    )
    assert.equal(
      parseCmsProjectContextId({ sourceId: 'local-disk', contextId: '9' }),
      null,
    )
    assert.equal(parseCmsProjectIdFromMeta({ cmsProjectId: 12 }), 12)
    assert.equal(parseCmsProjectIdFromMeta({ sourceId: 'cms-project', contextId: '14' }), 14)
    assert.equal(parseCmsProjectIdFromMeta({ sourceId: 'other', contextId: '14' }), null)

    const workflow: WorkflowPayload = {
      files: [
        { slug: 'main', path: 'cms:rev:10/a.ifc' },
        { slug: 'local', path: 'plain.ifc' },
      ],
      nodes: [
        {
          id: 'n1',
          type: 'ids_checker',
          settings: { ids_file: 'cms:rev:20/spec.ids' },
        },
        {
          id: 'sub1',
          type: 'subworkflow',
          subworkflow: {
            nodes: [
              {
                id: 'n2',
                type: 'ids_checker',
                settings: { ids_file: 'cms:rev:30' },
              },
            ],
          },
        },
      ],
      edges: [],
    }
    assert.deepEqual(extractCmsRevisionIdsFromWorkflow(workflow), [10, 20, 30])
  })

  it('resolves cms:rev:<id> IFC & IDS references with RBAC while preserving local disk resolution', async () => {
    const storage = createLocalCmsFileStorage(uploadDir)
    let currentActor: CmsUserRecord | null = memberUser
    let cmsEnabled = true

    const registry = createExecutionRegistry({
      devFilesDir,
      localFilesEnabled: () => true,
    })
    registry.registerFileResolver(createCmsExecutionFileResolver({
      isEnabled: () => cmsEnabled,
      getDb: async () => handle.db,
      getActor: async () => currentActor,
      storage,
    }))

    // Authorized member resolves project IFC, project IDS, AND mixes a local disk file in the same workflow
    const workflow: WorkflowPayload = {
      files: [
        { slug: 'main', path: buildCmsRevisionRef(ifcRevisionId, 'building.ifc') },
        { slug: 'local', path: 'local-model.ifc' },
      ],
      nodes: [
        {
          id: 'ids-1',
          type: 'ids_checker',
          settings: { ids_file: buildCmsRevisionRef(idsRevisionId, 'rules.ids') },
        },
      ],
      edges: [],
    }

    const resolved = await registry.resolveWorkflowRefs(workflow, fakeEvent)
    const files = resolved.files as Array<{ slug: string, path: string }>
    const nodes = resolved.nodes as Array<{ settings: { ids_file: string } }>
    assert.ok(files[0]!.path.startsWith(uploadDir))
    assert.ok(files[0]!.path.endsWith('building.ifc'))
    assert.equal(files[1]!.path, join(devFilesDir, 'local-model.ifc'))
    assert.ok(nodes[0]!.settings.ids_file.startsWith(uploadDir))
    assert.ok(nodes[0]!.settings.ids_file.endsWith('rules.ids'))

    // Outsider cannot resolve private project revision
    currentActor = outsiderUser
    await assert.rejects(
      () => registry.resolveFileRef(`cms:rev:${ifcRevisionId}`, 'model', fakeEvent),
      /not allowed/i,
    )

    // Anonymous visitor CAN resolve public project revision
    currentActor = null
    const pubPath = await registry.resolveFileRef(`cms:rev:${publicRevisionId}`, 'model', fakeEvent)
    assert.ok(pubPath.startsWith(uploadDir))

    // Disabled CMS rejects CMS refs without touching DB
    cmsEnabled = false
    await assert.rejects(
      () => registry.resolveFileRef(`cms:rev:${publicRevisionId}`, 'model', fakeEvent),
      /CMS is disabled/i,
    )
  })

  it('persists WorkflowRun and Report revision on completion, ignoring non-project inputs and unauthorized/disabled runs', async () => {
    const storage = createLocalCmsFileStorage(uploadDir)
    let currentActor: CmsUserRecord | null = memberUser
    let cmsEnabled = true

    const registry = createExecutionRegistry({ devFilesDir })
    registry.registerResultSink(createCmsExecutionResultSink({
      isEnabled: () => cmsEnabled,
      getDb: async () => handle.db,
      getActor: async () => currentActor,
      storage,
    }))

    const resultsPath = join(tempRoot, 'results-2026-12-15.json')
    await writeFile(resultsPath, JSON.stringify({ success: true, passed: 5 }), 'utf-8')

    // Workflow mixes a project IFC, project IDS, an outside-project IFC, and a local file
    const workflow: WorkflowPayload = {
      files: [
        { slug: 'main', path: buildCmsRevisionRef(ifcRevisionId, 'building.ifc') },
        { slug: 'other', path: buildCmsRevisionRef(otherProjectRevisionId, 'other.ifc') },
        { slug: 'local', path: 'local.ifc' },
      ],
      nodes: [
        {
          id: 'ids-1',
          type: 'ids_checker',
          settings: { ids_file: buildCmsRevisionRef(idsRevisionId, 'rules.ids') },
        },
      ],
      edges: [],
    }

    await registry.notifyComplete(
      {
        workflow,
        executionMeta: {
          sourceId: 'cms-project',
          contextId: String(projectId),
          runName: 'Automated QA Run',
        },
        success: true,
        exitCode: 0,
        parseError: null,
        results: { passed: 5 },
        workflowPath: join(tempRoot, 'workflow-2026-12-15.json'),
        resultsPath,
        outputDir: tempRoot,
      },
      fakeEvent,
    )

    const runs = await listProjectWorkflowRuns(handle.db, memberUser, projectId)
    assert.equal(runs.length, 1)
    assert.equal(runs[0]!.name, 'Automated QA Run')
    assert.equal(runs[0]!.status, 'completed')
    assert.equal(runs[0]!.exitCode, 0)
    // Only project-owned revisions (ifcRevisionId & idsRevisionId) were linked; otherProjectRevisionId was safely filtered out
    assert.deepEqual([...runs[0]!.inputRevisionIds].sort((a, b) => a - b), [ifcRevisionId, idsRevisionId].sort((a, b) => a - b))
    assert.equal(runs[0]!.outputRevisionIds.length, 1)

    const reportEntries = await listProjectFileEntries(handle.db, memberUser, projectId, { type: 'Report' })
    assert.equal(reportEntries.length, 1)
    assert.equal(reportEntries[0]!.latestRevision?.id, runs[0]!.outputRevisionIds[0])

    // Outsider cannot record runs in projectId (no-op, does not throw)
    currentActor = outsiderUser
    await registry.notifyComplete(
      {
        workflow,
        executionMeta: { sourceId: 'cms-project', contextId: String(projectId) },
        success: true,
        exitCode: 0,
        parseError: null,
        results: {},
        workflowPath: join(tempRoot, 'workflow-outsider.json'),
        resultsPath,
        outputDir: tempRoot,
      },
      fakeEvent,
    )
    assert.equal((await listProjectWorkflowRuns(handle.db, memberUser, projectId)).length, 1)

    // Disabled CMS is a complete no-op
    currentActor = memberUser
    cmsEnabled = false
    await registry.notifyComplete(
      {
        workflow,
        executionMeta: { sourceId: 'cms-project', contextId: String(projectId) },
        success: true,
        exitCode: 0,
        parseError: null,
        results: {},
        workflowPath: join(tempRoot, 'workflow-disabled.json'),
        resultsPath,
        outputDir: tempRoot,
      },
      fakeEvent,
    )
    assert.equal((await listProjectWorkflowRuns(handle.db, memberUser, projectId)).length, 1)
  })
})
