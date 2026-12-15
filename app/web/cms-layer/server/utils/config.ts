import { resolve } from 'node:path'
import process from 'node:process'

/**
 * Runtime CMS kill switch. Defaults to `false` everywhere unless explicitly
 * enabled via `NUXT_CMS_ENABLED=true`. Throws on non-boolean values.
 */
export function isCmsEnabled(): boolean {
  const raw = typeof useRuntimeConfig === 'function'
    ? useRuntimeConfig().cmsEnabled
    : process.env.NUXT_CMS_ENABLED

  if (raw === undefined || raw === '' || raw === false || raw === 'false')
    return false
  if (raw === true || raw === 'true')
    return true

  throw new Error(`Invalid NUXT_CMS_ENABLED value: expected "true" or "false", got ${JSON.stringify(raw)}`)
}

export function shouldBlockCmsRequest(path: string, enabled: boolean): boolean {
  if (enabled)
    return false
  const pathname = path.split('?')[0] ?? path
  return pathname === '/api/cms' || pathname.startsWith('/api/cms/')
}

export function getCmsDbUrl(): string {
  const fromEnv = process.env.NUXT_CMS_DB_URL?.trim()
  if (fromEnv)
    return fromEnv

  if (typeof useRuntimeConfig === 'function') {
    const configured = useRuntimeConfig().cmsDbUrl
    if (typeof configured === 'string' && configured.trim())
      return configured.trim()
  }

  return `file:${resolve(process.cwd(), '.cms-data', 'cms.db')}`
}

export function getCmsUploadDir(): string {
  const fromEnv = process.env.NUXT_CMS_UPLOAD_DIR?.trim()
  if (fromEnv)
    return resolve(fromEnv)

  if (typeof useRuntimeConfig === 'function') {
    const configured = useRuntimeConfig().cmsUploadDir
    if (typeof configured === 'string' && configured.trim())
      return resolve(configured.trim())
  }

  return resolve(process.cwd(), '.cms-data', 'uploads')
}

export function getCmsSessionTtlDays(): number {
  const fromEnv = Number(process.env.NUXT_CMS_SESSION_TTL_DAYS)
  if (Number.isFinite(fromEnv) && fromEnv > 0)
    return fromEnv

  if (typeof useRuntimeConfig === 'function') {
    const configured = Number(useRuntimeConfig().cmsSessionTtlDays)
    if (Number.isFinite(configured) && configured > 0)
      return configured
  }

  return 7
}
