import { getCmsDb } from '../../../db'
import { deleteTemplate } from '../../../services/templates'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const templateId = parsePositiveIntParam(event, 'id')
    const result = await deleteTemplate(db, actor, templateId)
    return result
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
