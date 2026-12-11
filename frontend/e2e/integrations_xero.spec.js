// 34 H: HR adds a Xero app (the form, the scopes help, "Sign in to Xero" sends the browser to login.xero.com
// with the right query; Xero itself is never reached), then the ClearTax 24Q and Form 16 Part B files download.
import { test, expect, apiAs } from './fixtures.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
let admin
const apps = []

test.beforeAll(async () => { admin = await apiAs('admin') })

test.afterAll(async () => {
  for (const id of apps) await admin.delete(`/api/integrations/apps/${id}`)
  await admin.dispose()
})

test('HR adds a Xero app and "Sign in to Xero" goes to login.xero.com', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  let authorize = null
  await page.route(/^https:\/\/login\.xero\.com\//, (route) => {
    authorize = route.request().url()
    return route.fulfill({ status: 200, contentType: 'text/html', body: '<p>stub Xero</p>' })
  })
  await loginAs('admin', '/integrations?tab=apps')
  await expect(page.getByTestId('accounting-apps')).toContainText('QuickBooks Online, Xero or Tally Prime')
  const form = page.getByTestId('app-form')
  await form.locator('#app-new-kind').selectOption('xero')
  await expect(form.getByTestId('app-new-help')).toContainText('developer.xero.com')
  await expect(form.getByTestId('app-new-help')).toContainText('accounting.manualjournals')
  await expect(form.locator('#app-new-data_centre')).toHaveCount(0)            // Zoho only
  await form.getByRole('button', { name: 'Add app' }).click()                   // nothing filled: both asked for
  await expect(form.locator('#app-new-client_id')).toHaveAttribute('aria-invalid', 'true')
  await expect(form.locator('#app-new-client_secret')).toHaveAttribute('aria-invalid', 'true')
  await form.locator('#app-new-name').fill(`${TAG} Xero`)
  await form.locator('#app-new-client_id').fill('E2E34XEROCLIENTID0000000000000000')
  await form.locator('#app-new-client_secret').fill('e2e34-not-a-real-secret')
  await form.getByRole('button', { name: 'Add app' }).click()
  await expect(page.getByText(`${TAG} Xero added`)).toBeVisible()
  const app = (await (await admin.get('/api/integrations/apps')).json()).find((a) => a.name === `${TAG} Xero`)
  apps.push(app.id)
  expect(app.kind).toBe('xero')
  expect(app.connected).toBeFalsy()

  const added = page.getByTestId('app-added')
  await expect(added.getByRole('button', { name: 'Sign in to Xero' })).toBeVisible()
  await expect(page.getByTestId(`app-state-${app.id}`)).toHaveText('Not connected')
  // the sign-in comes back to PUBLIC_APP_URL: a stack without it says so plainly
  const noUrl = added.getByTestId(`app-redirect-error-${app.id}`)
  await expect(added.getByTestId(`app-redirect-${app.id}`).or(noUrl)).toBeVisible()
  if (await noUrl.isVisible()) {
    await expect(noUrl).toContainText('Set PUBLIC_APP_URL')
    await added.getByRole('button', { name: 'Sign in to Xero' }).click()
    await expect(added.getByRole('alert').last()).toContainText('Set PUBLIC_APP_URL')
    expect(authorize).toBeNull()
    test.skip(true, 'this stack has no PUBLIC_APP_URL, so the Xero sign-in address cannot be made')
  }
  await expect(added.getByTestId(`app-redirect-${app.id}`)).toContainText('Redirect address to register in Xero')
  await added.getByRole('button', { name: 'Sign in to Xero' }).click()
  await expect.poll(() => authorize).not.toBeNull()
  const u = new URL(authorize)
  expect(u.origin + u.pathname).toBe('https://login.xero.com/identity/connect/authorize')
  expect(u.searchParams.get('response_type')).toBe('code')
  expect(u.searchParams.get('client_id')).toBe('E2E34XEROCLIENTID0000000000000000')
  expect(u.searchParams.get('scope').split(' ')).toEqual(expect.arrayContaining(
    ['offline_access', 'accounting.settings.read', 'accounting.contacts', 'accounting.invoices', 'accounting.manualjournals']))
  expect(u.searchParams.get('redirect_uri')).toMatch(/^https?:\/\/.+/)
  expect(u.searchParams.get('state')).toBeTruthy()
  expect(authorize).not.toContain('e2e34-not-a-real-secret')
  expect(errors).toEqual([])
})

test('the ClearTax 24Q and Form 16 Part B files download as Excel', async ({ page, loginAs }) => {
  const isXlsx = async (d) => {
    const buf = await (await import('node:fs')).promises.readFile(await d.path())
    return buf.subarray(0, 2).toString() === 'PK'
  }
  await loginAs('admin', '/compliance?tab=dues')
  await page.getByRole('button', { name: 'Cross-checks & quarter' }).click()
  await expect(page.getByTestId('dues-quarter')).toBeVisible()
  await expect(page.getByTestId('cleartax-note')).toContainText('ClearTax')
  let dl = page.waitForEvent('download')
  await page.getByTestId('cleartax-24q').click()
  // deducted and deposited TDS differ on this shared stack: the file then needs a note
  const noteBox = page.getByTestId('tds-note-box')
  if (await noteBox.waitFor({ timeout: 5000 }).then(() => true, () => false)) {
    await page.locator('#dq-note').fill('E2E34 check: challans are entered later')
    await noteBox.getByRole('button', { name: 'Download with this note' }).click()
  }
  let d = await dl
  expect(d.suggestedFilename()).toMatch(/^ClearTax_24Q_\d{4}-\d{2}_Q[1-4]\.xlsx$/)
  expect(await isXlsx(d)).toBeTruthy()
  await expect(page.getByTestId('form138-error')).toHaveCount(0)

  await page.goto('/tax/admin?tab=yearend')
  await expect(page.getByTestId('taxadmin-yearend')).toBeVisible()
  const file = page.waitForEvent('download').catch(() => null)
  await page.getByTestId('ye-cleartax-form16').click()
  // a company with no finalised payslips this year (a fresh test company) gets the reason, not a file
  const none = page.getByText(/No finalised payslips in \d{4}-\d{2}/)
  const got = await Promise.race([file.then((x) => x && 'file'), none.waitFor({ timeout: 30_000 }).then(() => 'none')])
  if (got === 'file') {
    d = await file
    expect(d.suggestedFilename()).toMatch(/^ClearTax_Form16_PartB_\d{4}-\d{2}\.xlsx$/)
    expect(await isXlsx(d)).toBeTruthy()
  } else {
    await expect(none).toBeVisible()
  }
})
