import { resolve } from 'node:path'
import process from 'node:process'

/**
 * Runtime CMS feature flag driven by Nuxt's `runtimeConfig.public.cmsEnabled`
 * (`NUXT_PUBLIC_CMS_ENABLED=true|false`, defaults to `false`).
 */
export function isCmsEnabled(): boolean {
  return typeof useRuntimeConfig === 'function'
    ? Boolean(useRuntimeConfig().public.cmsEnabled)
    : process.env.NUXT_PUBLIC_CMS_ENABLED === 'true'
}

export function shouldBlockCmsRequest(path: string, enabled: boolean): boolean {
  if (enabled)
    return false
  const pathname = path.split('?')[0] ?? path
  return pathname === '/api/cms' || pathname.startsWith('/api/cms/')
}

export function getCmsDbUrl(): string {
  const configured = typeof useRuntimeConfig === 'function'
    ? useRuntimeConfig().cmsDbUrl
    : process.env.NUXT_CMS_DB_URL

  if (typeof configured === 'string' && configured.trim())
    return configured.trim()

  return `file:${resolve(process.cwd(), '.cms-data', 'cms.db')}`
}

export function getCmsUploadDir(): string {
  const configured = typeof useRuntimeConfig === 'function'
    ? useRuntimeConfig().cmsUploadDir
    : process.env.NUXT_CMS_UPLOAD_DIR

  if (typeof configured === 'string' && configured.trim())
    return resolve(configured.trim())

  return resolve(process.cwd(), '.cms-data', 'uploads')
}

export function getCmsSessionTtlDays(): number {
  const configured = Number(
    typeof useRuntimeConfig === 'function'
      ? useRuntimeConfig().cmsSessionTtlDays
      : process.env.NUXT_CMS_SESSION_TTL_DAYS,
  )

  return Number.isFinite(configured) && configured > 0 ? configured : 7
}
