import type { H3Event } from 'h3'
import type { WorkflowPayload } from '../types/workflow-files'

export type ExecutionFileRefKind = 'model' | 'ids'

export interface WorkflowFileReference {
  /** Plain relative path stored in workflow JSON (`files[].path` or `ids_file`). */
  path: string
  kind: ExecutionFileRefKind
  /** Optional SHA-256 hash recorded on `ModelFile.hash`. */
  hash?: string
}

export interface ExecutionWorkdirContext {
  workdir: string
  workflow: WorkflowPayload
  references: WorkflowFileReference[]
  executionMeta?: Record<string, unknown>
  /**
   * Optional per-file metadata recorded by stagers (keyed by plain relative path),
   * e.g. `{ 'building.ifc': { cmsRevisionId: 42 } }`, forwarded to post-run sinks.
   */
  stagedMetadata: Record<string, Record<string, unknown>>
}

/**
 * Stages a referenced plain local file into the runner's per-execution workdir
 * before `rcc4all-runner` is invoked. Returns `true` if this stager handled the file.
 */
export interface ExecutionWorkdirStager {
  id: string
  /** Higher priority runs earlier. */
  priority?: number
  stageFile: (
    ref: WorkflowFileReference,
    ctx: ExecutionWorkdirContext,
    event: H3Event,
  ) => Promise<boolean>
}

export interface ExecutionCompletionPayload {
  workflow: WorkflowPayload
  executionMeta?: Record<string, unknown>
  stagedPaths: string[]
  stagedMetadata: Record<string, Record<string, unknown>>
  success: boolean
  exitCode: number | null
  parseError: string | null
  results: unknown
  stderr?: string
  workflowPath: string
  resultsPath: string
  outputDir: string
}

/**
 * Optional post-execution hook notified once `rcc4all-runner` finishes.
 * External layers (such as an optional CMS) can persist run records or outputs
 * without coupling core execution routes to any database.
 */
export interface ExecutionResultSink {
  id: string
  onComplete: (payload: ExecutionCompletionPayload, event: H3Event) => Promise<void> | void
}
