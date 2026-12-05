// Phase 17 B smoke: single sign-on settings and SCIM provisioning.
// HR adds an OIDC provider on /sso-settings (it can't reach a real identity provider: the issuer is on the
// reserved .invalid domain, so "Test" must report the error cleanly); the sign-in page shows no SSO button
// while none is active; an identity provider with a SCIM token creates a user, deactivates them (they can't
// sign in) and reactivates them (they can).
import { request } from '@playwright/test'
import { test, expect, apiAs, API_URL } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const ISSUER = `https://idp-${TAG}.invalid/tenant/v2.0`     // never resolves: nothing real is contacted
const PASSWORD = `Scim-Smoke-${TAG}-2026!`
let admin, scim, scimKeyId, scimUserId

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
})

test.afterAll(async () => {
  const list = await admin.get('/api/sso/admin/providers')
  if (list.ok()) {
    for (const p of (await list.json()).providers || []) {
      if (p.name.includes(TAG)) await admin.delete(`/api/sso/admin/providers/${p.id}`)
    }
  }
  if (scimUserId) await admin.put(`/api/employees/${scimUserId}`, { data: { is_active: false } })
  if (scimKeyId) await admin.delete(`/api/integrations/api-keys/${scimKeyId}`)
  await scim?.dispose()
})

test('the sign-in page shows no SSO button when none is active', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const active = await (await admin.get('/api/sso/providers')).json()
  test.skip(active.length > 0, 'an SSO provider is active on this backend')
  await page.goto('/login')
  await expect(page.locator('#email')).toBeVisible()
  await expect(page.getByTestId('sso-buttons')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('HR adds a provider; Test reports the unreachable provider cleanly; the secret is never shown', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/sso-settings')
  await expect(page.getByTestId('sso-settings-page')).toBeVisible()
  await expect(page.getByTestId('sso-redirect-uri')).toContainText('/sso/callback')
  await expect(page.getByTestId('scim-base-url')).toContainText('/api/scim/v2')
  await page.getByTestId('sso-add').click()
  // A server-side field error lands on the field (an issuer that is not https)
  await page.locator('#sso-name').fill(`Smoke OIDC ${TAG}`)
  await page.locator('#sso-kind').selectOption('generic')
  await page.locator('#sso-issuer').fill('ftp://nope')
  await page.locator('#sso-client_id').fill(`client-${TAG}`)
  await page.getByTestId('sso-save').click()
  await expect(page.locator('#sso-issuer')).toBeFocused()
  await expect(page.locator('#sso-issuer-error')).toBeVisible()
  await page.locator('#sso-issuer').fill(ISSUER)
  await page.locator('#sso-client_secret').fill(`secret-${TAG}-value`)
  await page.locator('#sso-allowed_domains').fill('company.com')
  await page.locator('#sso-is_active').uncheck()               // not on the sign-in page: other specs unaffected
  await page.getByTestId('sso-save').click()
  const card = page.locator('[data-testid^="sso-provider-"]').filter({ hasText: `Smoke OIDC ${TAG}` })
  await expect(card).toBeVisible()
  const id = (await card.getAttribute('data-testid')).replace('sso-provider-', '')
  await expect(page.getByTestId(`sso-secret-${id}`)).toHaveText('Set')
  await expect(page.locator('body')).not.toContainText(`secret-${TAG}-value`)
  await page.getByTestId(`sso-test-${id}`).click()
  await expect(card.getByTestId('sso-test-result')).toContainText('Problem')
  const api = await (await admin.get('/api/sso/admin/providers')).json()
  const saved = api.providers.find((p) => String(p.id) === id)
  expect(saved.client_secret).toBe('set')
  expect(JSON.stringify(api)).not.toContain(`secret-${TAG}-value`)
  expect(saved.last_test_ok).toBe(false)
  // Edit: an empty secret keeps the stored one
  await page.getByTestId(`sso-edit-${id}`).click()
  await expect(page.getByTestId('sso-secret-state')).toHaveText('(set)')
  await page.locator('#sso-name').fill(`Smoke OIDC ${TAG} edited`)
  await page.getByTestId('sso-save').click()
  await expect(page.getByTestId(`sso-provider-${id}`)).toContainText('edited')
  await expect(page.getByTestId(`sso-secret-${id}`)).toHaveText('Set')
  expect(errors).toEqual([])
})

const login = async (email) => {
  const ctx = await request.newContext({ baseURL: API_URL })
  const r = await ctx.post('/api/auth/login', { data: { email, password: PASSWORD } })
  await ctx.dispose()
  return r.status()
}

test('SCIM: create, deactivate (no sign-in), reactivate (sign-in)', async () => {
  const k = await admin.post('/api/integrations/api-keys', { data: { name: `Entra SCIM ${TAG}`, scopes: ['scim'] } })
  expect(k.status(), await k.text()).toBe(201)
  scimKeyId = (await k.json()).id
  scim = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${(await k.json()).key}` } })
  const email = `scim.${TAG}@company.com`
  const created = await scim.post('/api/scim/v2/Users', { data: {
    schemas: ['urn:ietf:params:scim:schemas:core:2.0:User'], userName: email, externalId: `aad-${TAG}`, active: true,
    name: { givenName: 'Scim', familyName: `Person ${TAG}` }, title: 'Operator',
    'urn:ietf:params:scim:schemas:extension:enterprise:2.0:User': { department: 'Assembly' } } })
  expect(created.status(), await created.text()).toBe(201)
  expect(created.headers()['content-type']).toContain('application/scim+json')
  scimUserId = Number((await created.json()).id)
  const found = await (await scim.get('/api/scim/v2/Users', { params: { filter: `userName eq "${email}"` } })).json()
  expect(found.totalResults).toBe(1)
  // SCIM people sign in by SSO; HR gives this one a password so the block can be seen on the password path
  const pw = await admin.put(`/api/employees/${scimUserId}/password`, { data: { new_password: PASSWORD } })
  expect(pw.status(), await pw.text()).toBe(204)
  expect(await login(email)).toBe(200)

  const off = await scim.patch(`/api/scim/v2/Users/${scimUserId}`, { data: {
    schemas: ['urn:ietf:params:scim:api:messages:2.0:PatchOp'], Operations: [{ op: 'Replace', path: 'active', value: 'False' }] } })
  expect(off.status(), await off.text()).toBe(200)
  expect((await off.json()).active).toBe(false)
  expect(await login(email)).toBe(403)                       // blocked (needs sso.sign_in_blocked in auth.login)
  const emp = await (await admin.get(`/api/employees/${scimUserId}`)).json()
  expect(emp.is_active).toBe(true)                            // not made inactive, no exit started

  const on = await scim.patch(`/api/scim/v2/Users/${scimUserId}`, { data: {
    schemas: ['urn:ietf:params:scim:api:messages:2.0:PatchOp'], Operations: [{ op: 'Replace', path: 'active', value: 'True' }] } })
  expect(on.status()).toBe(200)
  expect(await login(email)).toBe(200)

  // Without a token: a SCIM error, not the app's own error format
  const anon = await request.newContext({ baseURL: API_URL })
  const r = await anon.get('/api/scim/v2/Users')
  expect(r.status()).toBe(401)
  expect((await r.json()).schemas).toEqual(['urn:ietf:params:scim:api:messages:2.0:Error'])
  await anon.dispose()
})
