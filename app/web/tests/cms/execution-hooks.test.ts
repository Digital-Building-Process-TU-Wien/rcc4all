import type { H3Event } from 'h3'
import type { CmsDbHandle } from '../../cms-layer/server/db'
import type { CmsUserRecord } from '../../cms-layer/server/db/schema'
import type { WorkflowPayload } from '../../shared/types/workflow-files'
import assert from 'node:assert/strict'
import { Buffer } from 'node:buffer'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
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
  createCmsExecutionResultSink,
  createCmsExecutionWorkdirStager,
} from '../../cms-layer/server/utils/execution-hooks'
import { createLocalCmsFileStorage } from '../../cms-layer/server/utils/storage'
import {
  parseCmsProjectContextId,
  parseCmsProjectIdFromMeta,
  parsePositiveInt,
} from '../../cms-layer/shared/utils/cms-refs'
import { createExecutionRegistry } from '../../server/utils/execution-registry'

const fakeEvent = {} as H3Event

describe('CMS Editor Refs & Execution Workdir Hooks', () => {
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

  let ifcRevisionV1Id: number
  let ifcRevisionV1Hash: string
  let ifcRevisionV2Id: number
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
    await mkdir(devFilesDir, { recursive: true })
    await writeFile(join(devFilesDir, 'local-model.ifc'), 'LOCAL-DISK-IFC', 'utf-8')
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

    const ifcV1 = await uploadProjectFile(
      handle.db,
      memberUser,
      projectId,
      {
        entryKey: 'building.ifc',
        type: 'IFC',
        filename: 'building.ifc',
        mimeType: 'application/octet-stream',
        data: Buffer.from('ISO-10303-21;V1'),
      },
      storage,
    )
    ifcRevisionV1Id = ifcV1.revision.id
    ifcRevisionV1Hash = ifcV1.revision.sha256

    const ifcV2 = await uploadProjectFile(
      handle.db,
      memberUser,
      projectId,
      {
        entryKey: 'building.ifc',
        type: 'IFC',
        filename: 'building.ifc',
        mimeType: 'application/octet-stream',
        data: Buffer.from('ISO-10303-21;V2'),
      },
      storage,
    )
    ifcRevisionV2Id = ifcV2.revision.id

    const idsUpload = await uploadProjectFile(
      handle.db,
      memberUser,
      projectId,
      {
        entryKey: 'rules.ids',
        type: 'IDS',
        filename: 'rules.ids',
        mimeType: 'application/xml',
        data: Buffer.from('<ids>rules</ids>'),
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

  it('parses CMS project context and execution metadata', () => {
    assert.equal(parsePositiveInt(42), 42)
    assert.equal(parsePositiveInt('42'), 42)
    assert.equal(parsePositiveInt(0), null)
    assert.equal(parsePositiveInt('abc'), null)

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
  })

  it('stages plain local filenames from CMS projects into run workdir with RBAC and version matching', async () => {
    const storage = createLocalCmsFileStorage(uploadDir)
    let currentActor: CmsUserRecord | null = memberUser
    let cmsEnabled = true

    const registry = createExecutionRegistry({
      devFilesDir,
      localFilesEnabled: () => true,
    })
    registry.registerWorkdirStager(createCmsExecutionWorkdirStager({
      isEnabled: () => cmsEnabled,
      getDb: async () => handle.db,
      getActor: async () => currentActor,
      storage,
    }))

    // Plain workflow JSON — zero cms:rev: prefixes anywhere!
    const workflow: WorkflowPayload = {
      files: [
        { slug: 'main', path: 'building.ifc' },
        { slug: 'local', path: 'local-model.ifc' },
      ],
      nodes: [
        {
          id: 'ids-1',
          type: 'ids_checker',
          settings: { ids_file: 'rules.ids' },
        },
      ],
      edges: [],
    }

    // 1. Authorized member stages latest CMS revisions + mixed local disk file
    const runDir1 = join(tempRoot, 'run-latest')
    const prepared1 = await registry.prepareWorkdir(
      runDir1,
      workflow,
      { sourceId: 'cms-project', contextId: String(projectId) },
      fakeEvent,
    )
    assert.equal(await readFile(join(runDir1, 'building.ifc'), 'utf-8'), 'ISO-10303-21;V2')
    assert.equal(await readFile(join(runDir1, 'rules.ids'), 'utf-8'), '<ids>rules</ids>')
    assert.equal(await readFile(join(runDir1, 'local-model.ifc'), 'utf-8'), 'LOCAL-DISK-IFC')
    assert.equal(prepared1.stagedMetadata['building.ifc']?.cmsRevisionId, ifcRevisionV2Id)
    assert.equal(prepared1.stagedMetadata['rules.ids']?.cmsRevisionId, idsRevisionId)

    // 2. Plain workflow with ModelFile.hash matches older V1 revision automatically
    const runDirHash = join(tempRoot, 'run-hash-v1')
    const preparedHash = await registry.prepareWorkdir(
      runDirHash,
      { files: [{ slug: 'main', path: 'building.ifc', hash: ifcRevisionV1Hash }], nodes: [], edges: [] },
      { sourceId: 'cms-project', contextId: String(projectId) },
      fakeEvent,
    )
    assert.equal(await readFile(join(runDirHash, 'building.ifc'), 'utf-8'), 'ISO-10303-21;V1')
    assert.equal(preparedHash.stagedMetadata['building.ifc']?.cmsRevisionId, ifcRevisionV1Id)

    // 3. Explicit fileBindings.cmsRevisionId stages pinned V1 revision; cross-project binding rejected
    const runDirPinned = join(tempRoot, 'run-pinned-v1')
    const preparedPinned = await registry.prepareWorkdir(
      runDirPinned,
      { files: [{ slug: 'main', path: 'building.ifc' }], nodes: [], edges: [] },
      {
        sourceId: 'cms-project',
        contextId: String(projectId),
        fileBindings: { 'building.ifc': { cmsRevisionId: ifcRevisionV1Id } },
      },
      fakeEvent,
    )
    assert.equal(await readFile(join(runDirPinned, 'building.ifc'), 'utf-8'), 'ISO-10303-21;V1')
    assert.equal(preparedPinned.stagedMetadata['building.ifc']?.cmsRevisionId, ifcRevisionV1Id)

    await assert.rejects(
      () => registry.prepareWorkdir(
        join(tempRoot, 'run-cross-project'),
        { files: [{ slug: 'main', path: 'other.ifc' }], nodes: [], edges: [] },
        {
          sourceId: 'cms-project',
          contextId: String(projectId),
          fileBindings: { 'other.ifc': { cmsRevisionId: otherProjectRevisionId } },
        },
        fakeEvent,
      ),
      /does not belong to project/i,
    )

    // 4. Outsider cannot stage files from private project
    currentActor = outsiderUser
    await assert.rejects(
      () => registry.prepareWorkdir(
        join(tempRoot, 'run-outsider'),
        { files: [{ slug: 'main', path: 'building.ifc' }], nodes: [], edges: [] },
        { sourceId: 'cms-project', contextId: String(projectId) },
        fakeEvent,
      ),
      /not allowed/i,
    )

    // 5. Anonymous visitor CAN stage files from public project
    currentActor = null
    const runDirPub = join(tempRoot, 'run-public')
    const preparedPub = await registry.prepareWorkdir(
      runDirPub,
      { files: [{ slug: 'main', path: 'public.ifc' }], nodes: [], edges: [] },
      { sourceId: 'cms-project', contextId: String(publicProjectId) },
      fakeEvent,
    )
    assert.equal(await readFile(join(runDirPub, 'public.ifc'), 'utf-8'), 'PUBLIC-IFC')
    assert.equal(preparedPub.stagedMetadata['public.ifc']?.cmsRevisionId, publicRevisionId)

    // 6. Disabled CMS rejects CMS project staging without touching DB
    cmsEnabled = false
    await assert.rejects(
      () => registry.prepareWorkdir(
        join(tempRoot, 'run-disabled'),
        { files: [{ slug: 'main', path: 'public.ifc' }], nodes: [], edges: [] },
        { sourceId: 'cms-project', contextId: String(publicProjectId) },
        fakeEvent,
      ),
      /CMS is disabled/i,
    )
  })

  it('persists WorkflowRun and Report revision from stagedMetadata, ignoring non-project inputs and unauthorized/disabled runs', async () => {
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

    const runOutputDir = join(tempRoot, 'run-outputs')
    await mkdir(runOutputDir, { recursive: true })
    const resultsPath = join(runOutputDir, 'results-2026-12-15.json')
    await writeFile(resultsPath, JSON.stringify({ success: true, passed: 5 }), 'utf-8')
    await writeFile(join(runOutputDir, 'building.ifc'), 'staged-input-ignored', 'utf-8')
    await writeFile(join(runOutputDir, 'workflow-2026-12-15.json'), '{}', 'utf-8')
    await writeFile(join(runOutputDir, 'ids_report-2026-12-15.html'), '<html>ok</html>', 'utf-8')

    const workflow: WorkflowPayload = {
      files: [
        { slug: 'main', path: 'building.ifc' },
      ],
      nodes: [
        {
          id: 'ids-1',
          type: 'ids_checker',
          settings: { ids_file: 'rules.ids' },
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
        stagedPaths: ['building.ifc', 'rules.ids'],
        stagedMetadata: {
          'building.ifc': { cmsRevisionId: ifcRevisionV2Id, cmsProjectId: projectId },
          'rules.ids': { cmsRevisionId: idsRevisionId, cmsProjectId: projectId },
          'other.ifc': { cmsRevisionId: otherProjectRevisionId, cmsProjectId: otherProjectId },
        },
        success: true,
        exitCode: 0,
        parseError: null,
        results: { passed: 5 },
        workflowPath: join(runOutputDir, 'workflow-2026-12-15.json'),
        resultsPath,
        outputDir: runOutputDir,
      },
      fakeEvent,
    )

    const runs = await listProjectWorkflowRuns(handle.db, memberUser, projectId)
    assert.equal(runs.length, 1)
    assert.equal(runs[0]!.name, 'Automated QA Run')
    assert.equal(runs[0]!.status, 'completed')
    assert.equal(runs[0]!.exitCode, 0)
    // Only project-owned revisions were linked; otherProjectRevisionId was safely filtered out
    assert.deepEqual(
      [...runs[0]!.inputRevisionIds].sort((a, b) => a - b),
      [ifcRevisionV2Id, idsRevisionId].sort((a, b) => a - b),
    )
    // Both results JSON and generated IDS HTML report were saved (staged inputs & workflow JSON ignored)
    assert.equal(runs[0]!.outputRevisionIds.length, 2)

    const reportEntries = await listProjectFileEntries(handle.db, memberUser, projectId, { type: 'Report' })
    assert.equal(reportEntries.length, 2)
    assert.deepEqual(
      reportEntries.map(entry => entry.entryKey).sort(),
      ['ids_report-2026-12-15.html', 'results-2026-12-15.json'],
    )

    // Outsider cannot record runs in projectId (no-op, does not throw)
    currentActor = outsiderUser
    await registry.notifyComplete(
      {
        workflow,
        executionMeta: { sourceId: 'cms-project', contextId: String(projectId) },
        stagedPaths: [],
        stagedMetadata: {},
        success: true,
        exitCode: 0,
        parseError: null,
        results: {},
        workflowPath: join(runOutputDir, 'workflow-outsider.json'),
        resultsPath,
        outputDir: runOutputDir,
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
        stagedPaths: [],
        stagedMetadata: {},
        success: true,
        exitCode: 0,
        parseError: null,
        results: {},
        workflowPath: join(runOutputDir, 'workflow-disabled.json'),
        resultsPath,
        outputDir: runOutputDir,
      },
      fakeEvent,
    )
    assert.equal((await listProjectWorkflowRuns(handle.db, memberUser, projectId)).length, 1)
  })
})
