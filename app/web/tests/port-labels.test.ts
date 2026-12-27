import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import test from 'node:test'
import { nodeNameToI18nKey, resolvePortLabel } from '../app/composables/usePortLabel'
import { getNodeInputPorts, getNodeOutputPorts, getRegisteredNodeNames } from '../app/schemas'

interface NodeLocaleFile {
  ports: Record<string, string>
  node: Record<string, { ports?: Record<string, string>, portHints?: Record<string, string> }>
}

function readLocaleNodes(locale: 'en' | 'de'): NodeLocaleFile {
  const filePath = resolve(import.meta.dirname, `../i18n/locales/${locale}/nodes.json`)
  return JSON.parse(readFileSync(filePath, 'utf-8')) as NodeLocaleFile
}

function makeLookup(localeFile: NodeLocaleFile) {
  function lookup(key: string): string | undefined {
    const parts = key.split('.')
    let current: unknown = localeFile
    for (const part of parts) {
      if (typeof current !== 'object' || current === null || !(part in current))
        return undefined
      current = (current as Record<string, unknown>)[part]
    }
    return typeof current === 'string' ? current : undefined
  }

  return {
    t: (key: string) => lookup(key) ?? key,
    te: (key: string) => lookup(key) !== undefined,
  }
}

test('nodeNameToI18nKey maps snake_case node names to camelCase i18n keys', () => {
  assert.equal(nodeNameToI18nKey('opening_surface'), 'openingSurface')
  assert.equal(nodeNameToI18nKey('generate_3d_cube'), 'generate3dCube')
  assert.equal(nodeNameToI18nKey('get_element_creation_position_door'), 'getElementCreationPositionDoor')
})

test('resolvePortLabel prefers per-node override, then shared port, then fallback', () => {
  const { t, te } = makeLookup(readLocaleNodes('en'))

  assert.equal(resolvePortLabel('opening_surface', 'express_ids', t, te), 'Host elements')
  assert.equal(resolvePortLabel('generate_3d_cube', 'elements', t, te), 'Base elements')
  assert.equal(resolvePortLabel('collision', 'list_a', t, te), 'List A')
  assert.equal(resolvePortLabel('collision', 'unknown_port', t, te, 'Custom Fallback'), 'Custom Fallback')
})

test('every registered node input and output port has EN and DE translations', () => {
  const en = makeLookup(readLocaleNodes('en'))
  const de = makeLookup(readLocaleNodes('de'))

  for (const nodeName of getRegisteredNodeNames()) {
    const portNode = { data: { label: nodeName, nodeName } }
    const allPorts = [
      ...getNodeInputPorts(portNode).map(p => p.name),
      ...getNodeOutputPorts(portNode).map(p => p.name),
    ]

    for (const portName of allPorts) {
      const enLabel = resolvePortLabel(nodeName, portName, en.t, en.te, '__MISSING__')
      const deLabel = resolvePortLabel(nodeName, portName, de.t, de.te, '__MISSING__')
      assert.notEqual(enLabel, '__MISSING__', `Missing EN translation for ${nodeName}.${portName}`)
      assert.notEqual(deLabel, '__MISSING__', `Missing DE translation for ${nodeName}.${portName}`)
    }
  }
})
