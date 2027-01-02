/**
 * Returns a safe internal redirect target from an untrusted query param.
 * Only same-origin absolute paths are allowed (no protocol-relative `//host`).
 */
export function resolveSafeRedirect(
  raw: unknown,
  fallback = '/workspaces',
): string {
  const value = Array.isArray(raw) ? raw[0] : raw
  if (typeof value !== 'string')
    return fallback
  const trimmed = value.trim()
  if (!trimmed.startsWith('/'))
    return fallback
  if (trimmed.startsWith('//') || trimmed.startsWith('/\\'))
    return fallback
  return trimmed
}
