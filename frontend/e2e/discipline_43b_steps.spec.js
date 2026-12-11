// 43 B, the rest of the steps in the browser: an inquiry (officer, hearing, findings) with a suspension and its
// allowance, a major penalty; a UAE fine approved and one refused; a termination that opens an exit; evidence;
// the company's rules.
import { test, expect, apiAs, dbValue } from './fixtures.js'

let admin, carol, worker, carolId, workerId, head, workerCreds
const TAG = Date.now().toString(36)
const day = (n = 0) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64')

async function newCase(employeeId, extra = {}) {
  const r = await admin.post('/api/discipline/cases', { multipart: { data: JSON.stringify({
    employee_id: employeeId, category: 'misconduct', incident_date: day(-1), description: 'Left the line for an hour without leave', ...extra }) } })
  expect(r.status()).toBe(201)
  const c = await r.json()
  expect((await admin.post(`/api/discipline/cases/${c.id}/show-cause`, { data: { charges: 'Left line 2 for an hour on the morning shift' } })).status()).toBe(200)
  return c
}

async function step(id, name, data) {
  const r = await admin.post(`/api/discipline/cases/${id}/${name}`, { data })
  expect(r.status(), await r.text()).toBe(200)
  return r.json()
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  carol = await apiAs('carol')
  carolId = (await (await carol.get('/api/auth/me')).json()).id
  head = { email: `er.head.${TAG}@company.com`, password: 'Welcome@123' }
  // a person of its own: a suspension lasts the whole day, and Alice is used by the specs that run after this one
  workerCreds = { email: `er.worker.${TAG}@company.com`, password: 'Welcome@123' }
  const w = await admin.post('/api/employees', { data: { name: `Er Worker ${TAG}`, email: workerCreds.email, password: workerCreds.password,
    role: 'employee', designation: 'Operator' } })
  expect(w.status(), await w.text()).toBe(201)
  workerId = (await w.json()).id
  worker = await apiAs(workerCreds)
  const r = await admin.post('/api/employees', { data: { name: `Second Head ${TAG}`, email: head.email, password: head.password, role: 'admin', designation: 'HR Head' } })
  expect(r.status(), await r.text()).toBe(201)
})

test.afterAll(async () => {
  for (const c of [carol, worker]) await c?.dispose()
  if (workerId) await admin.put(`/api/employees/${workerId}`, { data: { is_active: false } })
  await admin.dispose()
})

