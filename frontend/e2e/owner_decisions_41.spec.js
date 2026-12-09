// Owner decisions after the pre-tester sweep (2026-12-09): one scheduled change per field, an internship starts on or
// after joining, an employee import writes each person's audit line and job history, one privacy draft at a time.
import { test, expect, apiAs, dbValue } from './fixtures.js'

const TAG = Date.now().toString(36).slice(-5)
const PW = 'Welcome@123'
const iso = (n) => {
  const d = new Date()
  d.setDate(d.getDate() + n)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
let admin
const made = { people: [], changes: [], drafts: [] }

test.beforeAll(async () => { admin = await apiAs('admin') })
test.afterAll(async () => {
  for (const id of made.changes) await admin.post(`/api/job-changes/${id}/cancel`).catch(() => {})
  for (const id of made.drafts) await admin.delete(`/api/privacy/notices/${id}`).catch(() => {})
  for (const id of made.people) await admin.put(`/api/employees/${id}`, { data: { is_active: false } }).catch(() => {})
  await admin.dispose()
})

async function person(label, extra = {}) {
  const r = await admin.post('/api/employees', { data: {
    name: `${label} ${TAG}`, email: `od41.${label.toLowerCase()}.${TAG}@company.com`, password: PW, role: 'employee',
    designation: 'Operator', location_id: 1, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const e = await r.json()
  made.people.push(e.id)
  return e
}

test('a scheduled change blocks another change to the same field, not to other fields', async () => {
  const p = await person('Sched')
  const boss = await person('Boss')
  const r = await admin.post('/api/job-changes', { data: { employee_id: p.id, kind: 'promotion', effective_date: iso(20), after: { designation: `Lead ${TAG}` } } })
  expect(r.status(), await r.text()).toBe(201)
  const jc = await r.json()
  made.changes.push(jc.id)
  const a = await admin.post(`/api/job-changes/${jc.id}/approve`)
  expect(a.ok(), await a.text()).toBeTruthy()
  expect((await a.json()).status).toBe('approved')
  const again = await admin.post('/api/job-changes', { data: { employee_id: p.id, kind: 'role_change', effective_date: iso(30), after: { designation: `Head ${TAG}` } } })
  expect(again.status(), await again.text()).toBe(409)
  expect(JSON.stringify((await again.json()).detail)).toContain('approved from')
  const other = await admin.post('/api/job-changes', { data: { employee_id: p.id, kind: 'manager_change', effective_date: iso(5), after: { reporting_manager_id: boss.id } } })
  expect(other.status(), await other.text()).toBe(201)
  made.changes.push((await other.json()).id)
})

test('an internship cannot start before the joining day', async () => {
  const p = await person('Intern', { employment_type: 'intern', join_date: iso(0) })
  const r = await admin.post('/api/internships', { data: { employee_id: p.id, start_date: iso(-10), end_date: iso(80) } })
  expect(r.status(), await r.text()).toBe(422)
  const d = (await r.json()).detail
  expect(d[0].loc.at(-1)).toBe('start_date')
  expect(d[0].msg).toContain('joining')
})

test('an employee import writes an audit line and job history for each person it changes', async () => {
  const p = await person('Imp', { employee_code: `OD${TAG}` })
  const csv = `employee_code,designation\nOD${TAG},Welder ${TAG}\n`
  const r = await admin.post('/api/imports/employees', { multipart: {
    file: { name: 'od41.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) }, mode: 'valid_only' } })
  expect(r.ok(), await r.text()).toBeTruthy()
  expect((await r.json()).updated).toBe(1)
  expect(dbValue(`select count(*) from audit_logs where action = 'employee_updated' and resource_type = 'employee' and resource_id = '${p.id}' and details::text like '%import_batch%'`)).toBe('1')
  expect(dbValue(`select reason from job_changes where employee_id = ${p.id} and kind = 'edit' order by id desc limit 1`)).toBe('Bulk import')
})

test('New Draft waits while a privacy draft is open', async ({ page, loginAs }) => {
  const list = await (await admin.get('/api/privacy/notices')).json()
  let draft = list.notices.find((n) => n.status === 'draft')
  if (!draft) {
    const r = await admin.post('/api/privacy/notices', { data: {} })
    expect(r.status(), await r.text()).toBe(201)
    draft = await r.json()
    made.drafts.push(draft.id)
  }
  const second = await admin.post('/api/privacy/notices', { data: {} })
  expect(second.status(), await second.text()).toBe(409)
  await loginAs('admin', '/privacy/admin')
  await expect(page.getByTestId('pa-new')).toBeDisabled()
  await expect(page.locator('#pa-new-hint')).toContainText(`Version ${draft.version} is still a draft`)
})
