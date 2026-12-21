// Phase 2: the installable app, punching with face + GPS, geofences, breaks.
//
// A new location ("QA Site …", geofenced around HITEC City) and a new employee
// there are made for this file and retired afterwards, so the demo accounts'
// attendance is untouched. The fake camera's frames go to the face stub, which
// "sees" whoever setFace() names.
import { test, expect, apiAs, apiLogin, setFace, sidebar } from './fixtures.js'

const SITE = { latitude: 17.4474, longitude: 78.3762 }
const FAR = { latitude: 17.46, longitude: 78.3762, accuracy: 15 }      // ~1.4 km north
const tag = Math.random().toString(36).slice(2, 7)

let admin, site, worker, creds

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const s = await admin.post('/api/locations', { data: {
    name: `QA Site ${tag}`, timezone: 'Asia/Kolkata', ...SITE, radius_m: 200,
    geofence_mode: 'strict', geofence_applies_to: 'both' } })
  expect(s.status(), await s.text()).toBe(201)
  site = await s.json()
  creds = { email: `field.${tag}@company.com`, password: 'Welcome@123' }
  const w = await admin.post('/api/employees', { data: {
    name: `Field Worker ${tag}`, ...creds, role: 'employee', designation: 'Field staff', location_id: site.id } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
})

test.afterAll(async () => {
  if (worker && (await admin.delete(`/api/employees/${worker.id}`)).status() !== 204) {
    await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

/** Open /punch as the field worker, standing at `where`. */
async function openPunch(page, where = { ...SITE, accuracy: 10 }) {
  await page.context().setGeolocation(where)
  await setFace(creds.email)
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token)
    localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto('/punch')
  await expect(page.getByTestId('punch-state')).toBeVisible()
}

const button = (page, name) => page.getByRole('button', { name, exact: true })

test('punch in at the site, take a break, punch out', async ({ page }) => {
  await openPunch(page)
  await expect(page.getByTestId('site-status')).toContainText(`You are at QA Site ${tag}`)
  await expect(page.getByTestId('punch-state')).toHaveText('You are punched out')

  await button(page, 'Punch In').click()
  await expect(page.getByText(/^Punch in at \d\d:\d\d$/)).toBeVisible()
  await expect(page.getByTestId('punch-state')).toContainText('You are punched in since')

  await button(page, 'Start Break').click()
  await expect(page.getByTestId('punch-state')).toContainText('You are on a break')
  await button(page, 'End Break').click()
  await expect(page.getByTestId('punch-state')).toContainText('You are punched in')
  await button(page, 'Punch Out').click()
  await expect(page.getByTestId('punch-state')).toHaveText('You are punched out')

  const timeline = page.getByTestId('punch-timeline').getByRole('listitem')
  await expect(timeline).toHaveCount(4)
  await expect(timeline.first()).toContainText('Punch in')
  await expect(timeline.first()).toContainText('At site')
})

test('outside a strict site the punch is refused', async ({ page }) => {
  await openPunch(page, FAR)
  await expect(page.getByTestId('site-status')).toContainText('1.4 km from')
  await expect(page.getByTestId('site-status')).toContainText('will be refused')
  await button(page, 'Punch In').click()
  await expect(page.getByText(/1\.4 km from QA Site .*; punches must be made within 200 m/)).toBeVisible()
  await expect(page.getByTestId('punch-state')).toHaveText('You are punched out')
})

test('lenient site: the outside punch is flagged and HR sees it', async ({ page, browser }) => {
  expect((await admin.put(`/api/locations/${site.id}`, { data: { geofence_mode: 'lenient' } })).ok()).toBeTruthy()
  await openPunch(page, FAR)
  await expect(page.getByTestId('site-status')).toContainText('flagged to your manager')
  await button(page, 'Punch In').click()
  await expect(page.getByText(/recorded, but flagged/)).toBeVisible()
  await expect(page.getByTestId('punch-timeline')).toContainText('Flagged')

  // HR's attendance page: the row is flagged and the punch shows where it was made
  const hr = await browser.newPage()
  const s = await apiLogin('admin')
  await hr.addInitScript((s) => {
    localStorage.setItem('token', s.token)
    localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await hr.goto('/attendance')
  await expect(hr.getByTestId(`flagged-${worker.id}`)).toBeVisible()
  await hr.getByTestId(`punches-${worker.id}`).click()
  const punches = hr.getByTestId('row-punches')
  await expect(punches).toContainText('outside · 1.4 km')
  await expect(punches).toContainText('Flagged')
  await hr.close()
})

test('HR sets a geofence on the map', async ({ page, loginAs }) => {
  await loginAs('admin', '/attendance')
  await page.getByRole('button', { name: 'Locations' }).click()
  await page.getByRole('button', { name: `Geofence for QA Site ${tag}` }).click()
  const editor = page.getByTestId('geofence-editor')
  await expect(editor).toBeVisible()
  // Click the map: the centre moves to where was clicked
  const before = await page.locator('#gf-lat').inputValue()
  const map = page.getByTestId('geofence-map')
  const box = await map.boundingBox()
  await map.click({ position: { x: box.width / 2 + 40, y: box.height / 2 - 30 } })
  await expect(page.locator('#gf-lat')).not.toHaveValue(before)
  await page.locator('#gf-radius').fill('300')
  await page.locator('#gf-mode').selectOption('strict')
  await page.getByRole('button', { name: 'Save geofence' }).click()
  await expect(page.getByText('Geofence saved')).toBeVisible()
  await expect(page.getByTestId(`fence-QA Site ${tag}`)).toHaveText('Strict · 300 m')
})

test('the app is installable', async ({ page, loginAs }) => {
  const res = await page.request.get('/manifest.webmanifest')
  expect(res.ok()).toBeTruthy()
  expect(res.headers()['content-type']).toContain('application/manifest+json')
  const m = await res.json()
  expect(m.name).toBe('HR Manager')
  expect(m.display).toBe('standalone')
  expect(m.start_url).toBe('/punch')
  const sizes = m.icons.map((i) => `${i.sizes}${i.purpose ? ` ${i.purpose}` : ''}`)
  expect(sizes).toEqual(expect.arrayContaining(['192x192', '512x512', '512x512 maskable']))
  for (const icon of m.icons) {
    const r = await page.request.get(`/${icon.src}`)
    expect(r.ok(), icon.src).toBeTruthy()
    expect(r.headers()['content-type']).toBe('image/png')
  }
  await loginAs('alice', '/dashboard')
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute('href', '/manifest.webmanifest')
  const sw = await page.evaluate(async () => (await navigator.serviceWorker.ready).active?.scriptURL)
  expect(sw).toMatch(/\/sw\.js$/)
})

test('phone: bottom tabs lead to the punch page @mobile', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  const tabs = page.getByTestId('mobile-tabbar')
  await expect(tabs).toBeVisible()
  await tabs.getByRole('link', { name: 'Punch' }).click()
  await expect(page).toHaveURL(/\/punch$/)
  await expect(page.getByTestId('shift-hint')).toContainText('Your shift today')
  await tabs.getByRole('button', { name: 'More' }).click()
  const menu = sidebar(page)
  await expect(menu).toBeInViewport()                                          // the menu drawer
  await expect(menu.getByTestId('nav-group-Work')).toHaveAttribute('aria-expanded', 'true')   // Punch's group
  await menu.getByTestId('nav-group-PayPapers').click()
  await expect(menu.getByRole('link', { name: 'Payroll' })).toBeVisible()
})
