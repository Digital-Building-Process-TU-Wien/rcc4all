import type { WorkflowFileReference } from '../../../server/utils/workflow-workdir'
import type { CmsFileType } from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsUserRecord } from '../db/schema'
import { readdir, readFile } from 'node:fs/promises'
import { basename, extname, join } from 'node:path'
import { and, desc, eq, inArray } from 'drizzle-orm'
import { stageFileIntoWorkdir } from '../../../server/utils/workflow-workdir'
import { sanitizeUploadFilename } from '../../shared/utils/cms-refs'
import { fileEntries, fileRevisions, projects } from '../db/schema'
import { resolveAccessibleFileRevisionPath, uploadProjectFile } from '../services/files'
import { assertProjectReadAccess, canManageProject } from '../services/projects'
import { createWorkflowRun } from '../services/workflow-runs'
import { CmsServiceError } from './errors'
import { resolveCmsFilePath } from './storage'

export interface StageCmsFileOptions {
  workdir: string
  projectId: number | null
  explicitRevisionId?: number | null
  db: CmsDb
  actor: CmsUserRecord | null
  uploadDir?: string
}

export interface StagedCmsFileInfo {
  cmsRevisionId: number
  cmsProjectId: number
}

export async function stageCmsWorkflowFile(
  ref: WorkflowFileReference,
  options: StageCmsFileOptions,
): Promise<StagedCmsFileInfo | null> {
  const { workdir, projectId, explicitRevisionId, db, actor, uploadDir } = options

  if (projectId === null && !explicitRevisionId)
    return null

  // 1. Explicit revision pinned by editor metadata (still RBAC-checked).
  if (explicitRevisionId) {
    const { absolutePath, revision, entry } = await resolveAccessibleFileRevisionPath(
      db,
      actor,
      explicitRevisionId,
      uploadDir,
    )
    if (projectId !== null && entry.projectId !== projectId) {
      throw new CmsServiceError(
        400,
        `File revision #${revision.id} does not belong to project #${projectId}`,
      )
    }
    await stageFileIntoWorkdir(absolutePath, workdir, ref.path)
    return {
      cmsRevisionId: revision.id,
      cmsProjectId: entry.projectId,
    }
  }

  // 2. Resolve plain filename against the active CMS project's files.
  const { project } = await assertProjectReadAccess(db, actor, projectId!)

  const expectedType: CmsFileType = ref.kind === 'model' ? 'IFC' : 'IDS'
  const entries = await db
    .select()
    .from(fileEntries)
    .where(and(eq(fileEntries.projectId, project.id), eq(fileEntries.type, expectedType)))

  if (entries.length === 0)
    return null

  const entryIds = entries.map(entry => entry.id)
  const revisions = await db
    .select()
    .from(fileRevisions)
    .where(inArray(fileRevisions.fileEntryId, entryIds))
    .orderBy(desc(fileRevisions.revisionNumber))

  const revisionsByEntryId = new Map<number, typeof revisions>()
  for (const rev of revisions) {
    const list = revisionsByEntryId.get(rev.fileEntryId) ?? []
    list.push(rev)
    revisionsByEntryId.set(rev.fileEntryId, list)
  }

  const normalizedTarget = ref.path.trim()
  const matchingEntry = entries.find((entry) => {
    if (entry.entryKey === normalizedTarget || sanitizeUploadFilename(entry.entryKey) === normalizedTarget)
      return true
    const entryRevs = revisionsByEntryId.get(entry.id) ?? []
    return entryRevs.some(rev => rev.filename === normalizedTarget)
  })

  if (!matchingEntry)
    return null

  const entryRevs = revisionsByEntryId.get(matchingEntry.id) ?? []
  const chosenRevision = (ref.hash ? entryRevs.find(rev => rev.sha256 === ref.hash) : undefined)
    ?? entryRevs.find(rev => rev.id === matchingEntry.latestRevisionId)
    ?? entryRevs[0]

  if (!chosenRevision)
    return null

  const absolutePath = await resolveCmsFilePath(chosenRevision.storagePath, uploadDir)
  await stageFileIntoWorkdir(absolutePath, workdir, ref.path)
  return {
    cmsRevisionId: chosenRevision.id,
    cmsProjectId: project.id,
  }
}

