// Shared helpers for the end-to-end specs. Demo accounts come from DEMO_MODE=true.
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import { test as base, expect, request } from '@playwright/test'

export const API_URL = process.env.E2E_API_URL || 'http://127.0.0.1:8051'
export const FACE_STUB_URL = process.env.E2E_FACE_STUB_URL || 'http://127.0.0.1:9051'

export const ACCOUNTS = {
  admin: { email: 'admin@company.com', password: 'admin123' },
  carol: { email: 'carol@company.com', password: 'employee123' },   // manager
  alice: { email: 'alice@company.com', password: 'employee123' },
  bob:   { email: 'bob@company.com',   password: 'employee123' },
}

/* 2-step sign-in (optional): E2E_DB_CONTAINER (e.g. hrms-e2e2-db-1) reads the phone code from the test outbox;
 * E2E_SESSION_FILE keeps that session between specs and runs (renewed with /auth/refresh), so codes,
 * limited to 5 an hour, are rarely needed. The browser gets only the access token, never the cached refresh token. */
const DB_CONTAINER = process.env.E2E_DB_CONTAINER
const SESSION_FILE = process.env.E2E_SESSION_FILE

/** One value from the e2e database (needs E2E_DB_CONTAINER). */
export function dbValue(sql) {
  if (!DB_CONTAINER) throw new Error('E2E_DB_CONTAINER is not set')
  return execFileSync('docker', ['exec', DB_CONTAINER, 'psql', '-U', 'hr_user', '-d', 'hr_manager', '-tAc', sql], { encoding: 'utf8' }).trim()
}

/** The newest one-time code sent to a joiner (the API masks it: read from the database). */
export const candidateCode = (cid) =>
  dbValue(`select body from message_logs where event='candidate_otp' and candidate_id=${Number(cid)} order by id desc limit 1`).slice(0, 6)

/** The newest sign-in code sent to a person (the API masks these, so it is read from the database), or null. */
export function signInCode(employeeId, event = 'login_code') {
  const kind = event === 'reset_code' ? 'reset_code' : 'login_code'
  const body = dbValue(`select body from message_logs where employee_id=${Number(employeeId)} and event='${kind}' order by id desc limit 1`)
  return body.match(/\b(\d{6})\b/)?.[1] || null
}

const readSessions = () => { try { return JSON.parse(fs.readFileSync(SESSION_FILE, 'utf8')) } catch { return {} } }
const saveSession = (email, d) => {
  const all = readSessions()
  all[email] = { token: d.access_token, refresh: d.refresh_token, user: { id: d.employee_id, role: d.role, name: d.name, alumni: !!d.alumni } }
  fs.writeFileSync(SESSION_FILE, JSON.stringify(all), { mode: 0o600 })
  return all[email]
}
const expiresIn = (jwt) => { try { return JSON.parse(Buffer.from(jwt.split('.')[1], 'base64url').toString()).exp * 1000 - Date.now() } catch { return 0 } }

async function cachedSession(ctx, email) {
  const s = SESSION_FILE && readSessions()[email]
  if (!s) return null
  if (expiresIn(s.token) > 15 * 60_000) return s
  const res = await ctx.post('/api/auth/refresh', { data: { refresh_token: s.refresh } })
  if (!res.ok()) return null
  return saveSession(email, await res.json())
}

const lastCodeId = (employeeId) => Number(dbValue(`select coalesce(max(id),0) from message_logs where employee_id=${Number(employeeId)} and event='login_code'`))

async function twoStep(ctx, email, mfaToken, employeeId, afterId) {
  for (let i = 0; i < 20; i++) {
    const row = dbValue(`select left(body,6) from message_logs where employee_id=${Number(employeeId)} and event='login_code' and id>${afterId} order by id desc limit 1`)
    if (/^\d{6}$/.test(row)) {
      const v = await ctx.post('/api/auth/mfa/verify', { data: { mfa_token: mfaToken, code: row, method: 'code' } })
      expect(v.ok(), `2-step code for ${email}: ${v.status()}`).toBeTruthy()
      return v.json()
    }
    await new Promise((r) => setTimeout(r, 1000))
  }
  throw new Error(`no 2-step code arrived for ${email}`)
}

