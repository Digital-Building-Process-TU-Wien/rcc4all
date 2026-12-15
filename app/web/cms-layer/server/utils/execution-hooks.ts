import type { H3Event } from 'h3'
import type {
  ExecutionResultSink,
  ExecutionWorkdirStager,
} from '../../../shared/contracts/execution-hooks'
import type { CmsFileType } from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsUserRecord } from '../db/schema'
import type { CmsFileStorage } from './storage'
import { readdir, readFile } from 'node:fs/promises'
import { basename, extname, join } from 'node:path'
import { and, desc, eq, inArray } from 'drizzle-orm'
import {
  readFileBinding,
  stageFileIntoWorkdir,
} from '../../../server/utils/execution-registry'
import {
  parseCmsProjectIdFromMeta,
  parsePositiveInt,
  sanitizeUploadFilename,
} from '../../shared/utils/cms-refs'
import { getCmsDb } from '../db'
import { fileEntries, fileRevisions, projects } from '../db/schema'
import { resolveAccessibleFileRevisionPath, uploadProjectFile } from '../services/files'
import { canManageProject } from '../services/projects'
import { createWorkflowRun } from '../services/workflow-runs'
import { getAccessibleGroupIds } from './access'
import { getCmsRequestUser } from './auth'
import { isCmsEnabled } from './config'
import { CmsServiceError } from './errors'
import { defaultCmsFileStorage } from './storage'

export const CMS_EXECUTION_STAGER_ID = 'cms-project-workdir-stager'
export const CMS_EXECUTION_SINK_ID = 'cms-workflow-run-sink'

export interface CmsExecutionHookDeps {
  isEnabled?: () => boolean
  getDb?: () => Promise<CmsDb>
  getActor?: (event: H3Event, db: CmsDb) => Promise<CmsUserRecord | null>
  storage?: CmsFileStorage
}

