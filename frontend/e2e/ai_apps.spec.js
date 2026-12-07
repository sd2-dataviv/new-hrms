// AI-3 (2026-11-26): an outside AI app connects through the consent page; HR manages it; people disconnect it.
import { createHash, randomBytes } from 'node:crypto'
import { request } from '@playwright/test'
import { test, expect, formSignIn, API_URL } from './fixtures.js'

const REDIRECT = 'http://localhost:3333/callback'

/** What an AI app does before the person sees anything: register, then /authorize. Returns the consent path. */
async function appAsks(name = `E2E app ${Date.now()}`) {
  const ctx = await request.newContext({ baseURL: API_URL })
  const reg = await ctx.post('/mcp/register', { data: { client_name: name, redirect_uris: [REDIRECT],
    token_endpoint_auth_method: 'none', grant_types: ['authorization_code', 'refresh_token'] } })
  expect(reg.status()).toBe(201)
  const { client_id: cid } = await reg.json()
  const challenge = createHash('sha256').update(randomBytes(32).toString('base64url')).digest('base64url')
  const q = new URLSearchParams({ response_type: 'code', client_id: cid, redirect_uri: REDIRECT, code_challenge: challenge,
    code_challenge_method: 'S256', state: 'e2e', scope: 'mcp:read mcp:write' })
  const r = await ctx.get(`/mcp/authorize?${q}`, { maxRedirects: 0 })
  expect(r.status()).toBe(302)
  const loc = new URL(r.headers().location)
  await ctx.dispose()
  return { cid, name, path: `${loc.pathname}${loc.search}` }
}

test('HR approves a new app and allows it; the app gets a code; it shows under Connected apps', async ({ page, loginAs }) => {
  let back = ''
  await page.route('http://localhost:3333/**', (route) => { back = route.request().url(); return route.fulfill({ body: 'app' }) })
  const app = await appAsks()
  await loginAs('admin', app.path)
  await expect(page.getByTestId('oauth-app-name')).toHaveText(app.name)
  await expect(page.getByTestId('oauth-scopes')).toContainText('not allowed for this app')
  const allow = page.getByTestId('oauth-allow')
  await expect(allow).toBeDisabled()                                   // a new app needs HR's approval first
  await page.getByTestId('oauth-approve-app').check()
  await allow.click()
  await expect.poll(() => back).toContain('code=')
  expect(new URL(back).searchParams.get('state')).toBe('e2e')
  await page.waitForURL(/localhost:3333/)

  await page.goto('/integrations?tab=ai-apps')
  const row = page.getByTestId(`aiapp-${app.cid}`)
  await expect(row).toContainText('Approved')
  await page.goto('/my-profile')
  const mine = page.getByTestId('connected-apps')
  await expect(mine).toContainText(app.name)
  await expect(page.getByTestId('mcp-url')).toContainText('/mcp')
  const item = mine.locator('li', { hasText: app.name })
  await item.getByRole('button', { name: 'Disconnect' }).click()
  await item.getByRole('button', { name: 'Sure?' }).click()
  await expect(mine).not.toContainText(app.name)
})

test('signed out: sign in first, then back on the consent page', async ({ page }) => {
  const app = await appAsks()
  await page.goto(app.path)
  await expect(page).toHaveURL(/\/login\?next=/)
  await formSignIn(page, 'admin')
  await expect(page).toHaveURL(/\/oauth\/consent\?req=/)
  await expect(page.getByTestId('oauth-app-name')).toHaveText(app.name)
})

test('an employee can not connect while only HR may', async ({ page, loginAs }) => {
  const app = await appAsks()
  await loginAs('alice', app.path)
  await expect(page.getByTestId('oauth-not-allowed')).toBeVisible()
  await expect(page.getByTestId('oauth-allow')).toBeDisabled()
})

test('a used or unknown link says so', async ({ page, loginAs }) => {
  await loginAs('admin', '/oauth/consent?req=not-a-real-one')
  await expect(page.getByTestId('oauth-error')).toContainText('not valid')
})
