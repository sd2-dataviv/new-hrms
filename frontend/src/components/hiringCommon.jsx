/* Roadmap 29 B–C: shared bits of the Hiring area (labels, badges, lookups, the questions / skills / rounds editors). */
import { useCallback, useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Plus, Trash2, ArrowUp, ArrowDown, X, AlertTriangle, Inbox, Loader2 } from 'lucide-react'
import api from '../services/api'
import { FieldError, errProps, errAt, usePeople } from './journeyCommon'
import { Modal } from './salaryCommon'
import EmptyState from './EmptyState'
import { dirOf } from '../i18n/langs'

export const STAGES = ['applied', 'screening', 'hr_review', 'shortlisted', 'interview', 'selected', 'rejected', 'withdrawn', 'on_hold']
export const STAGE_LABEL = {
  applied: 'Applied', screening: 'Screening', hr_review: 'HR review', shortlisted: 'Shortlisted', interview: 'Interview',
  selected: 'Selected', rejected: 'Rejected', withdrawn: 'Withdrawn', on_hold: 'On hold',
}
// selected is made from the interview panel (29 E), never by a move
export const MOVE_STAGES = STAGES.filter((s) => s !== 'selected')
// stages with a message for the candidate (recruit_applicants.TELL_KEYS)
export const TELL_STAGES = ['applied', 'shortlisted', 'on_hold', 'rejected']
export const VAC_STATUSES = ['draft', 'open', 'paused', 'closed', 'filled']
export const REQ_STATUSES = ['draft', 'pending', 'approved', 'rejected', 'cancelled', 'filled']
export const EMPLOYMENT = { full_time: 'Full time', part_time: 'Part time', contract: 'Contract', intern: 'Intern', seasonal: 'Seasonal' }
export const PAY_BASIS = { monthly: 'Monthly', daily: 'Daily', ctc_year: 'CTC a year' }
export const PER = { monthly: 'a month', daily: 'a day', ctc_year: 'a year (CTC)' }
export const DISCLOSURE = { none: 'Say nothing about pay', up_to: "'Up to' the maximum", range: 'The range' }
export const REQ_REASONS = { new: 'New position', replacement: 'Replacement', seasonal: 'Seasonal' }
export const QUESTION_KINDS = { yes_no: 'Yes / no', number: 'Number', choice: 'Choice', text: 'Short text' }
export const KNOCKOUT_OPS = { yes_no: ['eq'], number: ['eq', 'gte', 'lte'], choice: ['eq', 'in'], text: ['eq'] }
export const OP_LABEL = { eq: 'is', gte: 'at least', lte: 'at most', in: 'one of' }
export const ROUND_KINDS = { phone: 'Phone screen', trade_test: 'Trade test', technical: 'Technical', hr: 'HR', manager: 'Manager', video: 'Video' }
export const MODES = { in_person: 'In person', phone: 'Phone', video: 'Video' }
export const CHANNELS = {
  careers: 'Careers page', google: 'Google', meera: 'Meera chat', whatsapp: 'WhatsApp', qr: 'QR poster', referral: 'Referral',
  agency: 'Agency', email: 'E-mail', walk_in: 'Walk-in', talent_pool: 'Talent Pool', naukri: 'Naukri', naukrigulf: 'Naukrigulf',
  indeed: 'Indeed', linkedin: 'LinkedIn', bayt: 'Bayt', apna: 'Apna', workindia: 'WorkIndia', other: 'Other',
}
export const SCREENING = {
  pending: ['Not screened', 'slate'], asking: ['Screening', 'blue'], passed: ['Passed', 'green'],
  failed: ['Knocked out', 'red'], needs_hr: ['Needs HR', 'amber'],
}
export const HR_REASON = {
  out_of_band: 'Pay out of band', above_band: 'Pay above the band', notice: 'Notice too long', knockout_review: 'Knock-out to review',
  question: 'Has a question', asked_person: 'Asked for a person', low_confidence: 'Resume unclear', manual: 'Sent to HR',
}
const STATUS_TONE = {
  draft: 'slate', open: 'green', paused: 'amber', closed: 'slate', filled: 'blue', pending: 'amber', approved: 'green',
  rejected: 'red', cancelled: 'slate', applied: 'slate', screening: 'blue', hr_review: 'amber', shortlisted: 'green',
  interview: 'blue', selected: 'green', withdrawn: 'slate', on_hold: 'amber',
}
const TONES = {
  slate: 'bg-slate-100 text-slate-700', green: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15', amber: 'bg-amber-50 text-amber-800 ring-amber-600/20',
  red: 'bg-red-50 text-red-700 ring-red-600/15', blue: 'bg-sky-50 text-sky-700 ring-sky-600/15', brand: 'bg-brand-50 text-brand-700 ring-brand-600/15',
}

