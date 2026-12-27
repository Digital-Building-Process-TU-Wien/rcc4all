import type { WorkflowExecutionMeta, WorkflowPayload } from '#shared/types/workflow-files'
import type { CmsDb } from '../../../cms-layer/server/db'
import type { CmsUserRecord } from '../../../cms-layer/server/db/schema'
import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'
import { isWorkflowPayload } from '#shared/types/workflow-files'
import { resolveRelativeIn } from '#shared/utils/dev-paths'
import { getCmsDb } from '../../../cms-layer/server/db'
import { getCmsRequestUser } from '../../../cms-layer/server/utils/auth'
import { isCmsServiceError } from '../../../cms-layer/server/utils/errors'
import {
  recordCmsWorkflowRun,
  stageCmsWorkflowFile,
} from '../../../cms-layer/server/utils/execution-hooks'
import { parsePositiveInt } from '../../../cms-layer/shared/utils/cms-refs'
import { DEV_FILES_DIRECTORY, isLocalFilesEnabled } from '../../utils/dev-files'
import {
  extractWorkflowFileReferences,
  normalizeWorkflowForWorkdir,
  stageLocalDevFile,
} from '../../utils/workflow-workdir'

const TIMESTAMP_SEPARATOR_RE = /[:.]/g
const RUNNER_TIMEOUT_MS = 10 * 60 * 1000
const MAX_OUTPUT_CHARS = 50 * 1024 * 1024

function parseExecutionMeta(raw: unknown): WorkflowExecutionMeta {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw))
    return {}

  const candidate = raw as Record<string, unknown>
  const cmsProjectId = parsePositiveInt(candidate.cmsProjectId) ?? undefined
  const cmsWorkflowRevisionId = parsePositiveInt(candidate.cmsWorkflowRevisionId) ?? undefined

  let cmsRevisionIds: Record<string, number> | undefined
  if (candidate.cmsRevisionIds && typeof candidate.cmsRevisionIds === 'object' && !Array.isArray(candidate.cmsRevisionIds)) {
    const parsed: Record<string, number> = {}
    for (const [path, value] of Object.entries(candidate.cmsRevisionIds as Record<string, unknown>)) {
      const id = parsePositiveInt(value)
      if (id !== null)
        parsed[path] = id
    }
    if (Object.keys(parsed).length > 0)
      cmsRevisionIds = parsed
  }

  return { cmsProjectId, cmsWorkflowRevisionId, cmsRevisionIds }
}

function parseExecutionRequest(body: unknown): {
  workflow: WorkflowPayload
  executionMeta: WorkflowExecutionMeta
} | null {
  if (!body || typeof body !== 'object' || Array.isArray(body))
    return null

  const candidate = body as Record<string, unknown>
  if (!isWorkflowPayload(candidate.workflow))
    return null

  return {
    workflow: candidate.workflow,
    executionMeta: parseExecutionMeta(candidate.executionMeta),
  }
}

