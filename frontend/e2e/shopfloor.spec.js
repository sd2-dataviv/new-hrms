// Phase 7 D: the shop floor. HR sets up an operation; Carol (a manager) enters
// her team's pieces; staffing shows a line's gaps; canteen meals; a safety
// incident reported by the supervisor and closed by HR; the piece-rate pay basis.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7).toUpperCase()
const DAY = `2025-04-${String(7 + Math.floor(Math.random() * 18)).padStart(2, '0')}`
let admin, alice, aliceId, rate, line, skill

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  alice = await apiAs('alice')
  aliceId = (await (await alice.get('/api/auth/me')).json()).id
  skill = await (await admin.post('/api/shopfloor/skills', { data: { name: `Welding ${TAG}` } })).json()
  line = await (await admin.post('/api/shopfloor/lines', {
    data: { name: `Line ${TAG}`, headcount: 4, requirements: [{ skill_id: skill.id, min_level: 3, count: 2 }] },
  })).json()
})

test.afterAll(async () => {
  if (rate) {
    await admin.put('/api/shopfloor/production', { data: { date: DAY, entries: [{ employee_id: aliceId, piece_rate_id: rate.id, quantity: 0 }] } })
    await admin.put(`/api/shopfloor/piece-rates/${rate.id}`, { data: { is_active: false } })
  }
  await admin.put('/api/shopfloor/canteen', { data: { date: DAY, meal: 'lunch', price: 30, employee_ids: [] } })
  if (line?.id) await admin.put(`/api/shopfloor/lines/${line.id}`, { data: { is_active: false } })
  await admin.dispose()
  await alice.dispose()
})

test('HR adds an operation with a piece rate', async ({ page, loginAs }) => {
  await loginAs('admin', '/shop-floor?tab=operations')
  const form = page.getByTestId('rate-form')
  await form.locator('#op-code').fill(`CUT${TAG}`)
  await form.locator('#op-name').fill(`Cutting ${TAG}`)
  await form.locator('#op-rate').fill('3')
  await form.locator('#op-target').fill('200')
  await form.locator('#op-incentive').fill('1')
  await form.getByRole('button', { name: 'Add' }).click()
  await expect(page.getByText(`Operation CUT${TAG} added`)).toBeVisible()
  await expect(page.getByTestId('rates-table')).toContainText(`Cutting ${TAG}`)
  rate = (await (await admin.get('/api/shopfloor/piece-rates')).json()).find((r) => r.code === `CUT${TAG}`)
  expect(rate.rate).toBe(3)
})

test('a supervisor enters the pieces for her team', async ({ page, loginAs }) => {
  await loginAs('carol', '/shop-floor')
  await page.locator('#pr-date').fill(DAY)
  const row = page.getByTestId(`production-row-${aliceId}`)
  await expect(row).toBeVisible()
  await row.getByLabel(`Good CUT${TAG} for Alice`, { exact: false }).fill('250')
  await row.getByLabel(`Rejected CUT${TAG} for Alice`, { exact: false }).fill('4')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(/Production saved: \d+/)).toBeVisible()
  const day = await (await admin.get(`/api/shopfloor/production?date=${DAY}`)).json()
  expect(day.entries).toContainEqual({ employee_id: aliceId, piece_rate_id: rate.id, quantity: 250, rejected: 4 })
  // Carol has no HR-only tabs
  await expect(page.getByRole('tab', { name: /Operations/ })).toHaveCount(0)
  await expect(page.getByRole('tab', { name: /Canteen/ })).toHaveCount(0)
})

test('staffing shows a line short of people and skills', async ({ page, loginAs }) => {
  await loginAs('admin', '/shop-floor?tab=lines')
  const card = page.getByTestId(`staffing-${line.id}`)
  await expect(card).toContainText(`Line ${TAG}`)
  await expect(card).toContainText(`Welding ${TAG} level 3+: 0 of 2`)
  await expect(card).not.toContainText('Fully staffed')
})

test('HR records who had lunch in the canteen', async ({ page, loginAs }) => {
  await loginAs('admin', '/shop-floor?tab=canteen')
  await page.locator('#canteen-date').fill(DAY)
  await page.locator('#canteen-meal').selectOption('lunch')
  await page.locator('#canteen-price').fill('30')
  await page.getByLabel('Search employees').fill('Alice')
  await page.getByTestId('canteen-list').getByRole('checkbox', { name: /Alice/ }).first().check()
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(/Canteen saved: \d+ meals/)).toBeVisible()
  const day = await (await admin.get(`/api/shopfloor/canteen?date=${DAY}&meal=lunch`)).json()
  expect(day.employee_ids).toContain(aliceId)
  expect(day.price).toBe(30)
})

test('a supervisor reports a near miss and HR closes it', async ({ page, loginAs }) => {
  await loginAs('carol', '/shop-floor?tab=safety')
  await expect(page.getByTestId('safety-summary')).toBeVisible()
  const form = page.getByTestId('incident-form')
  await form.locator('#inc-kind').selectOption('near_miss')
  await form.locator('#inc-desc').fill(`Pallet fell near the press ${TAG}`)
  await form.getByRole('button', { name: 'Report' }).click()
  await expect(page.getByText('Incident reported')).toBeVisible()
  await expect(page.getByTestId('incidents-list')).toContainText(`Pallet fell near the press ${TAG}`)
  const inc = (await (await admin.get('/api/shopfloor/incidents')).json()).find((i) => i.description.includes(TAG))
  expect(inc.status).toBe('open')
  await expect(page.getByRole('button', { name: `Close incident ${inc.id}` })).toHaveCount(0)   // HR closes

  await loginAs('admin', '/shop-floor?tab=safety')
  await page.getByRole('button', { name: `Close incident ${inc.id}` }).click()
  await expect(page.getByText('Incident closed')).toBeVisible()
  const after = (await (await admin.get('/api/shopfloor/incidents')).json()).find((i) => i.id === inc.id)
  expect(after.status).toBe('closed')
})

test('the employee form offers the piece-rate pay basis and the line', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  await page.getByPlaceholder(/^Search by name, email/).fill('Alice')
  await page.getByRole('button', { name: /^Edit Alice/ }).first().click()
  await page.locator('#emp-pay-basis').selectOption('daily')
  await expect(page.locator('#emp-pay-rate')).toBeVisible()
  await page.locator('#emp-pay-basis').selectOption('piece')
  await expect(page.locator('#emp-pay-rate')).toHaveCount(0)              // no daily / hourly rate field
  await expect(page.locator('#emp-line')).toContainText(`Line ${TAG}`)
})

test('an employee cannot open the shop floor', async ({ page, loginAs }) => {
  await loginAs('alice', '/shop-floor')
  await expect(page).not.toHaveURL(/shop-floor/)
})
