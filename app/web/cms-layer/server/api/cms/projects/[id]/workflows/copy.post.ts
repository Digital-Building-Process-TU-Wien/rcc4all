import { copyWorkflowRevisionSchema } from '../../../../../../shared/schemas/cms'
import { getCmsDb } from '../../../../../db'
import { copyWorkflowRevisionToProject } from '../../../../../services/files'
import { requireCmsRequestUser } from '../../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const targetProjectId = parsePositiveIntParam(event, 'id')
    const body = copyWorkflowRevisionSchema.parse(await readBody(event))
    return await copyWorkflowRevisionToProject(
      db,
      actor,
      body.sourceRevisionId,
      targetProjectId,
      { entryKey: body.entryKey },
    )
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
