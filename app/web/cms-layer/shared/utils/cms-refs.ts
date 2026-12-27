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
