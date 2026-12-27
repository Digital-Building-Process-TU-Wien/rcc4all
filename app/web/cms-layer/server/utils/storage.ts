import type { ReadStream } from 'node:fs'
import { randomBytes } from 'node:crypto'
import { createReadStream } from 'node:fs'
import { mkdir, rm, stat, unlink, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'
import { resolveRelativeIn } from '../../../shared/utils/dev-paths'
import { sanitizeUploadFilename } from '../../shared/utils/cms-refs'
import { getCmsUploadDir } from './config'

function resolveSafePath(relativePath: string, uploadDir = getCmsUploadDir()): string {
  const resolved = resolveRelativeIn(uploadDir, relativePath)
  if (!resolved) {
    throw new Error(`Invalid CMS storage path: ${relativePath}`)
  }
  return resolved.absolute
}

export function buildRevisionStoragePath(options: {
  projectId: number
  fileEntryId: number
  revisionNumber: number
  filename: string
  uniqueToken?: string
}): string {
  const safeName = sanitizeUploadFilename(options.filename) || 'file.bin'
  const token = options.uniqueToken ?? randomBytes(6).toString('hex')
  return `projects/${options.projectId}/${options.fileEntryId}/r${options.revisionNumber}-${token}-${safeName}`
}

export async function writeCmsFile(
  relativePath: string,
  data: Uint8Array,
  uploadDir?: string,
): Promise<string> {
  const absolute = resolveSafePath(relativePath, uploadDir)
  await mkdir(dirname(absolute), { recursive: true })
  await writeFile(absolute, data)
  return relativePath
}

export async function openCmsFileReadStream(
  relativePath: string,
  uploadDir?: string,
): Promise<ReadStream> {
  const absolute = resolveSafePath(relativePath, uploadDir)
  await stat(absolute)
  return createReadStream(absolute)
}

export async function resolveCmsFilePath(
  relativePath: string,
  uploadDir?: string,
): Promise<string> {
  const absolute = resolveSafePath(relativePath, uploadDir)
  const info = await stat(absolute)
  if (!info.isFile()) {
    throw new Error(`CMS stored file not found: ${relativePath}`)
  }
  return absolute
}

export async function removeCmsFile(relativePath: string, uploadDir?: string): Promise<void> {
  const absolute = resolveSafePath(relativePath, uploadDir)
  await unlink(absolute).catch(() => {})
}

export async function removeCmsProjectDir(projectId: number, uploadDir?: string): Promise<void> {
  const absolute = resolveSafePath(`projects/${projectId}`, uploadDir)
  await rm(absolute, { recursive: true, force: true }).catch(() => {})
}
