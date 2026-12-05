/* Roadmap 34 E1: phone (web push) notifications on this device. The service worker
 * shows them (public/push-sw.js); the server sends them (/api/push). */
import api from './api'

const b64ToBytes = (s) => {
  const raw = atob((s + '='.repeat((4 - (s.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(raw, (c) => c.charCodeAt(0))
}
const bytesToB64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')

export const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent || '')
  || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
export const isStandalone = () => window.matchMedia?.('(display-mode: standalone)')?.matches || navigator.standalone === true
export const pushSupported = () => typeof window !== 'undefined' && 'serviceWorker' in navigator
  && 'PushManager' in window && 'Notification' in window

export async function currentSubscription() {
  if (!pushSupported()) return null
  const reg = await navigator.serviceWorker.getRegistration()
  return reg ? reg.pushManager.getSubscription() : null
}

// The server key this subscription was made with
const keyOf = (sub) => (sub?.options?.applicationServerKey ? bytesToB64(sub.options.applicationServerKey) : null)

const body = (sub, sync = false) => {
  const j = sub.toJSON()
  return { endpoint: j.endpoint, keys: { p256dh: j.keys?.p256dh, auth: j.keys?.auth }, sync }
}

// Only from a button press: the browser asks the person first
export async function turnOn(publicKey) {
  if (!pushSupported()) throw new Error('unsupported')
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') throw new Error(permission === 'denied' ? 'denied' : 'dismissed')
  const reg = await navigator.serviceWorker.ready
  let sub = await reg.pushManager.getSubscription()
  if (sub && keyOf(sub) && keyOf(sub) !== publicKey) { await sub.unsubscribe().catch(() => {}); sub = null }
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(publicKey) })
  return (await api.post('/api/push/subscribe', body(sub))).data
}

export async function turnOff() {
  const sub = await currentSubscription().catch(() => null)
  await api.put('/api/push/me', { enabled: false })
  if (sub) {
    await api.post('/api/push/unsubscribe', { endpoint: sub.endpoint }).catch(() => {})
    await sub.unsubscribe().catch(() => {})
  }
}

// The app start: tell the server this device's subscription (the browser may have renewed it)
export async function syncPush() {
  try {
    if (!pushSupported() || Notification.permission !== 'granted') return
    const sub = await currentSubscription()
    if (!sub) return
    const { data } = await api.get('/api/push/me')
    if (keyOf(sub) && keyOf(sub) !== data.public_key) { await sub.unsubscribe(); return }
    if (data.enabled) await api.post('/api/push/subscribe', body(sub, true))
  } catch { /* the next start tries again */ }
}

// Signing out: this device stops getting the person's notifications
export async function forgetDevice() {
  try {
    const sub = await currentSubscription()
    if (!sub) return
    await api.post('/api/push/unsubscribe', { endpoint: sub.endpoint }, { __noRetry: true, timeout: 4000 }).catch(() => {})
    await sub.unsubscribe()
  } catch { /* nothing to forget */ }
}
