// QA crawl (checklist 10-15): every route in App.jsx x roles x desktop/phone; findings go to CRAWL_REPORT as JSON lines.
// Report mode by default; CRAWL_STRICT=1 fails on 5xx, page errors and blank pages.
// Filters: CRAWL_ROLES=admin,carol  CRAWL_VPS=phone  CRAWL_ROUTES=<regex on the route pattern>  CRAWL_PARTS=2  CRAWL_QUICK=1
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import AxeBuilder from '@axe-core/playwright'
import { devices } from '@playwright/test'
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const OUT = process.env.CRAWL_REPORT || path.join(os.tmpdir(), 'hrms-crawl_report.jsonl')
const STRICT = process.env.CRAWL_STRICT === '1'
const QUICK = process.env.CRAWL_QUICK === '1'   // pages only: no axe, no Add dialogs
const list = (v) => (v || '').split(',').map((s) => s.trim()).filter(Boolean)
const ROLES = list(process.env.CRAWL_ROLES).length ? list(process.env.CRAWL_ROLES) : ['public', 'admin', 'carol', 'alice']
const VP_NAMES = list(process.env.CRAWL_VPS).length ? list(process.env.CRAWL_VPS) : ['desktop', 'phone']
const ROUTE_RE = process.env.CRAWL_ROUTES ? new RegExp(process.env.CRAWL_ROUTES) : null
const PARTS = Number(process.env.CRAWL_PARTS || 2)
const RUN = `${new Date().toISOString().slice(0, 10)}-${process.ppid}`
const ROLE_KIND = { admin: 'admin', carol: 'manager', alice: 'employee' }
const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']
const BAD_TOKEN = 'crawl-invalid-token'

const { defaultBrowserType: _db1, ...DESK } = devices['Desktop Chrome']
const { defaultBrowserType: _db2, ...PIXEL } = devices['Pixel 7']
const VPS = {
  desktop: { ...DESK, viewport: { width: 1366, height: 768 } },
  phone: { ...PIXEL, viewport: { width: 390, height: 844 }, screen: { width: 390, height: 844 } },
}

