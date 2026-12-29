import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import {
  AlertTriangle, ArrowLeft, CalendarClock, CalendarDays, Camera, Check, CheckCircle2, ChevronRight, ClipboardList, FileSignature, FileText, Info, Loader2,
  MapPin, Plus, RotateCcw, ScrollText, Send, Timer, Trash2, Upload, UserRound,
} from 'lucide-react'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { focusFirstError, formatProblem } from '../services/validate'
import LoadError from '../components/LoadError'
import LinkCodeStep, { PUBLIC, Problem, isGone, readSession, sayError, statusOf, useLongDate, usePayText, writeSession } from '../components/linkCommon'
import LetterPages from '../components/LetterPages'
import SignaturePad from '../components/SignaturePad'
import { blobError } from '../components/expenseCommon'
import { useI18n, LanguagePicker, fillParts } from '../i18n'

/* Phase 11 C: pre-boarding, opened from the WhatsApp / SMS link on the joiner's own phone.
 * The people are often new to smartphones: one step per screen, big text and buttons, plain
 * words, "Step 3 of 7", a "Saved" tick per step. The server keeps everything, so the page
 * picks up where they left off (the form is fetched again every time it opens).
 *   GET  /api/public/join/{token}                      hello; is a code needed (then the code step, shared with /offer)
 *   GET  .../form (X-Link-Session)                     sections + states, what they filled in, files, what is missing,
 *                                                      documents owed with due dates and form sign links, the first days' meetings (Phase 5)
 *   PUT  .../sections/{key} {data}                     personal / bank / ids / nominees / consent  (422 per field)
 *   POST .../files (multipart kind, slot, file)        documents and the 3 face photos (faces come back with a check)
 *   DELETE .../files/{id}
 *   POST .../submit                                    everything there -> HR checks it
 *   GET  .../appointment, POST .../appointment/accept  the appointment letter, once HR sent it (page images, drawn signature)
 *   GET  .../policies/{id}/file, POST .../ack          §77: company policies to accept before Day 1 (they never hold up sending) */

const SECTIONS = ['personal', 'bank', 'ids', 'nominees', 'documents', 'faces', 'consent']
const DONE = ['filled', 'submitted', 'verified']
const LOCKED = ['submitted', 'verified']
const FACE_SLOTS = [1, 2, 3]
const MAX_FILE = 8 * 1024 * 1024
const IBAN_LEN = { AE: 23, SA: 24, QA: 29, KW: 30, OM: 23, BH: 22 }
const NATIONALITIES = ['IN', 'PK', 'BD', 'NP', 'LK', 'PH', 'ID', 'MM', 'AF', 'EG', 'SD', 'YE', 'JO', 'SY', 'LB', 'ET', 'KE', 'UG', 'GH', 'NG',
  'AE', 'SA', 'QA', 'KW', 'OM', 'BH', 'JM']
const sessionKey = (token) => `join-session:${token}`
const screenKey = (token) => `join-screen:${token}`

// A link that no longer works (not "this part is not needed" or "file not found", which are 404s too)
const linkGone = (e) => statusOf(e) === 410 || (statusOf(e) === 404 && /link/i.test(String(e?.response?.data?.detail || '')))
const mb = (n) => (Number(n || 0) / 1024 / 1024).toFixed(1)
const sizeText = (n) => (Number(n) >= 1024 * 1024 ? `${mb(n)} MB` : `${Math.max(1, Math.round(Number(n || 0) / 1024))} KB`)
const statusIn = (f, k) => f?.sections?.[k]?.status || 'empty'

function countryName(code, locale) {
  try { return new Intl.DisplayNames([locale], { type: 'region' }).of(code) || code } catch { return code }
}

/* ─────────────────────────────────────────────────────────────── bits */

function Shell({ children }) {
  const { t } = useI18n()
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 overflow-x-hidden">
      <header className="bg-white border-b border-slate-200">
        <div className="max-w-xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <p className="text-lg font-semibold flex items-center gap-2 min-w-0">
            <ClipboardList size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
            <span className="truncate">{t('join.title')}</span>
          </p>
          <LanguagePicker compact save={false} />
        </div>
      </header>
      <main className="max-w-xl mx-auto px-4 py-5 space-y-4 text-base">{children}</main>
    </div>
  )
}

function Loading({ text }) {
  return <p className="flex items-center gap-2 text-base text-slate-600 py-6" role="status"><Loader2 size={20} className="animate-spin" aria-hidden="true" /> {text}</p>
}

function LinkGone({ message }) {
  const { t } = useI18n()
  return (
    <div className="card p-5 space-y-2 border-amber-200 bg-amber-50/60" role="alert" data-testid="join-link-error">
      <p className="flex items-start gap-2 text-lg font-medium text-amber-900">
        <AlertTriangle size={20} className="mt-1 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{message}</span>
      </p>
      <p className="text-base text-amber-900/80">{t('join.questions')}</p>
    </div>
  )
}

function Bar({ value, label, testid }) {
  const v = Math.round(Math.max(0, Math.min(1, Number(value) || 0)) * 100)
  return (
    <div className="h-3 rounded-full bg-slate-200 overflow-hidden" role="progressbar" aria-valuenow={v} aria-valuemin={0} aria-valuemax={100}
      aria-label={label} data-testid={testid}>
      <div className={`h-full rounded-full ${v >= 100 ? 'bg-emerald-500' : 'bg-brand-600'}`} style={{ width: `${v}%` }} />
    </div>
  )
}

