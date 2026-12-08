import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Briefcase, Gift, Loader2, MapPin, Search, Send, UserPlus, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { money } from '../services/money'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FormError } from '../components/expenseCommon'
import { FieldError, errProps } from '../components/journeyCommon'
import { focusFirstError, formatProblem } from '../services/validate'
import EmptyState from '../components/EmptyState'
import { useI18n } from '../i18n'

/* Roadmap 29 F: every employee sees the open jobs, refers someone and follows their referrals.
 *   GET /api/recruit/channels/internal-jobs   POST /referrals (multipart)   GET /referrals/mine */

const BASE = '/api/recruit/channels'
const MAX_RESUME = 10 * 1024 * 1024

// The server's English words -> ref.* keys (anything else is shown as it came)
const WORDS = {
  Received: 'received', 'Being reviewed': 'reviewed', Shortlisted: 'shortlisted', Interviewing: 'interviewing', 'On hold': 'on_hold',
  Selected: 'selected', 'Not selected': 'not_selected', Withdrawn: 'withdrawn', Joined: 'joined',
  'Joined — bonus added to payroll': 'bonus_due', 'Joined — bonus paid': 'bonus_paid', Closed: 'closed',
}
const ERRORS = [
  [/^Their name, please/, 'name'], [/^Their phone number \(or e-mail\)/, 'contact'], [/^You can't refer yourself/, 'self'],
  [/^This person already works here/, 'employee'], [/^A colleague has already referred/, 'taken'], [/^This job is not open/, 'closed'],
  [/^A PDF, Word/, 'file_type'], [/^The resume is over/, 'file_big'], [/^This file is not a PDF/, 'not_pdf'], [/^This file is not a Word/, 'not_docx'],
]
const sayErr = (t, msg) => {
  const hit = ERRORS.find(([re]) => re.test(String(msg || '')))
  return hit ? t(`ref.e.${hit[1]}`) : msg
}
const WORD_TONE = {
  shortlisted: 'bg-emerald-50 text-emerald-800', interviewing: 'bg-sky-50 text-sky-800', selected: 'bg-emerald-100 text-emerald-900',
  joined: 'bg-emerald-100 text-emerald-900', bonus_due: 'bg-amber-50 text-amber-900', bonus_paid: 'bg-emerald-600 text-white',
  not_selected: 'bg-slate-100 text-slate-700', withdrawn: 'bg-slate-100 text-slate-700', closed: 'bg-slate-100 text-slate-700', on_hold: 'bg-amber-50 text-amber-900',
}

function jobText(job, lang) {
  const tr = job.i18n?.[lang]
  return { title: tr?.title || job.title, description: tr?.description || job.description }
}

/* ─────────────────────────────────────────────── refer form */

function ReferForm({ job, title, onDone }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const fileRef = useRef(null)
  const [f, setF] = useState({ name: '', phone: '', email: '', note: '' })
  const [file, setFile] = useState(null)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const id = (k) => `ref-${job.id}-${k}`
  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('vacancy_id', String(job.id))
      fd.append('name', f.name.trim())
      if (f.phone.trim()) fd.append('phone', f.phone.trim())
      if (f.email.trim()) fd.append('email', f.email.trim())
      if (f.note.trim()) fd.append('note', f.note.trim())
      if (file) fd.append('resume', file)
      return api.post(`${BASE}/referrals`, fd).then((r) => r.data)
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['referrals', 'mine'] })
      toast.success(t('ref.sent', { name: r.name || f.name.trim(), job: title }))
      onDone()
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      const out = {}
      for (const [k, v] of Object.entries(fe)) out[k] = sayErr(t, v)
      const shown = ['name', 'phone', 'email', 'note', 'resume']
      setErrs(out)
      const hidden = Object.keys(out).filter((k) => !shown.includes(k))
      setFormErr(Object.keys(out).length && !hidden.length ? '' : sayErr(t, hidden.length ? out[hidden[0]] : errorText(e, t('ref.send_failed'))))
      focusFirstError()
    },
  })
  const pickFile = (e) => {
    const x = e.target.files?.[0] || null
    setErrs((o) => ({ ...o, resume: undefined }))
    if (x && !/\.(pdf|docx|jpe?g|png|webp)$/i.test(x.name)) { setErrs((o) => ({ ...o, resume: t('ref.e.file_type') })); e.target.value = ''; return }
    if (x && x.size > MAX_RESUME) { setErrs((o) => ({ ...o, resume: t('ref.e.file_big') })); e.target.value = ''; return }
    setFile(x)
  }
  const submit = (e) => {
    e.preventDefault()
    const out = {}
    if (f.name.trim().length < 2) out.name = t('ref.e.name')
    if (!f.phone.trim() && !f.email.trim()) out.phone = t('ref.e.contact')
    else {
      if (formatProblem(f.phone, 'phone')) out.phone = formatProblem(f.phone, 'phone')
      if (formatProblem(f.email, 'email')) out.email = formatProblem(f.email, 'email')
    }
    setErrs(out); setFormErr('')
    if (Object.keys(out).length) { focusFirstError(); return }
    send.mutate()
  }
  const set = (k) => (e) => {
    setF({ ...f, [k]: e.target.value })
    setErrs((o) => (o[k] || (k === 'email' && o.phone) ? { ...o, [k]: undefined, ...(k === 'email' ? { phone: undefined } : {}) } : o))
  }
  return (
    <form onSubmit={submit} className="rounded-lg border border-brand-200 bg-brand-50/40 p-3 space-y-3" data-testid="ref-form" noValidate>
      <p className="font-medium text-slate-900">{t('ref.refer_for', { job: title })}</p>
      <p className="text-sm text-slate-600">{t('ref.ask_first')}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label className="label label-req" htmlFor={id('name')}>{t('ref.name')}</label>
          <input id={id('name')} className="input" autoComplete="off" value={f.name} onChange={set('name')} maxLength={120} {...errProps(id('name'), errs.name)} data-testid="ref-name" />
          <FieldError id={`${id('name')}-error`} text={errs.name} />
        </div>
        <div>
          <label className="label" htmlFor={id('phone')}>{t('ref.phone')}</label>
          <input id={id('phone')} type="tel" inputMode="tel" dir="ltr" className="input" autoComplete="off" value={f.phone} onChange={set('phone')} maxLength={20} {...errProps(id('phone'), errs.phone)} data-testid="ref-phone" />
          <FieldError id={`${id('phone')}-error`} text={errs.phone} />
        </div>
        <div>
          <label className="label" htmlFor={id('email')}>{t('ref.email')} <span className="font-normal text-slate-400">{t('ref.optional')}</span></label>
          <input id={id('email')} type="email" dir="ltr" className="input" autoComplete="off" value={f.email} onChange={set('email')} maxLength={120} {...errProps(id('email'), errs.email)} />
          <FieldError id={`${id('email')}-error`} text={errs.email} />
        </div>
        <p className="sm:col-span-2 text-xs text-slate-500 -mt-1">{t('ref.phone_or_email')}</p>
        <div className="sm:col-span-2">
          <label className="label" htmlFor={id('note')}>{t('ref.note')} <span className="font-normal text-slate-400">{t('ref.optional')}</span></label>
          <textarea id={id('note')} rows={2} className="input" value={f.note} onChange={set('note')} maxLength={500} {...errProps(id('note'), errs.note)} />
          <FieldError id={`${id('note')}-error`} text={errs.note} />
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor={id('resume')}>{t('ref.resume')} <span className="font-normal text-slate-400">{t('ref.optional')}</span></label>
          <div className="flex items-center gap-2 min-w-0">
            <input ref={fileRef} id={id('resume')} type="file" accept=".pdf,.docx,.jpg,.jpeg,.png,.webp"
              className="block w-full min-w-0 text-sm" onChange={pickFile} {...errProps(id('resume'), errs.resume)} data-testid="ref-resume" />
            {file && (
              <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10" aria-label={t('ref.remove_file')}
                onClick={() => { setFile(null); if (fileRef.current) fileRef.current.value = '' }}><X size={16} /></button>
            )}
          </div>
          <FieldError id={`${id('resume')}-error`} text={errs.resume} />
        </div>
      </div>
      <FormError text={formErr} testid="ref-form-error" />
      <div className="flex flex-wrap gap-2 justify-end">
        <button type="button" className="btn-secondary" onClick={onDone}>{t('ref.cancel')}</button>
        <button type="submit" className="btn-primary" disabled={send.isPending} data-testid="ref-send">
          {send.isPending ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />} {t('ref.send')}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────── a job */

function Job({ job }) {
  const { t, lang, fmtDate } = useI18n()
  const [more, setMore] = useState(false)
  const [refer, setRefer] = useState(false)
  const { title, description } = jobText(job, lang)
  const facts = [
    job.employment_type && (t(`ref.emp.${job.employment_type}`).startsWith('ref.') ? job.employment_type : t(`ref.emp.${job.employment_type}`)),
    job.openings ? t('ref.openings', { n: job.openings }) : null,
    job.experience_min ? t('ref.experience', { n: job.experience_min }) : null,
    job.closes_on ? t('ref.closes', { date: fmtDate(job.closes_on, { day: 'numeric', month: 'short' }) }) : null,
  ].filter(Boolean)
  return (
    <li className="card p-4 space-y-2" data-testid="ref-job">
      <div className="flex flex-wrap items-start gap-2">
        <div className="flex-1 min-w-0">
          <h3 className="font-semibold text-slate-900 break-words" dir="auto">{title}</h3>
          <p className="text-sm text-slate-500 flex flex-wrap items-center gap-x-2">
            {job.site && <span className="inline-flex items-center gap-1"><MapPin size={13} aria-hidden="true" /> {job.site}</span>}
            <span className="font-mono text-xs" dir="ltr">{job.code}</span>
          </p>
        </div>
        {job.referral_bonus ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 text-emerald-800 px-2.5 py-1 text-sm font-medium" data-testid="ref-job-bonus">
            <Gift size={14} aria-hidden="true" /> {t('ref.bonus', { amount: money(job.referral_bonus, job.currency || 'INR') })}
          </span>
        ) : null}
      </div>
      {facts.length > 0 && <p className="text-sm text-slate-600">{facts.join(' · ')}</p>}
      {job.pay && <p className="text-sm text-slate-700">{job.pay}</p>}
      {more && description && <p className="text-sm text-slate-700 whitespace-pre-wrap break-words" dir="auto">{description}</p>}
      {refer ? <ReferForm job={job} title={title} onDone={() => setRefer(false)} /> : (
        <div className="flex flex-wrap gap-2 pt-1">
          <button type="button" className="btn-primary text-sm" onClick={() => setRefer(true)} data-testid="ref-open-form"><UserPlus size={15} /> {t('ref.refer')}</button>
          {description && <button type="button" className="btn-secondary text-sm" onClick={() => setMore(!more)} aria-expanded={more}>{more ? t('ref.hide') : t('ref.details')}</button>}
        </div>
      )}
    </li>
  )
}