// ---------- routes from App.jsx ----------
function parseRoutes(src) {
  const out = []
  const stack = []
  const re = /<Route\b|<\/Route>/g
  let m
  while ((m = re.exec(src))) {
    if (m[0] === '</Route>') { stack.pop(); continue }
    let i = m.index
    let depth = 0
    for (; i < src.length; i++) {
      if (src[i] === '{') depth++
      else if (src[i] === '}') depth--
      else if (src[i] === '>' && depth === 0) break
    }
    const tag = src.slice(m.index, i + 1)
    re.lastIndex = i + 1
    const parent = stack[stack.length - 1]
    const own = /\badminOnly\b/.test(tag) ? ['admin'] : (tag.match(/roles=\{\[([^\]]*)\]\}/)?.[1].match(/\w+/g) || null)
    const guard = own && parent?.guard ? own.filter((r) => parent.guard.includes(r)) : (own || parent?.guard || null)
    const p = tag.match(/\bpath="([^"]*)"/)?.[1]
    const full = p == null ? parent?.full : p.startsWith('/') ? p : `${parent.full === '/' ? '' : parent.full}/${p}`
    if (p != null) out.push({ pattern: full, guard, isPublic: !parent && full !== '/' })
    if (!tag.endsWith('/>')) stack.push({ full, guard })
  }
  return out
}
const ROUTES = parseRoutes(fs.readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8'))
  .filter((r) => !ROUTE_RE || ROUTE_RE.test(r.pattern))
const EXPECT = { '/': '/dashboard', '/*': '/dashboard', '/alumni': '/dashboard', '/hiring': '/hiring/vacancies' }
const TOKEN_ROUTES = ['/offer/:token', '/join/:token', '/sign/:token', '/careers/link/:token', '/interview/token/:code',
  '/interview/:token', '/hiring/agency/:token', '/task/:token']

// i18n keys, to spot raw keys on screen
const MSG_DIR = new URL('../src/i18n/messages/', import.meta.url)
const KEYS = [...new Set(fs.readdirSync(MSG_DIR).flatMap((f) => [...fs.readFileSync(new URL(f, MSG_DIR), 'utf8')
  .matchAll(/'([a-z][\w-]*(?:\.[\w-]+)+)'\s*:/gi)].map((x) => x[1])))]
const PREFIXES = [...new Set(KEYS.map((k) => k.split('.')[0]))]

// ---------- the report file ----------
let outReady = false
function report(rec) {
  if (!outReady) {
    let head = ''
    try { const fd = fs.openSync(OUT, 'r'); const b = Buffer.alloc(300); fs.readSync(fd, b, 0, 300, 0); fs.closeSync(fd); head = b.toString() } catch { /* new file */ }
    if (!head.includes(`"run":"${RUN}"`)) fs.writeFileSync(OUT, `${JSON.stringify({ kind: 'run', run: RUN, at: new Date().toISOString() })}\n`)
    outReady = true
  }
  fs.appendFileSync(OUT, `${JSON.stringify({ run: RUN, ...rec })}\n`)
}
const firstLine = (e) => String(e?.message || e).split('\n')[0].slice(0, 300)
const short = (u) => { try { const x = new URL(u); return (x.pathname + x.search).slice(0, 200) } catch { return String(u).slice(0, 200) } }
const pathOf = (u) => { try { return new URL(u).pathname } catch { return '' } }

// ---------- real ids for :params ----------
const get = async (api, url) => { try { const r = await api.get(url); return r.ok() ? await r.json() : null } catch { return null } }
const firstOf = (x, ...keys) => {
  for (const k of keys) { const v = k ? x?.[k] : x; if (Array.isArray(v) && v.length) return v[0] }
  return null
}
const RESOLVE = {
  '/employees/:id': async (a) => firstOf(await get(a, '/api/employees'), '')?.id,
  '/report-builder/check/:key': async (a) => (await get(a, '/api/report-builder/library'))?.entries?.find((e) => e.kind === 'builtin')?.key.split(':')[1],
  '/report-builder/:id': async (a) => firstOf(await get(a, '/api/report-builder/reports'), 'mine', 'shared')?.id,
  '/journeys/:id': async (a) => firstOf(await get(a, '/api/journeys'), '')?.id ?? firstOf(await get(a, '/api/journeys/tasks/mine'), '')?.journey_id,
  '/probation/reviews/:id': async (a) => ((await get(a, '/api/probation'))?.items || []).find((x) => x.next?.id)?.next.id,
  '/probation/employees/:id': async (a) => firstOf(await get(a, '/api/probation'), 'items')?.id,
  '/interns/:id': async (a) => firstOf(await get(a, '/api/internships'), '')?.id,
  '/joiners/:id': async (a) => firstOf(await get(a, '/api/candidates'), 'items')?.id,
  '/exits/:id': async (a) => firstOf(await get(a, '/api/exits'), '')?.id,
  '/expenses/claims/:id': async (a) => firstOf(await get(a, '/api/expenses/claims?scope=mine'), '')?.id ?? firstOf(await get(a, '/api/expenses/claims?scope=all'), '')?.id,
  '/expenses/travel/:id': async (a) => firstOf(await get(a, '/api/expenses/travel?scope=mine'), '')?.id ?? firstOf(await get(a, '/api/expenses/travel?scope=all'), '')?.id,
  '/tax/declarations/:id': async (a) => firstOf(await get(a, '/api/tax/declarations'), 'rows')?.id,
  '/help/articles/:id': async (a) => firstOf(await get(a, '/api/help/articles?all=1'), '')?.id ?? firstOf(await get(a, '/api/help/articles'), '')?.id,
  '/help/tickets/:id': async (a) => firstOf(await get(a, '/api/help/tickets?scope=mine'), '')?.id ?? firstOf(await get(a, '/api/help/tickets'), '')?.id,
  '/asset-register/:id': async (a) => firstOf(await get(a, '/api/assets/mine'), '', 'items', 'assets', 'holding')?.id ?? firstOf(await get(a, '/api/assets'), '')?.id,
  '/policies/:id': async (a) => firstOf(await get(a, '/api/vault/policies/mine'), 'to_read', 'read')?.id,
  '/agreements/:id': async (a) => firstOf(await get(a, '/api/agreements'), 'items')?.id,
  '/performance/cycles/:id': async (a) => firstOf(await get(a, '/api/performance/cycles'), '')?.id,
  '/performance/forms/:id': async (a) => {
    const mine = firstOf(await get(a, '/api/performance/me'), 'forms')?.id
    if (mine) return mine
    for (const c of (await get(a, '/api/performance/cycles')) || []) {
      const f = firstOf(await get(a, `/api/performance/cycles/${c.id}`), 'forms')
      if (f?.id) return f.id
    }
    return null
  },
  '/performance/pips/:id': async (a) => firstOf(await get(a, '/api/performance/pips'), '')?.id ?? firstOf(await get(a, '/api/performance/me'), 'pips', 'team_pips')?.id,
  '/pay-revisions/:id': async (a) => firstOf(await get(a, '/api/pay-revisions'), '')?.id,
  '/surveys/admin/:id': async (a) => firstOf(await get(a, '/api/surveys/admin'), '')?.id,
  '/surveys/:id': async (a) => firstOf(await get(a, '/api/surveys/me'), 'open', 'answered', 'missed')?.id,
  '/learning/admin/courses/:id': async (a) => firstOf(await get(a, '/api/learning/admin/courses'), '')?.id,
  '/learning/:id': async (a) => firstOf(await get(a, '/api/learning/me'), 'due', 'done')?.id ?? firstOf(await get(a, '/api/learning/admin/assignments'), '')?.id,
  '/okrs/:id': async (a) => firstOf(await get(a, '/api/okrs'), '')?.id,
  '/one-on-ones/:id': async (a) => firstOf(await get(a, '/api/one-on-ones'), 'upcoming', 'past')?.id,
  '/my-interviews/:id': async (a) => firstOf(await get(a, '/api/recruit/interviews?mine=true'), '')?.id ?? firstOf(await get(a, '/api/recruit/interviews'), '')?.id,
  '/hiring/vacancies/:id': async (a) => { const v = (await get(a, '/api/recruit/vacancies')) || []; return (v.find((x) => x.status === 'open') || v[0])?.id },
  '/hiring/vacancies/:id/edit': async (a) => { const v = (await get(a, '/api/recruit/vacancies')) || []; return (v.find((x) => x.status === 'open') || v[0])?.id },
  '/hiring/applicants/:id': async (a) => firstOf(await get(a, '/api/recruit/applicants'), 'items')?.id,
  '/hiring/applications/:id': async (a) => firstOf(await get(a, '/api/recruit/interviews'), '')?.application_id,
  '/hiring/interviews/:id': async (a) => firstOf(await get(a, '/api/recruit/interviews'), '')?.id,
  '/hiring/drives/:id': async (a) => firstOf(await get(a, '/api/recruit/interviews/drives'), '')?.id,
  '/careers/:entityId': async (a) => firstOf(await get(a, '/api/org/entities'), '')?.id,
  '/careers/:entityId/jobs/:code': async (a) => {
    const e = firstOf(await get(a, '/api/org/entities'), '')?.id
    const job = e && firstOf(await get(a, `/api/public/careers/${e}/jobs`), '')
    return job ? { entityId: e, code: job.code } : null
  },
  '/certificate/:number': async (a) => ((await get(a, '/api/learning/admin/assignments')) || []).find((x) => x.certificate_no)?.certificate_no,
}
const fill = (pattern, v) => pattern.replace(/:(\w+)/g, (_, k) => encodeURIComponent(typeof v === 'object' ? v[k] : v))

const cache = new Map()
const once = (key, fn) => { if (!cache.has(key)) cache.set(key, fn()); return cache.get(key) }
const adminApi = () => once('api:admin', () => apiAs('admin'))
const valuesFor = (role) => once(`vals:${role === 'public' ? 'admin' : role}`, async () => {
  const out = {}
  const admin = await adminApi()
  const own = role === 'admin' || role === 'public' ? admin : await once(`api:${role}`, () => apiAs(role))
  for (const [pattern, fn] of Object.entries(RESOLVE)) {
    let v = await fn(own)
    let probe = false
    if (v == null && own !== admin) { v = await fn(admin); probe = v != null }
    out[pattern] = v == null ? null : { v, probe }
  }
  return out
})
const peopleFor = (selfId) => once(`people:${selfId}`, async () => {
  const emps = (await get(await adminApi(), '/api/employees')) || []
  return emps.filter((e) => e.reporting_manager_id === selfId).map((e) => e.id)
})

// the visits one role makes, plus the routes it skips
async function plan(role) {
  const kind = ROLE_KIND[role]
  const pub = role === 'public'
  const vals = await valuesFor(role)
  const visits = []
  const skips = []
  const extra = pub && (!ROUTE_RE || ROUTE_RE.test('/dashboard')) ? [{ pattern: '/dashboard (signed out)', path: '/dashboard', expect: '/login', guard: null, allowed: true }] : []
  for (const r of ROUTES) {
    if (r.isPublic !== pub) continue
    const allowed = !r.guard || r.guard.includes(kind)
    const base = { pattern: r.pattern, guard: r.guard, allowed: pub || allowed, expect: EXPECT[r.pattern] }
    if (r.pattern === '/*') { visits.push({ ...base, path: '/no-such-page-crawl' }); continue }
    if (!r.pattern.includes(':')) { visits.push({ ...base, path: r.pattern }); continue }
    if (TOKEN_ROUTES.includes(r.pattern)) {
      visits.push({ ...base, path: fill(r.pattern, BAD_TOKEN), note: 'invalid token (a real one is not readable)' })
      continue
    }
    const v = vals[r.pattern]
    if (!v) { skips.push({ ...base, reason: RESOLVE[r.pattern] ? 'no record of this kind on the stack' : 'no way to find a value' }); continue }
    const note = r.pattern === '/certificate/:number' ? 'no k= signature (only in the QR)' : undefined
    visits.push({ ...base, path: fill(r.pattern, v.v), probe: v.probe && allowed, note })
  }
  return { visits: [...extra, ...visits], skips }
}

// ---------- what the page shows ----------
function scanPage({ keys, prefixes }) {
  const vis = (el) => {
    if (!el) return false
    const r = el.getBoundingClientRect()
    if (!r.width || !r.height) return false
    const s = getComputedStyle(el)
    return s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) !== 0
  }
  const desc = (el) => {
    if (!el?.tagName) return String(el)
    const tid = el.getAttribute('data-testid')
    const cls = typeof el.className === 'string' && el.className.trim() ? `.${el.className.trim().split(/\s+/).slice(0, 3).join('.')}` : ''
    const txt = (el.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 40)
    return `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}${tid ? `[data-testid=${tid}]` : ''}${cls}${txt ? ` "${txt}"` : ''}`
  }
  const main = document.querySelector('main')
  const root = main || document.body
  const dialogs = [...document.querySelectorAll('[role="dialog"],[aria-modal="true"]')].filter(vis)
  let text = root.innerText || ''
  for (const b of root.querySelectorAll('[data-testid="mfa-setup-banner"],[data-testid="plan-banner"],[data-testid="verify-email-banner"]')) {
    text = text.replace(b.innerText, '')
  }
  const pageText = text.trim()
  const all = [pageText, ...dialogs.map((d) => d.innerText), `title: ${document.title}`].join('\n')
  const bad = []
  for (const [token, re] of [['undefined', /\bundefined\b/], ['NaN', /\bNaN\b/], ['null', /\bnull\b/],
    ['[object Object]', /\[object Object\]/], ['Invalid Date', /Invalid Date/]]) {
    const m = re.exec(all)
    if (m) bad.push({ token, near: all.slice(Math.max(0, m.index - 50), m.index + token.length + 50).replace(/\s+/g, ' ') })
  }
  const keySet = new Set(keys)
  const isKey = (s) => keySet.has(s) || (/^[a-z][\w-]*(\.[\w-]+)+$/.test(s)
    && !/\.(com|in|org|net|io|ae|sa|co|uk|pdf|png|jpe?g|csv|xlsx?|json|js|html|txt|zip|xml)$/i.test(s)
    && (prefixes.includes(s.split('.')[0]) || s.split('.').length >= 3))
  const raw = new Set()
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const s = n.nodeValue.trim()
    if (!s || s.length > 80 || /\s/.test(s)) continue
    const p = n.parentElement
    if (!p || ['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(p.tagName) || !vis(p)) continue
    if (isKey(s)) raw.add(`text: ${s}`)
  }
  for (const el of document.querySelectorAll('[placeholder],[aria-label],[title]')) {
    for (const a of ['placeholder', 'aria-label', 'title']) {
      const v = el.getAttribute(a)?.trim()
      if (v && !/\s/.test(v) && isKey(v)) raw.add(`${a}: ${v}`)
    }
  }
  const SMALL = new Set(['a', 'an', 'and', 'the', 'of', 'to', 'for', 'in', 'on', 'or', 'at', 'by', 'with', 'vs', 'per', 'via'])
  const notTitle = (s0) => {
    const s = s0.replace(/\s+/g, ' ').trim().replace(/\s*\(?\d+\)?$/, '')
    if (!s || s.split(' ').length > 8 || /[.?!:]$/.test(s) || s.includes(',')) return false
    return s.split(' ').some((w, i) => /^[a-z]/.test(w) && !/[A-Z]/.test(w.slice(1)) && !(i > 0 && SMALL.has(w.replace(/[^a-z]/g, ''))))
  }
  const heads = [
    ...[...root.querySelectorAll('h1, h2')].map((e) => [e.tagName.toLowerCase(), e]),
    ...dialogs.flatMap((d) => [...d.querySelectorAll('h1, h2')].map((e) => [`dialog ${e.tagName.toLowerCase()}`, e])),
    ...[...document.querySelectorAll('thead th, [role="columnheader"]')].map((e) => ['th', e]),
    ...[...document.querySelectorAll('[role="tab"]')].map((e) => ['tab', e]),
  ]
  const title = []
  for (const [where, e] of heads) {
    if (!vis(e)) continue
    const t = (e.innerText || '').trim().replace(/\s+/g, ' ')
    if (t && notTitle(t) && !title.some((x) => x.text === t)) title.push({ where, text: t.slice(0, 100) })
  }
  const spinner = [...root.querySelectorAll('.animate-spin')].some(vis)
  const alerts = [...root.querySelectorAll('[role="alert"]')].filter(vis).map((e) => e.innerText.trim().replace(/\s+/g, ' ').slice(0, 200)).filter(Boolean)
  const crash = document.querySelector('[data-testid="page-error"]') ? document.querySelector('[data-testid="page-error"]').innerText.replace(/\s+/g, ' ').slice(0, 200) : null
  const sw = document.documentElement.scrollWidth
  const iw = window.innerWidth
  let culprits = []
  if (sw > iw + 1) {
    const over = []
    for (const el of document.querySelectorAll('body *')) {
      const r = el.getBoundingClientRect()
      if (!r.width || r.right <= iw + 1) continue
      let p = el.parentElement
      let clipped = false
      while (p && p !== document.body) { if (getComputedStyle(p).overflowX !== 'visible') { clipped = true; break } p = p.parentElement }
      if (!clipped) over.push(el)
      if (over.length > 300) break
    }
    culprits = over.filter((el) => !over.some((o) => o !== el && el.contains(o))).slice(0, 4)
      .map((el) => `${desc(el)} (right ${Math.round(el.getBoundingClientRect().right)}px)`)
  }
  // empty space below the app: something (often absolute or screen-reader text) reaches past the shell's bottom
  const shell = document.querySelector('[data-testid="app-shell"]')
  let tall = null
  if (shell) {
    const sh = document.documentElement.scrollHeight
    const y = window.scrollY
    const bottom = shell.getBoundingClientRect().bottom + y
    if (sh > bottom + 1) {
      // no box clips it: a scroll box clips an absolute element only from its containing block up
      const escapes = (el) => {
        const pos = getComputedStyle(el).position
        if (pos === 'fixed') return false
        let seek = pos === 'absolute'
        for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
          const cs = getComputedStyle(p)
          if (cs.position === 'fixed') return false
          if (seek) { if (cs.position === 'static' && cs.transform === 'none') continue; seek = false }
          if (cs.overflowY !== 'visible') return false
          if (cs.position === 'absolute') seek = true
        }
        return true
      }
      const under = []
      for (const el of document.querySelectorAll('body *')) {
        const r = el.getBoundingClientRect()
        if ((!r.width && !r.height) || r.bottom + y <= bottom + 1) continue
        if (escapes(el)) under.push(el)
        if (under.length > 300) break
      }
      tall = { scrollHeight: sh, shellBottom: Math.round(bottom),
        culprits: under.filter((el) => !under.some((o) => o !== el && el.contains(o))).slice(0, 4)
          .map((el) => `${desc(el)} (bottom ${Math.round(el.getBoundingClientRect().bottom + y)}px)`) }
    }
  }
  return {
    hasMain: !!main, textLen: pageText.length, pageText: pageText.slice(0, 300), bad, raw: [...raw].slice(0, 20), title,
    spinner, alerts, crash, sideways: sw > iw + 1 ? { scrollWidth: sw, innerWidth: iw, culprits } : null, tall,
  }
}

