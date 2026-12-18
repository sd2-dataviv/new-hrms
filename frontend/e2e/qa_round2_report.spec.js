// The tester's QA round 2 report (8 Dec 2026, 962 scenarios on 5195): the 50 logged failures, checked again
// after the 37 and 39 fixes. One test per scenario ID, through the API as the tester did it. Own people and
// records (TAG), switched off or removed after; the demo and QAE2E people are left alone.
import { test, expect, apiAs, dbValue, ensureDepartment } from './fixtures.js'

const TAG = `QR2${Math.random().toString(36).slice(2, 7)}`
const DEPT = `QAR2 ${TAG}`
const PW = 'Welcome@123'
const pad = (n) => String(n).padStart(2, '0')
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const ahead = (days) => { const d = new Date(); d.setDate(d.getDate() + days); return iso(d) }
const TODAY = ahead(0)
let admin
let deptId
let seq = 0
const made = { people: [], policies: [], agreements: [], templates: [], courses: [], objectives: [], one: [],
  delegations: [], field: [], surveys: [], payees: [], bills: [], changes: [], payroll: [] }
const memo = {}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  const all = (await (await admin.get('/api/departments')).json()).departments
  deptId = all.find((d) => d.name === DEPT)?.id
})

test.afterAll(async () => {
  const quiet = async (p) => { try { await p } catch { /* clean-up only */ } }
  for (const id of made.policies) await quiet(admin.delete(`/api/hr-policies/${id}`))
  for (const id of made.agreements) {
    const r = await (await admin.get(`/api/agreements/${id}`)).json().catch(() => ({}))
    if (r.status === 'draft') await quiet(admin.delete(`/api/agreements/${id}`))
    else if (['sent', 'partly_signed'].includes(r.status)) await quiet(admin.post(`/api/agreements/${id}/cancel`, { data: { reason: 'test clean-up' } }))
  }
  for (const id of made.templates) await quiet(admin.put(`/api/agreements/templates/${id}`, { data: { is_active: false } }))
  for (const id of made.courses) await quiet(admin.delete(`/api/learning/admin/courses/${id}`))
  for (const [ctx, id] of made.objectives) await quiet(ctx.delete(`/api/okrs/${id}`))
  for (const [ctx, id] of made.one) await quiet(ctx.post(`/api/one-on-ones/${id}/cancel`, { data: { reason: 'E2E clean-up' } }))
  for (const id of made.delegations) await quiet(admin.delete(`/api/workflow/delegations/${id}`))
  for (const id of made.field) await quiet(admin.put(`/api/field/staff/${id}`, { data: { enabled: false } }))
  for (const id of made.surveys) await quiet(admin.post(`/api/surveys/admin/${id}/close`, { data: { stop_repeat: true } }))
  for (const id of made.bills) await quiet(admin.post(`/api/payees/bills/${id}/cancel`, { data: { reason: 'test clean-up' } }))
  for (const id of made.payees) await quiet(admin.put(`/api/payees/${id}`, { data: { is_active: false } }))
  for (const id of made.changes) await quiet(admin.post(`/api/job-changes/${id}/cancel`))
  for (const id of made.payroll) { try { dbValue(`delete from payroll_records where employee_id = ${id} and status <> 'final'`) } catch { /* kept */ } }
  for (const id of made.people) await quiet(admin.put(`/api/employees/${id}`, { data: { is_active: false } }))
  if (deptId) await quiet(admin.delete(`/api/departments/${deptId}`))
  await admin.dispose()
})

