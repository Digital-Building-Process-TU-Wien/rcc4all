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
import type { CmsFileStorage } from '../utils/storage'
import { createHash } from 'node:crypto'
import { and, desc, eq, inArray } from 'drizzle-orm'
import { sanitizeUploadFilename } from '../../../shared/utils/local-upload-ref'
import { fileEntries, fileRevisions, projects } from '../db/schema'
import { getAccessibleGroupIds } from '../utils/access'
import { CmsServiceError } from '../utils/errors'
import { buildRevisionStoragePath, defaultCmsFileStorage } from '../utils/storage'
import { canManageProject } from './projects'

export const MAX_CMS_UPLOAD_BYTES = 256 * 1024 * 1024

export function toFileRevisionDto(record: CmsFileRevisionRecord): CmsFileRevisionDto {
  return {
    id: record.id,
    fileEntryId: record.fileEntryId,
    revisionNumber: record.revisionNumber,
    filename: record.filename,
    mimeType: record.mimeType,
    filesize: record.filesize,
    sha256: record.sha256,
    meta: record.meta ?? null,
    createdAt: record.createdAt,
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
    id: record.id,
    projectId: record.projectId,
    entryKey: record.entryKey,
    type: record.type,
    meta: record.meta ?? null,
    latestRevisionId: record.latestRevisionId,
    latestRevision: latestRecord ? toFileRevisionDto(latestRecord) : null,
    revisions: sortedRevisions.map(toFileRevisionDto),
    createdAt: record.createdAt,
    updatedAt: record.updatedAt,
  }
}

async function assertProjectReadAccess(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
): Promise<CmsProjectRecord> {
  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const project = found[0]
  if (!project) {
    throw new CmsServiceError(404, 'Project not found')
  }

  const accessibleGroupIds = await getAccessibleGroupIds(db, actor)
  if (!accessibleGroupIds.includes(project.groupId)) {
    throw new CmsServiceError(403, 'You are not allowed to access this project')
  }

  if (project.deletedAt && !(await canManageProject(db, actor, project))) {
    throw new CmsServiceError(404, 'Project not found')
  }

  return project
}

async function assertProjectWriteAccess(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
): Promise<CmsProjectRecord> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const project = found[0]
  if (!project) {
    throw new CmsServiceError(404, 'Project not found')
  }

  if (!(await canManageProject(db, actor, project))) {
    throw new CmsServiceError(403, 'You are not allowed to modify files in this project')
  }

  return project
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
  storage: CmsFileStorage = defaultCmsFileStorage,
): Promise<{ entry: CmsFileEntryDto, revision: CmsFileRevisionDto }> {
  await assertProjectWriteAccess(db, actor, projectId)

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

  // 1. Find or create the FileEntry
  const existingEntries = await db
    .select()
    .from(fileEntries)
    .where(and(eq(fileEntries.projectId, projectId), eq(fileEntries.entryKey, entryKey)))
    .limit(1)

  let entry = existingEntries[0]
  if (!entry) {
    const [createdEntry] = await db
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
      .returning()
    entry = createdEntry!
  }
  else if (entry.type !== input.type) {
    throw new CmsServiceError(
      409,
      `Entry "${entryKey}" already exists with type "${entry.type}"`,
    )
  }

  // 2. Determine next immutable revisionNumber
  const existingRevs = await db
    .select()
    .from(fileRevisions)
    .where(eq(fileRevisions.fileEntryId, entry.id))
    .orderBy(desc(fileRevisions.revisionNumber))

  const nextRevisionNumber = (existingRevs[0]?.revisionNumber ?? 0) + 1
  const relativeStoragePath = buildRevisionStoragePath({
    projectId,
    fileEntryId: entry.id,
    revisionNumber: nextRevisionNumber,
    filename: safeFilename,
  })

  // 3. Persist file bytes to storage first
  await storage.write(relativeStoragePath, input.data)

  // 4. Insert immutable FileRevision & update FileEntry.latestRevisionId
  const [createdRevision] = await db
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

  const [updatedEntry] = await db
    .update(fileEntries)
    .set({
      latestRevisionId: createdRevision!.id,
      updatedAt: now,
    })
    .where(eq(fileEntries.id, entry.id))
    .returning()

  const allRevisions = [createdRevision!, ...existingRevs]
  return {
    entry: toFileEntryDto(updatedEntry!, allRevisions),
    revision: toFileRevisionDto(createdRevision!),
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
  storage: CmsFileStorage = defaultCmsFileStorage,
): Promise<{ absolutePath: string, revision: CmsFileRevisionRecord, entry: CmsFileEntryRecord }> {
  const { revision, entry } = await getAccessibleFileRevision(db, actor, revisionId)
  const absolutePath = await storage.resolveLocalPath(revision.storagePath)
  return { absolutePath, revision, entry }
}
