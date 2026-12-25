// §66 phase 5 (onboarding hand-offs): a step only for some grades; an outside vendor marks their step done from an
// e-mailed link on a phone; a HelpDesk ticket for the joiner before Day 1; the document set with due dates and
// "Your First Days" on the join link; HR waives an overdue item; the joiner fills and signs a form; the host marks
// the orientation meeting; a new hire's pay waits for another pay HR person; a restricted document stays closed
// to an HR assistant; the welcome notice. Pictures (desktop and phone) go to P5_SHOTS or the test's output folder.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import AxeBuilder from '@axe-core/playwright'
import { request } from '@playwright/test'
import { test, expect, apiAs, apiLogin, dbValue, candidateCode, signAndSendOffer, SIGNATURE, drawSignature,
  useTestMessaging, ensureDepartment, API_URL } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const NAME = `Ravi ${TAG} Kulkarni`
const DEPT = `Sales P5 ${TAG}`
const VENDOR = `desk.${TAG}@landlord.example`
const PASSWORD = `P5-${TAG}-Check!9`
const PHOTO = path.join(path.dirname(fileURLToPath(import.meta.url)), 'assets', 'photo.jpg')
const PHONE_SIZE = { width: 390, height: 844 }
const FORM_HTML = '<h2>Related-party disclosure</h2><p>I, {{name}}, declare:</p><p>Relatives working here: {{relatives}}</p>'
  + '<p>Outside business: {{outside_business}}</p><p>{{signature:1}}</p>'
const ASKED = [{ key: 'relatives', label: 'Relatives working here', kind: 'long' },
  { key: 'outside_business', label: 'Do you run an outside business?', kind: 'yes_no' }]

let admin, site, entityId, country, grades = {}, ownersBefore, checkBefore, formTpl, tpl, cid, journeyId, joinPath, msgBefore
const made = { employees: [], grades: [] }

test.describe.configure({ mode: 'serial' })

const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10) }

function shotDir() {
  const dir = process.env.P5_SHOTS || test.info().outputPath()
  fs.mkdirSync(dir, { recursive: true })
  return dir
}
const shot = (page, name) => page.screenshot({ path: path.join(shotDir(), `${name}.png`), fullPage: true })

// The page as a phone shows it (the same window, narrowed), then back
async function phoneShot(page, name) {
  const before = page.viewportSize()
  await page.setViewportSize(PHONE_SIZE)
  await page.waitForTimeout(300)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  await shot(page, `${name}-phone`)
  await page.setViewportSize(before)
  expect(wide, `${name}: no sideways scroll on a phone`).toBeLessThanOrEqual(1)
}