const STATE = {
  empty: ['join.st.empty', 'bg-slate-100 text-slate-700'],
  filled: ['join.st.filled', 'bg-emerald-50 text-emerald-800 border border-emerald-200'],
  submitted: ['join.st.submitted', 'bg-sky-50 text-sky-800 border border-sky-200'],
  verified: ['join.st.verified', 'bg-emerald-600 text-white'],
  returned: ['join.st.returned', 'bg-red-600 text-white'],
}
function StateBadge({ status, testid }) {
  const { t } = useI18n()
  const [key, tone] = STATE[status] || STATE.empty
  return <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-sm font-medium ${tone}`} data-testid={testid}>{t(key)}</span>
}

function Field({ id, label, hint, error, optional, children }) {
  const { t } = useI18n()
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-base font-medium text-slate-800">
        {label}{optional && <span className="font-normal text-slate-500"> {t('join.optional')}</span>}
      </label>
      {hint && <p id={`${id}-hint`} className="text-sm text-slate-600">{hint}</p>}
      {children}
      {error && <p id={`${id}-error`} className="text-base text-red-700" role="alert" data-testid={`${id}-error`}>{error}</p>}
    </div>
  )
}
const describe = (id, hint, error) => ({
  'aria-invalid': error ? true : undefined,
  'aria-describedby': [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ') || undefined,
})

function BigButton({ pending, disabled, children, className = 'btn-primary', ...rest }) {
  return (
    <button {...rest} className={`${className} w-full min-h-12 text-lg justify-center`} disabled={!!(pending || disabled)}>
      {pending && <Loader2 size={20} className="animate-spin" aria-hidden="true" />}
      {children}
    </button>
  )
}

/* Save one section: every field problem from the server goes under its field (and the first gets the focus) */
function useSaveSection(ctx, k, idFor, onSaved) {
  const { t } = useI18n()
  const [errors, setErrors] = useState({})
  const [err, setErr] = useState('')
  const m = useMutation({
    mutationFn: (data) => api.put(`${ctx.base}/sections/${k}`, { data }, ctx.cfg).then((r) => r.data),
    onSuccess: (d) => {
      ctx.setForm(d)
      setErrors({})
      setErr('')
      toast.success(t('join.saved'), { id: 'join-toast' })
      onSaved?.()
    },
    onError: (e) => {
      if (ctx.linkError(e)) return
      const fe = statusOf(e) === 422 ? fieldErrors(e) : {}
      const fields = Object.keys(fe)
      if (fields.length) {
        setErrors(fe)
        const shown = fields.filter((x) => idFor(x) && document.getElementById(idFor(x)))
        const rest = fields.filter((x) => !shown.includes(x))
        setErr(rest.length ? rest.map((x) => fe[x]).join(' ') : t('join.fixAbove'))
        if (shown[0]) setTimeout(() => document.getElementById(idFor(shown[0]))?.focus(), 0)
        return
      }
      if (statusOf(e) === 409 || statusOf(e) === 404) ctx.refetch()
      setErr(sayError(e, t('join.errSave')))
    },
  })
  const clear = useCallback((name) => setErrors((x) => (x[name] ? { ...x, [name]: undefined } : x)), [])
  return { save: m.mutate, pending: m.isPending, errors, err, clear, reset: () => setErrors({}), setErrors }
}

/* ─────────────────────────────────────────────────────────────── personal / bank / ids: plain fields */

function personalFields(t, country) {
  const india = country === 'IN'
  return [
    { name: 'name_as_id', label: t('join.f.name_as_id'), hint: t('join.h.name_as_id'), autoComplete: 'name', maxLength: 120 },
    { name: 'dob', label: t('join.f.dob'), type: 'date', autoComplete: 'bday', max: new Date().toISOString().slice(0, 10) },
    { name: 'gender', label: t('join.f.gender'), autoComplete: 'sex',
      options: ['male', 'female', 'other', 'prefer_not'].map((v) => [v, t(`join.gender.${v}`)]) },
    { name: 'marital', label: t('join.f.marital'), optional: true, options: ['single', 'married', 'other'].map((v) => [v, t(`join.marital.${v}`)]) },
    india && { name: 'father_or_spouse', label: t('join.f.father_or_spouse'), autoComplete: 'off', maxLength: 120 },
    { heading: t('join.addressTitle') },
    { name: 'address', label: t('join.f.address'), hint: t('join.h.address'), textarea: true, autoComplete: 'street-address', maxLength: 300 },
    { name: 'city', label: t('join.f.city'), autoComplete: 'address-level2', maxLength: 60 },
    { name: 'state', label: t(india ? 'join.f.state' : country === 'JM' ? 'join.f.parish' : 'join.f.region'), autoComplete: 'address-level1', maxLength: 60, optional: !india },
    { name: 'postal_code', label: t(india ? 'join.f.pin' : 'join.f.postal'), autoComplete: 'postal-code', optional: !india,
      inputMode: india ? 'numeric' : 'text', maxLength: india ? 6 : 10, dir: 'ltr', check: india ? 'pincode' : undefined,
      transform: india ? (v) => v.replace(/\D/g, '') : undefined },
    { heading: t('join.emergencyTitle'), note: t('join.emergencyWhy') },
    { name: 'emergency_name', label: t('join.f.emergency_name'), autoComplete: 'off', maxLength: 120 },
    { name: 'emergency_relation', label: t('join.f.emergency_relation'), autoComplete: 'off', maxLength: 40, list: 'join-relations' },
    { name: 'emergency_phone', label: t('join.f.emergency_phone'), hint: t('join.h.emergency_phone'), type: 'tel', inputMode: 'tel',
      autoComplete: 'tel', maxLength: 20, dir: 'ltr', check: 'phone' },
  ].filter(Boolean)
}

const upper = (re) => (v) => v.toUpperCase().replace(re, '')
const groupIban = (v) => v.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 34).replace(/(.{4})(?=.)/g, '$1 ')

function bankFields(t, region, country) {
  if (region === 'JM') {                    // §79: Jamaica, an account number and the bank and branch
    return [
      { name: 'holder', label: t('join.f.holder'), hint: t('join.h.holder'), autoComplete: 'name', maxLength: 120 },
      { name: 'account_number', label: t('join.f.account_number'), hint: t('join.h.account_number'), inputMode: 'numeric', autoComplete: 'off',
        maxLength: 18, dir: 'ltr', transform: (v) => v.replace(/\D/g, '') },
      { name: 'account_number_again', label: t('join.f.account_number_again'), inputMode: 'numeric', autoComplete: 'off', maxLength: 18, dir: 'ltr',
        transform: (v) => v.replace(/\D/g, ''), initial: (saved) => saved.account_number },
      { name: 'bank_name', label: t('join.f.bank_name'), autoComplete: 'off', maxLength: 120 },
      { name: 'branch_code', label: t('join.f.branch_code'), hint: t('join.h.branch_code'), optional: true, autoComplete: 'off', maxLength: 20,
        dir: 'ltr', upper: true, transform: upper(/[^A-Z0-9 -]/g) },
    ]
  }
  if (region === 'GULF') {
    return [
      { name: 'holder', label: t('join.f.holder'), hint: t('join.h.holder'), autoComplete: 'name', maxLength: 120 },
      { name: 'iban', label: t('join.f.iban'), hint: t('join.h.iban', { country, n: IBAN_LEN[country] || 23 }), autoComplete: 'off', maxLength: 42,
        dir: 'ltr', upper: true, transform: groupIban, out: (v) => v.replace(/\s/g, '') },
      { name: 'bank_name', label: t('join.f.bank_name'), autoComplete: 'off', maxLength: 120 },
    ]
  }
  return [
    { name: 'holder', label: t('join.f.holder'), hint: t('join.h.holder'), autoComplete: 'name', maxLength: 120 },
    { name: 'account_number', label: t('join.f.account_number'), hint: t('join.h.account_number'), inputMode: 'numeric', autoComplete: 'off',
      maxLength: 18, dir: 'ltr', transform: (v) => v.replace(/\D/g, '') },
    { name: 'account_number_again', label: t('join.f.account_number_again'), inputMode: 'numeric', autoComplete: 'off', maxLength: 18, dir: 'ltr',
      transform: (v) => v.replace(/\D/g, ''), initial: (saved) => saved.account_number },
    { name: 'ifsc', label: t('join.f.ifsc'), hint: t('join.h.ifsc'), autoComplete: 'off', maxLength: 11, dir: 'ltr', upper: true,
      transform: upper(/[^A-Z0-9]/g) },
    { name: 'bank_name', label: t('join.f.bank_name'), autoComplete: 'off', maxLength: 120, optional: true },
  ]
}

function idsFields(t, region, country, locale) {
  if (region === 'JM') {                    // §79: the TRN (9 digits, written 123-456-789 too) and the NIS number
    return [
      { name: 'trn', label: t('join.f.trn'), hint: t('join.h.trn'), inputMode: 'numeric', autoComplete: 'off', maxLength: 11, dir: 'ltr',
        transform: (v) => v.replace(/[^\d-]/g, ''), out: (v) => v.replace(/\D/g, ''),
        check: (v) => (v && v.replace(/\D/g, '').length !== 9 ? t('join.e.trn') : '') },
      { name: 'nis_number', label: t('join.f.nis_number'), hint: t('join.h.nis_number'), optional: true, autoComplete: 'off', maxLength: 12,
        dir: 'ltr', upper: true, transform: upper(/[^A-Z0-9]/g) },
    ]
  }
  if (region === 'GULF') {
    const nid = { AE: 'join.f.emirates_id', SA: 'join.f.iqama', QA: 'join.f.qid' }[country] || 'join.f.national_id'
    return [
      { name: 'passport_no', label: t('join.f.passport_no'), autoComplete: 'off', maxLength: 12, dir: 'ltr', upper: true, transform: upper(/[^A-Z0-9]/g) },
      { name: 'passport_expiry', label: t('join.f.passport_expiry'), type: 'date', min: new Date().toISOString().slice(0, 10) },
      { name: 'passport_country', label: t('join.f.passport_country'), optional: true,
        options: NATIONALITIES.map((c) => [c, countryName(c, locale)]) },
      { name: 'national_id', label: t(nid), hint: t('join.h.national_id'), optional: true, inputMode: 'numeric', autoComplete: 'off', maxLength: 18,
        dir: 'ltr', transform: (v) => v.replace(/[^\d-]/g, '') },
      { name: 'visa_no', label: t('join.f.visa_no'), optional: true, autoComplete: 'off', maxLength: 30, dir: 'ltr' },
      { name: 'visa_expiry', label: t('join.f.visa_expiry'), optional: true, type: 'date', min: new Date().toISOString().slice(0, 10) },
    ]
  }
  return [
    { name: 'pan', label: t('join.f.pan'), hint: t('join.h.pan'), autoComplete: 'off', maxLength: 10, dir: 'ltr', upper: true,
      transform: upper(/[^A-Z0-9]/g) },
    { name: 'aadhaar_last4', label: t('join.f.aadhaar_last4'), hint: t('join.h.aadhaar_last4'), inputMode: 'numeric', autoComplete: 'off',
      maxLength: 4, dir: 'ltr', transform: (v) => v.replace(/\D/g, '').slice(0, 4), strong: true },
    { name: 'uan', label: t('join.f.uan'), hint: t('join.h.uan'), optional: true, inputMode: 'numeric', autoComplete: 'off', maxLength: 12,
      dir: 'ltr', transform: (v) => v.replace(/\D/g, '') },
  ]
}

function PlainInput({ fd, id, value, onChange, error, disabled }) {
  const { t } = useI18n()
  const common = {
    id, value, disabled, onChange: (e) => onChange(fd.transform ? fd.transform(e.target.value) : e.target.value),
    ...describe(id, fd.hint, error),
  }
  let input
  if (fd.options) {
    const opts = value && !fd.options.some(([v]) => v === value) ? [...fd.options, [value, value]] : fd.options
    input = (
      <select {...common} className="input min-h-12 text-base" autoComplete={fd.autoComplete}>
        <option value="">{t('join.choose')}</option>
        {opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    )
  } else if (fd.textarea) {
    input = <textarea {...common} rows={3} maxLength={fd.maxLength} autoComplete={fd.autoComplete} className="input min-h-[6rem] text-base" />
  } else {
    input = (
      <input {...common} type={fd.type || 'text'} inputMode={fd.inputMode} autoComplete={fd.autoComplete} maxLength={fd.maxLength}
        min={fd.min} max={fd.max} dir={fd.dir} list={fd.list} autoCapitalize={fd.upper ? 'characters' : undefined}
        spellCheck={fd.dir === 'ltr' ? false : undefined}
        className={`input min-h-12 text-base ${fd.dir === 'ltr' ? 'text-start tracking-wide' : ''}`} />
    )
  }
  return (
    <Field id={id} label={fd.label} error={error} optional={fd.optional}
      hint={fd.hint && fd.strong ? null : fd.hint}>
      {fd.strong && fd.hint && (
        <p id={`${id}-hint`} className="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-base text-amber-900" data-testid={`${id}-note`}>{fd.hint}</p>
      )}
      {input}
    </Field>
  )
}

function Relations() {
  const { t } = useI18n()
  return (
    <datalist id="join-relations">
      {['wife', 'husband', 'mother', 'father', 'son', 'daughter', 'brother', 'sister', 'friend'].map((r) => <option key={r} value={t(`join.rel.${r}`)} />)}
    </datalist>
  )
}

function PlainSection({ k, prefix, fields, f, ctx, locked, onSaved, onNext }) {
  const { t } = useI18n()
  const [v, setV] = useState(() => {
    const saved = f.data?.[k] || {}
    return Object.fromEntries(fields.filter((x) => x.name).map((x) => {
      const raw = x.initial ? x.initial(saved) : saved[x.name]
      const s = raw === null || raw === undefined ? '' : String(raw)
      return [x.name, x.transform ? x.transform(s) : s]
    }))
  })
  const idFor = (field) => (fields.some((x) => x.name === field) ? `${prefix}${field}` : null)
  const { save, pending, errors, err, clear, setErrors } = useSaveSection(ctx, k, idFor, onSaved)
  const submit = (e) => {
    e.preventDefault()
    if (locked || pending) return
    // a typed PIN code / phone in the wrong format: said here, not sent
    const bad = Object.fromEntries(fields.filter((x) => x.check)
      .map((x) => [x.name, typeof x.check === 'function' ? x.check(v[x.name]) : formatProblem(v[x.name], x.check)]).filter(([, m]) => m))
    if (Object.keys(bad).length) { setErrors(bad); focusFirstError(); return }
    save(Object.fromEntries(fields.filter((x) => x.name).map((x) => {
      const s = String(v[x.name] ?? '').trim()
      return [x.name, x.out ? x.out(s) : s]
    })))
  }
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <div className="card p-4 space-y-5">
        {fields.map((fd) => (fd.heading ? (
          <div key={fd.heading} className="pt-2 border-t border-slate-100 first:border-0 first:pt-0">
            <h3 className="text-lg font-semibold">{fd.heading}</h3>
            {fd.note && <p className="text-sm text-slate-600">{fd.note}</p>}
          </div>
        ) : (
          <PlainInput key={fd.name} fd={fd} id={`${prefix}${fd.name}`} value={v[fd.name]} error={errors[fd.name]} disabled={locked}
            onChange={(val) => { setV((x) => ({ ...x, [fd.name]: val })); clear(fd.name) }} />
        )))}
      </div>
      <Relations />
      <Problem text={err} testid={`join-error-${k}`} />
      {locked ? (
        <BigButton type="button" onClick={onNext} data-testid={`join-next-${k}`}>{t('join.next')}</BigButton>
      ) : (
        <BigButton type="submit" pending={pending} data-testid={`join-save-${k}`}>{pending ? t('join.saving') : t('join.saveNext')}</BigButton>
      )}
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── nominees */

const blankNominee = () => ({ name: '', relation: '', share: '', dob: '' })

function NomineesSection({ f, ctx, locked, onSaved, onNext }) {
  const { t } = useI18n()
  const [rows, setRows] = useState(() => {
    const saved = f.data?.nominees?.nominees
    return saved?.length
      ? saved.map((r) => ({ name: r.name || '', relation: r.relation || '', share: r.share === null || r.share === undefined ? '' : String(r.share), dob: r.dob || '' }))
      : [{ ...blankNominee(), share: '100' }]
  })
  const idFor = (field) => {
    const m = /^nominees\.(\d+)\.(name|relation|share|dob)$/.exec(field)
    if (m) return `jn-${m[2]}-${m[1]}`
    return field === 'nominees' ? 'jn-total' : null
  }
  const { save, pending, errors, err, clear, reset } = useSaveSection(ctx, 'nominees', idFor, onSaved)
  const share = (s) => Number(String(s).replace(',', '.'))
  const total = Math.round(rows.reduce((n, r) => n + (share(r.share) || 0), 0) * 100) / 100
  const whole = Math.abs(total - 100) < 0.01
  const set = (i, name) => (e) => {
    const val = name === 'share' ? e.target.value.replace(/[^\d.,]/g, '') : e.target.value
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [name]: val } : r)))
    clear(`nominees.${i}.${name}`)
    clear('nominees')
  }
  const add = () => {
    if (rows.length >= 5) return
    const n = rows.length
    setRows((rs) => [...rs, blankNominee()])
    setTimeout(() => document.getElementById(`jn-name-${n}`)?.focus(), 0)
  }
  const remove = (i) => {
    setRows((rs) => rs.filter((_, j) => j !== i))
    reset()                                    // the rows below move up: their messages would point at the wrong one
    setTimeout(() => document.getElementById('jn-add-row')?.focus(), 0)
  }
  const submit = (e) => {
    e.preventDefault()
    if (locked || pending) return
    save({
      nominees: rows.map((r) => ({
        name: r.name.trim(), relation: r.relation.trim(), share: String(r.share).trim() === '' ? null : share(r.share), dob: r.dob || null,
      })),
    })
  }
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <ol className="space-y-3">
        {rows.map((r, i) => (
          <li key={i} className="card p-4 space-y-4" data-testid={`jn-row-${i}`}>
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-lg font-semibold">{t('join.nomineeN', { n: i + 1 })}</h3>
              {!locked && rows.length > 1 && (
                <button type="button" className="btn-secondary min-h-12 text-base text-red-700" onClick={() => remove(i)}
                  data-testid={`jn-remove-${i}`} aria-label={t('join.removeNominee', { n: i + 1 })}>
                  <Trash2 size={18} aria-hidden="true" /> {t('join.remove')}
                </button>
              )}
            </div>
            <Field id={`jn-name-${i}`} label={t('join.f.nominee_name')} error={errors[`nominees.${i}.name`]}>
              <input id={`jn-name-${i}`} className="input min-h-12 text-base" autoComplete="off" maxLength={120} value={r.name} disabled={locked}
                onChange={set(i, 'name')} {...describe(`jn-name-${i}`, null, errors[`nominees.${i}.name`])} />
            </Field>
            <Field id={`jn-relation-${i}`} label={t('join.f.nominee_relation')} error={errors[`nominees.${i}.relation`]}>
              <input id={`jn-relation-${i}`} className="input min-h-12 text-base" autoComplete="off" maxLength={40} list="join-relations" value={r.relation}
                disabled={locked} onChange={set(i, 'relation')} {...describe(`jn-relation-${i}`, null, errors[`nominees.${i}.relation`])} />
            </Field>
            <Field id={`jn-share-${i}`} label={t('join.f.nominee_share')} error={errors[`nominees.${i}.share`]}>
              <div className="flex items-center gap-2">
                <input id={`jn-share-${i}`} className="input min-h-12 text-base w-28 text-start" inputMode="decimal" autoComplete="off" maxLength={6} dir="ltr"
                  value={r.share} disabled={locked} onChange={set(i, 'share')} {...describe(`jn-share-${i}`, null, errors[`nominees.${i}.share`])} />
                <span className="text-lg text-slate-600" aria-hidden="true">%</span>
              </div>
            </Field>
            <Field id={`jn-dob-${i}`} label={t('join.f.nominee_dob')} optional error={errors[`nominees.${i}.dob`]}>
              <input id={`jn-dob-${i}`} type="date" className="input min-h-12 text-base" value={r.dob} disabled={locked}
                max={new Date().toISOString().slice(0, 10)} onChange={set(i, 'dob')} {...describe(`jn-dob-${i}`, null, errors[`nominees.${i}.dob`])} />
            </Field>
          </li>
        ))}
      </ol>
      <Relations />
      {!locked && (
        <button type="button" id="jn-add-row" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={add} disabled={rows.length >= 5}
          data-testid="jn-add-row">
          <Plus size={18} aria-hidden="true" /> {rows.length >= 5 ? t('join.nomineesMax') : t('join.addNominee')}
        </button>
      )}
      <div id="jn-total" tabIndex={-1} className={`rounded-xl border-2 p-3 text-lg font-semibold ${whole ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-red-300 bg-red-50 text-red-700'}`}
        aria-live="polite" data-testid="jn-total">
        {t('join.total', { n: total })}
        {!whole && <span className="block text-base font-normal">{t('join.totalMust')}</span>}
      </div>
      {errors.nominees && <p className="text-base text-red-700" role="alert" data-testid="jn-total-error">{errors.nominees}</p>}
      <Problem text={err} testid="join-error-nominees" />
      {locked ? (
        <BigButton type="button" onClick={onNext} data-testid="join-next-nominees">{t('join.next')}</BigButton>
      ) : (
        <BigButton type="submit" pending={pending} data-testid="join-save-nominees">{pending ? t('join.saving') : t('join.saveNext')}</BigButton>
      )}
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── uploads */

function postFile(ctx, { kind, slot, blob, name }) {
  const fd = new FormData()
  fd.append('kind', kind)
  if (slot) fd.append('slot', String(slot))
  fd.append('file', blob, name || blob.name || 'file')
  return api.post(`${ctx.base}/files`, fd, ctx.cfg).then((r) => r.data)
}

// A document's name in the joiner's language: our words for a kind we know, else HR's own
function docLabel(t, kind, country, fallback) {
  if (kind === 'national_id') return t({ AE: 'join.f.emirates_id', SA: 'join.f.iqama', QA: 'join.f.qid', JM: 'join.doc.national_id_jm' }[country] || 'join.doc.national_id')
  const k = `join.doc.${kind}`
  return t(k) !== k ? t(k) : (fallback || kind)
}

/* Phase 5: the documents owed (f.documents), each with its state and due date */
const DOC_ST = {
  missing: ['join.docSt.missing', 'bg-slate-100 text-slate-700'],
  uploaded: ['join.docSt.uploaded', 'bg-sky-50 text-sky-800 border border-sky-200'],
  verified: ['join.docSt.verified', 'bg-emerald-600 text-white'],
  returned: ['join.docSt.returned', 'bg-red-600 text-white'],
  waived: ['join.docSt.waived', 'bg-slate-100 text-slate-700'],
}
const OPEN_DOC = ['missing', 'returned']
const DONE_DOC = ['verified', 'waived']

// Required or optional (a waived one is neither any more)
function ReqChip({ item }) {
  const { t } = useI18n()
  if (item.status === 'waived') return null
  return item.required
    ? <span className="rounded-full bg-brand-50 text-brand-700 px-2.5 py-0.5 text-sm font-medium" data-testid={`jd-required-${item.key}`}>{t('join.docRequired')}</span>
    : <span className="rounded-full bg-slate-100 text-slate-700 px-2.5 py-0.5 text-sm font-medium" data-testid={`jd-optional-${item.key}`}>{t('join.docOptional')}</span>
}

// Where it stands: the state, the due date and if it is late, when it may come after Day 1, HR's note when sent back
function ItemFacts({ item }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const [shown, tone] = DOC_ST[item.status] || DOC_ST.missing
  const key = item.form && item.status === 'verified' ? 'join.docSt.signed' : shown
  const open = OPEN_DOC.includes(item.status)
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-sm font-medium ${tone}`} data-testid={`jd-status-${item.key}`}>{t(key)}</span>
        {open && item.due_date && (
          <span className="inline-flex items-center gap-1.5 text-base text-slate-700" data-testid={`jd-due-${item.key}`}>
            <CalendarClock size={18} className="shrink-0" aria-hidden="true" /> {t('join.docDue', { date: longDate(item.due_date) })}
          </span>
        )}
        {item.overdue && (
          <span className="inline-flex items-center gap-1 rounded-full border border-red-200 bg-red-50 px-2.5 py-0.5 text-sm font-semibold text-red-700" data-testid={`jd-overdue-${item.key}`}>
            <AlertTriangle size={14} aria-hidden="true" /> {t('join.docOverdue')}
          </span>
        )}
      </div>
      {open && item.after_joining && (
        <p className="flex items-start gap-2 text-base text-slate-700" data-testid={`jd-after-${item.key}`}>
          <Info size={18} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" /> <span className="min-w-0">{t('join.docAfterJoining')}</span>
        </p>
      )}
      {item.status === 'returned' && item.note && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-base text-red-900 whitespace-pre-line break-words" dir="auto" data-testid={`jd-note-${item.key}`}>
          {t('join.hrSays', { note: item.note })}
        </p>
      )}
    </>
  )
}

// A form to fill in and sign (no upload): the sign link, or HR sends it later
function FormCard({ item, country }) {
  const { t } = useI18n()
  const label = docLabel(t, item.key, country, item.label)
  const done = DONE_DOC.includes(item.status)
  const tone = item.status === 'verified' ? 'border-emerald-200' : item.overdue ? 'border-red-200' : item.required && !done ? 'border-brand-200' : ''
  return (
    <li className={`card p-4 space-y-3 ${tone}`} data-testid={`jd-card-${item.key}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={`jd-name-${item.key}`} className="text-lg font-semibold me-auto min-w-0 break-words flex items-start gap-2">
          <FileSignature size={20} className="mt-1 shrink-0 text-brand-600" aria-hidden="true" /> <span className="min-w-0">{label}</span>
        </h3>
        <ReqChip item={item} />
      </div>
      <ItemFacts item={item} />
      {!done && (item.sign_link ? (
        <div className="space-y-2">
          <p className="text-base text-slate-700">{t('join.docFormHint')}</p>
          <a href={item.sign_link} className="btn-primary w-full min-h-12 text-lg justify-center" aria-describedby={`jd-name-${item.key}`}
            data-testid={`jd-sign-${item.key}`}>
            <FileSignature size={20} aria-hidden="true" /> {t('join.docFormSign')}
          </a>
        </div>
      ) : (
        <p className="text-base text-slate-600" data-testid={`jd-form-wait-${item.key}`}>{t('join.docFormFromHr')}</p>
      ))}
    </li>
  )
}

function DocCard({ kind, required, file, locked, ctx, country, item }) {
  const { t } = useI18n()
  const [err, setErr] = useState('')
  const [confirm, setConfirm] = useState(false)
  const up = useMutation({
    mutationFn: (v) => postFile(ctx, v),
    onSuccess: (d) => { ctx.setForm(d?.form); setErr(''); toast.success(t('join.uploaded'), { id: 'join-toast' }) },
    onError: (e) => { if (ctx.linkError(e)) return; if (statusOf(e) === 409) ctx.refetch(); setErr(sayError(e, t('join.errUpload'))) },
  })
  const del = useMutation({
    mutationFn: () => api.delete(`${ctx.base}/files/${file.id}`, ctx.cfg).then((r) => r.data),
    onSuccess: (d) => { ctx.setForm(d); setConfirm(false); setErr(''); toast.success(t('join.removed'), { id: 'join-toast' }) },
    onError: (e) => { if (ctx.linkError(e)) return; ctx.refetch(); setConfirm(false); setErr(sayError(e, t('join.errRemove'))) },
  })
  const pick = (e) => {
    const chosen = e.target.files?.[0]
    e.target.value = ''                                         // the same file can be picked again
    if (!chosen) return
    if (chosen.size > MAX_FILE) { setErr(t('join.tooBig', { size: mb(chosen.size) })); return }
    if (chosen.type && !/^image\//.test(chosen.type) && chosen.type !== 'application/pdf') { setErr(t('join.wrongType')); return }
    setErr('')
    up.mutate({ kind, blob: chosen, name: chosen.name })
  }
  const label = docLabel(t, kind, country, item?.label)
  const inputId = `jd-file-${kind}`
  const busy = up.isPending || del.isPending
  const st = item?.status
  const canChange = !locked && !DONE_DOC.includes(st)          // checked by HR or not needed: nothing to change
  const tone = st === 'returned' ? 'border-red-300' : st === 'waived' ? '' : file || st === 'verified' ? 'border-emerald-200'
    : item?.overdue ? 'border-red-200' : required ? 'border-brand-200' : ''
  const hints = !item || canChange
  return (
    <li className={`card p-4 space-y-3 ${tone}`} data-testid={`jd-card-${kind}`}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-lg font-semibold me-auto min-w-0 break-words">{label}</h3>
        {item ? <ReqChip item={item} />
          : required && <span className="rounded-full bg-brand-50 text-brand-700 px-2.5 py-0.5 text-sm font-medium" data-testid={`jd-required-${kind}`}>{t('join.needed')}</span>}
      </div>
      {item && <ItemFacts item={item} />}
      {hints && kind === 'aadhaar_masked' && (
        <p className="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-base text-amber-900" data-testid="jd-aadhaar-note">{t('join.aadhaarCover')}</p>
      )}
      {hints && t(`join.docHint.${kind}`) !== `join.docHint.${kind}` && <p className="text-sm text-slate-600">{t(`join.docHint.${kind}`)}</p>}
      {file ? (
        <p className={`flex items-start gap-2 text-base ${st === 'returned' ? 'text-slate-700' : 'text-emerald-800'}`} data-testid={`jd-file-name-${kind}`}>
          {st === 'returned' ? <AlertTriangle size={20} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" />
            : <CheckCircle2 size={20} className="mt-0.5 shrink-0" aria-hidden="true" />}
          <span className="min-w-0 break-all">{file.name} <span className="text-sm text-slate-500 whitespace-nowrap">({sizeText(file.size)})</span></span>
        </p>
      ) : !item && (
        <p className="text-base text-slate-500" data-testid={`jd-empty-${kind}`}>{t('join.noFile')}</p>
      )}
      {up.isPending && <p className="flex items-center gap-2 text-base text-slate-600" role="status"><Loader2 size={18} className="animate-spin" aria-hidden="true" /> {t('join.uploading')}</p>}
      <Problem text={err} testid={`jd-error-${kind}`} />
      {canChange && (
        <div className="flex flex-col gap-2">
          <input id={inputId} type="file" accept="image/*,application/pdf" className="sr-only peer" onChange={pick} disabled={busy}
            aria-label={file ? t('join.replaceDoc', { doc: label }) : t('join.uploadDoc', { doc: label })} />
          <label htmlFor={inputId}
            className={`${file && st !== 'returned' ? 'btn-secondary' : 'btn-primary'} w-full min-h-12 text-base justify-center cursor-pointer peer-focus-visible:ring-4 peer-focus-visible:ring-brand-500/40 ${busy ? 'opacity-60 pointer-events-none' : ''}`}
            data-testid={`jd-pick-${kind}`}>
            {file ? <RotateCcw size={18} aria-hidden="true" /> : <Upload size={18} aria-hidden="true" />}
            {file ? t('join.replace') : t('join.addPhotoOrPdf')}
          </label>
          {file && !confirm && (
            <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center text-red-700" disabled={busy}
              onClick={() => setConfirm(true)} data-testid={`jd-remove-${kind}`} aria-label={t('join.removeDoc', { doc: label })}>
              <Trash2 size={18} aria-hidden="true" /> {t('join.remove')}
            </button>
          )}
          {file && confirm && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-3 space-y-2" role="group" aria-label={t('join.removeDoc', { doc: label })}>
              <p className="text-base text-red-800">{t('join.removeSure')}</p>
              <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 w-full min-h-12 text-base justify-center" disabled={busy}
                onClick={() => del.mutate()} data-testid={`jd-remove-yes-${kind}`}>
                {del.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />} {t('join.removeYes')}
              </button>
              <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" disabled={busy} onClick={() => setConfirm(false)}>
                {t('join.keepIt')}
              </button>
            </div>
          )}
        </div>
      )}
    </li>
  )
}

function DocumentsSection({ f, ctx, locked, onNext }) {
  const { t } = useI18n()
  const [more, setMore] = useState(false)
  // Back from a form's sign page the browser may show this page from its cache: ask the server again
  useEffect(() => {
    const back = (e) => { if (e.persisted) ctx.refetch() }
    window.addEventListener('pageshow', back)
    return () => window.removeEventListener('pageshow', back)
  }, [ctx])
  const owed = f.documents || []
  const required = f.required_documents || []
  const hidden = { GULF: ['pan_card', 'aadhaar_masked'], JM: ['pan_card', 'aadhaar_masked', 'visa'] }[f.region] || ['visa', 'national_id']
  const fileOf = (kind) => (f.files || []).find((x) => x.kind === kind)
  const optional = (f.doc_kinds || []).filter((k) => !required.includes(k) && !hidden.includes(k))
  const shownOptional = optional.filter((k) => more || fileOf(k))
  const hiddenCount = optional.length - shownOptional.length
  const stillNeeded = required.filter((k) => !fileOf(k))
  const card = (k, req) => <DocCard key={k} kind={k} required={req} file={fileOf(k)} locked={locked} ctx={ctx} country={f.country} />
  const still = stillNeeded.length > 0 && !locked && (
    <p className="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-base text-amber-900" data-testid="jd-still-needed">
      {t('join.stillNeeded', { n: stillNeeded.length })}
    </p>
  )
  if (owed.length) {
    return (
      <div className="space-y-4">
        <ul className="space-y-3" data-testid="jd-doc-list">
          {owed.map((it) => (it.form ? <FormCard key={it.key} item={it} country={f.country} />
            : <DocCard key={it.key} kind={it.key} item={it} required={it.required} file={fileOf(it.key)} locked={locked} ctx={ctx} country={f.country} />))}
        </ul>
        {still}
        <BigButton type="button" onClick={onNext} data-testid="join-next-documents">{t('join.next')}</BigButton>
      </div>
    )
  }
  return (
    <div className="space-y-4">
      {required.length > 0 && <ul className="space-y-3" data-testid="jd-required-list">{required.map((k) => card(k, true))}</ul>}
      {(shownOptional.length > 0 || (!locked && hiddenCount > 0)) && (
        <div className="space-y-3">
          <h3 className="text-lg font-semibold">{t('join.moreDocs')}</h3>
          {shownOptional.length > 0 && <ul className="space-y-3" id="jd-more-list">{shownOptional.map((k) => card(k, false))}</ul>}
          {!locked && hiddenCount > 0 && (
            <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={() => setMore(true)}
              aria-expanded={more} aria-controls="jd-more-list" data-testid="jd-more">
              <Plus size={18} aria-hidden="true" /> {t('join.showMoreDocs')}
            </button>
          )}
        </div>
      )}
      {still}
      <BigButton type="button" onClick={onNext} data-testid="join-next-documents">{t('join.next')}</BigButton>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── face photos */

function cameraProblem(e, t) {
  const n = e?.name
  if (n === 'NotAllowedError' || n === 'PermissionDeniedError' || n === 'SecurityError') return t('join.camDenied')
  if (n === 'NotFoundError' || n === 'DevicesNotFoundError' || n === 'OverconstrainedError') return t('join.camNone')
  if (n === 'NotReadableError' || n === 'TrackStartError' || n === 'AbortError') return t('join.camBusy')
  return t('join.camFailed')
}

function FaceCheck({ file, slot }) {
  const { t } = useI18n()
  const ok = file?.check?.ok
  if (ok === true) {
    return <p className="flex items-center gap-2 text-lg font-medium text-emerald-700" role="status" data-testid={`jf-check-${slot}`}><CheckCircle2 size={22} aria-hidden="true" /> {t('join.faceGood')}</p>
  }
  if (ok === false) {
    return (
      <p className="flex items-start gap-2 text-base text-red-700 rounded-lg bg-red-50 border border-red-200 px-3 py-2" role="alert" data-testid={`jf-check-${slot}`}>
        <AlertTriangle size={20} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{file.check.reason || t('join.faceBad')}</span>
      </p>
    )
  }
  return (
    <p className="flex items-start gap-2 text-base text-amber-800 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2" role="status" data-testid={`jf-check-${slot}`}>
      <CheckCircle2 size={20} className="mt-0.5 shrink-0" aria-hidden="true" /> {t('join.faceLater')}
    </p>
  )
}

const faceOf = (form, slot) => (form?.files || []).find((x) => x.kind === 'face' && Number(x.slot) === slot)
const openSlot = (form) => FACE_SLOTS.find((s) => !faceOf(form, s) || faceOf(form, s).check?.ok === false) ?? null

function FacesSection({ f, ctx, locked, onNext }) {
  const { t } = useI18n()
  const [active, setActive] = useState(() => (locked ? null : openSlot(f)))
  const [cam, setCam] = useState({ state: 'idle', reason: '' })      // idle | starting | on | off
  const [videoReady, setVideoReady] = useState(false)                  // the open slot's preview has a picture
  const [stream, setStream] = useState(null)
  const [slotErr, setSlotErr] = useState({})
  const [visible, setVisible] = useState(() => typeof document === 'undefined' || document.visibilityState !== 'hidden')
  const [attempt, setAttempt] = useState(0)
  const videoRef = useRef(null)
  const streamRef = useRef(null)

  const stop = useCallback(() => {
    streamRef.current?.getTracks?.().forEach((tr) => tr.stop())
    streamRef.current = null
    setStream(null)
  }, [])

  useEffect(() => {
    const h = () => setVisible(document.visibilityState !== 'hidden')
    document.addEventListener('visibilitychange', h)
    return () => document.removeEventListener('visibilitychange', h)
  }, [])

  // The camera is on only while a photo is to be taken and the page is on screen
  const want = active !== null && !locked && visible
  useEffect(() => {
    if (!want) {
      stop()
      setCam((c) => (c.state === 'off' ? c : { state: 'idle', reason: '' }))
      return undefined
    }
    if (streamRef.current || cam.state === 'off') return undefined     // said no / no camera: the file button until they ask again
    if (!navigator.mediaDevices?.getUserMedia) { setCam({ state: 'off', reason: t('join.camNoSupport') }); return undefined }
    let cancelled = false
    setCam({ state: 'starting', reason: '' })
    navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 960 } }, audio: false })
      .then((s) => {
        if (cancelled) { s.getTracks().forEach((tr) => tr.stop()); return }
        streamRef.current = s
        setStream(s)
        setCam({ state: 'on', reason: '' })
      })
      .catch((e) => { if (!cancelled) setCam({ state: 'off', reason: cameraProblem(e, t) }) })
    return () => { cancelled = true }
  }, [want, attempt]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => stop(), [stop])                          // leaving the step: the camera goes off

  useEffect(() => {
    const v = videoRef.current
    if (v && stream && v.srcObject !== stream) {
      setVideoReady(false)                                              // a new preview: wait for its first frame
      v.srcObject = stream
      v.play?.()?.catch?.(() => {})
    }
  }, [stream, active])

  const up = useMutation({
    mutationFn: (v) => postFile(ctx, v),
    onSuccess: (d, v) => {
      ctx.setForm(d?.form)
      setSlotErr((x) => ({ ...x, [v.slot]: '' }))
      const ok = d?.file?.check?.ok
      if (ok === false) {
        setActive(v.slot)
        setTimeout(() => document.getElementById(`jf-check-${v.slot}`)?.scrollIntoView?.({ block: 'center' }), 0)
        return
      }
      toast.success(ok ? t('join.faceGood') : t('join.saved'), { id: 'join-toast' })
      const nextSlot = openSlot(d?.form)
      setActive(nextSlot)
      if (nextSlot !== null) setTimeout(() => document.querySelector(`[data-testid="join-face-${nextSlot}"]`)?.scrollIntoView?.({ block: 'start' }), 0)
    },
    onError: (e, v) => {
      if (ctx.linkError(e)) return
      if (statusOf(e) === 409) ctx.refetch()
      setSlotErr((x) => ({ ...x, [v.slot]: sayError(e, t('join.errUpload')) }))
    },
  })
  const pendingSlot = up.isPending ? up.variables?.slot : null

  const take = (slot) => {
    const v = videoRef.current
    if (!v || !v.videoWidth) { setSlotErr((x) => ({ ...x, [slot]: t('join.camNotReady') })); return }
    const scale = Math.min(1, 800 / Math.max(v.videoWidth, v.videoHeight))
    const w = Math.round(v.videoWidth * scale)
    const h = Math.round(v.videoHeight * scale)
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    canvas.getContext('2d').drawImage(v, 0, 0, w, h)
    canvas.toBlob((blob) => {
      if (!blob) { setSlotErr((x) => ({ ...x, [slot]: t('join.camFailed') })); return }
      up.mutate({ kind: 'face', slot, blob, name: `face-${slot}.jpg` })
    }, 'image/jpeg', 0.85)
  }
  const pick = (slot) => (e) => {
    const chosen = e.target.files?.[0]
    e.target.value = ''
    if (!chosen) return
    if (chosen.size > MAX_FILE) { setSlotErr((x) => ({ ...x, [slot]: t('join.tooBig', { size: mb(chosen.size) }) })); return }
    if (chosen.type && !/^image\//.test(chosen.type)) { setSlotErr((x) => ({ ...x, [slot]: t('join.photoOnly') })); return }
    up.mutate({ kind: 'face', slot, blob: chosen, name: chosen.name })
  }

  const fallback = cam.state === 'off'
  return (
    <div className="space-y-4">
      <div className="card p-4 space-y-1 text-base">
        <p className="font-medium">{t('join.faceTipsTitle')}</p>
        <ul className="list-disc ps-5 space-y-0.5 text-slate-700">
          <li>{t('join.faceTip1')}</li>
          <li>{t('join.faceTip2')}</li>
          <li>{t('join.faceTip3')}</li>
        </ul>
      </div>
      {fallback && !locked && (
        <p className="flex items-start gap-2 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-base text-amber-900" role="status" data-testid="jf-camera-off">
          <AlertTriangle size={20} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0">{cam.reason} {t('join.camUseApp')}</span>
        </p>
      )}
      {fallback && !locked && active !== null && (
        <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" data-testid="jf-camera-retry"
          onClick={() => { setCam({ state: 'idle', reason: '' }); setAttempt((n) => n + 1) }}>
          <RotateCcw size={18} aria-hidden="true" /> {t('join.camRetry')}
        </button>
      )}
      <ol className="space-y-3">
        {FACE_SLOTS.map((slot) => {
          const file = faceOf(f, slot)
          const isActive = active === slot && !locked
          const failed = file?.check?.ok === false
          const busy = pendingSlot === slot
          return (
            <li key={slot} className={`card p-4 space-y-3 ${isActive ? 'border-brand-400 ring-2 ring-brand-500/20' : ''}`} data-testid={`join-face-${slot}`}>
              <div className="flex items-center gap-3">
                <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-full text-lg font-semibold ${file?.check?.ok ? 'bg-emerald-600 text-white' : 'bg-slate-100 text-slate-700'}`} aria-hidden="true">
                  {file?.check?.ok ? <Check size={20} /> : slot}
                </span>
                <div className="min-w-0">
                  <h3 className="text-lg font-semibold">{t('join.faceN', { n: slot })}</h3>
                  <p className="text-base text-slate-700">{t(`join.faceGuide${slot}`)}</p>
                </div>
              </div>
              {file && <FaceCheck file={file} slot={slot} />}
              <Problem text={slotErr[slot]} testid={`jf-error-${slot}`} />
              {busy && <p className="flex items-center gap-2 text-base text-slate-600" role="status"><Loader2 size={18} className="animate-spin" aria-hidden="true" /> {t('join.faceChecking')}</p>}
              {isActive && cam.state === 'starting' && (
                <p className="flex items-center gap-2 text-base text-slate-600" role="status" data-testid="jf-camera-starting"><Loader2 size={18} className="animate-spin" aria-hidden="true" /> {t('join.camStarting')}</p>
              )}
              {isActive && cam.state === 'on' && (
                <div className="space-y-3">
                  <div className="relative mx-auto w-full max-w-sm overflow-hidden rounded-2xl bg-slate-900 aspect-[3/4]">
                    <video ref={videoRef} playsInline muted autoPlay className="h-full w-full object-cover -scale-x-100"
                      aria-label={t('join.camPreview')} data-testid={`jf-video-${slot}`}
                      onLoadedData={() => setVideoReady(true)} onPlaying={() => setVideoReady(true)} />
                    <div className="pointer-events-none absolute inset-[12%] rounded-[50%] border-4 border-white/70" aria-hidden="true" />
                  </div>
                  <BigButton type="button" id={`jf-take-${slot}`} onClick={() => take(slot)} pending={busy || !videoReady}
                    disabled={up.isPending || !videoReady}>
                    {!busy && videoReady && <Camera size={22} aria-hidden="true" />}
                    {!videoReady ? t('join.camStarting') : failed ? t('join.tryAgain') : t('join.takePhoto')}
                  </BigButton>
                </div>
              )}
              {!locked && fallback && (
                <div>
                  <input id={`jf-file-${slot}`} type="file" accept="image/*" capture="user" className="sr-only peer" onChange={pick(slot)} disabled={up.isPending}
                    aria-label={t('join.faceN', { n: slot })} />
                  <label htmlFor={`jf-file-${slot}`}
                    className={`${file && !failed ? 'btn-secondary' : 'btn-primary'} w-full min-h-12 text-base justify-center cursor-pointer peer-focus-visible:ring-4 peer-focus-visible:ring-brand-500/40 ${up.isPending ? 'opacity-60 pointer-events-none' : ''}`}
                    data-testid={`jf-pick-${slot}`}>
                    <Camera size={18} aria-hidden="true" /> {failed ? t('join.tryAgain') : file ? t('join.takeAgain') : t('join.takePhoto')}
                  </label>
                </div>
              )}
              {!locked && !fallback && !isActive && file && (
                <button type="button" className={`${failed ? 'btn-primary' : 'btn-secondary'} w-full min-h-12 text-base justify-center`} onClick={() => setActive(slot)}
                  disabled={up.isPending} data-testid={failed ? `jf-retry-${slot}` : `jf-retake-${slot}`}>
                  <RotateCcw size={18} aria-hidden="true" /> {failed ? t('join.tryAgain') : t('join.takeAgain')}
                </button>
              )}
              {!locked && !fallback && !isActive && !file && (
                <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={() => setActive(slot)} disabled={up.isPending}
                  data-testid={`jf-start-${slot}`}>
                  <Camera size={18} aria-hidden="true" /> {t('join.takePhoto')}
                </button>
              )}
            </li>
          )
        })}
      </ol>
      <BigButton type="button" onClick={() => { setActive(null); onNext() }} data-testid="join-next-faces">{t('join.next')}</BigButton>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── consent */

function ConsentSection({ f, ctx, locked, onSaved, onNext }) {
  const { t, lang } = useI18n()
  const saved = f.data?.consent || {}
  const [accept, setAccept] = useState(!!saved.accepted)
  const [whatsapp, setWhatsapp] = useState(!!saved.whatsapp_opt_in)
  const { save, pending, errors, err, clear } = useSaveSection(ctx, 'consent', (x) => (x === 'accepted' ? 'jc-accept' : null), onSaved)
  const submit = (e) => {
    e.preventDefault()
    if (locked || pending || !accept) return
    save({ accepted: true, whatsapp_opt_in: whatsapp })
  }
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {lang !== 'en' && <p className="text-sm text-slate-600">{t('join.consentInEnglish')}</p>}
      <div className="relative max-h-72 overflow-y-auto rounded-xl border border-slate-300 bg-white p-4 text-base leading-relaxed whitespace-pre-line focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30"
        tabIndex={0} role="region" aria-label={t('join.consentBox')} lang="en" dir="ltr" data-testid="jc-text">
        {f.consent_text}
      </div>
      <div className="card p-4 space-y-4">
        <label htmlFor="jc-accept" className="flex items-start gap-3 min-h-12 cursor-pointer">
          <input id="jc-accept" type="checkbox" className="mt-1 h-6 w-6 shrink-0 rounded border-slate-300" checked={accept} disabled={locked}
            onChange={(e) => { setAccept(e.target.checked); clear('accepted') }} {...describe('jc-accept', null, errors.accepted)} />
          <span className="text-base font-medium">{t('join.consentAccept')}</span>
        </label>
        {errors.accepted && <p id="jc-accept-error" className="text-base text-red-700" role="alert" data-testid="jc-accept-error">{errors.accepted}</p>}
        <label htmlFor="jc-whatsapp" className="flex items-start gap-3 min-h-12 cursor-pointer">
          <input id="jc-whatsapp" type="checkbox" className="mt-1 h-6 w-6 shrink-0 rounded border-slate-300" checked={whatsapp} disabled={locked}
            onChange={(e) => setWhatsapp(e.target.checked)} />
          <span className="text-base">{t('join.consentWhatsapp')}</span>
        </label>
      </div>
      <Problem text={err} testid="join-error-consent" />
      {locked ? (
        <BigButton type="button" onClick={onNext} data-testid="join-next-consent">{t('join.next')}</BigButton>
      ) : (
        <BigButton type="submit" pending={pending} disabled={!accept} data-testid="jc-agree">{pending ? t('join.saving') : t('join.iAgree')}</BigButton>
      )}
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── §77: company policies, accepted before Day 1 */

const policyCount = (f) => {
  const list = f.policies || []
  return { total: list.length, done: list.filter((p) => p.acknowledged_at).length }
}

// On home, review and sent: the policies still to accept, and the way to them (sending to HR never waits for them)
function PoliciesCard({ f, go, primary = false, quietWhenDone = false }) {
  const { t } = useI18n()
  const { total, done } = policyCount(f)
  if (!total || (quietWhenDone && done === total)) return null
  if (done === total) {
    return (
      <section className="card p-4 flex flex-wrap items-center gap-3 border-emerald-200 bg-emerald-50" data-testid="p11-join-policies">
        <p className="me-auto min-w-0 flex items-center gap-2 text-base font-medium text-emerald-800" data-testid="p11-join-policies-count">
          <CheckCircle2 size={20} className="shrink-0" aria-hidden="true" /> <span className="min-w-0">{t('join.pol.doneShort')}</span>
        </p>
        <button type="button" className="btn-secondary min-h-12 text-base" onClick={() => go('policies')} data-testid="p11-join-policies-open">
          {t('join.pol.see')}
        </button>
      </section>
    )
  }
  return (
    <section className="card p-5 space-y-3 border-brand-200" aria-labelledby="join-pol-card-title" data-testid="p11-join-policies">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="join-pol-card-title" className="me-auto min-w-0 flex items-center gap-2 text-lg font-semibold">
          <ScrollText size={20} className="shrink-0 text-brand-600" aria-hidden="true" /> {t('join.pol.title')}
        </h2>
        <span className="text-base text-slate-700" data-testid="p11-join-policies-count">{t('join.pol.count', { done, total })}</span>
      </div>
      <p className="text-base text-slate-600">{t('join.pol.intro')}</p>
      <BigButton type="button" className={primary ? 'btn-primary' : 'btn-secondary'} onClick={() => go('policies')} data-testid="p11-join-policies-open">
        {t('join.pol.open')}
      </BigButton>
    </section>
  )
}

// One policy: its text, the PDF (fetched with the link session, never put in a URL) and "I accept"
function PolicyCard({ p, ctx }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const [err, setErr] = useState('')
  const [opening, setOpening] = useState(false)
  const [pdf, setPdf] = useState('')                    // the PDF, when the phone did not open a new tab by itself
  const doneRef = useRef(null)
  const moveFocus = useRef(false)                       // just accepted: the focus goes to "Accepted on …"
  useEffect(() => () => { if (pdf) setTimeout(() => URL.revokeObjectURL(pdf), 60_000) }, [pdf])
  const accept = useMutation({
    mutationFn: () => api.post(`${ctx.base}/policies/${p.id}/ack`, {}, ctx.cfg).then((r) => r.data),
    onSuccess: (d) => {
      setErr('')
      moveFocus.current = true
      ctx.setForm((old) => (old ? { ...old, policies: (old.policies || []).map((x) => (x.id === d.id ? d : x)) } : old))
      toast.success(t('join.pol.thanks'), { id: 'join-toast' })
    },
    onError: (e) => { if (ctx.linkError(e)) return; if (statusOf(e) === 404) ctx.refetch(); setErr(sayError(e, t('join.errSave'))) },
  })
  const openPdf = async () => {
    setOpening(true)
    setErr('')
    try {
      const r = await api.get(`${ctx.base}/policies/${p.id}/file`, { ...ctx.cfg, responseType: 'blob' })
      const url = URL.createObjectURL(r.data)
      if (window.open(url, '_blank')) setTimeout(() => URL.revokeObjectURL(url), 60_000)
      else setPdf(url)                                  // blocked after the wait: a link to tap instead
    } catch (e) {
      await blobError(e)                                // the answer is a Blob: read it back for the words
      if (ctx.linkError(e)) return
      if (statusOf(e) === 404) ctx.refetch()
      setErr(sayError(e, t('join.pol.errPdf')))
    } finally {
      setOpening(false)
    }
  }
  const done = !!p.acknowledged_at
  useEffect(() => { if (done && moveFocus.current) { moveFocus.current = false; doneRef.current?.focus() } }, [done])
  const nameId = `jpol-name-${p.id}`
  return (
    <li className={`card p-4 space-y-3 ${done ? 'border-emerald-200' : 'border-brand-200'}`} data-testid={`p11-join-policy-${p.id}`}>
      <h3 id={nameId} className="flex items-start gap-2 text-lg font-semibold break-words">
        <ScrollText size={20} className="mt-1 shrink-0 text-brand-600" aria-hidden="true" /> <bdi className="min-w-0">{p.name}</bdi>
      </h3>
      {p.text ? (
        <div className="max-h-72 overflow-y-auto rounded-xl border border-slate-300 bg-white p-4 text-base leading-relaxed whitespace-pre-line break-words focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30"
          tabIndex={0} role="region" aria-labelledby={nameId} dir="auto" data-testid={`p11-join-policy-text-${p.id}`}>
          {p.text}
        </div>
      ) : <p className="text-base text-slate-600">{t(p.has_file ? 'join.pol.inPdf' : 'join.pol.noText')}</p>}
      {p.has_file && (pdf ? (
        <a href={pdf} target="_blank" rel="noopener noreferrer" className="btn-primary w-full min-h-12 text-base justify-center" aria-describedby={nameId}
          data-testid={`p11-join-policy-pdf-link-${p.id}`}>
          <FileText size={18} aria-hidden="true" /> {t('join.pol.openPdf')}
        </a>
      ) : (
        <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={openPdf} disabled={opening} aria-describedby={nameId}
          data-testid={`p11-join-policy-pdf-${p.id}`}>
          {opening ? <Loader2 size={18} className="animate-spin" aria-hidden="true" /> : <FileText size={18} aria-hidden="true" />} {opening ? t('join.opening') : t('join.pol.readPdf')}
        </button>
      ))}
      <Problem text={err} testid={`p11-join-policy-error-${p.id}`} />
      {done ? (
        <p ref={doneRef} tabIndex={-1} className="flex items-center gap-2 text-base font-medium text-emerald-800 focus:outline-none" data-testid={`p11-join-policy-accepted-${p.id}`}>
          <CheckCircle2 size={20} className="shrink-0" aria-hidden="true" /> {t('join.pol.accepted', { date: longDate(p.acknowledged_at) })}
        </p>
      ) : (
        <BigButton type="button" pending={accept.isPending} onClick={() => { setErr(''); accept.mutate() }} aria-describedby={nameId}
          data-testid={`p11-join-policy-accept-${p.id}`}>
          {!accept.isPending && <Check size={20} aria-hidden="true" />} {accept.isPending ? t('join.saving') : t('join.pol.accept')}
        </BigButton>
      )}
    </li>
  )
}

function PoliciesScreen({ f, ctx, go }) {
  const { t } = useI18n()
  const { total, done } = policyCount(f)
  return (
    <section className="space-y-4" aria-labelledby="join-pol-title" data-testid="p11-join-policies-screen">
      <button type="button" className="inline-flex items-center gap-2 min-h-12 text-base text-slate-700 hover:text-slate-900" onClick={() => go('home')}
        data-testid="p11-join-policies-back">
        <ArrowLeft size={20} className="rtl:rotate-180" aria-hidden="true" /> {t('join.allSteps')}
      </button>
      <div className="space-y-2">
        <h2 id="join-pol-title" className="text-2xl font-semibold">{t('join.pol.title')}</h2>
        <p className="text-base text-slate-600">{t('join.pol.intro')} {t('join.questions')}</p>
        <p className="text-base font-medium text-brand-700" data-testid="p11-join-policies-progress">{t('join.pol.count', { done, total })}</p>
        <Bar value={total ? done / total : 0} label={t('join.pol.count', { done, total })} />
      </div>
      <ul className="space-y-3">
        {(f.policies || []).map((p) => <PolicyCard key={p.id} p={p} ctx={ctx} />)}
      </ul>
      {total > 0 && done === total && (
        <p className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-base text-emerald-900" role="status" data-testid="p11-join-policies-done">
          <CheckCircle2 size={20} className="mt-0.5 shrink-0" aria-hidden="true" /> {t('join.pol.allDone')}
        </p>
      )}
      <BigButton type="button" className="btn-secondary" onClick={() => go('home')} data-testid="p11-join-policies-home">{t('join.backToSteps')}</BigButton>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── one step per screen */

function StepScreen({ k, keys, f, ctx, go, next }) {
  const { t, locale } = useI18n()
  const n = keys.indexOf(k) + 1
  const st = statusIn(f, k)
  const locked = LOCKED.includes(st)
  const note = f.sections[k]?.note
  const onNext = () => next(k)
  const props = { f, ctx, locked, onSaved: onNext, onNext }
  let body
  if (k === 'personal') body = <PlainSection k="personal" prefix="jp-" fields={personalFields(t, f.country)} {...props} />
  else if (k === 'bank') body = <PlainSection k="bank" prefix="jb-" fields={bankFields(t, f.region, f.country)} {...props} />
  else if (k === 'ids') body = <PlainSection k="ids" prefix="ji-" fields={idsFields(t, f.region, f.country, locale)} {...props} />
  else if (k === 'nominees') body = <NomineesSection {...props} />
  else if (k === 'documents') body = <DocumentsSection {...props} />
  else if (k === 'faces') body = <FacesSection {...props} />
  else body = <ConsentSection {...props} />
  return (
    <section className="space-y-4" aria-labelledby="join-step-title" data-testid={`join-section-${k}`}>
      <button type="button" className="inline-flex items-center gap-2 min-h-12 text-base text-slate-700 hover:text-slate-900" onClick={() => go('home')} data-testid="join-back">
        <ArrowLeft size={20} className="rtl:rotate-180" aria-hidden="true" /> {t('join.allSteps')}
      </button>
      <div className="space-y-2">
        <p className="text-base font-medium text-brand-700" data-testid="join-progress">{t('join.stepOf', { n, total: keys.length })}</p>
        <Bar value={n / keys.length} label={t('join.stepOf', { n, total: keys.length })} />
        <h2 id="join-step-title" className="text-2xl font-semibold pt-1">{t(`join.sec.${k}`)}</h2>
        <p className="text-base text-slate-600">{t(`join.about.${k}`)}</p>
        <StateBadge status={st} testid="join-section-state" />
      </div>
      {st === 'returned' && (
        <div className="rounded-xl border-2 border-red-300 bg-red-50 p-4 space-y-1" role="alert" data-testid={`join-returned-${k}`}>
          <p className="text-lg font-semibold text-red-800 flex items-center gap-2"><AlertTriangle size={20} aria-hidden="true" /> {t('join.returnedOne')}</p>
          {note && <p className="text-base text-red-900 whitespace-pre-line break-words" dir="auto">“{note}”</p>}
        </div>
      )}
      {locked && (
        <p className={`rounded-xl p-4 text-base ${st === 'verified' ? 'bg-emerald-50 text-emerald-900 border border-emerald-200' : 'bg-sky-50 text-sky-900 border border-sky-200'}`}
          data-testid={`join-locked-${k}`}>
          {t(st === 'verified' ? 'join.lockedVerified' : 'join.lockedSubmitted')}
        </p>
      )}
      {body}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── home, review, the letter */

function AppointmentBanner({ f, go }) {
  const { t } = useI18n()
  const a = f.appointment
  if (!a) return null
  if (a.status === 'sent') {
    return (
      <section className="card p-4 space-y-3 border-2 border-brand-300 bg-brand-50" data-testid="join-appointment-banner">
        <p className="text-lg font-semibold text-brand-800 flex items-center gap-2"><FileSignature size={22} aria-hidden="true" /> {t('join.apptReady')}</p>
        <BigButton type="button" onClick={() => go('appointment')} data-testid="join-appointment-open">{t('join.apptOpen')}</BigButton>
      </section>
    )
  }
  if (a.status === 'accepted') {
    return (
      <p className="card p-4 flex items-center gap-2 text-base font-medium text-emerald-800 border-emerald-200 bg-emerald-50" data-testid="join-appointment-done">
        <CheckCircle2 size={20} aria-hidden="true" /> {t('join.apptSignedShort')}
      </p>
    )
  }
  return null
}

// "1 hour, 30 minutes" in the page's language; "90 min" where the browser can't
function howLong(minutes, locale, t) {
  const n = Number(minutes)
  if (!n) return ''
  try {
    const unit = (v, u) => new Intl.NumberFormat(locale, { style: 'unit', unit: u, unitDisplay: 'long' }).format(v)
    const parts = [Math.floor(n / 60) && unit(Math.floor(n / 60), 'hour'), n % 60 && unit(n % 60, 'minute')].filter(Boolean)
    return new Intl.ListFormat(locale, { type: 'unit', style: 'long' }).format(parts)
  } catch {
    return t('join.dayMinutes', { n })
  }
}

/* Phase 5: Your First Days, the meetings HR planned (titles, places and hosts are HR's own words) */
function FirstDays({ items }) {
  const { t, locale, fmtDate, fmtTime } = useI18n()
  if (!items?.length) return null
  const year = new Date().getFullYear()
  return (
    <section className="card p-5 space-y-3" aria-labelledby="join-days-title" data-testid="join-first-days">
      <h2 id="join-days-title" className="text-lg font-semibold flex items-center gap-2">
        <CalendarDays size={20} className="text-brand-600 shrink-0" aria-hidden="true" /> {t('join.firstDays')}
      </h2>
      <p className="text-base text-slate-600">{t('join.firstDaysIntro')}</p>
      <ol className="divide-y divide-slate-100 border-t border-slate-100">
        {items.map((m, i) => {
          const at = /^\d\d:\d\d$/.test(m.time || '') ? fmtTime(new Date(`${m.date}T${m.time}:00`)) : (m.time || '')
          const long = howLong(m.minutes, locale, t)
          const day = fmtDate(m.date, { weekday: 'long', day: 'numeric', month: 'long', ...(Number(String(m.date).slice(0, 4)) !== year ? { year: 'numeric' } : {}) })
          return (
            <li key={`${m.date}-${m.time}-${i}`} className="py-4 last:pb-0 space-y-1.5" data-testid={`join-day-${i}`}>
              <div className="flex flex-wrap items-center gap-2">
                <p className="me-auto text-base font-semibold text-brand-700" data-testid={`join-day-when-${i}`}>
                  {day}{at && <> · <bdi>{at}</bdi></>}
                </p>
                {m.status === 'done' && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-sm font-medium text-emerald-800" data-testid={`join-day-done-${i}`}>
                    <Check size={14} aria-hidden="true" /> {t('join.dayDone')}
                  </span>
                )}
              </div>
              <h3 className="text-lg font-semibold break-words" dir="auto">{m.title}</h3>
              {long && (
                <p className="flex items-center gap-2 text-base text-slate-700">
                  <Timer size={18} className="shrink-0 text-slate-500" aria-hidden="true" /> <bdi>{long}</bdi>
                </p>
              )}
              {m.place && (
                <p className="flex items-start gap-2 text-base text-slate-700">
                  <MapPin size={18} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" />
                  <span className="min-w-0 break-words"><span className="sr-only">{t('join.dayWhere')} </span><bdi>{m.place}</bdi></span>
                </p>
              )}
              {m.host && (
                <p className="flex items-start gap-2 text-base text-slate-700" data-testid={`join-day-host-${i}`}>
                  <UserRound size={18} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" />
                  <span className="min-w-0 break-words">{fillParts(t('join.dayWith'), { host: <bdi>{m.host}</bdi> })}</span>
                </p>
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}

function Home({ f, hello, keys, go }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const done = keys.filter((k) => DONE.includes(statusIn(f, k))).length
  const returned = keys.filter((k) => statusIn(f, k) === 'returned')
  const allWithHr = keys.length > 0 && keys.every((k) => LOCKED.includes(statusIn(f, k)))
  const firstTodo = keys.find((k) => !DONE.includes(statusIn(f, k)))
  return (
    <div className="space-y-4" data-testid="join-home">
      <AppointmentBanner f={f} go={go} />
      {returned.length > 0 && (
        <section className="card p-4 space-y-3 border-2 border-red-300 bg-red-50" role="alert" data-testid="join-returned">
          <h2 className="text-lg font-semibold text-red-800 flex items-center gap-2"><AlertTriangle size={22} aria-hidden="true" /> {t('join.returnedTitle')}</h2>
          <ul className="space-y-3">
            {returned.map((k) => (
              <li key={k} className="space-y-2" data-testid={`join-returned-top-${k}`}>
                <p className="text-base font-semibold text-red-900">{t(`join.sec.${k}`)}</p>
                {f.sections[k]?.note && <p className="text-base text-red-900 whitespace-pre-line break-words" dir="auto">“{f.sections[k].note}”</p>}
                <BigButton type="button" className="btn-primary bg-red-600 hover:bg-red-700" onClick={() => go(k)} data-testid={`join-fix-${k}`}>
                  {t('join.fixIt')}
                </BigButton>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="card p-5 space-y-2" data-testid="join-hello">
        <p className="text-xl leading-relaxed font-medium">
          {t('join.hello', { first_name: hello.first_name, company: hello.company || t('join.theCompany'), date: longDate(hello.joining_date) })}
        </p>
        <p className="text-base text-slate-600">{t('join.intro')}</p>
      </section>
      {allWithHr && (
        <p className="card p-4 flex items-start gap-2 text-base text-sky-900 border-sky-200 bg-sky-50" role="status" data-testid="join-with-hr">
          <CheckCircle2 size={20} className="mt-0.5 shrink-0" aria-hidden="true" /> {t('join.allWithHr')}
        </p>
      )}
      <section className="space-y-3" aria-labelledby="join-steps-title">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="join-steps-title" className="text-lg font-semibold">{t('join.stepsTitle')}</h2>
          <span className="text-base text-slate-700" data-testid="join-done-count">{t('join.doneCount', { done, total: keys.length })}</span>
        </div>
        <Bar value={keys.length ? done / keys.length : 0} label={t('join.doneCount', { done, total: keys.length })} />
        <ol className="space-y-2" data-testid="join-steps">
          {keys.map((k, i) => {
            const st = statusIn(f, k)
            const tick = DONE.includes(st)
            return (
              <li key={k}>
                <button type="button" onClick={() => go(k)} data-testid={`join-step-${k}`}
                  className={`card w-full p-3 min-h-16 flex items-center gap-3 text-start hover:border-brand-300 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30 ${st === 'returned' ? 'border-2 border-red-300 bg-red-50/70' : ''}`}>
                  <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-full text-lg font-semibold ${st === 'verified' ? 'bg-emerald-600 text-white' : tick ? 'bg-emerald-100 text-emerald-800' : st === 'returned' ? 'bg-red-600 text-white' : 'bg-slate-100 text-slate-700'}`} aria-hidden="true">
                    {tick ? <Check size={20} /> : st === 'returned' ? '!' : i + 1}
                  </span>
                  <span className="flex-1 min-w-0">
                    <span className="block text-base font-semibold break-words">{t(`join.sec.${k}`)}</span>
                    <StateBadge status={st} testid={`join-step-state-${k}`} />
                  </span>
                  <ChevronRight size={22} className="shrink-0 text-slate-400 rtl:rotate-180" aria-hidden="true" />
                </button>
                {st === 'returned' && f.sections[k]?.note && (
                  <p className="mt-1 ps-3 text-base text-red-700 break-words" dir="auto" data-testid={`join-returned-${k}`}>{t('join.hrSays', { note: f.sections[k].note })}</p>
                )}
              </li>
            )
          })}
        </ol>
      </section>
      {firstTodo ? (
        <BigButton type="button" onClick={() => go(firstTodo)} data-testid="join-continue">
          {t(done === 0 ? 'join.start' : 'join.continueTo', { step: t(`join.sec.${firstTodo}`) })}
        </BigButton>
      ) : (
        <BigButton type="button" onClick={() => go('review')} data-testid="join-continue">{allWithHr ? t('join.seeSent') : t('join.goReview')}</BigButton>
      )}
      {firstTodo && done > 0 && (
        <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={() => go('review')} data-testid="join-open-review">
          {t('join.goReview')}
        </button>
      )}
      <PoliciesCard f={f} go={go} />
      <FirstDays items={f.schedule} />
      <p className="text-sm text-slate-500 text-center">{t('join.savedAlways')}</p>
    </div>
  )
}

