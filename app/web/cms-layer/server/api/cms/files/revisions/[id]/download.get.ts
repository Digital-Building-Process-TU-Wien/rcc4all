import { getCmsDb } from '../../../../../db'
import { getAccessibleFileRevision } from '../../../../../services/files'
import { getCmsRequestUser } from '../../../../../utils/auth'
import { handleCmsRouteError, parsePositiveIntParam } from '../../../../../utils/errors'
import { defaultCmsFileStorage } from '../../../../../utils/storage'

const DOUBLE_QUOTE_RE = /"/g

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const revisionId = parsePositiveIntParam(event, 'id')
    const { revision } = await getAccessibleFileRevision(db, actor, revisionId)

    const stream = await defaultCmsFileStorage.openReadStream(revision.storagePath)
    setHeader(event, 'Content-Type', revision.mimeType || 'application/octet-stream')
    setHeader(event, 'Content-Length', revision.filesize)
    setHeader(
      event,
      'Content-Disposition',
      `attachment; filename="${revision.filename.replace(DOUBLE_QUOTE_RE, '')}"`,
    )

    return sendStream(event, stream)
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
