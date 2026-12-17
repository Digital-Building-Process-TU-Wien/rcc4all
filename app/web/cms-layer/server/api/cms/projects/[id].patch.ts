import { updateProjectSchema } from '../../../../shared/schemas/cms'
import { getCmsDb } from '../../../db'
import { updateProject } from '../../../services/projects'
import { requireCmsRequestUser } from '../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const projectId = parsePositiveIntParam(event, 'id')
    const body = updateProjectSchema.parse(await readBody(event))
    const project = await updateProject(db, actor, projectId, body)
    return { project }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
