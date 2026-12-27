import { updateGroupSchema } from '../../../../shared/schemas/cms'
import { getCmsDb } from '../../../db'
import { updateGroup } from '../../../services/groups'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const groupId = parsePositiveIntParam(event, 'id')
    const body = updateGroupSchema.parse(await readBody(event))
    const group = await updateGroup(db, actor, groupId, body)
    return { group }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
