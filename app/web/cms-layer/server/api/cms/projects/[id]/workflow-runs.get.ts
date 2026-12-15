import { getCmsDb } from '../../../../db'
import { listProjectWorkflowRuns } from '../../../../services/workflow-runs'
import { getCmsRequestUser } from '../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const projectId = parsePositiveIntParam(event, 'id')
    const docs = await listProjectWorkflowRuns(db, actor, projectId)
    return { docs }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
