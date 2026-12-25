// §66 phase 6 (platform hardening): ID numbers masked with an audited Show (desktop and phone), HR limited to one site,
// webhook dead letters (needs E2E_DB_CONTAINER to make one), a SAML sign-in button that goes to the identity provider.
import AxeBuilder from '@axe-core/playwright'
import { request } from '@playwright/test'
import { test, expect, apiAs, apiLogin, dbValue } from './fixtures.js'

const API_URL = process.env.E2E_API_URL || 'http://127.0.0.1:8051'
const TAG = Math.random().toString(36).slice(2, 7)
const UAN = `9${String(Date.now()).slice(-11)}`             // one person per UAN: a new one each run
// a test identity provider's public certificate (no key anywhere: nothing here is signed)
const IDP_CERT = 'MIICxDCCAaygAwIBAgIUYKusLSdDCK+9yK+RxR9jJw/GVK4wDQYJKoZIhvcNAQELBQAwHDEaMBgGA1UEAwwRSFJNUyBFMkUgVGVzdCBJZFAwHhcNMjYxMjI0MDgwMjMwWhcNMzYxMjIyMDgwMjMwWjAcMRowGAYDVQQDDBFIUk1TIEUyRSBUZXN0IElkUDCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBAJeOVJI5pxk6NJaJ3yI4ZSGzkJTgP3GCpz6i0cR2PmH54JFI+fJAZ9IrRkdIwz8UU0RynR99TCjW/pZVsAt83R45dPIZXWFcAzylQvi4iNvVPamzlYffN/u+B/IClebo+VSZba5PJelU8np6ht21U3o5mtGuvDug6m/1hSH3+DKKP0KYaEz7Vy6sIpxFnlSLvz2fctb/d9sc4VsotvqEyuGJ3cywx5NEYw92AhAp1txNdOeD6VyhNZ8fsRJWqY1QQZHXn6U7DOP8L52xhXa3DhfvKTvxl9s5AARxPlS4VkmrO5hY94c/uEbLQ+tH+/T5BCRXbaQOhByTOkCUaGHYJ0MCAwEAATANBgkqhkiG9w0BAQsFAAOCAQEATDht4TqbQbZSr3LiUkGSBwd1GdsosV3ZENuLzpX/ZajyStsNtBNqgg0KJv5y1Lqsqo8AqHcHqWbG9b9I+8rX/Fqrc5HWtudtYAIz4OmumDVVYIoOVRSLcv1Q97h0QdOdakYCkobfMFkzPnjCwMKSPtLW0dLQ553rB9mEK9fOibEJ+qkfEdQxqXD09sfdSZZbA1Sbm43787PL5T9lVJvZrGAsbPCkhHYfZL9qz61KSx78UokEJYRkS3tSCzrxM5iMpyQq9K4oouwE7uNsS3Acaxa29lOOQcbqEOh1lVpi53uzQUSEIdS+HAkXgmnZb9RvYCPXl914wdpY3aqRdcveqQ=='
let admin, ravi, docId

test.describe.configure({ mode: 'serial' })

