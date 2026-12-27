import { cpSync, existsSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const migrationsSource = fileURLToPath(new URL('./server/db/migrations', import.meta.url))

export default defineNuxtConfig({
  components: [
    {
      path: fileURLToPath(new URL('./app/components', import.meta.url)),
      pathPrefix: false,
    },
  ],
  hooks: {
    'nitro:build:public-assets': (nitro) => {
      if (!existsSync(migrationsSource))
        return
      const targetDir = join(nitro.options.output.serverDir, 'migrations')
      cpSync(migrationsSource, targetDir, { recursive: true })
    },
  },
})
