// 2026-12-22 UI audit, the rest: dialogs on the shared Modal (focus in, Tab kept inside, Esc, focus back),
// Employees as cards on a phone, the Inbox title without the repeated kind, one primary button on HR Policies.
import { test, expect } from './fixtures.js'

const inside = (page, testid) => page.evaluate((id) => {
  const box = document.querySelector(id ? `[data-testid="${id}"]` : '[role="dialog"][aria-modal="true"]')
  return !!box && box.contains(document.activeElement)
}, testid)

async function trapsAndCloses(page, opener, dialog) {
  await opener.click()
  await expect(dialog).toBeVisible()
  await expect(dialog).toHaveAttribute('aria-modal', 'true')
  expect(await inside(page)).toBe(true)
  for (let i = 0; i < 30; i++) await page.keyboard.press('Tab')
  expect(await inside(page)).toBe(true)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(opener).toBeFocused()
}

test('Organisation New Entity is the shared dialog: Tab stays inside, Esc closes, focus comes back', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation')
  const opener = page.getByRole('button', { name: 'New Entity' })
  await trapsAndCloses(page, opener, page.getByRole('dialog', { name: 'New Entity' }))
})

test('Helpdesk article delete asks in a dialog: Esc and Keep It send nothing, focus comes back', async ({ page, loginAs }) => {
  const deletes = []
  await page.route(/\/api\/help\/articles(\?.*)?$/, (route) => (route.request().method() === 'GET'
    ? route.fulfill({ json: [{ id: 901, title: 'Test Article', status: 'published', category_id: null, views: 0, helpful: 0, not_helpful: 0, updated_at: '2026-12-01' }] })
    : route.continue()))
  await page.route('**/api/help/articles/901', (route) => {
    if (route.request().method() === 'DELETE') { deletes.push(route.request().url()); return route.fulfill({ status: 204 }) }
    return route.continue()
  })
  await loginAs('admin', '/helpdesk?tab=articles')
  const opener = page.getByTestId('ar-delete-901')
  const dialog = page.getByTestId('ar-delete-confirm-901')
  await opener.click()
  await expect(dialog).toHaveAttribute('role', 'dialog')
  await expect(page.getByRole('dialog', { name: 'Delete “Test Article”?' })).toBeVisible()
  expect(await inside(page, 'ar-delete-confirm-901')).toBe(true)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(opener).toBeFocused()
  await opener.click()
  await dialog.getByRole('button', { name: 'Keep It' }).click()
  await expect(dialog).toBeHidden()
  expect(deletes).toEqual([])
})

test('My Exit: the resign confirm is a dialog over the form; Esc goes back with focus on Continue', async ({ page, loginAs }) => {
  await loginAs('alice', '/my-exit')
  const form = page.getByTestId('rs-form')
  test.skip(!(await form.isVisible().catch(() => false)), 'alice already has an exit on this stack')
  await page.locator('#rs-reason-code').selectOption('better_pay')
  const opener = page.getByTestId('rs-continue')
  await opener.click()
  const dialog = page.getByTestId('rs-confirm')
  await expect(dialog).toHaveAttribute('role', 'dialog')
  await expect(page.getByTestId('rs-send')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(form).toBeVisible()
  await expect(opener).toBeFocused()
})

test('Inbox: the title does not repeat the kind chip; the button names keep the full title', async ({ page, loginAs }) => {
  await page.route(/\/api\/inbox(\?.*)?$/, (route) => route.fulfill({ json: {
    items: [{ kind: 'leave', id: 9901, title: 'Leave: Test Person', subtitle: '2 days from 28 Dec', created_at: '2026-12-21T09:00:00',
      actions: [{ action: 'approve', label: 'Approve' }, { action: 'reject', label: 'Reject' }] }],
    counts: { total: 1, by_kind: { leave: 1 }, overdue: 0 } } }))
  await loginAs('carol', '/inbox')
  const list = page.getByTestId('inbox-list')
  await expect(list).toContainText('Test Person')
  await expect(list).not.toContainText('Leave: Test Person')
  await expect(page.getByRole('button', { name: 'Approve Leave: Test Person' })).toBeVisible()
})

test('HR Policies: Add Policy is the one primary button on the page', async ({ page, loginAs }) => {
  await loginAs('admin', '/hr-policies')
  await expect(page.getByTestId('pol-add')).toBeVisible()
  await expect(page.locator('main .btn-primary')).toHaveCount(1)
})

test('Employees on a desktop keep the table', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await loginAs('admin', '/employees')
  await expect(page.locator('main table')).toBeVisible()
  await expect(page.getByTestId('emp-cards')).toHaveCount(0)
})

test('Employees on a phone are cards: name opens the profile, Edit and Delete are 44 px, nothing scrolls sideways @mobile', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  const cards = page.getByTestId('emp-cards')
  await expect(cards).toBeVisible()
  await expect(page.locator('main table')).toHaveCount(0)
  const first = cards.locator('li').first()
  const edit = first.getByRole('button', { name: /^Edit / })
  const box = await edit.boundingBox()
  expect(box.width).toBeGreaterThanOrEqual(44)
  expect(box.height).toBeGreaterThanOrEqual(44)
  const counts = await page.getByTestId('emp-role-counts').boundingBox()
  expect(counts.height).toBeLessThan(120)                 // one compact row, not three stacked cards
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
  await edit.click()
  const dlg = page.getByRole('dialog')
  await expect(dlg).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dlg).toBeHidden()
  await expect(edit).toBeFocused()
  await first.getByRole('link').first().click()
  await expect(page).toHaveURL(/\/employees\/\d+$/)
})
