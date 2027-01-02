import { addTemplateToProjectSchema } from '../../../../../shared/schemas/cms'
import { getCmsDb } from '../../../../db'
import { addTemplateToProject } from '../../../../services/files'
import { requireCmsRequestUser } from '../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const templateId = parsePositiveIntParam(event, 'id')
    const body = addTemplateToProjectSchema.parse(await readBody(event))
    return await addTemplateToProject(db, actor, templateId, body.projectId, {
      entryKey: body.entryKey,
    })
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
