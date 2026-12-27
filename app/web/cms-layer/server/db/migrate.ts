import type { Client } from '@libsql/client'
import type { CmsDb } from './index'
import { existsSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { migrate } from 'drizzle-orm/libsql/migrator'

function resolveMigrationsFolder(): string {
  const candidates = [
    fileURLToPath(new URL('./migrations', import.meta.url)),
    resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', 'migrations'),
    resolve(dirname(fileURLToPath(import.meta.url)), '..', 'migrations'),
    resolve(process.cwd(), '.output', 'server', 'migrations'),
    resolve(process.cwd(), 'cms-layer', 'server', 'db', 'migrations'),
  ]
  for (const candidate of candidates) {
    if (existsSync(candidate))
      return candidate
  }
  return candidates.at(-1)!
}

/**
 * Applies Drizzle migrations from `cms-layer/server/db/migrations` and sets SQLite pragmas.
 * Works identically for persistent `file:` SQLite DBs and `:memory:` test DBs.
 */
export async function runCmsMigrations(client: Client, db: CmsDb): Promise<void> {
  await client.execute('PRAGMA foreign_keys = ON')
  await client.execute('PRAGMA busy_timeout = 5000')
  await client.execute('PRAGMA journal_mode = WAL').catch(() => {})
  await migrate(db, { migrationsFolder: resolveMigrationsFolder() })
}
