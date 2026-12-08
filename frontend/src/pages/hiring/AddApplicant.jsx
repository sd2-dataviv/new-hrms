import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, AlertTriangle, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { checkForm, confirmDiscard, focusFirstError } from '../../services/validate'
import { Modal } from '../../components/salaryCommon'
import { errProps } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { CHANNELS, Field, numOrNull, useVacancyList, useDebounced } from '../../components/hiringCommon'
import { LANGS } from '../../i18n/langs'

const digits = (s) => String(s || '').replace(/\D/g, '')
const MAX_FILE = 10 * 1024 * 1024
// routers/recruit.py ApplicantNew
const RULES = {
  name: { required: true, label: 'Name', min: 2, max: 120 },
  phone: { min: 6, max: 20, pattern: 'phone' },
  email: { pattern: 'email', max: 254 },
  city: { max: 100 },
  experience_years: { number: true, minNum: 0, maxNum: 60 },
  expected_pay: { number: true, minNum: 0 },
  notice_days: { number: true, integer: true, minNum: 0, maxNum: 365 },
  source_detail: { max: 150 },
  notes: { max: 4000 },
}
const START = (vacancyId) => ({
  name: '', phone: '', email: '', language: 'en', city: '', experience_years: '', expected_pay: '', notice_days: '',
  source: 'walk_in', source_detail: '', vacancy_id: vacancyId ? String(vacancyId) : '', consent: false, pool_consent: false, notes: '',
})

function DuplicateNote({ phone, email }) {
  const p = useDebounced(digits(phone).length >= 6 ? phone.trim() : '', 400)
  const m = useDebounced(/.+@.+\..+/.test(email || '') ? email.trim() : '', 400)
  const check = useQuery({
    queryKey: ['hiring', 'check', p, m],
    queryFn: () => api.get('/api/recruit/applicants/check', { params: { ...(p ? { phone: p } : {}), ...(m ? { email: m } : {}) } }).then((r) => r.data),
    enabled: !!(p || m), staleTime: 30_000,
  })
  const d = check.data
  if (!d) return null
  const any = d.applicants?.length || d.employees?.length || d.former?.length || d.candidates?.length
  if (!any) return null
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm space-y-1.5" role="status" data-testid="applicant-duplicates">
      <p className="font-medium text-amber-900 flex items-center gap-1.5"><AlertTriangle size={14} aria-hidden="true" /> This phone or e-mail is known</p>
      {(d.applicants || []).map((a) => (
        <p key={`a${a.id}`} data-testid="dup-applicant">Applicant: <Link to={`/hiring/applicants/${a.id}`} className="text-brand-700 underline">{a.name}</Link>
          {a.erased ? ' (data deleted)' : ''}. Saving adds to this person instead of a new one.</p>
      ))}
      {(d.former || []).map((e) => (
        <p key={`f${e.id}`} data-testid="dup-former">Former employee: <b>{e.name}</b>{e.employee_code ? ` #${e.employee_code}` : ''}{e.designation ? `, ${e.designation}` : ''}. Check why they left before going on.</p>
      ))}
      {(d.employees || []).map((e) => (
        <p key={`e${e.id}`} data-testid="dup-employee">Works here now: <b>{e.name}</b>{e.employee_code ? ` #${e.employee_code}` : ''}{e.designation ? `, ${e.designation}` : ''}.</p>
      ))}
      {(d.candidates || []).map((c) => (
        <p key={`c${c.id}`}>Selected before (joiner record): <b>{c.name}</b>, {c.designation} ({c.status}).</p>
      ))}
    </div>
  )
}

