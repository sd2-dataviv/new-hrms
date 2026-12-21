import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { VitePWA } from 'vite-plugin-pwa'
import fs from 'node:fs'
import path from 'node:path'

// 49 C3: each language's texts as a module of its own (virtual:messages/<code>), so a phone loads only its language.
// The area files in src/i18n/messages keep the shape { en: {...}, hi: {...} }; the order is that of src/i18n/areas.js.
function languageChunks() {
  const PREFIX = 'virtual:messages/'
  const dir = path.resolve('src/i18n/messages')
  const areas = () => [...fs.readFileSync(path.resolve('src/i18n/areas.js'), 'utf8').matchAll(/^  '(\w+)',$/gm)].map((m) => m[1])
  return {
    name: 'language-chunks',
    resolveId: (id) => (id.startsWith(PREFIX) ? `\0${id}` : null),
    load(id) {
      if (!id.startsWith(`\0${PREFIX}`)) return null
      const code = id.slice(PREFIX.length + 1)
      const merged = {}
      for (const area of areas()) {
        const file = path.join(dir, `${area}.js`)
        this.addWatchFile(file)
        const body = fs.readFileSync(file, 'utf8').replace(/^export default/m, 'return ')
        Object.assign(merged, new Function(body)()[code] || {})
      }
      return `export default ${JSON.stringify(merged)}`
    },
  }
}

export default defineConfig({
  plugins: [
    react(),
    languageChunks(),
    // Installable web app: a manifest + a service worker that caches the app
    // shell, so the app opens from the home screen like a native one. API
    // calls are never cached (they always go to the network); offline punch
    // capture comes in a later phase. The service worker only runs in the
    // production build (nginx), not under `npm run dev`.
    VitePWA({
      registerType: 'autoUpdate',
      // the manifest is fetched with cookies, so it loads behind Cloudflare Access
      useCredentials: true,
      injectRegister: 'auto',
      includeAssets: ['favicon-64.png', 'apple-touch-icon.png'],
      manifest: {
        id: '/',
        name: 'HR Manager',
        short_name: 'HR Manager',
        description: 'Punch in and out with your face and location, see your attendance, leave and payslips.',
        start_url: '/punch',
        scope: '/',
        display: 'standalone',
        orientation: 'portrait',
        background_color: '#f7f7f8',
        theme_color: '#4f46e5',
        icons: [
          { src: 'pwa-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa-512x512.png', sizes: '512x512', type: 'image/png' },
          { src: 'maskable-512x512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
        shortcuts: [
          { name: 'Punch', url: '/punch', icons: [{ src: 'pwa-192x192.png', sizes: '192x192' }] },
          { name: 'Attendance', url: '/attendance' },
          { name: 'Leaves', url: '/leaves' },
        ],
      },
      workbox: {
        globPatterns: ['**/*.{js,css,html,png,svg,woff2}'],
        // pages from the network (fresh build, a sign-in gateway's redirect); the cached shell only offline
        navigateFallback: null,
        directoryIndex: null,
        runtimeCaching: [{
          urlPattern: ({ request, url }) => request.mode === 'navigate' && !/^\/(api|mcp)(\/|$)/.test(url.pathname),
          handler: 'NetworkOnly',
          options: { precacheFallback: { fallbackURL: '/index.html' } },
        }],
        cleanupOutdatedCaches: true,
        maximumFileSizeToCacheInBytes: 6 * 1024 * 1024,
        // 34 E1: push and notificationclick handlers (public/push-sw.js)
        importScripts: ['push-sw.js'],
      },
      devOptions: { enabled: false },
    }),
  ],
  build: {
    rollupOptions: {
      output: {
        // 49 C3: the big libraries in chunks of their own: cached between releases, loaded by the pages that use them
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined
          if (/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler)\//.test(id)) return 'vendor-react'
          if (/node_modules\/(recharts|d3-[a-z-]+|victory-vendor|internmap)\//.test(id)) return 'vendor-charts'
          return undefined
        },
      },
    },
  },
  server: {
    port: 5175,
    strictPort: true,
    // Same-origin API in development too, mirroring the nginx container.
    // Override the target with VITE_PROXY_TARGET if the backend runs elsewhere.
    proxy: {
      // ws: the Face Attendance live camera is a WebSocket under /api.
      '/api': { target: process.env.VITE_PROXY_TARGET || 'http://localhost:8020', changeOrigin: true, ws: true },
      '/mcp': { target: process.env.VITE_PROXY_TARGET || 'http://localhost:8020', changeOrigin: true },
    },
  },
})
