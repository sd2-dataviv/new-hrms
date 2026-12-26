// §74 (§66 phase 8): succession and workforce reports. HR leadership marks a critical role and names successors
// (desktop, phone, axe); a department head proposes, another manager and an employee get 403, HR accepts; a talent
// review shows the 9-box as input only; staff movement balances and a number opens its people; the headcount on a
// past date follows a dated type change; time per hiring stage. Pictures go to P8_SHOTS or the test's output folder.
import fs from 'node:fs'
import path from 'node:path'
import AxeBuilder from '@axe-core/playwright'
import { request } from '@playwright/test'
import { test, expect, apiAs, apiLogin, API_URL } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PASSWORD = `P8-${TAG}-Check!9`
const PHONE_SIZE = { width: 390, height: 844 }
const ROLE = `Plant Head ${TAG}`
// a day as the server counts it (the demo company's site is in India)
const day = (n) => new Date(Date.now() + n * 86_400_000).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })

let admin, entityId, plant, quality, boss, other, holder, asha, bina, chandra, typed, roleId, reviewId
const made = { employees: [], departments: [] }

test.describe.configure({ mode: 'serial' })

function shotDir() {
  const dir = process.env.P8_SHOTS || test.info().outputPath()
  fs.mkdirSync(dir, { recursive: true })
  return dir
}
const shot = (page, name) => page.screenshot({ path: path.join(shotDir(), `${name}.png`), fullPage: true })

async function phoneShot(page, name) {
  const before = page.viewportSize()
  await page.setViewportSize(PHONE_SIZE)
  await page.waitForTimeout(300)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  await shot(page, `${name}-phone`)
  await page.setViewportSize(before)
  expect(wide, `${name}: no sideways scroll on a phone`).toBeLessThanOrEqual(1)
}

async function axe(page, where) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  const bad = r.violations.filter((v) => ['serious', 'critical'].includes(v.impact))
  expect(bad.map((v) => `${where}: ${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

async function person(role, extra = {}) {
  const email = `p8.${role}.${TAG}.${made.employees.length}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `P8 ${extra.label || role} ${TAG}`, email, password: PASSWORD, role,
    designation: 'QA', monthly_salary: 30000, ...Object.fromEntries(Object.entries(extra).filter(([k]) => k !== 'label')) } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.employees.push(p.id)
  return { ...p, creds: { email, password: PASSWORD } }
}