/** Sign in through the API and return { token, refresh, user } (no UI).
 *  `who` is an ACCOUNTS key or { email, password }. */
export async function apiLogin(who) {
  const creds = typeof who === 'string' ? ACCOUNTS[who] : who
  const ctx = await request.newContext({ baseURL: API_URL })
  try {
    const cached = await cachedSession(ctx, creds.email)
    if (cached) return { ...cached, refresh: '' }
    const twoStepId = DB_CONTAINER && SESSION_FILE
      ? dbValue(`select id from employees where lower(email)=lower('${creds.email.replace(/'/g, "''")}')`) : null
    const after = twoStepId ? lastCodeId(twoStepId) : 0
    const res = await ctx.post('/api/auth/login', { data: creds })
    expect(res.ok(), `login as ${creds.email}: ${res.status()} ${await res.text()}`).toBeTruthy()
    let d = await res.json()
    if (d.mfa_token && twoStepId) {
      d = await twoStep(ctx, creds.email, d.mfa_token, twoStepId, after)
      return { ...saveSession(creds.email, d), refresh: '' }
    }
    return { token: d.access_token, refresh: d.refresh_token, user: { id: d.employee_id, role: d.role, name: d.name, alumni: !!d.alumni } }
  } finally {
    await ctx.dispose()
  }
}

/** Signs in through the login form; on a 2-step stack (E2E_DB_CONTAINER) it also types the code that was sent. */
export async function formSignIn(page, who) {
  const creds = typeof who === 'string' ? ACCOUNTS[who] : who
  const empId = DB_CONTAINER ? Number(dbValue(`select coalesce(max(id),0) from employees where lower(email)=lower('${creds.email.replace(/'/g, "''")}')`)) : 0
  const after = empId ? lastCodeId(empId) : 0
  await page.locator('#email').fill(creds.email)
  await page.locator('#password').fill(creds.password)
  await page.getByRole('button', { name: 'Sign In', exact: true }).last().click()
  if (!empId) return
  const step = page.getByTestId('mfa-step')
  await Promise.race([step.waitFor().catch(() => {}), page.waitForURL((u) => !u.pathname.startsWith('/login')).catch(() => {})])
  if (!(await step.isVisible())) return
  const resend = page.getByTestId('mfa-resend')
  for (let i = 0; i < 20; i++) {
    const code = dbValue(`select left(body,6) from message_logs where employee_id=${empId} and event='login_code' and id>${after} order by id desc limit 1`)
    if (/^\d{6}$/.test(code)) {
      await page.getByTestId('mfa-code').fill(code)
      await page.getByTestId('mfa-verify').click()
      return
    }
    if (i === 4 && await resend.isVisible()) {      // another sign-in got a code under a minute ago: ask again
      base.info().setTimeout(base.info().timeout + 90_000)
      await expect(resend).toBeEnabled({ timeout: 70_000 })
      await resend.click()
    }
    await page.waitForTimeout(1000)
  }
  throw new Error(`no 2-step code arrived for ${creds.email}`)
}

/** An API client signed in as `who`, for arranging data before a UI step. */
export async function apiAs(who) {
  const { token, user } = await apiLogin(who)
  const ctx = await request.newContext({
    baseURL: API_URL,
    extraHTTPHeaders: { Authorization: `Bearer ${token}` },
  })
  ctx.user = user
  return ctx
}

/** Who the stub face model "sees" in the next photo. null = no face.
 *  liveness (0-1): the anti-spoof score; null = a model without the check. */
export async function setFace(email, score = 0.9, liveness = null) {
  const ctx = await request.newContext({ baseURL: FACE_STUB_URL })
  await ctx.post('/stub/identity', { data: { email, score, liveness } })
  await ctx.dispose()
}

