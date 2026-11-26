import process from 'node:process'
import { defineConfig } from 'drizzle-kit'

export default defineConfig({
  dialect: 'sqlite',
  schema: './cms-layer/server/db/schema.ts',
  out: './cms-layer/server/db/migrations',
  dbCredentials: {
    url: process.env.NUXT_CMS_DB_URL || 'file:./.cms-data/cms.db',
  },
})
