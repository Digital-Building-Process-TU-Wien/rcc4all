import { resolve } from 'node:path'
import process from 'node:process'

export const DEV_FILES_DIRECTORY = resolve(process.cwd(), '.dev-files')

export function parseBooleanFlag(value: unknown): boolean {
  if (typeof value === 'boolean')
    return value
  if (typeof value === 'number')
    return value === 1
  if (typeof value === 'string') {
    const normalized = value.trim().toLowerCase()
    return normalized === 'true' || normalized === '1'
  }
  return false
}

export function isLocalFilesEnabled(): boolean {
  if (import.meta.dev)
    return true

  if (parseBooleanFlag(process.env.NUXT_LOCAL_FILES_ENABLED))
    return true

  if (typeof useRuntimeConfig === 'function') {
    const config = useRuntimeConfig()
    if (parseBooleanFlag(config.localFilesEnabled) || parseBooleanFlag(config.public?.localFilesEnabled))
      return true
  }

  return false
}

/**
 * Guards `.dev-files` endpoints: enabled by default in development and
 * opt-in in production via `NUXT_LOCAL_FILES_ENABLED=true`.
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
