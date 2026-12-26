// Roadmap 28 H: HR adds a freelancer, enters a bill, sees the live TDS and the draft bill.
import { test, expect } from './fixtures.js'

const NAME = `Freelancer ${Date.now()}`
const NUMBER = `INV-${Date.now()}`

test('HR adds a freelancer and enters a bill with the live TDS', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=payees')
  const box = page.getByTestId('payees')
  await expect(box.getByRole('tab', { name: 'Bills' })).toHaveAttribute('aria-selected', 'true')

  await box.getByRole('tab', { name: 'Payees' }).click()
  await box.getByTestId('payee-new').click()
  const form = box.getByTestId('payee-form')
  await form.getByLabel(/^Name( \*)?$/).fill(NAME)
  await form.getByLabel(/^PAN/).fill('ABCPS1234K')
  await form.getByLabel('Category').selectOption('professional')
  await form.getByTestId('payee-save').click()
  await expect(box.getByTestId('payee-table')).toContainText(NAME)

  await box.getByRole('tab', { name: 'Bills' }).click()
  await box.getByTestId('payee-bill-new').click()
  const bill = box.getByTestId('payee-bill-form')
  await bill.getByLabel(/^Payee( \*)?$/).selectOption({ label: `${NAME} (••••234K)` })      // §72: the PAN is masked on screens
  await bill.getByLabel('Bill / invoice number').fill(NUMBER)
  await bill.getByLabel('Amount before GST (₹)').fill('40000')
  const d = new Date()
  await bill.getByLabel('Bill date').fill(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`)
  await expect(bill.getByTestId('payee-tds-preview')).toContainText(/1 %|TDS/)
  await bill.getByTestId('payee-bill-save').click()

  const row = box.getByTestId('payee-bills').locator('tr', { hasText: NUMBER })
  await expect(row).toContainText(NAME)
  await expect(row).toContainText('Draft')
})
