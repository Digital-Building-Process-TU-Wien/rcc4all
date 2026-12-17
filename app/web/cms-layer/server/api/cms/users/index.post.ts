import { createUserSchema } from '../../../../shared/schemas/cms'
import { getCmsDb } from '../../../db'
import { createUser } from '../../../services/users'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const body = createUserSchema.parse(await readBody(event))
    const user = await createUser(db, actor, body)
    return { user }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
