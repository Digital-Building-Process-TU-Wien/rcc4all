import type {
  CmsWorkflowRunDto,
  CmsWorkflowRunStatus,
} from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsUserRecord, CmsWorkflowRunRecord } from '../db/schema'
import { desc, eq, inArray } from 'drizzle-orm'
import {
  fileEntries,
  fileRevisions,
  projects,
  workflowRunFiles,
  workflowRuns,
} from '../db/schema'
import { getAccessibleGroupIds } from '../utils/access'
import { CmsServiceError } from '../utils/errors'
import { canManageProject } from './projects'

function toWorkflowRunDto(
  run: CmsWorkflowRunRecord,
  inputRevisionIds: number[],
  outputRevisionIds: number[],
): CmsWorkflowRunDto {
  return {
    id: run.id,
    name: run.name,
    timestamp: run.timestamp,
    projectId: run.projectId,
    status: run.status,
    exitCode: run.exitCode,
    inputRevisionIds,
    outputRevisionIds,
    createdAt: run.createdAt,
    updatedAt: run.updatedAt,
  }
}

/**
 * Preserved Payload invariant (`enforceProjectScopedFiles`):
 * Every input and output FileRevision referenced by a WorkflowRun MUST exist
 * and belong to `projectId`.
 */
async function enforceProjectScopedRevisions(
  db: CmsDb,
  projectId: number,
  revisionIds: number[],
): Promise<void> {
  const uniqueIds = Array.from(new Set(revisionIds))
  if (uniqueIds.length === 0)
    return

  const rows = await db
    .select({
      revisionId: fileRevisions.id,
      entryProjectId: fileEntries.projectId,
    })
    .from(fileRevisions)
    .innerJoin(fileEntries, eq(fileRevisions.fileEntryId, fileEntries.id))
    .where(inArray(fileRevisions.id, uniqueIds))

  if (rows.length !== uniqueIds.length) {
    throw new CmsServiceError(400, 'One or more referenced file revisions do not exist')
  }

  for (const row of rows) {
    if (row.entryProjectId !== projectId) {
      throw new CmsServiceError(
        400,
        `File revision #${row.revisionId} does not belong to project #${projectId}`,
      )
    }
  }
}

export async function listProjectWorkflowRuns(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
): Promise<CmsWorkflowRunDto[]> {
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

  const runs = await db
    .select()
    .from(workflowRuns)
    .where(eq(workflowRuns.projectId, projectId))
    .orderBy(desc(workflowRuns.timestamp), desc(workflowRuns.id))

  if (runs.length === 0)
    return []

  const runIds = runs.map(run => run.id)
  const links = await db
    .select()
    .from(workflowRunFiles)
    .where(inArray(workflowRunFiles.workflowRunId, runIds))

  const inputsByRun = new Map<number, number[]>()
  const outputsByRun = new Map<number, number[]>()

  for (const link of links) {
    const targetMap = link.direction === 'input' ? inputsByRun : outputsByRun
    const list = targetMap.get(link.workflowRunId) ?? []
    list.push(link.fileRevisionId)
    targetMap.set(link.workflowRunId, list)
  }

  return runs.map(run =>
    toWorkflowRunDto(
      run,
      inputsByRun.get(run.id) ?? [],
      outputsByRun.get(run.id) ?? [],
    ),
  )
}

export interface CreateWorkflowRunInput {
  name: string
  timestamp?: string
  status?: CmsWorkflowRunStatus
  exitCode?: number | null
  inputRevisionIds?: number[]
  outputRevisionIds?: number[]
}

export async function createWorkflowRun(
  db: CmsDb,
  actor: CmsUserRecord | null,
  projectId: number,
  input: CreateWorkflowRunInput,
): Promise<CmsWorkflowRunDto> {
  if (!actor) {
    throw new CmsServiceError(401, 'Authentication required')
  }

  const found = await db.select().from(projects).where(eq(projects.id, projectId)).limit(1)
  const project = found[0]
  if (!project) {
    throw new CmsServiceError(404, 'Project not found')
  }

  if (!(await canManageProject(db, actor, project))) {
    throw new CmsServiceError(403, 'You are not allowed to record workflow runs for this project')
  }

  const inputIds = Array.from(new Set(input.inputRevisionIds ?? []))
  const outputIds = Array.from(new Set(input.outputRevisionIds ?? []))

  await enforceProjectScopedRevisions(db, projectId, [...inputIds, ...outputIds])

  const now = new Date().toISOString()
  const timestamp = input.timestamp?.trim() || now
  const status: CmsWorkflowRunStatus = input.status ?? 'completed'

  const createdRun = await db.transaction(async (tx) => {
    const [run] = await tx
      .insert(workflowRuns)
      .values({
        name: input.name.trim(),
        timestamp,
        projectId,
        status,
        exitCode: input.exitCode ?? null,
        createdAt: now,
        updatedAt: now,
      })
      .returning()

    const linkRows = [
      ...inputIds.map(fileRevisionId => ({
        workflowRunId: run!.id,
        fileRevisionId,
        direction: 'input' as const,
      })),
      ...outputIds.map(fileRevisionId => ({
        workflowRunId: run!.id,
        fileRevisionId,
        direction: 'output' as const,
      })),
    ]

    if (linkRows.length > 0) {
      await tx.insert(workflowRunFiles).values(linkRows).onConflictDoNothing()
    }

    return run!
  })

  return toWorkflowRunDto(createdRun, inputIds, outputIds)
}
