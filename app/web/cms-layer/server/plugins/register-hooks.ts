import {
  registerExecutionFileResolver,
  registerExecutionResultSink,
} from '../../../server/utils/execution-registry'
import {
  createCmsExecutionFileResolver,
  createCmsExecutionResultSink,
} from '../utils/execution-hooks'

/**
 * Registers CMS execution hooks into the core execution registry.
 * Both hooks check `isCmsEnabled()` lazily at invocation time so disabling
 * the CMS guarantees zero SQLite initialization or disk writes.
 */
export default defineNitroPlugin(() => {
  registerExecutionFileResolver(createCmsExecutionFileResolver())
  registerExecutionResultSink(createCmsExecutionResultSink())
})
