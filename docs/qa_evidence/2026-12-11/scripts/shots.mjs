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
await shoot('priya@nimbuslabs.example', CREDS.admin, [
  ['01_vacancy', `/hiring/vacancies/${st.vid}`], ['02_hiring_pipeline', '/hiring'], ['03_joiner_ishaan', `/joiners/${st.cid}`],
  ['04_agreement_nda', `/agreements/${st.nda}`], ['05_onboarding_journey', '/journeys/2'], ['06_asset_register', '/asset-register'],
  ['07_asset_laptop', '/asset-register/2'], ['08_employee_ishaan', `/employees/${st.emp_id}`], ['09_employees', '/employees'], ['10_payroll', '/payroll'],
  ['11_exits', '/exits']])
await shoot('ishaan.bhatt@example.com', CREDS.ishaan, [['20_ishaan_punch_phone', '/punch'], ['21_ishaan_my_assets_phone', '/my-assets'], ['22_ishaan_inbox_phone', '/inbox']], true)
await shoot('nikhil@nimbuslabs.example', CREDS.common, [['30_nikhil_inbox_it_tasks', '/inbox']])
await browser.close()
