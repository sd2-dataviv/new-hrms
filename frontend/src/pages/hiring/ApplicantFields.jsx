import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, CheckCircle2, Save, Plus, Trash2, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { checkForm, focusFirstError } from '../../services/validate'
import { errProps, FieldError, fmtWhen } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Badge, CHANNELS, csv, lines, numOrNull } from '../../components/hiringCommon'
import { LANGS } from '../../i18n/langs'

const SCALARS = [
  ['name', 'Name'], ['phone', 'Phone'], ['email', 'E-mail'], ['city', 'City'], ['experience_years', 'Experience (years)', 'number'],
  ['current_employer', 'Current employer'], ['current_pay', 'Current pay', 'number'], ['expected_pay', 'Expected pay', 'number'],
  ['notice_days', 'Notice (days)', 'number'],
]
// routers/recruit.py ApplicantIn
const RULES = {
  name: { required: true, label: 'Name', min: 2, max: 120 },
  phone: { min: 6, max: 20 },
  email: { pattern: 'email', max: 254 },
  city: { max: 100 },
  experience_years: { number: true, minNum: 0, maxNum: 60 },
  current_employer: { max: 150 },
  current_pay: { number: true, minNum: 0 },
  expected_pay: { number: true, minNum: 0 },
  notice_days: { number: true, integer: true, minNum: 0, maxNum: 365 },
  source_detail: { max: 150 },
}
const INPUT_MODE = { phone: 'tel', email: 'email', experience_years: 'decimal', current_pay: 'decimal', expected_pay: 'decimal', notice_days: 'numeric' }
const LISTS = [['skills', 'Skills'], ['certifications', 'Certifications'], ['languages', 'Languages'], ['tags', 'Tags']]
const PARSE = { none: ['Not read', 'slate'], pending: ['Reading the photo…', 'blue'], parsed: ['Read: to check', 'amber'], failed: ['Could not read', 'red'], checked: ['Checked by HR', 'green'] }
const str = (x) => (x === null || x === undefined ? '' : String(x))
const listText = (x) => (Array.isArray(x) ? x.map((i) => (typeof i === 'string' ? i : Object.values(i || {}).filter(Boolean).join(', '))).join(', ') : str(x))
let ek = 0

function fromApplicant(a) {
  const out = {}
  for (const [k] of SCALARS) out[k] = str(a[k])
  for (const [k] of LISTS) out[k] = (a[k] || []).join(', ')
  out.language = a.language || 'en'
  out.education = (a.education || []).map((e) => (typeof e === 'string' ? e : Object.values(e || {}).filter(Boolean).join(', '))).join('\n')
  out.employers = (a.employers || []).map((e) => ({ _k: `e${++ek}`, name: e?.name || '', title: e?.title || '', from: str(e?.from), to: str(e?.to) }))
  out.source = a.source || ''
  out.source_detail = a.source_detail || ''
  return out
}
function toApi(f) {
  const body = {}
  for (const [k, , type] of SCALARS) body[k] = type === 'number' ? numOrNull(f[k]) : (f[k].trim() || null)
  body.name = f.name.trim()
  for (const [k] of LISTS) body[k] = csv(f[k])
  body.language = f.language
  body.education = lines(f.education)
  body.employers = f.employers.filter((e) => e.name.trim() || e.title.trim()).map((e) => ({ name: e.name.trim(), title: e.title.trim(), from: e.from.trim() || null, to: e.to.trim() || null }))
  body.source = f.source || null
  body.source_detail = f.source_detail.trim() || null
  return body
}

function Parsed({ value, current, onUse, label }) {
  const text = listText(value)
  if (!text || text === listText(current)) return null
  return (
    <p className="mt-1 text-xs text-slate-500 flex items-start gap-1.5" data-testid="parsed-hint">
      <span className="min-w-0 break-words">Resume: <span className="text-slate-700">{text}</span></span>
      {onUse && <button type="button" className="text-brand-700 underline shrink-0" onClick={onUse} aria-label={`Use the resume's ${label}`}>Use</button>}
    </p>
  )
}

