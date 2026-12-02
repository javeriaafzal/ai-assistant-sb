import { defineConfig } from 'vite'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({ cacheDir: '../../node_modules/.vite/widget', optimizeDeps: { include: ['react', 'react-dom/client', 'react/jsx-dev-runtime'] },
  plugins: [tailwindcss(), {
    name: 'tenant-frame-policy',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url ?? '/', 'http://localhost')
        if (!['/', '/index.html'].includes(url.pathname)) {
          if ((req.headers.accept ?? '').includes('text/html')) {
            res.setHeader('Content-Security-Policy', "frame-ancestors 'none'")
          }
          return next()
        }
        const tenant = url.searchParams.get('business') ?? ''
        let policy = "frame-ancestors 'none'"
        if (/^[a-z0-9][a-z0-9-]{0,63}$/.test(tenant)) {
          try {
            const api = process.env.INTERNAL_API_URL ?? 'http://127.0.0.1:8000'
            const config = await fetch(`${api}/v1/businesses/${tenant}/widget-config`, { signal: AbortSignal.timeout(2500) })
            if (config.ok) policy = config.headers.get('Content-Security-Policy') ?? policy
          } catch { /* Block framing when configuration cannot be verified. */ }
        }
        res.setHeader('Content-Security-Policy', policy)
        res.setHeader('Cache-Control', 'no-store')
        next()
      })
    },
  }],
})