export const cap = (s) => (s ? String(s).charAt(0).toUpperCase() + String(s).slice(1).replace(/_/g, ' ') : '')
export const numOrNull = (v) => (v === '' || v === null || v === undefined || Number.isNaN(Number(v)) ? null : Number(v))
export const idOrNull = (v) => (v ? Number(v) : null)
export const csv = (s) => String(s || '').split(',').map((x) => x.trim()).filter(Boolean)
export const lines = (s) => String(s || '').split('\n').map((x) => x.trim()).filter(Boolean)

export function Badge({ tone = 'slate', children, testid, title }) {
  return <span className={`chip ${TONES[tone] || TONES.slate}`}
    data-testid={testid} title={title}>{children}</span>
}
export function StatusBadge({ status, testid }) {
  return <Badge tone={STATUS_TONE[status]} testid={testid}>{STAGE_LABEL[status] || cap(status)}</Badge>
}
export function ScreeningBadge({ screening, testid }) {
  if (!screening) return null
  const [label, tone] = SCREENING[screening] || [cap(screening), 'slate']
  return <Badge tone={tone} testid={testid}>{label}</Badge>
}

const SYM = { INR: '₹', AED: 'AED ', SAR: 'SAR ', USD: '$' }
export function money(n, currency = 'INR') {
  if (n === null || n === undefined || n === '') return ''
  return `${SYM[currency] ?? `${currency} `}${Number(n).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}
// What candidates will see (recruit_core.pay_text in English)
export function payPreview({ pay_disclosure, pay_min, pay_target, pay_max, pay_basis, currency }) {
  const per = PER[pay_basis] || ''
  const top = numOrNull(pay_max) ?? numOrNull(pay_target)
  if (pay_disclosure === 'up_to' && top) return `Pay up to ${money(top, currency)} ${per}`
  if (pay_disclosure === 'range' && numOrNull(pay_min) && top) return `Pay ${money(pay_min, currency)} to ${money(top, currency)} ${per}`
  return null
}

/* ─────────────────────────────────────────────── lookups */

// sites (with currency), departments, shifts and the manager's team, for HR and managers alike
export function useLookups(enabled = true) {
  return useQuery({ queryKey: ['hiring', 'lookups'], queryFn: () => api.get('/api/recruit/lookups').then((r) => r.data), enabled, retry: false, staleTime: 300_000 })
}
const part = (q, key) => ({ ...q, data: q.data ? q.data[key] : undefined })
export function useSites(enabled = true) { return part(useLookups(enabled), 'sites') }
export function useDepartments(enabled = true) { return part(useLookups(enabled), 'departments') }
export function useGrades(enabled = true) {
  return useQuery({ queryKey: ['hiring', 'grades'], queryFn: () => api.get('/api/pay-grades').then((r) => r.data), enabled, retry: false, staleTime: 300_000 })
}
export function useShifts(enabled = true) { return part(useLookups(enabled), 'shifts') }
export function useTemplates(active = true, enabled = true) {
  return useQuery({
    queryKey: ['hiring', 'templates', active],
    queryFn: () => api.get('/api/recruit/templates', { params: active === null ? {} : { active } }).then((r) => r.data),
    enabled, staleTime: 60_000,
  })
}
export function useVacancyList(params = {}, enabled = true) {
  return useQuery({
    queryKey: ['hiring', 'vacancies', params],
    queryFn: () => api.get('/api/recruit/vacancies', { params }).then((r) => r.data),
    enabled, staleTime: 30_000,
  })
}
export { usePeople }
export const staffOnly = (rows) => (rows || []).filter((p) => p.role === 'admin' || p.role === 'manager')

/* ─────────────────────────────────────────────── small pieces */

export function Field({ id, label, hint, error, children, className = '', required = false }) {
  return (
    <div className={`min-w-0 ${className}`}>
      <label htmlFor={id} className={required ? 'label label-req' : 'label'}>{label}{hint && <span className="font-normal text-slate-400"> ({hint})</span>}</label>
      {children}
      <FieldError id={`${id}-error`} text={error} />
    </div>
  )
}

export function ConfirmDialog({ title, children, confirmLabel = 'Confirm', cancelLabel = 'Cancel', danger = false, busy = false, onConfirm, onClose, testid, okTestid, cancelTestid }) {
  return (
    <Modal title={title} onClose={onClose} testid={testid}>
      <div className="space-y-4">
        <div className="text-sm text-slate-700 space-y-2 [overflow-wrap:anywhere]">{children}</div>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose}
            data-testid={cancelTestid || (testid ? `${testid}-cancel` : undefined)}>{cancelLabel}</button>
          <button type="button" className={danger ? 'btn bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-500/30' : 'btn-primary'}
            onClick={onConfirm} disabled={busy} data-testid={okTestid || (testid ? `${testid}-ok` : undefined)}>
            {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}{confirmLabel}</button>
        </div>
      </div>
    </Modal>
  )
}

// In place of window.confirm: `if (await ask({ title, text, confirmLabel, danger })) ...`; render `dialog` once
export function useConfirm() {
  const [asked, setAsked] = useState(null)
  const ask = useCallback((opts) => new Promise((resolve) => setAsked({ ...opts, resolve })), [])
  const answer = (yes) => { asked?.resolve(yes); setAsked(null) }
  const dialog = asked && (
    <ConfirmDialog title={asked.title || 'Are You Sure?'} confirmLabel={asked.confirmLabel} cancelLabel={asked.cancelLabel}
      danger={asked.danger} testid={asked.testid || 'confirm-dialog'} onConfirm={() => answer(true)} onClose={() => answer(false)}>
      <p className="whitespace-pre-line">{asked.text}</p>
    </ConfirmDialog>
  )
  return [ask, dialog]
}

// with a title: the shared EmptyState in a card; children alone keep the plain card
export function Empty({ children, testid, title, text, icon = Inbox, action, compact = false }) {
  if (title) return <div className="card"><EmptyState icon={icon} title={title} text={text ?? children} action={action} testid={testid} compact={compact} /></div>
  return <div className="card p-8 text-center text-sm text-slate-500" data-testid={testid}>{children}</div>
}

// Hindi / Arabic title + description of a vacancy or template: {hi: {title, description}, ar: {...}}
export function I18nFields({ idPrefix, value, onChange, disabled }) {
  const v = value || {}
  const set = (lang, k) => (e) => onChange({ ...v, [lang]: { ...(v[lang] || {}), [k]: e.target.value } })
  return (
    <details className="rounded-lg border border-slate-200 p-3">
      <summary className="cursor-pointer text-sm font-medium text-slate-700">Hindi and Arabic Text <span className="font-normal text-slate-400">(optional: the careers page and Meera use it)</span></summary>
      <div className="grid gap-3 sm:grid-cols-2 mt-3">
        {[['hi', 'Hindi'], ['ar', 'Arabic']].map(([lang, name]) => (
          <div key={lang} className="space-y-2" dir={dirOf(lang)} lang={lang}>
            <div><label className="label" htmlFor={`${idPrefix}-${lang}-title`}>{name} title</label>
              <input id={`${idPrefix}-${lang}-title`} className="input" maxLength={5000} value={v[lang]?.title || ''} onChange={set(lang, 'title')} disabled={disabled} /></div>
            <div><label className="label" htmlFor={`${idPrefix}-${lang}-desc`}>{name} description</label>
              <textarea id={`${idPrefix}-${lang}-desc`} className="input" rows={3} maxLength={5000} value={v[lang]?.description || ''} onChange={set(lang, 'description')} disabled={disabled} /></div>
          </div>
        ))}
      </div>
    </details>
  )
}
export function i18nToApi(v) {
  const out = {}
  for (const lang of ['hi', 'ar']) {
    const item = {}
    for (const k of ['title', 'description']) if ((v?.[lang]?.[k] || '').trim()) item[k] = v[lang][k].trim()
    if (Object.keys(item).length) out[lang] = item
  }
  return Object.keys(out).length ? out : null
}

/* ─────────────────────────────────────────────── list editors */

let seq = 0
const key = () => `k${++seq}`

function RowTools({ index, count, onMove, onRemove, what }) {
  const btn = 'p-2 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100 disabled:opacity-30 min-h-9 min-w-9 inline-flex items-center justify-center'
  return (
    <div className="flex items-center gap-0.5 shrink-0">
      <button type="button" className={btn} onClick={() => onMove(index, -1)} disabled={index === 0} aria-label={`Move ${what} ${index + 1} up`}><ArrowUp size={14} /></button>
      <button type="button" className={btn} onClick={() => onMove(index, 1)} disabled={index === count - 1} aria-label={`Move ${what} ${index + 1} down`}><ArrowDown size={14} /></button>
      <button type="button" className={`${btn} hover:text-red-600`} onClick={() => onRemove(index)} aria-label={`Remove ${what} ${index + 1}`}><Trash2 size={14} /></button>
    </div>
  )
}

function useList(value, onChange) {
  const update = (i, patch) => onChange(value.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  const remove = (i) => onChange(value.filter((_, j) => j !== i))
  const move = (i, d) => {
    const j = i + d
    if (j < 0 || j >= value.length) return
    const next = [...value]
    ;[next[i], next[j]] = [next[j], next[i]]
    onChange(next)
  }
  return { update, remove, move }
}

function ListError({ errors, prefix }) {
  const text = errors?.[prefix]
  if (!text) return null
  return <p className="text-xs text-red-600 flex items-center gap-1" role="alert"><AlertTriangle size={12} aria-hidden="true" /> {text}</p>
}

// questions: API <-> editor rows
export function questionsFromApi(list) {
  return (list || []).map((q) => ({
    _k: key(), id: q.id || '', text: q.text || '', kind: q.kind || 'yes_no', optionsText: (q.options || []).join(', '),
    required: !!q.required, ko: !!q.knockout, koOp: q.knockout?.op || 'eq',
    koValue: q.knockout ? (Array.isArray(q.knockout.value) ? q.knockout.value : String(q.knockout.value ?? '')) : '',
    hi: typeof q.i18n?.hi === 'string' ? q.i18n.hi : q.i18n?.hi?.text || '', ar: typeof q.i18n?.ar === 'string' ? q.i18n.ar : q.i18n?.ar?.text || '',
    hiOptions: (q.i18n?.hi?.options || []).join(', '), arOptions: (q.i18n?.ar?.options || []).join(', '),
  }))
}
export function questionsToApi(rows) {
  return (rows || []).map((q) => {
    const options = q.kind === 'choice' ? csv(q.optionsText) : []
    const i18n = {}
    for (const lang of ['hi', 'ar']) {
      const item = {}
      if (q[lang].trim()) item.text = q[lang].trim()
      const opts = csv(q[`${lang}Options`])
      if (q.kind === 'choice' && opts.length) item.options = opts
      if (Object.keys(item).length) i18n[lang] = item
    }
    let knockout = null
    if (q.ko) {
      let value = q.koValue
      if (q.kind === 'number') value = numOrNull(value)
      if (q.kind === 'choice' && q.koOp === 'in') value = Array.isArray(value) ? value : csv(value)
      if (q.kind === 'choice' && q.koOp !== 'in' && Array.isArray(value)) value = value[0] || ''
      knockout = { op: q.koOp, value }
    }
    return { ...(q.id ? { id: q.id } : {}), text: q.text.trim(), kind: q.kind, options, required: q.required || q.ko, knockout,
      i18n: Object.keys(i18n).length ? i18n : null }
  })
}
const newQuestion = () => ({ _k: key(), id: '', text: '', kind: 'yes_no', optionsText: '', required: false, ko: false, koOp: 'eq', koValue: 'yes', hi: '', ar: '', hiOptions: '', arOptions: '' })

function KnockoutValue({ id, q, onChange, error }) {
  const opts = csv(q.optionsText)
  const ep = errProps(id, error)
  if (q.kind === 'yes_no') {
    return (
      <select id={id} className="input" value={q.koValue || 'yes'} onChange={(e) => onChange(e.target.value)} {...ep}>
        <option value="yes">Yes</option><option value="no">No</option>
      </select>
    )
  }
  if (q.kind === 'number') return <input id={id} type="number" step="any" inputMode="decimal" className="input" value={q.koValue} onChange={(e) => onChange(e.target.value)} {...ep} />
  if (q.kind === 'choice' && q.koOp === 'in') {
    const chosen = Array.isArray(q.koValue) ? q.koValue : csv(q.koValue)
    return (
      <fieldset id={id} className="flex flex-wrap gap-x-3 gap-y-1" {...ep}>
        <legend className="sr-only">Passing answers</legend>
        {opts.length === 0 && <span className="text-xs text-slate-400">Add the options first</span>}
        {opts.map((o) => (
          <label key={o} className="flex items-center gap-1.5 text-sm">
            <input type="checkbox" checked={chosen.includes(o)} onChange={(e) => onChange(e.target.checked ? [...chosen, o] : chosen.filter((x) => x !== o))} /> {o}
          </label>
        ))}
      </fieldset>
    )
  }
  if (q.kind === 'choice') {
    return (
      <select id={id} className="input" value={Array.isArray(q.koValue) ? q.koValue[0] || '' : q.koValue} onChange={(e) => onChange(e.target.value)} {...ep}>
        <option value="">Choose…</option>
        {opts.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    )
  }
  return <input id={id} className="input" value={q.koValue} onChange={(e) => onChange(e.target.value)} {...ep} />
}

export function QuestionsEditor({ value, onChange, errors = {}, idPrefix = 'q', disabled = false }) {
  const { update, remove, move } = useList(value, onChange)
  return (
    <fieldset className="space-y-3" data-testid="questions-editor" disabled={disabled}>
      <legend className="text-sm font-semibold text-slate-900">Screening Questions</legend>
      <p className="text-xs text-slate-500">Meera asks these one at a time. A knock-out ends screening politely when the answer does not pass. Never ask about religion, caste, gender, marital status, children, age or a photo.</p>
      <ListError errors={errors} prefix="questions" />
      {value.map((q, i) => {
        const id = (f) => `${idPrefix}-${i}-${f}`
        const err = (f) => errAt(errors, `questions.${i}.${f}`)
        const rowErr = errors[`questions.${i}`]
        return (
          <div key={q._k} className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`question-${i}`}>
            <div className="flex items-start gap-2">
              <span className="text-xs font-semibold text-slate-400 pt-2.5 w-5 shrink-0">{i + 1}.</span>
              <div className="flex-1 min-w-0 grid gap-2 sm:grid-cols-[1fr_10rem]">
                <div>
                  <label className="sr-only" htmlFor={id('text')}>Question {i + 1}</label>
                  <input id={id('text')} className="input" maxLength={300} placeholder="e.g. Do you have an ITI certificate?" value={q.text}
                    onChange={(e) => update(i, { text: e.target.value })} {...errProps(id('text'), err('text'))} />
                  <FieldError id={`${id('text')}-error`} text={err('text')} />
                </div>
                <div>
                  <label className="sr-only" htmlFor={id('kind')}>Answer type</label>
                  <select id={id('kind')} className="input" value={q.kind}
                    onChange={(e) => update(i, { kind: e.target.value, koOp: 'eq', koValue: e.target.value === 'yes_no' ? 'yes' : '' })}>
                    {Object.entries(QUESTION_KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </div>
              </div>
              <RowTools index={i} count={value.length} onMove={move} onRemove={remove} what="question" />
            </div>
            <div className="ps-7 space-y-2">
              {q.kind === 'choice' && (
                <div>
                  <label className="label" htmlFor={id('options')}>Options <span className="font-normal text-slate-400">(commas between)</span></label>
                  <input id={id('options')} className="input" placeholder="Day, Night, Both" value={q.optionsText}
                    onChange={(e) => update(i, { optionsText: e.target.value })} {...errProps(id('options'), err('options'))} />
                  <FieldError id={`${id('options')}-error`} text={err('options')} />
                </div>
              )}
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={q.required || q.ko} disabled={q.ko}
                  onChange={(e) => update(i, { required: e.target.checked })} /> Required</label>
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={q.ko}
                  onChange={(e) => update(i, { ko: e.target.checked })} data-testid={`question-${i}-ko`} /> Knock-out</label>
              </div>
              {q.ko && (
                <div className="grid gap-2 sm:grid-cols-[10rem_1fr] items-start">
                  <div>
                    <label className="label" htmlFor={id('ko-op')}>Passes when the answer</label>
                    <select id={id('ko-op')} className="input" value={q.koOp} onChange={(e) => update(i, { koOp: e.target.value, koValue: e.target.value === 'in' ? [] : '' })}>
                      {KNOCKOUT_OPS[q.kind].map((op) => <option key={op} value={op}>{OP_LABEL[op]}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="label" htmlFor={id('ko-value')}>Value</label>
                    <KnockoutValue id={id('ko-value')} q={q} onChange={(val) => update(i, { koValue: val })} error={err('knockout')} />
                    <FieldError id={`${id('ko-value')}-error`} text={err('knockout')} />
                  </div>
                </div>
              )}
              <details>
                <summary className="cursor-pointer text-xs text-brand-700">Hindi / Arabic{(q.hi || q.ar) ? ' (added)' : ''}</summary>
                <div className="grid gap-2 sm:grid-cols-2 mt-2">
                  {[['hi', 'Hindi'], ['ar', 'Arabic']].map(([lang, name]) => (
                    <div key={lang} className="space-y-2" dir={dirOf(lang)} lang={lang}>
                      <div><label className="label" htmlFor={id(lang)}>{name} question</label>
                        <input id={id(lang)} className="input" value={q[lang]} onChange={(e) => update(i, { [lang]: e.target.value })} /></div>
                      {q.kind === 'choice' && (
                        <div><label className="label" htmlFor={id(`${lang}-opt`)}>{name} options <span className="font-normal text-slate-400">(same order)</span></label>
                          <input id={id(`${lang}-opt`)} className="input" value={q[`${lang}Options`]} onChange={(e) => update(i, { [`${lang}Options`]: e.target.value })} /></div>
                      )}
                    </div>
                  ))}
                </div>
                <FieldError id={`${id('i18n')}-error`} text={err('i18n')} />
              </details>
              {rowErr && <FieldError id={`${id('row')}-error`} text={rowErr} />}
            </div>
          </div>
        )
      })}
      {value.length < 30 && (
        <button type="button" className="btn-secondary text-sm" onClick={() => onChange([...value, newQuestion()])} data-testid="question-add">
          <Plus size={15} /> Add a Question
        </button>
      )}
    </fieldset>
  )
}

export function skillsFromApi(list) {
  return (list || []).map((s) => (typeof s === 'string' ? { _k: key(), name: s, weight: 1, keywordsText: '' }
    : { _k: key(), name: s.name || '', weight: s.weight || 1, keywordsText: (s.keywords || []).join(', ') }))
}
export const skillsToApi = (rows) => (rows || []).map((s) => ({ name: s.name.trim(), weight: Number(s.weight) || 1, keywords: csv(s.keywordsText) }))

export function SkillsEditor({ value, onChange, errors = {}, idPrefix = 'sk', disabled = false }) {
  const { update, remove, move } = useList(value, onChange)
  return (
    <fieldset className="space-y-3" data-testid="skills-editor" disabled={disabled}>
      <legend className="text-sm font-semibold text-slate-900">Skills (Nice to Have)</legend>
      <p className="text-xs text-slate-500">They make the match score (0–100). A higher weight counts more; keywords are other words that mean the same skill.</p>
      <ListError errors={errors} prefix="skills" />
      {value.map((s, i) => {
        const id = (f) => `${idPrefix}-${i}-${f}`
        const err = (f) => errAt(errors, `skills.${i}.${f}`)
        return (
          <div key={s._k} className="flex items-start gap-2" data-testid={`skill-${i}`}>
            <div className="flex-1 min-w-0 grid gap-2 sm:grid-cols-[1fr_7rem_1.4fr]">
              <div>
                <label className="label" htmlFor={id('name')}>Skill</label>
                <input id={id('name')} className="input" maxLength={80} placeholder="CNC operation" value={s.name} onChange={(e) => update(i, { name: e.target.value })}
                  {...errProps(id('name'), err('name'))} />
                <FieldError id={`${id('name')}-error`} text={err('name')} />
              </div>
              <div>
                <label className="label" htmlFor={id('weight')}>Weight</label>
                <select id={id('weight')} className="input" value={s.weight} onChange={(e) => update(i, { weight: Number(e.target.value) })} {...errProps(id('weight'), err('weight'))}>
                  {[1, 2, 3, 4, 5].map((w) => <option key={w} value={w}>{w}</option>)}
                </select>
                <FieldError id={`${id('weight')}-error`} text={err('weight')} />
              </div>
              <div>
                <label className="label" htmlFor={id('kw')}>Keywords <span className="font-normal text-slate-400">(commas between)</span></label>
                <input id={id('kw')} className="input" placeholder="Fanuc, VMC" value={s.keywordsText} onChange={(e) => update(i, { keywordsText: e.target.value })} />
              </div>
            </div>
            <div className="pt-6"><RowTools index={i} count={value.length} onMove={move} onRemove={remove} what="skill" /></div>
          </div>
        )
      })}
      {value.length < 40 && (
        <button type="button" className="btn-secondary text-sm" onClick={() => onChange([...value, { _k: key(), name: '', weight: 3, keywordsText: '' }])} data-testid="skill-add">
          <Plus size={15} /> Add a Skill
        </button>
      )}
    </fieldset>
  )
}

export function roundsFromApi(list) {
  return (list || []).map((r) => ({ _k: key(), name: r.name || '', kind: r.kind || 'hr', minutes: r.minutes || 30, mode: r.mode || 'in_person',
    interviewer_ids: r.interviewer_ids || [], scorecardText: (r.scorecard || []).join('\n') }))
}
export const roundsToApi = (rows) => (rows || []).map((r) => ({ name: r.name.trim(), kind: r.kind, minutes: Number(r.minutes) || 30, mode: r.mode,
  interviewer_ids: r.interviewer_ids, scorecard: lines(r.scorecardText) }))

// Several people from HR's list (GET /api/employees); chips with a remove button
export function PeoplePicker({ id, label, value = [], onChange, people = [], disabled }) {
  const byId = Object.fromEntries(people.map((p) => [p.id, p]))
  const left = people.filter((p) => !value.includes(p.id))
  return (
    <div>
      <label className="label" htmlFor={id}>{label}</label>
      {value.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 mb-1.5" aria-label={`${label}: chosen`}>
          {value.map((pid) => (
            <li key={pid} className="inline-flex items-center gap-1 rounded-full bg-brand-50 text-brand-700 text-xs ps-2.5 pe-1 py-0.5">
              {byId[pid]?.name || `#${pid}`}
              <button type="button" className="p-1 rounded-full hover:bg-brand-100" onClick={() => onChange(value.filter((x) => x !== pid))}
                aria-label={`Remove ${byId[pid]?.name || pid}`} disabled={disabled}><X size={12} /></button>
            </li>
          ))}
        </ul>
      )}
      <select id={id} className="input" value="" disabled={disabled} onChange={(e) => e.target.value && onChange([...value, Number(e.target.value)])}>
        <option value="">Add a person…</option>
        {left.map((p) => <option key={p.id} value={p.id}>{p.name}{p.designation ? ` · ${p.designation}` : ''}</option>)}
      </select>
    </div>
  )
}

