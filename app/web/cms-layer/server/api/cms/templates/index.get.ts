import { getCmsDb } from '../../../db'
import { listTemplates } from '../../../services/templates'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const docs = await listTemplates(db, actor)
    return { docs }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
