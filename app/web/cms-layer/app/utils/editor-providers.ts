import type {
  EditorFileDescriptor,
  EditorFileKind,
  EditorFileSource,
  WorkflowDocument,
  WorkflowSourceEntry,
  WorkflowStorageProvider,
} from '../../../shared/contracts/editor-sources'
import type { CmsFileEntryDto, CmsFileType } from '../../shared/types/cms'
import type { CmsBackendAdapter } from '../adapters/cms-adapter'
import { sanitizeUploadFilename } from '#shared/utils/local-upload-ref'
import {
  buildCmsRevisionRef,
  CMS_PROJECT_SOURCE_ID,
  parseCmsEntryRef,
  parseCmsProjectContextId,
  parseCmsRevisionRef,
} from '../../shared/utils/cms-refs'

function formatFileSize(bytes: number): string {
  if (bytes < 1024)
    return `${bytes} B`
  if (bytes < 1024 * 1024)
    return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function mapEditorKindToCmsFileType(kind: EditorFileKind): CmsFileType {
  return kind === 'ifc' ? 'IFC' : 'IDS'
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

function mapEntriesToFileDescriptors(
  entries: CmsFileEntryDto[],
  kind: EditorFileKind,
): EditorFileDescriptor[] {
  const expectedExt = kind === 'ifc' ? '.ifc' : '.ids'
  const descriptors: EditorFileDescriptor[] = []
  for (const entry of entries) {
    const revisions = entry.revisions && entry.revisions.length > 0
      ? entry.revisions
      : (entry.latestRevision ? [entry.latestRevision] : [])

    for (const rev of revisions) {
      const isLatest = rev.id === entry.latestRevisionId
      const plainFilename = resolvePlainWorkflowFilename(entry.entryKey, rev.filename, expectedExt)
      descriptors.push({
        id: `cms-rev:${rev.id}`,
        ref: plainFilename,
        label: isLatest
          ? entry.entryKey
          : `${entry.entryKey} (Rev ${rev.revisionNumber})`,
        hash: rev.sha256,
        subtitle: `Rev ${rev.revisionNumber} · ${rev.filename} · ${formatFileSize(rev.filesize)}`,
        executionBinding: {
          cmsRevisionId: rev.id,
        },
      })
    }
  }
  return descriptors
}

function mapEntriesToWorkflowListing(
  entries: CmsFileEntryDto[],
  latestOnly = false,
): WorkflowSourceEntry[] {
  const files: WorkflowSourceEntry[] = []
  for (const entry of entries) {
    if (latestOnly) {
      const latest = entry.latestRevision ?? entry.revisions?.[0]
      if (!latest)
        continue
      files.push({
        ref: buildCmsRevisionRef(latest.id, latest.filename),
        name: entry.entryKey,
        modifiedAt: latest.createdAt,
        subtitle: `Rev ${latest.revisionNumber} · ${latest.filename}`,
      })
      continue
    }

    const revisions = entry.revisions && entry.revisions.length > 0
      ? entry.revisions
      : (entry.latestRevision ? [entry.latestRevision] : [])

    for (const rev of revisions) {
      files.push({
        ref: buildCmsRevisionRef(rev.id, rev.filename),
        name: entry.entryKey,
        modifiedAt: rev.createdAt,
        subtitle: `Rev ${rev.revisionNumber} · ${rev.filename}`,
      })
    }
  }
  return files
}

function isWorkflowDocument(value: unknown): value is WorkflowDocument {
  if (!value || typeof value !== 'object' || Array.isArray(value))
    return false
  const candidate = value as Record<string, unknown>
  return Array.isArray(candidate.nodes) && Array.isArray(candidate.edges)
}

export function createCmsProjectFileSource(
  adapter: Pick<CmsBackendAdapter, 'listProjectFiles'>,
  isEnabled: () => boolean,
): EditorFileSource {
  return {
    id: CMS_PROJECT_SOURCE_ID,
    labelKey: 'editorSources.cmsProject',
    icon: 'i-lucide-folder-kanban',
    kinds: ['ifc', 'ids'],
    priority: 20,
    isAvailable: context => isEnabled() && parseCmsProjectContextId(context) !== null,
    async listFiles(kind, context) {
      const projectId = parseCmsProjectContextId(context)
      if (projectId === null)
        return []
      const entries = await adapter.listProjectFiles(projectId, {
        type: mapEditorKindToCmsFileType(kind),
      })
      return mapEntriesToFileDescriptors(entries, kind)
    },
  }
}

export function createCmsProjectWorkflowProvider(
  adapter: Pick<
    CmsBackendAdapter,
    'listProjectFiles' | 'saveProjectWorkflowJson' | 'getFileRevisionDownloadUrl'
  >,
  isEnabled: () => boolean,
): WorkflowStorageProvider {
  return {
    id: CMS_PROJECT_SOURCE_ID,
    labelKey: 'editorSources.cmsProjectWorkflows',
    icon: 'i-lucide-folder-kanban',
    mode: 'browse',
    priority: 20,
    supportsDirectories: false,
    versioned: true,
    isAvailable: context => isEnabled() && parseCmsProjectContextId(context) !== null,
    async list(_dir, context, options) {
      const projectId = parseCmsProjectContextId(context)
      if (projectId === null) {
        return {
          dir: '',
          parent: null,
          directories: [],
          files: [],
        }
      }
      const entries = await adapter.listProjectFiles(projectId, { type: 'Workflow JSON' })
      return {
        dir: '',
        parent: null,
        directories: [],
        files: mapEntriesToWorkflowListing(entries, options?.latestOnly === true),
      }
    },
    async load(ref, context) {
      let revisionId: number | null = null
      let label = ref

      const parsedRev = parseCmsRevisionRef(ref)
      if (parsedRev) {
        revisionId = parsedRev.revisionId
        label = parsedRev.filename || `CMS Rev #${parsedRev.revisionId}`
      }
      else {
        const entryId = parseCmsEntryRef(ref)
        const projectId = parseCmsProjectContextId(context)
        if (entryId !== null && projectId !== null) {
          const entries = await adapter.listProjectFiles(projectId, { type: 'Workflow JSON' })
          const match = entries.find(entry => entry.id === entryId)
          if (match?.latestRevision) {
            revisionId = match.latestRevision.id
            label = match.entryKey
          }
        }
      }

      if (revisionId === null) {
        throw new Error(`Invalid CMS workflow reference: ${ref}`)
      }

      const url = adapter.getFileRevisionDownloadUrl(revisionId)
      const rawText = await $fetch<string>(url, { responseType: 'text' })
      const parsed: unknown = JSON.parse(rawText)
      if (!isWorkflowDocument(parsed)) {
        throw new Error('Selected CMS file is not a valid workflow JSON document')
      }

      return {
        ref: buildCmsRevisionRef(revisionId, label),
        label,
        workflow: parsed,
      }
    },
    async save({ ref, workflow, context }) {
      const projectId = parseCmsProjectContextId(context)
      if (projectId === null) {
        throw new Error('No active CMS project context selected')
      }
      const saved = await adapter.saveProjectWorkflowJson(projectId, {
        entryKey: ref,
        filename: ref,
        workflow: {
          files: workflow.files ?? [],
          nodes: workflow.nodes ?? [],
          edges: workflow.edges ?? [],
        },
      })
      return {
        ref: buildCmsRevisionRef(saved.revision.id, saved.revision.filename),
        label: saved.entry.entryKey,
        revisionNumber: saved.revision.revisionNumber,
      }
    },
  }
}