function AnswerInput({ q, value, onChange }) {
  const id = `add-ans-${q.id}`
  return (
    <div>
      <label className={q.required ? 'label label-req' : 'label'} htmlFor={id}>{q.text}{q.knockout ? <span className="ms-1 text-amber-700">(knock-out)</span> : null}</label>
      {q.kind === 'yes_no' ? (
        <select id={id} className="input" value={value ?? ''} onChange={(e) => onChange(e.target.value)}>
          <option value="">No answer</option><option value="yes">Yes</option><option value="no">No</option>
        </select>
      ) : q.kind === 'choice' ? (
        <select id={id} className="input" value={value ?? ''} onChange={(e) => onChange(e.target.value)}>
          <option value="">No answer</option>{(q.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : (
        <input id={id} className="input" type={q.kind === 'number' ? 'number' : 'text'} step="any" inputMode={q.kind === 'number' ? 'decimal' : undefined} value={value ?? ''} onChange={(e) => onChange(e.target.value)} />
      )}
    </div>
  )
}

/* HR adds a person (walk-in, a CV by hand), optionally to a vacancy; a known phone / e-mail merges into that person. */
export default function AddApplicant({ vacancyId = null, onClose }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [v, setV] = useState(() => START(vacancyId))
  const [answers, setAnswers] = useState({})
  const [file, setFile] = useState(null)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const vacancies = useVacancyList({})
  const open = (vacancies.data || []).filter((x) => !['closed', 'filled'].includes(x.status))
  const vac = useQuery({
    queryKey: ['hiring', 'vacancy', Number(v.vacancy_id)],
    queryFn: () => api.get(`/api/recruit/vacancies/${v.vacancy_id}`).then((r) => r.data),
    enabled: !!v.vacancy_id,
  })
  const set = (k) => (e) => { const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV((x) => ({ ...x, [k]: val })); setErrs((x) => ({ ...x, [k]: '', ...(k === 'email' ? { phone: '' } : {}) })); setFormErr('') }
  const save = useMutation({
    mutationFn: async () => {
      const body = {
        name: v.name.trim(), phone: v.phone.trim() || null, email: v.email.trim() || null, language: v.language, city: v.city.trim() || null,
        experience_years: numOrNull(v.experience_years), expected_pay: numOrNull(v.expected_pay), notice_days: numOrNull(v.notice_days),
        source: v.source, source_detail: v.source_detail.trim() || null, consent: v.consent, pool_consent: v.pool_consent,
        notes: v.notes.trim() || null, vacancy_id: v.vacancy_id ? Number(v.vacancy_id) : null,
        answers: v.vacancy_id ? Object.fromEntries(Object.entries(answers).filter(([, x]) => x !== '' && x !== null)) : null,
      }
      const out = (await api.post('/api/recruit/applicants', body)).data
      let upload = null
      if (file) {
        const fd = new FormData()
        fd.append('file', file)
        fd.append('kind', 'resume')
        try { upload = (await api.post(`/api/recruit/applicants/${out.applicant.id}/files`, fd)).data } catch (e) { upload = { error: e } }
      }
      return { ...out, upload }
    },
    onSuccess: (out) => {
      qc.invalidateQueries({ queryKey: ['hiring'] })
      toast.success(out.merged ? `Added to ${out.applicant.name}'s record` : `${out.applicant.name} added`)
      if (out.upload?.error) toast.error(errorText(out.upload.error, 'The resume could not be uploaded: add it on the applicant page'))
      onClose()
      navigate(`/hiring/applicants/${out.applicant.id}${out.application_id ? `?application=${out.application_id}` : ''}`)
    },
    onError: (e) => {
      const x = splitErrors(e, ['name', 'phone', 'email', 'experience_years', 'expected_pay', 'notice_days', 'city', 'source_detail', 'notes'], 'Could not add the applicant')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, RULES)
    if (!local.phone && !local.email && !v.phone.trim() && !v.email.trim()) local.phone = 'A phone number or an e-mail'
    if (file && file.size > MAX_FILE) local.file = 'Up to 10 MB'
    else if (file && !file.size) local.file = 'The file is empty'
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate()
  }
  const start = START(vacancyId)
  const dirty = !!file || Object.values(answers).some((x) => x !== '' && x !== null && x !== undefined) || Object.keys(start).some((k) => v[k] !== start[k])
  const close = () => confirmDiscard(dirty) && onClose()
  const busy = save.isPending
  const fid = (k) => `add-${k}`
  return (
    <Modal title="Add Applicant" titleId="add-applicant-title" onClose={close} testid="applicant-add-form" wide>
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field id={fid('name')} label="Name" required error={errs.name}>
            <input id={fid('name')} className="input" maxLength={120} autoComplete="off" value={v.name} onChange={set('name')} disabled={busy} {...errProps(fid('name'), errs.name)} />
          </Field>
          <Field id={fid('phone')} label="Phone" error={errs.phone}>
            <input id={fid('phone')} type="tel" className="input" dir="ltr" inputMode="tel" maxLength={20} value={v.phone} onChange={set('phone')} disabled={busy} {...errProps(fid('phone'), errs.phone)} data-testid="add-phone" />
          </Field>
          <Field id={fid('email')} label="E-mail" error={errs.email}>
            <input id={fid('email')} type="email" inputMode="email" maxLength={254} className="input" dir="ltr" value={v.email} onChange={set('email')} disabled={busy} {...errProps(fid('email'), errs.email)} data-testid="add-email" />
          </Field>
        </div>
        <DuplicateNote phone={v.phone} email={v.email} />
        <div className="grid gap-3 sm:grid-cols-3">
          <Field id={fid('language')} label="Their language">
            <select id={fid('language')} className="input" value={v.language} onChange={set('language')} disabled={busy}>
              {LANGS.map((l) => <option key={l.code} value={l.code}>{l.english}</option>)}
            </select>
          </Field>
          <Field id={fid('city')} label="City" error={errs.city}>
            <input id={fid('city')} className="input" maxLength={100} value={v.city} onChange={set('city')} disabled={busy} {...errProps(fid('city'), errs.city)} />
          </Field>
          <Field id={fid('experience_years')} label="Experience (years)" error={errs.experience_years}>
            <input id={fid('experience_years')} type="number" min="0" max="60" step="0.5" inputMode="decimal" className="input" value={v.experience_years} onChange={set('experience_years')} disabled={busy} {...errProps(fid('experience_years'), errs.experience_years)} />
          </Field>
          <Field id={fid('expected_pay')} label="Expected pay" error={errs.expected_pay}>
            <input id={fid('expected_pay')} type="number" min="0" step="any" inputMode="decimal" className="input" value={v.expected_pay} onChange={set('expected_pay')} disabled={busy} {...errProps(fid('expected_pay'), errs.expected_pay)} />
          </Field>
          <Field id={fid('notice_days')} label="Notice (days)" error={errs.notice_days}>
            <input id={fid('notice_days')} type="number" min="0" max="365" step="1" inputMode="numeric" className="input" value={v.notice_days} onChange={set('notice_days')} disabled={busy} {...errProps(fid('notice_days'), errs.notice_days)} />
          </Field>
          <Field id={fid('source')} label="Came through">
            <select id={fid('source')} className="input" value={v.source} onChange={set('source')} disabled={busy}>
              {Object.entries(CHANNELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
          <Field id={fid('source_detail')} label="Source detail" hint="e.g. gate poster, Naukri mail" error={errs.source_detail} className="sm:col-span-3">
            <input id={fid('source_detail')} className="input" maxLength={150} value={v.source_detail} onChange={set('source_detail')} disabled={busy} {...errProps(fid('source_detail'), errs.source_detail)} />
          </Field>
        </div>
        <Field id={fid('vacancy_id')} label="For a vacancy" hint="optional">
          <select id={fid('vacancy_id')} className="input" value={v.vacancy_id} onChange={(e) => { set('vacancy_id')(e); setAnswers({}) }} disabled={busy || !!vacancyId} data-testid="add-vacancy">
            <option value="">Only add to the talent records</option>
            {open.map((x) => <option key={x.id} value={x.id}>{x.code} · {x.title}{x.location ? ` · ${x.location}` : ''}</option>)}
          </select>
        </Field>
        {v.vacancy_id && (vac.data?.questions || []).length > 0 && (
          <fieldset className="rounded-lg border border-slate-200 p-3 space-y-2">
            <legend className="px-1 text-sm font-medium text-slate-700">Screening answers <span className="font-normal text-slate-400">(if you asked them)</span></legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {vac.data.questions.map((q) => <AnswerInput key={q.id} q={q} value={answers[q.id]} onChange={(x) => setAnswers((a) => ({ ...a, [q.id]: x }))} />)}
            </div>
          </fieldset>
        )}
        <div>
          <label className="label" htmlFor={fid('file')}>Resume <span className="font-normal text-slate-400">(PDF, Word, text, JPG or PNG, up to 10 MB; optional)</span></label>
          <input id={fid('file')} type="file" accept=".pdf,.docx,.doc,.txt,.jpg,.jpeg,.png,.webp" className="block w-full min-w-0 text-sm" onChange={(e) => { setFile(e.target.files?.[0] || null); setErrs((x) => ({ ...x, file: '' })) }} disabled={busy} {...errProps(fid('file'), errs.file)} />
          {errs.file && <p id={`${fid('file')}-error`} className="field-error" role="alert">{errs.file}</p>}
        </div>
        <Field id={fid('notes')} label="Notes" hint="HR only" error={errs.notes}>
          <textarea id={fid('notes')} className="input" rows={2} maxLength={4000} value={v.notes} onChange={set('notes')} disabled={busy} {...errProps(fid('notes'), errs.notes)} />
        </Field>
        <div className="space-y-2 rounded-lg bg-slate-50 p-3">
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5" checked={v.consent} onChange={set('consent')} disabled={busy} data-testid="add-consent" />
            <span>The person agreed that we keep their details for this application.</span></label>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5" checked={v.pool_consent} onChange={set('pool_consent')} disabled={busy} />
            <span>They also agreed to be contacted about other jobs (talent pool).</span></label>
          <p className="text-xs text-slate-500 flex items-start gap-1"><Info size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> Tick only what they actually agreed to. Their data is deleted after the retention period unless they keep it.</p>
        </div>
        <FormError text={formErr} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={busy} data-testid="add-save">{busy && <Loader2 size={15} className="animate-spin" />} {busy ? 'Adding…' : 'Add'}</button>
        </div>
      </form>
    </Modal>
  )
}
