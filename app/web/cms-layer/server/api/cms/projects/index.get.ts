import { getCmsDb } from '../../../db'
import { listProjects } from '../../../services/projects'
import { getCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const query = getQuery(event)
    const groupId = query.groupId !== undefined ? Number(query.groupId) : undefined
    const includeDeleted = query.includeDeleted === 'true'
    const docs = await listProjects(db, actor, {
      groupId: Number.isInteger(groupId) && groupId! > 0 ? groupId : undefined,
      includeDeleted,
    })
    return { docs }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
