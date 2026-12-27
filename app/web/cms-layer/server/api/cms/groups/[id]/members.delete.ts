import { groupMemberMutationSchema } from '../../../../../shared/schemas/cms'
import { getCmsDb } from '../../../../db'
import { removeGroupMember } from '../../../../services/groups'
import { requireCmsRequestUser } from '../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const groupId = parsePositiveIntParam(event, 'id')
    const body = groupMemberMutationSchema.parse(await readBody(event))
    const group = await removeGroupMember(db, actor, groupId, body.userId, body.role)
    return { group }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
