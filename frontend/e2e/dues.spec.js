// Roadmap 26 B: statutory dues and challans (pay HR), the register and the quarter view.
import { test, expect } from './fixtures.js'

test('HR opens the dues register and the quarter cross-checks', async ({ page, loginAs }) => {
  await loginAs('admin', '/compliance?tab=dues')
  await expect(page.getByRole('tab', { name: 'Dues & challans' })).toHaveAttribute('aria-selected', 'true')
  const filters = page.getByTestId('dues-filters')
  await expect(filters).toBeVisible()
  await expect(filters.locator('#dues-kind')).toBeVisible()
  await expect(filters.locator('#dues-status')).toBeVisible()
  await expect(page.getByTestId('dues-register')).toBeVisible()

  await page.getByRole('button', { name: 'Cross-checks & quarter' }).click()
  await expect(page.getByTestId('dues-quarter')).toBeVisible()
  await expect(page.getByTestId('form138-note')).toContainText('Form 138')
  await expect(page.getByRole('button', { name: /Download quarter data \(Excel\)/ })).toBeVisible()
  await expect(page.getByRole('button', { name: /Download Form 138 file/ })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'TDS deductor details' })).toBeVisible()
})
