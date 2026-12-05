/* Punches taken without a connection, kept on this device (IndexedDB) until
 * they can be sent.
 *
 * Each entry: { client_uuid, owner, kind, captured_at, lat, lng, accuracy,
 *               device_id, image (Blob), status: 'waiting' | 'failed', error, tries }
 *
 * send() posts the waiting ones of `owner`, oldest first, to /api/face/checkin
 * with captured_at (when it was taken, by this device's clock) and sent_at
 * (this device's clock now): the server corrects the time by the clock's
 * error. The same client_uuid is never recorded twice, so a send that was
 * received but whose answer got lost is simply sent again.
 *   - answered 2xx            -> removed (recorded)
 *   - refused (4xx)           -> kept as 'failed' with the server's reason
 *   - no answer / 5xx / 401 / 429 -> stays 'waiting'; sending stops until next time
 */
import api from './api'

const DB = 'hrms-offline'
const STORE = 'punches'
const listeners = new Set()

function open() {
  return new Promise((resolve, reject) => {
    if (!('indexedDB' in window)) return reject(new Error('This browser cannot save punches offline.'))
    const req = indexedDB.open(DB, 1)
    req.onupgradeneeded = () => {
      const s = req.result.createObjectStore(STORE, { keyPath: 'client_uuid' })
      s.createIndex('owner', 'owner')
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

async function tx(mode, fn) {
  const db = await open()
  return new Promise((resolve, reject) => {
    const t = db.transaction(STORE, mode)
    const out = fn(t.objectStore(STORE))
    t.oncomplete = () => { db.close(); resolve(out?.result ?? out) }
    t.onerror = () => { db.close(); reject(t.error) }
  })
}

const changed = () => listeners.forEach((fn) => { try { fn() } catch { /* ignore */ } })
export const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn) }

export async function add(entry) {
  await tx('readwrite', (s) => s.put({ status: 'waiting', tries: 0, error: null, ...entry }))
  changed()
}

export async function list(owner) {
  const all = await tx('readonly', (s) => s.index('owner').getAll(owner))
  return (all || []).sort((a, b) => a.captured_at.localeCompare(b.captured_at))
}

export async function remove(id) {
  await tx('readwrite', (s) => s.delete(id))
  changed()
}

async function put(entry) {
  await tx('readwrite', (s) => s.put(entry))
}

// Try again later (no answer, server trouble, too many requests, signed out)
// rather than give up on the punch.
export const isNetworkError = (e) => !e?.response || e.response.status >= 500 || [401, 408, 429].includes(e.response.status)

const detailOf = (e) => {
  const d = e?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => x.msg).join(', ')
  return `Refused (HTTP ${e?.response?.status})`
}

export function formFor(entry, { offline }) {
  const form = new FormData()
  form.append('image', entry.image, 'punch.jpg')
  form.append('kind', entry.kind)
  form.append('client_uuid', entry.client_uuid)
  if (entry.device_id) form.append('device_id', entry.device_id)
  if (entry.lat != null) {
    form.append('lat', String(entry.lat))
    form.append('lng', String(entry.lng))
    form.append('accuracy', String(Math.round(entry.accuracy)))
  }
  if (offline) {
    form.append('captured_at', entry.captured_at)
    form.append('sent_at', new Date().toISOString())
  }
  return form
}

let sending = null

const postPunch = (entry) => api.post('/api/face/checkin', formFor(entry, { offline: true }))

/* Send the waiting punches of `owner`, each with `post(entry)` (default: the
 * Punch page's /api/face/checkin). Resolves to { sent: [results], failed: n, left: n }. */
export function send(owner, post = postPunch) {
  sending = sending || (async () => {
    const sent = []
    let failed = 0
    let left = 0
    try {
      const items = (await list(owner)).filter((x) => x.status === 'waiting')
      for (let i = 0; i < items.length; i++) {
        const entry = items[i]
        try {
          const { data } = await post(entry)
          await tx('readwrite', (s) => s.delete(entry.client_uuid))
          sent.push({ entry, data })
        } catch (e) {
          if (isNetworkError(e)) { left = items.length - i; break }
          await put({ ...entry, status: 'failed', error: detailOf(e), tries: (entry.tries || 0) + 1 })
          failed++
        }
      }
    } finally {
      sending = null
      changed()
    }
    return { sent, failed, left }
  })()
  return sending
}