async function person(name, extra = {}) {
  const email = `p6.${name.toLowerCase()}.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `${name} ${TAG}`, email, password: 'Welcome@123', role: 'employee',
    designation: 'QA', ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  return { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
}

async function signIn(page, creds, path) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
}

async function axe(page, include) {
  let b = new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
  if (include) b = b.include(include)
  const r = await b.analyze()
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  ravi = await person('Ravi')
  const st = await admin.put(`/api/compliance/employees/${ravi.id}/statutory`, { data: {
    pan: 'ABCDE1234F', uan: UAN, bank_account: '123456789012', bank_ifsc: 'HDFC0001234' } })
  expect(st.status(), await st.text()).toBe(200)
  const d = await admin.post(`/api/org/employees/${ravi.id}/documents`, { data: { kind: 'passport', number: `Z${TAG}4567` } })
  expect(d.status(), await d.text()).toBe(201)
  docId = (await d.json()).id
})

test.afterAll(async () => { await admin.dispose() })

test('ID numbers are masked and each Show is logged', async ({ page, loginAs }) => {
  await loginAs('admin', `/employees/${ravi.id}`)
  const card = page.getByTestId('statutory-details')
  await expect(card.getByTestId('st-view-pan')).toHaveText('••••234F')
  await expect(card.getByTestId('st-view-uan')).toHaveText(`••••${UAN.slice(-4)}`)
  await card.getByTestId('st-view-pan-show').click()
  await expect(card.getByTestId('st-view-pan')).toHaveText('ABCDE1234F')
  await expect(card.getByRole('button', { name: 'Hide PAN' })).toBeVisible()
  const logs = await (await admin.get('/api/audit/logs', { params: { action: 'sensitive_field_viewed', limit: 5 } })).json()
  const mine = logs.logs.find((l) => l.resource_id === String(ravi.id))
  expect(mine, JSON.stringify(logs.logs.slice(0, 2))).toBeTruthy()
  expect(JSON.stringify(mine)).not.toContain('ABCDE1234F')
  const number = page.getByTestId(`iddoc-number-${docId}`)
  await expect(number).toHaveText('••••4567')
  await page.getByTestId(`iddoc-number-${docId}-show`).click()
  await expect(number).toHaveText(`Z${TAG}4567`)
  await card.getByTestId('statutory-edit').click()
  const ask = page.getByTestId('statutory-reveal-edit')
  await expect(ask).toContainText('logged')
  await ask.getByRole('button', { name: 'Show Numbers and Edit' }).click()
  await expect(page.locator('#st-pan')).toHaveValue('ABCDE1234F')
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await axe(page, '[data-testid="statutory-details"]')
})

test('@mobile the Show button on a phone', async ({ page }) => {
  await signIn(page, { email: 'admin@company.com', password: 'admin123' }, `/employees/${ravi.id}`)
  const show = page.getByTestId('statutory-details').getByTestId('st-view-bank_account-show')
  await show.scrollIntoViewIfNeeded()
  const box = await show.boundingBox()
  expect(box.height).toBeGreaterThanOrEqual(44)
  await show.click()
  await expect(page.getByTestId('st-view-bank_account')).toHaveText('123456789012')
})

test('an HR Head limited to one site sees only its people', async ({ page, loginAs }) => {
  let ents = await (await admin.get('/api/org/entities')).json()
  let ent = ents.find((e) => e.is_default) || ents[0]
  if (!ent) {
    const r = await admin.post('/api/org/entities', { data: { name: `P6 Co ${TAG}`, country: 'IN' } })
    expect(r.status(), await r.text()).toBe(201)
    ent = await r.json()
  }
  const mkSite = async (name) => {
    const r = await admin.post('/api/locations', { data: { name: `${name} ${TAG}`, timezone: 'Asia/Kolkata', entity_id: ent.id } })
    expect(r.status(), await r.text()).toBeLessThan(300)
    return r.json()
  }
  const office = await mkSite('P6 Office')          // made first: on an empty company it becomes the default site
  const plant = await mkSite('P6 Plant')
  await person('Kiran', { location_id: plant.id })
  await person('Mohan', { location_id: office.id })
  const hr = await person('Sitehr', { role: 'admin', location_id: plant.id })
  await loginAs('admin', '/organisation')
  await page.getByRole('tab', { name: 'HR access' }).click()
  await page.getByRole('button', { name: `Change access of Sitehr ${TAG}` }).click()
  const modal = page.getByTestId('hr-access-modal')
  await modal.locator('#narrow-entity_id').selectOption(String(ent.id))
  await modal.locator('#narrow-location_id').selectOption(String(plant.id))
  await modal.getByTestId('narrow-add').click()
  await expect(modal.getByTestId('narrow-row-0')).toContainText(`P6 Plant ${TAG}`)
  await axe(page, '[data-testid="hr-access-modal"]')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`Sitehr ${TAG}: access saved`)).toBeVisible()
  await expect(page.getByTestId(`hr-${hr.id}`)).toContainText(`P6 Plant ${TAG}`)
  const s = await apiLogin(hr.creds)
  const api = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${s.token}` } })
  const people = await (await api.get('/api/employees', { params: { limit: 500 } })).json()
  const names = (Array.isArray(people) ? people : people.items || people.employees || []).map((e) => e.name)
  expect(names).toContain(`Kiran ${TAG}`)
  expect(names).not.toContain(`Mohan ${TAG}`)
  await api.dispose()
})

