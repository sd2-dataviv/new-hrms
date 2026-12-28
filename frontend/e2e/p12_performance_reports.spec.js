// §78 (phase 12) V and R: a review template with two approval stages (the manager's manager, then the department
// head); the manager sends the review on the screen; the manager's manager sends it back from the form with a comment,
// then approves it from the Inbox; the department head approves it on a phone; HR compares two versions of the manager's
// review. Reports: the Movements library report shows every month of the year; Workforce Reports' Headcount Trend tab
// draws its charts and table, downloads the file and fits a phone. Pictures go to P12_SHOTS or the test's output folder.
import fs from 'node:fs'
import path from 'node:path'
import AxeBuilder from '@axe-core/playwright'
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PASSWORD = `P12-${TAG}-Check!9`
const PHONE = { width: 390, height: 844 }
const STAFF_KEYS = ['job_knowledge', 'quality', 'ownership', 'communication', 'teamwork']
const iso = (d) => d.toISOString().slice(0, 10)
const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d) }
let admin, boss, mgr, ravi, head, dept, templateId, cycleId, formId
const made = { employees: [], departments: [] }

test.describe.configure({ mode: 'serial' })

function shotDir() {
  const dir = process.env.P12_SHOTS || test.info().outputPath()
  fs.mkdirSync(dir, { recursive: true })
  return dir
}
const shot = (page, name) => page.screenshot({ path: path.join(shotDir(), `${name}.png`), fullPage: true })

