import { cmsFileTypeSchema } from '../../../../../shared/schemas/cms'
import { getCmsDb } from '../../../../db'
import { listProjectFileEntries } from '../../../../services/files'
import { getCmsRequestUser } from '../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const projectId = parsePositiveIntParam(event, 'id')
    const query = getQuery(event)
    const type = typeof query.type === 'string' && query.type
      ? cmsFileTypeSchema.parse(query.type)
      : undefined

    const docs = await listProjectFileEntries(db, actor, projectId, { type })
    return { docs }
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
