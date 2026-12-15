import { resolve } from 'node:path'
import process from 'node:process'

export const DEV_FILES_DIRECTORY = resolve(process.cwd(), '.dev-files')

/**
 * Strictly two modes driven by `NUXT_CMS_ENABLED`:
 * - `false` / unset -> Local `.dev-files` mode (enabled)
 * - `true`          -> CMS mode (`.dev-files` disabled)
 */
export function isLocalFilesEnabled(): boolean {
  const raw = typeof useRuntimeConfig === 'function'
    ? (useRuntimeConfig() as Record<string, unknown>).cmsEnabled
    : process.env.NUXT_CMS_ENABLED

  if (raw === undefined || raw === '' || raw === false || raw === 'false')
    return true
  if (raw === true || raw === 'true')
    return false

  throw new Error(`Invalid NUXT_CMS_ENABLED value: expected "true" or "false", got ${JSON.stringify(raw)}`)
}

/**
 * Guards `.dev-files` endpoints: active only in local `.dev-files` mode
 * (`NUXT_CMS_ENABLED=false`). Returns 404 in CMS mode.
 */
export function assertLocalFilesEnabled(): void {
  if (!isLocalFilesEnabled()) {
    throw createError({
      statusCode: 404,
      statusMessage: 'Not Found',
    })
  }
}

/** Backwards-compatible alias for `assertLocalFilesEnabled`. */
export function assertDevOnly(): void {
  assertLocalFilesEnabled()
}

/** `true` for ENOENT/ENOTDIR, the two "this path is not there" errors. */
export function isMissingPathError(error: unknown): boolean {
  return typeof error === 'object'
    && error !== null
    && 'code' in error
    && (error.code === 'ENOENT' || error.code === 'ENOTDIR')
}