async function axe(page, where) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  const bad = r.violations.filter((v) => ['serious', 'critical'].includes(v.impact))
  expect(bad.map((v) => `${where}: ${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

async function person(role, extra = {}) {
  const email = `p5.${role}.${TAG}.${made.employees.length}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `P5 ${role} ${TAG} ${made.employees.length}`, email, password: PASSWORD,
    role, designation: 'QA', monthly_salary: 30000, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.employees.push(p.id)
  return { ...p, creds: { email, password: PASSWORD } }
}

async function as(creds) {
  const s = await apiLogin(creds)
  return request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${s.token}` } })
}

async function signIn(page, creds, where) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(where)
}

const journey = async () => (await admin.get(`/api/journeys/${journeyId}`)).json()
const taskOf = async (title) => (await journey()).tasks.find((t) => t.title === title)

async function grade(name) {
  const r = await admin.post('/api/pay-grades', { data: { name, min_pay: 20000, mid_pay: 40000, max_pay: 60000 } })
  expect(r.status(), await r.text()).toBe(201)
  const g = await r.json()
  made.grades.push(g.id)
  return g.id
}

let graded, payHr, assistant, boss

test.beforeAll(async () => {
  test.setTimeout(180_000)
  admin = await apiAs('admin')
  msgBefore = await useTestMessaging()
  const sites = await (await admin.get('/api/locations')).json()
  site = (Array.isArray(sites) ? sites : sites.locations)[0]
  const ents = await (await admin.get('/api/org/entities')).json()
  entityId = site.entity_id || ents.find((e) => e.is_default)?.id || ents[0].id
  country = ents.find((e) => e.id === entityId)?.country
  grades = { M2: await grade(`M2 ${TAG}`), M3: await grade(`M3 ${TAG}`) }
  await ensureDepartment(admin, DEPT)

  // people made before the check is on (an Add Employee then waits for Payroll)
  boss = await person('manager')
  graded = await person('employee')
  dbValue(`update employees set grade_id = ${grades.M2} where id = ${graded.id}`)
  payHr = await person('admin')
  assistant = await person('admin')
  const a = await admin.put(`/api/employees/${assistant.id}`, { data: { hr_role: 'assistant' } })
  expect(a.ok(), await a.text()).toBeTruthy()

  // the site's Finance owner and an outside vendor (the rows already there are kept)
  ownersBefore = await (await admin.get('/api/journeys/owners')).json()
  const keep = ownersBefore.filter((o) => !(o.location_id === site.id && ['finance', 'vendor'].includes(o.owner)))
    .map((o) => ({ owner: o.owner, location_id: o.location_id, person_id: o.person?.id ?? null,
      contact_name: o.contact?.name ?? null, contact_email: o.contact?.email ?? null }))
  const own = await admin.put('/api/journeys/owners', { data: [...keep,
    { owner: 'finance', location_id: site.id, person_id: admin.user.id },
    { owner: 'vendor', location_id: site.id, contact_name: 'Landlord Desk', contact_email: VENDOR }] })
  expect(own.ok(), await own.text()).toBeTruthy()

  // a form the joiner fills and signs
  const f = await admin.post('/api/agreements/templates', { data: { name: `Disclosure ${TAG}`, kind: 'other', html: FORM_HTML, signer_fields: ASKED } })
  expect(f.status(), await f.text()).toBe(201)
  formTpl = await f.json()

  // the onboarding template for this department and site
  const t = await admin.post('/api/journeys/templates', { data: {
    kind: 'onboarding', name: `P5 Sales joiner ${TAG}`,
    conditions: { entity_id: entityId, location_id: site.id, department: DEPT, pay_basis: ['monthly'], employment_type: ['full_time'],
      ...(country ? { country: [country] } : {}) },          // more conditions than any other template: this one is picked
    steps: [
      { title: 'Company card', owner: 'finance', offset_days: -2, config: { grade_ids: [grades.M3] } },
      { title: 'Building pass', owner: 'vendor', offset_days: -3, help: 'A pass for the main gate' },
      { title: 'Laptop and e-mail', owner: 'it', type: 'helpdesk', offset_days: -5,
        config: { systems: ['E-mail', 'CRM'], devices: ['Laptop'] } },
      { title: 'Meet the head of HR', owner: 'hr', type: 'meeting', offset_days: 0,
        config: { time: '10:30', minutes: 45, place: 'Board room, 2nd floor', host_id: admin.user.id } },
    ],
    documents: [
      { key: 'pan_card', label: 'PAN card', required: true, due_days: 0 },
      { key: 'police', label: 'Police record', required: true, due_days: 42, restricted: true, vault_kind: 'other' },
      { key: 'disclosure', label: 'Related-party disclosure', required: true, due_days: 0, form_template_id: formTpl.id },
    ],
  } })
  expect(t.status(), await t.text()).toBe(201)
  tpl = await t.json()

  // the joiner, grade M2, accepts the offer through their own link: pre-boarding and the journey start
  const c = await admin.post('/api/candidates', { data: { name: NAME, phone: `+9196${Math.floor(10_000_000 + Math.random() * 89_999_999)}`,
    location_id: site.id, designation: 'Sales Manager', department: DEPT, pay_basis: 'monthly', monthly_salary: 45000,
    joining_date: day(20), reporting_manager_id: boss.id, grade_id: grades.M2 } })
  expect(c.status(), await c.text()).toBe(201)
  cid = (await c.json()).id
  const o = await (await admin.post(`/api/candidates/${cid}/offer`, { data: {} })).json()
  const token = (await signAndSendOffer(admin, cid, o.id)).link.split('/').pop()
  const pub = await request.newContext({ baseURL: API_URL })
  await pub.post(`/api/public/offer/${token}/otp`)
  const session = (await (await pub.post(`/api/public/offer/${token}/verify`, { data: { code: candidateCode(cid) } })).json()).session
  const acc = await pub.post(`/api/public/offer/${token}/accept`, { headers: { 'X-Link-Session': session }, data: { full_name: NAME, drawing: SIGNATURE } })
  expect(acc.ok(), await acc.text()).toBeTruthy()
  await pub.dispose()
  const link = (await (await admin.get(`/api/messaging/log?candidate_id=${cid}&event=preboarding_link`)).json())[0].body
  joinPath = new URL(link.split(' ').pop()).pathname
  const js = await (await admin.get(`/api/journeys?status=all&q=${encodeURIComponent(NAME)}`)).json()
  expect(js.map((j) => j.template_id)).toEqual([tpl.id])
  journeyId = js[0].id
})

test.afterAll(async () => {
  test.setTimeout(180_000)
  if (cid) await admin.post(`/api/candidates/${cid}/drop`, { data: { reason: 'test clean-up' } })
  if (checkBefore) {                                    // the companies it was on for before (a list of ids)
    const back = await admin.put('/api/payroll/new-hires/settings', { data: { entity_ids: checkBefore } })
    expect(back.ok(), await back.text()).toBeTruthy()
  }
  if (ownersBefore) {
    await admin.put('/api/journeys/owners', { data: ownersBefore.map((o) => ({ owner: o.owner, location_id: o.location_id,
      person_id: o.person?.id ?? null, contact_name: o.contact?.name ?? null, contact_email: o.contact?.email ?? null })) })
  }
  if (tpl) {
    const r = await admin.delete(`/api/journeys/templates/${tpl.id}`)
    if (r.status() !== 204) await admin.put(`/api/journeys/templates/${tpl.id}`, { data: { is_active: false } })
  }
  if (formTpl) await admin.put(`/api/agreements/templates/${formTpl.id}`, { data: { is_active: false } })
  for (const id of made.employees.reverse()) {
    const r = await admin.delete(`/api/employees/${id}`)
    if (r.status() !== 204) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  }
  for (const id of made.grades) await admin.put(`/api/pay-grades/${id}`, { data: { is_active: false } })
  await useTestMessaging(msgBefore || 'test')
  await admin.dispose()
})

test('the template editor shows the grade rule, the vendor step and the document set; the preview leaves the card out', async ({ page, loginAs }) => {
  const steps = (await journey()).tasks.map((t) => t.title)
  expect(steps).not.toContain('Company card')                                   // grade M2: no card
  expect(steps).toEqual(expect.arrayContaining(['Building pass', 'Laptop and e-mail', 'Meet the head of HR']))

  await loginAs('admin', '/journeys?tab=templates')
  await page.getByRole('button', { name: `Edit ${tpl.name}` }).click()
  await expect(page.locator(`#st-grade_ids-0-${grades.M3}`)).toBeChecked()
  await expect(page.locator(`#st-grade_ids-0-${grades.M2}`)).not.toBeChecked()
  await expect(page.getByTestId('doc-kind-0')).toHaveValue('pan_card')                    // a known kind, not a code
  await expect(page.getByTestId('doc-label-1')).toHaveValue('Police record')
  await expect(page.getByTestId('doc-restricted-1')).toBeChecked()
  await page.locator('#tpl-preview-person').selectOption(String(graded.id))
  await expect(page.getByTestId('tpl-preview-skip-0')).toContainText('not for their grade')
  await expect(page.getByTestId('tpl-preview')).toContainText('By e-mail link')
  await shot(page, '01-template-editor')
  await phoneShot(page, '01-template-editor')
  await axe(page, 'template editor')

  await page.goto('/journeys?tab=owners')
  await expect(page.getByTestId('owner-vendor')).toBeVisible()
  await shot(page, '02-owners')
  await phoneShot(page, '02-owners')
})

