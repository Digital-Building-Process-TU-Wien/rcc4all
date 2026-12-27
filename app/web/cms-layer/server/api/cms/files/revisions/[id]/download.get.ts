import { getCmsDb } from '../../../../../db'
import { getAccessibleFileRevision } from '../../../../../services/files'
import { getCmsRequestUser } from '../../../../../utils/auth'
import { CmsServiceError, handleCmsRouteError, parsePositiveIntParam } from '../../../../../utils/errors'
import { openCmsFileReadStream } from '../../../../../utils/storage'

const DOUBLE_QUOTE_RE = /"/g

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await getCmsRequestUser(event, db)
    const revisionId = parsePositiveIntParam(event, 'id')
    const { revision } = await getAccessibleFileRevision(db, actor, revisionId)

    let stream
    try {
      stream = await openCmsFileReadStream(revision.storagePath)
    }
    catch (cause: unknown) {
      if (cause && typeof cause === 'object' && 'code' in cause && cause.code === 'ENOENT') {
        throw new CmsServiceError(404, 'File content not found on storage')
      }
      throw cause
    }

    setHeader(event, 'Content-Type', revision.mimeType || 'application/octet-stream')
    setHeader(event, 'Content-Length', revision.filesize)
    setHeader(event, 'X-Content-Type-Options', 'nosniff')
    setHeader(event, 'Content-Security-Policy', 'default-src \'none\'; sandbox')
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
