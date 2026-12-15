import type { H3Event } from 'h3'
import type { WorkflowPayload } from '../shared/types/workflow-files'
import assert from 'node:assert/strict'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import {
  createExecutionRegistry,
  extractWorkflowFileReferences,
  stageFileIntoWorkdir,
} from '../server/utils/execution-registry'

const fakeEvent = {} as H3Event

test('execution registry validates in-place .dev-files mode and extracts nested IDS refs', async () => {
  const tempRoot = await mkdtemp(join(tmpdir(), 'rcc4all-exec-local-'))
  try {
    const devFilesRoot = join(tempRoot, 'dev-files')
    await mkdir(join(devFilesRoot, 'models'), { recursive: true })
    await writeFile(join(devFilesRoot, 'models', 'house.ifc'), 'DEV-IFC', 'utf-8')
    await writeFile(join(devFilesRoot, 'rules.ids'), '<ids />', 'utf-8')

    const registry = createExecutionRegistry({
      devFilesDir: devFilesRoot,
      localFilesEnabled: () => true,
    })

    const workflow: WorkflowPayload = {
      files: [{ slug: 'main', path: 'models/house.ifc' }],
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

    // Running directly in devFilesRoot validates files in-place without duplicating them
    const prepared = await registry.prepareWorkdir(devFilesRoot, workflow, undefined, fakeEvent)
    assert.deepEqual(prepared.stagedPaths.sort(), ['models/house.ifc', 'rules.ids'])

    // Path traversal is rejected
    await assert.rejects(
      () => registry.prepareWorkdir(
        devFilesRoot,
        { files: [{ slug: 'main', path: '../secret.ifc' }], nodes: [], edges: [] },
        undefined,
        fakeEvent,
      ),
      /Invalid workflow file path/,
    )

    // Missing file in .dev-files fails clearly
    await assert.rejects(
      () => registry.prepareWorkdir(
        devFilesRoot,
        { files: [{ slug: 'main', path: 'missing.ifc' }], nodes: [], edges: [] },
        undefined,
        fakeEvent,
      ),
      /not found in \.dev-files/i,
    )
  }
  finally {
    await rm(tempRoot, { recursive: true, force: true })
  }
})

test('execution registry supports custom stagers, blocks .dev-files when disabled, and isolates result sinks', async () => {
  const tempRoot = await mkdtemp(join(tmpdir(), 'rcc4all-exec-stagers-'))
  try {
    const devFilesRoot = join(tempRoot, 'dev-files')
    const externalRoot = join(tempRoot, 'external')
    await mkdir(devFilesRoot, { recursive: true })
    await mkdir(externalRoot, { recursive: true })
    await writeFile(join(devFilesRoot, 'local.ifc'), 'DEV-IFC', 'utf-8')
    await writeFile(join(externalRoot, 'custom.ifc'), 'CUSTOM-IFC', 'utf-8')

    const registry = createExecutionRegistry({
      devFilesDir: devFilesRoot,
      localFilesEnabled: () => false,
    })

    // Custom external workdir stager (e.g. CMS project stager)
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
    assert.deepEqual(prepared.stagedPaths, ['custom.ifc'])
    assert.deepEqual(prepared.stagedMetadata['custom.ifc'], { cmsRevisionId: 42 })

    // Local `.dev-files` are NOT accessible when localFilesEnabled is false (CMS mode)
    await assert.rejects(
      () => registry.prepareWorkdir(
        join(tempRoot, 'run-blocked-local'),
        { files: [{ slug: 'main', path: 'local.ifc' }], nodes: [], edges: [] },
        undefined,
        fakeEvent,
      ),
      /could not be staged/i,
    )

    registry.unregisterWorkdirStager('mock-cms')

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
          stagedPaths: [],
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