test.describe.serial('an inquiry with a suspension, then a major penalty', () => {
  let c
  test('HR orders an inquiry, suspends, approves the allowance and adds evidence', async ({ page, loginAs }) => {
    c = await newCase(workerId)
    expect((await worker.post(`/api/discipline/mine/${c.id}/reply`, { multipart: { data: JSON.stringify({ text: 'I was unwell' }) } })).status()).toBe(200)
    await loginAs('admin', `/employment-relations?case=${c.id}`)
    const box = page.getByTestId('er-case')
    await expect(box.getByTestId('er-case-stage')).toHaveText('Decision on the Reply')

    await box.getByTestId('er-action-inquiry').click()
    let act = page.getByTestId('er-act')
    await act.getByTestId('er-f-officer_id-search').fill('Carol')
    await expect(act.locator(`[data-testid="er-f-officer_id"] option[value="${carolId}"]`)).toHaveCount(1)
    await act.getByTestId('er-f-officer_id').selectOption(String(carolId))
    await act.getByTestId('er-f-hearing_at').fill(`${day(2)}T11:00`)
    await act.getByTestId('er-f-where').fill('Conference room')
    await act.getByTestId('er-act-save').click()
    await expect(act).toBeHidden()
    await expect(box.getByTestId('er-case-stage')).toHaveText('Inquiry')
    await expect(box.getByTestId('er-event-hearing')).toContainText('Conference room')

    await box.getByTestId('er-action-suspend').click()
    act = page.getByTestId('er-act')
    await act.getByTestId('er-f-start').fill(day(0))
    await act.getByTestId('er-act-save').click()
    await expect(box.getByTestId('er-case-suspended')).toContainText('waits for another HR Head')
    await expect(box.getByTestId('er-action-approve_suspension')).toHaveCount(0)

    await loginAs(head, `/employment-relations?case=${c.id}`)
    await expect(box.getByTestId('er-case-suspended')).toContainText('you may approve it')
    await box.getByTestId('er-action-approve_suspension').click()
    await page.getByTestId('er-act').getByTestId('er-act-save').click()
    await expect(box.getByTestId('er-case-suspended')).toContainText('allowance approved')

    await box.getByTestId('er-action-evidence').click()
    act = page.getByTestId('er-act')
    await act.getByTestId('er-f-files').setInputFiles({ name: 'cctv_still.png', mimeType: 'image/png', buffer: PNG })
    await act.getByTestId('er-act-save').click()
    await expect(box.getByTestId('er-case-files')).toContainText('cctv_still.png')
    const gate = await worker.post('/api/gate/passes', { data: { kind: 'personal', day: day(1), out_time: '11:00', back_time: '12:00', reason: 'Bank' } })
    expect(gate.status()).toBe(409)
    expect(await gate.text()).toContain('suspended')
  })

  test('the inquiry officer records the findings; HR stops the increment and ends the suspension', async ({ page, loginAs }) => {
    await loginAs('carol', '/employment-relations')
    await expect(page.getByTestId('er-register')).toContainText(c.number)
    await page.getByTestId(`er-row-${c.id}`).click()
    const box = page.getByTestId('er-case')
    await expect(box).toContainText('You: Inquiry Officer')
    await expect(box.getByTestId('er-action-penalty')).toHaveCount(0)
    await box.getByTestId('er-action-findings').click()
    const act = page.getByTestId('er-act')
    await act.getByTestId('er-f-proved').selectOption('proved')
    await act.getByTestId('er-f-text').fill('Heard the worker and two witnesses; she left without leave')
    await act.getByTestId('er-act-save').click()
    await expect(box.getByTestId('er-event-findings')).toContainText('Charges: Proved')

    await loginAs('admin', `/employment-relations?case=${c.id}`)
    const hr = page.getByTestId('er-case')
    await hr.getByTestId('er-action-penalty').click()
    let a = page.getByTestId('er-act')
    await a.getByTestId('er-f-kind').selectOption('stop_increment')
    await a.getByTestId('er-f-months').fill('6')
    await a.getByTestId('er-f-reason').fill('Proved at the inquiry: left the line without leave')
    await a.getByTestId('er-act-save').click()
    await expect(hr.getByTestId('er-case-stage')).toHaveText('Penalty')
    await expect(hr.getByTestId('er-penalties')).toContainText('Increment Stopped')
    await hr.getByTestId('er-action-end_suspension').click()
    a = page.getByTestId('er-act')
    await a.getByTestId('er-f-end').fill(day(0))
    await a.getByTestId('er-act-save').click()
    await expect(hr.getByTestId('er-case-suspended')).toHaveCount(0)
    await expect(hr.getByTestId('er-event-suspension_end')).toBeVisible()

    await loginAs(workerCreds, '/my-cases')
    const card = page.getByTestId(`my-case-${c.id}`)
    await expect(card).toContainText('Inquiry officer: Carol')
    await expect(card.getByTestId('my-case-event-findings')).toContainText('Charges proved')
    await expect(card.getByTestId('my-case-penalty-stop_increment')).toContainText('Increment Stopped')
  })
})

