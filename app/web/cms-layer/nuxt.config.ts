import { fileURLToPath } from 'node:url'

export default defineNuxtConfig({
  components: [
    {
      path: fileURLToPath(new URL('./app/components', import.meta.url)),
      pathPrefix: false,
    },
  ],
  runtimeConfig: {
    cmsEnabled: false,
    cmsDbUrl: '',
    cmsUploadDir: '',
    cmsSessionTtlDays: 7,
    public: {
      cmsEnabled: false,
    },
  },
})
