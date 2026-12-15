import type { EditorSourceContext } from '../../../shared/contracts/editor-sources'
import type { WorkflowPayload } from '../../../shared/types/workflow-files'

export const CMS_PROJECT_SOURCE_ID = 'cms-project'
export const CMS_REV_REF_PREFIX = 'cms:rev:'
export const CMS_ENTRY_REF_PREFIX = 'cms:entry:'

const CMS_REV_REF_RE = /^cms:rev:(\d+)(?:\/(.+))?$/
const CMS_ENTRY_REF_RE = /^cms:entry:(\d+)$/

export interface ParsedCmsRevisionRef {
  revisionId: number
  filename: string | null
}

export function buildCmsRevisionRef(revisionId: number, filename?: string | null): string {
  const cleanName = filename?.trim().replaceAll('\\', '/').split('/').pop() ?? ''
  return cleanName
    ? `${CMS_REV_REF_PREFIX}${revisionId}/${cleanName}`
    : `${CMS_REV_REF_PREFIX}${revisionId}`
}

export function parseCmsRevisionRef(ref: string): ParsedCmsRevisionRef | null {
  const match = CMS_REV_REF_RE.exec(ref.trim())
  if (!match)
    return null
  const revisionId = Number(match[1])
  if (!Number.isInteger(revisionId) || revisionId <= 0)
    return null
  const filename = match[2]?.trim() || null
  return { revisionId, filename }
}

export function isCmsRevisionRef(ref: string): boolean {
  return parseCmsRevisionRef(ref) !== null
}

export function formatCmsRevisionRefLabel(ref: string): string | null {
  const parsed = parseCmsRevisionRef(ref)
  if (!parsed)
    return null
  return parsed.filename || `CMS Rev #${parsed.revisionId}`
}

export function parseCmsEntryRef(ref: string): number | null {
  const match = CMS_ENTRY_REF_RE.exec(ref.trim())
  if (!match)
    return null
  const entryId = Number(match[1])
  return Number.isInteger(entryId) && entryId > 0 ? entryId : null
}

export function parsePositiveInt(value: unknown): number | null {
  if (typeof value === 'number')
    return Number.isInteger(value) && value > 0 ? value : null
  if (typeof value === 'string' && value.trim()) {
    const num = Number(value.trim())
    return Number.isInteger(num) && num > 0 ? num : null
  }
  return null
}

export function parseCmsProjectContextId(context?: EditorSourceContext | null): number | null {
  if (!context || context.sourceId !== CMS_PROJECT_SOURCE_ID)
    return null
  return parsePositiveInt(context.contextId)
}

export function parseCmsProjectIdFromMeta(executionMeta?: Record<string, unknown>): number | null {
  if (!executionMeta)
    return null

  const explicit = parsePositiveInt(executionMeta.cmsProjectId)
  if (explicit !== null)
    return explicit

  if (executionMeta.sourceId === CMS_PROJECT_SOURCE_ID)
    return parsePositiveInt(executionMeta.contextId)

  return null
}

function collectRevisionIdsFromNodes(nodes: unknown[], out: Set<number>): void {
  for (const entry of nodes) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry))
      continue

    const node = entry as Record<string, unknown>

    if (
      node.type === 'ids_checker'
      && node.settings
      && typeof node.settings === 'object'
      && !Array.isArray(node.settings)
    ) {
      const idsFile = (node.settings as Record<string, unknown>).ids_file
      if (typeof idsFile === 'string') {
        const parsed = parseCmsRevisionRef(idsFile)
        if (parsed)
          out.add(parsed.revisionId)
      }
    }

    if (
      node.subworkflow
      && typeof node.subworkflow === 'object'
      && !Array.isArray(node.subworkflow)
    ) {
      const subNodes = (node.subworkflow as Record<string, unknown>).nodes
      if (Array.isArray(subNodes))
        collectRevisionIdsFromNodes(subNodes, out)
    }
  }
}

export function extractCmsRevisionIdsFromWorkflow(workflow: WorkflowPayload): number[] {
  const found = new Set<number>()

  if (Array.isArray(workflow.files)) {
    for (const entry of workflow.files) {
      if (!entry || typeof entry !== 'object' || Array.isArray(entry))
        continue
      const filePath = (entry as Record<string, unknown>).path
      if (typeof filePath === 'string') {
        const parsed = parseCmsRevisionRef(filePath)
        if (parsed)
          found.add(parsed.revisionId)
      }
    }
  }

  if (Array.isArray(workflow.nodes)) {
    collectRevisionIdsFromNodes(workflow.nodes, found)
  }

  return Array.from(found)
}
