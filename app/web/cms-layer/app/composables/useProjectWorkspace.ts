import type { InjectionKey, Ref } from 'vue'
import type {
  CmsFileEntryDto,
  CmsGroupDto,
  CmsProjectDto,
  CmsWorkflowRunDto,
} from '../../shared/types/cms'

export interface ProjectWorkspaceContext {
  projectId: Ref<number>
  project: Ref<CmsProjectDto | null>
  files: Ref<CmsFileEntryDto[]>
  runs: Ref<CmsWorkflowRunDto[]>
  groups: Ref<CmsGroupDto[]>
  isLoading: Ref<boolean>
  loadError: Ref<string>
  reloadAll: () => Promise<void>
  reloadFiles: () => Promise<void>
  reloadRuns: () => Promise<void>
  reloadProject: () => Promise<void>
  setProject: (project: CmsProjectDto) => void
}

export const PROJECT_WORKSPACE_KEY: InjectionKey<ProjectWorkspaceContext> = Symbol('cms-project-workspace')

export function useProjectWorkspaceContext(): ProjectWorkspaceContext {
  const context = inject(PROJECT_WORKSPACE_KEY)
  if (!context)
    throw new Error('Project workspace context is not provided')
  return context
}
