// Phase 0 baseline: the stack is up, each role signs in and lands on its own dashboard.
import { test, expect, ACCOUNTS, formSignIn, openMenu } from './fixtures.js'

test('HR Head signs in through the login form', async ({ page }) => {
  await page.goto('/login')
  await formSignIn(page, 'admin')
  await expect(page).toHaveURL(/\/dashboard/)
  const menu = await openMenu(page, { space: 'manage' })
  await expect(menu.getByRole('link', { name: 'Employees', exact: true })).toBeVisible()
})

test('wrong password is refused', async ({ page }) => {
  await page.goto('/login')
  await page.locator('#email').fill(ACCOUNTS.admin.email)
  await page.locator('#password').fill('not-the-password')
  await page.getByRole('button', { name: 'Sign In', exact: true }).last().click()
  await expect(page).toHaveURL(/\/login/)
})

test('employee sees self-service navigation only', async ({ page, loginAs }) => {
  await loginAs('alice')
  const menu = await openMenu(page)
  await expect(menu.getByRole('link', { name: 'Attendance', exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Employees' })).toHaveCount(0)
})

test('attendance page loads for HR without console errors', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/attendance')
  await expect(page.getByRole('row').filter({ hasText: 'alice@company.com' })).toBeVisible()
  expect(errors).toEqual([])
})
