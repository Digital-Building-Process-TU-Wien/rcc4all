import type { ReadStream } from 'node:fs'
import { randomBytes } from 'node:crypto'
import { createReadStream } from 'node:fs'
import { mkdir, readFile, stat, unlink, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'
import { resolveRelativeIn } from '../../../shared/utils/dev-paths'
import { sanitizeUploadFilename } from '../../../shared/utils/local-upload-ref'
import { getCmsUploadDir } from './config'

export interface CmsFileStorage {
  write: (relativePath: string, data: Uint8Array) => Promise<string>
  readBuffer: (relativePath: string) => Promise<Uint8Array>
  openReadStream: (relativePath: string) => Promise<ReadStream>
  resolveLocalPath: (relativePath: string) => Promise<string>
  remove: (relativePath: string) => Promise<void>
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

export function createLocalCmsFileStorage(rootDir?: string): CmsFileStorage {
  function resolveSafePath(relativePath: string): string {
    const baseDir = rootDir ?? getCmsUploadDir()
    const resolved = resolveRelativeIn(baseDir, relativePath)
    if (!resolved) {
      throw new Error(`Invalid CMS storage path: ${relativePath}`)
    }
    return resolved.absolute
  }

  return {
    async write(relativePath, data) {
      const absolute = resolveSafePath(relativePath)
      await mkdir(dirname(absolute), { recursive: true })
      await writeFile(absolute, data)
      return relativePath
    },

    async readBuffer(relativePath) {
      const absolute = resolveSafePath(relativePath)
      return await readFile(absolute)
    },

    async openReadStream(relativePath) {
      const absolute = resolveSafePath(relativePath)
      await stat(absolute)
      return createReadStream(absolute)
    },

    async resolveLocalPath(relativePath) {
      const absolute = resolveSafePath(relativePath)
      const info = await stat(absolute)
      if (!info.isFile()) {
        throw new Error(`CMS stored file not found: ${relativePath}`)
      }
      return absolute
    },

    async remove(relativePath) {
      const absolute = resolveSafePath(relativePath)
      await unlink(absolute).catch(() => {})
    },
  }
}

export const defaultCmsFileStorage = createLocalCmsFileStorage()