function Review({ f, keys, ctx, go }) {
  const { t } = useI18n()
  const [err, setErr] = useState('')
  const missing = (f.missing || []).filter((k) => keys.includes(k))
  const toSend = keys.some((k) => statusIn(f, k) === 'filled')
  const submit = useMutation({
    mutationFn: () => api.post(`${ctx.base}/submit`, {}, ctx.cfg).then((r) => r.data),
    onSuccess: (d) => { ctx.setForm(d); setErr(''); go('submitted') },
    onError: (e) => { if (ctx.linkError(e)) return; if (statusOf(e) === 409) ctx.refetch(); setErr(sayError(e, t('join.errSubmit'))) },
  })
  return (
    <section className="space-y-4" aria-labelledby="join-review-title" data-testid="join-review">
      <button type="button" className="inline-flex items-center gap-2 min-h-12 text-base text-slate-700 hover:text-slate-900" onClick={() => go('home')} data-testid="join-back">
        <ArrowLeft size={20} className="rtl:rotate-180" aria-hidden="true" /> {t('join.allSteps')}
      </button>
      <AppointmentBanner f={f} go={go} />
      <h2 id="join-review-title" className="text-2xl font-semibold">{t('join.reviewTitle')}</h2>
      <p className="text-base text-slate-600">{t('join.reviewIntro')}</p>
      <ul className="card divide-y divide-slate-100">
        {keys.map((k) => (
          <li key={k} className="flex flex-wrap items-center gap-2 p-3" data-testid={`join-review-${k}`}>
            <span className="text-base font-medium me-auto min-w-0 break-words">{t(`join.sec.${k}`)}</span>
            <StateBadge status={statusIn(f, k)} testid={`join-review-state-${k}`} />
            <button type="button" className="btn-secondary min-h-12 text-base" onClick={() => go(k)} data-testid={`join-review-open-${k}`}
              aria-label={t('join.openStep', { step: t(`join.sec.${k}`) })}>
              {LOCKED.includes(statusIn(f, k)) ? t('join.see') : t('join.change')}
            </button>
          </li>
        ))}
      </ul>
      {missing.length > 0 && (
        <div className="rounded-xl border-2 border-amber-300 bg-amber-50 p-4 space-y-3" role="status" data-testid="join-missing">
          <p className="text-lg font-semibold text-amber-900">{t('join.missingTitle')}</p>
          <ul className="space-y-2">
            {missing.map((k) => (
              <li key={k}>
                <button type="button" className="btn-secondary w-full min-h-12 text-base justify-between" onClick={() => go(k)} data-testid={`join-missing-${k}`}>
                  <span className="min-w-0 break-words text-start">{t(`join.sec.${k}`)}</span>
                  <ChevronRight size={20} className="shrink-0 rtl:rotate-180" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {missing.length === 0 && !toSend && (
        <p className="rounded-xl bg-sky-50 border border-sky-200 p-4 text-base text-sky-900" role="status" data-testid="join-all-sent">{t('join.allWithHr')}</p>
      )}
      <Problem text={err} testid="join-submit-error" />
      <BigButton type="button" onClick={() => submit.mutate()} pending={submit.isPending} disabled={missing.length > 0 || !toSend} data-testid="join-submit">
        {!submit.isPending && <Send size={20} aria-hidden="true" />} {submit.isPending ? t('join.sending') : t('join.sendToHr')}
      </BigButton>
      <PoliciesCard f={f} go={go} quietWhenDone />
    </section>
  )
}

function Submitted({ f, go }) {
  const { t } = useI18n()
  return (
    <div className="space-y-4">
      <section className="card p-5 space-y-3 border-emerald-200 bg-emerald-50/60" role="status" data-testid="join-submitted">
        <p className="flex items-center gap-2 text-xl font-semibold text-emerald-800"><CheckCircle2 size={26} aria-hidden="true" /> {t('join.submittedTitle')}</p>
        <p className="text-lg leading-relaxed">{t('join.submitted')}</p>
      </section>
      <AppointmentBanner f={f} go={go} />
      <PoliciesCard f={f} go={go} primary={f.appointment?.status !== 'sent'} quietWhenDone />
      <FirstDays items={f.schedule} />
      <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={() => go('home')} data-testid="join-submitted-home">
        {t('join.backToSteps')}
      </button>
    </div>
  )
}

function AppointmentScreen({ token, session, ctx, go, onSessionEnded, onGone }) {
  const payText = usePayText()
  const { t } = useI18n()
  const longDate = useLongDate()
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [agree, setAgree] = useState(false)
  const [nameErr, setNameErr] = useState('')
  const [drawing, setDrawing] = useState('')
  const [drawErr, setDrawErr] = useState('')
  const [err, setErr] = useState('')
  const key = ['public-join-appointment', token, session]
  const letter = useQuery({
    queryKey: key,
    queryFn: () => api.get(`${ctx.base}/appointment`, ctx.cfg).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
  })
  useEffect(() => {
    if (!letter.error) return
    if (statusOf(letter.error) === 401) onSessionEnded()
    else if (linkGone(letter.error)) onGone(errorText(letter.error, t('join.errLoad')))
  }, [letter.error]) // eslint-disable-line react-hooks/exhaustive-deps
  const sign = useMutation({
    mutationFn: () => api.post(`${ctx.base}/appointment/accept`, { full_name: name.trim(), drawing }, ctx.cfg).then((r) => r.data),
    onSuccess: () => { ctx.refetch(); qc.invalidateQueries({ queryKey: key }); go('signed') },
    onError: (e) => {
      if (ctx.linkError(e)) return
      if (statusOf(e) === 422) {
        const fe = fieldErrors(e)
        if (fe.drawing || fe.full_name) {
          setDrawErr(fe.drawing || '')
          setNameErr(fe.full_name || '')
          setErr('')
          if (fe.full_name && !fe.drawing) document.getElementById('ja-name')?.focus()
          return
        }
      }
      if (statusOf(e) === 409) { ctx.refetch(); qc.invalidateQueries({ queryKey: key }) }
      setErr(sayError(e, t('join.errSign')))
    },
  })
  const back = (
    <button type="button" className="inline-flex items-center gap-2 min-h-12 text-base text-slate-700 hover:text-slate-900" onClick={() => go('home')} data-testid="join-back">
      <ArrowLeft size={20} className="rtl:rotate-180" aria-hidden="true" /> {t('join.allSteps')}
    </button>
  )
  if (letter.isLoading) return <>{back}<Loading text={t('join.loadingLetter')} /></>
  if (letter.isError) {
    if (statusOf(letter.error) === 401 || linkGone(letter.error)) return null
    return <>{back}<LoadError error={letter.error} onRetry={letter.refetch} retrying={letter.isFetching} fallback={t('join.errLetter')} testId="join-appointment-error" /></>
  }
  const l = letter.data || {}
  const o = l.offer || {}
  if (o.status === 'accepted') return <Signed go={go} name={o.signed_name} />
  const ready = name.trim().length >= 2 && agree && !!drawing
  return (
    <section className="space-y-4" aria-labelledby="join-appt-title" data-testid="join-appointment">
      {back}
      <h2 id="join-appt-title" className="text-2xl font-semibold">{t('join.apptTitle')}</h2>
      <dl className="card p-4 grid grid-cols-1 gap-2 text-base">
        {o.terms?.designation && <div><dt className="text-sm text-slate-500">{t('join.job')}</dt><dd className="font-medium">{o.terms.designation}</dd></div>}
        {o.terms?.joining_date && <div><dt className="text-sm text-slate-500">{t('join.joiningDate')}</dt><dd className="font-medium">{longDate(o.terms.joining_date)}</dd></div>}
        {(l.pay || l.pay_parts) && <div><dt className="text-sm text-slate-500">{t('join.pay')}</dt><dd className="font-medium" dir="auto">{payText(l.pay_parts, l.pay)}</dd></div>}
      </dl>
      <p className="text-sm text-slate-500">{t('join.letterHint')}</p>
      <LetterPages src={`${ctx.base}/appointment/pages`} session={session} pages={l.pages} testid="join-appointment-letter" onLinkError={ctx.linkError} />
      <form className="card p-5 space-y-4" noValidate data-testid="join-appointment-form"
        onSubmit={(e) => { e.preventDefault(); if (!ready || sign.isPending) return; setNameErr(''); setDrawErr(''); setErr(''); sign.mutate() }}>
        <h3 className="text-lg font-semibold">{t('join.apptSignTitle')}</h3>
        <p id="ja-sign-help" className="text-sm text-slate-600">{t('letter.signHelp')}</p>
        <div>
          <SignaturePad id="ja-signature" label={t('letter.signLabel')} error={drawErr} disabled={sign.isPending}
            labels={{ signHere: t('letter.signHere'), clear: t('letter.clear'), pad: t('letter.padLabel') }}
            describedBy={drawErr ? 'ja-sign-help ja-signature-error' : 'ja-sign-help'}
            onChange={(d) => { setDrawing(d); if (drawErr) setDrawErr('') }} />
          {drawErr && <p id="ja-signature-error" className="text-base text-red-700 mt-1" role="alert" data-testid="ja-signature-error">{drawErr}</p>}
        </div>
        <Field id="ja-name" label={t('join.apptName')} error={nameErr}>
          <input id="ja-name" className="input min-h-12 text-base" autoComplete="name" maxLength={120} dir="auto" value={name}
            onChange={(e) => { setName(e.target.value); if (nameErr) setNameErr('') }} {...describe('ja-name', null, nameErr)} />
        </Field>
        <label htmlFor="ja-agree" className="flex items-start gap-3 min-h-12 cursor-pointer">
          <input id="ja-agree" type="checkbox" className="mt-1 h-6 w-6 shrink-0 rounded border-slate-300" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
          <span className="text-base">{t('join.apptAgree')}</span>
        </label>
        <Problem text={err} testid="join-appointment-sign-error" />
        {!ready && !sign.isPending && <p className="text-sm text-slate-600" data-testid="join-appointment-hint">{t('join.apptHint')}</p>}
        <BigButton type="submit" pending={sign.isPending} disabled={!ready} data-testid="join-appointment-sign">
          {!sign.isPending && <FileSignature size={20} aria-hidden="true" />} {sign.isPending ? t('join.signing') : t('join.apptSign')}
        </BigButton>
      </form>
    </section>
  )
}

function Signed({ go, name }) {
  const { t } = useI18n()
  return (
    <div className="space-y-4">
      <section className="card p-5 space-y-3 border-emerald-200 bg-emerald-50/60" role="status" data-testid="join-appointment-signed">
        <p className="flex items-center gap-2 text-xl font-semibold text-emerald-800"><CheckCircle2 size={26} aria-hidden="true" /> {t('join.apptSignedTitle')}</p>
        <p className="text-lg leading-relaxed">{t('join.apptSigned')}</p>
        {name && <p className="text-sm text-slate-600">{t('join.signedAs', { name })}</p>}
      </section>
      <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={() => go('home')} data-testid="join-signed-home">
        {t('join.backToSteps')}
      </button>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── after the code: the form */

function Portal({ token, base, session, hello, onSessionEnded, onGone }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const cfg = useMemo(() => ({ ...PUBLIC, headers: session ? { 'X-Link-Session': session } : {} }), [session])
  const formKey = useMemo(() => ['public-join-form', token, session], [token, session])
  const form = useQuery({
    queryKey: formKey,
    queryFn: () => api.get(`${base}/form`, cfg).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    refetchOnMount: 'always',
    staleTime: 0,
  })
  useEffect(() => {
    const e = form.error
    if (!e) return
    if (statusOf(e) === 401) onSessionEnded()
    else if (isGone(e)) onGone(errorText(e, t('join.errLoad')))
  }, [form.error]) // eslint-disable-line react-hooks/exhaustive-deps

  const [screen, setScreen] = useState(() => readSession(screenKey(token)) || 'home')
  const go = useCallback((s) => {
    setScreen(s)
    writeSession(screenKey(token), s === 'home' || s === 'signed' || s === 'submitted' ? '' : s)
    try { window.scrollTo({ top: 0 }) } catch { /* old browsers */ }
  }, [token])

  const ctx = useMemo(() => ({
    base, cfg,
    setForm: (d) => { if (d) qc.setQueryData(formKey, d) },
    refetch: () => qc.invalidateQueries({ queryKey: formKey }),
    linkError: (e) => {
      if (statusOf(e) === 401) { onSessionEnded(); return true }
      if (linkGone(e)) { onGone(errorText(e, t('join.errLoad'))); return true }
      return false
    },
  }), [base, cfg, formKey, qc, onSessionEnded, onGone, t])

  if (form.isLoading) return <Loading text={t('join.loading')} />
  if (form.isError) {
    if (statusOf(form.error) === 401 || isGone(form.error)) return null
    return <LoadError error={form.error} onRetry={form.refetch} retrying={form.isFetching} fallback={t('join.errLoad')} testId="join-load-error" />
  }
  const f = form.data || {}
  const keys = Object.keys(f.sections || {}).filter((k) => SECTIONS.includes(k))
  let s = screen
  if (SECTIONS.includes(s) && !keys.includes(s)) s = 'home'
  if (s === 'appointment' && !f.appointment) s = 'home'
  if (s === 'policies' && !(f.policies || []).length) s = 'home'
  if (!['home', 'review', 'submitted', 'appointment', 'signed', 'policies', ...keys].includes(s)) s = 'home'
  const next = (k) => {
    const i = keys.indexOf(k)
    go(i >= 0 && i < keys.length - 1 ? keys[i + 1] : 'review')
  }

  if (keys.includes(s)) return <StepScreen key={s} k={s} keys={keys} f={f} ctx={ctx} go={go} next={next} />
  if (s === 'review') return <Review f={f} keys={keys} ctx={ctx} go={go} />
  if (s === 'submitted') return <Submitted f={f} go={go} />
  if (s === 'appointment') return <AppointmentScreen token={token} session={session} ctx={ctx} go={go} onSessionEnded={onSessionEnded} onGone={onGone} />
  if (s === 'signed') return <Signed go={go} name={f.appointment?.signed_name} />
  if (s === 'policies') return <PoliciesScreen f={f} ctx={ctx} go={go} />
  return <Home f={f} hello={hello} keys={keys} go={go} />
}

/* ─────────────────────────────────────────────────────────────── page */

export default function JoinLink() {
  const { token = '' } = useParams()
  const { t, setLang } = useI18n()
  const longDate = useLongDate()
  const qc = useQueryClient()
  const [session, setSession] = useState(() => readSession(sessionKey(token)))
  const [notice, setNotice] = useState('')
  const [gone, setGone] = useState('')
  const langSet = useRef(false)
  const base = `/api/public/join/${encodeURIComponent(token)}`

  const info = useQuery({
    queryKey: ['public-join', token],
    queryFn: () => api.get(base, PUBLIC).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  })
  const d = info.data

  // The language HR chose for this person, once; the picker changes it after that
  useEffect(() => {
    if (!d?.language || langSet.current) return
    langSet.current = true
    setLang(d.language, { save: false })
  }, [d?.language, setLang])

  const verified = (s) => {
    writeSession(sessionKey(token), s)
    setSession(s)
    setNotice('')
    if (!s) qc.invalidateQueries({ queryKey: ['public-join', token] })   // no code needed after all: ask again
  }
  const sessionEnded = useCallback(() => {
    writeSession(sessionKey(token), '')
    setSession('')
    setNotice(t('join.sessionEnded'))
    qc.invalidateQueries({ queryKey: ['public-join', token] })
  }, [token, t, qc])

  let body
  if (gone) body = <LinkGone message={gone} />
  else if (info.isLoading) body = <Loading text={t('join.loading')} />
  else if (info.isError) {
    body = isGone(info.error) ? <LinkGone message={errorText(info.error, t('join.errLoad'))} />
      : <LoadError error={info.error} onRetry={info.refetch} retrying={info.isFetching} fallback={t('join.errLoad')} testId="join-load-error" />
  } else if (d.status === 'hired') body = <LinkGone message={t('join.hiredMsg')} />
  else if (['dropped', 'declined', 'expired'].includes(d.status)) body = <LinkGone message={t('join.closedMsg')} />
  else if (d.otp_required && !session) {
    body = (
      <>
        <section className="card p-5 space-y-2" data-testid="join-hello">
          <p className="text-xl leading-relaxed font-medium">
            {t('join.hello', { first_name: d.first_name, company: d.company || t('join.theCompany'), date: longDate(d.joining_date) })}
          </p>
          <p className="text-base text-slate-600">{t('join.intro')}</p>
        </section>
        <LinkCodeStep base={base} ns="join" prefix="join" info={d} notice={notice} onVerified={verified} onGone={setGone}
          verifyLabel="join.openForm" verifyingLabel="join.opening" />
      </>
    )
  } else {
    body = <Portal token={token} base={base} session={session} hello={d} onSessionEnded={sessionEnded} onGone={setGone} />
  }
  return <Shell>{body}</Shell>
}
