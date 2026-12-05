// Roadmap 26 A: HR opens Payouts, sees the bank file layouts in Settings and the three sources of a new batch.
import { test, expect } from './fixtures.js'

test('HR sees the bank file layouts and the new payment batch form', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=payouts')
  const box = page.getByTestId('payouts')
  await expect(box.getByRole('tab', { name: 'Payment batches' })).toHaveAttribute('aria-selected', 'true')

  await box.getByRole('tab', { name: 'Settings' }).click()
  const layouts = box.getByTestId('payout-layouts-table')
  await expect(layouts).toContainText('HDFC Bank (ENet bulk upload)')
  await expect(layouts.locator('tr', { hasText: 'HDFC Bank (ENet bulk upload)' })).toContainText('Preset')
  await expect(box.getByLabel('Bank file layout', { exact: true })).toBeVisible()

  await box.getByRole('tab', { name: 'Payment batches' }).click()
  await box.getByRole('button', { name: 'New payment batch' }).click()
  const form = box.getByTestId('payout-form')
  await expect(form.locator('#pb-source-month')).toBeChecked()
  await expect(form.getByText("A month's salaries", { exact: true })).toBeVisible()
  await expect(form.getByText('An off-cycle run', { exact: true })).toBeVisible()
  await expect(form.getByText('Released salaries', { exact: true })).toBeVisible()
  await expect(form.locator('#pb-mode-file')).toBeChecked()
  await form.locator('#pb-source-released').check()
  await expect(form.locator('#pb-from')).toBeVisible()
  await form.getByRole('button', { name: 'Cancel' }).click()
  await expect(box.getByTestId('payout-form')).toHaveCount(0)
})
