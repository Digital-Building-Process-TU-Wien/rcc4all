import { getCmsDb } from '../../../db'
import { listGroups } from '../../../services/groups'
import { getCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const docs = await listGroups(db, actor)
    return { docs }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
