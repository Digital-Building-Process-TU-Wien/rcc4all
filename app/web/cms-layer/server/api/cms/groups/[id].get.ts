import { getCmsDb } from '../../../db'
import { getGroupById } from '../../../services/groups'
import { getCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const groupId = parsePositiveIntParam(event, 'id')
    const group = await getGroupById(db, actor, groupId)
    return { group }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
