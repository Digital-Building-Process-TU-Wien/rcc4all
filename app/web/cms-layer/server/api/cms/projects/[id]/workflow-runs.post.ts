import { createWorkflowRunSchema } from '../../../../../shared/schemas/cms'
import { getCmsDb } from '../../../../db'
import { createWorkflowRun } from '../../../../services/workflow-runs'
import { requireCmsRequestUser } from '../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const projectId = parsePositiveIntParam(event, 'id')
    const body = createWorkflowRunSchema.parse(await readBody(event))
    const run = await createWorkflowRun(db, actor, projectId, body)
    return { run }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
