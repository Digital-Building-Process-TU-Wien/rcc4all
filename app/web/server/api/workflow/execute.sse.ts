import type { WorkflowPayload } from '#shared/types/workflow-files'
import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdir, writeFile } from 'node:fs/promises'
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

  let resolvedWorkflow: WorkflowPayload
  try {
    resolvedWorkflow = await executionRegistry.resolveWorkflowRefs(parsed.workflow, event)
  }
  catch (cause: unknown) {
    const message = cause instanceof Error ? cause.message : 'Failed to resolve workflow file references'
    throw createError({
      statusCode: 400,
      statusMessage: message,
    })
  }

  const timestamp = new Date().toISOString().replace(TIMESTAMP_SEPARATOR_RE, '-').slice(0, -5)
  const filename = `workflow-${timestamp}.json`
  const resultsFilename = `results-${timestamp}.json`

  const outputDir = isLocalFilesEnabled()
    ? DEV_FILES_DIRECTORY
    : join(tmpdir(), 'rcc4all-runs', `${timestamp}-${randomBytes(4).toString('hex')}`)

  const workflowPath = join(outputDir, filename)
  const resultsPath = join(outputDir, resultsFilename)

  await mkdir(outputDir, { recursive: true })
  await writeFile(workflowPath, JSON.stringify(resolvedWorkflow, null, 2), 'utf-8')

  const runnerDir = join(process.cwd(), '..', 'runner')
  const command = 'uv'
  const args = ['run', 'rcc4all-runner', 'run', workflowPath]

  const runner = spawn(command, args, {
    cwd: runnerDir,
  })

  const encoder = new TextEncoder()
  const stream = event.node.res

  stream.setHeader('Content-Type', 'text/event-stream; charset=utf-8')
  stream.setHeader('Cache-Control', 'no-cache')
  stream.setHeader('Connection', 'keep-alive')
  stream.setHeader('X-Accel-Buffering', 'no')

  function sendEvent(type: string, data: unknown): void {
    const payload = `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`
    stream.write(encoder.encode(payload))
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

  runner.on('error', (error) => {
    sendEvent('error', {
      message: 'Failed to start runner process',
      error: error.message,
      code: error.name,
    })
  })

  runner.on('close', async (code) => {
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

    await writeFile(resultsPath, JSON.stringify(resultPayload, null, 2), 'utf-8')

    await executionRegistry.notifyComplete(
      {
        workflow: parsed.workflow,
        executionMeta: parsed.executionMeta,
        success,
        exitCode: code,
        parseError,
        results,
        stderr: stderrData || undefined,
        workflowPath,
        resultsPath,
        outputDir,
      },
      event,
    )

    sendEvent('complete', {
      success,
      resultsPath: resultsFilename,
      workflowPath: filename,
      results,
      stderr: stderrData || undefined,
      parseError,
      exitCode: code,
    })

    stream.end()
  })

  sendEvent('started', {
    workflowPath: filename,
    message: 'Runner process started',
  })
})