export function createCmsExecutionWorkdirStager(
  deps: CmsExecutionHookDeps = {},
): ExecutionWorkdirStager {
  const checkEnabled = deps.isEnabled ?? isCmsEnabled
  const resolveDb = deps.getDb ?? getCmsDb
  const resolveActor = deps.getActor ?? getCmsRequestUser
  const storage = deps.storage ?? defaultCmsFileStorage

  return {
    id: CMS_EXECUTION_STAGER_ID,
    priority: 20,
    async stageFile(ref, ctx, event) {
      const binding = readFileBinding(ctx.executionMeta, ref.path)
      const explicitRevisionId = parsePositiveInt(binding?.cmsRevisionId)
      const projectId = parseCmsProjectIdFromMeta(ctx.executionMeta)

      if (projectId === null && explicitRevisionId === null)
        return false

      if (!checkEnabled()) {
        throw new Error(`CMS is disabled; cannot stage CMS file: ${ref.path}`)
      }

      const db = await resolveDb()
      const actor = await resolveActor(event, db)

      // 1. Explicit revision pinned by editor metadata (still RBAC-checked).
      if (explicitRevisionId !== null) {
        const { absolutePath, revision, entry } = await resolveAccessibleFileRevisionPath(
          db,
          actor,
          explicitRevisionId,
          storage,
        )
        if (projectId !== null && entry.projectId !== projectId) {
          throw new CmsServiceError(
            400,
            `File revision #${revision.id} does not belong to project #${projectId}`,
          )
        }
        await stageFileIntoWorkdir(absolutePath, ctx.workdir, ref.path)
        ctx.stagedMetadata[ref.path] = {
          cmsRevisionId: revision.id,
          cmsProjectId: entry.projectId,
        }
        return true
      }

      // 2. Resolve plain filename against the active CMS project's files.
      const projectRows = await db.select().from(projects).where(eq(projects.id, projectId!)).limit(1)
      const project = projectRows[0]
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

      const expectedType = ref.kind === 'model' ? 'IFC' : 'IDS'
      const entries = await db
        .select()
        .from(fileEntries)
        .where(and(eq(fileEntries.projectId, project.id), eq(fileEntries.type, expectedType)))

      if (entries.length === 0)
        return false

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
        return false

      const entryRevs = revisionsByEntryId.get(matchingEntry.id) ?? []
      const chosenRevision = (ref.hash ? entryRevs.find(rev => rev.sha256 === ref.hash) : undefined)
        ?? entryRevs.find(rev => rev.id === matchingEntry.latestRevisionId)
        ?? entryRevs[0]

      if (!chosenRevision)
        return false

      const absolutePath = await storage.resolveLocalPath(chosenRevision.storagePath)
      await stageFileIntoWorkdir(absolutePath, ctx.workdir, ref.path)
      ctx.stagedMetadata[ref.path] = {
        cmsRevisionId: chosenRevision.id,
        cmsProjectId: project.id,
      }
      return true
    },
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

function collectStagedRevisionIds(
  stagedMetadata: Record<string, Record<string, unknown>> | undefined,
): number[] {
  if (!stagedMetadata)
    return []

  const ids = new Set<number>()
  for (const meta of Object.values(stagedMetadata)) {
    const revId = parsePositiveInt(meta?.cmsRevisionId)
    if (revId !== null)
      ids.add(revId)
  }
  return Array.from(ids)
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
  if (ext === '.bcf')
    return { type: 'Report', mimeType: 'application/octet-stream' }
  return { type: 'Report', mimeType: 'application/octet-stream' }
}

export function createCmsExecutionResultSink(
  deps: CmsExecutionHookDeps = {},
): ExecutionResultSink {
  const checkEnabled = deps.isEnabled ?? isCmsEnabled
  const resolveDb = deps.getDb ?? getCmsDb
  const resolveActor = deps.getActor ?? getCmsRequestUser
  const storage = deps.storage ?? defaultCmsFileStorage

  return {
    id: CMS_EXECUTION_SINK_ID,
    async onComplete(payload, event) {
      if (!checkEnabled())
        return

      const projectId = parseCmsProjectIdFromMeta(payload.executionMeta)
      if (projectId === null)
        return

      const db = await resolveDb()
      const actor = await resolveActor(event, db)
      if (!actor)
        return
      const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
      const project = found[0]
      if (!project || project.deletedAt)
        return

      if (!(await canManageProject(db, actor, project)))
        return

      const candidateInputs = collectStagedRevisionIds(payload.stagedMetadata)
      const inputRevisionIds = await filterProjectScopedRevisionIds(db, projectId, candidateInputs)
      const outputRevisionIds: number[] = []

      try {
        const resultsBytes = await readFile(payload.resultsPath)
        if (resultsBytes.byteLength > 0) {
          const resultsFilename = basename(payload.resultsPath) || 'results.json'
          const uploaded = await uploadProjectFile(
            db,
            actor,
            projectId,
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
            storage,
          )
          outputRevisionIds.push(uploaded.revision.id)
        }
      }
      catch {
        // Results file may be absent if runner failed to spawn; still record the run status.
      }

      // Persist any runner-generated artifacts (e.g. IDS HTML/JSON/BCF reports, generated IFCs)
      // from the ephemeral workdir so nothing vanishes when the workdir is cleaned up.
      const ignoredNames = new Set<string>([
        basename(payload.workflowPath),
        basename(payload.resultsPath),
        ...payload.stagedPaths.map(item => basename(item)),
      ])
      try {
        const entries = await readdir(payload.outputDir, { withFileTypes: true })
        for (const entry of entries) {
          if (!entry.isFile() || ignoredNames.has(entry.name))
            continue
          const data = await readFile(join(payload.outputDir, entry.name))
          if (data.byteLength === 0)
            continue
          const { type, mimeType } = classifyOutputArtifact(entry.name)
          const uploaded = await uploadProjectFile(
            db,
            actor,
            projectId,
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
            storage,
          )
          outputRevisionIds.push(uploaded.revision.id)
        }
      }
      catch {
        // Non-fatal if outputDir cannot be scanned.
      }

      const runName = typeof payload.executionMeta?.runName === 'string' && payload.executionMeta.runName.trim()
        ? payload.executionMeta.runName.trim()
        : basename(payload.workflowPath) || `Workflow run ${new Date().toISOString()}`

      await createWorkflowRun(db, actor, projectId, {
        name: runName,
        timestamp: new Date().toISOString(),
        status: payload.success ? 'completed' : 'failed',
        exitCode: payload.exitCode,
        inputRevisionIds,
        outputRevisionIds,
      })
    },
  }
}
