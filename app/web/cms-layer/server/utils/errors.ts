import type { H3Event } from 'h3'
import { ZodError } from 'zod'

export class CmsServiceError extends Error {
  statusCode: number
  data?: Record<string, unknown>

  constructor(statusCode: number, message: string, data?: Record<string, unknown>) {
    super(message)
    this.name = 'CmsServiceError'
    this.statusCode = statusCode
    this.data = data
  }
}

export function parsePositiveIntParam(event: H3Event, name = 'id'): number {
  const raw = getRouterParam(event, name)
  const parsed = Number(raw)
  if (!raw || !Number.isInteger(parsed) || parsed <= 0) {
    throw new CmsServiceError(400, `Invalid ${name} parameter`)
  }
  return parsed
}

export function isCmsServiceError(error: unknown): error is CmsServiceError {
  return error instanceof CmsServiceError
}

export function handleCmsRouteError(error: unknown): never {
  if (error instanceof CmsServiceError) {
    throw createError({
      statusCode: error.statusCode,
      statusMessage: error.message,
      data: error.data,
    })
  }

  if (error instanceof ZodError) {
    throw createError({
      statusCode: 400,
      statusMessage: error.issues[0]?.message || 'Invalid request payload',
      data: { issues: error.issues },
    })
  }

  throw error
}
