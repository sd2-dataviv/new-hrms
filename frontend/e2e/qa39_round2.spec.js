// Roadmap 39: QA round 2 fixes, end to end. BUG-01 future salary structure, BUG-03/04 import and names,
// BUG-05/06 GPS, BUG-07/08 policies, BUG-09 webhooks, BUG-10 decline reason, BUG-11 leave paths,
// SAL-10/11/12 calculator notes, and the B list (learning, family, OKR, 1:1, awards, overtime, payees,
// delegations, material pass, pay revision). Own people and records, removed or switched off after.
import { test, expect, apiAs, dbValue, ensureDepartment } from './fixtures.js'

const TAG = `Q39${Math.random().toString(36).slice(2, 7)}`
const DEPT = `QA39 ${TAG}`
const PW = 'Welcome@123'
const pad = (n) => String(n).padStart(2, '0')
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const ahead = (days) => { const d = new Date(); d.setDate(d.getDate() + days); return iso(d) }
let admin
let seq = 0
const made = { people: [], policies: [], hooks: [], agreements: [], structures: [], objectives: [], one: [], delegations: [], field: [] }
const memo = {}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
})

test.afterAll(async () => {
  const quiet = async (p) => { try { await p } catch { /* clean-up only */ } }
  for (const id of made.policies) await quiet(admin.delete(`/api/hr-policies/${id}`))
  for (const id of made.hooks) await quiet(admin.delete(`/api/integrations/webhooks/${id}`))
  for (const id of made.agreements) {
    const r = await (await admin.get(`/api/agreements/${id}`)).json().catch(() => ({}))
    if (r.status === 'draft') await quiet(admin.delete(`/api/agreements/${id}`))
    else if (['sent', 'partly_signed'].includes(r.status)) await quiet(admin.post(`/api/agreements/${id}/cancel`, { data: { reason: 'test clean-up' } }))
  }
  for (const id of made.structures) await quiet(admin.put(`/api/salary/structures/${id}`, { data: { is_active: false } }))
  for (const [ctx, id] of made.objectives) await quiet(ctx.delete(`/api/okrs/${id}`))
  for (const [ctx, id] of made.one) await quiet(ctx.post(`/api/one-on-ones/${id}/cancel`, { data: { reason: 'E2E clean-up' } }))
  for (const id of made.delegations) await quiet(admin.delete(`/api/workflow/delegations/${id}`))
  for (const id of made.field) await quiet(admin.put(`/api/field/staff/${id}`, { data: { enabled: false } }))
  for (const id of made.people) await quiet(admin.put(`/api/employees/${id}`, { data: { is_active: false } }))
  await admin.dispose()
})

