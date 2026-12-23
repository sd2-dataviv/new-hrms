// 60: who sees AI Insights (A), and each company's AI in System Console → Companies → Edit (B): two switches, an own
// AI server (address, key, model), one Save that also sends PUT .../ai with only what changed, and Check.
// The console's API is scripted; AI Insights runs on the stack with its API answering 403.
import AxeBuilder from '@axe-core/playwright'
import { test, expect } from './fixtures.js'

const NO_LIMITS = { employees: { used: 5, limit: null, state: 'none' }, sites: { used: 1, limit: null, state: 'none' }, hr: { used: 1, limit: null, state: 'none' } }
const CENTRAL = { changes: true, pay: true, server: null }
const OWN = { changes: true, pay: false, server: { url: 'https://ai.dataviv.test', model: 'qwen3:14b', api_key_set: true, api_key_hint: '…abcd' } }

const company = (ai = CENTRAL) => ({
  id: 1, name: 'Dataviv', legal_name: 'Dataviv Pvt Ltd', country: 'IN', country_name: 'India', currency: 'INR', address: '',
  weekend_days: [6], registration: {}, is_active: true, is_default: true, factories: 2, admins: 1, kind: 'it', modules_off: [],
  setup_done: '2026-12-20T10:00:00Z', profile_preset: 'it', pay_mode: 'fixed', go_live: null, needs_check_pay: 'paid', limits: NO_LIMITS, ai,
})

async function mockConsole(page, ai = CENTRAL) {
  const s = { puts: [], aiFail: null, test: { ok: true, model: 'qwen3:14b', auto: true, own: false }, companies: [company(ai)] }
  await page.addInitScript(() => {
    sessionStorage.setItem('sys_token', 'e2e.mock.token')
    sessionStorage.setItem('sys_token_exp', String(Date.now() + 14 * 60_000))
  })
  await page.route('**/api/system/**', async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.replace(/^.*\/api\/system/, '')
    if (req.method() === 'PUT') {
      s.puts.push({ path, body: req.postDataJSON() })
      if (path === '/companies/1/ai') return s.aiFail ? route.fulfill(s.aiFail) : route.fulfill({ json: s.companies[0] })
      if (path === '/companies/1') return route.fulfill({ json: s.companies[0] })
      return route.fulfill({ status: 404, json: { detail: `not scripted: PUT ${path}` } })
    }
    if (req.method() === 'POST' && path === '/companies/1/ai/test') return route.fulfill({ json: s.test })
    if (req.method() !== 'GET') return route.fulfill({ status: 404, json: { detail: 'not scripted' } })
    if (path === '/me') return route.fulfill({ json: { name: 'E2E Root', email: 'root@example.com', app: false, email_ready: true, public_url_set: true } })
    if (path === '/companies') return route.fulfill({ json: s.companies })
    if (path === '/countries') return route.fulfill({ json: [{ code: 'IN', name: 'India', currency: 'INR', weekend: [6] }] })
    if (path === '/profile-catalog') return route.fulfill({ json: { presets: [{ key: 'it', label: 'IT or Startup', description: '', profile: {} }], questions: [], modules: [], states: [], languages: [] } })
    if (path === '/company-kinds') return route.fulfill({ json: { kinds: [], modules: [], presets: {}, pay_mode: {} } })
    if (path === '/overview') return route.fulfill({ json: { time: '2026-12-23T10:00:00Z', status: 'good', health: null, counts: {}, companies: [], issues: [] } })
    if (['/factories', '/admins', '/roots', '/audit'].includes(path)) return route.fulfill({ json: [] })
    return route.fulfill({ status: 404, json: { detail: `not scripted: GET ${path}` } })
  })
  return s
}

async function openEdit(page) {
  await page.goto('/system?tab=companies')
  await page.getByRole('button', { name: 'Edit Dataviv', exact: true }).click()
  await expect(page.getByTestId('sys-co-dialog')).toBeVisible()
  return page.getByTestId('sys-co-ai')
}

test('Edit Company: the AI Assistant section shows the switches and the central server; axe has nothing serious', async ({ page }) => {
  await mockConsole(page)
  const box = await openEdit(page)
  await expect(box).toContainText('AI Assistant')
  await expect(page.getByTestId('sys-co-ai-changes')).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByTestId('sys-co-ai-pay')).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByRole('switch', { name: 'Allow Changes' })).toBeVisible()
  await expect(page.getByRole('switch', { name: 'Pay Questions' })).toBeVisible()
  await expect(page.getByTestId('sys-co-ai-source')).toHaveText('Central Server')
  await expect(page.getByTestId('sys-co-ai-url')).toHaveValue('')
  await expect(box).toContainText('Leave the address blank to use the AI server in Settings.')
  await expect(page.getByTestId('sys-co-ai-key')).toHaveCount(0)       // key and model come with an address
  const r = await new AxeBuilder({ page }).include('[data-testid="sys-co-dialog"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  expect(r.violations.filter((v) => ['serious', 'critical'].includes(v.impact)).map((v) => v.id)).toEqual([])
})

