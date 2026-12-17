import { isCmsEnabled, shouldBlockCmsRequest } from '../utils/config'

/**
 * Blocks all `/api/cms/**` routes with 404 when `NUXT_PUBLIC_CMS_ENABLED` is false.
 * Intentionally does NOT import the Drizzle DB module so disabling the CMS
 * guarantees zero SQLite initialization or disk writes.
 */
export default defineEventHandler((event) => {
  if (shouldBlockCmsRequest(event.path, isCmsEnabled())) {
    throw createError({
      statusCode: 404,
      statusMessage: 'Not Found',
    })
  }
})
