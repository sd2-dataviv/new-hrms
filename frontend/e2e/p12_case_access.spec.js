// §78 C + H smoke: HR restricts a discipline case to named people with the Restrict Access card; another HR Head then
// gets a 404 for it and does not find it in the register; only a named person lifts it, with a reason. The audit row
// chain card on Security Controls: Verify Now. Phone: the card and its dialog fit.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Date.now().toString(36)
const day = (n = 0) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
let admin, other, otherCreds, otherId, workerId, caseId, caseNo

test.beforeAll(async () => {
  admin = await apiAs('admin')
  otherCreds = { email: `ca.hr.${TAG}@company.com`, password: 'Welcome@123' }        // another HR Head, left out
  const h = await admin.post('/api/employees', { data: { name: `Ca Other HR ${TAG}`, email: otherCreds.email, password: otherCreds.password,
    role: 'admin', designation: 'HR Head' } })
  expect(h.status(), await h.text()).toBe(201)
  otherId = (await h.json()).id
  other = await apiAs(otherCreds)
  const w = await admin.post('/api/employees', { data: { name: `Ca Worker ${TAG}`, email: `ca.worker.${TAG}@company.com`, password: 'Welcome@123',
    role: 'employee', designation: 'Operator' } })
  expect(w.status(), await w.text()).toBe(201)
  workerId = (await w.json()).id
  const r = await admin.post('/api/discipline/cases', { multipart: { data: JSON.stringify({
    employee_id: workerId, category: 'misconduct', incident_date: day(-1), description: 'Left the line for an hour without leave' }) } })
  expect(r.status(), await r.text()).toBe(201)
  const c = await r.json()
  caseId = c.id
  caseNo = c.number
})

test.afterAll(async () => {
  if (caseId) await admin.post(`/api/discipline/cases/${caseId}/close`, { data: { outcome: 'withdrawn', text: 'E2E clean-up after the run' } })
  for (const id of [workerId, otherId]) if (id) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  await other?.dispose()
  await admin?.dispose()
})

test.describe.serial('per-case HR access', () => {
  test('HR restricts a case to named people: other HR get a 404 and do not see it', async ({ page, loginAs }) => {
    expect((await other.get(`/api/discipline/cases/${caseId}`)).status()).toBe(200)
    await loginAs('admin', `/employment-relations?case=${caseId}`)
    const box = page.getByTestId('er-case')
    const card = box.getByTestId('case-access')
    await expect(card.getByTestId('case-access-open')).toBeVisible()
    await card.getByTestId('case-access-restrict').click()
    const dlg = page.getByTestId('case-access-dialog')
    await expect(dlg.getByTestId(`case-access-person-${otherId}`)).not.toBeChecked()
    await dlg.getByTestId('case-access-save').click()                                  // no reason yet
    await expect(dlg.locator('#ca-reason-error')).toContainText('Say why')
    await dlg.getByTestId('case-access-reason').fill(`${TAG}: the person is related to someone in HR`)
    await dlg.getByTestId('case-access-save').click()
    await expect(dlg).toBeHidden()
    await expect(card.getByTestId('case-access-chip')).toBeVisible()
    await expect(card.getByTestId('case-access-state')).toContainText('related to someone in HR')
    await expect(box.getByTestId('er-case-restricted')).toBeVisible()
    expect((await other.get(`/api/discipline/cases/${caseId}`)).status()).toBe(404)
    expect((await other.get(`/api/discipline/cases/${caseId}/access`)).status()).toBe(404)
    expect((await (await other.get('/api/discipline/cases')).json()).some((x) => x.id === caseId)).toBe(false)
    expect((await (await admin.get('/api/discipline/cases')).json()).find((x) => x.id === caseId)?.restricted).toBe(true)
    await page.keyboard.press('Escape')
    await expect(page.getByTestId(`er-restricted-${caseId}`).filter({ visible: true })).toBeVisible()   // the table (the phone list is hidden)
  })

  test('the other HR person does not find it in the browser', async ({ page, loginAs }) => {
    await loginAs(otherCreds, '/employment-relations')
    const reg = page.getByTestId('er-register')
    await expect(reg).toBeVisible()
    await expect(reg).not.toContainText(caseNo)
    await page.goto(`/employment-relations?case=${caseId}`)
    await expect(page.getByTestId('er-case')).toContainText(/Case not found|Could not open/)
  })

  test('only a named person lifts it, with a reason', async ({ page, loginAs }) => {
    const refused = await other.put(`/api/discipline/cases/${caseId}/access`, { data: { restricted: false, reason: 'Let me see it' } })
    expect(refused.status()).toBe(404)
    await loginAs('admin', `/employment-relations?case=${caseId}`)
    const card = page.getByTestId('er-case').getByTestId('case-access')
    await card.getByTestId('case-access-lift').click()
    const dlg = page.getByTestId('case-access-lift-dialog')
    await dlg.getByTestId('case-access-lift-reason').fill(`${TAG}: the inquiry is over`)
    await dlg.getByTestId('case-access-lift-save').click()
    await expect(dlg).toBeHidden()
    await expect(card.getByTestId('case-access-open')).toBeVisible()
    expect((await other.get(`/api/discipline/cases/${caseId}`)).status()).toBe(200)
    const logs = await (await admin.get('/api/audit/logs', { params: { action: 'case_access_lifted', limit: 5 } })).json()
    expect(logs.logs.some((l) => String(l.details?.reason || '').includes('the inquiry is over'))).toBe(true)
  })
})

test('the audit row chain card: Verify Now', async ({ page, loginAs }) => {
  await loginAs('admin', '/security/controls')
  const card = page.getByTestId('chain-rows')
  await expect(card).toContainText('Audit Row Chain')
  await card.getByTestId('chain-rows-verify').click()
  await expect(card.getByTestId('chain-rows-status')).toContainText(/Last checked .* rows?/)
  await expect(card.getByTestId('chain-rows-head')).toContainText('#')
  const s = await (await admin.get('/api/security-controls/audit-chain')).json()
  expect(s.head.hash).toMatch(/^[0-9a-f]{64}$/)
  expect(s.last_check.ok).toBe(true)
})

test('the Restrict Access card on a phone @mobile', async ({ page, loginAs }) => {
  await loginAs('admin', `/employment-relations?case=${caseId}`)
  const card = page.getByTestId('er-case').getByTestId('case-access')
  await expect(card).toBeVisible()
  const fits = await card.evaluate((el) => el.getBoundingClientRect().right <= window.innerWidth + 1)
  expect(fits).toBe(true)
  await card.getByTestId('case-access-restrict').click()
  await expect(page.getByTestId('case-access-dialog')).toBeVisible()
  await page.keyboard.press('Escape')
})
