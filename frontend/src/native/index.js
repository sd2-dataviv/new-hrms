/* Roadmap 34 E2: the phone app (Capacitor shell in mobile/). The screens come from this server; inside the app
 * the shell injects window.Capacitor (its plugins) and window.HRShell (change company, the app's version).
 * In a normal browser none of this runs. */

const cap = () => (typeof window !== 'undefined' ? window.Capacitor : undefined)
export const isNative = () => !!cap()?.isNativePlatform?.()
export const shell = () => (typeof window !== 'undefined' ? window.HRShell : undefined)

export const call = (plugin, method, options = {}) => cap().nativePromise(plugin, method, options)
// A plugin event (App 'backButton', 'resume'...); returns a function that stops listening
export function listen(plugin, eventName, fn) {
  const id = cap().nativeCallback(plugin, 'addListener', { eventName }, fn)
  return () => { Promise.resolve(id).then((callbackId) => call(plugin, 'removeListener', { eventName, callbackId })).catch(() => { }) }
}

export const appVersion = () => { try { return shell()?.version?.() || '' } catch { return '' } }
export const companyUrl = () => { try { return shell()?.company?.() || window.location.origin } catch { return window.location.origin } }
export const changeCompany = () => shell()?.changeCompany?.()

// 35 C: the Android app's duty-location service
export const canTrack = () => { try { return shell()?.trackingSupported?.() === '1' } catch { return false } }
export const trackState = () => { try { return JSON.parse(shell()?.trackingState?.() || 'null') } catch { return null } }
export const startTrack = (cfg) => { try { return shell().startTracking(JSON.stringify(cfg)) } catch { return 'error' } }
export const stopTrack = () => { try { shell()?.stopTracking?.() } catch { /* the shell is gone */ } }
export const batterySettings = () => { try { return shell()?.openBatterySettings?.() } catch { return null } }

/* ───────────────────────── files: a browser download does nothing inside the app, so save + the share sheet */
const blobs = new Map()

const toBase64 = (blob) => new Promise((resolve, reject) => {
  const r = new FileReader()
  r.onload = () => resolve(String(r.result).split(',', 2)[1] || '')
  r.onerror = () => reject(r.error)
  r.readAsDataURL(blob)
})

const safeName = (name) => (String(name || 'file').replace(/[\\/:*?"<>|\u0000-\u001f]+/g, '_').slice(0, 120) || 'file')

export async function saveAndShare(blob, name) {
  const data = await toBase64(blob)
  const { uri } = await call('Filesystem', 'writeFile', { path: `downloads/${Date.now()}/${safeName(name)}`, data, directory: 'CACHE', recursive: true })
  await call('Share', 'share', { title: safeName(name), files: [uri], dialogTitle: safeName(name) }).catch((e) => {
    // Closing the share sheet is not an error
    if (!/cancel/i.test(String(e?.message || e))) throw e
  })
}

function report(e) {
  console.error('[app] could not open the file', e)
  window.dispatchEvent(new CustomEvent('hrms:native-error', { detail: 'Could not open the file on this phone' }))
}

/* Every download in the app makes a blob: link and clicks it (about 40 places): remember each blob, and send
 * a click on such a link to saveAndShare instead. window.open(blobUrl) for "view PDF" goes the same way. */
export function installDownloads() {
  const create = URL.createObjectURL.bind(URL)
  URL.createObjectURL = (obj) => {
    const url = create(obj)
    if (obj instanceof Blob) blobs.set(url, obj)
    if (blobs.size > 50) blobs.delete(blobs.keys().next().value)
    return url
  }
  const click = HTMLAnchorElement.prototype.click
  HTMLAnchorElement.prototype.click = function patchedClick() {
    const blob = this.href?.startsWith('blob:') ? blobs.get(this.href) : null
    if (!blob) return click.call(this)
    saveAndShare(blob, this.getAttribute('download') || 'file').catch(report)
  }
  const open = window.open.bind(window)
  window.open = (url, ...rest) => {
    const blob = typeof url === 'string' && url.startsWith('blob:') ? blobs.get(url) : null
    if (!blob) return open(url, ...rest)
    const ext = (blob.type.split('/')[1] || 'bin').replace('vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'xlsx')
    saveAndShare(blob, `file.${ext}`).catch(report)
    return null
  }
}

/* ───────────────────────── the back button: back in the app, or close it on a first screen */
const ROOTS = ['/', '/dashboard', '/login', '/punch']
export function installBackButton(navigate) {
  return listen('App', 'backButton', () => {
    if (ROOTS.includes(window.location.pathname) || window.history.length <= 1) call('App', 'exitApp').catch(() => { })
    else navigate(-1)
  })
}

// hrms://open/<path> (a notification tap, a link) opens that screen
export function installLinks(navigate) {
  return listen('App', 'appUrlOpen', ({ url }) => {
    const m = /^hrms:\/\/open(\/[^?#\s]*)?(\?[^#\s]*)?$/.exec(url || '')
    if (m && !(m[1] || '/').startsWith('//')) navigate(`${m[1] || '/'}${m[2] || ''}`)
  })
}

/* ───────────────────────── the session's long-lived key: the phone's secure store (Android Keystore) */
// Kept per company address; changing company wipes them all (MainActivity.wipe)
const key = () => `hrms_refresh:${window.location.origin}`

export async function getRefresh() {
  if (!isNative()) return localStorage.getItem('refresh_token')
  try {
    const { data } = await call('SecureStorage', 'internalGetItem', { prefixedKey: key(), sync: false })
    return data ? JSON.parse(data) : null
  } catch { return null }
}

export async function setRefresh(value) {
  if (!isNative()) { localStorage.setItem('refresh_token', value); return }
  localStorage.removeItem('refresh_token')
  await call('SecureStorage', 'internalSetItem', { prefixedKey: key(), data: JSON.stringify(value), sync: false, access: 0 })
}

export async function clearRefresh() {
  localStorage.removeItem('refresh_token')
  if (isNative()) await call('SecureStorage', 'internalRemoveItem', { prefixedKey: key(), sync: false }).catch(() => { })
}

// An older session kept in web storage moves into the secure store once
export async function moveRefresh() {
  const old = localStorage.getItem('refresh_token')
  if (isNative() && old) await setRefresh(old).catch(() => { })
}

/* ───────────────────────── fingerprint / face unlock (the phone's own; nothing stored by us) */
const LOCK = 'app.lock'
export const lockOn = () => localStorage.getItem(LOCK) === 'on'
export const setLock = (on) => (on ? localStorage.setItem(LOCK, 'on') : localStorage.removeItem(LOCK))

export async function biometry() {
  try { return await call('BiometricAuthNative', 'checkBiometry') } catch { return { isAvailable: false, deviceIsSecure: false } }
}

export function unlock({ reason, title, cancel }) {
  return call('BiometricAuthNative', 'internalAuthenticate', {
    reason, androidTitle: title, cancelTitle: cancel, allowDeviceCredential: true, androidConfirmationRequired: false,
  })
}
