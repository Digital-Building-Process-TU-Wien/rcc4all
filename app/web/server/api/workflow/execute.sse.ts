import type { WorkflowPayload } from '#shared/types/workflow-files'
import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'
import { DEV_FILES_DIRECTORY, isLocalFilesEnabled } from '../../utils/dev-files'
import { executionRegistry } from '../../utils/execution-registry'
import { isWorkflowPayload } from '../../utils/workflow-files'

const TIMESTAMP_SEPARATOR_RE = /[:.]/g

function extractExecutionRequest(body: unknown): {
  workflow: WorkflowPayload
  executionMeta?: Record<string, unknown>
} | null {
  if (!body || typeof body !== 'object' || Array.isArray(body))
    return null

  const candidate = body as Record<string, unknown>
  if ('workflow' in candidate && isWorkflowPayload(candidate.workflow)) {
    const meta = candidate.executionMeta
    return {
      workflow: candidate.workflow,
      executionMeta: meta && typeof meta === 'object' && !Array.isArray(meta)
        ? meta as Record<string, unknown>
        : undefined,
    }
  }

  if (isWorkflowPayload(candidate)) {
    return { workflow: candidate }
  }

  return null
}

export default defineEventHandler(async (event) => {
  const body = await readBody(event)
  const parsed = extractExecutionRequest(body)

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

  let stagedPaths: string[]
  let stagedMetadata: Record<string, Record<string, unknown>>
  try {
    const prepared = await executionRegistry.prepareWorkdir(
      workdir,
      parsed.workflow,
      parsed.executionMeta,
      event,
    )
    stagedPaths = prepared.stagedPaths
    stagedMetadata = prepared.stagedMetadata
  }
  catch (cause: unknown) {
    if (!useLocalDevDir) {
      await rm(workdir, { recursive: true, force: true }).catch(() => {})
    }
    const message = cause instanceof Error ? cause.message : 'Failed to prepare workflow run directory'
    throw createError({
      statusCode: 400,
      statusMessage: message,
    })
  }

  const workflowPath = join(workdir, filename)
  const resultsPath = join(workdir, resultsFilename)

  try {
    // Write the plain, unmodified workflow JSON directly into the prepared workdir.
    await writeFile(workflowPath, JSON.stringify(parsed.workflow, null, 2), 'utf-8')
  }
  catch (cause: unknown) {
    if (!useLocalDevDir) {
      await rm(workdir, { recursive: true, force: true }).catch(() => {})
    }
    throw cause
  }

  const runnerDir = join(process.cwd(), '..', 'runner')
  const command = 'uv'
  const args = ['run', 'rcc4all-runner', 'run', workflowPath]

  const runner = spawn(command, args, {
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

  runner.stdout.on('data', (data) => {
    const chunk = data.toString()
    stdoutData += chunk
    sendEvent('stdout', { chunk, timestamp: Date.now() })
  })

  runner.stderr.on('data', (data) => {
    const chunk = data.toString()
    stderrData += chunk
    sendEvent('stderr', { chunk, timestamp: Date.now() })
  })

  runner.on('error', async (error) => {
    if (finished)
      return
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
    finished = true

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

      await executionRegistry.notifyComplete(
        {
          workflow: parsed.workflow,
          executionMeta: parsed.executionMeta,
          stagedPaths,
          stagedMetadata,
          success,
          exitCode: code,
          parseError,
          results,
          stderr: stderrData || undefined,
          workflowPath,
          resultsPath,
          outputDir: workdir,
        },
        event,
      )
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
