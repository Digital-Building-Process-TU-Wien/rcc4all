import { updateAccountSchema } from '../../../shared/schemas/cms'
import { getCmsDb } from '../../db'
import { updateOwnAccount } from '../../services/users'
import { requireCmsRequestUser } from '../../utils/auth'
import { handleCmsRouteError } from '../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const body = updateAccountSchema.parse(await readBody(event))
    const user = await updateOwnAccount(db, actor, body)
    return { user }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
