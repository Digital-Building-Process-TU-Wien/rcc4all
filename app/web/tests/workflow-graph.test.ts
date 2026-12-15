import type { StoredEdge, StoredNode } from '../app/utils/nodes'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { extractSubworkflowGraph } from '../app/utils/subworkflow-graph'
import { hydrateWorkflow, serializeScope } from '../app/utils/workflow-serialization'

function makeNode(
  id: string,
  nodeName: string,
  x: number,
  bindings: Record<string, string> = {},
): StoredNode {
  return {
    id,
    position: { x, y: 100 },
    data: {
      label: nodeName,
      nodeName,
      settings: {},
      input_bindings: { ...bindings },
    },
  }
}

test('serializeScope strips UI-only nodes and hydrateWorkflow restores defaults and handles', () => {
  const nodes: StoredNode[] = [
    makeNode('file1', 'file_input', 0),
    makeNode('f1', 'ifc_element_filter', 240, { model_slug: 'file1.model_slug' }),
    makeNode('preview', 'JsonOutput', 480),
  ]
  const edges: StoredEdge[] = [
    { id: 'e1', source: 'file1', target: 'f1', sourceHandle: 'output', targetHandle: 'input' },
    { id: 'e2', source: 'f1', target: 'preview', sourceHandle: 'output', targetHandle: 'input' },
  ]

  const serialized = serializeScope(nodes, edges)
  assert.deepEqual(serialized.nodes.map(n => n.id), ['file1', 'f1'])
  assert.deepEqual(serialized.edges, [{ source: 'file1', target: 'f1' }])

  const hydrated = hydrateWorkflow({
    files: [{ slug: 'arch', path: 'arch.ifc' }],
    nodes: serialized.nodes,
    edges: serialized.edges,
  })
  assert.deepEqual(hydrated.files.map(f => f.slug), ['main', 'arch'])
  assert.equal(hydrated.rootFrame.nodes[0]?.data.noInput, true)
  assert.equal(hydrated.rootFrame.edges[0]?.sourceHandle, 'output')
  assert.equal(hydrated.rootFrame.edges[0]?.targetHandle, 'input')
})

test('extractSubworkflowGraph extracts selected nodes with name-only boundary ports', () => {
  const nodes: StoredNode[] = [
    makeNode('f1', 'ifc_element_filter', 0),
    makeNode('l1', 'loi_check', 240, { express_ids: 'f1.express_ids' }),
    makeNode('b1', 'bcf_output', 480, { elements: 'l1.elements' }),
  ]
  const edges: StoredEdge[] = [
    { id: 'e1', source: 'f1', target: 'l1', sourceHandle: 'output', targetHandle: 'input' },
    { id: 'e2', source: 'l1', target: 'b1', sourceHandle: 'output', targetHandle: 'input' },
  ]

  let seq = 0
  const result = extractSubworkflowGraph(nodes, edges, ['l1'], 'LOI Sub', () => `gen-${++seq}`)
  assert.equal(result.ok, true)
  if (!result.ok)
    return

  assert.deepEqual(result.removedNodeIds, ['l1'])
  assert.deepEqual(result.subworkflowNode.data.input_bindings, {
    express_ids: 'f1.express_ids',
  })
  assert.deepEqual(result.reboundParents, [
    { nodeId: 'b1', bindings: { elements: `${result.subworkflowNode.id}.elements` } },
  ])
  assert.equal(result.remainingEdges.length, 2)
  assert.equal(result.remainingEdges[0]?.targetHandle, 'input:express_ids')
  assert.equal(result.remainingEdges[1]?.sourceHandle, 'output:elements')

  const inner = result.subworkflowNode.data.subworkflow!
  const inputPortNode = inner.nodes.find(n => n.data.nodeName === 'subworkflow_input')
  const outputPortNode = inner.nodes.find(n => n.data.nodeName === 'subworkflow_output')
  assert.deepEqual(inputPortNode?.data.settings?.port, { name: 'express_ids' })
  assert.deepEqual(outputPortNode?.data.settings?.port, { name: 'elements' })
})

test('extractSubworkflowGraph rejects empty selection and multi-output conflicts', () => {
  const nodes: StoredNode[] = [
    makeNode('l1', 'loi_check', 0),
    makeNode('b1', 'bcf_output', 240, { elements: 'l1.elements' }),
    makeNode('f1', 'ifc_element_filter', 240, { express_ids: 'l1.failed_express_ids' }),
  ]
  assert.deepEqual(extractSubworkflowGraph(nodes, [], [], 'Empty'), {
    ok: false,
    reason: 'empty',
    details: [],
  })

  const conflict = extractSubworkflowGraph(nodes, [], ['l1'], 'Conflict')
  assert.equal(conflict.ok, false)
  if (!conflict.ok) {
    assert.equal(conflict.reason, 'output-conflict')
    assert.deepEqual(conflict.details, ['l1.elements', 'l1.failed_express_ids'])
  }
})

