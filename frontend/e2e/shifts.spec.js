// Phase 1: shifts, attendance policies and the roster.
import { test, expect, apiAs, openMenu } from './fixtures.js'

const today = () => new Date().toLocaleDateString('en-CA')    // YYYY-MM-DD, the browser's local day
const unique = (p) => `${p} ${Math.random().toString(36).slice(2, 7)}`

test.describe('HR Head', () => {
  let admin, shiftName, created

  test.beforeAll(async () => { admin = await apiAs('admin') })
  test.afterAll(async () => {
    // Leave the shared database as we found it: remove our roster entries, retire the shift.
    if (!created) return
    const grid = await (await admin.get(`/api/shifts/roster?start=${today()}&days=1`)).json()
    for (const row of grid.rows) for (const c of row.cells) {
      if (c.assignment_id && c.shift_id === created.id) await admin.delete(`/api/shifts/assignments/${c.assignment_id}`)
    }
    if ((await admin.delete(`/api/shifts/${created.id}`)).status() !== 204) {
      await admin.put(`/api/shifts/${created.id}`, { data: { is_active: false } })
    }
    await admin.dispose()
  })

  test('sees the default shift and its rules', async ({ page, loginAs }) => {
    // Whatever HR last set on it (the seed is the old 10:00-19:00, late after 10:30).
    const d = (await (await admin.get('/api/shifts')).json()).find((s) => s.is_default)
    await loginAs('admin', '/shifts')
    await expect(page.getByRole('heading', { name: 'Shifts', exact: true })).toBeVisible()
    const card = page.getByTestId(`shift-${d.name}`)
    await expect(card).toBeVisible()
    await expect(card).toContainText('Default')
    await expect(card).toContainText(`${d.start}–${d.end}`)
    await expect(card).toContainText(d.late_after)
  })

  test('creates a shift, rosters Alice on it, and her day is judged by it', async ({ page, loginAs }) => {
    shiftName = unique('E2E Early')
    await loginAs('admin', '/shifts')

    // 1. New shift through the form
    await page.getByRole('button', { name: 'New shift' }).click()
    await page.locator('#sf-name').fill(shiftName)
    await page.locator('#sf-start_time').fill('07:00')
    await page.locator('#sf-end_time').fill('16:00')
    await page.locator('#sf-grace_minutes').fill('10')
    await page.locator('#sf-lunch_start').fill('11:00')
    await page.locator('#sf-lunch_end').fill('12:00')
    await page.locator('#sf-checkout_from').fill('14:00')
    await page.getByRole('group', { name: 'Weekly offs' }).getByRole('button', { name: 'Sun' }).click()  // no weekly off
    await page.getByRole('button', { name: 'Create shift' }).click()
    await expect(page.getByText('Shift created')).toBeVisible()
    const card = page.getByTestId(`shift-${shiftName}`)
    await expect(card).toContainText('07:00–16:00')
    await expect(card).toContainText('07:10')

    const shifts = await (await admin.get('/api/shifts')).json()
    created = shifts.find((s) => s.name === shiftName)
    expect(created.weekly_offs).toEqual([])

    // 2. Roster: Alice on it for today only
    const alice = (await (await admin.get('/api/employees')).json()).find((e) => e.email === 'alice@company.com')
    for (const l of await (await admin.get(`/api/leaves/history/${alice.id}`)).json()) {   // the demo data may have her on leave today
      if (l.status === 'approved' && l.start_date <= today() && today() <= l.end_date) {
        const c = await admin.put(`/api/leaves/${l.id}/cancel`, { data: { note: 'The shift test needs her at work today' } })
        expect(c.ok(), await c.text()).toBeTruthy()
      }
    }
    await page.getByRole('tab', { name: 'Roster' }).click()
    await page.getByLabel('Select Alice').first().check()
    await page.locator('#ro-shift').selectOption({ label: `${shiftName} (07:00–16:00)` })
    await page.locator('#ro-from').fill(today())
    await page.locator('#ro-to').fill(today())
    await page.getByRole('button', { name: /Assign to 1/ }).click()
    await expect(page.getByText(`1 person on ${shiftName}`)).toBeVisible()
    // The roster grid shows today's cell for Alice on the new shift (if today is in the visible week).
    const cell = page.getByTestId(`cell-${alice.id}-${today()}`)
    await expect(cell).toContainText(shiftName.slice(0, 8))

    // 3. 07:20 is fine under General (late after 10:30) but late under this shift (07:10).
    const logged = await admin.post('/api/attendance/log', { data: {
      employee_id: alice.id, date: today(), login_time: `${today()}T07:20:00`,
      ...(new Date().getHours() >= 16 ? { logout_time: `${today()}T16:00:00` } : {}),   // no future check-out
      active_minutes: 0, idle_minutes: 0, replace: true } })                // earlier specs may have logged Alice today
    expect(logged.ok(), await logged.text()).toBeTruthy()

    await page.goto('/attendance')
    const row = page.getByRole('row').filter({ hasText: 'alice@company.com' })
    await expect(row).toContainText(shiftName)
    await expect(row).toContainText('07:00-16:00')
    await expect(row).toContainText('Late')
  })

  test('shift form refuses lunch outside the shift', async ({ page, loginAs }) => {
    await loginAs('admin', '/shifts')
    await page.getByRole('button', { name: 'New shift' }).click()
    await page.locator('#sf-name').fill(unique('E2E Bad'))
    await page.locator('#sf-lunch_start').fill('06:00')
    await page.locator('#sf-lunch_end').fill('06:30')
    await page.getByRole('button', { name: 'Create shift' }).click()
    await expect(page.getByText(/Lunch .* must be within the shift/)).toBeVisible()
    await expect(page.locator('#sf-name')).toBeVisible()      // modal stays open
  })
})

test.describe('Employee', () => {
  test('has no Shifts page', async ({ page, loginAs }) => {
    await loginAs('bob')
    await openMenu(page)
    await expect(page.getByRole('link', { name: 'Shifts' })).toHaveCount(0)
    await page.goto('/shifts')
    await expect(page).toHaveURL(/\/dashboard/)
  })

  test('the punch page explains their own shift', async ({ page, loginAs }) => {
    const alice = await apiAs('alice')
    const mine = await (await alice.get(`/api/shifts/employee/${alice.user.id}`)).json()
    await alice.dispose()
    await loginAs('alice', '/punch')
    const hint = page.getByTestId('shift-hint')
    await expect(hint).toContainText('Your shift today')
    await expect(hint).toContainText(`${mine.name} ${mine.start}–${mine.end}`)
    await expect(hint).toContainText(`late after ${mine.late_after}`)
  })
})
