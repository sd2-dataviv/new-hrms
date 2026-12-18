// Roadmap 33: the gate. Alice asks for a gate pass, Carol approves it, HR at the gate desk (Pune Plant) marks
// Out and In; a visitor registered at the desk, allowed by Carol, let in and out; an invited visitor's code;
// a returnable material pass out and back. Earlier runs' open passes are cancelled first.
import { test, expect, apiAs } from './fixtures.js'

let admin, alice, carol, site
const ist = (mins) => {
  const d = new Date(Date.now() + 330 * 60_000 + mins * 60_000)
  return { day: d.toISOString().slice(0, 10), time: d.toISOString().slice(11, 16), hour: d.getUTCHours() }
}
const lateNight = () => ist(0).hour >= 21 || ist(0).hour < 1

async function tidy() {
  const me = await (await alice.get('/api/gate/me')).json()
  for (const p of me.passes.filter((x) => ['pending', 'approved'].includes(x.status))) await alice.post(`/api/gate/passes/${p.id}/cancel`)
  for (const p of me.passes.filter((x) => ['out', 'not_back'].includes(x.status))) await admin.post(`/api/gate/passes/${p.id}/in`)
  for (const v of me.visitors.filter((x) => ['expected', 'waiting', 'allowed'].includes(x.status))) await alice.post(`/api/gate/visitors/${v.id}/cancel`)
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  alice = await apiAs('alice')
  carol = await apiAs('carol')
  site = (await (await alice.get('/api/gate/me')).json()).site
  await tidy()
})

test.afterAll(async () => {
  await tidy()
  for (const c of [admin, alice, carol]) await c.dispose()
})

test('a gate pass: asked, approved, out and in at the desk', async ({ page, loginAs }) => {
  test.skip(lateNight(), 'needs an hour of the working day left (IST)')
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const out = ist(10).time
  const back = ist(70).time
  // 42: only inside Alice's shift on a working day (no weekly off, holiday or leave); the demo data may have her on leave
  const day = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })
  for (const l of await (await admin.get(`/api/leaves/history/${alice.user.id}`)).json()) {
    if (l.status === 'approved' && l.start_date <= day && day <= l.end_date) {
      await admin.put(`/api/leaves/${l.id}/cancel`, { data: { note: 'The gate test needs her at work today' } })
    }
  }
  const probe = await alice.post('/api/gate/passes', { data: { kind: 'official', out_time: out, back_time: back, reason: 'Probe' } })
  if (probe.status() === 201) await alice.post(`/api/gate/passes/${(await probe.json()).id}/cancel`)
  test.skip(probe.status() === 422, `not a working time for Alice now: ${await probe.text()}`)
  await loginAs('alice', '/gate')
  await expect(page.getByTestId('gate-allowance')).toContainText('Short-leave hours this month')
  await page.getByTestId('gate-kind-official').check()
  await page.getByTestId('gate-out').fill(out)
  await page.getByTestId('gate-back').fill(back)
  const why = `Collect spare parts ${Date.now() % 100000}`
  await page.getByTestId('gate-reason').fill(why)
  await page.getByTestId('gate-send').click()
  // newest-first by day, so a later pass (from another run) can sit above it
  const row = page.getByTestId('gate-my-passes').locator('li').filter({ hasText: why })
  await expect(row).toContainText('Company work')
  await expect(row).toContainText('Waiting for approval')
  const id = (await row.getAttribute('data-testid')).split('-').pop()

  await loginAs('carol', '/gate?tab=approve')
  await expect(page.getByTestId(`gate-pass-${id}`)).toContainText('Alice Johnson')
  await page.getByTestId(`gate-pass-${id}-approve`).click()
  await expect(page.getByTestId('gate-approve-empty').or(page.getByTestId('gate-approve'))).toBeVisible()
  await expect(page.getByTestId(`gate-pass-${id}-approve`)).toHaveCount(0)

  await loginAs('admin', '/gate/desk')
  await page.getByTestId('gate-desk-site').selectOption(String(site.id))
  const desk = page.getByTestId('gate-desk-passes')
  await expect(desk.getByTestId(`gate-pass-${id}`)).toContainText('Approved')
  await page.getByTestId(`gate-out-${id}`).click()
  await expect(desk.getByTestId(`gate-status-${id}`)).toHaveText('Out')
  await expect(page.getByTestId('gate-inside')).toContainText('Alice Johnson')
  await page.getByTestId(`gate-in-pass-${id}`).click()
  await expect(desk.getByTestId(`gate-status-${id}`)).toHaveText('Back')
  expect(errors).toEqual([])
})

