import { createTemplateSchema } from '../../../../shared/schemas/cms'
import { getCmsDb } from '../../../db'
import { createTemplate } from '../../../services/templates'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const body = createTemplateSchema.parse(await readBody(event))
    const template = await createTemplate(db, actor, body)
    return { template }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
