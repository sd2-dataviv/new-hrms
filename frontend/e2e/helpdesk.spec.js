// Phase 14 B: the helpdesk. HR publishes an article about downloading a payslip; an employee on a
// phone starts a Payroll ticket, sees the article suggested while typing, says it did not answer it,
// attaches a photo and raises the ticket. HR writes an internal note and a reply and marks it solved;
// the employee sees the reply (not the note) and rates it 5. A grievance raised anonymously reaches
// only the committee: the committee member (a manager) sees it in the queue, HR gets a 404.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
// a tiny JPEG: the server only checks the first bytes
const JPEG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(256)])
const NOTE = `Internal: the PDF service was down ${TAG}`
const REPLY = `Please try again now, it works ${TAG}`
let admin, worker, boss, payroll, grievance, articleId, ticketId, grievanceId

test.describe.configure({ mode: 'serial' })

async function person(role, extra = {}) {
  const email = `hd.${role}.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Hd ${role} ${TAG}`, email, password: 'Welcome@123', role,
    designation: 'Fitter', monthly_salary: 30000, ...extra } })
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

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
  const cats = await (await admin.get('/api/help/categories')).json()
  payroll = cats.find((c) => c.name === 'Payroll')
  grievance = cats.find((c) => c.confidential)
  expect(payroll && grievance, 'the default help categories').toBeTruthy()
  const r = await admin.post('/api/help/articles', { data: {
    title: `How to download a payslip ${TAG}`, category_id: payroll.id, status: 'published',
    body: `Payslips are in Payroll.\n- Open Payroll\n- Choose the month\n- Tap Download payslip (${TAG})`,
  } })
  expect(r.status(), await r.text()).toBe(201)
  articleId = (await r.json()).id
})