test('the vendor gets the link by e-mail and marks the pass done on a phone; HR sees who did it', async ({ page, loginAs, browser }) => {
  const run = await (await admin.post('/api/journeys/run')).json()
  expect(run.vendor_links).toBeGreaterThanOrEqual(1)
  const body = dbValue(`select body from message_logs where event='vendor_task' and "to"='${VENDOR}' order by id desc limit 1`)
  const taskPath = body.match(/\/task\/[\w-]+/)?.[0]
  expect(taskPath, body).toBeTruthy()
  expect(body).not.toMatch(/\+91\d{8,}/)                                        // no phone number in the e-mail

  const ctx = await browser.newContext({ viewport: PHONE_SIZE, isMobile: true, hasTouch: true })
  const phone = await ctx.newPage()
  const errors = []
  phone.on('pageerror', (e) => errors.push(String(e)))
  await phone.goto(taskPath)
  await expect(phone.getByTestId('vendor-task-title')).toContainText('Building pass')
  await expect(phone.getByTestId('vendor-task-joiner')).toContainText(NAME)
  await shot(phone, '03-vendor-task-phone')
  await axe(phone, 'vendor page')
  await phone.getByTestId('vendor-task-mark-done').click()
  await expect(phone.getByTestId('vendor-task-note-error')).toBeVisible()      // a note is needed
  await phone.getByTestId('vendor-task-note').fill('Pass 1042 ready at the main gate')
  await phone.getByTestId('vendor-task-mark-done').click()
  await expect(phone.getByTestId('vendor-task-done')).toBeVisible()
  await shot(phone, '04-vendor-task-done-phone')
  await phone.reload()
  await expect(phone.getByTestId('vendor-task-done')).toBeVisible()             // the used link still shows it, done
  expect(errors).toEqual([])
  await ctx.close()

  const pass = await taskOf('Building pass')
  expect(pass.status).toBe('done')
  await loginAs('admin', `/journeys/${journeyId}`)
  await expect(page.getByTestId(`jt-by-vendor-${pass.id}`)).toBeVisible()
  await shot(page, '05-journey-hr')
  await phoneShot(page, '05-journey-hr')

  const pub = await request.newContext({ baseURL: API_URL })
  expect((await pub.get('/api/public/task/not-a-real-token')).status()).toBe(404)
  await pub.dispose()
})

