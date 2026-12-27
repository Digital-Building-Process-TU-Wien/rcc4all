import type {
  CmsFileEntryDto,
  CmsFileRevisionDto,
  CmsFileType,
} from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type {
  CmsFileEntryRecord,
  CmsFileRevisionRecord,
  CmsProjectRecord,
  CmsUserRecord,
} from '../db/schema'
import { createHash, randomBytes } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { and, desc, eq, inArray } from 'drizzle-orm'
import { sanitizeUploadFilename } from '../../shared/utils/cms-refs'
import { fileEntries, fileRevisions, projects } from '../db/schema'
import { getAccessibleGroupIds } from '../utils/access'
import { CmsServiceError } from '../utils/errors'
import {
  buildRevisionStoragePath,
  removeCmsFile,
  resolveCmsFilePath,
  writeCmsFile,
} from '../utils/storage'
import {
  assertProjectReadAccess,
  assertProjectWriteAccess,
  canManageProject,
} from './projects'

export const MAX_CMS_UPLOAD_BYTES = 256 * 1024 * 1024

const uploadTxQueueByDb = new WeakMap<CmsDb, Promise<void>>()

async function withDbWriteLock<T>(db: CmsDb, fn: () => Promise<T>): Promise<T> {
  const previous = uploadTxQueueByDb.get(db) ?? Promise.resolve()
  let release!: () => void
  const next = new Promise<void>((resolve) => {
    release = resolve
  })
  const tail = previous.then(() => next)
  uploadTxQueueByDb.set(db, tail)

  await previous
  try {
    return await fn()
  }
  finally {
    release()
  }
}

export function toFileRevisionDto(record: CmsFileRevisionRecord): CmsFileRevisionDto {
  const { storagePath: _storagePath, ...dto } = record
  return {
    ...dto,
    meta: record.meta ?? null,
  }
}

export function toFileEntryDto(
  record: CmsFileEntryRecord,
  revisions: CmsFileRevisionRecord[] = [],
): CmsFileEntryDto {
  const sortedRevisions = [...revisions].sort((a, b) => b.revisionNumber - a.revisionNumber)
  const latestRecord = sortedRevisions.find(rev => rev.id === record.latestRevisionId)
    ?? sortedRevisions[0]
    ?? null

  return {
    ...record,
    meta: record.meta ?? null,
    latestRevision: latestRecord ? toFileRevisionDto(latestRecord) : null,
    revisions: sortedRevisions.map(toFileRevisionDto),
  }
}

export async function listProjectFileEntries(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  options: { type?: CmsFileType } = {},
): Promise<CmsFileEntryDto[]> {
  await assertProjectReadAccess(db, actor, projectId)

  const conditions = [eq(fileEntries.projectId, projectId)]
  if (options.type) {
    conditions.push(eq(fileEntries.type, options.type))
  }

  const entries = await db
    .select()
    .from(fileEntries)
    .where(and(...conditions))
    .orderBy(desc(fileEntries.updatedAt), desc(fileEntries.id))

  if (entries.length === 0)
    return []

  const entryIds = entries.map(entry => entry.id)
  const allRevisions = await db
    .select()
    .from(fileRevisions)
    .where(inArray(fileRevisions.fileEntryId, entryIds))
    .orderBy(desc(fileRevisions.revisionNumber))

  const revisionsByEntryId = new Map<number, CmsFileRevisionRecord[]>()
  for (const rev of allRevisions) {
    const list = revisionsByEntryId.get(rev.fileEntryId) ?? []
    list.push(rev)
    revisionsByEntryId.set(rev.fileEntryId, list)
  }

  return entries.map(entry => toFileEntryDto(entry, revisionsByEntryId.get(entry.id) ?? []))
}

export interface UploadProjectFileInput {
  entryKey?: string
  type: CmsFileType
  filename: string
  mimeType: string
  data: Uint8Array
  meta?: Record<string, unknown> | null
}