async function as(creds) {
  const s = await apiLogin(creds)
  return request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${s.token}` } })
}

async function signIn(page, creds, where) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(where)
}

async function department(name, headId) {
  const r = await admin.post('/api/departments', { data: { name, head_id: headId } })
  expect(r.status(), await r.text()).toBe(201)
  const d = await r.json()
  made.departments.push(d.id)
  return d
}

async function pick(page, id, who) {
  await page.getByTestId(id).fill(who.name.split(' ').slice(0, 2).join(' '))
  await page.getByTestId(`${id}-pick-${who.id}`).click()
}

test.beforeAll(async () => {
  test.setTimeout(120_000)
  admin = await apiAs('admin')
  const ents = await (await admin.get('/api/org/entities')).json()
  entityId = (ents.find((e) => e.is_default) || ents[0]).id
  boss = await person('manager', { label: 'Boss' })
  other = await person('manager', { label: 'Other' })
  plant = await department(`Plant P8 ${TAG}`, boss.id)
  quality = await department(`Quality P8 ${TAG}`, other.id)
  holder = await person('employee', { label: 'Holder', department: plant.name, reporting_manager_id: boss.id })
  asha = await person('employee', { label: 'Asha' })
  bina = await person('employee', { label: 'Bina' })
  chandra = await person('employee', { label: 'Chandra' })
  typed = await person('employee', { label: 'Typed', join_date: '2026-01-05' })
})

test.afterAll(async () => {
  test.setTimeout(120_000)
  if (roleId) await admin.post(`/api/succession/roles/${roleId}/retire`, { data: { reason: 'test clean-up' } })
  for (const id of made.employees.reverse()) {
    const r = await admin.delete(`/api/employees/${id}`)
    if (r.status() !== 204) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  }
  for (const id of made.departments) await admin.put(`/api/departments/${id}`, { data: { is_active: false } })
})

test('HR leadership marks a critical role and names successors with readiness', async ({ page }) => {
  await signIn(page, 'admin', '/succession')
  await expect(page.getByTestId('succession-page')).toBeVisible()
  await expect(page.getByTestId('succ-restricted')).toBeVisible()
  await page.getByTestId('succ-new-role').click()
  const dlg = page.getByTestId('succ-role-dialog')
  await dlg.getByTestId('succ-role-entity').selectOption(String(entityId))
  await dlg.getByTestId('succ-role-title').fill(ROLE)
  await dlg.getByTestId('succ-role-department').selectOption(String(plant.id))
  await pick(page, 'role-holder', holder)
  await dlg.getByTestId('succ-role-save').click()
  await expect(page.getByTestId('succ-role-page')).toBeVisible()
  roleId = Number(page.url().match(/roles\/(\d+)/)[1])
  await expect(page.getByTestId('succ-holder')).toContainText(holder.name)

  for (const [who, ready] of [[asha, 'ready_now'], [bina, '3_plus_years']]) {
    await page.getByTestId('succ-add').click()
    await pick(page, 'succ-person', who)
    await page.getByTestId(`succ-readiness-${ready}`).check()
    await page.getByTestId('succ-successor-save').click()
    await expect(page.getByTestId('succ-successor-dialog')).toBeHidden()
  }
  const slate = page.getByTestId('succ-slate')
  await expect(slate).toContainText(asha.name)
  await expect(slate).toContainText('Ready Now')
  await expect(slate).toContainText('3+ Years')
  await expect(page.getByTestId('succ-gaps')).toContainText('No gaps')
  await shot(page, 'p8-role')
  await axe(page, 'role page')
  await phoneShot(page, 'p8-role')
  await page.goto('/succession')
  await expect(page.getByTestId(`succ-role-${roleId}`)).toContainText(ROLE)
  await axe(page, 'succession list')
  await phoneShot(page, 'p8-roles')
})

test('a department head proposes, another manager and an employee get 403, HR accepts', async ({ page, browser }) => {
  const bossApi = await as(boss.creds)
  const r = await bossApi.post(`/api/succession/roles/${roleId}/successors`, { data: { employee_id: chandra.id,
    readiness: '1_2_years', note: 'Runs the second shift well' } })
  expect(r.status(), await r.text()).toBe(201)
  const otherApi = await as(other.creds)
  const seen = await otherApi.get(`/api/succession/roles/${roleId}`)
  expect(seen.status()).toBe(403)
  expect((await seen.json()).detail.code).toBe('not_your_role')
  expect((await otherApi.post(`/api/succession/roles/${roleId}/successors`, { data: { employee_id: bina.id,
    readiness: 'ready_now', note: 'Let me in please' } })).status()).toBe(403)
  const empApi = await as(asha.creds)
  expect((await empApi.get(`/api/succession/roles/${roleId}`)).status()).toBe(403)   // nobody sees their own slate
  expect((await empApi.get('/api/succession/roles')).status()).toBe(403)

  await signIn(page, boss.creds, `/succession/roles/${roleId}`)
  await expect(page.getByTestId('succ-role-page')).toBeVisible()
  await expect(page.getByTestId('succ-role-edit')).toHaveCount(0)
  await expect(page.getByTestId('succ-add')).toContainText('Propose Successor')
  await expect(page.getByTestId('succ-proposals')).toContainText('Waiting for HR')
  await phoneShot(page, 'p8-manager')

  const hr = await browser.newContext({ baseURL: test.info().project.use.baseURL })
  const page2 = await hr.newPage()
  await signIn(page2, 'admin', `/succession/roles/${roleId}`)
  const sid = (await (await admin.get(`/api/succession/roles/${roleId}`)).json()).proposals[0].id
  await page2.getByTestId(`succ-accept-${sid}`).click()
  await page2.getByTestId('succ-accept-dialog-ok').click()
  await expect(page2.getByTestId('succ-slate')).toContainText(chandra.name)
  await hr.close()
})

test('a talent review shows the 9-box as input only and records decisions', async ({ page }) => {
  const r = await admin.post('/api/succession/reviews', { data: { name: `Plant review ${TAG}`, department_ids: [plant.id] } })
  expect(r.status(), await r.text()).toBe(201)
  const rv = await r.json()
  reviewId = rv.id
  const s = rv.roles.find((x) => x.id === roleId).successors.find((x) => x.employee.id === bina.id)
  await signIn(page, 'admin', `/succession/reviews/${reviewId}`)
  await expect(page.getByTestId('succ-input-note')).toBeVisible()
  await expect(page.getByTestId(`succ-rv-successor-${s.id}`)).toContainText('3+ Years')
  await page.getByTestId(`succ-rv-readiness-${s.id}`).click()
  await page.getByTestId('succ-decision-to').selectOption('1_2_years')
  await page.getByTestId('succ-decision-note').fill('Agreed in the review')
  await page.getByTestId('succ-decision-save').click()
  await expect(page.getByTestId(`succ-rv-successor-${s.id}`)).toContainText('1-2 Years')
  await expect(page.getByTestId('succ-decisions')).toContainText('readiness')
  await axe(page, 'talent review')
  await page.getByTestId('succ-review-close').click()
  await page.getByTestId('succ-close-confirm-ok').click()
  await expect(page.getByTestId('succ-review-page')).toContainText('Closed')
  await phoneShot(page, 'p8-review')
})

test('staff movement balances, a number opens the people behind it', async ({ page }) => {
  const y = Number(day(0).slice(0, 4))
  for (const [from, to] of [[`${y}-01-01`, day(0)], [`${y - 1}-01-01`, `${y - 1}-12-31`]]) {
    for (const by of ['department', 'site', 'company']) {
      const m = await (await admin.get('/api/analytics/workforce/movement', { params: { from, to, by } })).json()
      expect(m.balanced, `${from}..${to} by ${by}`).toBe(true)
    }
  }
  await signIn(page, 'admin', '/workforce-reports')
  await page.getByTestId('wf-period').selectOption('this_year')
  await expect(page.getByTestId('wf-balanced')).toContainText('Balances')
  await expect(page.getByTestId('wf-total')).toBeVisible()
  await page.locator('[data-testid^="wf-cell-"]').first().click()
  await expect(page.getByTestId('wf-people-dialog')).toBeVisible()
  await expect(page.getByTestId('wf-people-list')).toBeVisible()
  await page.keyboard.press('Escape')
  await shot(page, 'p8-movement')
  await axe(page, 'staff movement')
  await phoneShot(page, 'p8-movement')
})

test('the headcount on a past date follows a dated type change; the history shows it', async ({ page }) => {
  const u = await admin.put(`/api/employees/${typed.id}`, { data: { employment_type: 'contract' } })
  expect(u.ok(), await u.text()).toBeTruthy()
  const on = async (d) => (await (await admin.get('/api/analytics/workforce/people', { params: { as_of: d } })).json())
    .people.find((p) => p.employee_id === typed.id)
  expect((await on(day(-1))).employment_type).toBe('Full time')
  expect((await on(day(0))).employment_type).toBe('Contract')
  expect((await admin.get('/api/analytics/workforce/headcount', { params: { as_of: day(1) } })).status()).toBe(422)

  await signIn(page, 'admin', '/workforce-reports?tab=headcount')
  await page.getByTestId('wf-asof').fill(day(-1))
  await expect(page.getByTestId('wf-hc-total')).toBeVisible()
  await page.getByTestId('wf-people-toggle').click()
  await expect(page.getByTestId('wf-people-table')).toContainText(typed.name)
  await axe(page, 'headcount on a date')
  await page.goto(`/employees/${typed.id}`)
  await page.getByTestId('eh-toggle').click()
  await expect(page.getByTestId('eh-entries')).toContainText('Contract')
  await phoneShot(page, 'p8-history')
})

test('time per hiring stage', async ({ page }) => {
  const r = await admin.get('/api/recruit/reports/stage-times')
  expect(r.ok(), await r.text()).toBeTruthy()
  expect((await r.json()).summary.stages.map((s) => s.label)).toEqual(['Applied', 'Screening', 'Screened', 'Shortlisted', 'Interview', 'On Hold'])
  await signIn(page, 'admin', '/hiring/reports')
  await expect(page.getByTestId('report-stage-times')).toBeVisible()
  await expect(page.getByTestId('report-csv-stage-times')).toBeVisible()
})