test('Save with nothing changed sends no AI call; a switch and an own server send only what changed', async ({ page }) => {
  const s = await mockConsole(page)
  await openEdit(page)
  await page.getByTestId('sys-co-save').click()
  await expect(page.getByTestId('sys-co-dialog')).toHaveCount(0)
  expect(s.puts.map((p) => p.path)).toEqual(['/companies/1'])

  await openEdit(page)
  await page.getByTestId('sys-co-ai-changes').click()
  await expect(page.getByTestId('sys-co-ai-changes')).toHaveAttribute('aria-checked', 'false')
  await page.getByTestId('sys-co-ai-url').fill('https://ai.example.test/')
  await page.getByTestId('sys-co-ai-key').fill('sk-test-key-1234')
  await page.getByTestId('sys-co-ai-model').fill('qwen3:14b')
  await expect(page.getByTestId('sys-co-ai-check-saved')).toBeVisible()
  await page.getByTestId('sys-co-save').click()
  await expect(page.getByTestId('sys-co-dialog')).toHaveCount(0)
  expect(s.puts.at(-1)).toEqual({ path: '/companies/1/ai', body: { changes: false, url: 'https://ai.example.test', api_key: 'sk-test-key-1234', model: 'qwen3:14b' } })
})

test('an own server: the key hint, Remove the Saved Key sends "", and Use the Central Server sends url ""', async ({ page }) => {
  const s = await mockConsole(page, OWN)
  await openEdit(page)
  await expect(page.getByTestId('sys-co-ai-source')).toHaveText('Own Server')
  await expect(page.getByTestId('sys-co-ai-pay')).toHaveAttribute('aria-checked', 'false')
  await expect(page.getByTestId('sys-co-ai-url')).toHaveValue('https://ai.dataviv.test')
  await expect(page.getByTestId('sys-co-ai-model')).toHaveValue('qwen3:14b')
  await expect(page.getByTestId('sys-co-ai-key-state')).toHaveText('Saved (…abcd)')
  await page.getByTestId('sys-co-ai-key-clear').click()
  await expect(page.getByTestId('sys-co-ai-key-state')).toHaveText('Removed when you save')
  await page.getByTestId('sys-co-save').click()
  await expect(page.getByTestId('sys-co-dialog')).toHaveCount(0)
  expect(s.puts.at(-1)).toEqual({ path: '/companies/1/ai', body: { api_key: '' } })

  await openEdit(page)
  await page.getByTestId('sys-co-ai-central').click()
  await expect(page.getByTestId('sys-co-ai-going-central')).toBeVisible()
  await expect(page.getByTestId('sys-co-ai-key')).toHaveCount(0)
  await page.getByTestId('sys-co-save').click()
  await expect(page.getByTestId('sys-co-dialog')).toHaveCount(0)
  expect(s.puts.at(-1)).toEqual({ path: '/companies/1/ai', body: { url: '' } })
})

test('a wrong address is caught before sending; a model the server lacks lands under Model', async ({ page }) => {
  const s = await mockConsole(page)
  await openEdit(page)
  await page.getByTestId('sys-co-ai-url').fill('ai.example.test')
  await page.getByTestId('sys-co-save').click()
  await expect(page.locator('#co-ai-url-error')).toHaveText('The address must start with http:// or https://')
  await expect(page.getByTestId('sys-co-ai-url')).toBeFocused()
  expect(s.puts).toEqual([])

  s.aiFail = { status: 400, json: { detail: 'llama9 is not a model on that server that can chat with tools' } }
  await page.getByTestId('sys-co-ai-url').fill('https://ai.example.test')
  await page.getByTestId('sys-co-ai-model').fill('llama9')
  await page.getByTestId('sys-co-save').click()
  await expect(page.locator('#co-ai-model-error')).toHaveText('llama9 is not a model on that server that can chat with tools')
  await expect(page.getByTestId('sys-co-error')).toContainText('The other details are saved, but not the AI Assistant settings.')
  await expect(page.getByTestId('sys-co-dialog')).toBeVisible()
  await expect(page.getByTestId('sys-co-ai-model')).toBeFocused()
})

test('Check says which model answers and on which server, or why not', async ({ page }) => {
  const s = await mockConsole(page)
  await openEdit(page)
  await page.getByTestId('sys-co-ai-check').click()
  await expect(page.getByTestId('sys-co-ai-test')).toHaveText('Answers with qwen3:14b (Auto), on the central AI server in Settings.')
  s.test = { ok: false, error: 'Cannot reach the AI server', own: true }
  await page.getByTestId('sys-co-ai-check').click()
  await expect(page.getByTestId('sys-co-ai-test')).toHaveText("Cannot reach the AI server (the company's own AI server)")
  await expect(page.getByTestId('sys-co-ai-test')).toHaveClass(/text-red-700/)
})

test('the AI section fits a phone without sideways scroll @mobile', async ({ page }) => {
  await mockConsole(page, OWN)
  await openEdit(page)
  await page.getByTestId('sys-co-ai').scrollIntoViewIfNeeded()
  const dlg = page.getByTestId('sys-co-dialog')
  expect(await dlg.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  const h = await page.getByTestId('sys-co-ai-check').evaluate((el) => el.getBoundingClientRect().height)
  expect(h).toBeGreaterThanOrEqual(44)
})

test('AI Insights without the permission: a calm No Access state with the server\'s words, no retry', async ({ page, loginAs }) => {
  const words = 'Only HR with AI Insights access can see this. Ask your HR Head.'
  await page.route('**/api/ai/insights**', (route) => route.fulfill({ status: 403, json: { detail: words } }))
  await loginAs('admin', '/ai-insights')
  const denied = page.getByTestId('ai-insights-denied')
  await expect(denied).toContainText('No Access to AI Insights')
  await expect(denied).toContainText(words)
  await expect(denied.getByRole('button')).toHaveCount(0)
})
