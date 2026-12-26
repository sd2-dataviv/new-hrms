// Roadmap 68: CCTV alerts. The root switches the opt-in module on; HR sets up a zone, camera, rule, detection source
// and CCTV staff; the face stub's simulator sends a signed event; the operator acknowledges it on a phone, sees the
// watermarked picture and marks a false alarm; the supervisor holds and exports it; the page in Arabic (RTL).
// Own people and setup; the module is switched off again after.
import { test, expect, apiAs, apiLogin, rootApi, rootOff, canBeRoot, waitForModuleCache, FACE_STUB_URL } from './fixtures.js'
import cctv from '../src/i18n/messages/cctv.js'

const TAG = `E2E68 ${Math.random().toString(36).slice(2, 7)}`
const LABEL = `${TAG} Cash left unattended`
let admin, root, company, offBefore, op, sup, src, alertId

test.describe.configure({ mode: 'serial' })
test.skip(!canBeRoot(), 'needs a stack where the suite can act as the system root')

async function person(name, siteId) {
  const email = `e2e68.${name.toLowerCase()}.${Date.now() % 1e8}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `${TAG} ${name}`, email, password: 'Welcome@123', role: 'employee',
    designation: 'Security Officer', monthly_salary: 20000, location_id: siteId } })
  expect(r.status(), await r.text()).toBe(201)
  return { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
}

async function signedIn(browser, who, path, { phone = false } = {}) {
  const ctx = await browser.newContext(phone ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } : { viewport: { width: 1280, height: 860 } })
  const page = await ctx.newPage()
  const s = await apiLogin(who.creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
  return { ctx, page }
}

test.beforeAll(async () => {
  root = await rootApi()
  const list = await (await root.get('/api/system/companies')).json()
  company = list.find((c) => c.is_default) || list[0]
  offBefore = company.modules_off
  const on = await root.put(`/api/system/companies/${company.id}`, { data: { modules_off: offBefore.filter((m) => m !== 'cctv') } })
  expect(on.status(), await on.text()).toBe(200)
  await waitForModuleCache()
  admin = await apiAs('admin')
  const setup = await (await admin.get('/api/cctv/setup')).json()
  const site = setup.sites.find((s) => s.entity_id === company.id) || setup.sites[0]
  op = await person('Operator', site.id)
  sup = await person('Supervisor', site.id)
  const s = await admin.post('/api/cctv/setup/sources', { data: { entity_id: company.id, name: `${TAG} Detector` } })
  expect(s.status(), await s.text()).toBe(201)
  src = await s.json()
  const z = await (await admin.post('/api/cctv/setup/zones', { data: { location_id: site.id, code: `V${Date.now() % 1e6}`, name: `${TAG} Vault`, kind: 'vault', purpose: 'Watch cash handling in the vault' } })).json()
  const cam = await admin.post('/api/cctv/setup/cameras', { data: { source_id: src.id, source_ref: `${TAG}-cam`, zone_id: z.id, name: `${TAG} Vault Cam` } })
  expect(cam.status(), await cam.text()).toBe(201)
  const rule = await admin.post('/api/cctv/setup/rules', { data: { zone_id: z.id, event_type: 'cash_unattended', label: LABEL, severity: 'high', min_confidence: 0.6, when: 'always', dedupe_minutes: 10 } })
  expect(rule.status(), await rule.text()).toBe(201)
  for (const [who, level] of [[op, 'operator'], [sup, 'supervisor']]) {
    const g = await admin.post('/api/cctv/setup/staff', { data: { employee_id: who.id, location_id: site.id, level } })
    expect(g.status(), await g.text()).toBe(201)
  }
})

test.afterAll(async () => {
  if (company) await root.put(`/api/system/companies/${company.id}`, { data: { modules_off: offBefore } })
  for (const p of [op, sup]) if (p) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
  await admin?.dispose()
  await root?.dispose()
  rootOff()
})

test('HR sees the setup and adds a zone with its purpose', async ({ page, loginAs }) => {
  await loginAs('admin', '/cctv/setup')
  await expect(page.getByTestId('cctv-zones')).toContainText(`${TAG} Vault`)
  await page.getByTestId('cctv-add').click()
  await page.getByTestId('cctv-zones-form-save').click()
  await expect(page.locator('#cctv-zones-form-purpose-error')).toBeVisible()          // required fields named
  await page.getByTestId('cctv-zones-form-location_id').selectOption({ index: 1 })
  await page.getByTestId('cctv-zones-form-code').fill(`C${Date.now() % 1e6}`)
  await page.getByTestId('cctv-zones-form-name').fill(`${TAG} Counter`)
  await page.getByTestId('cctv-zones-form-purpose').fill('Watch the cash counter')
  await page.getByTestId('cctv-zones-form-save').click()
  await expect(page.getByTestId('cctv-zones')).toContainText(`${TAG} Counter`)
  await page.getByTestId('cctv-setup-tab-staff').click()
  await expect(page.getByTestId('cctv-staff')).toContainText(`${TAG} Supervisor`)
})

test('a simulated event becomes an alert; the operator acknowledges it on a phone and marks a false alarm', async ({ browser }) => {
  const r = await fetch(`${FACE_STUB_URL}/stub/cctv/emit`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source_id: src.id, secret: src.secret, camera: `${TAG}-cam` }) })
  const sent = await r.json()
  expect(sent.status, JSON.stringify(sent)).toBe(202)
  expect(sent.answer.outcome).toBe('alerted')
  alertId = sent.answer.alert_id
  const { ctx, page } = await signedIn(browser, op, '/cctv', { phone: true })
  await expect(page.getByRole('heading', { name: cctv.en['cctv.title'] })).toBeVisible()
  await page.getByTestId(`cctv-row-${alertId}`).click()
  await expect(page.getByTestId('cctv-alert')).toContainText(LABEL)
  await expect(page.getByTestId('cctv-pic')).toBeVisible()                            // the watermarked picture
  await page.getByTestId('cctv-do-acknowledge').click()
  await expect(page.getByTestId('cctv-alert-status')).toHaveText(cctv.en['cctv.status.acknowledged'])
  await page.getByTestId('cctv-do-false-positive').click()
  await page.getByTestId('cctv-act-save').click()
  await expect(page.locator('#cctv-note-error')).toHaveText(cctv.en['cctv.note_req'])
  await page.getByTestId('cctv-note').fill('Staff member counting the float, all fine')
  await page.getByTestId('cctv-act-save').click()
  await expect(page.getByTestId('cctv-alert-status')).toHaveText(cctv.en['cctv.status.false_positive'])
  await expect(page.getByTestId('cctv-do-reopen')).toHaveCount(0)                    // operators don't reopen
  await expect(page.getByTestId('cctv-history')).toContainText('Staff member counting the float')
  await ctx.close()
})

test('the supervisor puts it on legal hold and exports the evidence', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser, sup, `/cctv/alerts/${alertId}`)
  await page.getByTestId('cctv-do-hold').click()
  await page.getByTestId('cctv-note').fill('Kept for the quarterly audit')
  await page.getByTestId('cctv-act-save').click()
  await expect(page.getByTestId('cctv-alert-hold')).toBeVisible()
  await page.getByTestId('cctv-do-export').click()
  await page.getByTestId('cctv-note').fill('Audit committee request')
  const [dl] = await Promise.all([page.waitForEvent('download'), page.getByTestId('cctv-act-save').click()])
  expect(dl.suggestedFilename()).toBe(`cctv-alert-${alertId}.zip`)
  await expect(page.getByTestId('cctv-history')).toContainText(cctv.en['cctv.a.export'])
  await page.goto('/cctv?tab=dashboard')
  await expect(page.getByTestId('cctv-dash-total')).not.toContainText('-')
  await ctx.close()
})

test('the operator page in Arabic reads right to left', async ({ browser }) => {
  await admin.put(`/api/employees/${op.id}`, { data: { language: 'ar' } })
  const { ctx, page } = await signedIn(browser, op, '/cctv', { phone: true })
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.getByRole('heading', { name: cctv.ar['cctv.title'] })).toBeVisible()
  await page.getByTestId('cctv-filter-status').selectOption('')
  await expect(page.getByTestId(`cctv-row-${alertId}`)).toContainText(cctv.ar['cctv.status.false_positive'])
  await expect(page.locator('body')).not.toContainText(/cctv\.[a-z_.-]+/)
  await ctx.close()
})
