// Phase 14 D: a worker adds a driving licence on a phone (the expiry is needed), HR rejects it (a reason is
// needed), the worker adds it again and HR verifies it; HR publishes a policy, the worker reads and accepts
// it on a phone, HR sees the percent, and a new version asks again.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const JPG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(200, 0x31)])
let admin, worker, docId, policy

test.describe.configure({ mode: 'serial' })

async function phone(browser, creds, path) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
  return { ctx, page }
}

async function addLicence(page, withExpiry = true) {
  await page.getByTestId('md-add').click()
  await page.locator('#dv-kind').selectOption('driving_licence')
  await page.locator('#dv-number').fill(`MH12 ${TAG}`)
  if (withExpiry) {
    const d = new Date(); d.setDate(d.getDate() + 400)
    await page.locator('#dv-expiry').fill(d.toISOString().slice(0, 10))
  }
  await page.locator('#dv-file').setInputFiles({ name: 'dl.jpg', mimeType: 'image/jpeg', buffer: JPG })
  await page.getByTestId('dv-save').click()
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const email = `dv.worker.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Vault Worker ${TAG}`, email, password: 'Welcome@123', role: 'employee',
    designation: 'Driver' } })
  expect(r.status(), await r.text()).toBe(201)
  worker = { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
})

test.afterAll(async () => {
  if (policy) await admin.delete(`/api/hr-policies/${policy.id}`)
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('the worker adds a driving licence on a phone (the expiry is needed)', async ({ browser }) => {
  const { ctx, page } = await phone(browser, worker.creds, '/my-documents')
  await expect(page.getByTestId('mydocs-page')).toBeVisible()
  await addLicence(page, false)
  await expect(page.locator('#dv-expiry')).toHaveAttribute('aria-invalid', 'true')
  const d = new Date(); d.setDate(d.getDate() + 400)
  await page.locator('#dv-expiry').fill(d.toISOString().slice(0, 10))
  await page.getByTestId('dv-save').click()
  const me = await apiAs(worker.creds)
  await expect.poll(async () => ((await (await me.get('/api/vault/me')).json()).documents || []).length).toBe(1)
  docId = (await (await me.get('/api/vault/me')).json()).documents[0].id
  await me.dispose()
  await expect(page.getByTestId(`mydoc-status-${docId}`)).toContainText(/Waiting for HR/)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  await ctx.close()
})

test('HR rejects it (a reason is needed); the worker sees why and adds it again; HR verifies', async ({ page, loginAs, browser }) => {
  await loginAs('admin', '/documents/check')
  await expect(page.getByTestId('docscheck-page')).toBeVisible()
  await page.getByTestId(`dc-reject-${docId}`).click()
  await page.getByTestId(`dc-reject-yes-${docId}`).click()
  await expect(page.locator(`#dc-reason-${docId}`)).toHaveAttribute('aria-invalid', 'true')
  await page.locator(`#dc-reason-${docId}`).fill('The photo is blurred')
  await page.getByTestId(`dc-reject-yes-${docId}`).click()
  await expect(page.getByTestId(`dc-row-${docId}`)).toHaveCount(0)

  const { ctx, page: p } = await phone(browser, worker.creds, '/my-documents')
  await expect(p.getByTestId(`mydoc-status-${docId}`)).toContainText(/Not accepted/)
  await expect(p.getByTestId(`mydoc-${docId}`)).toContainText('The photo is blurred')
  await addLicence(p)
  const me = await apiAs(worker.creds)
  await expect.poll(async () => (await (await me.get('/api/vault/me')).json()).documents[0]?.id).not.toBe(docId)
  const newId = (await (await me.get('/api/vault/me')).json()).documents[0].id
  await me.dispose()
  await ctx.close()

  await page.goto('/documents/check')
  await page.getByTestId(`dc-verify-${newId}`).click()
  await expect(page.getByTestId(`dc-row-${newId}`)).toHaveCount(0)
  const st = await (await admin.get(`/api/vault/employees/${worker.id}`)).json()
  expect(st.documents[0].status).toBe('verified')
  expect(st.history.map((x) => x.id)).toContain(docId)
})

test('HR publishes a policy; the worker reads and accepts it; a new version asks again', async ({ page, loginAs, browser }) => {
  const r = await admin.post('/api/hr-policies', { data: { policy_name: `Phones on the floor ${TAG}`, category: 'conduct',
    description: 'No mobile phones near running machines.\nKeep them in the locker.' } })
  expect(r.status(), await r.text()).toBe(201)
  policy = await r.json()
  await loginAs('admin', '/hr-policies')
  await page.getByTestId(`pol-publish-${policy.id}`).click()
  await expect(page.getByTestId('pol-publish-dialog')).toBeVisible()
  await expect(page.getByTestId('pp-ack')).toBeChecked()
  await page.getByTestId('pp-save').click()
  await expect(page.getByTestId('pol-publish-dialog')).toHaveCount(0)

  const { ctx, page: p } = await phone(browser, worker.creds, `/policies/${policy.id}`)
  await expect(p.getByTestId('policy-page')).toBeVisible()
  await expect(p.getByTestId('policy-text')).toContainText('Keep them in the locker')
  await p.getByTestId('policy-accept').click()
  await expect(p.locator('#pr-read-error')).toBeVisible()                  // tick "I have read it" first
  await p.locator('#pr-read').check()
  await p.getByTestId('policy-accept').click()
  await expect(p.getByTestId('policy-accepted')).toBeVisible()
  await ctx.close()

  const st = await (await admin.get(`/api/vault/policies/${policy.id}/status`)).json()
  expect(st.done.map((x) => x.id)).toContain(worker.id)
  expect((await admin.post(`/api/vault/policies/${policy.id}/publish`, { data: { require_ack: true } })).status()).toBe(200)
  const me = await apiAs(worker.creds)
  const again = await (await me.get(`/api/vault/policies/${policy.id}`)).json()
  expect(again.version).toBe(2)
  expect(again.needs_ack).toBe(true)
  await me.dispose()
})
