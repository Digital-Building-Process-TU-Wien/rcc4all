import { getCmsDb } from '../../../db'
import { hardDeleteProject, softDeleteProject } from '../../../services/projects'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const projectId = parsePositiveIntParam(event, 'id')
    const query = getQuery(event)
    const permanent = query.permanent === 'true'

    if (permanent) {
      return await hardDeleteProject(db, actor, projectId)
    }

    const project = await softDeleteProject(db, actor, projectId)
    return { project }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
