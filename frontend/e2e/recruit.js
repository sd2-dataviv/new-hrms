// Roadmap 29: helpers for the hiring specs (vacancies made through the API, resumes, codes from the test outbox).
import { execFileSync } from 'node:child_process'
import { dbValue, expect } from './fixtures.js'

export const ENTITY = 1                     // Shreeji India (default company of the demo data)
export const SITE = 1                       // Pune Plant
export const CAROL = 4                      // manager, used as interviewer

export const tag = () => Math.random().toString(36).slice(2, 7)
export const newPhone = () => `9${Math.floor(100_000_000 + Math.random() * 899_999_999)}`
// Links are relative when the stack has no PUBLIC_APP_URL (5195): path + query either way
export const pathOf = (u) => { const x = new URL(u, 'http://local'); return x.pathname + x.search }
export const dayAfter = (n = 1) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10) }

/** A one-page PDF with these lines as real text (pypdf reads it). */
export function makePdf(lines) {
  const esc = (s) => s.replace(/[\\()]/g, (c) => `\\${c}`)
  const content = `BT /F1 12 Tf 72 720 Td 16 TL\n${lines.map((l) => `(${esc(l)}) Tj T*`).join('\n')}\nET`
  const objs = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${Buffer.byteLength(content)} >>\nstream\n${content}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let out = '%PDF-1.4\n'
  const offs = []
  objs.forEach((o, i) => { offs.push(Buffer.byteLength(out)); out += `${i + 1} 0 obj\n${o}\nendobj\n` })
  const xref = Buffer.byteLength(out)
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${offs.map((n) => `${String(n).padStart(10, '0')} 00000 n \n`).join('')}`
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(out, 'latin1')
}

export const resumeFile = (name, lines) => ({ name, mimeType: 'application/pdf', buffer: makePdf(lines) })

/** An open, public vacancy made through the API (with a knock-out question, a skill and a round). */
export async function openVacancy(admin, t, extra = {}) {
  const res = await admin.post('/api/recruit/vacancies', { data: {
    location_id: SITE, designation: `Welder ${t}`, title: `Welder ${t}`, description: `MIG welding on the chassis line (${t}).`,
    openings: 2, employment_type: 'full_time', pay_basis: 'monthly', pay_min: 16000, pay_target: 19000, pay_max: 21000,
    pay_disclosure: 'range', is_public: true, referral_bonus: 3000,
    questions: [{ text: 'Do you have an ITI certificate?', kind: 'yes_no', options: [], required: true, knockout: { op: 'eq', value: 'yes' },
      i18n: { hi: { text: 'क्या आपके पास आईटीआई प्रमाणपत्र है?' }, ar: { text: 'هل لديك شهادة معهد تدريب صناعي؟' } } }],
    skills: [{ name: 'MIG welding', weight: 3, keywords: ['MIG', 'welding'] }],
    rounds: [{ name: 'Trade test', kind: 'technical', minutes: 30, mode: 'in_person', interviewer_ids: [CAROL], scorecard: ['Weld quality', 'Safety habits'] }],
    ...extra,
  } })
  expect(res.ok(), `make vacancy: ${res.status()} ${await res.text()}`).toBeTruthy()
  const v = await res.json()
  const st = await admin.post(`/api/recruit/vacancies/${v.id}/status`, { data: { status: 'open' } })
  expect(st.ok(), `open vacancy: ${st.status()} ${await st.text()}`).toBeTruthy()
  return { ...v, status: 'open' }
}

export async function closeVacancy(admin, id) {
  if (!id) return
  await admin.post(`/api/recruit/vacancies/${id}/status`, { data: { status: 'closed' } }).catch(() => {})
  // the test's interviews would block Carol's later runs (an interviewer can't be in two at once)
  try { dbValue(`UPDATE interviews SET status = 'cancelled' WHERE status = 'scheduled' AND application_id IN (SELECT id FROM applications WHERE vacancy_id = ${Number(id)})`) } catch { /* no db access */ }
}

/** A day 5-125 days ahead, so runs on one day don't share interview times. */
export const freeDay = () => dayAfter(5 + Math.floor(Math.random() * 120))

/** The newest applicant_otp code sent to this phone (test outbox, through HR's message log). */
export async function applicantCode(admin, phone, afterId = 0) {
  const last4 = phone.slice(-4)
  for (let i = 0; i < 15; i++) {
    const rows = await (await admin.get('/api/messaging/log?event=applicant_otp')).json()
    const hit = rows.find((m) => m.id > afterId && String(m.to).endsWith(last4))
    const code = hit && String(hit.body).match(/\b\d{6}\b/)?.[0]
    if (code) return code
    await new Promise((r) => setTimeout(r, 1000))
  }
  throw new Error(`no applicant code for …${last4}`)
}

export async function lastLogId(admin) {
  const rows = await (await admin.get('/api/messaging/log')).json()
  return rows[0]?.id || 0
}

/** An applicant HR adds (applied to the vacancy when vacancyId is given): { applicant, application_id }. */
export async function hrApplicant(admin, data) {
  const res = await admin.post('/api/recruit/applicants', { data: { consent: true, entity_id: ENTITY, ...data } })
  expect(res.ok(), `add applicant: ${res.status()} ${await res.text()}`).toBeTruthy()
  return res.json()
}

/** Open interview times for round 1 of a vacancy on one day: the slot rows. */
export async function openSlots(admin, vacancyId, day, from = '10:00', to = '12:00', minutes = 30) {
  const res = await admin.post('/api/recruit/interviews/slots', { data: { vacancy_id: vacancyId, day, from, to, minutes, skip_off_days: false } })
  expect(res.ok(), `slots: ${res.status()} ${await res.text()}`).toBeTruthy()
  return (await res.json()).items
}

/** The newest applicant matching words (HR's list). */
export async function findApplicant(admin, q) {
  const rows = await (await admin.get(`/api/recruit/applicants?q=${encodeURIComponent(q)}`)).json()
  const list = Array.isArray(rows) ? rows : rows.items || []
  return list[0] || null
}

/** Whether a channel account's sealed secret equals this value (read in the backend container; says only yes / no). */
export function storedSecretIs(entityId, channel, field, value) {
  const box = process.env.E2E_BACKEND_CONTAINER || (process.env.E2E_DB_CONTAINER || '').replace(/-db-/, '-backend-')
  const py = ['import sys', 'from app.core.database import SessionLocal', 'from app.models.recruit import ChannelAccount as C',
    'a = SessionLocal().query(C).execution_options(skip_scope=True).filter_by(entity_id=int(sys.argv[1]), channel=sys.argv[2]).first()',
    "print('same' if a and (a.config or {}).get(sys.argv[3]) == sys.argv[4] else 'diff')"].join('\n')
  const out = execFileSync('docker', ['exec', '-w', '/app', box, 'python', '-c', py, String(entityId), channel, field, value],
    { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
  return out.trim().split('\n').pop() === 'same'
}