async function filterProjectScopedRevisionIds(
  db: CmsDb,
  projectId: number,
  candidateIds: number[],
): Promise<number[]> {
  if (candidateIds.length === 0)
    return []

  const rows = await db
    .select({ revisionId: fileRevisions.id })
    .from(fileRevisions)
    .innerJoin(fileEntries, eq(fileRevisions.fileEntryId, fileEntries.id))
    .where(and(eq(fileEntries.projectId, projectId), inArray(fileRevisions.id, candidateIds)))

  return rows.map(row => row.revisionId)
}

function classifyOutputArtifact(filename: string): { type: CmsFileType, mimeType: string } {
  const ext = extname(filename).toLowerCase()
  if (ext === '.ifc')
    return { type: 'IFC', mimeType: 'application/octet-stream' }
  if (ext === '.csv')
    return { type: 'CSV', mimeType: 'text/csv' }
  if (ext === '.html' || ext === '.htm')
    return { type: 'Report', mimeType: 'text/html' }
  if (ext === '.json')
    return { type: 'Report', mimeType: 'application/json' }
  return { type: 'Report', mimeType: 'application/octet-stream' }
}

export interface RecordCmsWorkflowRunPayload {
  projectId: number
  stagedPaths: string[]
  stagedRevisionIds: number[]
  success: boolean
  exitCode: number | null
  workflowRevisionId?: number | null
  durationMs?: number | null
  workflowPath: string
  resultsPath: string
  outputDir: string
}

export async function recordCmsWorkflowRun(
  payload: RecordCmsWorkflowRunPayload,
  options: { db: CmsDb, actor: CmsUserRecord | null, uploadDir?: string },
): Promise<void> {
  const { db, actor, uploadDir } = options
  if (!actor)
    return

  const found = await db.select().from(projects).where(eq(projects.id, payload.projectId)).limit(1)
  const project = found[0]
  if (!project || project.deletedAt)
    return

  if (!(await canManageProject(db, actor, project)))
    return

  const uniqueCandidateIds = Array.from(new Set(payload.stagedRevisionIds))
  const inputRevisionIds = await filterProjectScopedRevisionIds(db, payload.projectId, uniqueCandidateIds)
  const outputRevisionIds: number[] = []

  try {
    const resultsBytes = await readFile(payload.resultsPath)
    if (resultsBytes.byteLength > 0) {
      const resultsFilename = basename(payload.resultsPath) || 'results.json'
      const uploaded = await uploadProjectFile(
        db,
        actor,
        payload.projectId,
        {
          entryKey: resultsFilename,
          type: 'Report',
          filename: resultsFilename,
          mimeType: 'application/json',
          data: resultsBytes,
          meta: {
            kind: 'workflow-run-results',
            exitCode: payload.exitCode,
            success: payload.success,
          },
        },
        uploadDir,
      )
      outputRevisionIds.push(uploaded.revision.id)
    }
  }
  catch {
    // Results file may be absent if runner failed to spawn; still record the run status.
  }

  // Persist any runner-generated artifacts (e.g. IDS HTML/JSON/BCF reports, generated IFCs)
  // from the ephemeral workdir so nothing vanishes when the workdir is cleaned up.
  const ignoredTopLevel = new Set<string>([
    basename(payload.workflowPath),
    basename(payload.resultsPath),
    ...payload.stagedPaths.filter(item => !item.includes('/')),
  ])
  try {
    const entries = await readdir(payload.outputDir, { withFileTypes: true })
    for (const entry of entries) {
      if (!entry.isFile() || ignoredTopLevel.has(entry.name))
        continue
      const data = await readFile(join(payload.outputDir, entry.name))
      if (data.byteLength === 0)
        continue
      const { type, mimeType } = classifyOutputArtifact(entry.name)
      const uploaded = await uploadProjectFile(
        db,
        actor,
        payload.projectId,
        {
          entryKey: entry.name,
          type,
          filename: entry.name,
          mimeType,
          data,
          meta: {
            kind: 'workflow-run-artifact',
            exitCode: payload.exitCode,
            success: payload.success,
          },
        },
        uploadDir,
      )
      outputRevisionIds.push(uploaded.revision.id)
    }
  }
  catch {
    // Non-fatal if outputDir cannot be scanned.
  }

  await createWorkflowRun(db, actor, payload.projectId, {
    name: basename(payload.workflowPath) || `Workflow run ${new Date().toISOString()}`,
    timestamp: new Date().toISOString(),
    status: payload.success ? 'completed' : 'failed',
    exitCode: payload.exitCode,
    workflowRevisionId: payload.workflowRevisionId ?? null,
    durationMs: payload.durationMs ?? null,
    inputRevisionIds,
    outputRevisionIds,
  })
}
