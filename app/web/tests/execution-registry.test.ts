import type { H3Event } from 'h3'
import type { WorkflowPayload } from '../shared/types/workflow-files'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { test } from 'node:test'
import { createExecutionRegistry } from '../server/utils/execution-registry'
import { resolveLocalUploadPath, saveLocalUpload } from '../server/utils/local-uploads'
import {
  formatLocalUploadRef,
  isLocalUploadRef,
  parseLocalUploadRef,
  sanitizeUploadFilename,
} from '../shared/utils/local-upload-ref'

const fakeEvent = {} as H3Event

test('local-upload-ref parses valid references and rejects traversal or invalid tokens', () => {
  const ref = formatLocalUploadRef('abcdef123456', 'building.ifc')
  assert.equal(isLocalUploadRef(ref), true)
  assert.deepEqual(parseLocalUploadRef(ref), {
    token: 'abcdef123456',
    filename: 'building.ifc',
  })

  assert.equal(parseLocalUploadRef('plain-file.ifc'), null)
  assert.equal(parseLocalUploadRef('local-upload:short/building.ifc'), null)
  assert.equal(parseLocalUploadRef('local-upload:abcdef123456/sub/building.ifc'), null)
  assert.equal(parseLocalUploadRef('local-upload:abcdef123456/..'), null)
  assert.equal(parseLocalUploadRef('local-upload:../secret/building.ifc'), null)
  assert.equal(sanitizeUploadFilename('../../weird name?.ifc'), 'weird_name_.ifc')
})

test('saveLocalUpload persists .ifc and .ids files with sha256 and resolves safely', async () => {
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

    assert.equal(saved.label, 'Sample_Model.ifc')
    assert.equal(saved.hash, expectedHash)
    assert.equal(saved.size, content.byteLength)
    assert.equal(isLocalUploadRef(saved.ref), true)

    const resolved = await resolveLocalUploadPath(saved.ref, tempRoot)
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

    // Missing ref returns null
    assert.equal(await resolveLocalUploadPath('local-upload:abcdef123456/missing.ifc', tempRoot), null)
  }
  finally {
    await rm(tempRoot, { recursive: true, force: true })
  }
})

test('execution registry resolves local uploads even when local disk files are disabled', async () => {
  const tempRoot = await mkdtemp(join(tmpdir(), 'rcc4all-exec-reg-'))
  try {
    const ifcUpload = await saveLocalUpload({
      kind: 'ifc',
      filename: 'house.ifc',
      data: new TextEncoder().encode('ifc-data'),
      rootDir: tempRoot,
    })
    const idsUpload = await saveLocalUpload({
      kind: 'ids',
      filename: 'rules.ids',
      data: new TextEncoder().encode('<ids />'),
      rootDir: tempRoot,
    })

    const registry = createExecutionRegistry({
      devFilesDir: resolve(tempRoot, 'dev-files'),
      localUploadDir: tempRoot,
      localFilesEnabled: () => false,
    })

    const workflow: WorkflowPayload = {
      files: [{ slug: 'main', path: ifcUpload.ref, hash: ifcUpload.hash }],
      nodes: [
        {
          id: 'n1',
          type: 'ids_checker',
          settings: { ids_file: idsUpload.ref },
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
                settings: { ids_file: idsUpload.ref },
              },
            ],
            edges: [],
          },
        },
      ],
      edges: [],
    }

    const resolved = await registry.resolveWorkflowRefs(workflow, fakeEvent)
    assert.equal((resolved.files?.[0] as { path: string }).path, ifcUpload.absolutePath)
    assert.equal(
      ((resolved.nodes[0] as { settings: { ids_file: string } }).settings.ids_file),
      idsUpload.absolutePath,
    )
    assert.equal(
      (((resolved.nodes[1] as { subworkflow: { nodes: Array<{ settings: { ids_file: string } }> } }).subworkflow.nodes[0]!).settings.ids_file),
      idsUpload.absolutePath,
    )
    // Original workflow was not mutated
    assert.equal((workflow.files?.[0] as { path: string }).path, ifcUpload.ref)

    // Plain relative `.dev-files` paths are blocked when localFilesEnabled is false
    await assert.rejects(
      () => registry.resolveFileRef('local.ifc', 'model', fakeEvent),
      /disabled/i,
    )
  }
  finally {
    await rm(tempRoot, { recursive: true, force: true })
  }
})

test('execution registry supports custom resolvers, local disk fallback, and isolated result sinks', async () => {
  const devFilesRoot = resolve('fake-dev-files-root')
  const registry = createExecutionRegistry({
    devFilesDir: devFilesRoot,
    localFilesEnabled: () => true,
  })

  // Local disk fallback resolves inside devFilesRoot
  const localResolved = await registry.resolveFileRef('models/test.ifc', 'model', fakeEvent)
  assert.equal(localResolved, resolve(devFilesRoot, 'models', 'test.ifc'))

  // Path traversal is rejected
  await assert.rejects(
    () => registry.resolveFileRef('../secret.ifc', 'model', fakeEvent),
    /Invalid local file reference/,
  )

  // Custom external resolver (e.g. from an optional CMS layer)
  registry.registerFileResolver({
    id: 'mock-cms',
    matches: ref => ref.startsWith('cms:rev:'),
    async resolve(ref) {
      return `/cms-uploads/${ref.slice('cms:rev:'.length)}.ifc`
    },
  })

  assert.equal(await registry.resolveFileRef('cms:rev:42', 'model', fakeEvent), '/cms-uploads/42.ifc')

  registry.unregisterFileResolver('mock-cms')
  // After unregistering, `cms:rev:42` no longer matches the custom resolver
  const afterUnregister = await registry.resolveFileRef('plain.ifc', 'model', fakeEvent)
  assert.equal(afterUnregister, resolve(devFilesRoot, 'plain.ifc'))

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
})
