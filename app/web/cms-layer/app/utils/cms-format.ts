const JSON_EXTENSION_RE = /\.json$/i

export function stripJsonExtension(name: string): string {
  return name.replace(JSON_EXTENSION_RE, '')
}

export function formatCmsDate(value: string | null | undefined, locale: string): string {
  if (!value)
    return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime()))
    return value
  return new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

export function formatCmsBytes(bytes: number | null | undefined): string {
  const value = bytes ?? 0
  if (value < 1024)
    return `${value} B`
  if (value < 1024 * 1024)
    return `${(value / 1024).toFixed(1)} KB`
  return `${(value / (1024 * 1024)).toFixed(2)} MB`
}

export function formatCmsDuration(durationMs: number | null | undefined): string {
  if (durationMs === null || durationMs === undefined || !Number.isFinite(durationMs))
    return ''
  if (durationMs < 1000)
    return `${Math.round(durationMs)} ms`
  if (durationMs < 60_000)
    return `${(durationMs / 1000).toFixed(1)} s`
  const minutes = Math.floor(durationMs / 60_000)
  const seconds = Math.round((durationMs % 60_000) / 1000)
  return `${minutes}m ${seconds}s`
}

export function roleTranslationKey(role: string): string {
  if (role === 'super-admin')
    return 'cms.roles.superAdmin'
  if (role === 'group-admin')
    return 'cms.roles.groupAdmin'
  return 'cms.roles.user'
}

export function primaryRole(roles: string[]): 'super-admin' | 'group-admin' | 'user' {
  if (roles.includes('super-admin'))
    return 'super-admin'
  if (roles.includes('group-admin'))
    return 'group-admin'
  return 'user'
}