/* E2E_ONE_WINDOW=1 (to watch a run): one browser window for every test of a project, instead of a
 * fresh one per test. Between tests it is cleaned: the init scripts a test added (logins), its routes,
 * offline mode, its listeners, local / session storage, IndexedDB (the offline punch queue), cookies,
 * the location and the screen size; then about:blank. Tests that need a second person or a phone at
 * the same time (browser.newContext()) still open their own window for that part. Without the
 * variable nothing changes: a fresh, fully isolated window per test (use that for regressions). */
const ONE_WINDOW = !!process.env.E2E_ONE_WINDOW
const CONTEXT_KEYS = ['baseURL', 'viewport', 'screen', 'userAgent', 'deviceScaleFactor', 'isMobile', 'hasTouch',
  'locale', 'timezoneId', 'geolocation', 'permissions', 'colorScheme', 'extraHTTPHeaders', 'ignoreHTTPSErrors',
  'bypassCSP', 'javaScriptEnabled', 'serviceWorkers']
const USER_EVENTS = ['console', 'pageerror', 'dialog', 'request', 'response', 'requestfinished', 'requestfailed',
  'popup', 'download', 'filechooser', 'websocket', 'frameattached', 'framedetached', 'framenavigated', 'load',
  'domcontentloaded', 'worker']

async function cleanWindow(win) {
  const { context, page, use } = win
  for (const d of win.scripts.splice(0)) await d.dispose().catch(() => {})
  await page.unrouteAll({ behavior: 'ignoreErrors' }).catch(() => {})
  await context.unrouteAll({ behavior: 'ignoreErrors' }).catch(() => {})
  await context.setOffline(false).catch(() => {})
  for (const e of USER_EVENTS) page.removeAllListeners(e)
  if (/^https?:/.test(page.url())) {
    await page.evaluate(async () => {
      localStorage.clear()
      sessionStorage.clear()
      for (const db of (await indexedDB.databases?.()) || []) if (db.name) indexedDB.deleteDatabase(db.name)
    }).catch(() => {})
  }
  await context.clearCookies().catch(() => {})
  if (use.geolocation) await context.setGeolocation(use.geolocation).catch(() => {})
  if (use.viewport) await page.setViewportSize(use.viewport).catch(() => {})
  await page.goto('about:blank').catch(() => {})
}

const oneWindow = ONE_WINDOW ? {
  _window: [async ({ browser }, use, workerInfo) => {
    const opts = Object.fromEntries(CONTEXT_KEYS.filter((k) => workerInfo.project.use[k] !== undefined)
      .map((k) => [k, workerInfo.project.use[k]]))
    const context = await browser.newContext(opts)
    const win = { context, use: opts, scripts: [] }
    win.open = async () => {               // a page whose init scripts are removed after each test
      const page = await context.newPage()
      const add = page.addInitScript.bind(page)
      page.addInitScript = async (...args) => { const d = await add(...args); win.scripts.push(d); return d }
      win.page = page
    }
    await win.open()
    await use(win)
    await context.close()
  }, { scope: 'worker' }],
  context: async ({ _window }, use) => { await use(_window.context) },
  page: async ({ _window }, use) => {
    if (_window.page.isClosed()) await _window.open()
    await use(_window.page)
    for (const p of _window.context.pages()) if (p !== _window.page) await p.close().catch(() => {})   // tabs a test opened
    await cleanWindow(_window)
  },
} : {}

export const test = base.extend({
  ...oneWindow,
  /** loginAs('alice') puts the session in localStorage and opens the app signed in. */
  loginAs: async ({ page }, use) => {
    await use(async (who, path = '/dashboard') => {
      const s = await apiLogin(who)
      await page.addInitScript((s) => {
        localStorage.setItem('token', s.token)
        localStorage.setItem('refresh_token', s.refresh)
        localStorage.setItem('user', JSON.stringify(s.user))
      }, s)
      await page.goto(path)
      return s.user
    })
  },
})

/** The main menu (pages such as Exits have an <aside> of their own). */
export const sidebar = (page) => page.locator('aside:has([data-testid="profile-menu-button"])')

