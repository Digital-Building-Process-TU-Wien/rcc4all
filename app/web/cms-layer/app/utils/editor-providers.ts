import type { WorkflowDirectoryEntry, WorkflowPayload } from '#shared/types/workflow-files'
import type { CmsFileEntryDto, CmsFileType } from '../../shared/types/cms'
import { isWorkflowPayload } from '#shared/types/workflow-files'
import { sanitizeUploadFilename } from '../../shared/utils/cms-refs'

export interface EditorFileItem {
  key: string
  ref: string
  label: string
  hash?: string
  subtitle?: string
  cmsRevisionId?: number
  revisionNumber?: number
  fileSize?: number
  createdAt?: string
}

export interface WorkflowBrowserEntry {
  ref: string
  name: string
  modifiedAt?: string
  subtitle?: string
}

export interface WorkflowBrowserListing {
  dir: string
  parent: string | null
  directories: WorkflowDirectoryEntry[]
  files: WorkflowBrowserEntry[]
}

function resolvePlainWorkflowFilename(
  entryKey: string,
  revisionFilename: string,
  expectedExt: string,
): string {
  const safeKey = sanitizeUploadFilename(entryKey)
  if (safeKey && safeKey.toLowerCase().endsWith(expectedExt))
    return safeKey
  return sanitizeUploadFilename(revisionFilename) || safeKey || revisionFilename
}

function mapEntriesToFileItems(
  entries: CmsFileEntryDto[],
  kind: 'ifc' | 'ids',
): EditorFileItem[] {
  const expectedExt = kind === 'ifc' ? '.ifc' : '.ids'
  const items: EditorFileItem[] = []
  for (const entry of entries) {
    const revisions = entry.revisions && entry.revisions.length > 0
      ? entry.revisions
      : (entry.latestRevision ? [entry.latestRevision] : [])

    for (const rev of revisions) {
      const plainFilename = resolvePlainWorkflowFilename(entry.entryKey, rev.filename, expectedExt)
      items.push({
        key: String(rev.id),
        ref: plainFilename,
        label: entry.entryKey,
        hash: rev.sha256,
        subtitle: rev.filename !== entry.entryKey ? rev.filename : undefined,
        cmsRevisionId: rev.id,
        revisionNumber: rev.revisionNumber,
        fileSize: rev.filesize,
        createdAt: rev.createdAt,
      })
    }
  }
  return items.sort((a, b) => (b.createdAt ?? '').localeCompare(a.createdAt ?? ''))
}

export async function listCmsEditorFiles(
  projectId: number,
  kind: 'ifc' | 'ids',
): Promise<EditorFileItem[]> {
  const type: CmsFileType = kind === 'ifc' ? 'IFC' : 'IDS'
  const entries = await cmsApi.listProjectFiles(projectId, { type })
  return mapEntriesToFileItems(entries, kind)
}

export async function listCmsWorkflowFiles(
  projectId: number,
  latestOnly = false,
): Promise<WorkflowBrowserListing> {
  const entries = await cmsApi.listProjectFiles(projectId, { type: 'Workflow JSON' })
  const files: WorkflowBrowserEntry[] = []
  const revisionSubtitle = (revisionNumber: number, filename: string, entryKey: string) =>
    filename === entryKey ? `Rev ${revisionNumber}` : `Rev ${revisionNumber} · ${filename}`

  for (const entry of entries) {
    if (latestOnly) {
      const latest = entry.latestRevision ?? entry.revisions?.[0]
      if (!latest)
        continue
      files.push({
        ref: String(latest.id),
        name: entry.entryKey,
        modifiedAt: latest.createdAt,
        subtitle: revisionSubtitle(latest.revisionNumber, latest.filename, entry.entryKey),
      })
      continue
    }

    const revisions = entry.revisions && entry.revisions.length > 0
      ? entry.revisions
      : (entry.latestRevision ? [entry.latestRevision] : [])

    for (const rev of revisions) {
      files.push({
        ref: String(rev.id),
        name: entry.entryKey,
        modifiedAt: rev.createdAt,
        subtitle: revisionSubtitle(rev.revisionNumber, rev.filename, entry.entryKey),
      })
    }
  }

  return {
    dir: '',
    parent: null,
    directories: [],
    files,
  }
}

export async function loadCmsWorkflowFile(
  projectId: number | null,
  revisionId: number,
): Promise<{ ref: string, label: string, workflow: WorkflowPayload }> {
  let label = `workflow-${revisionId}.json`
  if (projectId !== null) {
    const entries = await cmsApi.listProjectFiles(projectId, { type: 'Workflow JSON' })
    const match = entries.find(entry =>
      entry.latestRevisionId === revisionId
      || entry.revisions?.some(rev => rev.id === revisionId),
    )
    if (match)
      label = match.entryKey
  }

  const rawText = await $fetch<string>(cmsApi.getFileRevisionDownloadUrl(revisionId), {
    responseType: 'text',
  })
  const parsed: unknown = JSON.parse(rawText)
  if (!isWorkflowPayload(parsed)) {
    throw new Error('Selected CMS file is not a valid workflow JSON document')
  }

  return {
    ref: String(revisionId),
    label,
    workflow: parsed,
  }
}

export async function saveCmsWorkflowFile(
  projectId: number,
  entryKey: string,
  workflow: { files?: unknown[], nodes?: unknown[], edges?: unknown[] },
): Promise<{ ref: string, label: string, revisionNumber: number, revisionId: number }> {
  const saved = await cmsApi.saveProjectWorkflowJson(projectId, {
    entryKey,
    filename: entryKey,
    workflow: {
      files: workflow.files ?? [],
      nodes: workflow.nodes ?? [],
      edges: workflow.edges ?? [],
    },
  })
  return {
    ref: String(saved.revision.id),
    label: saved.entry.entryKey,
    revisionNumber: saved.revision.revisionNumber,
    revisionId: saved.revision.id,
  }
}