/* The applicant's fields, each with what the resume reading found beside it; HR edits, saves, and marks them checked. */
export default function ApplicantFields({ applicant, hr }) {
  const qc = useQueryClient()
  const a = applicant
  const [f, setF] = useState(() => fromApplicant(a))
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const parsed = a.parsed?.fields || {}
  const ro = !hr || a.erased
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })); setFormErr('') }
  const use = (k) => () => {
    const val = parsed[k]
    if (k === 'employers') setF((x) => ({ ...x, employers: (val || []).map((e) => ({ _k: `e${++ek}`, name: e?.name || '', title: e?.title || '', from: str(e?.from), to: str(e?.to) })) }))
    else if (k === 'education') setF((x) => ({ ...x, education: (val || []).map((e) => (typeof e === 'string' ? e : Object.values(e || {}).join(', '))).join('\n') }))
    else setF((x) => ({ ...x, [k]: Array.isArray(val) ? val.join(', ') : str(val) }))
  }
  const onErr = (e, fallback) => {
    const x = splitErrors(e, (k) => [...SCALARS.map((s) => s[0]), 'language', 'source_detail'].includes(k), fallback)
    setErrs(x.fields)
    setFormErr(x.text)
    toast.error(x.toast)
    focusFirstError()
  }
  const save = useMutation({
    mutationFn: () => api.put(`/api/recruit/applicants/${a.id}`, toApi(f)).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('Saved') },
    onError: (e) => onErr(e, 'Could not save'),
  })
  const checked = useMutation({
    mutationFn: () => api.post(`/api/recruit/applicants/${a.id}/checked`, toApi(f)).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('Marked checked: the score uses these fields') },
    onError: (e) => onErr(e, 'Could not mark it checked'),
  })
  const busy = save.isPending || checked.isPending
  const valid = () => {
    const out = checkForm(f, RULES)
    if (!out.phone && !out.email && !f.phone.trim() && !f.email.trim()) out.phone = 'A phone number or an e-mail'
    if (Object.keys(out).length) { setErrs(out); setFormErr(''); focusFirstError(); return false }
    return true
  }
  const submit = (e) => {
    e.preventDefault()
    if (valid()) save.mutate()
  }
  const [plabel, ptone] = PARSE[a.parse_status] || [a.parse_status, 'slate']
  const id = (k) => `apf-${k}`
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" aria-labelledby="ap-fields-h" data-testid="applicant-fields">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="ap-fields-h" className="text-sm font-semibold text-slate-900 me-auto">Details</h3>
        <Badge tone={ptone} testid="applicant-parse-status">{plabel}</Badge>
        {a.parse_confidence !== null && a.parse_confidence !== undefined && a.parse_status === 'parsed' && (
          <span className="text-xs text-slate-500">confidence {Math.round(a.parse_confidence * 100)}%</span>
        )}
      </div>
      {a.parsed?.note && <p className="text-xs text-slate-600 flex items-start gap-1.5 rounded-md bg-amber-50 p-2"><Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> {a.parsed.note}</p>}
      {a.parsed?.at && a.parsed?.method && <p className="text-xs text-slate-400" data-testid="applicant-parse-how">Resume read {fmtWhen(a.parsed.at)} ({a.parsed.method === 'ai' ? 'AI' : 'patterns only'}{a.parsed.ocr ? `, from a photo by ${a.parsed.ocr.model}` : ''}). Its values show under each field where they differ.</p>}
      <fieldset disabled={ro || busy} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          {SCALARS.map(([k, label, type]) => (
            <div key={k}>
              <label className={k === 'name' ? 'label label-req' : 'label'} htmlFor={id(k)}>{label}</label>
              <input id={id(k)} className="input" type={type || (k === 'email' ? 'email' : k === 'phone' ? 'tel' : 'text')} step={type === 'number' ? (k === 'notice_days' ? '1' : 'any') : undefined}
                min={type === 'number' ? 0 : undefined} max={RULES[k]?.maxNum} maxLength={RULES[k]?.max} inputMode={INPUT_MODE[k]} dir={['phone', 'email'].includes(k) ? 'ltr' : undefined}
                value={f[k]} onChange={set(k)} {...errProps(id(k), errs[k])} />
              <FieldError id={`${id(k)}-error`} text={errs[k]} />
              {!ro && <Parsed value={parsed[k]} current={f[k]} onUse={use(k)} label={label} />}
              {a.parse_status === 'parsed' && (a.parsed?.check || []).includes(k) && <p className="mt-1 text-xs text-amber-700" data-testid={`ocr-check-${k}`}>Read from a photo: check it</p>}
            </div>
          ))}
          <div>
            <label className="label" htmlFor={id('language')}>Their language</label>
            <select id={id('language')} className="input" value={f.language} onChange={set('language')}>
              {LANGS.map((l) => <option key={l.code} value={l.code}>{l.english}</option>)}
            </select>
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {LISTS.map(([k, label]) => (
            <div key={k}>
              <label className="label" htmlFor={id(k)}>{label} <span className="font-normal text-slate-400">(commas between)</span></label>
              <input id={id(k)} className="input" value={f[k]} onChange={set(k)} />
              {!ro && k !== 'tags' && <Parsed value={parsed[k]} current={csv(f[k])} onUse={use(k)} label={label} />}
            </div>
          ))}
        </div>
        <div>
          <label className="label" htmlFor={id('education')}>Education <span className="font-normal text-slate-400">(one a line)</span></label>
          <textarea id={id('education')} className="input" rows={2} value={f.education} onChange={set('education')} />
          {!ro && <Parsed value={parsed.education} current={lines(f.education)} onUse={use('education')} label="education" />}
        </div>
        <div className="space-y-2">
          <p className="label !mb-0">Employers</p>
          {f.employers.map((e, i) => (
            <div key={e._k} className="grid gap-2 grid-cols-2 sm:grid-cols-[1fr_1fr_6rem_6rem_auto] items-end">
              {[['name', 'Company'], ['title', 'Role'], ['from', 'From'], ['to', 'To']].map(([k, l]) => (
                <div key={k}><label className="sr-only" htmlFor={id(`emp-${i}-${k}`)}>{l} {i + 1}</label>
                  <input id={id(`emp-${i}-${k}`)} className="input" placeholder={l} value={e[k]}
                    onChange={(ev) => setF((x) => ({ ...x, employers: x.employers.map((y, j) => (j === i ? { ...y, [k]: ev.target.value } : y)) }))} /></div>
              ))}
              <button type="button" className="p-2 rounded-md text-slate-400 hover:text-red-600 hover:bg-slate-100 min-h-10" aria-label={`Remove employer ${i + 1}`}
                onClick={() => setF((x) => ({ ...x, employers: x.employers.filter((_, j) => j !== i) }))}><Trash2 size={15} /></button>
            </div>
          ))}
          {!ro && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setF((x) => ({ ...x, employers: [...x.employers, { _k: `e${++ek}`, name: '', title: '', from: '', to: '' }] }))}><Plus size={13} /> Add an Employer</button>}
          {!ro && <Parsed value={(parsed.employers || []).map((e) => [e?.title, e?.name].filter(Boolean).join(' at '))} current={f.employers.map((e) => [e.title, e.name].filter(Boolean).join(' at '))} onUse={use('employers')} label="employers" />}
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor={id('source')}>Came through</label>
            <select id={id('source')} className="input" value={f.source} onChange={set('source')}>
              <option value="">—</option>
              {Object.entries(CHANNELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor={id('source_detail')}>Source detail</label>
            <input id={id('source_detail')} className="input" maxLength={150} value={f.source_detail} onChange={set('source_detail')} {...errProps(id('source_detail'), errs.source_detail)} />
            <FieldError id={`${id('source_detail')}-error`} text={errs.source_detail} />
          </div>
        </div>
      </fieldset>
      {!ro && (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <div className="me-auto min-w-0"><FormError text={formErr} /></div>
          <button type="submit" className="btn-secondary" disabled={busy} data-testid="applicant-save">{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save'}</button>
          <button type="button" className="btn-primary" disabled={busy} onClick={() => valid() && checked.mutate()} data-testid="applicant-checked"
            title="Saves these fields as correct; the score is worked out again">
            {checked.isPending ? <Loader2 size={15} className="animate-spin" /> : <CheckCircle2 size={15} />} {checked.isPending ? 'Saving…' : 'Mark Checked'}
          </button>
        </div>
      )}
    </form>
  )
}
