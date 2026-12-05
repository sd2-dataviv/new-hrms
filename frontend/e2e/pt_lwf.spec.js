// Roadmap 28 J: PT and LWF for every state, shown by state on Compliance → PT & LWF.
import { test, expect } from './fixtures.js'

test('HR sees PT and LWF by state', async ({ page, loginAs }) => {
  await loginAs('admin', '/compliance?tab=rates')
  await expect(page.getByRole('button', { name: 'By state' })).toHaveAttribute('aria-pressed', 'true')
  const table = page.getByTestId('rate-states')
  await expect(table.getByTestId('rate-state-Maharashtra')).toBeVisible()
  await expect(table.getByTestId('rate-state-Odisha')).toBeVisible()
  await expect(page.getByLabel('Only states with our sites')).toBeVisible()
  await expect(page.getByLabel('In force on')).toBeVisible()

  await page.getByLabel('Search states').fill('Odisha')
  await expect(table.getByTestId('rate-state-Maharashtra')).toHaveCount(0)
  await expect(table.getByTestId('rate-state-Odisha')).toBeVisible()
})
