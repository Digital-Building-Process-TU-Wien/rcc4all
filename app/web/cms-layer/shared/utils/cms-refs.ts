import type { EditorSourceContext } from '../../../shared/contracts/editor-sources'

export const CMS_PROJECT_SOURCE_ID = 'cms-project'

const PATH_SEPARATOR_RE = /[/\\]/
const UNSAFE_FILENAME_CHARS_RE = /[^\w.-]/g
const MULTI_DOT_RE = /\.{2,}/g
const LEADING_DOT_RE = /^\.+/

export function sanitizeUploadFilename(rawName: string): string {
  const baseName = rawName.split(PATH_SEPARATOR_RE).pop() ?? ''
  return baseName
    .trim()
    .replace(UNSAFE_FILENAME_CHARS_RE, '_')
    .replace(MULTI_DOT_RE, '.')
    .replace(LEADING_DOT_RE, '')
}

export function parsePositiveInt(value: unknown): number | null {
  if (typeof value === 'number')
    return Number.isInteger(value) && value > 0 ? value : null
  if (typeof value === 'string' && value.trim()) {
    const num = Number(value.trim())
    return Number.isInteger(num) && num > 0 ? num : null
  }
  return null
}

export function parseCmsProjectContextId(context?: EditorSourceContext | null): number | null {
  if (!context || context.sourceId !== CMS_PROJECT_SOURCE_ID)
    return null
  return parsePositiveInt(context.contextId)
}

export function parseCmsProjectIdFromMeta(executionMeta?: Record<string, unknown>): number | null {
  if (!executionMeta)
    return null

  const explicit = parsePositiveInt(executionMeta.cmsProjectId)
  if (explicit !== null)
    return explicit

  if (executionMeta.sourceId === CMS_PROJECT_SOURCE_ID)
    return parsePositiveInt(executionMeta.contextId)

  return null
}