test('UAE: a fine waits for an HR Head; one approved, one refused', async ({ page, loginAs }) => {
  const uae = Number(dbValue("select e.id from employees e join locations l on l.id=e.location_id join legal_entities le on le.id=l.entity_id where le.country='AE' and e.is_active and e.role='employee' order by e.id limit 1"))
  const one = await newCase(uae)
  const two = await newCase(uae)
  await loginAs('admin', `/employment-relations?case=${one.id}`)
  const box = page.getByTestId('er-case')
  await expect(box).toContainText('AE')
  await box.getByTestId('er-action-statement').click()
  let act = page.getByTestId('er-act')
  await act.getByTestId('er-f-text').fill('Says the forklift brakes were weak')
  await act.getByTestId('er-act-save').click()
  await expect(box.getByTestId('er-case-stage')).toHaveText('Decision on the Reply')
  await box.getByTestId('er-action-penalty').click()
  act = page.getByTestId('er-act')
  await expect(act.locator('[data-testid="er-f-kind"] option[value="oral_warning"]')).toHaveCount(0)
  await act.getByTestId('er-f-kind').selectOption('fine')
  await act.getByTestId('er-f-amount').fill('100')
  await act.getByTestId('er-f-reason').fill('Damage seen on camera, admitted to the supervisor')
  await act.getByTestId('er-act-save').click()
  const pen = box.getByTestId('er-penalties')
  await expect(pen).toContainText('Waiting for an HR Head')
  await expect(pen.getByTestId('er-penalty-other-head')).toBeVisible()
  await expect(pen.getByTestId('er-penalty-approve')).toHaveCount(0)
  await loginAs(head, `/employment-relations?case=${one.id}`)
  await pen.getByTestId('er-penalty-approve').click()
  await expect(pen).toContainText('Approved for Payroll')
  expect(Number(dbValue(`select count(*) from pay_deductions where employee_id=${uae} and source='discipline' and kind='fine'`))).toBeGreaterThan(0)

  await step(two.id, 'statement', { text: 'Says it was an accident' })
  await step(two.id, 'decide', { action: 'penalty', kind: 'fine', amount: 50, reason: 'Second damage seen on camera' })
  await page.goto(`/employment-relations?case=${two.id}`)
  const p2 = page.getByTestId('er-case').getByTestId('er-penalties')
  await p2.getByTestId('er-penalty-refuse').click()
  await p2.getByTestId('er-penalty-why').fill('Not proved that it was careless')
  await p2.getByTestId('er-penalty-refuse-save').click()
  await expect(p2).toContainText('Cancelled')
})

test('a termination after the findings opens the exit', async ({ page, loginAs }) => {
  // a person of its own at an Indian site: the newest real one may already be leaving
  const site = Number(dbValue("select l.id from locations l join legal_entities le on le.id=l.entity_id where le.country='IN' order by l.id limit 1"))
  const r = await admin.post('/api/employees', { data: { name: `Er Leaver ${TAG}`, email: `er.leaver.${TAG}@company.com`, password: 'Welcome@123',
    role: 'employee', designation: 'Operator', location_id: site } })
  expect(r.status(), await r.text()).toBe(201)
  const who = (await r.json()).id
  const c = await newCase(who, { category: 'theft_fraud' })
  await step(c.id, 'statement', { text: 'Denies taking the copper wire' })
  await step(c.id, 'decide', { action: 'inquiry', officer_id: carolId, hearing_at: `${day(0)}T23:00` })
  const f = await admin.post(`/api/discipline/cases/${c.id}/findings/files`, { multipart: { data: JSON.stringify({ text: 'Theft proved on camera', proved: 'proved' }) } })
  expect(f.status()).toBe(200)
  await loginAs('admin', `/employment-relations?case=${c.id}`)
  const box = page.getByTestId('er-case')
  await box.getByTestId('er-action-penalty').click()
  const act = page.getByTestId('er-act')
  await act.getByTestId('er-f-kind').selectOption('termination')
  await expect(act).toContainText("opens the person's exit")
  await act.getByTestId('er-f-last_day').fill(day(3))
  await act.getByTestId('er-f-reason').fill('Theft of copper wire, proved at the inquiry')
  await act.getByTestId('er-act-save').click()
  await expect(box.getByTestId('er-case-outcome')).toHaveText('Terminated')
  expect(dbValue(`select kind from exit_cases where employee_id=${who} order by id desc limit 1`)).toBe('termination')
})

test("HR changes the company's rules", async ({ page, loginAs }) => {
  await loginAs('admin', '/employment-relations')
  await page.getByTestId('er-settings').click()
  const box = page.getByTestId('er-rules')
  await box.getByTestId('er-rule-reply_days').fill('5')
  await box.getByTestId('er-rule-warning_months').fill('100')
  await box.getByTestId('er-rules-save').click()
  await expect(box).toContainText('From 1 to 60')
  await box.getByTestId('er-rule-warning_months').fill('12')
  await box.getByTestId('er-rules-save').click()
  await expect(box).toBeHidden()
  const s = await (await admin.get('/api/discipline/setup')).json()
  expect(s.settings.reply_days).toBe(5)
  expect((await admin.put('/api/discipline/settings', { data: { reply_days: 7 } })).status()).toBe(200)
})
