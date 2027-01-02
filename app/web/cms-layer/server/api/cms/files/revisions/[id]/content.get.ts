import { getCmsDb } from '../../../../../db'
import { getFileRevisionPreview } from '../../../../../services/files'
import { getCmsRequestUser } from '../../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../../utils/errors'

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const revisionId = parsePositiveIntParam(event, 'id')
    return await getFileRevisionPreview(db, actor, revisionId)
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