export function RoundsEditor({ value, onChange, errors = {}, idPrefix = 'rd', disabled = false, people = [] }) {
  const { update, remove, move } = useList(value, onChange)
  return (
    <fieldset className="space-y-3" data-testid="rounds-editor" disabled={disabled}>
      <legend className="text-sm font-semibold text-slate-900">Interview Rounds</legend>
      <p className="text-xs text-slate-500">In order. Each round's scorecard lists what the interviewers mark (one line each).</p>
      <ListError errors={errors} prefix="rounds" />
      {value.map((r, i) => {
        const id = (f) => `${idPrefix}-${i}-${f}`
        const err = (f) => errAt(errors, `rounds.${i}.${f}`)
        return (
          <div key={r._k} className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`round-${i}`}>
            <div className="flex items-start gap-2">
              <div className="flex-1 min-w-0 grid gap-2 sm:grid-cols-4">
                <div className="sm:col-span-2">
                  <label className="label" htmlFor={id('name')}>Round {i + 1}</label>
                  <input id={id('name')} className="input" maxLength={100} placeholder="Trade test" value={r.name} onChange={(e) => update(i, { name: e.target.value })}
                    {...errProps(id('name'), err('name'))} />
                  <FieldError id={`${id('name')}-error`} text={err('name')} />
                </div>
                <div>
                  <label className="label" htmlFor={id('kind')}>Kind</label>
                  <select id={id('kind')} className="input" value={r.kind} onChange={(e) => update(i, { kind: e.target.value })}>
                    {Object.entries(ROUND_KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </div>
                <div>
                  <label className="label" htmlFor={id('minutes')}>Minutes</label>
                  <input id={id('minutes')} type="number" min="5" max="480" step="1" inputMode="numeric" className="input" value={r.minutes} onChange={(e) => update(i, { minutes: e.target.value })}
                    {...errProps(id('minutes'), err('minutes'))} />
                  <FieldError id={`${id('minutes')}-error`} text={err('minutes')} />
                </div>
                <div>
                  <label className="label" htmlFor={id('mode')}>Mode</label>
                  <select id={id('mode')} className="input" value={r.mode} onChange={(e) => update(i, { mode: e.target.value })}>
                    {Object.entries(MODES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </div>
                <div className="sm:col-span-3">
                  <PeoplePicker id={id('people')} label="Interviewers" value={r.interviewer_ids} people={people} disabled={disabled}
                    onChange={(ids) => update(i, { interviewer_ids: ids })} />
                </div>
                <div className="sm:col-span-4">
                  <label className="label" htmlFor={id('card')}>Scorecard <span className="font-normal text-slate-400">(one criterion a line)</span></label>
                  <textarea id={id('card')} className="input" rows={2} placeholder={'Reads a drawing\nSafety habits'} value={r.scorecardText}
                    onChange={(e) => update(i, { scorecardText: e.target.value })} />
                </div>
              </div>
              <RowTools index={i} count={value.length} onMove={move} onRemove={remove} what="round" />
            </div>
          </div>
        )
      })}
      {value.length < 10 && (
        <button type="button" className="btn-secondary text-sm" data-testid="round-add"
          onClick={() => onChange([...value, { _k: key(), name: '', kind: 'hr', minutes: 30, mode: 'in_person', interviewer_ids: [], scorecardText: '' }])}>
          <Plus size={15} /> Add a Round
        </button>
      )}
    </fieldset>
  )
}

// Problems in the three editors before sending, keyed as the server keys them (recruit_vacancies.validate_*)
export function editorErrors(questions = [], skills = [], rounds = []) {
  const out = {}
  questions.forEach((q, i) => {
    const n = q.text.trim().length
    if (n < 3 || n > 300) out[`questions.${i}.text`] = 'The question, 3 to 300 characters'
    if (q.kind === 'choice' && csv(q.optionsText).length < 2) out[`questions.${i}.options`] = 'A choice needs at least two options'
    if (q.ko) {
      const val = q.koValue
      const empty = Array.isArray(val) ? !val.length : !String(val ?? '').trim()
      if (empty) out[`questions.${i}.knockout`] = 'The answer that passes'
      else if (q.kind === 'number' && !Number.isFinite(Number(val))) out[`questions.${i}.knockout`] = 'The knock-out value is a number'
    }
  })
  skills.forEach((s, i) => { if (!s.name.trim()) out[`skills.${i}.name`] = 'A skill needs a name' })
  rounds.forEach((r, i) => {
    if (!r.name.trim()) out[`rounds.${i}.name`] = 'A round needs a name'
    const m = Number(r.minutes)
    if (String(r.minutes).trim() !== '' && (!Number.isFinite(m) || m < 5 || m > 480)) out[`rounds.${i}.minutes`] = 'Minutes: 5 to 480'
  })
  return out
}

/* ─────────────────────────────────────────────── misc hooks */

export function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

// Scroll a row into view once (for ?id= / ?application= links)
export function useScrollTo(id, ready) {
  const done = useRef(false)
  useEffect(() => {
    if (!id || !ready || done.current) return
    const el = document.getElementById(id)
    if (el) { el.scrollIntoView({ block: 'center' }); done.current = true }
  }, [id, ready])
}
