import { chromium } from 'file:///C:/Users/Abhishek/Downloads/HRMS/frontend/node_modules/playwright/index.mjs'
import fs from 'node:fs'
const CREDS = JSON.parse(fs.readFileSync('itco_creds.json', 'utf8'))
const API = 'http://127.0.0.1:8041', WEB = 'http://127.0.0.1:5195'
const OUT = 'C:/Users/Abhishek/Downloads/HRMS/docs/qa_evidence/2026-12-11/screens/'
const exe = process.argv[2]
async function session(email, pw) {
  const r = await fetch(`${API}/api/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password: pw }) })
  const d = await r.json()
  if (!d.access_token) throw new Error(`login ${email}: ${r.status}`)
  d.user = await (await fetch(`${API}/api/auth/me`, { headers: { Authorization: `Bearer ${d.access_token}` } })).json()
  return d
}
const browser = await chromium.launch({ executablePath: exe })
async function shoot(who, pw, pages, mobile = false) {
  const s = await session(who, pw)
  const ctx = await browser.newContext(mobile ? { viewport: { width: 390, height: 844 }, isMobile: true } : { viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  await page.goto(WEB + '/login')
  await page.evaluate((s) => { localStorage.setItem('token', s.access_token); localStorage.setItem('refresh_token', s.refresh_token); localStorage.setItem('user', JSON.stringify(s.user)) }, s)
  for (const [name, path] of pages) {
    await page.goto(WEB + path); await page.waitForLoadState('networkidle').catch(() => {}); await page.waitForTimeout(1500)
    const h = await page.locator('h1').first().textContent({ timeout: 2000 }).catch(() => '')
    await page.screenshot({ path: OUT + name + '.png', fullPage: true }); console.log('saved', name, '|', new URL(page.url()).pathname, '|', (h || '').trim().slice(0, 60))
  }
  await ctx.close()
}
const st = JSON.parse(fs.readFileSync('hire_state.json', 'utf8'))
await shoot('priya@nimbuslabs.example', CREDS.admin, [['00a_requisition', '/hiring/requisitions'], ['00b_application_ishaan', `/hiring/applications/${st.app}`],
  ['00c_interview_round1', '/hiring/interviews/1'], ['00d_interview_round2', '/hiring/interviews/2'], ['12_agreements', '/agreements'], ['13_journeys', '/journeys']])
await browser.close()