// ---------- the Add / New / Create dialog ----------
function markAddButton() {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' }
  for (const d of document.querySelectorAll('[role="dialog"],[aria-modal="true"],.modal-backdrop')) d.setAttribute('data-crawl-seen', '1')
  const root = document.querySelector('main') || document.body
  const name = (b) => (b.getAttribute('aria-label') || b.innerText || '').trim().replace(/\s+/g, ' ')
  const btn = [...root.querySelectorAll('button, [role="button"]')]
    .filter((b) => vis(b) && !b.disabled && !(b.type === 'submit' && b.closest('form')) && !b.closest('[role="dialog"]'))
    .find((b) => /^\+?\s*(add|new|create)\b/i.test(name(b)) && !/^add to\b/i.test(name(b)))
  if (!btn) return null
  btn.setAttribute('data-crawl-add', '1')
  return name(btn).slice(0, 80)
}
function newDialog() {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' }
  const d = [...document.querySelectorAll('[role="dialog"],[aria-modal="true"],.modal-backdrop')].filter((e) => vis(e) && !e.closest('[data-crawl-seen]'))
  if (!d.length) return false
  const box = d.map((e) => (e.matches('[role="dialog"],[aria-modal="true"]') ? e : e.querySelector('[role="dialog"],[aria-modal="true"]') || e.firstElementChild || e))[0]
  box.setAttribute('data-crawl-dialog', '1')
  return true
}
function checkDialog() {
  const box = document.querySelector('[data-crawl-dialog]')
  if (!box) return null
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' }
  const desc = (el) => (el?.tagName ? `${el.tagName.toLowerCase()}${el.getAttribute('data-testid') ? `[data-testid=${el.getAttribute('data-testid')}]` : ''}${typeof el.className === 'string' ? `.${el.className.trim().split(/\s+/).slice(0, 3).join('.')}` : ''}` : String(el))
  const iw = window.innerWidth
  const ih = window.innerHeight
  const r = box.getBoundingClientRect()
  const issues = []
  if (r.left < -1 || r.right > iw + 1) issues.push(`dialog is ${Math.round(r.width)}px wide, spans ${Math.round(r.left)}..${Math.round(r.right)} on a ${iw}px screen`)
  if (document.documentElement.scrollWidth > iw + 1) issues.push(`page scrolls sideways with the dialog open (${document.documentElement.scrollWidth}px)`)
  const title = (box.querySelector('h1, h2, h3')?.innerText || box.getAttribute('aria-label') || '').trim().slice(0, 80)
  const unreachable = []
  for (const b of [...box.querySelectorAll('button')].filter(vis).slice(0, 40)) {
    b.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' })
    const br = b.getBoundingClientRect()
    const nm = (b.getAttribute('aria-label') || b.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 40) || desc(b)
    if (br.top < 0 || br.bottom > ih + 1 || br.left < 0 || br.right > iw + 1) { unreachable.push(`${nm}: off screen (${Math.round(br.left)},${Math.round(br.top)})`); continue }
    const hit = document.elementFromPoint(br.left + br.width / 2, br.top + br.height / 2)
    if (!hit || !(hit === b || b.contains(hit))) unreachable.push(`${nm}: covered by ${desc(hit)}`)
  }
  return { title, issues, unreachable, height: Math.round(r.height), width: Math.round(r.width) }
}

