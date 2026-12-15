import {
  registerExecutionResultSink,
  registerExecutionWorkdirStager,
} from '../../../server/utils/execution-registry'
import {
  createCmsExecutionResultSink,
  createCmsExecutionWorkdirStager,
} from '../utils/execution-hooks'

/**
 * Registers CMS execution hooks into the core execution registry.
 * Both hooks check `isCmsEnabled()` lazily at invocation time so disabling
 * the CMS guarantees zero SQLite initialization or disk writes.
 */
export default defineNitroPlugin(() => {
  registerExecutionWorkdirStager(createCmsExecutionWorkdirStager())
  registerExecutionResultSink(createCmsExecutionResultSink())
})
