import type { CreateTemplateInput } from '../../shared/schemas/cms'
import type { CmsWorkflowTemplateDto } from '../../shared/types/cms'
import type { CmsDb } from '../db'
import type { CmsUserRecord, CmsWorkflowTemplateRecord } from '../db/schema'
import { readFile } from 'node:fs/promises'
import { desc, eq } from 'drizzle-orm'
import { isWorkflowPayload } from '../../../shared/types/workflow-files'
import { workflowTemplates } from '../db/schema'
import { CmsServiceError } from '../utils/errors'
import { resolveCmsFilePath } from '../utils/storage'
import { getAccessibleFileRevision } from './files'

function toTemplateDto(record: CmsWorkflowTemplateRecord): CmsWorkflowTemplateDto {
  return {
    id: record.id,
    ownerId: record.ownerId,
    name: record.name,
    description: record.description ?? null,
    sourceProjectId: record.sourceProjectId ?? null,
    sourceRevisionId: record.sourceRevisionId ?? null,
    workflow: record.workflow,
    createdAt: record.createdAt,
    updatedAt: record.updatedAt,
  }
}

export async function listTemplates(
  db: CmsDb,
  actor: CmsUserRecord | null,
): Promise<CmsWorkflowTemplateDto[]> {
  if (!actor)
    throw new CmsServiceError(401, 'Authentication required')

  const rows = await db
    .select()
    .from(workflowTemplates)
    .where(eq(workflowTemplates.ownerId, actor.id))
    .orderBy(desc(workflowTemplates.updatedAt), desc(workflowTemplates.id))

  return rows.map(toTemplateDto)
}

export async function createTemplate(
  db: CmsDb,
  actor: CmsUserRecord | null,
  input: CreateTemplateInput,
  uploadDir?: string,
): Promise<CmsWorkflowTemplateDto> {
  if (!actor)
    throw new CmsServiceError(401, 'Authentication required')

  let workflow = input.workflow
  let sourceProjectId: number | null = null
  let sourceRevisionId: number | null = null

  if (input.sourceRevisionId !== undefined) {
    const { revision, entry } = await getAccessibleFileRevision(db, actor, input.sourceRevisionId)
    if (entry.type !== 'Workflow JSON')
      throw new CmsServiceError(400, 'Only workflow files can be saved as templates')
    if (revision.filesize > 2 * 1024 * 1024)
      throw new CmsServiceError(413, 'Workflow file is too large to save as a template')

    const absolutePath = await resolveCmsFilePath(revision.storagePath, uploadDir)
    let parsed: unknown
    try {
      parsed = JSON.parse(await readFile(absolutePath, 'utf-8'))
    }
    catch {
      throw new CmsServiceError(400, 'Workflow file is not valid JSON')
    }
    if (!isWorkflowPayload(parsed))
      throw new CmsServiceError(400, 'File is not a valid workflow')
    workflow = parsed as unknown as Record<string, unknown>
    sourceProjectId = entry.projectId
    sourceRevisionId = revision.id
  }

  if (!workflow)
    throw new CmsServiceError(400, 'Provide a workflow or a source revision')

  const now = new Date().toISOString()
  const [created] = await db
    .insert(workflowTemplates)
    .values({
      ownerId: actor.id,
      name: input.name.trim(),
      description: input.description?.trim() || null,
      sourceProjectId,
      sourceRevisionId,
      workflow,
      createdAt: now,
      updatedAt: now,
    })
    .returning()

  if (!created)
    throw new CmsServiceError(500, 'Failed to create template')

  return toTemplateDto(created)
}

export async function deleteTemplate(
  db: CmsDb,
  actor: CmsUserRecord | null,
  templateId: number,
): Promise<{ id: number }> {
  if (!actor)
    throw new CmsServiceError(401, 'Authentication required')

  const found = await db
    .select({ id: workflowTemplates.id, ownerId: workflowTemplates.ownerId })
    .from(workflowTemplates)
    .where(eq(workflowTemplates.id, templateId))
    .limit(1)
  const template = found[0]
  if (!template)
    throw new CmsServiceError(404, 'Template not found')
  if (template.ownerId !== actor.id)
    throw new CmsServiceError(403, 'You can only delete your own templates')

  await db.delete(workflowTemplates).where(eq(workflowTemplates.id, templateId))
  return { id: templateId }
}

export async function getOwnedTemplate(
  db: CmsDb,
  actor: CmsUserRecord | null,
  templateId: number,
): Promise<CmsWorkflowTemplateRecord> {
  if (!actor)
    throw new CmsServiceError(401, 'Authentication required')

  const found = await db
    .select()
    .from(workflowTemplates)
    .where(eq(workflowTemplates.id, templateId))
    .limit(1)
  const template = found[0]
  if (!template)
    throw new CmsServiceError(404, 'Template not found')
  if (template.ownerId !== actor.id)
    throw new CmsServiceError(403, 'You can only use your own templates')

  return template
}
