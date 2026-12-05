// 34 K: Group HR starts an access review; a manager keeps one report and takes away another's extra access
// (manager -> employee); HR signs it off; the Excel / PDF export and the evidence pack ZIP download.
// A review someone else opened on the shared stack is never touched: then only the downloads are checked.
import fs from 'node:fs'
import { test, expect, apiAs, apiLogin } from './fixtures.js'
import access from '../src/i18n/messages/access.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
const pw = 'Welcome@123'
const progress = (done, total) => access.en['access.progress'].replace('{done}', done).replace('{total}', total)
let admin, boss, keepMe, demote, reviewId, othersOpen
const people = []

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  othersOpen = (await (await admin.get('/api/access-reviews')).json()).reviews.find((r) => r.status === 'open') || null
  const mk = async (name, role, extra = {}) => {
    const email = `e2e34.ar.${name.toLowerCase()}.${Date.now() % 1e8}@company.com`
    const r = await admin.post('/api/employees', { data: { name: `${TAG} ${name}`, email, password: pw, role, designation: role, ...extra } })
    expect(r.status(), await r.text()).toBe(201)
    const e = { ...(await r.json()), creds: { email, password: pw } }
    people.push(e)
    return e
  }
  boss = await mk('Boss', 'manager')
  keepMe = await mk('Keeper', 'employee', { reporting_manager_id: boss.id })
  demote = await mk('Lead', 'manager', { reporting_manager_id: boss.id })
})

test.afterAll(async () => {
  // a review of this run left open by a failure is cancelled
  if (reviewId && (await (await admin.get(`/api/access-reviews/${reviewId}`)).json()).status === 'open') await admin.post(`/api/access-reviews/${reviewId}/cancel`, { data: {} })
  for (const e of people) await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('Group HR starts a review; the manager keeps one report and removes another\'s extra access', async ({ page, loginAs, browser }) => {
  test.skip(!!othersOpen, `a review is already open on this stack (${othersOpen?.name}, started by ${othersOpen?.started_by}): not touched`)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/access-review')
  await page.getByTestId('ar-start').getByLabel('Name').fill(`${TAG} review`)
  await page.getByTestId('ar-start-btn').click()
  await expect(page.getByText('Review started: managers and HR are told')).toBeVisible()
  await expect(page.getByTestId('ar-detail')).toContainText(`${TAG} review`)
  reviewId = (await (await admin.get('/api/access-reviews')).json()).reviews.find((r) => r.name === `${TAG} review`).id

  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const mp = await ctx.newPage()
  const s = await apiLogin(boss.creds)
  await mp.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await mp.goto('/access-review')
  await expect(mp.getByRole('heading', { name: `${TAG} review` })).toBeVisible()
  await expect(mp.getByText(progress(0, 2))).toBeVisible()
  const mine = (await (await apiAs(boss.creds)).get('/api/access-reviews/mine')).json()
  const items = (await mine).items
  const itemOf = (e) => items.find((i) => i.name === e.name).id
  await mp.getByTestId(`ar-keep-${itemOf(keepMe)}`).click()
  await expect(mp.getByTestId(`ar-done-${itemOf(keepMe)}`)).toHaveText('Kept')
  await mp.getByTestId(`ar-remove-${itemOf(demote)}`).click()
  await mp.getByTestId(`ar-change-${itemOf(demote)}`).selectOption('role_employee')
  await mp.getByTestId(`ar-confirm-${itemOf(demote)}`).click()
  await expect(mp.getByTestId(`ar-done-${itemOf(demote)}`)).toContainText('Removed')
  await expect(mp.getByText(progress(2, 2))).toBeVisible()
  await ctx.close()
  expect((await (await admin.get(`/api/employees/${demote.id}`)).json()).role).toBe('employee')
  expect(errors).toEqual([])
})

test('HR signs the review off', async ({ page, loginAs }) => {
  test.skip(!reviewId, 'no review of this run to sign off')
  await loginAs('admin', '/access-review')
  const detail = page.getByTestId('ar-detail')
  await expect(detail).toContainText(`${TAG} review`)
  await expect(detail.getByTestId(`ar-done-${(await (await admin.get(`/api/access-reviews/${reviewId}?q=${encodeURIComponent(`${TAG} Lead`)}`)).json()).items[0].id}`))
    .toContainText('Removed: Make an employee')
  await page.getByTestId('ar-close').click()                                   // others are undecided: refused
  await expect(page.getByText(/not decided|undecided|still waiting|decide/i).first()).toBeVisible()
  await detail.getByLabel(/sign off with undecided people/).check()
  await page.getByTestId('ar-close').click()
  await expect(page.getByText('Signed off', { exact: true })).toBeVisible()
  await expect(page.getByTestId('ar-verify')).toContainText('the signed result is intact')
  await expect(page.getByTestId('ar-start')).toBeVisible()                     // a new one can start
})

test('the review exports to Excel and PDF, and the evidence pack downloads', async ({ page, loginAs }) => {
  await loginAs('admin', '/access-review')
  const detail = page.getByTestId('ar-detail')
  await expect(detail).toBeVisible()
  const save = async (button) => {
    const dl = page.waitForEvent('download')
    await button.click()
    const d = await dl
    return { name: d.suggestedFilename(), head: fs.readFileSync(await d.path()).subarray(0, 4) }
  }
  const x = await save(detail.getByRole('button', { name: 'Excel' }))
  expect(x.name).toMatch(/\.xlsx$/)
  expect(x.head.subarray(0, 2).toString()).toBe('PK')
  const p = await save(detail.getByRole('button', { name: 'PDF' }))
  expect(p.name).toMatch(/\.pdf$/)
  expect(p.head.toString()).toBe('%PDF')
  test.setTimeout(120_000)
  const z = await save(page.getByTestId('ar-evidence-download'))
  expect(z.name).toMatch(/\.zip$/)
  expect(z.head.subarray(0, 2).toString()).toBe('PK')
})