// ---------- one signed-in browser ----------
const expiresIn = (jwt) => { try { return JSON.parse(Buffer.from(jwt.split('.')[1], 'base64url').toString()).exp * 1000 - Date.now() } catch { return 0 } }
async function setSession(page, s) {
  for (let i = 0; i < 3; i++) {
    try {
      await page.evaluate((x) => {
        localStorage.setItem('token', x.token)
        localStorage.setItem('refresh_token', x.refresh || '')
        localStorage.setItem('user', JSON.stringify(x.user))
      }, s)
      return
    } catch { await page.waitForTimeout(500) }
  }
}

const LEAK_KEYS = new Set(['phone', 'mobile', 'alt_phone', 'whatsapp', 'whatsapp_phone', 'personal_email', 'emergency_phone', 'monthly_salary',
  'salary', 'basic', 'basic_salary', 'ctc', 'annual_ctc', 'gross', 'net_pay', 'bank_account', 'account_number', 'bank_account_number',
  'ifsc', 'iban', 'pan', 'pan_number', 'aadhaar', 'aadhaar_number', 'aadhaar_last4', 'uan', 'passport', 'passport_number', 'emirates_id',
  'address', 'current_address', 'permanent_address', 'date_of_birth', 'dob'])
const PHONE_KEYS = new Set(['phone', 'mobile', 'alt_phone', 'whatsapp', 'whatsapp_phone'])
const PERSON_KEY = /^(employees?|person|people|holder|manager|members?|reports|reportees|team|mentor|buddy|owner|approver|requester|colleagues?)$/i
function findLeaks(json, self, reports) {
  const found = []
  const filled = (x) => x != null && x !== '' && x !== 0 && !(typeof x === 'string' && /[•*]|X{3,}|x{4,}/.test(x))
  const walk = (v, key, depth) => {
    if (depth > 8 || v == null || typeof v !== 'object') return
    if (Array.isArray(v)) { for (const x of v.slice(0, 300)) walk(x, key, depth + 1); return }
    const pid = v.employee?.id ?? v.employee_id ?? ((PERSON_KEY.test(key || '') || 'employee_code' in v || 'email' in v) && Number.isInteger(v.id) ? v.id : null)
    if (pid != null && pid !== self) {
      const isReport = reports.includes(pid)
      const fields = Object.keys(v).filter((k) => LEAK_KEYS.has(k) && filled(v[k]) && !(isReport && PHONE_KEYS.has(k)))
      if (fields.length) found.push({ person: pid, direct_report: isReport, fields })
    }
    for (const [k, x] of Object.entries(v)) walk(x, k, depth + 1)
  }
  walk(json, '', 0)
  return found
}

