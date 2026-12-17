import { getCmsDb } from '../../../../db'
import { restoreProject } from '../../../../services/projects'
import { requireCmsRequestUser } from '../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const projectId = parsePositiveIntParam(event, 'id')
    const project = await restoreProject(db, actor, projectId)
    return { project }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