// On a phone the menu is a drawer: the tab bar's More opens it
async function showSidebar(page) {
  const menu = sidebar(page)
  await expect(menu.getByTestId('profile-menu-button')).toBeAttached()
  const shown = await menu.evaluate((el) => { const r = el.getBoundingClientRect(); return r.right > 1 && r.left < window.innerWidth - 1 })
  if (!shown) {
    await page.getByTestId('mobile-tabbar').locator('button').last().click()
    await expect(menu).toBeInViewport()
  }
  return menu
}

/** Sidebar plan A: the whole menu of one space. `space` ('me' / 'manage') is picked when the person has the
 *  switch; then every closed group is opened (a closed group's links are not in the page). Gives the menu. */
export async function openMenu(page, { space } = {}) {
  const menu = await showSidebar(page)
  await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {})   // permissions, plan and scope shape it
  if (space) {
    const pick = menu.getByTestId(`nav-space-${space}`)
    await pick.waitFor({ timeout: 5000 }).catch(() => {})     // employees have no switch
    if (await pick.count()) {
      if ((await pick.getAttribute('aria-pressed')) !== 'true') await pick.click()
      await expect(pick).toHaveAttribute('aria-pressed', 'true')
    }
  }
  const closed = menu.locator('[data-testid^="nav-group-"][aria-expanded="false"]')
  for (let n = 0; n < 20 && await closed.count(); n++) await closed.first().click()
  await expect(closed).toHaveCount(0)
  return menu
}

/** The menu under the person's name (My Profile, Sign-in Security, Leaving the Company, Change password...). */
export async function openProfileMenu(page) {
  const menu = await showSidebar(page)
  await menu.getByTestId('profile-menu-button').click()
  const list = page.getByTestId('profile-menu')
  await expect(list).toBeVisible()
  return list
}

// 28 O: a small drawn signature for API accepts, and drawing one on the pad in the page
export const SIGNATURE = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADwAAAAUCAYAAADRA14pAAAAuElEQVR42u2XwQ2AIAxFKQt4dAf3n8UdPDqBnkgIEqDw25LIv5hoUv7jN011bmmpWdt+PPFzRnkp2FmgUx+ELpjqvk6aATT48JKwVknnzgzvCAkabjH3XSPpmq8u4FYYTehSF6VnEvL2LKC5vgiZqiZ0TwBV4N6iUnW47csClkgG3Sk9vkgyDRQ00hNZTNaRST/qiTRS5UKj2reYcHyI1jrI2cJQnj4trb37au/iJou99qBc/9J/0gv/upfGQ7sM7QAAAABJRU5ErkJggg=='
/** 48 A5: the signed-in HR person as an authorised signatory of the joiner's company. */
export async function signatoryFor(api, cid) {
  const me = (await (await api.get('/api/auth/me')).json()).id
  const got = await (await api.get(`/api/candidates/${cid}/signatories`)).json()
  const mine = got.signatories.find((s) => s.person_id === me)
  if (mine) return mine.id
  const r = await api.post(`/api/org/entities/${got.entity_id}/signatories`, { data: { person_id: me, designation: 'HR Head', authority: 'Board resolution' } })
  if (r.status() !== 201) throw new Error(`signatory: ${r.status()} ${await r.text()}`)
  return (await r.json()).id
}

/** 48 A5: the company signs a draft offer, then HR sends it; gives the send answer. */
export async function signAndSendOffer(api, cid, offerId) {
  const calls = [[`/api/offers/${offerId}/signatory`, { signatory_id: await signatoryFor(api, cid) }],
    [`/api/letters/${offerId}/sign`, { drawing: SIGNATURE }], [`/api/offers/${offerId}/send`, {}]]
  let r
  for (const [url, data] of calls) {
    r = await api.post(url, { data })
    if (!r.ok()) throw new Error(`${url}: ${r.status()} ${await r.text()}`)
  }
  return r.json()
}

