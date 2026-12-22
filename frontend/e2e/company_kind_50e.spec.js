// 50 E: a company's kind takes features off the menu, Ctrl K and the pages; root's token is made in the backend container
import { execFileSync } from 'node:child_process'
import { request } from '@playwright/test'
import { test, expect, API_URL, apiAs, openMenu } from './fixtures.js'

const ROOT_EMAIL = 'e2e-root@company.com'
const BOX = process.env.E2E_BACKEND_CONTAINER || (process.env.E2E_DB_CONTAINER || '').replace(/-db-/, '-backend-')

test.skip(!BOX && !process.env.E2E_ROOT_TOKEN, 'needs E2E_DB_CONTAINER, E2E_BACKEND_CONTAINER or E2E_ROOT_TOKEN to act as the system root')
test.skip(BOX === 'hrms-e2e-backend-1', 'never makes a root on the client\'s live stack (5185)')

// A root token, made as a sign-in makes it (the test root is made once, active, with an unknown password)
function rootToken() {
  if (process.env.E2E_ROOT_TOKEN) return process.env.E2E_ROOT_TOKEN
  const py = [
    'import sys, secrets',
    'from app.core.database import SessionLocal',
    'from app.core.security import hash_password',
    'from app.models.system_user import SystemUser',
    'from app.services import system_root',
    'db = SessionLocal()',
    'u = db.query(SystemUser).filter_by(email=sys.argv[1]).first()',
    'if u is None:',
    "    u = SystemUser(name='E2E Root', email=sys.argv[1], hashed_password=hash_password(secrets.token_urlsafe(24)), is_active=True)",
    '    db.add(u)',
    'u.is_active, u.password_pending_at = True, None',
    'db.commit()',
    "print(system_root.access_token(u)['access_token'])",
  ].join('\n')
  const out = execFileSync('docker', ['exec', '-w', '/app', BOX, 'python', '-c', py, ROOT_EMAIL],
    { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
  const token = out.trim().split('\n').pop().trim()
  if (token.split('.').length !== 3) throw new Error(`no root token from ${BOX}: ${out}`)
  return token
}

// The test root is switched off again when the file ends
function rootOff() {
  if (process.env.E2E_ROOT_TOKEN || !BOX) return
  const py = ['import sys', 'from app.core.database import SessionLocal', 'from app.models.system_user import SystemUser',
    'db = SessionLocal()', 'db.query(SystemUser).filter_by(email=sys.argv[1]).update({"is_active": False})', 'db.commit()'].join('\n')
  execFileSync('docker', ['exec', '-w', '/app', BOX, 'python', '-c', py, ROOT_EMAIL], { stdio: 'ignore' })
}

let token
let root
let kinds
let saved = []      // every active company as it was: {id, name, kind, modules_off}

async function setAll(kind, modulesOff) {
  for (const c of saved) {
    const r = await root.put(`/api/system/companies/${c.id}`, { data: { kind, modules_off: modulesOff } })
    expect(r.ok(), `${c.name} to ${kind}: ${r.status()} ${await r.text()}`).toBeTruthy()
  }
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  token = rootToken()
  root = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${token}` } })
  const k = await root.get('/api/system/company-kinds')
  expect(k.ok(), `company-kinds: ${k.status()} ${await k.text()}`).toBeTruthy()
  kinds = await k.json()
  const list = await root.get('/api/system/companies')
  expect(list.ok(), `companies: ${list.status()}`).toBeTruthy()
  saved = (await list.json()).filter((c) => c.is_active)
    .map((c) => ({ id: c.id, name: c.name, kind: c.kind || 'all', modules_off: c.modules_off || [] }))
  expect(saved.length).toBeGreaterThan(0)
})

test.afterAll(async () => {
  if (!root) return
  for (const c of saved) {
    const r = await root.put(`/api/system/companies/${c.id}`, { data: { kind: c.kind, modules_off: c.modules_off } })
    if (!r.ok()) console.error(`could not put ${c.name} back: ${r.status()} ${await r.text()}`)
  }
  await root.dispose()
  rootOff()
})

test('root: the kinds and presets come from the server; an unknown feature is refused on its field; HR may not set the kind', async () => {
  expect(kinds.kinds.map((k) => k.key)).toEqual(['factory', 'office', 'it', 'firm', 'retail', 'construction', 'all'])
  expect(kinds.kinds.find((k) => k.key === 'it').label).toBe('IT & Software')
  expect(kinds.presets.it).toEqual(expect.arrayContaining(['factory', 'cameras', 'contract', 'manpower', 'gate', 'field']))
  expect(kinds.presets.all).toEqual([])
  expect(kinds.pay_mode).toMatchObject({ factory: 'attendance', office: 'fixed', it: 'fixed' })

  const bad = await root.put(`/api/system/companies/${saved[0].id}`, { data: { kind: 'it', modules_off: ['factory', 'nope'] } })
  expect(bad.status()).toBe(422)
  expect(((await bad.json()).errors || []).map((e) => e.field)).toContain('modules_off')

  const admin = await apiAs('admin')
  const hr = await admin.put(`/api/org/entities/${saved[0].id}`, { data: { kind: 'factory' } })
  expect(hr.status()).toBe(403)
  const ent = (await (await admin.get('/api/org/entities')).json()).find((e) => e.id === saved[0].id)
  expect(ent.kind).toBe(saved[0].kind)
  await admin.dispose()
})

test('IT & Software: Factory Dashboard and Contract Labour leave the menu and Ctrl K; /factory says Not Switched On', async ({ page, loginAs }) => {
  await setAll('it', kinds.presets.it)

  const carol = await apiAs('carol')
  const plan = await (await carol.get('/api/plan')).json()
  expect(plan.company_off).toEqual(expect.arrayContaining(['factory', 'contract']))
  await expect.poll(async () => (await carol.get('/api/factory/dashboard')).status(), { timeout: 15_000 }).toBe(403)
  expect((await (await carol.get('/api/factory/dashboard')).json()).code).toBe('module_off_company')
  await carol.dispose()

  await loginAs('carol', '/dashboard')
  const menu = await openMenu(page, { space: 'manage' })
  await expect(menu.locator('a[href="/timesheets"]')).toHaveCount(1)          // IT keeps project timesheets
  for (const gone of ['/factory', '/shop-floor', '/field/team']) await expect(menu.locator(`a[href="${gone}"]`), gone).toHaveCount(0)
  await page.keyboard.press('Control+k')
  const box = page.getByTestId('command-palette')
  await box.getByRole('combobox').fill('Factory')
  await expect(box.getByTestId('cp-item').filter({ hasText: 'Factory Dashboard' })).toHaveCount(0)
  await page.keyboard.press('Escape')

  await page.goto('/factory')
  const off = page.getByTestId('module-off')
  await expect(off).toHaveAttribute('data-module', 'factory')
  await expect(off).toContainText('Not Switched On')
  await expect(off).toContainText('Factory Dashboard is not switched on for your company. The system admin can switch it on.')
  await off.getByTestId('module-off-back').click()
  await expect(page).toHaveURL(/\/dashboard$/)

  await loginAs('admin', '/dashboard')
  const hrMenu = await openMenu(page, { space: 'manage' })
  for (const gone of ['/contract-labour', '/agencies', '/factory', '/face-attendance', '/manpower']) {
    await expect(hrMenu.locator(`a[href="${gone}"]`), gone).toHaveCount(0)
  }
  await page.keyboard.press('Control+k')
  await box.getByRole('combobox').fill('Contract')
  await expect(box.getByTestId('cp-item').filter({ hasText: 'Contract Labour' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.goto('/contract-labour')
  await expect(page.getByTestId('module-off')).toHaveAttribute('data-module', 'contract')

  await page.goto('/organisation')
  const line = page.getByTestId(`entity-kind-${saved[0].id}`)
  await expect(line).toContainText('Kind Of Company: IT & Software · set by the system admin')
  await expect(page.getByTestId(`entity-off-${saved[0].id}`)).toContainText('Factory Floor')
  await expect(page.getByTestId(`entity-off-${saved[0].id}`)).toContainText('Contract Labour')
})

test('System Console: kind cards and feature switches from the preset, "Changed" where root differs; a new site starts as an Office', async ({ page }) => {
  await page.addInitScript((t) => {
    sessionStorage.setItem('sys_token', t)
    sessionStorage.setItem('sys_token_exp', String(Date.now() + 14 * 60_000))
  }, token)
  const co = saved[0]
  await page.goto('/system?tab=companies')
  await expect(page.getByTestId(`sys-co-kind-chip-${co.id}`)).toContainText('IT & Software')
  await page.getByRole('button', { name: `Edit ${co.name}`, exact: true }).click()
  const dlg = page.getByRole('dialog', { name: 'Edit Company' })
  await expect(dlg.getByRole('radio', { name: /IT & Software/ })).toBeChecked()
  await expect(dlg.getByTestId('sys-co-mod-factory')).toHaveAttribute('aria-checked', 'false')
  await expect(dlg.getByTestId('sys-co-mod-hiring')).toHaveAttribute('aria-checked', 'true')
  await expect(dlg.getByTestId('sys-co-features')).toContainText('Factory Dashboard')      // page names from the menu
  await expect(dlg.getByTestId('sys-co-features')).toContainText('Shop Floor')

  const gate = dlg.getByTestId('sys-co-mod-gate')
  await gate.click()
  await expect(gate).toHaveAttribute('aria-checked', 'true')
  await expect(dlg.getByTestId('sys-co-mod-changed-gate')).toBeVisible()
  await dlg.getByTestId('sys-co-features-reset').click()
  await expect(gate).toHaveAttribute('aria-checked', 'false')
  await expect(dlg.getByTestId('sys-co-mod-changed-gate')).toHaveCount(0)

  await dlg.getByRole('radio', { name: /IT & Software/ }).focus()             // one radio group: arrows move the choice
  await page.keyboard.press('ArrowRight')
  await expect(dlg.getByRole('radio', { name: /Firm/ })).toBeChecked()
  await expect(dlg.getByTestId('sys-co-mod-shifts')).toHaveAttribute('aria-checked', 'false')
  await page.keyboard.press('ArrowLeft')
  await expect(dlg.getByRole('radio', { name: /IT & Software/ })).toBeChecked()
  await dlg.getByTestId('sys-co-mod-learning').click()                         // root's own change, saved
  const put = page.waitForResponse((r) => r.url().endsWith(`/api/system/companies/${co.id}`) && r.request().method() === 'PUT')
  await dlg.getByTestId('sys-co-save').click()
  const sent = (await put).request().postDataJSON()
  expect(sent.kind).toBe('it')
  expect(sent.modules_off).toEqual(expect.arrayContaining([...kinds.presets.it, 'learning']))
  await expect(dlg).toBeHidden()
  await expect(page.getByTestId(`sys-co-kind-chip-${co.id}`)).toContainText(`${kinds.presets.it.length + 1} off`)

  await page.getByTestId('sys-tab-factories').click()
  await page.getByTestId('sys-add-factory').click()
  const site = page.getByRole('dialog', { name: 'Add Site' })
  await site.getByTestId('sys-fa-company').selectOption(String(co.id))
  await expect(site.getByTestId('sys-fa-kind-office')).toBeChecked()
  await expect(site.getByTestId('sys-fa-kind-from-company')).toBeVisible()
  page.once('dialog', (d) => d.accept())                                        // "Close without saving?"
  await site.getByRole('button', { name: 'Cancel' }).click()
  await expect(site).toBeHidden()
})

test('All Features again: the pages come back in the menu, Ctrl K and at their address', async ({ page, loginAs }) => {
  await setAll('all', [])
  const carol = await apiAs('carol')
  expect((await (await carol.get('/api/plan')).json()).company_off).toEqual([])
  await expect.poll(async () => (await carol.get('/api/factory/dashboard')).status(), { timeout: 15_000 }).not.toBe(403)
  await carol.dispose()

  await loginAs('carol', '/dashboard')
  const menu = await openMenu(page, { space: 'manage' })
  await expect(menu.locator('a[href="/factory"]')).toHaveCount(1)
  await expect(menu.locator('a[href="/shop-floor"]')).toHaveCount(1)
  await page.keyboard.press('Control+k')
  const box = page.getByTestId('command-palette')
  await box.getByRole('combobox').fill('Factory')
  await expect(box.getByTestId('cp-item').filter({ hasText: 'Factory Dashboard' })).toHaveAttribute('data-to', '/factory')
  await page.keyboard.press('Escape')
  await page.goto('/factory')
  await expect(page).toHaveURL(/\/factory$/)
  await expect(page.getByTestId('module-off')).toHaveCount(0)

  await loginAs('admin', '/dashboard')
  const hrMenu = await openMenu(page, { space: 'manage' })
  await expect(hrMenu.locator('a[href="/contract-labour"]')).toHaveCount(1)
  await page.goto('/organisation')
  await expect(page.getByTestId(`entity-kind-${saved[0].id}`)).toContainText('Kind Of Company: All Features')
  await expect(page.getByTestId(`entity-off-${saved[0].id}`)).toHaveCount(0)
})
