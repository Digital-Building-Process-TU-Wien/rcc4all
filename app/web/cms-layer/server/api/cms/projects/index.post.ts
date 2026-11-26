import { createProjectSchema } from '../../../../shared/schemas/cms'
import { getCmsDb } from '../../../db'
import { createProject } from '../../../services/projects'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const body = createProjectSchema.parse(await readBody(event))
    const project = await createProject(db, actor, body)
    return { project }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
