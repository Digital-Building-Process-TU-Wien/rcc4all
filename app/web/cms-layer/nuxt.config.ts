export default defineNuxtConfig({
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