function watch(page, st) {
  page.on('console', (m) => { if (m.type() === 'error') { st.seen.console++; st.cur?.console.push({ text: m.text().slice(0, 400), phase: st.cur.phase }) } })
  page.on('pageerror', (e) => st.cur?.pageerrors.push({ text: firstLine(e), stack: String(e?.stack || '').split('\n').slice(1, 3).join(' | ').slice(0, 300), phase: st.cur?.phase }))
  page.on('dialog', (d) => { st.cur?.native.push(`${d.type()}: ${d.message().slice(0, 150)}`); (d.type() === 'beforeunload' ? d.accept() : d.dismiss()).catch(() => {}) })
  page.on('popup', (p) => { p.close().catch(() => {}) })
  page.on('requestfailed', (req) => {
    const err = req.failure()?.errorText || ''
    if (/ERR_ABORTED|ERR_BLOCKED_BY_CLIENT/.test(err)) return
    st.cur?.failed.push({ method: req.method(), url: short(req.url()), error: err })
  })
  page.on('response', async (res) => {
    const b = st.cur
    if (!b) return
    const req = res.request()
    const url = res.url()
    const status = res.status()
    const method = req.method()
    const api = pathOf(url).startsWith('/api/')
    st.seen.http++
    if (api && method === 'GET') b.gets.push({ url: short(url), status })
    if (api && !['GET', 'HEAD', 'OPTIONS'].includes(method) && !/\/api\/auth\//.test(url) && b.phase === 'page') b.writes.push({ method, url: short(url), status })
    if (status >= 400) {
      let body = ''
      try { const t = await res.text(); const j = JSON.parse(t); body = [j.code, j.detail, j.title].filter((x) => typeof x === 'string').join(' | ') } catch { /* not json */ }
      b.http.push({ method, url: short(url), status, body: body.slice(0, 200), phase: b.phase })
    } else if (st.leak && api && method === 'GET' && status === 200 && (res.headers()['content-type'] || '').includes('json')) {
      try { const j = await res.json(); st.seen.json++; for (const l of findLeaks(j, st.leak.self, st.leak.reports)) b.leaks.push({ url: short(url), ...l }) } catch { /* gone */ }
    }
  })
}

async function settle(page) {
  for (let i = 0; i < 12; i++) {
    const busy = await page.evaluate(() => [...(document.querySelector('main') || document.body).querySelectorAll('.animate-spin')]
      .some((e) => e.getBoundingClientRect().width > 0)).catch(() => false)
    if (!busy) break
    await page.waitForTimeout(500)
  }
  await page.waitForTimeout(300)
}

const ALLOW_MSG = /not allowed|permission|access|only (hr|admin|managers?|the)|don't have|do not have|can'?t (see|open|view)|cannot (see|open|view)|not available|forbidden|ask (hr|your)|not found|no longer|doesn'?t exist|does not exist|isn'?t yours|not yours/i

async function addDialog(page, st, add) {
  const name = await page.evaluate(markAddButton).catch(() => null)
  if (!name) return
  if (!await page.locator('[data-crawl-add="1"]').count() && !await page.evaluate(markAddButton).catch(() => null)) return
  const before = page.url()
  st.cur.phase = 'dialog'
  const blocked = []
  const blocker = (route) => {
    const r = route.request()
    if (['GET', 'HEAD', 'OPTIONS'].includes(r.method()) || /\/api\/auth\//.test(r.url())) return route.continue()
    blocked.push(`${r.method()} ${short(r.url())}`)
    return route.abort('blockedbyclient')
  }
  await page.route('**/api/**', blocker)
  try {
    try {
      await page.locator('[data-crawl-add="1"]').first().click({ timeout: 6000 })
    } catch (e) {
      add('dialog', { button: name, issue: 'the button cannot be clicked', detail: firstLine(e).slice(0, 250) })
      return
    }
    let open = false
    for (let i = 0; i < 8 && !open; i++) { await page.waitForTimeout(250); open = await page.evaluate(newDialog).catch(() => false) }
    if (blocked.length) add('add-wrote', { button: name, blocked })
    if (!open) {
      if (page.url() !== before) add('add-info', { button: name, result: `opened ${short(page.url())}` })
      else {
        const sw = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth).catch(() => 0)
        add('add-info', { button: name, result: 'no dialog (inline form or panel)' })
        if (sw > 1) add('dialog', { button: name, issue: `the inline form makes the page scroll sideways by ${sw}px` })
      }
      return
    }
    if (st.vp === 'desktop') {
      try {
        const r = await new AxeBuilder({ page }).include('[data-crawl-dialog]').withTags(AXE_TAGS).options({ resultTypes: ['violations'] }).analyze()
        for (const v of r.violations.filter((x) => ['serious', 'critical'].includes(x.impact))) {
          add('axe', { scope: `dialog "${name}"`, id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length,
            targets: v.nodes.slice(0, 3).map((n) => `${n.target.join(' ')} :: ${n.html.slice(0, 120)}`) })
        }
      } catch (e) { add('crawler-error', { step: 'axe dialog', error: firstLine(e) }) }
    }
    const c = await page.evaluate(checkDialog).catch((e) => ({ error: firstLine(e) }))
    if (c?.error) add('crawler-error', { step: 'check dialog', error: c.error })
    else if (c) {
      for (const issue of c.issues) add('dialog', { button: name, dialog: c.title, issue })
      if (c.unreachable.length) add('dialog', { button: name, dialog: c.title, issue: 'buttons not reachable', buttons: c.unreachable })
      add('add-info', { button: name, result: `dialog "${c.title}" ${c.width}x${c.height}` })
    }
    await page.keyboard.press('Escape')
    await page.waitForTimeout(400)
    let still = await page.locator('[data-crawl-dialog]').isVisible().catch(() => false)
    if (still) {
      const close = page.locator('[data-crawl-dialog]').getByRole('button', { name: /^(cancel|close)$/i }).first()
      const how = await close.count() ? 'cancel' : null
      if (how) { await close.click({ timeout: 3000 }).catch(() => {}); await page.waitForTimeout(400) }
      still = await page.locator('[data-crawl-dialog]').isVisible().catch(() => false)
      add('dialog', { button: name, dialog: c?.title, issue: still ? 'neither Escape nor Cancel/Close closes the dialog' : 'Escape does not close the dialog (Cancel/Close does)' })
      if (still) await page.reload({ waitUntil: 'domcontentloaded' }).catch(() => {})
    }
  } finally {
    await page.unroute('**/api/**', blocker).catch(() => {})
    st.cur.phase = 'page'
  }
}

async function visit(page, st, v) {
  const b = { console: [], pageerrors: [], http: [], gets: [], writes: [], leaks: [], native: [], failed: [], phase: 'page' }
  st.cur = b
  const base = { role: st.role, vp: st.vp, route: v.pattern, path: v.path }
  const add = (kind, rec) => report({ kind, ...base, ...rec })
  const t0 = Date.now()
  let navError = null
  const go = async () => {
    navError = null
    await page.goto(v.path, { waitUntil: 'domcontentloaded', timeout: 30_000 }).catch((e) => { navError = firstLine(e) })
    return page.waitForLoadState('networkidle', { timeout: 12_000 }).then(() => true, () => false)
  }
  let idle = await go()
  let ms = Date.now() - t0
  await settle(page)
  let final = pathOf(page.url())
  if (st.sess && final.startsWith('/login')) {
    add('session-lost', { detail: 'sent to the sign-in page; signing in again and retrying', after: st.prevPath })
    await setSession(page, st.sess)
    idle = await go()
    ms = Date.now() - t0
    await settle(page)
    final = pathOf(page.url())
  }
  if (navError) add('nav-error', { error: navError })
  const want = v.expect || pathOf(new URL(v.path, 'http://x').href)
  const guarded = !v.allowed
  if (guarded) {
    if (final === '/dashboard') {
      report({ kind: 'visit', ...base, final, ms, status: 'guard-redirect' })
      flushErrors(b, add, st, true)
      return
    }
    add('wrong-role', { issue: `the page is only for ${v.guard.join('/')} but opened for ${ROLE_KIND[st.role]}`, final })
  } else if (final !== want) {
    add('redirect', { to: final, expected: want })
  }
  if (!idle) add('slow', { detail: 'network not idle after 12 s' })
  else if (ms > 5000) add('slow', { detail: `network idle after ${(ms / 1000).toFixed(1)} s` })

  const s = await page.evaluate(scanPage, { keys: KEYS, prefixes: PREFIXES }).catch((e) => ({ error: firstLine(e) }))
  if (s.error) add('crawler-error', { step: 'scan', error: s.error })
  else {
    const forbidden = b.http.filter((h) => h.status === 403 && h.method === 'GET')
    if (s.crash) { add('blank', { issue: 'error boundary: the page crashed', text: s.crash }); st.strict.push(`${v.path}: crash`) }
    else if (s.textLen < 2) { add('blank', { issue: 'no text in the main area', forbidden: forbidden.map((h) => h.url) }); st.strict.push(`${v.path}: blank`) }
    else if (s.spinner && s.textLen < 40) { add('blank', { issue: 'still loading (spinner) after the network went idle', text: s.pageText }); st.strict.push(`${v.path}: spinner`) }
    if (forbidden.length && !s.crash && s.textLen >= 2) {
      const msg = s.alerts.length > 0 || ALLOW_MSG.test(s.pageText)
      add('forbidden', { apis: forbidden.map((h) => `${h.url} ${h.body}`.trim()), message_shown: msg, alerts: s.alerts, text: s.pageText.slice(0, 160) })
    }
    if (s.alerts.length) add('alerts', { alerts: s.alerts })
    for (const x of s.bad) add('bad-text', x)
    for (const x of s.raw) add('raw-key', { key: x })
    for (const x of s.title) if (!(v.pattern.includes(':') && x.where === 'h1')) add('title-case', x)
    if (s.sideways) add('sideways', s.sideways)
    if (s.tall) add('tall', s.tall)
    if (v.probe) {
      const detail = b.gets.filter((g) => /\/\d+(\/|\?|$)|\/[A-Z]+-\d/.test(g.url))
      add('idor-probe', { detail, text: s.pageText.slice(0, 200), message_shown: s.alerts.length > 0 || ALLOW_MSG.test(s.pageText) })
    }
  }
  if (st.vp === 'desktop' && !s.error && !QUICK) {
    try {
      const r = await new AxeBuilder({ page }).withTags(AXE_TAGS).options({ resultTypes: ['violations'] }).analyze()
      for (const x of r.violations.filter((y) => ['serious', 'critical'].includes(y.impact))) {
        add('axe', { scope: 'page', id: x.id, impact: x.impact, help: x.help, nodes: x.nodes.length,
          targets: x.nodes.slice(0, 3).map((n) => `${n.target.join(' ')} :: ${n.html.slice(0, 120)}`) })
      }
    } catch (e) { add('crawler-error', { step: 'axe', error: firstLine(e) }) }
  }
  if (!s.error && !s.crash && s.textLen >= 2 && !QUICK) {
    try { await addDialog(page, st, add) } catch (e) { add('crawler-error', { step: 'dialog', error: firstLine(e) }) }
  }
  report({ kind: 'visit', ...base, final, ms, idle, status: 'ok', note: v.note, probe: v.probe || undefined })
  flushErrors(b, add, st, false)
}

function flushErrors(b, add0, st, redirected) {
  const add = (kind, rec) => add0(kind, redirected ? { ...rec, after_guard_redirect: true } : rec)
  const uniq = (xs, key) => [...new Map(xs.map((x) => [key(x), x])).values()]
  for (const h of uniq(b.http, (x) => `${x.method} ${x.url} ${x.status}`)) {
    if (h.status >= 500) { add('http-5xx', h); st.strict.push(`${h.method} ${h.url} ${h.status}`) }
    else if (!redirected) add('http-4xx', h)
  }
  for (const e of uniq(b.pageerrors, (x) => x.text)) { add('pageerror', e); st.strict.push(`pageerror ${e.text}`) }
  for (const c of uniq(b.console, (x) => x.text)) {
    if (/Failed to load resource|Download the React DevTools/.test(c.text)) continue
    if (c.phase === 'dialog' && /ERR_BLOCKED_BY_CLIENT|Network Error/.test(c.text)) continue
    if (!redirected) add('console-error', c)
  }
  for (const f of uniq(b.failed, (x) => `${x.method} ${x.url}`)) add('request-failed', f)
  if (redirected) return
  for (const w of uniq(b.writes, (x) => `${x.method} ${x.url}`)) add('write-on-load', w)
  for (const n of b.native) add('native-dialog', { text: n })
  for (const l of uniq(b.leaks, (x) => `${x.url} ${x.person} ${x.fields.join(',')}`)) add('sensitive', l)
}

async function crawl({ browser, baseURL }, role, vp, visits) {
  const ctx = await browser.newContext({ ...VPS[vp], baseURL, serviceWorkers: 'block', permissions: ['camera', 'geolocation'],
    geolocation: { latitude: 17.4474, longitude: 78.3762 } })
  const st = { role, vp, cur: null, strict: [], sess: null, leak: null, prevPath: null, seen: { console: 0, json: 0, http: 0 } }
  let page = await ctx.newPage()
  watch(page, st)
  const signIn = async () => {
    await page.goto('/login', { waitUntil: 'domcontentloaded' }).catch(() => {})
    if (st.sess) await setSession(page, st.sess)
  }
  if (role !== 'public') {
    st.sess = await apiLogin(role)
    if (role !== 'admin') st.leak = { self: st.sess.user.id, reports: await peopleFor(st.sess.user.id) }
  }
  await signIn()
  const probe = { console: [], pageerrors: [], http: [], gets: [], writes: [], leaks: [], native: [], failed: [], phase: 'page' }
  st.cur = probe
  await page.evaluate(() => console.error('crawl self-test')).catch(() => {})
  await page.waitForTimeout(200)
  report({ kind: 'self-test', role, vp, console_captured: probe.console.some((c) => c.text === 'crawl self-test') })
  for (const v of visits) {
    try {
      if (page.isClosed()) { page = await ctx.newPage(); watch(page, st); await signIn() }
      if (st.sess) {
        if (expiresIn(st.sess.token) < 6 * 60_000) { st.sess = await apiLogin(role); await setSession(page, st.sess) }
        const has = await page.evaluate(() => localStorage.getItem('token')).catch(() => 'unknown')
        if (!has) {
          report({ kind: 'session-lost', role, vp, route: st.prevRoute, path: st.prevPath, detail: 'the token was cleared after this page' })
          await setSession(page, st.sess)
        }
      }
      await visit(page, st, v)
    } catch (e) {
      report({ kind: 'crawler-error', role, vp, route: v.pattern, path: v.path, step: 'visit', error: firstLine(e) })
    }
    st.prevPath = v.path
    st.prevRoute = v.pattern
  }
  report({ kind: 'test-summary', role, vp, visits: visits.length, responses_seen: st.seen.http,
    console_errors_seen: st.seen.console, json_scanned_for_leaks: st.seen.json })
  await ctx.close().catch(() => {})
  return st.strict
}

// ---------- the tests ----------
const chunk = (xs, n, k) => xs.filter((_, i) => i % n === k)

for (const role of ROLES) {
  for (const vp of VP_NAMES) {
    const parts = role === 'public' ? 1 : PARTS
    for (let k = 0; k < parts; k++) {
      const name = role === 'public' ? `crawl public pages, ${vp}` : `crawl ${role}, ${vp}, part ${k + 1} of ${parts}`
      test(name, async ({ browser, baseURL }) => {
        test.setTimeout(50 * 60_000)
        const { visits, skips } = await plan(role)
        const mine = role === 'public' ? visits : chunk(visits, parts, k)
        if (k === 0) for (const s of skips) report({ kind: 'skip', role, vp, route: s.pattern, reason: s.reason })
        test.skip(!mine.length, 'no routes match the filters')
        const strict = await crawl({ browser, baseURL }, role, vp, mine)
        if (STRICT) expect(strict, 'CRAWL_STRICT: 5xx, page errors or blank pages').toEqual([])
      })
    }
  }
}
