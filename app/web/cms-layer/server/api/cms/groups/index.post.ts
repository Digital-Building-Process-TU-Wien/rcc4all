import { createGroupSchema } from '../../../../shared/schemas/cms'
import { getCmsDb } from '../../../db'
import { createGroup } from '../../../services/groups'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const body = createGroupSchema.parse(await readBody(event))
    const group = await createGroup(db, actor, body)
    return { group }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
