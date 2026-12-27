import { resolve } from 'node:path'
import process from 'node:process'
import { isCmsEnabled } from '../../cms-layer/server/utils/config'

export const DEV_FILES_DIRECTORY = resolve(process.cwd(), '.dev-files')

/** Local `.dev-files` mode is active whenever CMS mode is disabled. */
export function isLocalFilesEnabled(): boolean {
  return !isCmsEnabled()
}

/**
 * Guards `.dev-files` endpoints: active only in local `.dev-files` mode
 * (`NUXT_PUBLIC_CMS_ENABLED=false`). Returns 404 in CMS mode.
 */
export function assertLocalFilesEnabled(): void {
  if (!isLocalFilesEnabled()) {
    throw createError({
      statusCode: 404,
      statusMessage: 'Not Found',
    })
  }
}

/** `true` for ENOENT/ENOTDIR, the two "this path is not there" errors. */
export function isMissingPathError(error: unknown): boolean {
  return typeof error === 'object'
    && error !== null
    && 'code' in error
    && (error.code === 'ENOENT' || error.code === 'ENOTDIR')
}
