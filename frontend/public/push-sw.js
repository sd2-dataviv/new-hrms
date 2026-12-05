/* Roadmap 34 E1: web push in the service worker (loaded by the generated sw.js through importScripts). */
/* eslint-disable no-restricted-globals */

// An in-app path only, never another site
function safeUrl(url) {
  return typeof url === 'string' && url.startsWith('/') && !url.startsWith('//') && url.indexOf('\\') < 0 ? url : '/'
}

self.addEventListener('push', (event) => {
  let d = {}
  try { d = event.data ? event.data.json() : {} } catch (e) { d = { body: event.data ? event.data.text() : '' } }
  const options = {
    body: d.body || '',
    icon: '/pwa-192x192.png',
    badge: '/favicon-64.png',
    data: { url: safeUrl(d.url) },
  }
  if (d.lang) options.lang = d.lang
  if (d.dir) options.dir = d.dir
  event.waitUntil(self.registration.showNotification(d.title || 'HR Manager', options))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(safeUrl(event.notification.data && event.notification.data.url), self.location.origin).href
  event.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    for (const c of all) {
      if (new URL(c.url).origin !== self.location.origin) continue
      try {
        const w = await c.focus()
        if (w && 'navigate' in w && await w.navigate(url)) return
      } catch (e) { /* not controlled yet: open a window */ }
      break
    }
    await self.clients.openWindow(url)
  })())
})
