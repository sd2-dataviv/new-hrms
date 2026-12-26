// §75 (§66 phase 9): learning nudges. HR's reminder rule with e-mail, Send Now, the delivery report; the learner opens
// the course from the reminder on a phone (counted as opened) and cannot stop a mandatory course's reminders; a
// recommended course with its reason, started and its reminders turned off; the outside LMS by file (the root turns
// it on): catalogue, Create Course, completions checked then imported, the course passed "Outside LMS". Own people,
// courses and rule, removed after; messaging in test mode. Pictures go to P9_SHOTS or the test's output folder.
import fs from 'node:fs'
import path from 'node:path'
import AxeBuilder from '@axe-core/playwright'
import { request } from '@playwright/test'
import { test, expect, apiAs, apiLogin, useTestMessaging, rootApi, canBeRoot, API_URL } from './fixtures.js'
import nudge from '../src/i18n/messages/learnnudge.js'

const TAG = Math.random().toString(36).slice(2, 7)
const ROLE = `Nudge Tester ${TAG}`
const PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }
let admin, learner, rule, must, optional, mustAsg, lmsBefore, provider
const made = { courses: [] }

test.describe.configure({ mode: 'serial' })

const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10) }
const shot = (page, name) => {
  const dir = process.env.P9_SHOTS || test.info().outputPath()
  fs.mkdirSync(dir, { recursive: true })
  return page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: true })
}

async function axe(page, where) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  const bad = r.violations.filter((v) => ['serious', 'critical'].includes(v.impact))
  expect(bad.map((v) => `${where}: ${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

async function course(data) {
  const r = await admin.post('/api/learning/admin/courses', { data })
  expect(r.status(), await r.text()).toBe(201)
  const c = await r.json()
  made.courses.push(c.id)
  return c
}

async function asLearner(browser, opts = PHONE) {
  const ctx = await browser.newContext(opts)
  const page = await ctx.newPage()
  const s = await apiLogin(learner.creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  return { ctx, page, token: s.token }
}

const report = async () => (await (await admin.get('/api/learning/admin/nudges/report', { params: { from: day(-1), to: day(1), course_id: must.id } })).json())
const row = async (channel) => (await report()).rows.find((x) => x.channel === channel && x.kind === 'reminder')
const csv = (head, rows) => Buffer.from([head.join(','), ...rows.map((r) => r.join(','))].join('\n') + '\n')

test.beforeAll(async () => {
  admin = await apiAs('admin')
  provider = await useTestMessaging()
  const email = `p9.learner.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `P9 Learner ${TAG}`, email, password: `P9-${TAG}-Check!9`, role: 'employee',
    designation: ROLE, monthly_salary: 25000 } })
  expect(r.status(), await r.text()).toBe(201)
  learner = { ...(await r.json()), creds: { email, password: `P9-${TAG}-Check!9` } }
  const rr = await admin.post('/api/learning/admin/nudge-rules', { data: { name: `E2E Rule ${TAG}`, before_days: [7], on_due: true, overdue_every: 3,
    channels: ['app', 'email'], escalations: [{ after: 2, to: 'hr', channels: ['app'] }] } })
  expect(rr.status(), await rr.text()).toBe(201)
  rule = await rr.json()
  must = await course({ title: `${TAG} POSH Refresher`, category: 'posh', nudge_rule_id: rule.id,
    items: [{ kind: 'text', body: 'Respect at work: what it means for you.' }] })
  optional = await course({ title: `${TAG} Spreadsheet Tips`, category: 'skill', recommend: { designations: [ROLE] },
    items: [{ kind: 'text', body: 'Use SUM for totals.' }, { kind: 'question', body: 'Totals?', q_kind: 'single', options: ['SUM', 'ADD'], answer: [0] }] })
  const a = await admin.post('/api/learning/assign', { data: { course_id: must.id, employee_ids: [learner.id], due_on: day(7) } })   // "7 days before" is today
  expect(a.ok(), await a.text()).toBeTruthy()
  mustAsg = (await (await admin.get('/api/learning/admin/assignments', { params: { course_id: must.id } })).json())[0]
})

test.afterAll(async () => {
  if (learner) await admin.put(`/api/employees/${learner.id}`, { data: { is_active: false } })
  if (must) await admin.put(`/api/learning/admin/courses/${must.id}`, { data: { nudge_rule_id: null } })
  if (rule) await admin.delete(`/api/learning/admin/nudge-rules/${rule.id}`)
  for (const id of made.courses) await admin.delete(`/api/learning/admin/courses/${id}`)
  if (lmsBefore) {
    const root = await rootApi()
    await root.put('/api/system/settings/lms', { data: { mode: lmsBefore.mode, name: lmsBefore.name || undefined, first_sync_from: lmsBefore.first_sync_from } })
    await root.dispose()
  }
  if (provider && provider !== 'test') await useTestMessaging(provider)
  await admin.dispose()
})

test('HR sends the due reminders now and the report counts them by channel', async ({ page, loginAs }) => {
  await loginAs('admin', '/learning/admin?tab=reminders')
  await expect(page.getByTestId(`nudge-rule-${rule.id}`)).toContainText('7 days before')
  await expect(page.getByTestId(`nudge-rule-${rule.id}`)).toContainText('App + E-mail')
  await page.getByTestId('nudges-run-now').click()
  await expect(page.getByTestId('nudges-run')).toContainText('Last run', { timeout: 60_000 })
  await expect.poll(async () => (await row('app'))?.sent, { timeout: 30_000 }).toBe(1)
  expect(await row('email')).toMatchObject({ sent: 1, delivered: null, failed: 0 })
  await page.reload()
  await expect(page.getByTestId('nudge-test-mode')).toBeVisible()
  await expect(page.getByTestId(`nudge-row-${must.id}-reminder-email`)).toContainText('Not known')
  await shot(page, 'p9-reminders-tab')
  await axe(page, 'reminders tab')
  await page.getByTestId(`nudge-rule-edit-${rule.id}`).click()
  await expect(page.getByTestId('nr-preview')).toContainText('HR after 2 overdue reminders')
  await axe(page, 'rule editor')
  await page.keyboard.press('Escape')
})

