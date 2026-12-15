import type { Client } from '@libsql/client'

const SCHEMA_STATEMENTS = [
  'PRAGMA foreign_keys = ON',
  'PRAGMA busy_timeout = 5000',
  `CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    roles TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
  )`,
  'CREATE INDEX IF NOT EXISTS sessions_user_id_idx ON sessions(user_id)',
  `CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    parent_id INTEGER REFERENCES groups(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
  )`,
  'CREATE INDEX IF NOT EXISTS groups_parent_id_idx ON groups(parent_id)',
  'CREATE INDEX IF NOT EXISTS groups_title_idx ON groups(title)',
  `CREATE TABLE IF NOT EXISTS group_memberships (
    group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
    PRIMARY KEY (group_id, user_id, role)
  )`,
  'CREATE INDEX IF NOT EXISTS group_memberships_user_idx ON group_memberships(user_id)',
  `CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT,
    group_id INTEGER NOT NULL REFERENCES groups(id),
    creator_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    title_image_revision_id INTEGER,
    deleted_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
  )`,
  'CREATE INDEX IF NOT EXISTS projects_group_id_idx ON projects(group_id)',
  'CREATE INDEX IF NOT EXISTS projects_creator_id_idx ON projects(creator_id)',
  `CREATE TABLE IF NOT EXISTS file_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    entry_key TEXT NOT NULL,
    type TEXT NOT NULL,
    meta TEXT,
    latest_revision_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
  )`,
  'CREATE UNIQUE INDEX IF NOT EXISTS file_entries_project_key_uidx ON file_entries(project_id, entry_key)',
  'CREATE INDEX IF NOT EXISTS file_entries_project_id_idx ON file_entries(project_id)',
  `CREATE TABLE IF NOT EXISTS file_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_entry_id INTEGER NOT NULL REFERENCES file_entries(id) ON DELETE CASCADE,
    revision_number INTEGER NOT NULL,
    filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    filesize INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    meta TEXT,
    created_at TEXT NOT NULL
  )`,
  'CREATE UNIQUE INDEX IF NOT EXISTS file_revisions_entry_rev_uidx ON file_revisions(file_entry_id, revision_number)',
  'CREATE INDEX IF NOT EXISTS file_revisions_entry_id_idx ON file_revisions(file_entry_id)',
  `CREATE TABLE IF NOT EXISTS project_images (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    file_revision_id INTEGER NOT NULL REFERENCES file_revisions(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (project_id, file_revision_id)
  )`,
  `CREATE TABLE IF NOT EXISTS workflow_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'completed',
    exit_code INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
  )`,
  'CREATE INDEX IF NOT EXISTS workflow_runs_project_id_idx ON workflow_runs(project_id)',
  `CREATE TABLE IF NOT EXISTS workflow_run_files (
    workflow_run_id INTEGER NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
    file_revision_id INTEGER NOT NULL REFERENCES file_revisions(id) ON DELETE CASCADE,
    direction TEXT NOT NULL CHECK (direction IN ('input', 'output')),
    PRIMARY KEY (workflow_run_id, file_revision_id, direction)
  )`,
]

/**
 * Idempotently initializes all CMS SQLite tables & indexes.
 * Works identically for persistent `file:` SQLite DBs and `:memory:` test DBs.
 */
export async function ensureCmsSchema(client: Client): Promise<void> {
  for (const statement of SCHEMA_STATEMENTS) {
    await client.execute(statement)
  }
}