export default defineEventHandler(async (event) => {
  const parsed = parseExecutionRequest(await readBody(event))
  if (!parsed) {
    throw createError({
      statusCode: 400,
      statusMessage: 'Workflow JSON is required',
    })
  }

  const timestamp = new Date().toISOString().replace(TIMESTAMP_SEPARATOR_RE, '-').slice(0, -5)
  const filename = `workflow-${timestamp}.json`
  const resultsFilename = `results-${timestamp}.json`

  // Local `.dev-files` mode runs directly in `.dev-files/` so generated reports/BCFs stay inspectable.
  // CMS mode runs in an isolated per-run temp workdir whose outputs are saved to the project before cleanup.
  const useLocalDevDir = isLocalFilesEnabled()
  const workdir = useLocalDevDir
    ? DEV_FILES_DIRECTORY
    : join(tmpdir(), 'rcc4all-runs', `${timestamp}-${randomBytes(4).toString('hex')}`)

  const stagedPaths: string[] = []
  const stagedRevisionIds: number[] = []
  let cmsDb: CmsDb | null = null
  let cmsActor: CmsUserRecord | null = null
  let normalizedWorkflow: WorkflowPayload

  try {
    await mkdir(workdir, { recursive: true })
    normalizedWorkflow = normalizeWorkflowForWorkdir(parsed.workflow, workdir)
    const references = extractWorkflowFileReferences(normalizedWorkflow)

    if (!useLocalDevDir) {
      cmsDb = await getCmsDb()
      cmsActor = await getCmsRequestUser(event, cmsDb)
    }

    for (const ref of references) {
      const dest = resolveRelativeIn(workdir, ref.path)
      if (!dest) {
        throw new Error(`Invalid workflow file path: ${ref.path}`)
      }

      if (useLocalDevDir) {
        if (!(await stageLocalDevFile(ref, workdir))) {
          throw new Error(`Workflow file not found in .dev-files: ${ref.path}`)
        }
        stagedPaths.push(dest.relative)
      }
      else {
        const staged = await stageCmsWorkflowFile(ref, {
          workdir,
          projectId: parsed.executionMeta.cmsProjectId ?? null,
          explicitRevisionId: parsed.executionMeta.cmsRevisionIds?.[ref.path] ?? null,
          db: cmsDb!,
          actor: cmsActor,
        })
        if (!staged) {
          throw new Error(`Workflow file could not be staged from CMS project: ${ref.path}`)
        }
        stagedPaths.push(dest.relative)
        stagedRevisionIds.push(staged.cmsRevisionId)
      }
    }
  }
  catch (cause: unknown) {
    if (!useLocalDevDir) {
      await rm(workdir, { recursive: true, force: true }).catch(() => {})
    }
    if (isCmsServiceError(cause)) {
      throw createError({
        statusCode: cause.statusCode,
        statusMessage: cause.message,
      })
    }
    const isClientInputError = cause instanceof Error && (
      cause.message.startsWith('Invalid ')
      || cause.message.startsWith('Workflow file ')
    )
    throw createError({
      statusCode: isClientInputError ? 400 : 500,
      statusMessage: isClientInputError ? cause.message : 'Failed to prepare workflow run directory',
    })
  }

  const workflowPath = join(workdir, filename)
  const resultsPath = join(workdir, resultsFilename)

  try {
    await writeFile(workflowPath, JSON.stringify(normalizedWorkflow, null, 2), 'utf-8')
  }
  catch (cause: unknown) {
    if (!useLocalDevDir) {
      await rm(workdir, { recursive: true, force: true }).catch(() => {})
    }
    throw cause
  }

  const runnerDir = join(process.cwd(), '..', 'runner')
  const startedAt = Date.now()
  const runner = spawn('uv', ['run', 'rcc4all-runner', 'run', workflowPath], {
    cwd: runnerDir,
  })

  const encoder = new TextEncoder()
  const stream = event.node.res
  let finished = false

  stream.setHeader('Content-Type', 'text/event-stream; charset=utf-8')
  stream.setHeader('Cache-Control', 'no-cache')
  stream.setHeader('Connection', 'keep-alive')
  stream.setHeader('X-Accel-Buffering', 'no')

  function sendEvent(type: string, data: unknown): void {
    if (stream.writableEnded)
      return
    const payload = `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`
    stream.write(encoder.encode(payload))
  }

  async function cleanupWorkdir(): Promise<void> {
    if (useLocalDevDir)
      return
    await rm(workdir, { recursive: true, force: true }).catch(() => {})
  }

  let stdoutData = ''
  let stderrData = ''
  let timedOut = false

  const timeoutHandle = setTimeout(() => {
    if (finished)
      return
    timedOut = true
    runner.kill()
  }, RUNNER_TIMEOUT_MS)

  stream.on('close', () => {
    if (finished || stream.writableEnded)
      return
    clearTimeout(timeoutHandle)
    finished = true
    runner.kill()
    void cleanupWorkdir()
  })

  runner.stdout.on('data', (data) => {
    const chunk = data.toString()
    if (stdoutData.length < MAX_OUTPUT_CHARS) {
      stdoutData += chunk.slice(0, MAX_OUTPUT_CHARS - stdoutData.length)
    }
    sendEvent('stdout', { chunk, timestamp: Date.now() })
  })

  runner.stderr.on('data', (data) => {
    const chunk = data.toString()
    if (stderrData.length < MAX_OUTPUT_CHARS) {
      stderrData += chunk.slice(0, MAX_OUTPUT_CHARS - stderrData.length)
    }
    sendEvent('stderr', { chunk, timestamp: Date.now() })
  })

  runner.on('error', async (error) => {
    if (finished)
      return
    clearTimeout(timeoutHandle)
    finished = true
    sendEvent('error', {
      message: 'Failed to start runner process',
      error: error.message,
      code: error.name,
    })
    await cleanupWorkdir()
    if (!stream.writableEnded)
      stream.end()
  })

  runner.on('close', async (code) => {
    if (finished)
      return
    clearTimeout(timeoutHandle)
    finished = true

    if (timedOut) {
      stderrData = `${stderrData}\nWorkflow execution timed out after ${RUNNER_TIMEOUT_MS / 1000}s`.trim()
    }

    let results: unknown
    let parseError: string | null = null

    if (stdoutData.trim()) {
      try {
        results = JSON.parse(stdoutData)
      }
      catch (e: unknown) {
        parseError = e instanceof Error ? e.message : String(e)
        results = { raw: stdoutData }
      }
    }

    const success = code === 0 && !parseError

    const resultPayload = {
      success,
      results,
      stderr: stderrData || undefined,
      parseError,
      exitCode: code,
    }

    try {
      await writeFile(resultsPath, JSON.stringify(resultPayload, null, 2), 'utf-8')

      if (!useLocalDevDir && cmsDb && parsed.executionMeta.cmsProjectId) {
        await recordCmsWorkflowRun(
          {
            projectId: parsed.executionMeta.cmsProjectId,
            stagedPaths,
            stagedRevisionIds,
            success,
            exitCode: code,
            workflowRevisionId: parsed.executionMeta.cmsWorkflowRevisionId ?? null,
            durationMs: Date.now() - startedAt,
            workflowPath,
            resultsPath,
            outputDir: workdir,
          },
          { db: cmsDb, actor: cmsActor },
        )
      }
    }
    catch (cause: unknown) {
      console.error('[execute.sse] Failed to finalize workflow run:', cause)
    }
    finally {
      await cleanupWorkdir()
    }

    sendEvent('complete', {
      success,
      resultsPath: resultsFilename,
      workflowPath: filename,
      results,
      stderr: stderrData || undefined,
      parseError,
      exitCode: code,
    })

    if (!stream.writableEnded)
      stream.end()
  })

  sendEvent('started', {
    workflowPath: filename,
    message: 'Runner process started',
  })
})
