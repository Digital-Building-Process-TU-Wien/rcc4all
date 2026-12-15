const UPLOAD_TOKEN_RE = /^[\w-]{8,64}$/
const PATH_SEPARATOR_RE = /[/\\]/
const UNSAFE_FILENAME_CHARS_RE = /[^\w.-]/g
const MULTI_DOT_RE = /\.{2,}/g
const LEADING_DOT_RE = /^\.+/

export function sanitizeUploadFilename(rawName: string): string {
  const baseName = rawName.split(PATH_SEPARATOR_RE).pop() ?? ''
  const cleaned = baseName
    .trim()
    .replace(UNSAFE_FILENAME_CHARS_RE, '_')
    .replace(MULTI_DOT_RE, '.')
    .replace(LEADING_DOT_RE, '')
  return cleaned
}

export function isValidLocalUploadToken(token: string): boolean {
  return UPLOAD_TOKEN_RE.test(token.trim())
}
