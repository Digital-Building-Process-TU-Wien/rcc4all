import assert from 'node:assert/strict'
import { test } from 'node:test'
import { WorkflowDefinitionSchema } from '../app/schemas'
import {
  cloneStarterWorkflow,
  getStarterTemplate,
  STARTER_TEMPLATES,
} from '../app/utils/starter-templates'

test('starter templates are valid workflows with connected check nodes', () => {
  assert.ok(STARTER_TEMPLATES.length >= 4)
  assert.equal(new Set(STARTER_TEMPLATES.map(template => template.id)).size, STARTER_TEMPLATES.length)

  for (const template of STARTER_TEMPLATES) {
    assert.ok(template.nameKey.startsWith('templates.builtIn.'))
    assert.ok(template.descriptionKey.startsWith('templates.builtIn.'))
    const workflow = WorkflowDefinitionSchema.parse(cloneStarterWorkflow(template))
    const nodeIds = new Set((workflow.nodes ?? []).map(node => node.id))
    assert.deepEqual(
      (workflow.nodes ?? []).map(node => node.type).sort(),
      ['bcf_output', 'file_input', 'ifc_element_filter', 'loi_check'],
    )
    for (const edge of workflow.edges ?? []) {
      assert.ok(nodeIds.has(edge.source), `${template.id}: missing edge source ${edge.source}`)
      assert.ok(nodeIds.has(edge.target), `${template.id}: missing edge target ${edge.target}`)
    }
    for (const node of workflow.nodes ?? []) {
      for (const reference of Object.values(node.input_bindings ?? {})) {
        const sourceId = reference.split('.')[0] ?? ''
        assert.ok(nodeIds.has(sourceId), `${template.id}: binding references unknown node ${reference}`)
      }
    }
    const loi = (workflow.nodes ?? []).find(node => node.type === 'loi_check')
    const settings = loi?.settings as { rows?: Array<Record<string, unknown>> } | undefined
    assert.equal(settings?.rows?.length, 1)
    assert.ok(typeof settings?.rows?.[0]?.condition === 'string')
  }
})

test('cloneStarterWorkflow returns an independent copy and lookup works', () => {
  const template = getStarterTemplate('wallFireRating')
  assert.ok(template)
  const clone = cloneStarterWorkflow(template)
  clone.nodes = []
  assert.ok((template.workflow.nodes ?? []).length > 0)
  assert.equal(getStarterTemplate('does-not-exist'), undefined)
  assert.equal(getStarterTemplate(null), undefined)
})
