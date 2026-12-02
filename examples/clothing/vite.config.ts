import { defineConfig } from 'vite'

export default defineConfig({
  cacheDir: '../../node_modules/.vite/clothing',
  optimizeDeps: { include: ['react', 'react-dom/client', 'react/jsx-dev-runtime'] },
  server: {
    proxy: {
      '/api': {
        target: process.env.INTERNAL_API_URL ?? 'http://127.0.0.1:8000',
        rewrite: path => path.slice(4),
      },
    },
  },
})
