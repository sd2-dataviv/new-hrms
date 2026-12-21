// Phase 6 A: entities and divisions, a site in a UAE entity, an HR Head limited
// to it, and staff ID documents with expiry. Own records, retired afterwards.
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const idNumber = `784-1990-${String(Date.now()).slice(-7)}-1`      // its own each run: one ID number, one person
const hrCreds = { email: `uae.hr.${tag}@company.com`, password: 'Welcome@123' }
let admin, entity, site, hr, worker

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => { admin = await apiAs('admin') })

test.afterAll(async () => {
  if (hr) await admin.put(`/api/org/hr-access/${hr.id}`, { data: { scopes: [] } })
  for (const e of [worker, hr]) {
    if (e && (await admin.delete(`/api/employees/${e.id}`)).status() !== 204) {
      await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
    }
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('Group HR adds a UAE entity with a division, and a site in it', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation')
  await page.getByRole('button', { name: 'New entity' }).click()
  const modal = page.getByTestId('entity-modal')
  await modal.locator('#en-name').fill(`ABC FZE ${tag}`)
  await modal.locator('#en-country').selectOption('AE')
  await modal.locator('#en-legal').fill('ABC Industries FZE')
  await expect(modal.getByRole('button', { name: 'Sat' })).toHaveAttribute('aria-pressed', 'true')   // UAE weekend
  await expect(modal.getByRole('button', { name: 'Fri' })).toHaveAttribute('aria-pressed', 'false')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`ABC FZE ${tag} saved`)).toBeVisible()
  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `ABC FZE ${tag}`)
  const card = page.getByTestId(`entity-${entity.id}`)
  await expect(card).toContainText('AED · Asia/Dubai · weekend Sat–Sun')
  await card.getByLabel(`New division of ABC FZE ${tag}`).fill('Packaging')
  await card.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(card).toContainText('Packaging')

  await page.goto('/attendance')
  await page.getByRole('button', { name: 'Locations' }).click()
  await page.getByPlaceholder('e.g. Dubai Office').fill(`Jebel Ali ${tag}`)
  await page.locator('#loc-entity').selectOption(String(entity.id))
  await expect(page.getByPlaceholder('e.g. Asia/Dubai')).toHaveValue('Asia/Dubai')
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByText('Location added')).toBeVisible()
  site = (await (await admin.get('/api/locations')).json()).find((l) => l.name === `Jebel Ali ${tag}`)
  expect(site.entity_id).toBe(entity.id)
})

test('an HR Head limited to the UAE sees only its people', async ({ page, loginAs }) => {
  const mk = async (data) => {
    const r = await admin.post('/api/employees', { data: { password: 'Welcome@123', location_id: site.id, ...data } })
    expect(r.status(), await r.text()).toBe(201)
    return r.json()
  }
  hr = await mk({ name: `Layla ${tag}`, email: hrCreds.email, role: 'admin', designation: 'HR' })
  worker = await mk({ name: `Omar ${tag}`, email: `omar.${tag}@company.com`, role: 'employee', designation: 'Operator',
    monthly_salary: 4500 })

  await loginAs('admin', '/organisation')
  await page.getByRole('tab', { name: 'HR access' }).click()
  await page.getByRole('button', { name: `Change access of Layla ${tag}` }).click()
  const modal = page.getByTestId('hr-access-modal')
  await modal.getByLabel(`ABC FZE ${tag} (all)`).check()
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`Layla ${tag}: access saved`)).toBeVisible()
  await expect(page.getByTestId(`hr-${hr.id}`)).toContainText(`ABC FZE ${tag}`)

  await loginAs(hrCreds, '/employees')
  await expect(page.getByTestId('scope-badge')).toHaveText(new RegExp(`ABC FZE ${tag}`))
  await expect(page.getByText(`Omar ${tag}`)).toBeVisible()
  await expect(page.getByText('Alice Johnson')).toHaveCount(0)
  await expect(page.getByText('Bob Martinez')).toHaveCount(0)
  await expect(page.getByText(/AED\s*4,500\.00/)).toBeVisible()
})

test('HR records a residence ID that expires soon; it is listed and flagged', async ({ page, loginAs }) => {
  const soon = new Date(); soon.setDate(soon.getDate() + 20)
  const iso = `${soon.getFullYear()}-${String(soon.getMonth() + 1).padStart(2, '0')}-${String(soon.getDate()).padStart(2, '0')}`
  await loginAs('admin', `/employees/${worker.id}`)
  const box = page.getByTestId('id-documents')
  await box.getByRole('button', { name: 'Add' }).click()
  await box.locator('#idd-kind').selectOption('residence_id')
  await box.locator('#idd-number').fill(idNumber)
  await box.locator('#idd-expiry').fill(iso)
  await box.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Residence ID (Emirates ID / Iqama) saved')).toBeVisible()
  await expect(box).toContainText('≤ 30 days')

  await page.goto('/organisation')
  await page.getByRole('tab', { name: 'Expiring documents' }).click()
  await expect(page.getByTestId('expiring-table')).toContainText(`Omar ${tag}`)
})
