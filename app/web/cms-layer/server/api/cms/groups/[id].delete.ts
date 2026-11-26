import { getCmsDb } from '../../../db'
import { deleteGroup } from '../../../services/groups'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const groupId = parsePositiveIntParam(event, 'id')
    return await deleteGroup(db, actor, groupId)
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
