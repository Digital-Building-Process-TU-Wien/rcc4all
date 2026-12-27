import { loginSchema } from '../../../../shared/schemas/cms'
import { getCmsDb } from '../../../db'
import {
  authenticateCredentials,
  CMS_SESSION_COOKIE,
  createSession,
  revokeSession,
  setCmsSessionCookie,
  toUserDto,
} from '../../../utils/auth'
import { CmsServiceError, handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const body = loginSchema.parse(await readBody(event))
    const db = await getCmsDb()
    const user = await authenticateCredentials(db, body.email, body.password)
    if (!user) {
      throw new CmsServiceError(401, 'Invalid email or password')
    }

    const previousToken = getCookie(event, CMS_SESSION_COOKIE)
    if (previousToken) {
      await revokeSession(db, previousToken)
    }

    const session = await createSession(db, user.id)
    setCmsSessionCookie(event, session.token, session.expiresAt)

    return {
      user: toUserDto(user),
    }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
