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
  recordCmsWorkflowRun,
  stageCmsWorkflowFile,
} from '../../cms-layer/server/utils/execution-hooks'
import { parsePositiveInt } from '../../cms-layer/shared/utils/cms-refs'
import {
  extractWorkflowFileReferences,
  normalizeWorkflowForWorkdir,
  stageLocalDevFile,
} from '../../server/utils/workflow-workdir'

describe('Workflow Workdir Staging & CMS Run Recording', () => {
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
      uploadDir,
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
      uploadDir,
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
      uploadDir,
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
      uploadDir,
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
      uploadDir,
    )
    publicRevisionId = pubUpload.revision.id
  })

  after(async () => {
    handle.close()
    await rm(tempRoot, { recursive: true, force: true })
  })

  it('extracts file references recursively and parses positive ints', () => {
    assert.equal(parsePositiveInt(42), 42)
    assert.equal(parsePositiveInt('42'), 42)
    assert.equal(parsePositiveInt(0), null)
    assert.equal(parsePositiveInt('abc'), null)

    const workflow: WorkflowPayload = {
      files: [{ slug: 'main', path: 'building.ifc', hash: 'abc' }],
      nodes: [
        { id: 'n1', type: 'ids_checker', settings: { ids_file: 'rules.ids' } },
        {
          id: 'sub',
          type: 'subworkflow',
          subworkflow: {
            nodes: [
              { id: 'n2', type: 'ids_checker', settings: { ids_file: 'nested.ids' } },
            ],
          },
        },
      ],
      edges: [],
    }

    assert.deepEqual(extractWorkflowFileReferences(workflow), [
      { path: 'building.ifc', kind: 'model', hash: 'abc' },
      { path: 'rules.ids', kind: 'ids' },
      { path: 'nested.ids', kind: 'ids' },
    ])
  })

  it('stages local .dev-files and rejects traversal paths', async () => {
    const localRunDir = join(tempRoot, 'run-local')
    await mkdir(localRunDir, { recursive: true })

    assert.equal(
      await stageLocalDevFile({ path: 'local-model.ifc', kind: 'model' }, localRunDir, devFilesDir),
      true,
    )
    assert.equal(await readFile(join(localRunDir, 'local-model.ifc'), 'utf-8'), 'LOCAL-DISK-IFC')
    assert.equal(
      await stageLocalDevFile({ path: 'missing.ifc', kind: 'model' }, localRunDir, devFilesDir),
      false,
    )
    await assert.rejects(
      () => stageLocalDevFile({ path: '../secret.ifc', kind: 'model' }, localRunDir, devFilesDir),
      /Invalid local file reference/i,
    )
  })

  it('stages plain local filenames from CMS projects into run workdir with RBAC and version matching', async () => {
    // 1. Authorized member stages latest CMS revisions
    const runDir1 = join(tempRoot, 'run-latest')
    await mkdir(runDir1, { recursive: true })

    const stagedIfc = await stageCmsWorkflowFile(
      { path: 'building.ifc', kind: 'model' },
      { workdir: runDir1, projectId, db: handle.db, actor: memberUser, uploadDir },
    )
    const stagedIds = await stageCmsWorkflowFile(
      { path: 'rules.ids', kind: 'ids' },
      { workdir: runDir1, projectId, db: handle.db, actor: memberUser, uploadDir },
    )
    assert.equal(await readFile(join(runDir1, 'building.ifc'), 'utf-8'), 'ISO-10303-21;V2')
    assert.equal(await readFile(join(runDir1, 'rules.ids'), 'utf-8'), '<ids>rules</ids>')
    assert.equal(stagedIfc?.cmsRevisionId, ifcRevisionV2Id)
    assert.equal(stagedIds?.cmsRevisionId, idsRevisionId)

    // 2. Plain workflow with ModelFile.hash matches older V1 revision automatically
    const runDirHash = join(tempRoot, 'run-hash-v1')
    await mkdir(runDirHash, { recursive: true })
    const stagedHash = await stageCmsWorkflowFile(
      { path: 'building.ifc', kind: 'model', hash: ifcRevisionV1Hash },
      { workdir: runDirHash, projectId, db: handle.db, actor: memberUser, uploadDir },
    )
    assert.equal(await readFile(join(runDirHash, 'building.ifc'), 'utf-8'), 'ISO-10303-21;V1')
    assert.equal(stagedHash?.cmsRevisionId, ifcRevisionV1Id)

    // 3. Explicit revisionId stages pinned V1 revision; cross-project binding rejected
    const runDirPinned = join(tempRoot, 'run-pinned-v1')
    await mkdir(runDirPinned, { recursive: true })
    const stagedPinned = await stageCmsWorkflowFile(
      { path: 'building.ifc', kind: 'model' },
      {
        workdir: runDirPinned,
        projectId,
        explicitRevisionId: ifcRevisionV1Id,
        db: handle.db,
        actor: memberUser,
        uploadDir,
      },
    )
    assert.equal(await readFile(join(runDirPinned, 'building.ifc'), 'utf-8'), 'ISO-10303-21;V1')
    assert.equal(stagedPinned?.cmsRevisionId, ifcRevisionV1Id)

    await assert.rejects(
      () => stageCmsWorkflowFile(
        { path: 'other.ifc', kind: 'model' },
        {
          workdir: join(tempRoot, 'run-cross-project'),
          projectId,
          explicitRevisionId: otherProjectRevisionId,
          db: handle.db,
          actor: memberUser,
          uploadDir,
        },
      ),
      /does not belong to project/i,
    )

    // 4. Outsider cannot stage files from private project
    await assert.rejects(
      () => stageCmsWorkflowFile(
        { path: 'building.ifc', kind: 'model' },
        { workdir: join(tempRoot, 'run-outsider'), projectId, db: handle.db, actor: outsiderUser, uploadDir },
      ),
      /not allowed/i,
    )

    // 5. Anonymous visitor CAN stage files from public project
    const runDirPub = join(tempRoot, 'run-public')
    await mkdir(runDirPub, { recursive: true })
    const stagedPub = await stageCmsWorkflowFile(
      { path: 'public.ifc', kind: 'model' },
      { workdir: runDirPub, projectId: publicProjectId, db: handle.db, actor: null, uploadDir },
    )
    assert.equal(await readFile(join(runDirPub, 'public.ifc'), 'utf-8'), 'PUBLIC-IFC')
    assert.equal(stagedPub?.cmsRevisionId, publicRevisionId)
  })

  it('persists WorkflowRun and output artifacts, ignoring cross-project inputs and unauthorized runs', async () => {
    const runOutputDir = join(tempRoot, 'run-outputs')
    await mkdir(runOutputDir, { recursive: true })
    const resultsPath = join(runOutputDir, 'results-2026-12-15.json')
    await writeFile(resultsPath, JSON.stringify({ success: true, passed: 5 }), 'utf-8')
    await writeFile(join(runOutputDir, 'building.ifc'), 'staged-input-ignored', 'utf-8')
    await writeFile(join(runOutputDir, 'workflow-2026-12-15.json'), '{}', 'utf-8')
    await writeFile(join(runOutputDir, 'ids_report-2026-12-15.html'), '<html>ok</html>', 'utf-8')

    await recordCmsWorkflowRun(
      {
        projectId,
        stagedPaths: ['building.ifc', 'rules.ids'],
        stagedRevisionIds: [ifcRevisionV2Id, idsRevisionId, otherProjectRevisionId],
        success: true,
        exitCode: 0,
        workflowPath: join(runOutputDir, 'workflow-2026-12-15.json'),
        resultsPath,
        outputDir: runOutputDir,
      },
      { db: handle.db, actor: memberUser, uploadDir },
    )

    const runs = await listProjectWorkflowRuns(handle.db, memberUser, projectId)
    assert.equal(runs.length, 1)
    assert.equal(runs[0]!.name, 'workflow-2026-12-15.json')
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
    await recordCmsWorkflowRun(
      {
        projectId,
        stagedPaths: [],
        stagedRevisionIds: [],
        success: true,
        exitCode: 0,
        workflowPath: join(runOutputDir, 'workflow-outsider.json'),
        resultsPath,
        outputDir: runOutputDir,
      },
      { db: handle.db, actor: outsiderUser, uploadDir },
    )
    assert.equal((await listProjectWorkflowRuns(handle.db, memberUser, projectId)).length, 1)
  })

  it('normalizes workflow paths, rejects traversal/output escapes, and isolates staged CMS files from overwrites', async () => {
    const runDir = join(tempRoot, 'run-isolation')
    await mkdir(runDir, { recursive: true })

    assert.throws(
      () => normalizeWorkflowForWorkdir({ files: [{ slug: 'main', path: '/etc/passwd' }], nodes: [], edges: [] }, runDir),
      /Invalid workflow file path/i,
    )
    assert.throws(
      () => normalizeWorkflowForWorkdir({ files: [], nodes: [{ id: 'b', type: 'bcf_output', settings: { output_filename: '../evil.bcf' } }], edges: [] }, runDir),
      /Invalid output filename/i,
    )

    await stageCmsWorkflowFile(
      { path: 'building.ifc', kind: 'model' },
      { workdir: runDir, projectId, db: handle.db, actor: memberUser, uploadDir },
    )
    // Simulate a node overwriting the staged file inside workdir; CMS storage must stay intact.
    await writeFile(join(runDir, 'building.ifc'), 'CORRUPTED-BY-RUN', 'utf-8')

    const runDirVerify = join(tempRoot, 'run-isolation-verify')
    await mkdir(runDirVerify, { recursive: true })
    await stageCmsWorkflowFile(
      { path: 'building.ifc', kind: 'model' },
      { workdir: runDirVerify, projectId, db: handle.db, actor: memberUser, uploadDir },
    )
    assert.equal(await readFile(join(runDirVerify, 'building.ifc'), 'utf-8'), 'ISO-10303-21;V2')
  })
})
