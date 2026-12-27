export const BCF_PLACEHOLDER_PROJECT = 'Default Project'
export const BCF_PLACEHOLDER_AUTHOR = 'Default Author'
export const BCF_PLACEHOLDER_FILENAME = 'check-results.bcf'

const PATH_SPLIT_RE = /[\\/]/
const JSON_EXT_RE = /\.json$/i
const BCF_EXT_RE = /\.bcf$/i
const UNSAFE_FILENAME_RE = /[^\w.-]+/g
const EDGE_DASH_RE = /^-+|-+$/g

export interface BcfContextDefaults {
  projectName: string
  author: string
  filename: string
}

export function sanitizeBcfFilename(value: string | undefined | null): string {
  const base = (value ?? '')
    .split(PATH_SPLIT_RE)
    .pop()
    ?.replace(JSON_EXT_RE, '')
    .replace(BCF_EXT_RE, '')
    .trim()
  const cleaned = (base ?? '')
    .replace(UNSAFE_FILENAME_RE, '-')
    .replace(EDGE_DASH_RE, '')
  return cleaned ? `${cleaned}.bcf` : BCF_PLACEHOLDER_FILENAME
}

export function resolveBcfContextDefaults(input: {
  projectTitle?: string | null
  userName?: string | null
  userEmail?: string | null
  workflowPath?: string | null
}): BcfContextDefaults {
  const projectName = input.projectTitle?.trim() || BCF_PLACEHOLDER_PROJECT
  const author = input.userName?.trim() || input.userEmail?.trim() || BCF_PLACEHOLDER_AUTHOR
  const filename = input.workflowPath?.trim()
    ? sanitizeBcfFilename(input.workflowPath)
    : projectName !== BCF_PLACEHOLDER_PROJECT
      ? sanitizeBcfFilename(projectName)
      : BCF_PLACEHOLDER_FILENAME
  return { projectName, author, filename }
}

export function isPlaceholderBcfProject(value: unknown): boolean {
  return typeof value !== 'string' || !value.trim() || value.trim() === BCF_PLACEHOLDER_PROJECT
}

export function isPlaceholderBcfAuthor(value: unknown): boolean {
  return typeof value !== 'string' || !value.trim() || value.trim() === BCF_PLACEHOLDER_AUTHOR
}

export function isPlaceholderBcfFilename(value: unknown): boolean {
  return typeof value !== 'string' || !value.trim() || value.trim() === BCF_PLACEHOLDER_FILENAME
}

interface BcfWorkflowNode {
  type?: string
  settings?: Record<string, unknown>
  data?: {
    nodeName?: string
    settings?: Record<string, unknown>
  }
}

/**
 * Replace untouched BCF defaults in a workflow payload with project/user context.
 * Explicit user settings stay untouched. Accepts both serialized workflow nodes
 * (`settings` at the top level) and editor node shapes (`data.settings`).
 */
export function applyBcfContextToWorkflow<T extends { nodes?: unknown[] }>(
  workflow: T,
  defaults: BcfContextDefaults,
): T {
  if (!Array.isArray(workflow.nodes))
    return workflow

  for (const rawNode of workflow.nodes) {
    if (!rawNode || typeof rawNode !== 'object')
      continue
    const node = rawNode as BcfWorkflowNode
    const nodeName = node.data?.nodeName ?? node.type
    if (nodeName !== 'bcf_output')
      continue
    const settings = node.data?.settings ?? node.settings
    if (!settings)
      continue
    if (isPlaceholderBcfProject(settings.project_name))
      settings.project_name = defaults.projectName
    if (isPlaceholderBcfAuthor(settings.author))
      settings.author = defaults.author
    if (isPlaceholderBcfFilename(settings.output_filename))
      settings.output_filename = defaults.filename
    if (!settings.included_elements)
      settings.included_elements = 'failed'
    if (!settings.mode)
      settings.mode = 'auto'
  }
  return workflow
}
