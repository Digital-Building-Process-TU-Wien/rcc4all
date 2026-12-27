import { getCmsDb } from '../../../db'
import { listUsers } from '../../../services/users'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const query = getQuery(event)
    const search = typeof query.search === 'string' ? query.search : undefined
    const docs = await listUsers(db, actor, search)
    return { docs }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
