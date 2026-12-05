// Roadmap 28 M: HR adds a group insurance plan; a worker sees My benefits with their family card.
import { test, expect } from './fixtures.js'

test.describe.configure({ mode: 'serial' })

const year = new Date().getFullYear()
const name = `E2E health ${Date.now() % 100000}`

test('HR creates a benefit plan', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=benefits')
  const box = page.getByTestId('benefits')
  await expect(box.getByRole('tab', { name: 'Plans' })).toHaveAttribute('aria-selected', 'true')

  await box.getByTestId('benefit-plan-new').click()
  const form = box.getByTestId('benefit-plan-form')
  await form.getByTestId('bp-name').fill(name)
  await form.getByTestId('bp-valid-from').fill(`${year}-01-01`)
  await form.getByTestId('bp-valid-to').fill(`${year}-12-31`)
  await form.getByTestId('bp-flat-self').fill('5000')
  await form.getByTestId('benefit-plan-save').click()

  await expect(page.getByText(`${name} saved`)).toBeVisible()
  await expect(box.getByTestId('benefit-plans-table')).toContainText(name)
})

test('a worker sees My benefits', async ({ page, loginAs }) => {
  await loginAs('alice', '/benefits')
  await expect(page.getByRole('heading', { name: 'My benefits' })).toBeVisible()
  await expect(page.getByTestId('my-family')).toContainText('My family')
})
