export interface WorkflowDocument {
  files?: unknown[]
  nodes?: unknown[]
  edges?: unknown[]
}

export type EditorFileKind = 'ifc' | 'ids'

/**
 * Opaque workspace/source context carried by the node editor (for example,
 * populated from `/node-demo?source=<id>&context=<id>`). Core editor modules
 * never interpret `contextId` or `meta` directly.
 */
export interface EditorSourceContext {
  sourceId: string
  contextId: string
  label?: string
  meta?: Record<string, unknown>
}

export interface EditorFileDescriptor {
  /** Optional unique UI key when multiple items share the same plain filename (e.g. CMS revisions). */
  id?: string
  /** Plain relative file path stored in workflow JSON (`files[].path` or `ids_file`). */
  ref: string
  /** Human-readable display label shown in the UI. */
  label: string
  /** Optional precomputed SHA-256 hex digest. */
  hash?: string
  /** Optional secondary info (e.g. `.dev-files`, `Rev 3 · 12 MB`, or `Uploaded`). */
  subtitle?: string
  /**
   * Optional execution-only binding (e.g. `{ cmsRevisionId: 42 }` or `{ localUploadToken: '...' }`)
   * passed in `executionMeta` to help the server stage the exact file into the runner workdir.
   * Never written into the workflow JSON.
   */
  executionBinding?: Record<string, unknown>
}

export interface EditorFileSource {
  id: string
  labelKey: string
  icon: string
  kinds: EditorFileKind[]
  /** Higher values appear earlier in the source selector. */
  priority?: number
  isAvailable: (context?: EditorSourceContext | null) => boolean
  listFiles?: (kind: EditorFileKind, context?: EditorSourceContext | null) => Promise<EditorFileDescriptor[]>
  hashFile?: (ref: string, context?: EditorSourceContext | null) => Promise<string>
  uploadLocalFile?: (kind: EditorFileKind, file: File, context?: EditorSourceContext | null) => Promise<EditorFileDescriptor>
  /** Optional pretty-formatter for stored references originating from this source. */
  formatRefLabel?: (ref: string) => string | null
}

export interface WorkflowSourceDirectory {
  name: string
  path: string
}

export interface WorkflowSourceEntry {
  ref: string
  name: string
  modifiedAt?: string
  subtitle?: string
}

export interface WorkflowSourceListing {
  dir: string
  parent: string | null
  directories: WorkflowSourceDirectory[]
  files: WorkflowSourceEntry[]
}

export interface LoadedWorkflowSource {
  ref: string
  label: string
  workflow: WorkflowDocument
}

export interface SaveWorkflowSourceRequest {
  ref: string
  workflow: WorkflowDocument
  overwrite?: boolean
  context?: EditorSourceContext | null
}

export interface SavedWorkflowSource {
  ref: string
  label: string
  /** Optional revision number when saved to a versioned backend (e.g. CMS). */
  revisionNumber?: number
}

export interface WorkflowListOptions {
  /** When true, versioned backends should return only the latest entry per logical file (e.g. for Save). */
  latestOnly?: boolean
}

export interface WorkflowStorageProvider {
  id: string
  labelKey: string
  icon: string
  mode: 'browse' | 'browser-file'
  /** Higher values appear earlier in the storage provider selector. */
  priority?: number
  supportsDirectories?: boolean
  /** True when saving to an existing entry creates a new immutable revision rather than overwriting. */
  versioned?: boolean
  defaultDir?: string
  rootLabel?: string
  isAvailable: (context?: EditorSourceContext | null) => boolean
  list?: (
    dir: string,
    context?: EditorSourceContext | null,
    options?: WorkflowListOptions,
  ) => Promise<WorkflowSourceListing>
  load?: (ref: string, context?: EditorSourceContext | null) => Promise<LoadedWorkflowSource>
  save?: (request: SaveWorkflowSourceRequest) => Promise<SavedWorkflowSource>
}
