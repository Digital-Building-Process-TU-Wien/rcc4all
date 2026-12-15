import type { EditorFileKind } from '../../shared/contracts/editor-sources'
import { createHash, randomBytes } from 'node:crypto'
import { mkdir, stat, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import process from 'node:process'
import { resolveRelativeIn } from '../../shared/utils/dev-paths'
import {
  isValidLocalUploadToken,
  sanitizeUploadFilename,
} from '../../shared/utils/local-upload-ref'

export const MAX_LOCAL_UPLOAD_BYTES = 256 * 1024 * 1024

export interface SavedLocalUpload {
  token: string
  filename: string
  label: string
  hash: string
  size: number
  absolutePath: string
}

export function getLocalUploadRoot(overrideDir?: string): string {
  const configured = overrideDir?.trim() || process.env.NUXT_LOCAL_UPLOAD_DIR?.trim()
  if (configured)
    return resolve(configured)
  return resolve(join(tmpdir(), 'rcc4all-local-uploads'))
}

export function isAllowedExtensionForKind(kind: EditorFileKind, filename: string): boolean {
  const expected = kind === 'ifc' ? '.ifc' : '.ids'
  return filename.toLowerCase().endsWith(expected)
}

export async function saveLocalUpload(options: {
  kind: EditorFileKind
  filename: string
  data: Uint8Array
  rootDir?: string
}): Promise<SavedLocalUpload> {
  const safeName = sanitizeUploadFilename(options.filename)
  if (!safeName || !isAllowedExtensionForKind(options.kind, safeName)) {
    throw new Error(`Invalid ${options.kind.toUpperCase()} filename`)
  }
  if (options.data.byteLength === 0) {
    throw new Error('Uploaded file is empty')
  }
  if (options.data.byteLength > MAX_LOCAL_UPLOAD_BYTES) {
    throw new Error('Uploaded file exceeds maximum allowed size')
  }

  const root = getLocalUploadRoot(options.rootDir)
  const token = randomBytes(12).toString('hex')
  const relativePath = `${token}/${safeName}`
  const resolved = resolveRelativeIn(root, relativePath)
  if (!resolved) {
    throw new Error('Invalid upload target path')
  }

  const hash = createHash('sha256').update(options.data).digest('hex')
  await mkdir(dirname(resolved.absolute), { recursive: true })
  await writeFile(resolved.absolute, options.data)

  return {
    token,
    filename: safeName,
    label: safeName,
    hash,
    size: options.data.byteLength,
    absolutePath: resolved.absolute,
  }
}

export async function resolveLocalUploadByToken(
  token: string,
  filename: string,
  rootDir?: string,
): Promise<string | null> {
  if (!isValidLocalUploadToken(token))
    return null

  const safeName = sanitizeUploadFilename(filename)
  if (!safeName || safeName !== filename)
    return null

  const root = getLocalUploadRoot(rootDir)
  const resolved = resolveRelativeIn(root, `${token.trim()}/${safeName}`)
  if (!resolved)
    return null

  try {
    const info = await stat(resolved.absolute)
    return info.isFile() ? resolved.absolute : null
  }
  catch {
    return null
  }
}
