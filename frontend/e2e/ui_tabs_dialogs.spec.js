// 2026-12-21 UI audit quick wins: the shared Tabs (components/Tabs.jsx) and the shared Modal / ConfirmDialog focus rules.
import { test, expect } from './fixtures.js'

const inside = (page, testid) => page.evaluate((id) => {
  const box = document.querySelector(id ? `[data-testid="${id}"]` : '[role="dialog"][aria-modal="true"]')
  return !!box && box.contains(document.activeElement)
}, testid)

test('Leaves tabs: a tablist, one tab stop, arrows and Home/End move and open, the URL follows', async ({ page, loginAs }) => {
  await loginAs('alice', '/leaves')
  const list = page.getByRole('tablist', { name: 'Leaves' })
  await expect(list).toBeVisible()
  const balance = list.getByRole('tab', { name: 'My Balance' })
  await expect(balance).toHaveAttribute('aria-selected', 'true')
  await expect(list.locator('[role="tab"][tabindex="0"]')).toHaveCount(1)

  await balance.focus()
  await page.keyboard.press('ArrowRight')
  const request = list.getByRole('tab', { name: 'Request Leave' })
  await expect(request).toHaveAttribute('aria-selected', 'true')
  await expect(request).toBeFocused()
  await expect(page).toHaveURL(/tab=request/)

  await page.keyboard.press('End')
  const last = list.getByRole('tab').last()
  await expect(last).toHaveAttribute('aria-selected', 'true')
  await expect(last).toBeFocused()
  await page.keyboard.press('Home')
  await expect(list.getByRole('tab').first()).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('ArrowLeft')                  // wraps round to the last
  await expect(last).toHaveAttribute('aria-selected', 'true')
})

test('Leaves tabs on a phone: the row scrolls sideways, every tab can be reached and is 44 px tall @mobile', async ({ page, loginAs }) => {
  await loginAs('alice', '/leaves')
  const list = page.getByRole('tablist', { name: 'Leaves' })
  const tabs = list.getByRole('tab')
  await expect(tabs.first()).toBeVisible()                // count() does not wait for the page to draw them
  const n = await tabs.count()
  expect(n).toBeGreaterThanOrEqual(5)
  for (let i = 0; i < n; i++) {
    const box = await tabs.nth(i).boundingBox()
    expect(box.height).toBeGreaterThanOrEqual(44)
  }
  const team = list.getByRole('tab', { name: 'Team Calendar' })
  await team.click()
  await expect(team).toHaveAttribute('aria-selected', 'true')
  const [strip, tab] = [await list.boundingBox(), await team.boundingBox()]
  expect(tab.x).toBeGreaterThanOrEqual(strip.x - 1)
  expect(tab.x + tab.width).toBeLessThanOrEqual(strip.x + strip.width + 1)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
})

test('Payroll tabs use the page width: the last tab is in view at 1440 px', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await loginAs('admin', '/payroll')
  const list = page.getByRole('tablist', { name: 'Payroll' })
  await expect(list.getByRole('tab', { name: 'Run Payroll' })).toHaveAttribute('aria-selected', 'true')
  const scrolls = await list.evaluate((el) => el.scrollWidth - el.clientWidth)
  expect(scrolls).toBeLessThanOrEqual(1)
  await list.getByTestId('payroll-tab-payees').click()
  await expect(page).toHaveURL(/tab=payees/)
})

test('Add Employee: focus goes in, Tab and Shift+Tab stay inside, Esc closes and focus comes back', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  const opener = page.getByRole('button', { name: 'Add Employee', exact: true }).first()
  await opener.click()
  const dlg = page.getByRole('dialog', { name: 'Add Employee' })
  await expect(dlg).toBeVisible()
  expect(await inside(page)).toBe(true)
  for (let i = 0; i < 40; i++) await page.keyboard.press('Tab')
  expect(await inside(page)).toBe(true)
  for (let i = 0; i < 40; i++) await page.keyboard.press('Shift+Tab')
  expect(await inside(page)).toBe(true)
  await page.keyboard.press('Escape')
  await expect(dlg).toBeHidden()
  await expect(opener).toBeFocused()
})

test('Delete Employee asks in the page: Esc and Cancel send nothing, focus comes back', async ({ page, loginAs }) => {
  const deletes = []
  page.on('request', (r) => { if (r.method() === 'DELETE' && /\/api\/employees\/\d+$/.test(new URL(r.url()).pathname)) deletes.push(r.url()) })
  await loginAs('admin', '/employees')
  const del = page.getByRole('button', { name: /^Delete / }).first()
  await del.click()
  const box = page.getByTestId('emp-delete')
  await expect(box).toBeVisible()
  await expect(box).toHaveAttribute('role', 'dialog')
  await expect(box).toContainText('This action cannot be undone')
  expect(await inside(page, 'emp-delete')).toBe(true)
  for (let i = 0; i < 6; i++) await page.keyboard.press('Tab')
  expect(await inside(page, 'emp-delete')).toBe(true)
  await page.keyboard.press('Escape')
  await expect(box).toBeHidden()
  await expect(del).toBeFocused()
  await del.click()
  await page.getByTestId('emp-delete-cancel').click()
  await expect(box).toBeHidden()
  expect(deletes).toEqual([])
})