test('a dead letter is discarded with a reason', async ({ page, loginAs }) => {
  test.skip(!process.env.E2E_DB_CONTAINER, 'making a dead letter needs the stack database (E2E_DB_CONTAINER)')
  const h = await admin.post('/api/integrations/webhooks', { data: { name: `P6 ERP ${TAG}`, url: `https://erp.example.com/p6-${TAG}`, events: ['punch.created'] } })
  expect(h.status(), await h.text()).toBe(201)
  const hook = await h.json()
  const id = Number(dbValue(`insert into webhook_deliveries (webhook_id, event, payload, ok, status_code, error, attempts, created_at, state, dead_at)
    values (${hook.id}, 'punch.created', '{}', false, 503, 'HTTP 503', 9, now() at time zone 'utc', 'dead', now() at time zone 'utc') returning id`).split('\n')[0])
  await loginAs('admin', '/integrations?tab=webhooks')
  const dl = page.getByTestId('dead-letters')
  await expect(dl.getByTestId(`dead-${id}`)).toContainText(`P6 ERP ${TAG}`)
  await axe(page, '[data-testid="dead-letters"]')
  await dl.getByTestId(`dead-discard-${id}`).click()
  const dialog = page.getByTestId('dead-discard')
  await dialog.locator('#dl-reason').fill('ERP moved')
  await dialog.getByRole('button', { name: 'Discard' }).click()
  await expect(page.getByTestId(`dead-${id}`)).toHaveCount(0)
  expect(dbValue(`select state from webhook_deliveries where id = ${id}`)).toBe('discarded')
  await admin.delete(`/api/integrations/webhooks/${hook.id}`)
})

test('a SAML option sends the browser to the identity provider', async ({ page, loginAs, browser }) => {
  const r = await admin.post('/api/sso/admin/providers', { data: { name: `E2E SAML ${TAG}`, kind: 'generic', protocol: 'saml',
    saml_entity_id: 'https://idp.e2e.test/saml', saml_sso_url: 'https://idp.e2e.test/sso', saml_certs: [IDP_CERT], is_active: true } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  try {
    await loginAs('admin', '/sso-settings')
    const card = page.getByTestId(`sso-provider-${p.id}`)
    await expect(card).toContainText('SAML 2.0')
    await expect(page.getByTestId(`sso-sp-acs-${p.id}`)).toContainText(`/api/sso/saml/${p.id}/acs`)
    await axe(page, `[data-testid="sso-provider-${p.id}"]`)
    const ctx = await browser.newContext({ baseURL: test.info().project.use.baseURL })   // signed out
    const out = await ctx.newPage()
    await out.route('https://idp.e2e.test/**', (route) => route.fulfill({ status: 200, contentType: 'text/html', body: '<h1>Test IdP</h1>' }))
    await out.goto('/login')
    await out.getByRole('button', { name: `Sign in with E2E SAML ${TAG}` }).click()
    await out.waitForURL(/idp\.e2e\.test\/sso\?/)
    const q = new URL(out.url()).searchParams
    expect(q.get('SAMLRequest')).toBeTruthy()
    expect(q.get('RelayState')).toBeTruthy()
    await ctx.close()
  } finally {
    await admin.delete(`/api/sso/admin/providers/${p.id}`)
  }
})
