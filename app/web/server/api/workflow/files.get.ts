import { assertLocalFilesEnabled } from '../../utils/dev-files'
import { listWorkflowDirectory } from '../../utils/workflow-files'

export default defineEventHandler(async (event) => {
  assertLocalFilesEnabled()

  const { dir } = getQuery(event)
  return await listWorkflowDirectory(dir)
})
