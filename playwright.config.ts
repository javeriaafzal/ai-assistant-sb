import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './evaluations',
  use: { browserName: 'chromium', trace: 'retain-on-failure' },
  workers: 1,
})
