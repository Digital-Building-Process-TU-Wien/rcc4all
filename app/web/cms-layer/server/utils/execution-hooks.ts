import type { H3Event } from 'h3'
import type {
  ExecutionFileResolver,
  ExecutionResultSink,
} from '../../../shared/contracts/execution-hooks'
import type { CmsDb } from '../db'
import type { CmsUserRecord } from '../db/schema'
import type { CmsFileStorage } from './storage'
import { readFile } from 'node:fs/promises'
import { basename } from 'node:path'
import { and, eq, inArray } from 'drizzle-orm'
import {
  extractCmsRevisionIdsFromWorkflow,
  parseCmsProjectIdFromMeta,
  parseCmsRevisionRef,
} from '../../shared/utils/cms-refs'
import { getCmsDb } from '../db'
import { fileEntries, fileRevisions, projects } from '../db/schema'
import { resolveAccessibleFileRevisionPath, uploadProjectFile } from '../services/files'
import { canManageProject } from '../services/projects'
import { createWorkflowRun } from '../services/workflow-runs'
import { getCmsRequestUser } from './auth'
import { isCmsEnabled } from './config'
import { defaultCmsFileStorage } from './storage'

export const CMS_EXECUTION_RESOLVER_ID = 'cms-revision-resolver'
export const CMS_EXECUTION_SINK_ID = 'cms-workflow-run-sink'

export interface CmsExecutionHookDeps {
  isEnabled?: () => boolean
  getDb?: () => Promise<CmsDb>
  getActor?: (event: H3Event, db: CmsDb) => Promise<CmsUserRecord | null>
  storage?: CmsFileStorage
}

export function createCmsExecutionFileResolver(
  deps: CmsExecutionHookDeps = {},
): ExecutionFileResolver {
  const checkEnabled = deps.isEnabled ?? isCmsEnabled
  const resolveDb = deps.getDb ?? getCmsDb
  const resolveActor = deps.getActor ?? getCmsRequestUser
  const storage = deps.storage ?? defaultCmsFileStorage

  return {
    id: CMS_EXECUTION_RESOLVER_ID,
    matches: ref => parseCmsRevisionRef(ref) !== null,
    async resolve(ref, _kind, event) {
      if (!checkEnabled()) {
        throw new Error(`CMS is disabled; cannot resolve file reference: ${ref}`)
      }

      const parsed = parseCmsRevisionRef(ref)
      if (!parsed) {
        throw new Error(`Invalid CMS file reference: ${ref}`)
      }

      const db = await resolveDb()
      const actor = await resolveActor(event, db)
      const { absolutePath } = await resolveAccessibleFileRevisionPath(
        db,
        actor,
        parsed.revisionId,
        storage,
      )
      return absolutePath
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

      const candidateInputs = extractCmsRevisionIdsFromWorkflow(payload.workflow)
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