test('extractSubworkflowGraph infers output port for edges to binding-less nodes like JsonOutput', () => {
  const nodes: StoredNode[] = [
    makeNode('f1', 'ifc_element_filter', 0),
    makeNode('l1', 'loi_check', 240, { express_ids: 'f1.express_ids' }),
    makeNode('preview', 'JsonOutput', 480),
  ]
  const edges: StoredEdge[] = [
    { id: 'e1', source: 'f1', target: 'l1', sourceHandle: 'output', targetHandle: 'input' },
    { id: 'e2', source: 'l1', target: 'preview', sourceHandle: 'output', targetHandle: 'input' },
  ]

  let seq = 0
  const result = extractSubworkflowGraph(nodes, edges, ['l1'], 'Preview Sub', () => `gen-${++seq}`)
  assert.equal(result.ok, true)
  if (!result.ok)
    return

  const inner = result.subworkflowNode.data.subworkflow!
  const inputPortNode = inner.nodes.find(n => n.data.nodeName === 'subworkflow_input')
  const outputPortNode = inner.nodes.find(n => n.data.nodeName === 'subworkflow_output')
  assert.ok(inputPortNode)
  assert.ok(outputPortNode)
  assert.equal(result.remainingEdges[1]?.sourceHandle, `output:${(outputPortNode.data.settings?.port as { name: string }).name}`)
})

test('hydrateWorkflow restores port target handles and fixed output handles for hybrid nodes', () => {
  const nodes: StoredNode[] = [
    makeNode('walls', 'ifc_element_filter', 0),
    makeNode('spaces', 'ifc_element_filter', 0),
    makeNode('openings', 'opening_surface', 240, {
      express_ids: 'walls.express_ids',
      space_express_ids: 'spaces.express_ids',
    }),
    makeNode('gen', 'opening_surface_ifc_generator', 480, {
      openings: 'openings.openings',
    }),
    makeNode('doors', 'ifc_element_filter', 0),
    makeNode('doorPos', 'get_element_creation_position_door', 240, {
      express_ids: 'doors.express_ids',
      space_express_ids: 'spaces.express_ids',
    }),
    makeNode('out', 'bcf_output', 480, {
      elements: 'doorPos.positions',
    }),
  ]
  const edges: StoredEdge[] = [
    { id: 'e1', source: 'walls', target: 'openings', sourceHandle: 'output', targetHandle: 'input:express_ids' },
    { id: 'e2', source: 'spaces', target: 'openings', sourceHandle: 'output', targetHandle: 'input:space_express_ids' },
    { id: 'e3', source: 'openings', target: 'gen', sourceHandle: 'output', targetHandle: 'input' },
    { id: 'e4', source: 'doors', target: 'doorPos', sourceHandle: 'output', targetHandle: 'input:express_ids' },
    { id: 'e5', source: 'spaces', target: 'doorPos', sourceHandle: 'output', targetHandle: 'input:space_express_ids' },
    { id: 'e6', source: 'doorPos', target: 'out', sourceHandle: 'output', targetHandle: 'input' },
  ]

  const serialized = serializeScope(nodes, edges)
  const hydrated = hydrateWorkflow({
    nodes: serialized.nodes,
    edges: serialized.edges,
  })

  const edgeByPair = new Map(hydrated.rootFrame.edges.map(e => [`${e.source}->${e.target}`, e]))
  assert.equal(edgeByPair.get('walls->openings')?.sourceHandle, 'output')
  assert.equal(edgeByPair.get('walls->openings')?.targetHandle, 'input:express_ids')
  assert.equal(edgeByPair.get('spaces->openings')?.targetHandle, 'input:space_express_ids')
  assert.equal(edgeByPair.get('openings->gen')?.sourceHandle, 'output')
  assert.equal(edgeByPair.get('openings->gen')?.targetHandle, 'input')
  assert.equal(edgeByPair.get('doors->doorPos')?.sourceHandle, 'output')
  assert.equal(edgeByPair.get('doors->doorPos')?.targetHandle, 'input:express_ids')
  assert.equal(edgeByPair.get('spaces->doorPos')?.targetHandle, 'input:space_express_ids')
  assert.equal(edgeByPair.get('doorPos->out')?.sourceHandle, 'output')
  assert.equal(edgeByPair.get('doorPos->out')?.targetHandle, 'input')
})