test('a grade change before joining adds the card task for the site\'s Finance owner', async () => {
  const r = await admin.put(`/api/candidates/${cid}`, { data: { grade_id: grades.M3 } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const card = await taskOf('Company card')
  expect(card?.status).toBe('open')
  expect(card.assignee?.id ?? card.assignee_id).toBe(admin.user.id)
  await admin.put(`/api/candidates/${cid}`, { data: { grade_id: grades.M2 } })
  const back = await taskOf('Company card')
  expect(back.status).toBe('skipped')
  expect(back.note).toBe('No longer applies (grade changed)')
})

test('a HelpDesk ticket is open for the joiner before Day 1; the handler sees the joiner', async ({ page, loginAs }) => {
  const laptop = await taskOf('Laptop and e-mail')
  const ticketId = laptop.evidence?.ticket_id
  expect(ticketId, JSON.stringify(laptop)).toBeTruthy()
  await loginAs('admin', `/help/tickets/${ticketId}`)
  await expect(page.getByTestId('ticket-joiner')).toContainText(NAME)
  await expect(page.getByTestId('ticket-joiner-needed')).toBeVisible()
  await shot(page, '06-helpdesk-ticket')
  await phoneShot(page, '06-helpdesk-ticket')
  await page.goto(`/journeys/${journeyId}`)
  await expect(page.getByTestId(`jt-ticket-${laptop.id}`)).toBeVisible()
})

test('the joiner sees the documents with due dates and Your First Days; signs the form; HR waives an overdue item', async ({ page, loginAs, browser }) => {
  const ctx = await browser.newContext({ viewport: PHONE_SIZE, isMobile: true, hasTouch: true })
  const phone = await ctx.newPage()
  const errors = []
  phone.on('pageerror', (e) => errors.push(String(e)))
  await phone.goto(joinPath)
  await phone.getByTestId('join-send-code').click()
  await expect(phone.getByTestId('join-code-sent')).toBeVisible()
  await phone.locator('#join-code').fill(candidateCode(cid))
  await phone.getByTestId('join-verify').click()
  await expect(phone.getByTestId('join-steps')).toBeVisible()
  await expect(phone.getByTestId('join-first-days')).toContainText('Meet the head of HR')
  await expect(phone.getByTestId('join-day-0')).toContainText('Board room')
  await shot(phone, '07-join-first-days-phone')
  await phone.getByTestId('join-step-documents').click()
  await expect(phone.getByTestId('jd-doc-list')).toBeVisible()
  await expect(phone.getByTestId('jd-due-police')).toBeVisible()
  await shot(phone, '08-join-documents-phone')
  await axe(phone, 'join documents')

  // the form: questions, then the signature
  const sign = phone.getByTestId('jd-sign-disclosure')
  await expect(sign).toBeVisible()
  const href = await sign.getAttribute('href')
  await phone.goto(new URL(href, 'http://x').pathname)
  await expect(phone.getByTestId('sign-otp')).toBeVisible()
  await phone.getByTestId('sign-send-code').click()
  await expect(phone.getByTestId('sign-code-sent')).toBeVisible()
  const code = dbValue(`select left(body, 6) from message_logs where event='sign_code' and candidate_id=${cid} order by id desc limit 1`)
  await phone.locator('#sign-code').fill(code)
  await phone.getByTestId('sign-verify').click()
  await expect(phone.locator('#sign-q-relatives')).toBeVisible()
  await shot(phone, '09-sign-form-phone')
  await drawSignature(phone)
  await phone.locator('#sign-name').fill(NAME.toLowerCase())
  await phone.locator('#sign-agree').check()
  await phone.getByTestId('sign-submit').click()
  await expect(phone.locator('#sign-q-relatives-error')).toBeVisible()          // a required answer
  await phone.locator('#sign-q-relatives').fill('None')
  await phone.getByTestId('sign-q-outside_business-no').check()
  await phone.getByTestId('sign-submit').click()
  await expect(phone.getByTestId('sign-state').or(phone.getByTestId('sign-download'))).toBeVisible()
  await shot(phone, '10-sign-done-phone')
  expect(errors).toEqual([])
  await ctx.close()
  const rows = (await (await admin.get(`/api/candidates/${cid}/preboarding`)).json()).documents
  expect(rows.find((r) => r.key === 'disclosure')?.status).toBe('verified')

  // PAN passes its day: HR sees it overdue and waives it with a reason
  dbValue(`update joiner_documents set due_date = current_date - 1 where candidate_id = ${cid} and key = 'pan_card'`)
  await loginAs('admin', `/joiners/${cid}`)
  await expect(page.getByTestId('pb-owed-overdue-pan_card')).toBeVisible()
  await shot(page, '11-joiner-documents-hr')
  await page.getByTestId('pb-owed-waive-pan_card').click()
  await page.getByTestId('pb-waive-dialog-ok').click()
  await expect(page.locator('#pb-waive-reason-pan_card-error')).toBeVisible()   // a reason is needed
  await page.getByTestId('pb-waive-reason').fill('Applied for PAN: will send the number after joining')
  await page.getByTestId('pb-waive-dialog-ok').click()
  await expect(page.getByTestId('pb-owed-waived-pan_card')).toBeVisible()
  await shot(page, '12-joiner-waived-hr')
  await phoneShot(page, '12-joiner-waived-hr')
})

test('the host moves the orientation meeting, then marks it Attended', async ({ page, loginAs }) => {
  const meet = await taskOf('Meet the head of HR')
  await loginAs('admin', `/journeys/${journeyId}`)
  await expect(page.getByTestId(`jt-meeting-${meet.id}`)).toContainText('Board room')
  await page.getByTestId(`jt-move-${meet.id}`).click()
  await page.getByTestId(`jt-move-day-${meet.id}`).fill(day(22))
  await page.getByTestId(`jt-move-save-${meet.id}`).click()
  await expect.poll(async () => (await taskOf('Meet the head of HR')).due_date).toBe(day(22))
  const attended = page.getByTestId(`jt-attended-${meet.id}`)
  if (!(await attended.isVisible())) await page.getByRole('button', { name: new RegExp(`^Attended ${meet.title}`) }).first().click()
  await page.getByTestId(`jt-attended-${meet.id}`).click()
  await expect(page.getByTestId(`jt-attended-shown-${meet.id}`)).toContainText('Attended')
  await shot(page, '13-meeting-attended')
})

test('a new hire\'s pay waits: the maker cannot approve, another pay HR person approves on New Hires', async ({ page, loginAs, browser }) => {
  checkBefore = ((await (await admin.get('/api/payroll/new-hires/settings')).json()).entities || []).filter((e) => e.on).map((e) => e.id)
  await loginAs('admin', '/payroll?tab=new-hires')
  const sw = page.getByTestId(`nh-switch-${entityId}`)
  if ((await sw.getAttribute('aria-checked')) !== 'true') {
    await sw.click()
    await page.getByTestId('nh-settings-dialog-ok').click()
  }
  await expect(sw).toHaveAttribute('aria-checked', 'true')

  const hire = await person('employee')                                           // Add Employee: a check opens
  const rows = await (await admin.get(`/api/payroll/new-hires?employee_id=${hire.id}`)).json()
  const chk = (rows.rows || rows)[0]
  expect(chk?.status).toBe('pending')
  await page.reload()
  await expect(page.getByTestId(`nh-row-${chk.id}`)).toContainText(hire.name)
  await expect(page.getByTestId(`nh-why-${chk.id}`)).toContainText('another pay HR person approves')
  await expect(page.getByTestId(`nh-approve-${chk.id}`)).toHaveCount(0)
  await shot(page, '14-new-hires-maker')
  await phoneShot(page, '14-new-hires-maker')
  await axe(page, 'new hires')
  await page.goto(`/employees/${hire.id}`)
  await expect(page.getByTestId('emp-payroll-check')).toContainText('Pending Payroll Approval')
  await shot(page, '15-employee-pending-payroll')

  const ctx = await browser.newContext()
  const other = await ctx.newPage()
  await signIn(other, payHr.creds, '/payroll?tab=new-hires')
  await other.getByTestId(`nh-approve-${chk.id}`).click()
  await other.getByTestId('nh-approve-dialog-ok').click()
  await expect(other.getByTestId(`nh-row-${chk.id}`)).toHaveCount(0)
  await ctx.close()
  const after = await (await admin.get(`/api/payroll/new-hires?status=approved&employee_id=${hire.id}`)).json()
  expect((after.rows || after)[0]?.status).toBe('approved')
})

test('a restricted document is listed for an HR assistant with no number and no file', async ({ page, loginAs, browser }) => {
  const me = await as(graded.creds)
  const d = await me.post('/api/vault/me/documents', { multipart: { kind: 'other', number: `PCC-${TAG}`, notes: 'Police record',
    file: { name: 'pcc.jpg', mimeType: 'image/jpeg', buffer: fs.readFileSync(PHOTO) } } })
  expect(d.status(), await d.text()).toBe(201)
  const docId = (await d.json()).id
  await me.dispose()

  await loginAs('admin', `/employees/${graded.id}`)
  await page.getByTestId(`iddoc-restrict-${docId}`).click()
  await page.getByTestId(`iddoc-restrict-${docId}-dialog-ok`).click()
  await expect(page.getByTestId(`iddoc-restricted-${docId}`)).toBeVisible()
  await shot(page, '16-restricted-full-hr')

  const asst = await as(assistant.creds)
  expect((await asst.get(`/api/vault/documents/${docId}/file`)).status()).toBe(404)
  await asst.dispose()
  const ctx = await browser.newContext()
  const p2 = await ctx.newPage()
  await signIn(p2, assistant.creds, `/employees/${graded.id}`)
  await expect(p2.getByTestId(`iddoc-hidden-${docId}`)).toBeVisible()
  await expect(p2.getByTestId(`iddoc-view-${docId}`)).toHaveCount(0)
  await expect(p2.getByTestId(`id-doc-${docId}`)).not.toContainText(`PCC-${TAG}`)
  await shot(p2, '17-restricted-assistant')
  await ctx.close()
})

test('HR sends the welcome notice once the joiner is ready', async ({ page, loginAs }) => {
  dbValue(`update candidates set status = 'ready' where id = ${cid}`)
  await loginAs('admin', `/joiners/${cid}`)
  await page.getByTestId('jn-welcome').click()
  await expect(page.getByTestId('jn-welcome-dialog')).toBeVisible()
  await expect(page.getByTestId('jn-welcome-text')).toHaveValue(/Ravi/)
  await shot(page, '18-welcome-draft')
  await page.getByTestId('jn-welcome-send').click()
  await expect(page.getByTestId('jn-welcome-sent')).toBeVisible()
  await phoneShot(page, '18-welcome-sent')
})
