import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { test } from 'node:test'

interface LocaleTree {
  [key: string]: string | LocaleTree
}

function flatten(obj: LocaleTree, prefix = '', out = new Set<string>()): Set<string> {
  for (const [key, value] of Object.entries(obj)) {
    const full = prefix ? `${prefix}.${key}` : key
    if (value && typeof value === 'object' && !Array.isArray(value))
      flatten(value, full, out)
    else
      out.add(full)
  }
  return out
}

function readLocale(locale: 'en' | 'de', file: 'app' | 'nodes'): LocaleTree {
  return JSON.parse(readFileSync(join(process.cwd(), 'i18n/locales', locale, `${file}.json`), 'utf-8')) as LocaleTree
}

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    const stat = statSync(full)
    if (stat.isDirectory()) {
      if (name === 'node_modules' || name === '.nuxt' || name === '.output')
        continue
      walk(full, out)
    }
    else if (/\.(?:vue|ts)$/.test(name)) {
      out.push(full)
    }
  }
  return out
}

const DYNAMIC_KEYS = [
  'projects.runStatus.pending',
  'projects.runStatus.running',
  'projects.runStatus.completed',
  'projects.runStatus.failed',
  'cms.roles.superAdmin',
  'cms.roles.groupAdmin',
  'cms.roles.user',
  'editorSources.cmsProjectWorkflows',
  'editorSources.localDisk',
  'editorSources.fromComputerJson',
  'node.loiCheck.condition.equals',
  'node.loiCheck.condition.not_equals',
  'node.loiCheck.condition.lt',
  'node.loiCheck.condition.le',
  'node.loiCheck.condition.gt',
  'node.loiCheck.condition.ge',
  'node.loiCheck.condition.contains',
  'node.loiCheck.condition.one_of',
  'node.loiCheck.condition.between',
  'node.loiCheck.condition.outside',
  'node.loiCheck.condition.is_true',
  'node.loiCheck.condition.is_false',
  'node.loiCheck.condition.is_filled',
  'node.loiCheck.condition.is_empty',
  'node.loiCheck.condition.is_present',
]

test('all static i18n keys exist in EN and DE with full parity', () => {
  const en = flatten(readLocale('en', 'app'))
  const de = flatten(readLocale('de', 'app'))
  const enNodes = flatten(readLocale('en', 'nodes'))
  const deNodes = flatten(readLocale('de', 'nodes'))

  const used = new Map<string, string>()
  for (const key of DYNAMIC_KEYS)
    used.set(key, '(dynamic)')

  const files = [
    ...walk(join(process.cwd(), 'app')),
    ...walk(join(process.cwd(), 'cms-layer/app')),
  ]
  for (const file of files) {
    const content = readFileSync(file, 'utf-8')
    for (const match of content.matchAll(/\bt\(\s*['"]([^'"]+)['"]/g)) {
      const key = match[1]!
      if (!used.has(key))
        used.set(key, file.replace(process.cwd(), ''))
    }
  }

  const missing: string[] = []
  for (const key of used.keys()) {
    const hasEn = key.startsWith('node.') ? enNodes.has(key) : en.has(key)
    const hasDe = key.startsWith('node.') ? deNodes.has(key) : de.has(key)
    if (!hasEn || !hasDe)
      missing.push(`${key} (${used.get(key)})`)
  }
  assert.deepEqual(missing.sort(), [], `Missing i18n keys:\n${missing.join('\n')}`)

  assert.deepEqual(
    [...en].filter(key => !de.has(key)).sort(),
    [],
    'app.json has EN-only keys',
  )
  assert.deepEqual(
    [...de].filter(key => !en.has(key)).sort(),
    [],
    'app.json has DE-only keys',
  )
  assert.deepEqual(
    [...enNodes].filter(key => !deNodes.has(key)).sort(),
    [],
    'nodes.json has EN-only keys',
  )
  assert.deepEqual(
    [...deNodes].filter(key => !enNodes.has(key)).sort(),
    [],
    'nodes.json has DE-only keys',
  )
})
