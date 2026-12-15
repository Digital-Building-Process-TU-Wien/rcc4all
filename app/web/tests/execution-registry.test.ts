import type { H3Event } from 'h3'
import type { WorkflowPayload } from '../shared/types/workflow-files'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import {
  createExecutionRegistry,
  extractWorkflowFileReferences,
  stageFileIntoWorkdir,
} from '../server/utils/execution-registry'
import { resolveLocalUploadByToken, saveLocalUpload } from '../server/utils/local-uploads'
import {
  isValidLocalUploadToken,
  sanitizeUploadFilename,
} from '../shared/utils/local-upload-ref'

const fakeEvent = {} as H3Event

test('local-upload-ref validates tokens and sanitizes filenames', () => {
  assert.equal(isValidLocalUploadToken('abcdef123456'), true)
  assert.equal(isValidLocalUploadToken('short'), false)
  assert.equal(isValidLocalUploadToken('../secret'), false)
  assert.equal(sanitizeUploadFilename('../../weird name?.ifc'), 'weird_name_.ifc')
  assert.equal(sanitizeUploadFilename('...ifc'), 'ifc')
})

test('saveLocalUpload persists .ifc and .ids files with sha256 and resolves by token', async () => {
  const tempRoot = await mkdtemp(join(tmpdir(), 'rcc4all-upload-test-'))
  try {
    const content = new TextEncoder().encode('ISO-10303-21;\nEND-ISO-10303-21;\n')
    const expectedHash = createHash('sha256').update(content).digest('hex')

    const saved = await saveLocalUpload({
      kind: 'ifc',
      filename: 'Sample Model.ifc',
      data: content,
      rootDir: tempRoot,
    })

    assert.equal(saved.filename, 'Sample_Model.ifc')
    assert.equal(saved.label, 'Sample_Model.ifc')
    assert.equal(saved.hash, expectedHash)
    assert.equal(saved.size, content.byteLength)
    assert.equal(isValidLocalUploadToken(saved.token), true)

    const resolved = await resolveLocalUploadByToken(saved.token, saved.filename, tempRoot)
    assert.equal(resolved, saved.absolutePath)

    // Wrong extension is rejected
    await assert.rejects(
      () => saveLocalUpload({ kind: 'ids', filename: 'model.ifc', data: content, rootDir: tempRoot }),
      /Invalid IDS filename/,
    )

    // Empty file is rejected
    await assert.rejects(
      () => saveLocalUpload({ kind: 'ifc', filename: 'empty.ifc', data: new Uint8Array(0), rootDir: tempRoot }),
      /empty/i,
    )

    // Traversal or unknown token returns null
    assert.equal(await resolveLocalUploadByToken('abcdef123456', 'missing.ifc', tempRoot), null)
    assert.equal(await resolveLocalUploadByToken(saved.token, '../Sample_Model.ifc', tempRoot), null)
  }
  finally {
    await rm(tempRoot, { recursive: true, force: true })
  }
})

test('execution registry stages plain-named browser uploads into run workdir when local disk is disabled', async () => {
  const tempRoot = await mkdtemp(join(tmpdir(), 'rcc4all-exec-reg-'))
  try {
    const uploadRoot = join(tempRoot, 'uploads')
    const workdir = join(tempRoot, 'run-1')

    const ifcUpload = await saveLocalUpload({
      kind: 'ifc',
      filename: 'house.ifc',
      data: new TextEncoder().encode('ifc-data'),
      rootDir: uploadRoot,
    })
    const idsUpload = await saveLocalUpload({
      kind: 'ids',
      filename: 'rules.ids',
      data: new TextEncoder().encode('<ids />'),
      rootDir: uploadRoot,
    })

    const registry = createExecutionRegistry({
      devFilesDir: join(tempRoot, 'dev-files'),
      localUploadDir: uploadRoot,
      localFilesEnabled: () => false,
    })

    // Workflow JSON contains ONLY plain local filenames — zero cms:/local-upload: prefixes.
    const workflow: WorkflowPayload = {
      files: [{ slug: 'main', path: 'house.ifc', hash: ifcUpload.hash }],
      nodes: [
        {
          id: 'n1',
          type: 'ids_checker',
          settings: { ids_file: 'rules.ids' },
        },
        {
          id: 'sub1',
          type: 'subworkflow',
          subworkflow: {
            name: 'Nested',
            nodes: [
              {
                id: 'n2',
                type: 'ids_checker',
                settings: { ids_file: 'rules.ids' },
              },
            ],
            edges: [],
          },
        },
      ],
      edges: [],
    }

    assert.equal(extractWorkflowFileReferences(workflow).length, 2)

    await registry.prepareWorkdir(
      workdir,
      workflow,
      {
        fileBindings: {
          'house.ifc': { localUploadToken: ifcUpload.token },
          'rules.ids': { localUploadToken: idsUpload.token },
        },
      },
      fakeEvent,
    )

    assert.equal(await readFile(join(workdir, 'house.ifc'), 'utf-8'), 'ifc-data')
    assert.equal(await readFile(join(workdir, 'rules.ids'), 'utf-8'), '<ids />')

    // Unbound local file fails when localFilesEnabled is false
    await assert.rejects(
      () => registry.prepareWorkdir(
        join(tempRoot, 'run-disabled'),
        { files: [{ slug: 'main', path: 'local.ifc' }], nodes: [], edges: [] },
        undefined,
        fakeEvent,
      ),
      /disabled/i,
    )
  }
  finally {
    await rm(tempRoot, { recursive: true, force: true })
  }
})

