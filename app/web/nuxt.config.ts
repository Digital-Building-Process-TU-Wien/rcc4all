// https://nuxt.com/docs/api/configuration/nuxt-config
export default defineNuxtConfig({
  extends: ['./cms-layer'],
  compatibilityDate: '2025-07-15',
  devtools: { enabled: false },
  runtimeConfig: {
    cmsDbUrl: '',
    cmsUploadDir: '',
    cmsSessionTtlDays: 7,
    public: {
      cmsEnabled: false,
    },
  },
  css: ['~/assets/css/main.css'],
  modules: ['@nuxt/eslint', '@nuxt/fonts', '@nuxt/ui', '@pinia/nuxt', '@nuxtjs/i18n'],
  ui: {
    colorMode: false,
    prose: true,
  },
  i18n: {
    strategy: 'no_prefix',
    langDir: 'locales',
    defaultLocale: 'en',
    locales: [
      { code: 'en', name: 'English', files: ['en/app.json', 'en/nodes.json'] },
      { code: 'de', name: 'Deutsch', files: ['de/app.json', 'de/nodes.json'] },
    ],
    detectBrowserLanguage: {
      useCookie: true,
      cookieKey: 'content-locale',
      alwaysRedirect: false,
      redirectOn: 'root',
      fallbackLocale: 'en',
    },
  },
  eslint: {
    config: {
      standalone: false,
    },
  },
  components: [
    {
      path: '~/components',
      pathPrefix: false,
    },
  ],
  devServer: {
    port: 3001,
  },
  vite: {
    optimizeDeps: {
      entries: [
        'pages/**/*.vue',
      ],
    },
  },
})
