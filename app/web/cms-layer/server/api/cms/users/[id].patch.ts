import { updateUserSchema } from '../../../../shared/schemas/cms'
import { getCmsDb } from '../../../db'
import { updateUser } from '../../../services/users'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const userId = parsePositiveIntParam(event, 'id')
    const body = updateUserSchema.parse(await readBody(event))
    const user = await updateUser(db, actor, userId, body)
    return { user }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