/* ─────────────────────────────────────────────── my referrals */

function Mine() {
  const { t, fmtDate } = useI18n()
  const q = useQuery({ queryKey: ['referrals', 'mine'], queryFn: () => api.get(`${BASE}/referrals/mine`).then((r) => r.data) })
  const day = (d) => fmtDate(d, { day: 'numeric', month: 'short', year: 'numeric' })
  return (
    <section className="space-y-3" aria-labelledby="ref-mine-title">
      <h2 id="ref-mine-title" className="text-lg font-semibold text-slate-900">{t('ref.mine')}</h2>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('ref.mine_error')} /> : !q.data.length ? (
        <div className="card"><EmptyState icon={UserPlus} compact title={t('ref.mine_empty')} testid="ref-mine-empty" /></div>
      ) : (
        <ul className="card divide-y divide-slate-100">
          {q.data.map((r) => {
            const w = WORDS[r.where]
            return (
              <li key={r.id} className="p-3 flex flex-wrap items-start gap-2" data-testid="ref-mine-row">
                <div className="flex-1 min-w-0">
                  <p className="font-medium text-slate-900 break-words">{r.name}</p>
                  <p className="text-sm text-slate-600 break-words">{r.job} <span className="font-mono text-xs text-slate-400" dir="ltr">{r.code}</span></p>
                  <p className="text-xs text-slate-500">
                    {t('ref.referred_on', { date: day(r.created_at) })}
                    {r.bonus_amount ? ` · ${t('ref.bonus_of', { amount: money(r.bonus_amount, r.currency || 'INR') })}` : ''}
                    {r.bonus_due_on && r.status === 'joined' ? ` · ${t('ref.bonus_due', { date: day(r.bonus_due_on) })}` : ''}
                  </p>
                </div>
                <span className={`rounded-full px-2.5 py-1 text-xs font-medium max-w-full break-words ${WORD_TONE[w] || 'bg-slate-100 text-slate-700'}`} data-testid="ref-mine-where">
                  {w ? t(`ref.w.${w}`) : r.where}
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

export default function JobsReferrals() {
  const { t, lang } = useI18n()
  const [q, setQ] = useState('')
  const jobs = useQuery({ queryKey: ['referrals', 'jobs'], queryFn: () => api.get(`${BASE}/internal-jobs`).then((r) => r.data), staleTime: 60_000 })
  const words = q.trim().toLowerCase()
  const rows = (jobs.data || []).filter((j) => {
    if (!words) return true
    const { title } = jobText(j, lang)
    return [title, j.title, j.designation, j.site, j.code].some((x) => String(x || '').toLowerCase().includes(words))
  })
  return (
    <div className="space-y-6 max-w-4xl" data-testid="jobs-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><Briefcase size={22} className="text-brand-600" aria-hidden="true" /> {t('ref.title')}</h1>
        <p className="page-subtitle">{t('ref.intro')}</p>
      </div>
      <section className="space-y-3" aria-labelledby="ref-jobs-title">
        <div className="flex flex-wrap items-end gap-3">
          <h2 id="ref-jobs-title" className="text-lg font-semibold text-slate-900 flex-1">{t('ref.jobs')}</h2>
          {(jobs.data || []).length > 4 && (
            <div className="relative w-full sm:w-64">
              <label htmlFor="ref-q" className="sr-only">{t('ref.search')}</label>
              <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
              <input id="ref-q" type="search" maxLength={60} className="input ps-9" placeholder={t('ref.search')} value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
          )}
        </div>
        {jobs.isLoading ? <LoadingSpinner /> : jobs.isError ? <LoadError error={jobs.error} onRetry={jobs.refetch} retrying={jobs.isFetching} fallback={t('ref.load_error')} /> : !rows.length ? (
          <div className="card"><EmptyState icon={words ? Search : Briefcase} compact title={words ? t('ref.no_match') : t('ref.no_jobs')} testid="ref-no-jobs" /></div>
        ) : (
          <ul className="space-y-3">{rows.map((j) => <Job key={j.id} job={j} />)}</ul>
        )}
      </section>
      <Mine />
    </div>
  )
}
