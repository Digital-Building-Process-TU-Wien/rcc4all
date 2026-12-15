import type { EditorFileKind } from '#shared/contracts/editor-sources'
import { sanitizeUploadFilename } from '#shared/utils/local-upload-ref'
import { isAllowedExtensionForKind, MAX_LOCAL_UPLOAD_BYTES, saveLocalUpload } from '../utils/local-uploads'

// Allow small multipart boundary overhead above MAX_LOCAL_UPLOAD_BYTES for Content-Length pre-check.
const MAX_MULTIPART_CONTENT_LENGTH = MAX_LOCAL_UPLOAD_BYTES + 1024 * 1024

function parseKind(value: string | undefined): EditorFileKind | null {
  if (value === 'ifc' || value === 'ids')
    return value
  return null
}

/**
 * Ephemeral browser-file upload endpoint. Always available (dev & prod,
 * regardless of CMS or `.dev-files` settings) so users can always run
 * workflows against local `.ifc` / `.ids` files from their own computer.
 */
export default defineEventHandler(async (event) => {
  const rawContentLength = getHeader(event, 'content-length')
  if (rawContentLength) {
    const contentLength = Number(rawContentLength)
    if (Number.isFinite(contentLength) && contentLength > MAX_MULTIPART_CONTENT_LENGTH) {
      throw createError({
        statusCode: 413,
        statusMessage: 'Uploaded file exceeds maximum allowed size',
      })
    }
  }

  const parts = await readMultipartFormData(event)
  if (!parts || parts.length === 0) {
    throw createError({
      statusCode: 400,
      statusMessage: 'Multipart form data with a file is required',
    })
  }

  const kindPart = parts.find(part => part.name === 'kind')
  const filePart = parts.find(part => part.name === 'file')

  const kind = parseKind(kindPart?.data?.toString('utf-8').trim())
  if (!kind) {
    throw createError({
      statusCode: 400,
      statusMessage: 'File kind must be "ifc" or "ids"',
    })
  }

  if (!filePart || !filePart.filename || !filePart.data) {
    throw createError({
      statusCode: 400,
      statusMessage: 'An uploaded file is required',
    })
  }

  const safeName = sanitizeUploadFilename(filePart.filename)
  if (!safeName || !isAllowedExtensionForKind(kind, safeName)) {
    throw createError({
      statusCode: 400,
      statusMessage: `Expected a valid .${kind} file`,
    })
  }

  if (filePart.data.byteLength === 0) {
    throw createError({
      statusCode: 400,
      statusMessage: 'Uploaded file cannot be empty',
    })
  }

  if (filePart.data.byteLength > MAX_LOCAL_UPLOAD_BYTES) {
    throw createError({
      statusCode: 413,
      statusMessage: 'Uploaded file exceeds maximum allowed size',
    })
  }

  const runtimeConfig = useRuntimeConfig()
  const saved = await saveLocalUpload({
    kind,
    filename: safeName,
    data: filePart.data,
    rootDir: typeof runtimeConfig.localUploadDir === 'string' && runtimeConfig.localUploadDir
      ? runtimeConfig.localUploadDir
      : undefined,
  })

  return {
    token: saved.token,
    filename: saved.filename,
    label: saved.label,
    hash: saved.hash,
    size: saved.size,
  }
})