export async function uploadProjectFile(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  input: UploadProjectFileInput,
  uploadDir?: string,
): Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }> {
  await assertProjectWriteAccess(
    db,
    actor,
    projectId,
    'You are not allowed to modify files in this project',
  )

  if (input.data.byteLength === 0) {
    throw new CmsServiceError(400, 'File cannot be empty')
  }
  if (input.data.byteLength > MAX_CMS_UPLOAD_BYTES) {
    throw new CmsServiceError(413, 'File exceeds maximum allowed size')
  }

  const safeFilename = sanitizeUploadFilename(input.filename)
  if (!safeFilename) {
    throw new CmsServiceError(400, 'Invalid filename')
  }

  const entryKey = (input.entryKey?.trim() || safeFilename).slice(0, 200)
  const sha256 = createHash('sha256').update(input.data).digest('hex')
  const now = new Date().toISOString()

  // 1. Find or create the FileEntry atomically so we have an entry ID for storage paths.
  const { entry, estimatedRevNumber } = await withDbWriteLock(db, () => db.transaction(async (tx) => {
    const existingEntries = await tx
      .select()
      .from(fileEntries)
      .where(and(eq(fileEntries.projectId, projectId), eq(fileEntries.entryKey, entryKey)))
      .limit(1)

    let resolvedEntry = existingEntries[0]
    if (resolvedEntry) {
      if (resolvedEntry.type !== input.type) {
        throw new CmsServiceError(
          409,
          `Entry "${entryKey}" already exists with type "${resolvedEntry.type}"`,
        )
      }
    }
    else {
      await tx
        .insert(fileEntries)
        .values({
          projectId,
          entryKey,
          type: input.type,
          meta: input.meta ?? null,
          latestRevisionId: null,
          createdAt: now,
          updatedAt: now,
        })
        .onConflictDoNothing()

      const [createdOrExisting] = await tx
        .select()
        .from(fileEntries)
        .where(and(eq(fileEntries.projectId, projectId), eq(fileEntries.entryKey, entryKey)))
        .limit(1)

      if (createdOrExisting!.type !== input.type) {
        throw new CmsServiceError(
          409,
          `Entry "${entryKey}" already exists with type "${createdOrExisting!.type}"`,
        )
      }
      resolvedEntry = createdOrExisting!
    }

    const latestRev = await tx
      .select({ revisionNumber: fileRevisions.revisionNumber })
      .from(fileRevisions)
      .where(eq(fileRevisions.fileEntryId, resolvedEntry.id))
      .orderBy(desc(fileRevisions.revisionNumber))
      .limit(1)

    return {
      entry: resolvedEntry,
      estimatedRevNumber: (latestRev[0]?.revisionNumber ?? 0) + 1,
    }
  }))

  // 2. Persist bytes under a unique path first (cannot collide with concurrent revisions).
  const uniqueToken = randomBytes(6).toString('hex')
  const relativeStoragePath = buildRevisionStoragePath({
    projectId,
    fileEntryId: entry.id,
    revisionNumber: estimatedRevNumber,
    filename: safeFilename,
    uniqueToken,
  })

  await writeCmsFile(relativeStoragePath, input.data, uploadDir)

  // 3. Allocate the next revisionNumber & insert atomically inside a serialized transaction.
  try {
    const { createdRevision, updatedEntry, allRevisions } = await withDbWriteLock(db, () => db.transaction(async (tx) => {
      const existingRevs = await tx
        .select()
        .from(fileRevisions)
        .where(eq(fileRevisions.fileEntryId, entry.id))
        .orderBy(desc(fileRevisions.revisionNumber))

      const nextRevisionNumber = (existingRevs[0]?.revisionNumber ?? 0) + 1
      const [created] = await tx
        .insert(fileRevisions)
        .values({
          fileEntryId: entry.id,
          revisionNumber: nextRevisionNumber,
          filename: safeFilename,
          storagePath: relativeStoragePath,
          mimeType: input.mimeType || 'application/octet-stream',
          filesize: input.data.byteLength,
          sha256,
          meta: input.meta ?? null,
          createdAt: now,
        })
        .returning()

      const [updated] = await tx
        .update(fileEntries)
        .set({
          latestRevisionId: created!.id,
          updatedAt: now,
        })
        .where(eq(fileEntries.id, entry.id))
        .returning()

      return {
        createdRevision: created!,
        updatedEntry: updated!,
        allRevisions: [created!, ...existingRevs],
      }
    }))

    return {
      entry: toFileEntryDto(updatedEntry, allRevisions),
      revision: toFileRevisionDto(createdRevision),
    }
  }
  catch (error) {
    await removeCmsFile(relativeStoragePath, uploadDir)
    throw error
  }
}

export interface AccessibleFileRevision {
  revision: CmsFileRevisionRecord
  entry: CmsFileEntryRecord
  project: CmsProjectRecord
}

export async function getAccessibleFileRevision(
  db: CmsDb,
  actor: CmsUserRecord | null,
  revisionId: number,
): Promise<AccessibleFileRevision> {
  const rows = await db
    .select({
      revision: fileRevisions,
      entry: fileEntries,
      project: projects,
    })
    .from(fileRevisions)
    .innerJoin(fileEntries, eq(fileRevisions.fileEntryId, fileEntries.id))
    .innerJoin(projects, eq(fileEntries.projectId, projects.id))
    .where(eq(fileRevisions.id, revisionId))
    .limit(1)

  const match = rows[0]
  if (!match) {
    throw new CmsServiceError(404, 'File revision not found')
  }

  const accessibleGroupIds = await getAccessibleGroupIds(db, actor)
  if (!accessibleGroupIds.includes(match.project.groupId)) {
    throw new CmsServiceError(403, 'You are not allowed to access this file revision')
  }

  if (match.project.deletedAt && !(await canManageProject(db, actor, match.project))) {
    throw new CmsServiceError(404, 'File revision not found')
  }

  return match
}

export async function resolveAccessibleFileRevisionPath(
  db: CmsDb,
  actor: CmsUserRecord | null,
  revisionId: number,
  uploadDir?: string,
): Promise<{ absolutePath: string, revision: CmsFileRevisionRecord, entry: CmsFileEntryRecord }> {
  const { revision, entry } = await getAccessibleFileRevision(db, actor, revisionId)
  const absolutePath = await resolveCmsFilePath(revision.storagePath, uploadDir)
  return { absolutePath, revision, entry }
}