test('the learner opens the course from the reminder on a phone; a mandatory course keeps its reminders', async ({ browser }) => {
  const { ctx, page, token } = await asLearner(browser)
  const api = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${token}` } })
  const notes = (await (await api.get('/api/notifications/me')).json()).notifications
  const link = notes.map((n) => n.link).find((l) => l && l.startsWith(`/learning/${mustAsg.id}?n=`))
  expect(link, JSON.stringify(notes.map((n) => n.link))).toBeTruthy()
  await page.goto(link)
  await expect(page.getByTestId('learning-player')).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`/learning/${mustAsg.id}$`))
  await expect.poll(async () => (await row('app'))?.opened, { timeout: 15_000 }).toBe(1)
  await expect(page.getByTestId('lrn-reminders-mandatory')).toHaveText(nudge.en['learnnudge.reminders.mandatory'])
  await shot(page, 'p9-player-phone')
  await axe(page, 'player (phone)')
  await api.dispose()
  await ctx.close()
})

test('a recommended course shows its reason; the learner starts it and stops its reminders', async ({ browser }) => {
  const { ctx, page } = await asLearner(browser)
  await page.goto('/learning')
  const card = page.getByTestId(`lrn-rec-${optional.id}`)
  await expect(card).toContainText(nudge.en['learnnudge.rec.role'].replace('{value}', ROLE))
  await shot(page, 'p9-recommended-phone')
  await axe(page, 'my learning (phone)')
  await page.getByTestId(`lrn-rec-start-${optional.id}`).click()
  await expect(page).toHaveURL(/\/learning\/\d+$/)
  const asg = Number(page.url().split('/').pop())
  await page.goto('/learning')
  await page.getByTestId(`lrn-reminders-${asg}`).click()
  await expect(page.getByText(nudge.en['learnnudge.reminders.stopped'])).toBeVisible()
  await expect(page.getByTestId(`lrn-rec-${optional.id}`)).toHaveCount(0)
  const s = await apiLogin(learner.creds)
  const me = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${s.token}` } })
  const mine = (await (await me.get('/api/learning/me')).json()).due.find((x) => x.id === asg)
  expect(mine).toMatchObject({ source: 'self', reminders_on: false, mandatory: false, due_on: null })
  await me.dispose()
  await ctx.close()
})

test('the outside LMS by file: catalogue, Create Course, completions checked then imported', async ({ page, loginAs }) => {
  test.skip(!canBeRoot(), 'needs the suites\' system root (E2E_DB_CONTAINER on 5205 / 5215)')
  const root = await rootApi()
  lmsBefore = await (await root.get('/api/system/settings/lms')).json()
  const set = await root.put('/api/system/settings/lms', { data: { mode: 'file', name: 'SV University', first_sync_from: day(-30) } })
  expect(set.ok(), await set.text()).toBeTruthy()
  await root.dispose()
  const ext = `SV-${TAG}`
  const cat = await admin.post('/api/learning/admin/lms/import?kind=catalogue', { multipart: {
    file: { name: 'catalogue.csv', mimeType: 'text/csv', buffer: csv(['LMS Course ID', 'Title', 'Link', 'Minutes'], [[ext, `${TAG} Forklift Safety`, `https://lms.example.org/c/${ext}`, 40]]) },
    note: 'E2E catalogue' } })
  expect(cat.ok(), await cat.text()).toBeTruthy()
  await loginAs('admin', '/learning/admin?tab=lms')
  await expect(page.getByTestId('lms-state')).toContainText('File Import Only')
  await page.getByTestId(`lms-create-${ext}`).click()
  await page.getByTestId('lms-map-save').click()
  await expect(page.getByTestId(`lms-course-${ext}`)).not.toContainText('Not linked')
  const lc = (await (await admin.get('/api/learning/admin/lms/courses')).json()).find((c) => c.external_id === ext)
  made.courses.push(lc.course_id)
  const give = await admin.post('/api/learning/assign', { data: { course_id: lc.course_id, employee_ids: [learner.id], due_on: day(5) } })
  expect(give.ok(), await give.text()).toBeTruthy()
  await page.getByTestId('lms-imp-file').setInputFiles({ name: 'done.csv', mimeType: 'text/csv',
    buffer: csv(['Person', 'LMS Course ID', 'Completed On', 'Score %'], [[learner.creds.email, ext, day(-1), 85]]) })
  await page.getByTestId('lms-imp-check').click()
  await expect(page.getByTestId('lms-imp-checked')).toContainText('1 applied')
  await page.getByTestId('lms-imp-go').click()
  await expect(page.locator('#lms-imp-note-error')).toBeVisible()
  await page.getByTestId('lms-imp-note').fill('SV University export, E2E')
  await page.getByTestId('lms-imp-go').click()
  await expect(page.getByText('Imported 1 row', { exact: true })).toBeVisible()
  await shot(page, 'p9-lms-tab')
  await axe(page, 'outside LMS tab')
  const asg = (await (await admin.get('/api/learning/admin/assignments', { params: { course_id: lc.course_id } })).json())[0]
  expect(asg).toMatchObject({ status: 'passed', completed_via: 'lms', score: 85, lms: true })
})
