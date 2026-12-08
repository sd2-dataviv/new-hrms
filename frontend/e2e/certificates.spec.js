// Roadmap 26 C: HR's salary TDS certificates tab (upload, counts, an unmatched PDF) and the person's card in My Tax.
import { test, expect } from './fixtures.js'

const L = () => String.fromCharCode(65 + Math.floor(Math.random() * 26))
const PAN = `QQ${L()}${L()}${L()}${String(Math.floor(Math.random() * 10000)).padStart(4, '0')}${L()}`
const PDF = Buffer.from(`%PDF-1.4\n% ${PAN} ${Date.now()}\n%%EOF\n`)

test('HR sees the certificates tab; a PDF with an unknown PAN stays not matched', async ({ page, loginAs }) => {
  await loginAs('admin', '/tax/admin?tab=certs')
  await expect(page.getByTestId('taxadmin-certs')).toBeVisible()
  await expect(page.getByTestId('cert-form')).toContainText(/Form (130|16)/)
  await expect(page.getByTestId('cert-file')).toBeVisible()
  await expect(page.getByTestId('cert-counts')).toBeVisible()
  await page.getByTestId('cert-file').setInputFiles({ name: `${PAN}_cert.pdf`, mimeType: 'application/pdf', buffer: PDF })
  await page.getByTestId('cert-upload').click()
  await expect(page.getByTestId('cert-upload-result')).toContainText(/1 not matched/)
  const row = page.getByTestId('cert-table').locator('tr', { hasText: PAN })
  await expect(row).toContainText('Not matched')
  await expect(row).toContainText(/Not signed/)
})

test('the person sees their TDS certificates in My Tax', async ({ page, loginAs }) => {
  await loginAs('admin', '/tax')
  await expect(page.getByTestId('tax-page')).toBeVisible()
  await expect(page.getByTestId('my-certs')).toContainText('Your TDS Certificates')
})
