function parseFlag(value: unknown): boolean {
  if (typeof value === 'boolean')
    return value
  if (typeof value === 'number')
    return value === 1
  if (typeof value === 'string') {
    const normalized = value.trim().toLowerCase()
    return normalized === 'true' || normalized === '1'
  }
  return false
}

/**
 * Propagates the server's runtime `NUXT_LOCAL_FILES_ENABLED` capability into
 * Nuxt's hydrated state so client-only pages (like `/node-demo`) know whether
 * `.dev-files` endpoints are enabled without rebuilding.
 */
export default defineNuxtPlugin(() => {
  const runtimeConfig = useRuntimeConfig()
  const localFilesEnabled = useState<boolean>('local-files-enabled', () => false)

  if (import.meta.server) {
    localFilesEnabled.value = import.meta.dev
      || parseFlag(runtimeConfig.localFilesEnabled)
      || parseFlag(runtimeConfig.public.localFilesEnabled)
  }
  else if (!localFilesEnabled.value) {
    localFilesEnabled.value = import.meta.dev
      || parseFlag(runtimeConfig.public.localFilesEnabled)
  }
})