/** A person of our own (role employee unless given), with sign-in details in .creds. */
async function person(label, extra = {}) {
  const n = ++seq
  const email = `q39.${label.toLowerCase().replace(/\W+/g, '')}.${TAG.toLowerCase()}.${n}@company.com`
  const r = await admin.post('/api/employees', { data: {
    name: `${label} ${TAG}`, email, password: PW, role: 'employee', designation: 'Operator', department: DEPT, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const e = await r.json()
  made.people.push(e.id)
  return { ...e, creds: { email, password: PW } }
}
const worker = async () => (memo.worker ||= await person('Worker'))

/** 422 body's field names (pydantic or our _err detail lists). */
const fields = async (res) => {
  const d = (await res.json()).detail
  return Array.isArray(d) ? d.map((x) => (x.loc || []).at(-1)) : []
}
const detailText = async (res) => JSON.stringify((await res.json()).detail)

// ─────────────────────────────────────────────────────────────── BUG-01 future salary structure

test('BUG-01: a structure from a later month is scheduled; today\'s salary is unchanged', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const p = await person('Fitter', { monthly_salary: 20000 })
  const staff = (await (await admin.get('/api/salary/structures')).json()).find((s) => /^Staff/.test(s.name))
  expect(staff, 'the Staff starter').toBeTruthy()

  await loginAs('admin', `/employees/${p.id}`)
  const card = page.getByTestId('salary-card')
  await expect(card.getByTestId('sc-today-rule')).toContainText('20,000')
  await card.getByTestId('sc-assign-open').click()
  await page.locator('#sc-structure').selectOption(String(staff.id))
  await page.locator('#sc-from').fill('2027-01')
  await page.getByTestId('sc-assign-save').click()
  await expect(page.getByTestId('sc-assign')).toHaveCount(0)
  // the toast names what was chosen (it said "Back on today's rule" before the fix)
  await expect.soft(page.getByText(/On Staff .* \(scheduled\)/)).toBeVisible()

  // today's pay is as it was; the change waits for its date
  await expect(card.getByTestId('sc-today-rule')).toContainText('20,000')
  await expect(card.getByTestId('sc-today-rule')).toContainText('28,000')
  await expect(card.getByTestId('sc-history')).toContainText(/Jan.* 2027/)
  const emp = await (await admin.get(`/api/employees/${p.id}`)).json()
  expect(emp.monthly_salary).toBe(20000)
  const history = page.getByTestId('job-history')
  await expect(history).toContainText('Approved: from its date')
  await expect(history).toContainText('28,000')

  // HR's Job changes → Coming Up lists it as approved for its date
  await page.goto('/job-changes?tab=approved')
  const row = page.getByTestId('jc-list').locator('li', { hasText: p.name })
  await expect(row).toHaveCount(1)
  await expect(row).toContainText('Approved: from its date')
  expect(errors).toEqual([])
})

test('BUG-01: a newer choice for the same month replaces the scheduled change; payroll-safe', async () => {
  const p = await person('Turner', { monthly_salary: 30000 })
  const list = await (await admin.get('/api/salary/structures')).json()
  const staff = list.find((s) => /^Staff/.test(s.name))
  const factory = list.find((s) => /^Factory/.test(s.name))
  let r = await admin.put(`/api/salary/employees/${p.id}/structure`, { data: { structure_id: factory.id, from_month: '2027-02' } })
  expect(r.status(), await r.text()).toBe(200)
  r = await admin.put(`/api/salary/employees/${p.id}/structure`, { data: { structure_id: staff.id, from_month: '2027-01', ctc_annual: 600000 } })
  expect(r.status(), await r.text()).toBe(200)
  const view = await r.json()
  expect(view.monthly_salary).toBe(30000)                          // today's pay untouched
  expect(view.today_rule?.basic).toBe(30000)
  // the timeline hides cancelled changes, so the statuses come from the database
  const st = dbValue(`select string_agg(status, ',' order by id) from job_changes where employee_id=${p.id} and source='structure'`)
  expect(st).toBe('cancelled,approved')
  const tl = await (await admin.get(`/api/job-changes/employee/${p.id}`)).json()
  expect(tl.events.filter((e) => e.type === 'change' && e.status === 'approved')).toHaveLength(1)
  expect((await (await admin.get(`/api/employees/${p.id}`)).json()).monthly_salary).toBe(30000)
})

// ─────────────────────────────────────────────────────────────── BUG-03 / BUG-04 import and names

test('BUG-03: an import row whose email belongs to a person without a code but another name is a row error', async ({ page, loginAs }) => {
  const asha = await person('Asha')                                  // no employee code
  expect(dbValue(`select coalesce(employee_code,'') from employees where id=${asha.id}`)).toBe('')
  await loginAs('admin', '/employees/import')
  const form = page.getByTestId('import-form-employees')
  const check = async (csv) => {
    await page.locator('#import-file-employees').setInputFiles({ name: 'people.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
    await form.getByRole('button', { name: 'Check File' }).click()
    await expect(page.getByTestId('import-summary')).toBeVisible()
  }
  await check(`employee_code,name,email\nX${TAG}1,Different Person ${TAG},${asha.creds.email}\n`)
  await expect(page.getByTestId('import-errors')).toContainText(`Belongs to ${asha.name}, who has no employee code: the name differs`)

  // the same name (case and spaces aside) updates them and gives the code, with a note
  await check(`employee_code,name,email\nX${TAG}2,asha  ${TAG.toLowerCase()},${asha.creds.email}\n`)
  await expect(page.getByTestId('import-errors')).toHaveCount(0)
  await expect(page.getByTestId('import-warnings')).toContainText(`gets the code X${TAG.toUpperCase()}2`)
})

test('BUG-04: a name starting with = + - @ is refused on the employee form with a field error', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Add Employee' }).first().click()
  await page.locator('#emp-name').fill('=HYPERLINK("http://evil.example")')
  await page.locator('#emp-email').fill(`formula.${TAG.toLowerCase()}@company.com`)
  await page.getByRole('button', { name: 'Add Employee' }).last().click()
  await expect(page.locator('#emp-name')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#emp-name-error')).toHaveText("Can't start with = + - @")

  // the server refuses them too (create and edit)
  for (const bad of ['+1+1', '@SUM(A1)', '-2+3']) {
    const r = await admin.post('/api/employees', { data: { name: bad, email: `f${seq++}.${TAG.toLowerCase()}@company.com`, password: PW, role: 'employee' } })
    expect(r.status(), bad).toBe(422)
  }
  const w = await worker()
  const e = await admin.put(`/api/employees/${w.id}`, { data: { name: '=1+1' } })
  expect(e.status()).toBe(422)
})

test('BUG-04 / BUG-26: on import a formula name and a joining date far ahead are row errors', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees/import')
  const csv = `employee_code,name,join_date\nF${TAG}1,=1+1,\nJ${TAG}1,Late Joiner ${TAG},2099-01-01\n`
  await page.locator('#import-file-employees').setInputFiles({ name: 'people.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await page.getByTestId('import-form-employees').getByRole('button', { name: 'Check File' }).click()
  const errs = page.getByTestId('import-errors')
  await expect(errs.getByRole('cell', { name: 'Name', exact: true })).not.toHaveCount(0)
  await expect(errs.getByRole('cell', { name: 'Joining date', exact: true })).not.toHaveCount(0)
  const res = await admin.post('/api/imports/employees/check', { multipart: { file: { name: 'p.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) } } })
  expect(res.status(), await res.text()).toBe(200)
  const cols = (await res.json()).errors.map((x) => `${x.row}:${x.column}`)
  expect(cols).toContain('2:Name')
  expect(cols).toContain('3:Joining date')
})

// ─────────────────────────────────────────────────────────────── BUG-07 / BUG-08 policies

async function policy(name, description) {
  const r = await admin.post('/api/hr-policies', { data: { policy_name: name, category: 'conduct', description } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.policies.push(p.id)
  return p
}

test('BUG-07: a draft policy shows for HR as a draft', async ({ page, loginAs }) => {
  const d = memo.draft ||= await policy(`QA39 Draft ${TAG}`, 'Not ready: staff must not see this yet.')
  await loginAs('admin', '/hr-policies')
  await expect(page.getByTestId(`pol-draft-${d.id}`)).toHaveText('Draft')                 // one status chip (UI-021)
  await expect(page.getByTestId(`pol-draft-${d.id}`)).toHaveAttribute('title', "Staff don't see it yet")
  await expect(page.getByTestId(`pol-version-${d.id}`)).toHaveCount(0)
})

test('BUG-07: an employee does not see a draft policy, in the list or by its link', async ({ page, loginAs }) => {
  const d = memo.draft ||= await policy(`QA39 Draft ${TAG}`, 'Not ready: staff must not see this yet.')
  const alice = await apiAs('alice')
  const listed = await (await alice.get('/api/hr-policies')).json()
  expect(listed.map((x) => x.id)).not.toContain(d.id)
  expect((await alice.get(`/api/vault/policies/${d.id}`)).status()).toBe(404)
  await alice.dispose()

  await loginAs('alice', '/hr-policies')
  await expect(page.getByRole('heading', { name: 'HR Policies' })).toBeVisible()
  await expect(page.getByText(`QA39 Draft ${TAG}`)).toHaveCount(0)
  await page.goto(`/policies/${d.id}`)
  await expect(page.getByTestId('policy-load-error')).toBeVisible()
  await expect(page.getByText('Not ready: staff must not see this yet.')).toHaveCount(0)
})

test('BUG-08: editing a published policy\'s text makes the next version; a category change does not', async ({ page, loginAs }) => {
  const name = `QA39 Helmets ${TAG}`
  const p = await policy(name, 'Wear a helmet on the shop floor.')
  const pub = await admin.post(`/api/vault/policies/${p.id}/publish`, { data: { require_ack: false } })
  expect(pub.status(), await pub.text()).toBe(200)

  await loginAs('admin', '/hr-policies')
  await expect(page.getByTestId(`pol-version-${p.id}`)).toHaveText('Version 1')
  await page.getByRole('button', { name: `Edit ${name}` }).click()
  await expect(page.getByText('Version 1 is published. Saving a change to the name, text or date makes version 2')).toBeVisible()
  await page.locator('#pol-desc').fill('Wear a helmet and safety shoes on the shop floor.')
  await page.getByRole('button', { name: 'Save Changes' }).click()
  await expect(page.getByTestId(`pol-version-${p.id}`)).toHaveText('Version 2')

  const cat = await admin.put(`/api/hr-policies/${p.id}`, { data: { category: 'security' } })
  expect(cat.status()).toBe(200)
  expect((await cat.json()).version).toBe(2)

  const alice = await apiAs('alice')
  const seen = await (await alice.get(`/api/vault/policies/${p.id}`)).json()
  expect(seen.version).toBe(2)
  expect(JSON.stringify(seen)).toContain('safety shoes')
  await alice.dispose()
})

// ─────────────────────────────────────────────────────────────── BUG-09 webhooks

test('BUG-09: a webhook to a private network is refused with a clear message', async ({ page, loginAs }) => {
  await loginAs('admin', '/integrations?tab=webhooks')
  const form = page.getByTestId('webhook-form')
  await form.locator('#wh-name').fill(`Private ${TAG}`)
  await form.locator('#wh-url').fill('http://10.1.2.3/hook')
  await form.locator('#wh-event-employee\\.created').check()
  await form.getByRole('button', { name: 'Add Webhook' }).click()
  await expect(form.locator('#wh-url')).toHaveAttribute('aria-invalid', 'true')
  await expect(form.locator('#wh-url-error')).toContainText('private network')
  await expect(page.getByTestId('new-webhook-secret')).toHaveCount(0)

  for (const url of ['http://192.168.1.20:8080/hook', 'https://172.16.5.4/x', 'http://100.64.1.1/x', 'http://[fd00::1]/x']) {
    const r = await admin.post('/api/integrations/webhooks', { data: { name: `Private ${TAG}`, url, events: ['employee.created'] } })
    expect(r.status(), url).toBe(422)
    expect(await detailText(r)).toContain('private network')
  }
  // an existing (public) one cannot be moved to a private address either
  const ok = await admin.post('/api/integrations/webhooks', { data: { name: `Public ${TAG}`, url: `https://hooks.example.com/${TAG}`, events: ['employee.created'] } })
  expect(ok.status(), await ok.text()).toBe(201)
  const hook = await ok.json()
  made.hooks.push(hook.id)
  expect((await admin.put(`/api/integrations/webhooks/${hook.id}`, { data: { url: 'http://192.168.0.9/erp' } })).status()).toBe(422)
})

// ─────────────────────────────────────────────────────────────── BUG-10 decline needs a reason

function tinyPdf(text) {
  const stream = `BT /F1 20 Tf 72 760 Td (${text}) Tj ET`
  const objs = ['<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`, '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
  let out = '%PDF-1.4\n'
  const offs = []
  objs.forEach((o, i) => { offs.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n` })
  const xref = out.length
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${offs.map((o) => `${String(o).padStart(10, '0')} 00000 n \n`).join('')}`
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(out, 'latin1')
}

test('BUG-10: declining an e-sign request without a reason is refused on the signing page', async ({ page, loginAs }) => {
  const w = await person('Signer')
  const up = await admin.post('/api/agreements/pdf', { multipart: {
    file: { name: 'contract.pdf', mimeType: 'application/pdf', buffer: tinyPdf(`Contract ${TAG}`) }, title: `Contract ${TAG}`, kind: 'contract' } })
  expect(up.status(), await up.text()).toBe(201)
  const id = (await up.json()).id
  made.agreements.push(id)
  const put = await admin.put(`/api/agreements/${id}`, { data: { signers: [{ party: 'employee', role: 'signer', employee_id: w.id }] } })
  expect(put.status(), await put.text()).toBe(200)
  const sent = await admin.post(`/api/agreements/${id}/send`)
  expect(sent.status(), await sent.text()).toBe(200)
  const sid = (await (await admin.get(`/api/agreements/${id}`)).json()).signers[0].id

  // the server: a blank or 2-letter reason is a 422 on "reason"
  const me = await apiAs(w.creds)
  for (const reason of ['', '   ', 'no']) {
    const r = await me.post(`/api/agreements/mine/${sid}/decline`, { data: { reason } })
    expect(r.status(), JSON.stringify(reason)).toBe(422)
    expect(await fields(r)).toContain('reason')
  }
  await me.dispose()

  await loginAs(w.creds, '/my-documents?tab=sign')
  await page.getByTestId(`ms-open-${sid}`).click()
  await expect(page.getByTestId('ms-item')).toBeVisible()
  await page.getByTestId('ms-decline-open').click()
  await page.getByTestId('ms-decline-yes').click()
  await expect(page.locator('#ms-decline-reason')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#ms-decline-reason-error')).toBeVisible()
  await page.locator('#ms-decline-reason').fill('no')
  await page.getByTestId('ms-decline-yes').click()
  await expect(page.locator('#ms-decline-reason-error')).toBeVisible()
  expect((await (await admin.get(`/api/agreements/${id}`)).json()).status).toBe('sent')

  await page.locator('#ms-decline-reason').fill('The notice period is wrong')
  await page.getByTestId('ms-decline-yes').click()
  await expect.poll(async () => (await (await admin.get(`/api/agreements/${id}`)).json()).status).toBe('declined')
  const r = await (await admin.get(`/api/agreements/${id}`)).json()
  expect(r.signers[0].decline_reason).toBe('The notice period is wrong')
})

// ─────────────────────────────────────────────────────────────── BUG-11 leave withdraw paths

test('BUG-11: DELETE /leaves/{id} and POST /leaves/{id}/withdraw withdraw your own leave', async () => {
  const w = await worker()
  const me = await apiAs(w.creds)
  const day = new Date(new Date().getFullYear() + 1, 2 + Math.floor(Math.random() * 6), 1 + Math.floor(Math.random() * 20))
  // each ask takes the next weekday; a holiday ("No working days") moves on to the day after
  const ask = async () => {
    for (let i = 0; i < 30; i++) {
      while ([0, 6].includes(day.getDay())) day.setDate(day.getDate() + 1)
      const d = iso(day)
      day.setDate(day.getDate() + 1)
      const r = await me.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: d, end_date: d, reason: `QA39 ${TAG}` } })
      const body = await r.text()
      if (r.status() === 400 && /No working days/i.test(body)) continue
      expect(r.status(), body).toBe(201)
      return JSON.parse(body).id
    }
    throw new Error('no working day found')
  }
  const a = await ask()
  let r = await me.delete(`/api/leaves/${a}`)
  expect(r.status(), await r.text()).toBe(200)
  expect((await r.json()).status).toBe('cancelled')
  const b = await ask()
  r = await me.post(`/api/leaves/${b}/withdraw`, { data: {} })
  expect(r.status(), await r.text()).toBe(200)
  expect((await r.json()).status).toBe('cancelled')
  const c = await ask()
  r = await me.post(`/api/leaves/${c}/cancel`, { data: {} })
  expect(r.status(), await r.text()).toBe(200)
  // someone else's leave: not theirs to withdraw
  const bob = await apiAs('bob')
  const d = await ask()
  expect((await bob.delete(`/api/leaves/${d}`)).status()).toBe(403)
  expect((await me.delete(`/api/leaves/${d}`)).status()).toBe(200)
  await bob.dispose()
  const hist = await (await admin.get(`/api/leaves/history/${w.id}`)).json()
  for (const id of [a, b, c, d]) expect(hist.find((x) => x.id === id)?.status).toBe('cancelled')
  await me.dispose()
})

// ─────────────────────────────────────────────────────────────── SAL-10/11/12 the calculator

async function calcRun(page, structureId, state) {
  await page.getByTestId('ss-tab-calculator').click()
  await page.locator('#calc-structure').selectOption(String(structureId))
  await page.getByTestId('calc-amount').fill('600000')
  await page.locator('#calc-state').fill(state)
  await page.getByTestId('calc-run').click()
  await expect(page.getByTestId('breakup-ctc')).toContainText('6,00,000')
}
const staffId = async () => (await (await admin.get('/api/salary/structures')).json()).find((s) => /^Staff/.test(s.name)).id

test('SAL-12: the state code MH is Maharashtra (professional tax worked out, no warning)', async ({ page, loginAs }) => {
  const sid = await staffId()
  const api = await (await admin.post('/api/salary/calculator', { data: { structure_id: sid, ctc_annual: 600000, state: 'MH' } })).json()
  expect(api.state).toBe('Maharashtra')
  expect(api.take_home.pt).toBeGreaterThan(0)
  expect(api.warnings.join(' ')).not.toContain('Unknown state')
  expect(api.pf_ceiling).toBe(25000)                                  // SAL-11: from 17 Sep 2026

  await loginAs('admin', '/salary-structures')
  await calcRun(page, sid, 'MH')
  const pt = page.getByTestId('salary-takehome').locator('div', { hasText: 'Professional tax' }).last()
  await expect(pt).not.toContainText('₹0')
  await expect(page.getByTestId('calc-result')).not.toContainText('Unknown state')
})

test('SAL-11/12: the calculator shows the state and the PF ceiling it used', async ({ page, loginAs }) => {
  await loginAs('admin', '/salary-structures')
  await calcRun(page, await staffId(), 'MH')
  const basis = page.getByTestId('calc-basis')
  await expect(basis).toContainText('Maharashtra')
  await expect(basis).toContainText('25,000')
})

test('SAL-12: an unknown state warns instead of a silent PT 0', async ({ page, loginAs }) => {
  await loginAs('admin', '/salary-structures')
  await calcRun(page, await staffId(), 'Atlantis')
  await expect(page.getByTestId('calc-warnings')).toContainText("Unknown state 'Atlantis'")
})

test('SAL-10: a structure with no employer lines notes that the whole CTC is gross', async ({ page, loginAs }) => {
  const r = await admin.post('/api/salary/structures', { data: { name: `QA39 No employer ${TAG}`, components: [
    { code: 'basic', label: 'Basic', kind: 'earning', calc: 'pct_ctc', value: 50, pf: true, esi: true, wage: true, by_day: true },
    { code: 'special', label: 'Special', kind: 'earning', calc: 'balance', value: 0, pf: false, esi: true, wage: false, by_day: true },
  ] } })
  expect(r.status(), await r.text()).toBe(201)
  const s = await r.json()
  made.structures.push(s.id)
  await loginAs('admin', '/salary-structures')
  await calcRun(page, s.id, '')
  await expect(page.getByTestId('calc-warnings')).toContainText('whole CTC is gross')
  await expect(page.getByTestId('breakup-gross')).toContainText('50,000')         // 6 lakh / 12, all of it gross
})

// ─────────────────────────────────────────────────────────────── BUG-05/06 GPS trail

test('BUG-05/06: a GPS batch with only future or impossible points is a 422; a mixed batch is 200 with counts', async () => {
  const w = await person('Rider')
  expect((await admin.put(`/api/field/staff/${w.id}`, { data: { enabled: true } })).status()).toBe(200)
  made.field.push(w.id)
  const me = await apiAs(w.creds)
  const v = (await (await me.get('/api/field/me')).json()).consent_version
  expect((await me.post('/api/field/consent', { data: { version: v, lang: 'en' } })).status()).toBe(200)
  const at = (mins) => new Date(Date.now() + mins * 60_000).toISOString()
  const pt = (o) => ({ lat: 17.4474, lng: 78.3762, accuracy: 10, ...o })

  let r = await me.post('/api/field/points', { data: { points: [pt({ captured_at: at(24 * 60) }), pt({ captured_at: at(48 * 60) })] } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('points')
  r = await me.post('/api/field/points', { data: { points: [pt({ lat: 95, captured_at: at(0) }), pt({ lat: 0, lng: 0, captured_at: at(0) })] } })
  expect(r.status(), await r.text()).toBe(422)
  r = await me.post('/api/field/points', { data: { points: [pt({ captured_at: at(24 * 60) }), pt({ captured_at: at(-30 * 24 * 60) })] } })
  expect(r.status(), await r.text()).toBe(200)
  const got = await r.json()
  expect(got.kept).toBe(0)
  expect(got.dropped.future).toBe(1)
  expect(Object.keys(got.dropped).length).toBe(2)
  expect(Number(dbValue(`select count(*) from location_points where employee_id=${w.id}`))).toBe(0)
  await me.dispose()
})

// ─────────────────────────────────────────────────────────────── the B list

test('BUG-33: a course with 0 attempts is refused (form and server)', async ({ page, loginAs }) => {
  await loginAs('admin', '/learning/admin/courses/new')
  await page.getByTestId('lc-title').fill(`QA39 Course ${TAG}`)
  await page.locator('#lc-att').fill('0')
  await page.getByTestId('lc-save').click()
  await expect(page.locator('#lc-att')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#lc-att-error')).toHaveText('1 or more')

  const items = [{ kind: 'text', title: 'Read', body: 'Wear your helmet.' },
    { kind: 'question', body: 'Helmet?', q_kind: 'single', options: ['Yes', 'No'], answer: [0] }]
  for (const bad of [{ max_attempts: 0 }, { pass_mark: 0 }]) {
    const r = await admin.post('/api/learning/admin/courses', { data: { title: `QA39 Course ${TAG}`, items, ...bad } })
    expect(r.status(), JSON.stringify(bad)).toBe(422)
    expect(await fields(r)).toContain(Object.keys(bad)[0])
  }
})

test('BUG-23/24: one spouse in the family register; a child over 25 is refused', async ({ page, loginAs }) => {
  const w = await person('Family')
  await loginAs(w.creds, '/benefits')
  const fam = page.getByTestId('my-family')
  await fam.getByTestId('my-family-add').click()
  await page.getByTestId('my-family-name').fill('Meena Rao')
  await page.getByTestId('my-family-relation').selectOption('spouse')
  await page.getByTestId('my-family-save').click()
  await expect(page.getByTestId('my-family-list')).toContainText('Meena Rao')

  await fam.getByTestId('my-family-add').click()
  await page.getByTestId('my-family-name').fill('Second Spouse')
  await page.getByTestId('my-family-relation').selectOption('spouse')
  await page.getByTestId('my-family-save').click()
  await expect(page.getByTestId('my-family-relation')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.getByTestId('my-family-form')).toContainText('You have a spouse listed already')

  const me = await apiAs(w.creds)
  let r = await me.post('/api/benefits/me/dependants', { data: { name: 'Second Spouse', relation: 'spouse' } })
  expect(r.status(), await r.text()).toBe(422)
  const old = new Date(); old.setFullYear(old.getFullYear() - 30)
  r = await me.post('/api/benefits/me/dependants', { data: { name: 'Grown Son', relation: 'child', date_of_birth: iso(old) } })
  expect(r.status(), await r.text()).toBe(422)
  await me.dispose()
})

test('BUG-27: a key result\'s progress changes only by a check-in', async () => {
  const w = await worker()
  const me = await apiAs(w.creds)
  const r = await me.post('/api/okrs', { data: { title: `Fewer rejects ${TAG}`, level: 'personal', period: 'Q1 2027',
    key_results: [{ title: 'Rejects fixed', target_value: 10 }] } })
  expect(r.status(), await r.text()).toBe(201)
  const o = await r.json()
  made.objectives.push([admin, o.id])
  const kr = o.key_results[0]
  const bad = await me.put(`/api/okrs/key-results/${kr.id}`, { data: { current_value: 5 } })
  expect(bad.status(), await bad.text()).toBe(422)
  expect(await detailText(bad)).toContain('check-in')
  const ci = await me.post(`/api/okrs/${o.id}/checkins`, { data: { updates: [{ goal_id: kr.id, current_value: 5 }], confidence: 'on_track' } })
  expect(ci.status(), await ci.text()).toBe(201)
  await me.dispose()
})

async function team() {
  if (memo.team) return memo.team
  const boss = await person('Lead', { role: 'manager' })
  const stand = await person('Standin', { role: 'manager' })
  const r1 = await person('Report One', { reporting_manager_id: boss.id })
  const r2 = await person('Report Two', { reporting_manager_id: boss.id })
  memo.team = { boss, stand, r1, r2 }
  return memo.team
}

test('BUG-28/29: overlapping 1:1s and 0-minute 1:1s are refused', async () => {
  const { boss, r1, r2 } = await team()
  const lead = await apiAs(boss.creds)
  const at = (h, m) => `${ahead(3)}T${pad(h)}:${pad(m)}:00`
  let r = await lead.post('/api/one-on-ones', { data: { report_id: r1.id, scheduled_at: at(10, 0), duration_minutes: 0 } })
  expect(r.status(), await r.text()).toBe(422)
  r = await lead.post('/api/one-on-ones', { data: { report_id: r1.id, scheduled_at: at(10, 0), duration_minutes: 30 } })
  expect(r.status(), await r.text()).toBe(201)
  made.one.push([lead, (await r.json()).id])
  r = await lead.post('/api/one-on-ones', { data: { report_id: r2.id, scheduled_at: at(10, 15), duration_minutes: 30 } })
  expect(r.status(), await r.text()).toBe(409)
  r = await lead.post('/api/one-on-ones', { data: { report_id: r2.id, scheduled_at: at(10, 30), duration_minutes: 30 } })
  expect(r.status(), await r.text()).toBe(201)
  made.one.push([lead, (await r.json()).id])
})

test('BUG-44: an overlapping approval stand-in is refused', async () => {
  const { boss, stand } = await team()
  const r = await admin.post('/api/workflow/delegations', { data: { delegator_id: boss.id, delegate_id: stand.id, start_date: ahead(1), end_date: ahead(6) } })
  expect(r.status(), await r.text()).toBe(201)
  made.delegations.push((await r.json()).id)
  const again = await admin.post('/api/workflow/delegations', { data: { delegator_id: boss.id, delegate_id: stand.id, start_date: ahead(4), end_date: ahead(10) } })
  expect(again.status(), await again.text()).toBe(409)
  const later = await admin.post('/api/workflow/delegations', { data: { delegator_id: boss.id, delegate_id: stand.id, start_date: ahead(7), end_date: ahead(10) } })
  expect(later.status(), await later.text()).toBe(201)
  made.delegations.push((await later.json()).id)
})

test('BUG-31: an award for a month far from today is refused', async () => {
  const locs = await (await admin.get('/api/locations')).json()
  const loc = (Array.isArray(locs) ? locs : locs.items || [])[0]
  expect(loc, 'a site').toBeTruthy()
  const d = new Date(); d.setDate(1)
  for (const months of [4, -3]) {
    const x = new Date(d); x.setMonth(x.getMonth() + months)
    const r = await admin.post('/api/awards', { data: { location_id: loc.id, period: `${x.getFullYear()}-${pad(x.getMonth() + 1)}` } })
    expect(r.status(), await r.text()).toBe(422)
    expect(await fields(r)).toContain('period')
  }
})

test('BUG-41: overtime more than 31 days ahead is refused (form and server)', async ({ page, loginAs }) => {
  const w = await worker()
  const me = await apiAs(w.creds)
  const r = await me.post('/api/overtime', { data: { date: ahead(40), hours: 2, reason: 'Order due' } })
  expect(r.status(), await r.text()).toBe(400)
  expect((await r.json()).detail).toContain('31 days')
  await me.dispose()

  await loginAs(w.creds, '/attendance')
  const box = page.getByTestId('my-overtime')
  await box.getByRole('button', { name: 'Request Overtime' }).click()
  await page.locator('#myot-date').fill(ahead(40))
  await box.getByTestId('ot-request').locator('button[class*="btn-primary"]').click()
  await expect(page.locator('#myot-date')).toHaveAttribute('aria-invalid', 'true')
})

test('BUG-42: a payee with an unknown field or a bad GSTIN is refused', async () => {
  let r = await admin.post('/api/payees', { data: { name: `Ravi ${TAG}`, nickname: 'R' } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('nickname')
  r = await admin.post('/api/payees', { data: { name: `Ravi ${TAG}`, gstin: 'BAD' } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('gstin')
})

test('BUG-40: a material pass with quantity 0 is refused (form and server)', async ({ page, loginAs }) => {
  await loginAs('alice', '/gate?tab=material')
  const form = page.getByTestId('gate-material-form')
  await form.getByTestId('gate-mkind-non_returnable').check()
  await form.getByTestId('gate-m-purpose').fill('Scrap sale')
  await form.locator('#gm-d-0').fill('Scrap steel')
  await form.locator('#gm-q-0').fill('0')
  await form.getByTestId('gate-m-send').click()
  await expect(form.locator('#gm-q-0')).toHaveAttribute('aria-invalid', 'true')
  await expect(form.locator('#gm-q-0-error')).toHaveText('More than 0')

  const alice = await apiAs('alice')
  const r = await alice.post('/api/gate/material', { data: { kind: 'non_returnable', purpose: 'Scrap sale', items: [{ description: 'Scrap', qty: 0 }] } })
  expect(r.status(), await r.text()).toBe(422)
  expect(JSON.stringify((await r.json()).detail)).toContain('qty')
  await alice.dispose()
})

test('BUG-38: a pay revision more than a year ahead is refused', async () => {
  const r = await admin.post('/api/pay-revisions', { data: { name: `QA39 Increment ${TAG}`, budget_kind: 'percent', budget_value: 5, effective_date: ahead(400) } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('effective_date')
})
