import { cmsFileTypeSchema, uploadWorkflowJsonSchema } from '../../../../../shared/schemas/cms'
import { getCmsDb } from '../../../../db'
import { MAX_CMS_UPLOAD_BYTES, uploadProjectFile } from '../../../../services/files'
import { requireCmsRequestUser } from '../../../../utils/auth'
import { CmsServiceError, handleCmsRouteError, parsePositiveIntParam } from '../../../../utils/errors'

const MULTIPART_OVERHEAD_BYTES = 1024 * 1024

function ensureJsonFilename(name: string): string {
  return name.toLowerCase().endsWith('.json') ? name : `${name}.json`
}

export default defineEventHandler(async (event) => {
  try {
    const db = await getCmsDb()
    const actor = await requireCmsRequestUser(event, db)
    const projectId = parsePositiveIntParam(event, 'id')
    const contentType = (getHeader(event, 'content-type') ?? '').toLowerCase()

    if (contentType.includes('multipart/form-data')) {
      const contentLength = Number(getHeader(event, 'content-length') ?? 0)
      if (Number.isFinite(contentLength) && contentLength > MAX_CMS_UPLOAD_BYTES + MULTIPART_OVERHEAD_BYTES) {
        throw new CmsServiceError(413, 'Uploaded file exceeds maximum allowed size')
      }

      const parts = await readMultipartFormData(event)
      if (!parts || parts.length === 0) {
        throw new CmsServiceError(400, 'Multipart form data with a file is required')
      }

      const filePart = parts.find(part => part.name === 'file')
      const typePart = parts.find(part => part.name === 'type')
      const entryKeyPart = parts.find(part => part.name === 'entryKey')
      const metaPart = parts.find(part => part.name === 'meta')

      if (!filePart?.filename || !filePart.data) {
        throw new CmsServiceError(400, 'An uploaded file is required')
      }

      const fileType = cmsFileTypeSchema.parse(typePart?.data?.toString('utf-8').trim())
      const entryKey = entryKeyPart?.data?.toString('utf-8').trim() || undefined

      let meta: Record<string, unknown> | null = null
      if (metaPart?.data?.byteLength) {
        let parsedMeta: unknown
        try {
          parsedMeta = JSON.parse(metaPart.data.toString('utf-8'))
        }
        catch {
          throw new CmsServiceError(400, 'Invalid JSON in upload metadata')
        }
        if (parsedMeta && typeof parsedMeta === 'object' && !Array.isArray(parsedMeta)) {
          meta = parsedMeta as Record<string, unknown>
        }
      }

      return await uploadProjectFile(db, actor, projectId, {
        entryKey,
        type: fileType,
        filename: filePart.filename,
        mimeType: filePart.type || 'application/octet-stream',
        data: filePart.data,
        meta,
      })
    }

    const body = uploadWorkflowJsonSchema.parse(await readBody(event))
    const filename = ensureJsonFilename(body.filename || body.entryKey)
    const serialized = new TextEncoder().encode(`${JSON.stringify(body.workflow, null, 2)}\n`)

    return await uploadProjectFile(db, actor, projectId, {
      entryKey: ensureJsonFilename(body.entryKey),
      type: body.type,
      filename,
      mimeType: 'application/json',
      data: serialized,
      meta: body.meta ?? null,
    })
  }
  catch (error) {
    handleCmsRouteError(error)
  }
})
