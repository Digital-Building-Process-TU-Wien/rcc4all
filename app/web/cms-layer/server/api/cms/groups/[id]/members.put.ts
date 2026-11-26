import { setGroupMembersSchema } from '../../../../../shared/schemas/cms'
import { getCmsDb } from '../../../../db'
import { setGroupMembers } from '../../../../services/groups'
import { requireCmsRequestUser } from '../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const groupId = parsePositiveIntParam(event, 'id')
    const body = setGroupMembersSchema.parse(await readBody(event))
    const group = await setGroupMembers(db, actor, groupId, body)
    return { group }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
