interface HttpErrorShape {
  statusCode?: number
  statusMessage?: string
  message?: string
  data?: {
    statusMessage?: string
    message?: string
  }
}

type TranslateFn = (key: string, params?: Record<string, unknown>) => string

export function extractCmsErrorRawMessage(error: unknown): string {
  if (!error || typeof error !== 'object')
    return ''
  const candidate = error as HttpErrorShape
  return (
    candidate.data?.statusMessage
    || candidate.data?.message
    || candidate.statusMessage
    || candidate.message
    || ''
  )
}

const EXACT_MESSAGE_KEYS: Record<string, string> = {
  'Invalid email or password': 'auth.invalidCredentials',
  'Authentication required': 'cms.errors.authRequired',
  'Project not found': 'cms.errors.projectNotFound',
  'Group not found': 'cms.errors.groupNotFound',
  'Parent group not found': 'cms.errors.groupNotFound',
  'Target parent group not found': 'cms.errors.groupNotFound',
  'Target group not found': 'cms.errors.groupNotFound',
  'Source group not found': 'cms.errors.groupNotFound',
  'User not found': 'cms.errors.userNotFound',
  'File revision not found': 'cms.errors.fileNotFound',
  'File content not found on storage': 'cms.errors.fileContentNotFound',
  'Template not found': 'cms.errors.templateNotFound',
  'A user with this email already exists': 'cms.errors.emailExists',
  'Current password is incorrect': 'account.currentPasswordIncorrect',
  'Current password is required to set a new password': 'account.currentPasswordRequired',
  'Super-admins already have access to every group and cannot be added as members': 'cms.errors.superAdminMembership',
  'Only workflow files can be saved as templates': 'cms.errors.onlyWorkflowFiles',
  'Only workflow files can be copied': 'cms.errors.onlyWorkflowFiles',
  'Workflow file is not valid JSON': 'cms.errors.invalidWorkflow',
  'File is not a valid workflow': 'cms.errors.invalidWorkflow',
  'Provide a workflow or a source revision': 'cms.errors.templateSourceRequired',
  'Provide a workflow or a source revision.': 'cms.errors.templateSourceRequired',
  'Workflow file is too large to save as a template': 'cms.errors.templateTooLarge',
  'File exceeds maximum allowed size': 'cms.errors.fileTooLarge',
  'Uploaded file exceeds maximum allowed size': 'cms.errors.fileTooLarge',
  'File cannot be empty': 'cms.errors.fileEmpty',
  'Invalid filename': 'cms.errors.invalidFilename',
  'Cannot delete the last super-admin': 'cms.errors.lastSuperAdmin',
  'Cannot remove the super-admin role from the last super-admin': 'cms.errors.lastSuperAdmin',
  'Deleted projects must be restored before modification': 'cms.errors.projectInTrash',
  'A group cannot be its own parent': 'cms.errors.groupSelfParent',
  'Cannot move a group into one of its own descendants': 'cms.errors.groupMoveIntoDescendant',
  'Cannot move subgroups into a descendant of the source group': 'cms.errors.groupMoveIntoDescendant',
  'Target group must be different from the source group': 'cms.errors.groupReassignSame',
  'Group cannot be deleted while it still contains subgroups or projects': 'cms.errors.groupNotEmpty',
  'You can only delete your own templates': 'cms.errors.ownTemplateOnly',
  'You can only use your own templates': 'cms.errors.ownTemplateOnly',
  'Use the account endpoint with your current password to change your own password': 'cms.errors.changeOwnPasswordViaAccount',
  'Invalid request payload': 'cms.errors.invalidRequest',
  'Workflow JSON is required': 'cms.errors.invalidRequest',
}

const QUOTED_NAME_RE = /"([^"]+)"/

const PREFIX_MESSAGE_KEYS: Array<[string, string]> = [
  ['You are not allowed', 'cms.errors.forbidden'],
  ['You cannot', 'cms.errors.forbidden'],
  ['You can only', 'cms.errors.forbidden'],
  ['Only super-admins', 'cms.errors.forbidden'],
  ['Only super admin', 'cms.errors.forbidden'],
  ['Group admins cannot', 'cms.errors.forbidden'],
  ['Regular users cannot', 'cms.errors.forbidden'],
  ['You must be allowed', 'cms.errors.forbidden'],
  ['One or more user IDs do not exist', 'cms.errors.userNotFound'],
  ['One or more referenced file revisions do not exist', 'cms.errors.fileNotFound'],
  ['A group named', 'cms.errors.groupExists'],
  ['Entry "', 'cms.errors.entryTypeConflict'],
  ['A workflow named', 'workflowFiles.conflict'],
  ['Invalid input', 'cms.errors.invalidRequest'],
  ['Maximum group nesting depth', 'cms.errors.maxGroupDepth'],
]

function translateKey(t: TranslateFn, key: string, params?: Record<string, unknown>): string {
  try {
    const result = t(key, params)
    return result && result !== key ? result : ''
  }
  catch {
    return ''
  }
}

/**
 * Turns a CMS HTTP error into a localized, human-readable message.
 * Known server messages and permission denials are mapped to i18n keys so no
 * raw English backend text leaks into the German UI.
 */
export function localizedCmsError(
  error: unknown,
  fallback: string,
  t: TranslateFn,
): string {
  const raw = extractCmsErrorRawMessage(error).trim()
  if (!raw)
    return fallback

  const exactKey = EXACT_MESSAGE_KEYS[raw]
  if (exactKey) {
    const translated = translateKey(t, exactKey)
    if (translated)
      return translated
  }

  for (const [prefix, key] of PREFIX_MESSAGE_KEYS) {
    if (!raw.startsWith(prefix))
      continue
    const translated = translateKey(t, key)
    if (!translated)
      continue
    if (key === 'cms.errors.groupExists' || key === 'cms.errors.entryTypeConflict' || key === 'workflowFiles.conflict') {
      const nameMatch = raw.match(QUOTED_NAME_RE)
      if (nameMatch?.[1])
        return `${translated}: ${nameMatch[1]}`
    }
    return translated
  }

  // Never leak raw English backend or transport messages into the localized UI.
  return fallback
}
