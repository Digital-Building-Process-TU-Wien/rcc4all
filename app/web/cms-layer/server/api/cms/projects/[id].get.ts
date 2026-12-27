import { getCmsDb } from '../../../db'
import { getProjectById } from '../../../services/projects'
import { getCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const projectId = parsePositiveIntParam(event, 'id')
    const query = getQuery(event)
    const includeDeleted = query.includeDeleted === 'true'
    const project = await getProjectById(db, actor, projectId, { includeDeleted })
    return { project }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
