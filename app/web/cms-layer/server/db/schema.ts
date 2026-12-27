import type { AnySQLiteColumn } from 'drizzle-orm/sqlite-core'
import type {
  CmsFileType,
  CmsGroupMembershipRole,
  CmsRole,
  CmsWorkflowRunStatus,
} from '../../shared/types/cms'
import {
  index,
  integer,
  primaryKey,
  sqliteTable,
  text,
  uniqueIndex,
} from 'drizzle-orm/sqlite-core'

export const users = sqliteTable('users', {
  id: integer('id').primaryKey({ autoIncrement: true }),
  email: text('email').notNull().unique(),
  name: text('name').notNull(),
  passwordHash: text('password_hash').notNull(),
  roles: text('roles', { mode: 'json' }).$type<CmsRole[]>().notNull(),
  createdAt: text('created_at').notNull(),
  updatedAt: text('updated_at').notNull(),
})

export const sessions = sqliteTable('sessions', {
  id: text('id').primaryKey(),
  userId: integer('user_id').notNull().references(() => users.id, { onDelete: 'cascade' }),
  expiresAt: text('expires_at').notNull(),
  createdAt: text('created_at').notNull(),
}, table => [
  index('sessions_user_id_idx').on(table.userId),
])

export const groups = sqliteTable('groups', {
  id: integer('id').primaryKey({ autoIncrement: true }),
  title: text('title').notNull(),
  parentId: integer('parent_id').references((): AnySQLiteColumn => groups.id),
  createdAt: text('created_at').notNull(),
  updatedAt: text('updated_at').notNull(),
}, table => [
  index('groups_parent_id_idx').on(table.parentId),
  index('groups_title_idx').on(table.title),
])

export const groupMemberships = sqliteTable('group_memberships', {
  groupId: integer('group_id').notNull().references(() => groups.id, { onDelete: 'cascade' }),
  userId: integer('user_id').notNull().references(() => users.id, { onDelete: 'cascade' }),
  role: text('role').$type<CmsGroupMembershipRole>().notNull(),
}, table => [
  primaryKey({ columns: [table.groupId, table.userId, table.role] }),
  index('group_memberships_user_idx').on(table.userId),
])

export const projects = sqliteTable('projects', {
  id: integer('id').primaryKey({ autoIncrement: true }),
  title: text('title').notNull(),
  description: text('description'),
  groupId: integer('group_id').notNull().references(() => groups.id),
  creatorId: integer('creator_id').references(() => users.id, { onDelete: 'set null' }),
  deletedAt: text('deleted_at'),
  createdAt: text('created_at').notNull(),
  updatedAt: text('updated_at').notNull(),
}, table => [
  index('projects_group_id_idx').on(table.groupId),
  index('projects_creator_id_idx').on(table.creatorId),
])

export const fileEntries = sqliteTable('file_entries', {
  id: integer('id').primaryKey({ autoIncrement: true }),
  projectId: integer('project_id').notNull().references(() => projects.id, { onDelete: 'cascade' }),
  entryKey: text('entry_key').notNull(),
  type: text('type').$type<CmsFileType>().notNull(),
  meta: text('meta', { mode: 'json' }).$type<Record<string, unknown> | null>(),
  latestRevisionId: integer('latest_revision_id'),
  createdAt: text('created_at').notNull(),
  updatedAt: text('updated_at').notNull(),
}, table => [
  uniqueIndex('file_entries_project_key_uidx').on(table.projectId, table.entryKey),
  index('file_entries_project_id_idx').on(table.projectId),
])

export const fileRevisions = sqliteTable('file_revisions', {
  id: integer('id').primaryKey({ autoIncrement: true }),
  fileEntryId: integer('file_entry_id').notNull().references(() => fileEntries.id, { onDelete: 'cascade' }),
  revisionNumber: integer('revision_number').notNull(),
  filename: text('filename').notNull(),
  storagePath: text('storage_path').notNull(),
  mimeType: text('mime_type').notNull(),
  filesize: integer('filesize').notNull(),
  sha256: text('sha256').notNull(),
  meta: text('meta', { mode: 'json' }).$type<Record<string, unknown> | null>(),
  createdAt: text('created_at').notNull(),
}, table => [
  uniqueIndex('file_revisions_entry_rev_uidx').on(table.fileEntryId, table.revisionNumber),
  index('file_revisions_entry_id_idx').on(table.fileEntryId),
])

export const workflowRuns = sqliteTable('workflow_runs', {
  id: integer('id').primaryKey({ autoIncrement: true }),
  name: text('name').notNull(),
  timestamp: text('timestamp').notNull(),
  projectId: integer('project_id').notNull().references(() => projects.id, { onDelete: 'cascade' }),
  status: text('status').$type<CmsWorkflowRunStatus>().notNull().default('completed'),
  exitCode: integer('exit_code'),
  workflowRevisionId: integer('workflow_revision_id'),
  durationMs: integer('duration_ms'),
  createdAt: text('created_at').notNull(),
  updatedAt: text('updated_at').notNull(),
}, table => [
  index('workflow_runs_project_id_idx').on(table.projectId),
])

export const workflowRunFiles = sqliteTable('workflow_run_files', {
  workflowRunId: integer('workflow_run_id').notNull().references(() => workflowRuns.id, { onDelete: 'cascade' }),
  fileRevisionId: integer('file_revision_id').notNull().references(() => fileRevisions.id, { onDelete: 'cascade' }),
  direction: text('direction').$type<'input' | 'output'>().notNull(),
}, table => [
  primaryKey({ columns: [table.workflowRunId, table.fileRevisionId, table.direction] }),
])

export const workflowTemplates = sqliteTable('workflow_templates', {
  id: integer('id').primaryKey({ autoIncrement: true }),
  ownerId: integer('owner_id').notNull().references(() => users.id, { onDelete: 'cascade' }),
  name: text('name').notNull(),
  description: text('description'),
  sourceProjectId: integer('source_project_id'),
  sourceRevisionId: integer('source_revision_id'),
  workflow: text('workflow', { mode: 'json' }).$type<Record<string, unknown>>().notNull(),
  createdAt: text('created_at').notNull(),
  updatedAt: text('updated_at').notNull(),
}, table => [
  index('workflow_templates_owner_idx').on(table.ownerId),
])

export type CmsUserRecord = typeof users.$inferSelect
export type CmsGroupRecord = typeof groups.$inferSelect
export type CmsProjectRecord = typeof projects.$inferSelect
export type CmsFileEntryRecord = typeof fileEntries.$inferSelect
export type CmsFileRevisionRecord = typeof fileRevisions.$inferSelect
export type CmsWorkflowRunRecord = typeof workflowRuns.$inferSelect
export type CmsWorkflowTemplateRecord = typeof workflowTemplates.$inferSelect
