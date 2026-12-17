import { getCmsDb } from '../../../db'
import {
  clearCmsSessionCookie,
  CMS_SESSION_COOKIE,
  revokeSession,
} from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const token = getCookie(event, CMS_SESSION_COOKIE)
    if (token) {
      const db = await getCmsDb()
      await revokeSession(db, token)
    }
    clearCmsSessionCookie(event)
    return { ok: true }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
