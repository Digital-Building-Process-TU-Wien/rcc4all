import type { Client } from '@libsql/client'
import type { LibSQLDatabase } from 'drizzle-orm/libsql'
import { mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createClient } from '@libsql/client'
import { drizzle } from 'drizzle-orm/libsql'
import { getCmsDbUrl } from '../utils/config'
import { ensureCmsSchema } from './migrate'
import * as schema from './schema'

export type CmsDb = LibSQLDatabase<typeof schema>

export interface CmsDbHandle {
  client: Client
  db: CmsDb
  close: () => void
}

let cachedHandlePromise: Promise<CmsDbHandle> | null = null

function ensureParentDirForFileUrl(url: string): void {
  if (!url.startsWith('file:'))
    return
  const rawPath = url.startsWith('file://')
    ? fileURLToPath(url)
    : resolve(url.slice('file:'.length))
  mkdirSync(dirname(rawPath), { recursive: true })
}

/**
 * Creates a standalone Drizzle + libSQL handle (used by `:memory:` unit tests,
 * CLI seed script, and the lazy runtime singleton).
 */
export async function createCmsDb(url: string): Promise<CmsDbHandle> {
  ensureParentDirForFileUrl(url)
  const client = createClient({ url })
  await ensureCmsSchema(client)
  const db = drizzle(client, { schema })
  return {
    client,
    db,
    close: () => client.close(),
  }
}

/**
 * Lazy singleton DB getter. Never touches the filesystem or opens SQLite until
 * first invoked by an enabled CMS endpoint.
 */
export function getCmsDbHandle(): Promise<CmsDbHandle> {
  if (!cachedHandlePromise) {
    const url = getCmsDbUrl()
    cachedHandlePromise = createCmsDb(url).catch((error) => {
      cachedHandlePromise = null
      throw error
    })
  }
  return cachedHandlePromise
}

export async function getCmsDb(): Promise<CmsDb> {
  const handle = await getCmsDbHandle()
  return handle.db
}

export async function resetCmsDbHandle(): Promise<void> {
  if (!cachedHandlePromise)
    return
  const handle = await cachedHandlePromise
  cachedHandlePromise = null
  handle.close()
}

export { schema }