test.afterAll(async () => {
  if (grievanceId && worker) {
    const me = await apiAs(worker.creds)
    await me.post(`/api/help/tickets/${grievanceId}/status`, { data: { status: 'withdrawn' } })
    await me.dispose()
  }
  if (boss) await admin.delete(`/api/help/committee/${boss.id}`)
  if (articleId) await admin.delete(`/api/help/articles/${articleId}`)
  for (const p of [worker, boss]) if (p) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('the employee sees the article while typing, still raises a ticket with a photo, on a phone', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  await signIn(page, worker.creds, '/help')
  await expect(page.getByTestId('help-page')).toBeVisible()
  await page.locator('#hp-search').fill(`payslip ${TAG}`)
  await expect(page.getByTestId(`help-article-${articleId}`)).toBeVisible()

  await page.getByTestId('help-raise').click()
  await page.getByTestId(`help-cat-${payroll.id}`).click()
  await expect(page.locator('#hp-subject')).toBeFocused()
  await page.getByTestId('help-next').click()                                // nothing typed: inline errors
  await expect(page.locator('#hp-subject')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#hp-subject')).toBeFocused()
  await page.locator('#hp-subject').fill(`Payslip download ${TAG}`)
  await page.locator('#hp-description').fill('The download button does nothing on my phone')
  // the matching article at once (the AI answer may be slow: not waited for)
  await expect(page.getByTestId('help-suggestions')).toContainText(`How to download a payslip ${TAG}`, { timeout: 15_000 })
  await page.getByTestId('help-not-answered').click()

  await page.locator('#hp-priority').selectOption('normal')
  await expect(page.locator('#hp-anonymous')).toHaveCount(0)                  // only a grievance can be anonymous
  // a wrong file is refused on the phone, before any upload
  await page.getByTestId('hp-files').setInputFiles({ name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('hello') })
  await expect(page.getByTestId('hp-files-error')).toContainText(/photo|PDF/)
  await page.getByTestId('hp-files').setInputFiles({ name: 'screen.jpg', mimeType: 'image/jpeg', buffer: JPEG })
  await expect(page.getByTestId('hp-files-list')).toContainText('screen.jpg')
  await page.getByTestId('help-submit').click()

  await expect(page.getByTestId('ticket-page')).toBeVisible()
  await expect(page.getByTestId('ticket-status')).toContainText('Open')
  await expect(page.getByTestId('ticket-thread')).toContainText('screen.jpg')
  ticketId = Number(page.url().match(/tickets\/(\d+)/)[1])
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)

  await page.goto('/help')
  await expect(page.getByTestId(`help-ticket-${ticketId}`)).toBeVisible()
  await ctx.close()
})

test('HR writes an internal note and a reply, and marks it solved', async ({ page, loginAs }) => {
  await loginAs('admin', `/help/tickets/${ticketId}`)
  await expect(page.getByTestId('ticket-page')).toBeVisible()
  await expect(page.getByTestId('ticket-person')).toContainText(worker.name)
  await page.getByTestId('tk-internal').check()
  await page.locator('#tk-reply').fill(NOTE)
  await page.getByTestId('tk-send').click()
  await expect(page.locator('[data-testid^="msg-note-"]').filter({ hasText: NOTE })).toBeVisible()
  await expect(page.locator('[data-testid^="msg-note-"]').filter({ hasText: NOTE })).toContainText("the person doesn't see this")

  await page.getByTestId('tk-internal').uncheck()
  await page.locator('#tk-reply').fill(REPLY)
  await page.getByTestId('tk-send').click()
  await expect(page.getByTestId('ticket-thread')).toContainText(REPLY)
  await expect(page.locator('#tk-reply')).toHaveValue('')

  await page.getByTestId('tk-solve').click()
  await expect(page.getByTestId('ticket-status')).toContainText('Solved')
  await expect(page.getByTestId('ticket-closes-on')).toBeVisible()
})

test('the employee sees the reply but not the note, and rates it 5', async ({ page }) => {
  await signIn(page, worker.creds, `/help/tickets/${ticketId}`)
  await expect(page.getByTestId('ticket-status')).toContainText('Solved')
  await expect(page.getByTestId('ticket-thread')).toContainText(REPLY)
  await expect(page.getByTestId('ticket-thread')).not.toContainText(NOTE)
  await expect(page.locator('[data-testid^="msg-note-"]')).toHaveCount(0)
  await expect(page.getByTestId('tk-internal')).toHaveCount(0)

  await page.getByTestId('tk-rate-save').click()                             // no rating chosen: an inline error
  await expect(page.getByText('Choose 1 to 5')).toBeVisible()
  await page.getByTestId('tk-rate-5').click()
  await page.locator('#tk-rate-comment').fill('Quick, thanks')
  await page.getByTestId('tk-rate-save').click()
  await expect(page.getByTestId('ticket-status')).toContainText('Closed')
  await expect(page.getByTestId('ticket-rating')).toContainText('5 of 5')
})

test('a grievance raised anonymously reaches only the committee, not HR', async ({ page }) => {
  const add = await admin.post('/api/help/committee', { data: { member_id: boss.id } })
  expect(add.status(), await add.text()).toBe(201)

  const me = await apiAs(worker.creds)
  const r = await me.post('/api/help/tickets', { multipart: {
    category_id: String(grievance.id), subject: `Night shift ${TAG}`, description: 'Unfair treatment on the night shift',
    priority: 'normal', anonymous: 'true',
  } })
  expect(r.status(), await r.text()).toBe(201)
  grievanceId = (await r.json()).id
  await me.dispose()

  await signIn(page, boss.creds, '/helpdesk')
  await expect(page.getByTestId('helpdesk-page')).toBeVisible()
  const row = page.getByTestId(`hd-row-${grievanceId}`)
  await expect(row).toBeVisible()
  await expect(row).toContainText('Anonymous')
  await row.getByRole('link').click()
  await expect(page.getByTestId('ticket-page')).toBeVisible()
  await expect(page.getByTestId('ticket-person')).toContainText('Anonymous')
  await expect(page.getByTestId('ticket-person')).not.toContainText(worker.name)

  // HR is not on the committee: the ticket does not exist for them
  expect((await admin.get(`/api/help/tickets/${grievanceId}`)).status()).toBe(404)
  const queue = await (await admin.get('/api/help/tickets', { params: { scope: 'queue' } })).json()
  expect(queue.some((t) => t.id === grievanceId)).toBe(false)
})
