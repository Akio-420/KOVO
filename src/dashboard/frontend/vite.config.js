import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))

// DEV-ONLY auth bridge.
// The hardened gateway requires a bearer token on every /api route and the chat
// WebSocket. Rather than make the SPA carry the secret, the dev proxy injects it:
//   - HTTP /api      → Authorization: Bearer <token>
//   - WS   /api/ws   → ?token=<token> on the handshake
// Token source: KOVO_DASHBOARD_TOKEN env, else config/.dashboard_token on disk.
// (Production: replace with a real login/token UX in the SPA — roadmap item.)
function devToken() {
  if (process.env.KOVO_DASHBOARD_TOKEN) return process.env.KOVO_DASHBOARD_TOKEN.trim()
  try {
    return readFileSync(resolve(here, '../../../config/.dashboard_token'), 'utf8').trim()
  } catch {
    return ''
  }
}
const TOKEN = devToken()

export default defineConfig({
  plugins: [react()],
  base: '/dashboard/',
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
  server: {
    port: 3000,
    proxy: {
      // WebSocket proxy must come before the HTTP /api catch-all.
      '/api/ws': {
        target: 'ws://localhost:8080',
        ws: true,
        rewrite: (p) => (TOKEN ? p + (p.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(TOKEN) : p),
        configure: (proxy) => {
          proxy.on('proxyReqWs', (proxyReq) => {
            if (TOKEN) proxyReq.setHeader('authorization', 'Bearer ' + TOKEN)
          })
        },
      },
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq) => {
            if (TOKEN) proxyReq.setHeader('authorization', 'Bearer ' + TOKEN)
          })
        },
      },
    },
  },
})
