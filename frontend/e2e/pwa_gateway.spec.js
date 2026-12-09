// QA round 3: a sign-in gateway in front (Cloudflare Access) whose session ran out. Pages come from
// the network (not the cached app), and API calls that end at its redirect reload the page once,
// then say the server can't be reached instead of showing empty figures.
import { test, expect, apiLogin } from './fixtures.js'

test('with the service worker on, pages come from the network, and from the cache only offline', async ({ browser }) => {
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  const s = await apiLogin('alice')
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto('/attendance')
  await page.waitForFunction(async () => !!(await navigator.serviceWorker.ready), null, { timeout: 20_000 })
  if (!(await page.evaluate(() => !!navigator.serviceWorker.controller))) await page.reload()
  await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller), { timeout: 15_000 }).toBeTruthy()
  // nginx answers 404 here; a worker serving its cached app would show the app instead
  const res = await page.goto('/assets/no-such-page')
  expect(res.status()).toBe(404)
  await expect(page.locator('#root')).toHaveCount(0)
  await ctx.setOffline(true)                           // offline, the cached app still opens
  await page.goto('/leaves').catch(() => {})
  await expect(page.locator('#root')).toHaveCount(1)
  await ctx.setOffline(false)
  await ctx.close()
})

test('API calls stopped by a gateway reload the page once, then a banner says so', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  let loads = 0
  page.on('load', () => { loads += 1 })
  await page.route('**/api/**', (route) => route.fulfill({ status: 302, headers: { location: 'https://gateway.invalid/login' } }))
  await page.reload()
  await expect(page.getByTestId('app-unreachable-banner')).toBeVisible({ timeout: 20_000 })
  expect(loads).toBe(2)                              // the reload above, then one by the app
  await page.waitForTimeout(3000)
  expect(loads).toBe(2)                              // and no loop
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await page.getByTestId('app-unreachable-banner').getByRole('button', { name: 'Reload' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByTestId('app-unreachable-banner')).toHaveCount(0)
})