test('execution registry supports custom stagers, local disk fallback, traversal blocking, and isolated sinks', async () => {
  const tempRoot = await mkdtemp(join(tmpdir(), 'rcc4all-exec-stagers-'))
  try {
    const devFilesRoot = join(tempRoot, 'dev-files')
    const externalRoot = join(tempRoot, 'external')
    await mkdir(join(devFilesRoot, 'models'), { recursive: true })
    await mkdir(externalRoot, { recursive: true })
    await writeFile(join(devFilesRoot, 'models', 'test.ifc'), 'DEV-IFC', 'utf-8')
    await writeFile(join(externalRoot, 'custom.ifc'), 'CUSTOM-IFC', 'utf-8')

    const registry = createExecutionRegistry({
      devFilesDir: devFilesRoot,
      localFilesEnabled: () => true,
    })

    // Local disk fallback stages nested paths into workdir
    const localWorkdir = join(tempRoot, 'run-local')
    await registry.prepareWorkdir(
      localWorkdir,
      { files: [{ slug: 'main', path: 'models/test.ifc' }], nodes: [], edges: [] },
      undefined,
      fakeEvent,
    )
    assert.equal(await readFile(join(localWorkdir, 'models', 'test.ifc'), 'utf-8'), 'DEV-IFC')

    // Path traversal is rejected
    await assert.rejects(
      () => registry.prepareWorkdir(
        join(tempRoot, 'run-traversal'),
        { files: [{ slug: 'main', path: '../secret.ifc' }], nodes: [], edges: [] },
        undefined,
        fakeEvent,
      ),
      /Invalid workflow file path/,
    )

    // Custom external workdir stager
    registry.registerWorkdirStager({
      id: 'mock-cms',
      priority: 20,
      async stageFile(ref, ctx) {
        if (ref.path !== 'custom.ifc')
          return false
        await stageFileIntoWorkdir(join(externalRoot, 'custom.ifc'), ctx.workdir, ref.path)
        ctx.stagedMetadata[ref.path] = { cmsRevisionId: 42 }
        return true
      },
    })

    const customWorkdir = join(tempRoot, 'run-custom')
    const prepared = await registry.prepareWorkdir(
      customWorkdir,
      { files: [{ slug: 'main', path: 'custom.ifc' }], nodes: [], edges: [] },
      undefined,
      fakeEvent,
    )
    assert.equal(await readFile(join(customWorkdir, 'custom.ifc'), 'utf-8'), 'CUSTOM-IFC')
    assert.deepEqual(prepared.stagedMetadata['custom.ifc'], { cmsRevisionId: 42 })

    registry.unregisterWorkdirStager('mock-cms')
    await assert.rejects(
      () => registry.prepareWorkdir(
        join(tempRoot, 'run-missing'),
        { files: [{ slug: 'main', path: 'custom.ifc' }], nodes: [], edges: [] },
        undefined,
        fakeEvent,
      ),
      /not found/i,
    )

    // Sinks receive completion payload and failing sinks do not block others
    const received: string[] = []
    registry.registerResultSink({
      id: 'failing-sink',
      async onComplete() {
        throw new Error('sink boom')
      },
    })
    registry.registerResultSink({
      id: 'healthy-sink',
      async onComplete(payload) {
        received.push(String(payload.executionMeta?.contextId ?? ''))
      },
    })

    const originalConsoleError = console.error
    console.error = () => {}
    try {
      await registry.notifyComplete(
        {
          workflow: { nodes: [], edges: [] },
          executionMeta: { sourceId: 'mock', contextId: 'ctx-99' },
          stagedMetadata: {},
          success: true,
          exitCode: 0,
          parseError: null,
          results: { ok: true },
          workflowPath: '/tmp/w.json',
          resultsPath: '/tmp/r.json',
          outputDir: '/tmp',
        },
        fakeEvent,
      )
    }
    finally {
      console.error = originalConsoleError
    }

    assert.deepEqual(received, ['ctx-99'])
  }
  finally {
    await rm(tempRoot, { recursive: true, force: true })
  }
})