/** A person of our own (an employee at Pune unless given), with sign-in details in .creds. */
async function person(label, extra = {}) {
  const n = ++seq
  const email = `qr2.${label.toLowerCase().replace(/\W+/g, '')}.${TAG.toLowerCase()}.${n}@company.com`
  const r = await admin.post('/api/employees', { data: {
    name: `${label} ${TAG}`, email, password: PW, role: 'employee', designation: 'Operator', department: DEPT,
    location_id: 1, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const e = await r.json()
  made.people.push(e.id)
  return { ...e, creds: { email, password: PW } }
}
const worker = async () => (memo.worker ||= await person('Worker'))

/** The field names of a 422 (pydantic or the app's own detail lists). */
const fields = async (res) => {
  const d = (await res.json()).detail
  return Array.isArray(d) ? d.map((x) => (x.loc || []).at(-1)) : []
}
const detailText = async (res) => JSON.stringify((await res.json()).detail)

// Weekdays next year, a different one each call (leave can be booked to the end of next year)
let nextDay = null
function nextYearWeekday() {
  if (!nextDay) nextDay = new Date(new Date().getFullYear() + 1, 2 + Math.floor(Math.random() * 6), 1 + Math.floor(Math.random() * 20))
  do nextDay.setDate(nextDay.getDate() + 1)
  while ([0, 6].includes(nextDay.getDay()))
  return iso(nextDay)
}

// ═══════════════════════════════════════════════════════════════ critical and high

test('SAL-27 a structure from 2027-01 keeps today\'s monthly salary; re-assigning it does not compound', async () => {
  const p = await person('Salary', { monthly_salary: 25000 })
  const staff = (await (await admin.get('/api/salary/structures')).json()).find((s) => /^Staff/.test(s.name))
  expect(staff, 'the Staff starter structure').toBeTruthy()
  const assign = () => admin.put(`/api/salary/employees/${p.id}/structure`, { data: { structure_id: staff.id, from_month: '2027-01' } })
  const live = () => JSON.parse(dbValue(`select coalesce(json_agg(json_build_object('eff', effective_date, 'after', after)
    order by id), '[]') from job_changes where employee_id = ${p.id} and source = 'structure' and status = 'approved'`))

  let r = await assign()
  expect(r.status(), await r.text()).toBe(200)
  expect((await r.json()).monthly_salary).toBe(25000)
  expect((await (await admin.get(`/api/employees/${p.id}`)).json()).monthly_salary).toBe(25000)
  const first = live()
  expect(first).toHaveLength(1)                                     // scheduled (approved) for its date
  expect(first[0].eff).toBe('2027-01-01')
  expect(first[0].after.monthly_salary).toBe(35000)                // the 1.4 step, from 25,000

  r = await assign()
  expect(r.status(), await r.text()).toBe(200)
  const second = live()
  expect(second).toHaveLength(1)
  expect(second[0].after.monthly_salary).toBe(35000)               // not 49,000
  expect((await (await admin.get(`/api/employees/${p.id}`)).json()).monthly_salary).toBe(25000)
})

test('ATT-01 days HR logged with 480 active minutes are present in the monthly report', async () => {
  const p = await person('Attend', { join_date: '2026-11-02' })
  const days = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05', '2026-12-07']   // Sun 6th off
  for (const d of days) {
    const r = await admin.post('/api/attendance/log', { data: { employee_id: p.id, date: d, active_minutes: 480 } })
    expect(r.status(), `${d}: ${await r.text()}`).toBe(200)
  }
  const rep = await admin.get(`/api/attendance/monthly-report/${p.id}?month=12&year=2026`)
  expect(rep.status(), await rep.text()).toBe(200)
  const m = await rep.json()
  expect(m.present_days).toBe(6)
  let gone = 0                                                       // working days after the 7th that have gone by
  for (let d = new Date(2026, 11, 8); d <= new Date() && d.getMonth() === 11; d.setDate(d.getDate() + 1)) if (d.getDay() !== 0) gone += 1
  expect(m.absent_days).toBeLessThanOrEqual(gone)
  const me = await apiAs(p.creds)
  const mine = await (await me.get('/api/analytics/me/attendance?month=12&year=2026')).json()
  expect(mine.days.map((d) => `${d.date}:${d.status}`)).toEqual(days.map((d) => `${d}:present`))
  // the advance counts at least these days (6 + the Sunday off); a day the site's camera was down is paid too (47 A)
  const adv = await (await me.get('/api/advances/me')).json()
  if (adv.earned) expect.soft(adv.earned.paid_days).toBeGreaterThanOrEqual(7)
  await me.dispose()
})

async function importCheck(csv) {
  const r = await admin.post('/api/imports/employees/check', { multipart: { file: { name: 'people.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) } } })
  expect(r.status(), await r.text()).toBe(200)
  return r.json()
}

test('IMP-06 an import row with a new code and an existing person\'s email: a row error, unless the name matches', async () => {
  const asha = await person('Asha')                                  // no employee code
  const code = `K${TAG}`.toUpperCase()
  const coded = await person('Coded', { employee_code: code })
  let out = await importCheck(`employee_code,name,email\nN${TAG}1,QA Import Dup ${TAG},${asha.creds.email}\n`)
  expect(out.updates).toBe(0)
  expect(out.errors.map((e) => e.message)).toContain(`Belongs to ${asha.name}, who has no employee code: the name differs`)

  out = await importCheck(`employee_code,name,email\nN${TAG}2,QA Import Dup ${TAG},${coded.creds.email}\n`)
  expect(out.updates).toBe(0)
  expect(out.errors.map((e) => e.message)).toContain(`Belongs to ${coded.name} (code ${code})`)

  // the same name (case and spaces aside): an update that gives the code, with a warning
  out = await importCheck(`employee_code,name,email\nN${TAG}3,asha  ${TAG.toLowerCase()},${asha.creds.email}\n`)
  expect(out.errors).toEqual([])
  expect(out.updates).toBe(1)
  expect(out.warnings.map((w) => w.message).join(' ')).toContain(`gets the code N${TAG.toUpperCase()}3`)
})

test('IMP-10 an import name =HYPERLINK(...) is a row error', async () => {
  const out = await importCheck(`employee_code,name\nH${TAG}1,"=HYPERLINK(""http://evil.example"")"\n`)
  expect(out.ok_rows).toBe(0)
  expect(out.errors.map((e) => `${e.row}:${e.column}`)).toContain('2:Name')
})

test('IMP-07 an import joining date in 2099 is flagged', async () => {
  const out = await importCheck(`employee_code,name,join_date\nJ${TAG}1,Late Joiner ${TAG},2099-01-01\n`)
  expect(out.ok_rows).toBe(0)
  expect(out.errors.map((e) => `${e.row}:${e.column}`)).toContain('2:Joining date')
})

async function rider() {
  if (memo.rider) return memo.rider
  const w = await person('Rider')
  expect((await admin.put(`/api/field/staff/${w.id}`, { data: { enabled: true } })).status()).toBe(200)
  made.field.push(w.id)
  const me = await apiAs(w.creds)
  const v = (await (await me.get('/api/field/me')).json()).consent_version
  expect((await me.post('/api/field/consent', { data: { version: v, lang: 'en' } })).status()).toBe(200)
  await me.dispose()
  memo.rider = w
  return w
}
const gps = (o) => ({ lat: 17.4474, lng: 78.3762, accuracy: 10, captured_at: new Date().toISOString(), ...o })
const pointsOf = (id) => Number(dbValue(`select count(*) from location_points where employee_id = ${id}`))

test('FS-03 a GPS batch with only latitude 200 is a 422 and nothing is stored', async () => {
  const w = await rider()
  const me = await apiAs(w.creds)
  const r = await me.post('/api/field/points', { data: { points: [gps({ lat: 200 })] } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('points')
  expect(pointsOf(w.id)).toBe(0)
  await me.dispose()
})

test('FS-06 a GPS batch with only a point dated 2030 is a 422 and nothing is stored', async () => {
  const w = await rider()
  const me = await apiAs(w.creds)
  const r = await me.post('/api/field/points', { data: { points: [gps({ captured_at: '2030-01-15T10:00:00Z' })] } })
  expect(r.status(), await r.text()).toBe(422)
  expect(pointsOf(w.id)).toBe(0)
  await me.dispose()
})

async function policy(name, description) {
  const r = await admin.post('/api/hr-policies', { data: { policy_name: name, category: 'conduct', description } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.policies.push(p.id)
  return p
}

test('POL-06 a new (unpublished) policy is hidden from employees', async () => {
  const d = await policy(`QR2 Draft ${TAG}`, 'Not ready: staff must not see this yet.')
  const me = await apiAs((await worker()).creds)
  expect((await (await me.get('/api/hr-policies')).json()).map((x) => x.id)).not.toContain(d.id)
  expect((await me.get(`/api/vault/policies/${d.id}`)).status()).toBe(404)
  await me.dispose()
  expect((await (await admin.get('/api/hr-policies')).json()).map((x) => x.id)).toContain(d.id)   // HR sees drafts
})

test('POL-11 editing a published policy\'s text bumps its version', async () => {
  const p = await policy(`QR2 Helmets ${TAG}`, 'Wear a helmet on the shop floor.')
  const pub = await admin.post(`/api/vault/policies/${p.id}/publish`, { data: { require_ack: false } })
  expect(pub.status(), await pub.text()).toBe(200)
  const e = await admin.put(`/api/hr-policies/${p.id}`, { data: { description: 'Wear a helmet and safety shoes on the shop floor.' } })
  expect(e.status(), await e.text()).toBe(200)
  expect((await e.json()).version).toBe(2)
  const me = await apiAs((await worker()).creds)
  const seen = await (await me.get(`/api/vault/policies/${p.id}`)).json()
  expect(seen.version).toBe(2)
  await me.dispose()
})

test('INTG-04 a webhook to http://10.0.0.5/hook is refused (private network)', async () => {
  const r = await admin.post('/api/integrations/webhooks', { data: { name: `Private ${TAG}`, url: 'http://10.0.0.5/hook', events: ['employee.created'] } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await detailText(r)).toContain('private network')
})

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

test('AG-10 a signer can\'t decline without a reason of 3+ characters', async () => {
  const w = await person('Signer')
  const up = await admin.post('/api/agreements/pdf', { multipart: {
    file: { name: 'contract.pdf', mimeType: 'application/pdf', buffer: tinyPdf(`Contract ${TAG}`) }, title: `Contract ${TAG}`, kind: 'contract' } })
  expect(up.status(), await up.text()).toBe(201)
  const id = (await up.json()).id
  made.agreements.push(id)
  expect((await admin.put(`/api/agreements/${id}`, { data: { signers: [{ party: 'employee', role: 'signer', employee_id: w.id }] } })).status()).toBe(200)
  const sent = await admin.post(`/api/agreements/${id}/send`)
  expect(sent.status(), await sent.text()).toBe(200)
  const sid = (await (await admin.get(`/api/agreements/${id}`)).json()).signers[0].id
  const me = await apiAs(w.creds)
  const empty = await me.post(`/api/agreements/mine/${sid}/decline`, { data: {} })
  expect(empty.status(), await empty.text()).toBe(422)
  for (const reason of ['', '   ', 'no']) {
    const r = await me.post(`/api/agreements/mine/${sid}/decline`, { data: { reason } })
    expect(r.status(), JSON.stringify(reason)).toBe(422)
  }
  expect((await (await admin.get(`/api/agreements/${id}`)).json()).status).toBe('sent')
  const ok = await me.post(`/api/agreements/mine/${sid}/decline`, { data: { reason: 'The notice period is wrong' } })
  expect(ok.status(), await ok.text()).toBe(200)
  expect((await (await admin.get(`/api/agreements/${id}`)).json()).status).toBe('declined')
  await me.dispose()
})

// ═══════════════════════════════════════════════════════════════ round 1, re-checked

test('R1-1 the owner withdraws a pending leave by PUT /cancel, POST /cancel, POST /withdraw and DELETE', async () => {
  const w = await worker()
  const me = await apiAs(w.creds)
  const book = (d) => me.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: d, end_date: d, reason: `QR2 ${TAG}` } })
  const ask = async () => {
    let r = await book(nextYearWeekday())
    // 42: next year has no holidays yet: a weekday left this year instead
    if (r.status() === 400 && (await r.text()).includes("holidays aren't set up")) {
      for (let d = new Date(Date.now() + 2 * 86400000); d.getFullYear() === new Date().getFullYear() && r.status() !== 201; d.setDate(d.getDate() + 1)) {
        if (![0, 6].includes(d.getDay())) r = await book(iso(d))
      }
    }
    expect(r.status(), await r.text()).toBe(201)
    return (await r.json()).id
  }
  const ways = [(id) => me.put(`/api/leaves/${id}/cancel`, { data: {} }), (id) => me.post(`/api/leaves/${id}/cancel`, { data: {} }),
    (id) => me.post(`/api/leaves/${id}/withdraw`, { data: {} }), (id) => me.delete(`/api/leaves/${id}`)]
  const ids = []
  for (const way of ways) {
    const id = await ask()
    const r = await way(id)
    expect(r.status(), await r.text()).toBe(200)
    expect((await r.json()).status).toBe('cancelled')
    ids.push(id)
  }
  const hist = await (await admin.get(`/api/leaves/history/${w.id}`)).json()
  for (const id of ids) expect(hist.find((x) => x.id === id)?.status).toBe('cancelled')
  await me.dispose()
})

test('R1-2 HR Log Attendance refuses check-out before check-in, -50 active minutes and a March 2027 date', async () => {
  const p = memo.logp ||= await person('Logday', { join_date: '2026-11-02' })
  const day = '2026-12-02'
  const log = (extra) => admin.post('/api/attendance/log', { data: { employee_id: p.id, date: day, ...extra } })
  let r = await log({ login_time: `${day}T18:00:00`, logout_time: `${day}T09:00:00` })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('logout_time')
  r = await log({ login_time: `${day}T09:00:00`, logout_time: `${day}T18:00:00`, active_minutes: -50 })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('active_minutes')
  r = await admin.post('/api/attendance/log', { data: { employee_id: p.id, date: '2027-03-10', login_time: '2027-03-10T09:00:00', logout_time: '2027-03-10T18:00:00' } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await detailText(r)).toContain('future')
  expect(dbValue(`select count(*) from attendance_logs where employee_id = ${p.id}`)).toBe('0')
})

test('R1-3 a manager set to report to their own report is refused (422)', async () => {
  const one = await person('Mgr One', { role: 'manager' })
  const two = await person('Mgr Two', { role: 'manager', reporting_manager_id: one.id })
  const r = await admin.put(`/api/employees/${one.id}`, { data: { reporting_manager_id: two.id } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('reporting_manager_id')
  expect((await (await admin.get(`/api/employees/${one.id}`)).json()).reporting_manager_id).toBeNull()
})

test('R1-4 an employee edit is in the audit log as employee_updated with the field changes', async () => {
  const p = memo.edit ||= await person('Editme')
  const r = await admin.put(`/api/employees/${p.id}`, { data: { designation: `Fitter ${TAG}` } })
  expect(r.status(), await r.text()).toBe(200)
  const audit = JSON.parse(dbValue(`select details from audit_logs where action = 'employee_updated' and resource_id = '${p.id}' order by id desc limit 1`))
  expect(audit.changes.designation).toEqual({ from: 'Operator', to: `Fitter ${TAG}` })
})

test('R1-5 a second edit with the same (stale) version is refused: 412 Precondition Failed, not saved', async () => {
  const p = memo.edit ||= await person('Editme')
  const { version } = await (await admin.get(`/api/employees/${p.id}`)).json()
  const a = await admin.put(`/api/employees/${p.id}`, { data: { designation: `Turner ${TAG}`, version } })
  expect(a.status(), await a.text()).toBe(200)
  const b = await admin.put(`/api/employees/${p.id}`, { data: { designation: `Welder ${TAG}`, version } })
  expect(b.status(), await b.text()).toBe(412)                     // the tester expected 409; 412 is the right code
  expect((await (await admin.get(`/api/employees/${p.id}`)).json()).designation).toBe(`Turner ${TAG}`)
})

test('R1-6 a payslip with a negative net pay is not finalised', async () => {
  const p = await person('Payneg', { join_date: '2026-06-01', monthly_salary: 20000 })
  made.payroll.push(p.id)
  const logged = await admin.post('/api/attendance/log', { data: { employee_id: p.id, date: '2026-07-01',
    login_time: '2026-07-01T09:00:00', logout_time: '2026-07-01T18:00:00' } })
  expect(logged.status(), await logged.text()).toBe(200)
  const c = await admin.post(`/api/payroll/compute/${p.id}/7/2026`, { data: {} })
  expect(c.status(), await c.text()).toBe(200)
  const rec = await c.json()
  expect(rec.net_salary).toBeGreaterThanOrEqual(0)
  dbValue(`update payroll_records set net_salary = -500 where id = ${rec.id}`)
  const fin = await admin.post('/api/payroll/finalise', { data: { record_ids: [rec.id] } })
  expect(fin.status(), await fin.text()).toBe(409)
  expect(await fin.text()).toContain('Net pay is negative')
  expect(dbValue(`select status from payroll_records where id = ${rec.id}`)).not.toBe('final')
})

// ═══════════════════════════════════════════════════════════════ medium and low: learning

const ITEMS = [{ kind: 'text', title: 'Read', body: 'Wear your helmet.' },
  { kind: 'question', body: 'Helmet?', q_kind: 'single', options: ['Yes', 'No'], answer: [0] }]

async function course() {
  if (memo.course) return memo.course
  const r = await admin.post('/api/learning/admin/courses', { data: { title: `QR2 Course ${TAG}`, items: ITEMS } })
  expect(r.status(), await r.text()).toBe(201)
  memo.course = await r.json()
  made.courses.push(memo.course.id)
  return memo.course
}

async function myAssignment() {
  if (memo.assignment) return memo.assignment
  const c = await course()
  const w = await worker()
  const a = await admin.post('/api/learning/assign', { data: { course_id: c.id, employee_ids: [w.id] } })
  expect(a.status(), await a.text()).toBe(200)
  expect((await a.json()).assigned).toBe(1)
  const me = await apiAs(w.creds)
  const row = (await (await me.get('/api/learning/me')).json()).due.find((x) => x.course_id === c.id)
  expect(row, 'the course on My Learning').toBeTruthy()
  memo.assignment = { me, aid: row.id }
  return memo.assignment
}

test('LRN-25 the quiz can\'t be taken before the lessons are opened', async () => {
  const { me, aid } = await myAssignment()
  const play = await (await me.get(`/api/learning/assignments/${aid}`)).json()
  const q = play.items.find((x) => x.kind === 'question')
  const r = await me.post(`/api/learning/assignments/${aid}/quiz`, { data: { answers: { [q.id]: [0] } } })
  expect(r.status(), await r.text()).toBe(409)
  expect(await r.text()).toContain('Go through all the lessons')
  expect((await (await me.get(`/api/learning/assignments/${aid}`)).json()).attempts || 0).toBe(0)
})

test('LRN-34 an empty answer sheet does not use an attempt', async () => {
  const { me, aid } = await myAssignment()
  const play = await (await me.get(`/api/learning/assignments/${aid}`)).json()
  for (const it of play.items.filter((x) => x.kind !== 'question')) {
    expect((await me.post(`/api/learning/assignments/${aid}/seen`, { data: { item_id: it.id } })).status()).toBe(200)
  }
  const r = await me.post(`/api/learning/assignments/${aid}/quiz`, { data: { answers: {} } })
  expect(r.status(), await r.text()).toBe(422)
  const after = await (await me.get(`/api/learning/assignments/${aid}`)).json()
  expect(after.attempts || 0).toBe(0)
  expect(after.attempts_left).toBe(3)
})

test('LRN-46 a classroom session in 2020 is refused', async () => {
  const c = await course()
  const r = await admin.post('/api/learning/admin/sessions', { data: { course_id: c.id, trainer_name: 'Outside', starts_at: '2020-03-10T09:00', minutes: 60 } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('starts_at')
})

test('LRN-44 a 0-minute session is refused', async () => {
  const c = await course()
  const r = await admin.post('/api/learning/admin/sessions', { data: { course_id: c.id, trainer_name: 'Outside', starts_at: `${ahead(5)}T09:00`, minutes: 0 } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('minutes')
})

test('LRN-05 max attempts 0 is refused, not turned into 3', async () => {
  const r = await admin.post('/api/learning/admin/courses', { data: { title: `QR2 Zero ${TAG}`, items: ITEMS, max_attempts: 0 } })
  if (r.status() === 201) made.courses.push((await r.json()).id)
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('max_attempts')
})

test('LRN-19 assigning a course to an unknown employee is a 422 that names them', async () => {
  const c = await course()
  const r = await admin.post('/api/learning/assign', { data: { course_id: c.id, employee_ids: [99999999] } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await detailText(r)).toContain('99999999')
})

// ═══════════════════════════════════════════════════════════════ probation, entity, internships, family

test('PRB-01 a person added directly starts probation with an end date (the 180-day policy)', async () => {
  const p = await person('Newhire')
  const e = await (await admin.get(`/api/employees/${p.id}`)).json()
  expect(e.employment_status).toBe('probation')
  expect(e.probation_end).toBeTruthy()
  const joined = e.join_date ? String(e.join_date).slice(0, 10) : TODAY          // no joining date given: today
  const days = Math.round((new Date(e.probation_end) - new Date(joined)) / 86_400_000)
  expect(days).toBe(180)
})

test('PRB-03 starting a probation whose end date has already passed is refused with the reason', async () => {
  const p = await person('Oldhand', { join_date: '2025-01-06' })
  expect((await (await admin.get(`/api/employees/${p.id}`)).json()).employment_status).not.toBe('probation')
  const r = await admin.post(`/api/probation/employees/${p.id}/start`, { data: {} })
  expect(r.status(), await r.text()).toBe(422)
  expect(await r.text()).toContain('would already have ended')
})

test('ORG-08 entity PAN "123", GSTIN "BADGST" and TAN "x" are refused', async () => {
  const ents = await (await admin.get('/api/org/entities')).json()
  const ent = (Array.isArray(ents) ? ents : ents.entities || ents.items).find((e) => e.is_default) || ents[0]
  const before = JSON.stringify(ent.registration || {})
  for (const reg of [{ PAN: '123' }, { GSTIN: 'BADGST' }, { TAN: 'x' }]) {
    const r = await admin.put(`/api/org/entities/${ent.id}`, { data: { registration: reg } })
    expect(r.status(), JSON.stringify(reg)).toBe(422)
    const c = await admin.post('/api/org/entities', { data: { name: `QR2 Co ${TAG}`, country: 'IN', registration: reg } })
    expect(c.status(), `create ${JSON.stringify(reg)}`).toBe(422)
  }
  const now = (await (await admin.get('/api/org/entities')).json())
  expect(JSON.stringify((Array.isArray(now) ? now : now.entities || now.items).find((e) => e.id === ent.id).registration || {})).toBe(before)
})

test('INT-01 no internship for a permanent full-time employee, and none without an end date', async () => {
  const perm = await person('Permanent')
  let r = await admin.post('/api/internships', { data: { employee_id: perm.id, track: 'intern', end_date: ahead(60) } })
  expect(r.status(), await r.text()).toBe(409)
  expect(await r.text()).toContain('permanent employee')
  const intern = await person('Intern', { employment_type: 'intern' })
  r = await admin.post('/api/internships', { data: { employee_id: intern.id, track: 'intern' } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('end_date')
})

async function family() {
  if (memo.family) return memo.family
  const w = await person('Family')
  const me = await apiAs(w.creds)
  const r = await me.post('/api/benefits/me/dependants', { data: { name: 'Meena Rao', relation: 'spouse' } })
  expect(r.status(), await r.text()).toBe(201)
  memo.family = me
  return me
}

test('BN-02 a second spouse is refused', async () => {
  const me = await family()
  const r = await me.post('/api/benefits/me/dependants', { data: { name: 'Second Spouse', relation: 'spouse' } })
  expect(r.status(), await r.text()).toBe(422)
})

test('BN-06 a "child" born in 1980 is refused', async () => {
  const me = await family()
  const r = await me.post('/api/benefits/me/dependants', { data: { name: 'Grown Son', relation: 'child', date_of_birth: '1980-05-01' } })
  expect(r.status(), await r.text()).toBe(422)
  const ok = await me.post('/api/benefits/me/dependants', { data: { name: 'Little One', relation: 'child', date_of_birth: '2015-05-01' } })
  expect(ok.status(), await ok.text()).toBe(201)
})

// ═══════════════════════════════════════════════════════════════ e-sign, payees, pay

test('AG-02 a template with {{not_a_field}} is saved with a warning about it', async ({ page, loginAs }) => {
  const r = await admin.post('/api/agreements/templates', { data: { name: `QR2 Letter ${TAG}`, kind: 'other',
    html: '<p>Dear {{name}}, your {{not_a_field}} starts on {{joining_date}}.</p>' } })
  expect(r.status(), await r.text()).toBe(201)
  const t = await r.json()
  made.templates.push(t.id)
  expect(t.fields).toContain('not_a_field')
  expect((t.warnings || []).join(' ')).toContain('not_a_field')
  expect((t.warnings || []).join(' ')).not.toContain('joining_date')

  // the editor says so before saving
  await loginAs('admin', '/agreements?tab=templates')
  await page.getByTestId('tp-new').click()
  await page.getByTestId('tp-html').fill('<p>Dear {{name}}, your {{not_a_field}} starts.</p>')
  await expect(page.getByTestId('tp-typed-note')).toContainText('{{not_a_field}}')
  await expect(page.getByTestId('tp-typed-note')).not.toContainText('{{name}}')
})

test('PY-02 a payee with an unknown kind or type is refused', async () => {
  for (const bad of [{ kind: 'alien' }, { payee_type: 'alien' }, { category: 'alien' }]) {
    const r = await admin.post('/api/payees', { data: { name: `Ravi ${TAG}`, ...bad } })
    if (r.status() === 201) made.payees.push((await r.json()).id)
    expect(r.status(), JSON.stringify(bad)).toBe(422)
    expect(await fields(r)).toContain(Object.keys(bad)[0])
  }
})

test('PG-06 currency "XYZ" is refused for a pay grade and an entity', async () => {
  const r = await admin.post('/api/pay-grades', { data: { name: `QR2 G ${TAG}`, currency: 'XYZ', min_pay: 10000, mid_pay: 15000, max_pay: 20000 } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('currency')
  const ents = await (await admin.get('/api/org/entities')).json()
  const ent = (Array.isArray(ents) ? ents : ents.entities || ents.items).find((e) => e.is_default)
  const e = await admin.put(`/api/org/entities/${ent.id}`, { data: { currency: 'XYZ' } })
  expect(e.status(), await e.text()).toBe(422)
})

test('PR-04 a pay revision effective in 2019 is refused', async () => {
  const r = await admin.post('/api/pay-revisions', { data: { name: `QR2 Increment ${TAG}`, budget_kind: 'percent', budget_value: 5, effective_date: '2019-04-01' } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('effective_date')
})

test('JC-11 a second open job change for the same person is refused', async () => {
  const p = await person('Promo')
  const r = await admin.post('/api/job-changes', { data: { employee_id: p.id, kind: 'promotion', effective_date: ahead(10), after: { designation: 'Senior Operator' } } })
  expect(r.status(), await r.text()).toBe(201)
  made.changes.push((await r.json()).id)
  const again = await admin.post('/api/job-changes', { data: { employee_id: p.id, kind: 'role_change', effective_date: ahead(12), after: { designation: 'Lead Operator' } } })
  expect(again.status(), await again.text()).toBe(409)
  expect(Number(dbValue(`select count(*) from job_changes where employee_id = ${p.id} and status = 'pending'`))).toBe(1)
})

// ═══════════════════════════════════════════════════════════════ gate, safety, overtime, delegations

test('GM-03 a material pass with quantity 0 is refused', async () => {
  const me = await apiAs((await worker()).creds)
  const r = await me.post('/api/gate/material', { data: { kind: 'non_returnable', purpose: 'Scrap sale', location_id: 1, items: [{ description: 'Scrap steel', qty: 0 }] } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await detailText(r)).toContain('qty')
  await me.dispose()
})

test('SF-12 a PPE issue with quantity 0 is refused', async () => {
  const w = await worker()
  const r = await admin.post('/api/shopfloor/ppe', { data: { employee_id: w.id, item: 'Helmet', quantity: 0, issued_on: TODAY } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('quantity')
})

test('OT-07 overtime for 2030 is refused', async () => {
  const me = await apiAs((await worker()).creds)
  const r = await me.post('/api/overtime', { data: { date: '2030-01-15', hours: 2, reason: 'Order due' } })
  expect(r.status(), await r.text()).toBe(400)
  expect((await r.json()).detail).toContain('31 days')
  await me.dispose()
})

async function team() {
  if (memo.team) return memo.team
  const boss = await person('Lead', { role: 'manager' })
  const stand = await person('Standin', { role: 'manager' })
  const r1 = await person('Report One', { reporting_manager_id: boss.id })
  const r2 = await person('Report Two', { reporting_manager_id: boss.id })
  memo.team = { boss, stand, r1, r2, lead: await apiAs(boss.creds) }
  return memo.team
}

test('WF-04 a second, overlapping delegation is refused', async () => {
  const { boss, stand } = await team()
  const r = await admin.post('/api/workflow/delegations', { data: { delegator_id: boss.id, delegate_id: stand.id, start_date: ahead(1), end_date: ahead(6) } })
  expect(r.status(), await r.text()).toBe(201)
  made.delegations.push((await r.json()).id)
  const again = await admin.post('/api/workflow/delegations', { data: { delegator_id: boss.id, delegate_id: stand.id, start_date: ahead(4), end_date: ahead(10) } })
  expect(again.status(), await again.text()).toBe(409)
})

// ═══════════════════════════════════════════════════════════════ 1:1s, surveys, awards, OKRs

const slot = (days, h, m = 0) => `${ahead(days)}T${pad(h)}:${pad(m)}:00`

test('1on1-09 the same slot can\'t be booked twice', async () => {
  const { lead, r1, r2 } = await team()
  const r = await lead.post('/api/one-on-ones', { data: { report_id: r1.id, scheduled_at: slot(3, 10), duration_minutes: 30 } })
  expect(r.status(), await r.text()).toBe(201)
  made.one.push([lead, (await r.json()).id])
  const same = await lead.post('/api/one-on-ones', { data: { report_id: r2.id, scheduled_at: slot(3, 10), duration_minutes: 30 } })
  expect(same.status(), await same.text()).toBe(409)
  const twice = await lead.post('/api/one-on-ones', { data: { report_id: r1.id, scheduled_at: slot(3, 10, 15), duration_minutes: 30 } })
  expect(twice.status(), await twice.text()).toBe(409)
})

test('1on1-05 a 0-minute 1:1 is refused, not made 30 minutes', async () => {
  const { lead, r1 } = await team()
  const r = await lead.post('/api/one-on-ones', { data: { report_id: r1.id, scheduled_at: slot(5, 14), duration_minutes: 0 } })
  if (r.status() === 201) made.one.push([lead, (await r.json()).id])
  expect(r.status(), await r.text()).toBe(422)
})

test('1on1-20 no agenda can be added to a completed 1:1', async () => {
  const { lead, r2 } = await team()
  const r = await lead.post('/api/one-on-ones', { data: { report_id: r2.id, scheduled_at: slot(6, 11), duration_minutes: 30 } })
  expect(r.status(), await r.text()).toBe(201)
  const o = await r.json()
  const done = await lead.post(`/api/one-on-ones/${o.id}/complete`)
  expect(done.status(), await done.text()).toBe(200)
  const add = await lead.post(`/api/one-on-ones/${o.id}/items`, { data: { kind: 'agenda', text: 'One more thing to say' } })
  expect(add.status(), await add.text()).toBe(422)
  expect(await detailText(add)).toContain('completed')
})

test('SV-16 an answer to a question not in the survey is refused, not dropped', async () => {
  expect(deptId, 'our department').toBeTruthy()
  const w = await worker()
  const c = await admin.post('/api/surveys/admin', { data: { template: 'pulse', title: `QR2 Pulse ${TAG}`, repeat: 'none',
    closes_on: ahead(6), department_ids: [deptId] } })
  expect(c.status(), await c.text()).toBe(201)
  const s = await c.json()
  made.surveys.push(s.id)
  const o = await admin.post(`/api/surveys/admin/${s.id}/open`)
  expect(o.status(), await o.text()).toBe(200)
  const me = await apiAs(w.creds)
  const view = await (await me.get(`/api/surveys/${s.id}`)).json()
  const real = Object.fromEntries(view.questions.filter((q) => q.kind === 'rating').map((q) => [String(q.id), 4]))
  let r = await me.post(`/api/surveys/${s.id}/answer`, { data: { answers: { 99999999: 3 } } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await detailText(r)).toContain('99999999')
  r = await me.post(`/api/surveys/${s.id}/answer`, { data: { answers: { ...real, 99999999: 3 } } })
  expect(r.status(), await r.text()).toBe(422)
  expect(dbValue(`select count(*) from survey_invites where survey_id = ${s.id} and employee_id = ${w.id} and answered`)).toBe('0')
  await me.dispose()
})

test('AW-04 an award for 2035 is refused', async () => {
  const r = await admin.post('/api/awards', { data: { location_id: 1, period: '2035-01' } })
  expect(r.status(), await r.text()).toBe(422)
  expect(await fields(r)).toContain('period')
})

test('OKR-31 PUT current_value on a key result is a 422 "use a check-in"', async () => {
  const me = await apiAs((await worker()).creds)
  const r = await me.post('/api/okrs', { data: { title: `Fewer rejects ${TAG}`, level: 'personal', period: 'Q1 2027',
    key_results: [{ title: 'Rejects fixed', target_value: 10 }] } })
  expect(r.status(), await r.text()).toBe(201)
  const o = await r.json()
  made.objectives.push([admin, o.id])
  const kr = o.key_results[0]
  const bad = await me.put(`/api/okrs/key-results/${kr.id}`, { data: { current_value: 5 } })
  expect(bad.status(), await bad.text()).toBe(422)
  expect(await detailText(bad)).toContain('check-in')
  const after = await (await me.get(`/api/okrs/${o.id}`)).json()
  expect(after.key_results.find((k) => k.id === kr.id).current_value || 0).toBe(0)
  await me.dispose()
})

// ═══════════════════════════════════════════════════════════════ business decisions (as approved)

const SPLIT = [{ code: 'basic', label: 'Basic', kind: 'earning', calc: 'pct_ctc', value: 50, pf: true, esi: true, wage: true, by_day: true },
  { code: 'special', label: 'Special', kind: 'earning', calc: 'balance', value: 0, pf: false, esi: true, wage: false, by_day: true }]
const staffId = async () => (await (await admin.get('/api/salary/structures')).json()).find((s) => /^Staff/.test(s.name)).id
const calc = async (data) => {
  const r = await admin.post('/api/salary/calculator', { data: { ctc_annual: 600000, ...data } })
  expect(r.status(), await r.text()).toBe(200)
  return r.json()
}

test('SAL-10 CTC = gross + employer lines; with none the calculator says the whole CTC is gross', async () => {
  const staff = await calc({ structure_id: await staffId(), state: 'MH' })
  expect(staff.employer_total).toBeGreaterThan(0)
  expect(Math.abs(staff.ctc_monthly - (staff.gross + staff.employer_total))).toBeLessThan(1)
  expect(staff.warnings.join(' ')).not.toContain('whole CTC is gross')
  const bare = await calc({ components: SPLIT, state: 'MH' })
  expect(bare.gross).toBe(50000)
  expect(bare.warnings.join(' ')).toContain('whole CTC is gross')
})

test('SAL-11 PF ceiling: the configured 25,000 and the calculator shows the ceiling it used', async () => {
  const out = await calc({ structure_id: await staffId(), state: 'MH' })
  expect(out.pf_ceiling).toBe(25000)
})

test('SAL-12 Maharashtra or MH gives PT (200 a month at 50,000 gross); an unknown state warns', async () => {
  for (const state of ['MH', 'Maharashtra']) {
    const out = await calc({ components: SPLIT, state })
    expect(out.state).toBe('Maharashtra')
    expect(out.gross).toBe(50000)
    // 200 a month, 300 in February: the yearly calculator shows the monthly average
    expect(out.take_home.pt).toBeGreaterThanOrEqual(200)
    expect(out.take_home.pt).toBeLessThanOrEqual(210)
    expect(out.warnings.join(' ')).not.toContain('Unknown state')
  }
  const odd = await calc({ components: SPLIT, state: 'Atlantis' })
  expect(odd.warnings.join(' ')).toContain("Unknown state 'Atlantis'")
})

test('PY-16 pending (draft) bills count toward the yearly TDS threshold', async () => {
  const L = 'ABCDEFGHJKLMNPRSTUVWXYZ'
  const ch = () => L[Math.floor(Math.random() * L.length)]
  const pan = `${ch()}${ch()}${ch()}P${ch()}${String(Math.floor(Math.random() * 9000) + 1000)}${ch()}`
  const p = await admin.post('/api/payees', { data: { name: `Ravi Contractor ${TAG}`, pan, category: 'contractor' } })
  expect(p.status(), await p.text()).toBe(201)
  const payee = await p.json()
  made.payees.push(payee.id)
  for (const n of [1, 2, 3]) {
    const b = await admin.post('/api/payees/bills', { data: { payee_id: payee.id, number: `B${TAG}${n}`, bill_date: TODAY, amount: 25000, category: 'contractor' } })
    expect(b.status(), await b.text()).toBe(201)
    const bill = await b.json()
    expect(bill.status).toBe('draft')
    made.bills.push(bill.id)
  }
  const preview = async (amount) => (await admin.get(`/api/payees/tds-preview?payee_id=${payee.id}&amount=${amount}&bill_date=${TODAY}`)).json()
  const small = await preview(10000)
  expect(small.tds).toBe(0)
  expect(small.text).toContain('the year so far 75,000')
  const big = await preview(30000)                                 // 75,000 + 30,000 crosses 1 lakh
  expect(big.tds).toBeGreaterThan(0)
})

async function phonePeople() {
  if (memo.phone) return memo.phone
  const lead = await person('Phone Lead', { role: 'manager' })
  const mobile = `+9198${String(Math.floor(Math.random() * 1e8)).padStart(8, '0')}`
  const target = await person('Phone Target', { reporting_manager_id: lead.id, phone: mobile })
  const viewer = await person('Phone Peer', { reporting_manager_id: lead.id })
  const other = await person('Phone Boss', { role: 'manager' })
  const digits = String(target.phone || mobile).replace(/\D/g, '').slice(-10)
  memo.phone = { lead, target, viewer, other, digits }
  return memo.phone
}

test('SCOPE-11 Directory and Org chart: a colleague\'s mobile only when they opted in; HR and their own manager still see it', async () => {
  const { lead, target, viewer, other, digits } = await phonePeople()
  const phoneOf = async (api) => {
    const page = await (await api.get(`/api/directory?page=1&q=${encodeURIComponent(target.name)}`)).json()
    const list = await (await api.get(`/api/directory?q=${encodeURIComponent(target.name)}`)).json()
    const chart = await (await api.get('/api/org-chart')).json()
    const cards = [page.items.find((x) => x.id === target.id), list.find((x) => x.id === target.id), chart.people.find((x) => x.id === target.id)]
    for (const c of cards) expect(c, 'the target is listed').toBeTruthy()
    return cards.map((c) => (c.phone ? String(c.phone).replace(/\D/g, '').slice(-10) : null))
  }
  const peer = await apiAs(viewer.creds)
  const boss = await apiAs(other.creds)
  expect(await phoneOf(peer)).toEqual([null, null, null])
  expect(await phoneOf(boss)).toEqual([null, null, null])          // a manager who isn't theirs
  expect(await phoneOf(admin)).toEqual([digits, digits, digits])   // HR
  const theirs = await apiAs(lead.creds)                            // company policy: their own manager
  expect(await phoneOf(theirs)).toEqual([digits, digits, digits])
  await theirs.dispose()

  const me = await apiAs(target.creds)
  expect((await me.put('/api/profile/me/settings', { data: { directory_show_phone: true } })).status()).toBe(200)
  expect(await phoneOf(peer)).toEqual([digits, digits, digits])
  expect((await me.put('/api/profile/me/settings', { data: { directory_show_phone: false } })).status()).toBe(200)
  expect(await phoneOf(peer)).toEqual([null, null, null])
  await me.dispose()
  await peer.dispose()
  await boss.dispose()
})

test('DV2-12 no GET endpoint an ordinary employee can call gives out a colleague\'s mobile number', async () => {
  test.setTimeout(600_000)
  const { target, viewer, digits } = await phonePeople()
  const spec = await (await admin.get('/openapi.json')).json()
  const peer = await apiAs(viewer.creds)
  // files, streams and sign-in redirects aside; a path with one id gets the colleague's (or their department, site)
  const skip = /export|download|\.pdf|\.xlsx|\.csv|\.ics|\.zip|\.png|\/file|photo|image|logo|avatar|stream|\/events$|\/sse|oauth|sso|saml|callback|logout|\/live$/i
  const ids = { employee_id: target.id, emp_id: target.id, eid: target.id, department_id: deptId, location_id: 1 }
  const leaks = []
  let called = 0
  let answered = 0
  for (const [path, ops] of Object.entries(spec.paths)) {
    if (!ops.get || skip.test(path)) continue
    const params = (path.match(/\{[^}]+\}/g) || []).map((x) => x.slice(1, -1))
    if (params.length > 1 || (params.length === 1 && ids[params[0]] === undefined)) continue
    const url = params.length ? path.replace(`{${params[0]}}`, String(ids[params[0]])) : path
    const hasQuery = (ops.get.parameters || []).some((x) => x.in === 'query')
    const urls = hasQuery ? [url, `${url}?q=${encodeURIComponent(target.name)}&employee_id=${target.id}&month=12&year=2026`] : [url]
    for (const u of urls) {
      const r = await peer.get(u, { maxRedirects: 0, timeout: 20_000, failOnStatusCode: false }).catch(() => null)
      if (!r) continue
      called++
      if (r.status() === 200) answered++
      const body = await r.text().catch(() => '')
      if (body.includes(digits)) leaks.push(`${r.status()} GET ${u}`)
    }
  }
  await peer.dispose()
  console.log(`DV2-12: ${called} GET calls as an employee, ${answered} answered 200`)
  expect(called).toBeGreaterThan(300)
  expect(leaks).toEqual([])
})
