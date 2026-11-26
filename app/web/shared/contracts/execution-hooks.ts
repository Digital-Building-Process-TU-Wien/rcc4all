import type { H3Event } from 'h3'
import type { WorkflowPayload } from '../types/workflow-files'

export type ExecutionFileRefKind = 'model' | 'ids'

/**
 * Resolves an opaque file reference (`files[].path` or `ids_checker.settings.ids_file`)
 * into a concrete on-disk path readable by `rcc4all-runner`.
 */
export interface ExecutionFileResolver {
  id: string
  matches: (ref: string) => boolean
  resolve: (ref: string, kind: ExecutionFileRefKind, event: H3Event) => Promise<string>
}

export interface ExecutionCompletionPayload {
  workflow: WorkflowPayload
  executionMeta?: Record<string, unknown>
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
