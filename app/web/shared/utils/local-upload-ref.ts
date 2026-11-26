export const LOCAL_UPLOAD_PREFIX = 'local-upload:'

const UPLOAD_TOKEN_RE = /^[\w-]{8,64}$/
const PATH_SEPARATOR_RE = /[/\\]/
const UNSAFE_FILENAME_CHARS_RE = /[^\w.-]/g
const MULTI_DOT_RE = /\.{2,}/g
const LEADING_DOT_RE = /^\.+/

export interface ParsedLocalUploadRef {
  token: string
  filename: string
}

export function isLocalUploadRef(ref: string): boolean {
  return ref.startsWith(LOCAL_UPLOAD_PREFIX)
}

export function sanitizeUploadFilename(rawName: string): string {
  const baseName = rawName.split(PATH_SEPARATOR_RE).pop() ?? ''
  const cleaned = baseName
    .trim()
    .replace(UNSAFE_FILENAME_CHARS_RE, '_')
    .replace(MULTI_DOT_RE, '.')
    .replace(LEADING_DOT_RE, '')
  return cleaned
}

export function formatLocalUploadRef(token: string, filename: string): string {
  return `${LOCAL_UPLOAD_PREFIX}${token}/${filename}`
}

export function parseLocalUploadRef(ref: string): ParsedLocalUploadRef | null {
  if (!isLocalUploadRef(ref))
    return null

  const rest = ref.slice(LOCAL_UPLOAD_PREFIX.length)
  const slashIndex = rest.indexOf('/')
  if (slashIndex <= 0 || slashIndex !== rest.lastIndexOf('/'))
    return null

  const token = rest.slice(0, slashIndex)
  const filename = rest.slice(slashIndex + 1)

  if (!UPLOAD_TOKEN_RE.test(token))
    return null
  if (!filename || filename === '.' || filename === '..' || filename.includes('\0'))
    return null

  return { token, filename }
}
