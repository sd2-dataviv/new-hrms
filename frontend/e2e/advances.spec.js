// Roadmap 28 I: HR turns salary advances on; a worker then sees the salary advance card.
import { test, expect } from './fixtures.js'

test.describe.configure({ mode: 'serial' })

test('HR turns on salary advances', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=advances')
  const box = page.getByTestId('advances')
  await expect(box.getByRole('tab', { name: 'Requests' })).toHaveAttribute('aria-selected', 'true')

  await box.getByRole('tab', { name: 'Settings' }).click()
  await box.getByTestId('advance-settings-enabled').check()
  await box.getByTestId('advance-settings-save').click()
  await expect(page.getByText('Advance settings saved')).toBeVisible()

  await box.getByRole('tab', { name: 'Requests' }).click()
  await expect(box.getByTestId('advances-requests')).toBeVisible()
})

test('a worker sees the salary advance card', async ({ page, loginAs }) => {
  await loginAs('alice', '/payroll')
  const card = page.getByTestId('my-advance')
  await expect(card).toContainText('Salary advance')
  await expect(card.getByTestId('my-advance-earned').or(card.getByTestId('my-advance-why-not')).first()).toBeVisible()
})
