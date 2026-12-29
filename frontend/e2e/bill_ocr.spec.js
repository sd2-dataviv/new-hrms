// 34 A: a worker scans a bill on a phone; the line shows "Reading the bill…", the local vision model fills
// the amount and the shop, flagged "check it"; then the claim is cancelled. Skips if the model is unreachable.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
let admin, worker, claimId

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const email = `e2e34.bill.${Date.now() % 1e8}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `${TAG} Biller`, email, password: 'Welcome@123', role: 'employee',
    designation: 'Driver', monthly_salary: 25000 } })
  expect(r.status(), await r.text()).toBe(201)
  worker = { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
})

test.afterAll(async () => {
  if (claimId) {
    const me = await apiAs(worker.creds)
    await me.post(`/api/expenses/claims/${claimId}/cancel`)
    await me.dispose()
  }
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  await admin.dispose()
})

// a plain printed bill, drawn on a canvas in the browser
async function billJpeg(page, day) {
  const url = await page.evaluate((day) => {
    const c = document.createElement('canvas')
    c.width = 700; c.height = 900
    const g = c.getContext('2d')
    g.fillStyle = '#fff'; g.fillRect(0, 0, 700, 900)
    g.fillStyle = '#000'; g.font = '26px Arial'
    const lines = ['SHREE GANESH FUEL STATION', 'MG Road, Pune 411001', 'GSTIN: 27AABCS1234F1Z5', '',
      `Bill No: 4471        Date: ${day}`, '', 'Petrol 15.20 L x 104.50', 'Amount        1588.40', '',
      'TOTAL  Rs. 1,588.40', '', 'Thank you. Visit again']
    lines.forEach((t, i) => g.fillText(t, 40, 60 + i * 55))
    return c.toDataURL('image/jpeg', 0.9)
  }, day)
  return Buffer.from(url.split(',')[1], 'base64')
}

test('a bill photo is scanned on a phone and the AI fills the line @mobile', async ({ browser }) => {
  test.setTimeout(240_000)
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const s = await apiLogin(worker.creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto('/expenses')
  await expect(page.getByTestId('expenses-page')).toBeVisible()
  const y = new Date(Date.now() - 86400_000)
  const day = `${String(y.getDate()).padStart(2, '0')}/${String(y.getMonth() + 1).padStart(2, '0')}/${y.getFullYear()}`
  const jpeg = await billJpeg(page, day)

  await page.getByTestId('exp-scan-bill-input').setInputFiles({ name: 'fuel_bill.jpg', mimeType: 'image/jpeg', buffer: jpeg })
  await page.waitForURL(/\/expenses\/claims\/\d+/)
  claimId = Number(page.url().match(/claims\/(\d+)/)[1])
  const me = await apiAs(worker.creds)
  const line = (await (await me.get(`/api/expenses/claims/${claimId}`)).json()).lines.at(-1)
  const id = line.id
  await expect(page.getByTestId(`line-${id}`)).toBeVisible()
  await expect(page.getByTestId(`line-ocr-pending-${id}`).or(page.getByTestId(`line-ocr-${id}`))).toBeVisible()

  let ocr = line.ocr
  for (let i = 0; i < 60 && ocr?.status === 'pending'; i++) {
    if (/could not read the bill yet/i.test(ocr.note || '')) break
    await page.waitForTimeout(3000)          // under uvicorn's 5 s keep-alive: at 5 s a reused socket can "hang up"
    ocr = (await (await me.get(`/api/expenses/claims/${claimId}`)).json()).lines.find((l) => l.id === id).ocr
  }
  await me.dispose()
  const down = /could not read the bill|no vision model|not set up|unavailable|not reachable/i
  test.skip(ocr?.status === 'pending' && down.test(ocr.note || ''), `the local vision model is unreachable: ${ocr?.note}`)
  test.skip(ocr?.status === 'failed' && down.test(ocr.note || ''), `the local vision model is unreachable: ${ocr?.note}`)
  expect(ocr?.status, JSON.stringify(ocr)).toBe('read')

  // the page polls every 10 s while a line is pending
  await expect(page.getByTestId(`line-ocr-${id}`)).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId(`line-ocr-check-${id}`)).toContainText('Read from a photo: check it')
  await expect(page.getByTestId(`line-ocr-check-${id}`)).toContainText('amount')
  await expect(page.getByTestId(`line-amount-${id}`)).toContainText('1,588.4')
  await expect(page.getByTestId(`line-${id}`)).toContainText(/ganesh/i)
  await expect(page.getByTestId(`line-${id}`)).toContainText('27AABCS1234F1Z5')
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)

  await page.getByTestId('claim-cancel').click()
  await page.getByTestId('claim-cancel-yes').click()
  await expect(page.getByTestId('claim-status')).toContainText('Cancelled')
  claimId = null
  await ctx.close()
})
