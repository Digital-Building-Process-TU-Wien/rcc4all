import { reassignGroupChildrenSchema } from '../../../../../shared/schemas/cms'
import { getCmsDb } from '../../../../db'
import { reassignGroupChildren } from '../../../../services/groups'
import { requireCmsRequestUser } from '../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const groupId = parsePositiveIntParam(event, 'id')
    const body = reassignGroupChildrenSchema.parse(await readBody(event))
    return await reassignGroupChildren(db, actor, groupId, body)
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
