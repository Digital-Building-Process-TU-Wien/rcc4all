import { getCmsDb } from '../../../db'
import { deleteUser } from '../../../services/users'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const userId = parsePositiveIntParam(event, 'id')
    return await deleteUser(db, actor, userId)
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