test('visitors: registered at the desk, allowed by the host, in and out; an invited one by code', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const name = `E2E Visitor ${Date.now() % 100000}`
  await loginAs('admin', '/gate/desk')
  await page.getByTestId('gate-desk-site').selectOption(String(site.id))
  await page.getByTestId('gate-reg-name').fill(name)
  await page.getByTestId('gate-reg-company').fill('Test Supplies')
  await page.getByTestId('gate-reg-purpose').fill('Delivery papers')
  await page.getByTestId('gate-host-search').fill('Carol')
  await page.getByTestId('gate-host-list').getByRole('button', { name: /Carol Singh/ }).click()
  await page.getByTestId('gate-reg-id_kind').selectOption('aadhaar')
  await page.getByTestId('gate-reg-id_last4').fill('4321')
  await page.getByTestId('gate-reg-send').click()
  const list = page.getByTestId('gate-desk-visitors')
  const row = list.locator('li', { hasText: name })
  await expect(row).toContainText('At the gate: waiting for you')
  const vid = (await row.getAttribute('data-testid')).split('-').pop()

  const waiting = (await (await carol.get('/api/gate/approvals')).json()).visitors
  expect(waiting.some((v) => String(v.id) === vid)).toBeTruthy()
  expect((await carol.post(`/api/gate/visitors/${vid}/allow`, { data: {} })).ok()).toBeTruthy()
  await page.getByTestId('gate-desk-refresh').click()
  await expect(list.getByTestId(`gate-vstatus-${vid}`)).toHaveText('Allowed')
  await expect(page.getByTestId(`gate-in-${vid}`)).toBeDisabled()
  await page.getByTestId(`gate-badge-${vid}`).fill('V-12')
  await page.getByTestId(`gate-safety-${vid}`).check()
  await page.getByTestId(`gate-in-${vid}`).click()
  await expect(list.getByTestId(`gate-vstatus-${vid}`)).toHaveText('Inside')
  await expect(page.getByTestId('gate-inside')).toContainText(name)
  await page.getByTestId(`gate-vout-${vid}`).click()
  await expect(list.getByTestId(`gate-vstatus-${vid}`)).toHaveText('Left')

  const inv = await (await alice.post('/api/gate/visitors/invite', { data: { name: 'E2E Invited', purpose: 'Supplier meeting', location_id: site.id } })).json()
  expect(inv.code).toMatch(/^\d{6}$/)
  await page.getByTestId('gate-code').fill(inv.code)
  await page.getByTestId('gate-code-check').click()
  const coded = page.getByTestId('gate-coded')
  await expect(coded).toContainText('E2E Invited')
  await coded.getByTestId(`gate-safety-${inv.id}`).check()
  await coded.getByTestId(`gate-in-${inv.id}`).click()
  await expect(list.getByTestId(`gate-vstatus-${inv.id}`)).toHaveText('Inside')
  await page.getByTestId(`gate-vout-${inv.id}`).click()
  await expect(list.getByTestId(`gate-vstatus-${inv.id}`)).toHaveText('Left')
  expect(errors).toEqual([])
})

test('a returnable material pass goes out and comes back in two parts', async ({ page, loginAs }) => {
  const back = ist(60 * 24 * 7).day
  const r = await alice.post('/api/gate/material', { data: {
    kind: 'returnable', purpose: 'E2E motor rewinding', party: 'Shah Electric', expected_back: back, location_id: site.id,
    items: [{ description: 'Motor 5 HP', qty: 2, unit: 'nos' }],
  } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const mp = await r.json()
  expect((await carol.post(`/api/gate/material/${mp.id}/approve`, { data: {} })).ok()).toBeTruthy()
  await loginAs('admin', '/gate/desk')
  await page.getByTestId('gate-desk-site').selectOption(String(site.id))
  const m = page.getByTestId(`gate-material-${mp.id}`)
  await expect(m).toContainText(mp.number)
  await page.getByTestId(`gate-mout-${mp.id}`).click()
  await expect(m.getByTestId(`gate-mstatus-${mp.id}`)).toHaveText('Out')
  const item = mp.items[0].id
  await page.getByTestId(`gate-mback-${item}`).fill('1')
  await page.getByTestId(`gate-mback-send-${mp.id}`).click()
  await expect(m.getByTestId(`gate-mstatus-${mp.id}`)).toHaveText('Part back')
  await page.getByTestId(`gate-mback-${item}`).fill('1')
  await page.getByTestId(`gate-mback-send-${mp.id}`).click()
  await expect(m).toHaveCount(0)                                       // all back: off the desk
  const mine = (await (await alice.get('/api/gate/me')).json()).material.find((x) => x.id === mp.id)
  expect(mine.status).toBe('back')
})
