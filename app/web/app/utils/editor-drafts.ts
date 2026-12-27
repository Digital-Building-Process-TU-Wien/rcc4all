export interface EditorDraftRecord {
  version: 1
  savedAt: string
  workflow: unknown
  activeWorkflowPath: string | null
  activeWorkflowSource: 'local' | 'cms' | 'browser' | null
  activeWorkflowRevisionId: number | null
  cmsRevisionIds: Record<string, number>
  cmsRevisionInfo: Record<string, { number: number, createdAt: string }>
}

export interface DraftKeyInput {
  userId?: number | null
  projectId?: number | null
  workflowRevisionId?: number | null
  localPath?: string | null
}

const DRAFT_PREFIX = 'rcc4all:editor-draft:v1'

export function buildDraftKey(input: DraftKeyInput): string {
  const user = input.userId ? `u${input.userId}` : 'anon'
  if (input.projectId) {
    const workflow = input.workflowRevisionId ? `w${input.workflowRevisionId}` : 'wnew'
    return `${DRAFT_PREFIX}:${user}:p${input.projectId}:${workflow}`
  }
  if (input.localPath) {
    return `${DRAFT_PREFIX}:${user}:local:${encodeURIComponent(input.localPath)}`
  }
  return `${DRAFT_PREFIX}:${user}:scratch`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

export function workflowHasContent(workflow: unknown): boolean {
  if (!isRecord(workflow))
    return false
  const nodes = Array.isArray(workflow.nodes) ? workflow.nodes : []
  const edges = Array.isArray(workflow.edges) ? workflow.edges : []
  return nodes.length > 0 || edges.length > 0
}

export function loadEditorDraft(storage: Storage, key: string): EditorDraftRecord | null {
  let raw: string | null
  try {
    raw = storage.getItem(key)
  }
  catch {
    return null
  }
  if (!raw)
    return null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!isRecord(parsed) || parsed.version !== 1)
      return null
    if (typeof parsed.savedAt !== 'string' || !workflowHasContent(parsed.workflow))
      return null
    const source = parsed.activeWorkflowSource
    if (source !== 'local' && source !== 'cms' && source !== 'browser' && source !== null)
      return null
    return {
      version: 1,
      savedAt: parsed.savedAt,
      workflow: parsed.workflow,
      activeWorkflowPath: typeof parsed.activeWorkflowPath === 'string' ? parsed.activeWorkflowPath : null,
      activeWorkflowSource: source,
      activeWorkflowRevisionId: typeof parsed.activeWorkflowRevisionId === 'number'
        ? parsed.activeWorkflowRevisionId
        : null,
      cmsRevisionIds: isRecord(parsed.cmsRevisionIds)
        ? Object.fromEntries(
            Object.entries(parsed.cmsRevisionIds).filter((entry): entry is [string, number] => typeof entry[1] === 'number'),
          )
        : {},
      cmsRevisionInfo: isRecord(parsed.cmsRevisionInfo)
        ? Object.fromEntries(
            Object.entries(parsed.cmsRevisionInfo).filter((entry): entry is [string, { number: number, createdAt: string }] => {
              const value = entry[1]
              return isRecord(value) && typeof value.number === 'number' && typeof value.createdAt === 'string'
            }),
          )
        : {},
    }
  }
  catch {
    return null
  }
}

export function saveEditorDraft(storage: Storage, key: string, draft: EditorDraftRecord): void {
  try {
    storage.setItem(key, JSON.stringify(draft))
  }
  catch {
    // Quota or privacy mode: drafts are best-effort only.
  }
}

export function clearEditorDraft(storage: Storage | null | undefined, key: string | null | undefined): void {
  if (!storage || !key)
    return
  try {
    storage.removeItem(key)
  }
  catch {
    // Ignore unavailable storage.
  }
}
