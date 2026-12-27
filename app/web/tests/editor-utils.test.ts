import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  applyBcfContextToWorkflow,
  resolveBcfContextDefaults,
  sanitizeBcfFilename,
} from '../app/utils/bcf-defaults'
import {
  buildDraftKey,
  clearEditorDraft,
  loadEditorDraft,
  saveEditorDraft,
  workflowHasContent,
} from '../app/utils/editor-drafts'
import { findVisibleNodePosition } from '../app/utils/node-layout'
import { wouldCreateBindingCycle } from '../app/utils/workflow-bindings'

class MemoryStorage {
  private readonly values = new Map<string, string>()

  get length() {
    return this.values.size
  }

  clear() {
    this.values.clear()
  }

  getItem(key: string) {
    return this.values.get(key) ?? null
  }

  key(index: number) {
    return Array.from(this.values.keys())[index] ?? null
  }

  removeItem(key: string) {
    this.values.delete(key)
  }

  setItem(key: string, value: string) {
    this.values.set(key, value)
  }
}

test('buildDraftKey scopes drafts by user, project, and workflow context', () => {
  assert.equal(buildDraftKey({ userId: 7, projectId: 3, workflowRevisionId: 12 }), 'rcc4all:editor-draft:v1:u7:p3:w12')
  assert.equal(buildDraftKey({ userId: 7, projectId: 3, workflowRevisionId: null }), 'rcc4all:editor-draft:v1:u7:p3:wnew')
  assert.equal(buildDraftKey({ userId: null, localPath: 'a/b.json' }), 'rcc4all:editor-draft:v1:anon:local:a%2Fb.json')
  assert.equal(buildDraftKey({ userId: 7 }), 'rcc4all:editor-draft:v1:u7:scratch')
})

test('editor drafts round-trip and reject malformed records', () => {
  const storage = new MemoryStorage()
  const key = buildDraftKey({ userId: 1, projectId: 2, workflowRevisionId: 5 })
  const draft = {
    version: 1 as const,
    savedAt: '2026-12-27T10:00:00.000Z',
    workflow: { files: [], nodes: [{ id: 'n1' }], edges: [] },
    activeWorkflowPath: 'check.json',
    activeWorkflowSource: 'cms' as const,
    activeWorkflowRevisionId: 5,
    cmsRevisionIds: { 'model.ifc': 9 },
    cmsRevisionInfo: { 'model.ifc': { number: 2, createdAt: '2026-12-27T09:00:00.000Z' } },
  }
  saveEditorDraft(storage as unknown as Storage, key, draft)
  assert.deepEqual(loadEditorDraft(storage as unknown as Storage, key), draft)
  assert.equal(workflowHasContent(draft.workflow), true)
  assert.equal(workflowHasContent({ nodes: [], edges: [] }), false)

  storage.setItem(key, JSON.stringify({ version: 2, savedAt: 'x', workflow: draft.workflow }))
  assert.equal(loadEditorDraft(storage as unknown as Storage, key), null)
  storage.setItem(key, 'not json')
  assert.equal(loadEditorDraft(storage as unknown as Storage, key), null)
  storage.setItem(key, JSON.stringify({ ...draft, activeWorkflowSource: 'other' }))
  assert.equal(loadEditorDraft(storage as unknown as Storage, key), null)

  clearEditorDraft(storage as unknown as Storage, key)
  assert.equal(loadEditorDraft(storage as unknown as Storage, key), null)
})

test('findVisibleNodePosition stays inside visible bounds and flags full canvases', () => {
  const bounds = { minX: -500, maxX: 500, minY: -300, maxY: 300 }
  const first = findVisibleNodePosition([], bounds)
  assert.equal(first.needsFit, false)
  assert.ok(first.position.x >= bounds.minX && first.position.x <= bounds.maxX)
  assert.ok(first.position.y >= bounds.minY && first.position.y <= bounds.maxY)

  const second = findVisibleNodePosition([first.position], bounds)
  assert.equal(second.needsFit, false)
  assert.notDeepEqual(second.position, first.position)

  const tinyBounds = { minX: 0, maxX: 250, minY: 0, maxY: 90 }
  const full = findVisibleNodePosition([{ x: 20, y: 20 }], tinyBounds)
  assert.equal(full.needsFit, true)
  assert.ok(full.position.y >= 20 + 80 + 30)
})

test('wouldCreateBindingCycle detects edge and binding cycles', () => {
  const edges = [
    { source: 'a', target: 'b' },
    { source: 'b', target: 'c' },
  ]
  const bindings = {
    c: { x: 'a.out' },
  }
  assert.equal(wouldCreateBindingCycle('a', 'b', edges, {}), false)
  assert.equal(wouldCreateBindingCycle('a', 'a', [], {}), true)
  assert.equal(wouldCreateBindingCycle('c', 'a', edges, {}), true)
  assert.equal(wouldCreateBindingCycle('c', 'a', [], bindings), true)
  assert.equal(wouldCreateBindingCycle('a', 'c', edges, {}), false)
})

test('BCF defaults use project/user context and only replace untouched placeholders', () => {
  const defaults = resolveBcfContextDefaults({
    projectTitle: 'Bauvorhaben Nord',
    userName: 'Erika Mustermann',
    workflowPath: 'checks/fire.json',
  })
  assert.deepEqual(defaults, {
    projectName: 'Bauvorhaben Nord',
    author: 'Erika Mustermann',
    filename: 'fire.bcf',
  })
  assert.equal(sanitizeBcfFilename('U-Wert Nachweis.json'), 'U-Wert-Nachweis.bcf')
  assert.equal(sanitizeBcfFilename('bad/name?.json'), 'name.bcf')
  assert.equal(sanitizeBcfFilename(''), 'check-results.bcf')

  const workflow = {
    nodes: [
      {
        type: 'bcf_output',
        data: {
          nodeName: 'bcf_output',
          settings: {
            project_name: 'Default Project',
            author: 'Custom Author',
            output_filename: 'check-results.bcf',
          },
        },
      },
    ],
  }
  applyBcfContextToWorkflow(workflow, defaults)
  const settings = workflow.nodes[0]!.data.settings
  assert.equal(settings.project_name, 'Bauvorhaben Nord')
  assert.equal(settings.author, 'Custom Author')
  assert.equal(settings.output_filename, 'fire.bcf')
  assert.equal(settings.included_elements, 'failed')
  assert.equal(settings.mode, 'auto')

  const serialized = {
    nodes: [
      {
        id: 'bcf',
        type: 'bcf_output',
        settings: {
          project_name: 'Default Project',
          author: 'Default Author',
          output_filename: 'check-results.bcf',
        },
      },
    ],
  }
  applyBcfContextToWorkflow(serialized, defaults)
  assert.deepEqual(serialized.nodes[0]!.settings, {
    project_name: 'Bauvorhaben Nord',
    author: 'Erika Mustermann',
    output_filename: 'fire.bcf',
    included_elements: 'failed',
    mode: 'auto',
  })
})