async function axe(page, where) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  const bad = r.violations.filter((v) => ['serious', 'critical'].includes(v.impact))
  expect(bad.map((v) => `${where}: ${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

async function noSideways(page, where) {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide, `${where}: no sideways scroll`).toBeLessThanOrEqual(1)
}

async function person(role, label, extra = {}) {
  const email = `p12.${label.toLowerCase()}.${TAG}@company.com`
  // joined two years ago: people on probation are left out of a cycle
  const r = await admin.post('/api/employees', { data: { name: `P12 ${label} ${TAG}`, email, password: PASSWORD, role,
    designation: 'QA', join_date: `${new Date().getFullYear() - 2}-01-02`, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.employees.push(p.id)
  return { ...p, creds: { email, password: PASSWORD } }
}

async function signIn(page, who, where) {
  const s = await apiLogin(who.creds || who)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(where)
}

test.beforeAll(async () => {
  test.setTimeout(120_000)
  admin = await apiAs('admin')
  boss = await person('manager', 'Boss')
  head = await person('manager', 'Head')
  const d = await admin.post('/api/departments', { data: { name: `P12 Line ${TAG}`, head_id: head.id } })
  expect(d.status(), await d.text()).toBe(201)
  dept = await d.json()
  made.departments.push(dept.id)
  mgr = await person('manager', 'Mgr', { department: dept.name, reporting_manager_id: boss.id })
  ravi = await person('employee', 'Ravi', { department: dept.name, reporting_manager_id: mgr.id })
  const templates = await (await admin.get('/api/performance/templates')).json()
  const staff = templates.find((t) => t.kind === 'staff')
  const t = await admin.post('/api/performance/templates', { data: {
    name: `Approvals ${TAG}`, kind: 'staff', competencies: staff.competencies, questions: staff.questions, goals_weight: 60,
    stages: [{ name: 'Skip Level', who: 'skip_manager' }, { name: 'Department Head', who: 'department_head' }] } })
  expect(t.status(), await t.text()).toBe(201)
  templateId = (await t.json()).id
  const year = new Date().getFullYear()
  const c = await admin.post('/api/performance/cycles', { data: {
    name: `P12 review ${TAG}`, period_start: `${year}-01-01`, period_end: `${year}-12-31`, template_id: templateId,
    department_ids: [dept.id], self_due: inDays(7), manager_due: inDays(14), calibration_due: inDays(21), release_due: inDays(28) } })
  expect(c.status(), await c.text()).toBe(201)
  cycleId = (await c.json()).id
  const launched = await admin.post(`/api/performance/cycles/${cycleId}/launch`)
  expect(launched.ok(), await launched.text()).toBeTruthy()
  const me = await apiAs(ravi.creds)
  formId = (await (await me.get('/api/performance/me')).json()).forms.find((f) => f.cycle.id === cycleId).id
  const ratings = Object.fromEntries(STAFF_KEYS.map((k) => [k, 4]))
  expect((await me.put(`/api/performance/forms/${formId}/self`, { data: { ratings, submit: true } })).ok()).toBeTruthy()
})

test.afterAll(async () => {
  test.setTimeout(120_000)
  if (cycleId) {
    await admin.post(`/api/performance/cycles/${cycleId}/release`, { data: { include_incomplete: true } })
    await admin.post(`/api/performance/cycles/${cycleId}/close`)
  }
  if (templateId) {
    const t = (await (await admin.get('/api/performance/templates')).json()).find((x) => x.id === templateId)
    if (t) await admin.put(`/api/performance/templates/${templateId}`, { data: { ...t, scale_labels: t.scale.map((s) => s.label), is_active: false } })
  }
  for (const id of made.employees.reverse()) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  for (const id of made.departments) await admin.put(`/api/departments/${id}`, { data: { is_active: false } })
})

test('HR sees the template\'s approval stages and opens its editor', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await signIn(page, 'admin', '/performance?tab=cycles')
  await expect(page.getByTestId('perf-templates')).toBeVisible()
  await expect(page.getByTestId(`perf-tpl-stages-${templateId}`)).toContainText('Skip Level')
  await expect(page.getByTestId(`perf-tpl-stages-${templateId}`)).toContainText('Department Head')
  await page.getByTestId(`perf-tpl-edit-${templateId}`).click()
  const dlg = page.getByTestId('perf-tpl-dialog')
  await expect(dlg).toBeVisible()
  await axe(page, 'template stages')
  await shot(page, 'p12-template-stages')
  await dlg.getByTestId('perf-tpl-save').click()                           // unchanged: saved as it is
  await expect(dlg).toBeHidden()
  expect(errors).toEqual([])
})

test('the manager sends the review: it goes to the first stage', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await signIn(page, mgr, `/performance/forms/${formId}`)
  await expect(page.getByTestId('mgr-stages-hint')).toContainText('Skip Level, then Department Head')
  for (const k of STAFF_KEYS) await page.getByTestId(`mgr-r-${k}-3`).click()
  await page.getByTestId('mgr-comment').fill('First draft: a steady year on the line.')
  await page.getByTestId('mgr-save').click()                               // a draft: version 1
  await expect(page.getByText('Saved', { exact: true })).toBeVisible()
  await page.getByTestId('mgr-comment').fill('A steady year on the line; the rejects came down in the second half.')
  await page.getByTestId('mgr-proposed-3').click()
  await page.getByTestId('mgr-potential-medium').click()
  await page.getByTestId('mgr-send').click()
  await expect(page.getByTestId('rf-status')).toContainText('In approval')
  await expect(page.getByTestId('approval-current')).toContainText('Stage 1 of 2: Skip Level')
  await expect(page.getByTestId('approval-current')).toContainText(boss.name)
  await expect(page.getByTestId('approval-decide')).toHaveCount(0)          // not the manager's to decide
  expect(errors).toEqual([])
})

test('the manager\'s manager sends it back with a comment, from the form', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await signIn(page, boss, `/performance/forms/${formId}`)
  await expect(page.getByTestId('rf-approval-banner')).toContainText('Skip Level')
  await page.getByTestId('rf-approval-jump').click()
  await expect(page.getByTestId('approval-note')).toBeFocused()
  await page.getByTestId('approval-return').click()                        // no comment: the field says so
  await expect(page.locator('#appr-note-error')).toBeVisible()
  await page.getByTestId('approval-note').fill(`Say what the March rejects were ${TAG}`)
  await axe(page, 'approval panel')
  await shot(page, 'p12-approval-panel')
  await page.getByTestId('approval-return').click()
  await expect(page.getByTestId('rf-status')).toContainText('Manager review')
  await expect(page.getByTestId('approval-history')).toContainText('Sent back')
  expect(errors).toEqual([])
})

test('the manager sees why and sends it again; the manager\'s manager approves from the Inbox', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await signIn(page, mgr, `/performance/forms/${formId}`)
  await expect(page.getByTestId('mgr-sent-back')).toContainText(`Say what the March rejects were ${TAG}`)
  await page.getByTestId('mgr-comment').fill('A steady year; March rejects were 4%, down to 1.5% by June.')
  await page.getByTestId('mgr-send').click()
  await expect(page.getByTestId('rf-status')).toContainText('In approval')
  const bossApi = await apiAs(boss.creds)
  const items = (await (await bossApi.get('/api/inbox')).json()).items || []
  expect(items.some((i) => i.id === `appr-${formId}`), 'the stage is in their Inbox').toBeTruthy()
  const other = await page.context().browser().newContext()
  const inbox = await other.newPage()
  inbox.on('pageerror', (e) => errors.push(e.message))
  await signIn(inbox, boss, '/inbox')
  const row = inbox.getByTestId(`inbox-review-appr-${formId}`)
  await expect(row).toContainText('Skip Level')
  await expect(row.getByRole('button', { name: /^Send back / })).toBeVisible()  // the return needs a comment there too
  await row.getByRole('button', { name: /^Approve / }).click()
  await expect(row).toBeHidden()
  await other.close()
  const now = await (await admin.get(`/api/performance/forms/${formId}`)).json()
  expect(now.status).toBe('approval')
  expect(now.approval.step).toBe(2)
  expect(errors).toEqual([])
})

test('on a phone: the department head approves the last stage', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: PHONE, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await signIn(page, head, `/performance/forms/${formId}`)
  await expect(page.getByTestId('approval-current')).toContainText('Department Head')
  await page.getByTestId('approval-approve').click()
  await expect(page.getByTestId('rf-status')).toContainText('Ready for calibration')
  await expect(page.getByTestId('approval-stage-2')).toContainText('done')
  await noSideways(page, 'review form (phone)')
  await shot(page, 'p12-approval-done-phone')
  expect(errors).toEqual([])
  await ctx.close()
})

test('HR compares two versions of the manager\'s review', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await signIn(page, 'admin', `/performance/forms/${formId}`)
  await page.getByTestId('rf-versions').click()
  const dlg = page.getByTestId('versions-dialog')
  await expect(dlg).toBeVisible()
  await dlg.getByTestId('versions-part-manager').click()
  await dlg.getByTestId('versions-pick-1').check()
  await expect(dlg.getByTestId('versions-compare')).toContainText('Version 1')
  await dlg.getByTestId('versions-pick-2').check()
  await expect(dlg.getByTestId('versions-compare')).toContainText('changed')
  await expect(dlg.getByTestId('versions-row-comment')).toContainText('Changed')
  await axe(page, 'version history')
  await shot(page, 'p12-versions')
  await page.keyboard.press('Escape')
  await expect(dlg).toBeHidden()
  const self = await apiAs(ravi.creds)
  const mine = await (await self.get(`/api/performance/forms/${formId}/versions`)).json()
  expect(Object.keys(mine.parts)).toEqual(['self'])                        // each author: their own part
  expect(errors).toEqual([])
})

test('the Movements library report shows every month of the year', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const r = await admin.post('/api/report-builder/preview', { data: { definition: {
    dataset: 'movements', filters: [{ field: 'date', op: 'relative', value: 'this_year' }],
    group_by: [{ field: 'date', bucket: 'month' }], aggregates: [{ fn: 'count' }] } } })
  expect(r.ok(), await r.text()).toBeTruthy()
  expect((await r.json()).total).toBe(12)                                   // months without movements: 0
  await signIn(page, 'admin', '/report-builder')
  await page.getByTestId('rb-lib-q').fill('movements by month')
  await page.getByTestId('rb-lib-lib:movements_by_month').getByRole('link').click()
  await expect(page.getByTestId('rb-preview-table')).toContainText(`${new Date().getFullYear()}-01`, { timeout: 30_000 })
  expect(errors).toEqual([])
})

test('Workforce Reports: the headcount trend (chart, table, file) on desktop and phone', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await signIn(page, 'admin', '/workforce-reports?tab=trend')
  await expect(page.getByTestId('wf-trend')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('wf-trend-table').locator('tbody tr')).toHaveCount(12)
  await expect(page.getByTestId('wf-trend-chart')).toBeVisible()
  await expect(page.getByTestId('wf-trend-moves')).toBeVisible()
  await expect(page.getByTestId('wf-trend-total')).toContainText('Whole Period')
  const download = page.waitForEvent('download')
  await page.getByTestId('wf-trend-file').click()
  expect((await download).suggestedFilename()).toMatch(/^headcount-trend-.*\.xlsx$/)
  await page.getByTestId('wf-trend-period').selectOption('custom')
  await expect(page.getByTestId('wf-trend-pick')).toBeVisible()
  await page.getByTestId('wf-trend-from').fill('2026-03-01')
  await page.getByTestId('wf-trend-to').fill('2026-02-01')
  await expect(page.locator('#wf-trend-from-error')).toContainText('From is after To')
  await page.getByTestId('wf-trend-period').selectOption('last_12_months')
  await expect(page.getByTestId('wf-trend')).toBeVisible()
  await axe(page, 'headcount trend')
  await shot(page, 'p12-trend')
  await page.setViewportSize(PHONE)
  await page.waitForTimeout(300)
  await noSideways(page, 'headcount trend (phone)')
  await shot(page, 'p12-trend-phone')
  expect(errors).toEqual([])
})