const MAX_PREVIEW_BYTES = 2 * 1024 * 1024
const TEXT_MIME_HINTS = ['json', 'text/', 'xml', 'csv', 'yaml', 'javascript']
const TEXT_EXTENSIONS = ['.json', '.jsonl', '.csv', '.txt', '.md', '.xml', '.ids', '.log']

function isPreviewableText(revision: CmsFileRevisionRecord): boolean {
  const mime = revision.mimeType.toLowerCase()
  if (TEXT_MIME_HINTS.some(hint => mime.includes(hint)))
    return true
  const filename = revision.filename.toLowerCase()
  return TEXT_EXTENSIONS.some(ext => filename.endsWith(ext))
}

function isPreviewableImage(revision: CmsFileRevisionRecord): boolean {
  const mime = revision.mimeType.toLowerCase()
  if (mime === 'image/png' || mime === 'image/jpeg' || mime === 'image/webp' || mime === 'image/gif')
    return true
  const filename = revision.filename.toLowerCase()
  return ['.png', '.jpg', '.jpeg', '.webp', '.gif'].some(ext => filename.endsWith(ext))
}

/**
 * Returns a browser-safe inline preview for text, JSON, CSV, and raster images.
 * Binary formats (IFC, BCF, ...) return `unsupported` and stay download-only.
 */
export async function getFileRevisionPreview(
  db: CmsDb,
  actor: CmsUserRecord | null,
  revisionId: number,
  uploadDir?: string,
): Promise<{
  revision: CmsFileRevisionDto
  kind: 'text' | 'image' | 'unsupported' | 'too-large'
  content?: string
  dataUrl?: string
  mimeType: string
  filesize: number
}> {
  const { revision } = await getAccessibleFileRevision(db, actor, revisionId)
  const dto = toFileRevisionDto(revision)
  const base = { revision: dto, mimeType: revision.mimeType, filesize: revision.filesize }

  if (revision.filesize > MAX_PREVIEW_BYTES)
    return { ...base, kind: 'too-large' }

  const absolutePath = await resolveCmsFilePath(revision.storagePath, uploadDir)
  const bytes = await readFile(absolutePath)

  if (isPreviewableText(revision)) {
    let content = new TextDecoder('utf-8', { fatal: false }).decode(bytes)
    if (content.charCodeAt(0) === 0xFEFF)
      content = content.slice(1)
    return { ...base, kind: 'text', content }
  }

  if (isPreviewableImage(revision)) {
    const mime = revision.mimeType.toLowerCase().startsWith('image/')
      ? revision.mimeType
      : 'image/png'
    return { ...base, kind: 'image', dataUrl: `data:${mime};base64,${bytes.toString('base64')}` }
  }

  return { ...base, kind: 'unsupported' }
}

function ensureWorkflowEntryKey(entryKey: string): string {
  const trimmed = entryKey.trim()
  return trimmed.toLowerCase().endsWith('.json') ? trimmed : `${trimmed}.json`
}

export async function copyWorkflowRevisionToProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  sourceRevisionId: number,
  targetProjectId: number,
  options: { entryKey?: string } = {},
  uploadDir?: string,
): Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto, projectId: number }> {
  const { revision, entry } = await getAccessibleFileRevision(db, actor, sourceRevisionId)
  if (entry.type !== 'Workflow JSON')
    throw new CmsServiceError(400, 'Only workflow files can be copied')

  const absolutePath = await resolveCmsFilePath(revision.storagePath, uploadDir)
  const data = await readFile(absolutePath)
  const entryKey = ensureWorkflowEntryKey(options.entryKey?.trim() || entry.entryKey)
  const filename = ensureWorkflowEntryKey(options.entryKey?.trim() || revision.filename)

  const uploaded = await uploadProjectFile(
    db,
    actor,
    targetProjectId,
    {
      entryKey,
      type: 'Workflow JSON',
      filename,
      mimeType: 'application/json',
      data,
    },
    uploadDir,
  )
  return { ...uploaded, projectId: targetProjectId }
}

export async function addTemplateToProject(
  db: CmsDb,
  actor: CmsUserRecord | null,
  templateId: number,
  projectId: number,
  options: { entryKey?: string } = {},
  uploadDir?: string,
): Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }> {
  // Imported lazily to avoid a circular module dependency at module init time.
  const { getOwnedTemplate } = await import('./templates')
  const template = await getOwnedTemplate(db, actor, templateId)
  const entryKey = ensureWorkflowEntryKey(
    options.entryKey?.trim() || template.name.trim() || 'workflow',
  )
  const data = new TextEncoder().encode(`${JSON.stringify(template.workflow, null, 2)}\n`)

  return await uploadProjectFile(
    db,
    actor,
    projectId,
    {
      entryKey,
      type: 'Workflow JSON',
      filename: entryKey,
      mimeType: 'application/json',
      data,
    },
    uploadDir,
  )
}