export async function drawSignature(page, testid = 'signature-pad') {
  const canvas = page.getByTestId(testid).locator('canvas')
  await canvas.scrollIntoViewIfNeeded()
  const b = await canvas.boundingBox()
  await page.mouse.move(b.x + b.width * 0.15, b.y + b.height * 0.6)
  await page.mouse.down()
  for (const [fx, fy] of [[0.3, 0.25], [0.45, 0.75], [0.6, 0.25], [0.85, 0.6]]) {
    await page.mouse.move(b.x + b.width * fx, b.y + b.height * fy, { steps: 8 })
  }
  await page.mouse.up()
  await expect(page.getByTestId(testid)).toHaveAttribute('data-empty', 'false')
}

export { expect }

// 50 E / 57: the suites' own system root (made in the backend container; its password is unknown)
export const ROOT_EMAIL = 'e2e-root@company.com'
export const ROOT_BOX = process.env.E2E_BACKEND_CONTAINER || (process.env.E2E_DB_CONTAINER || '').replace(/-db-/, '-backend-')

// A root token, made as a sign-in makes it (the test root is made once, active, with an unknown password)
export function rootToken() {
  if (process.env.E2E_ROOT_TOKEN) return process.env.E2E_ROOT_TOKEN
  if (!canBeRoot()) throw new Error('no system root here: never on the client\'s live stack (5185), and only with a backend container')
  const py = [
    'import sys, secrets',
    'from app.core.database import SessionLocal',
    'from app.core.security import hash_password',
    'from app.models.system_user import SystemUser',
    'from app.services import system_root',
    'db = SessionLocal()',
    'u = db.query(SystemUser).filter_by(email=sys.argv[1]).first()',
    'if u is None:',
    "    u = SystemUser(name='E2E Root', email=sys.argv[1], hashed_password=hash_password(secrets.token_urlsafe(24)), is_active=True)",
    '    db.add(u)',
    'u.is_active, u.password_pending_at = True, None',
    'db.commit()',
    "print(system_root.access_token(u)['access_token'])",
  ].join('\n')
  const out = execFileSync('docker', ['exec', '-w', '/app', ROOT_BOX, 'python', '-c', py, ROOT_EMAIL],
    { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
  const token = out.trim().split('\n').pop().trim()
  if (token.split('.').length !== 3) throw new Error(`no root token from ${ROOT_BOX}: ${out}`)
  return token
}

// The test root is switched off again when the file ends
export function rootOff() {
  if (process.env.E2E_ROOT_TOKEN || !canBeRoot()) return
  const py = ['import sys', 'from app.core.database import SessionLocal', 'from app.models.system_user import SystemUser',
    'db = SessionLocal()', 'db.query(SystemUser).filter_by(email=sys.argv[1]).update({"is_active": False})', 'db.commit()'].join('\n')
  execFileSync('docker', ['exec', '-w', '/app', ROOT_BOX, 'python', '-c', py, ROOT_EMAIL], { stdio: 'ignore' })
}

// 57: whether this run can act as the system root
export const canBeRoot = () => Boolean(process.env.E2E_ROOT_TOKEN || (ROOT_BOX && ROOT_BOX !== 'hrms-e2e-backend-1'))

export async function rootApi() {
  return request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${rootToken()}` } })
}

// 50 E: each API worker keeps the switched-off modules for 10 s (cloud_plan.CACHE_SECONDS): wait after a switch
export const waitForModuleCache = () => new Promise((resolve) => setTimeout(resolve, 10_500))

// 57: messaging in test mode (nothing leaves the stack), set by the root; HR may not change the provider. The provider it had.
export async function useTestMessaging(provider = 'test') {
  if (!canBeRoot()) return null
  const root = await rootApi()
  try {
    const before = (await (await root.get('/api/system/settings/messaging')).json()).provider
    const r = await root.put('/api/system/settings/messaging', { data: { provider } })
    expect(r.ok(), `messaging to ${provider}: ${r.status()} ${await r.text()}`).toBeTruthy()
    return before
  } finally {
    await root.dispose()
    rootOff()
  }
}

/** 37: departments must exist before people join them; make one for a test (an existing one is fine). */
export async function ensureDepartment(api, name) {
  const r = await api.post('/api/departments', { data: { name } })
  if (![201, 400].includes(r.status())) throw new Error(`department ${name}: ${r.status()} ${await r.text()}`)
}
