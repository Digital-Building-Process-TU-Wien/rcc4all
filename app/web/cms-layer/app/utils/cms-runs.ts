import type {
  CmsFileEntryDto,
  CmsFileRevisionDto,
  CmsWorkflowRunDto,
} from '../../shared/types/cms'

export interface IndexedRevision {
  entry: CmsFileEntryDto
  revision: CmsFileRevisionDto
}

export function buildRevisionIndex(entries: CmsFileEntryDto[]): Map<number, IndexedRevision> {
  const map = new Map<number, IndexedRevision>()
  for (const entry of entries) {
    const revisions = entry.revisions?.length
      ? entry.revisions
      : (entry.latestRevision ? [entry.latestRevision] : [])
    for (const revision of revisions)
      map.set(revision.id, { entry, revision })
  }
  return map
}

/**
 * Resolves which workflow revision produced a run. Prefers the explicit
 * `workflowRevisionId`; falls back to filename matching for older runs.
 */
export function findWorkflowRevisionIdForRun(
  run: CmsWorkflowRunDto,
  entries: CmsFileEntryDto[],
): number | null {
  if (run.workflowRevisionId) {
    for (const entry of entries) {
      if (entry.revisions?.some(revision => revision.id === run.workflowRevisionId))
        return run.workflowRevisionId
      if (entry.latestRevision?.id === run.workflowRevisionId)
        return run.workflowRevisionId
    }
  }

  const workflowEntries = entries.filter(entry => entry.type === 'Workflow JSON')
  const match = workflowEntries.find(entry =>
    entry.latestRevision?.filename === run.name
    || entry.entryKey === run.name
    || entry.revisions?.some(revision => revision.filename === run.name),
  )
  const fallbackRevision = match?.latestRevision ?? match?.revisions?.[0]
  return fallbackRevision?.id ?? null
}
