import { useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Building2, CheckCircle2, Loader2, MapPin, Send, X } from 'lucide-react'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError } from '../services/validate'
import { FormError, splitErrors } from '../components/expenseCommon'
import { FieldError, errProps, fmtDay } from '../components/journeyCommon'
import { PUBLIC, statusOf } from '../components/linkCommon'

/* Roadmap 29 F: a recruitment agency's link for one vacancy (no sign-in). They read the job, submit candidates
 * and follow only their own submissions, in plain stage words.
 *   GET /api/public/hiring/agency/{token}   POST (multipart: name, phone, email?, note?, consent, resume?) */

const MAX_RESUME = 10 * 1024 * 1024
const EMPLOYMENT = { full_time: 'Full time', part_time: 'Part time', contract: 'Contract', intern: 'Intern', seasonal: 'Seasonal' }
const WORD_TONE = {
  Shortlisted: 'bg-emerald-50 text-emerald-800', Interviewing: 'bg-sky-50 text-sky-800', Selected: 'bg-emerald-100 text-emerald-900',
  'Not selected': 'bg-slate-100 text-slate-700', Withdrawn: 'bg-slate-100 text-slate-700', 'On hold': 'bg-amber-50 text-amber-900',
}

function Shell({ company, children }) {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900" lang="en" dir="ltr">
      <header className="bg-white border-b border-slate-200">
        <div className="max-w-3xl mx-auto px-4 py-3 flex items-center gap-2">
          <Building2 size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
          <p className="text-lg font-semibold truncate">{company ? `${company}: Agency Submissions` : 'Agency Submissions'}</p>
        </div>
      </header>
      <main className="max-w-3xl mx-auto px-4 py-5 space-y-4">{children}</main>
    </div>
  )
}

function Submit({ token, onDone }) {
  const fileRef = useRef(null)
  const [f, setF] = useState({ name: '', phone: '', email: '', note: '', consent: false })
  const [file, setFile] = useState(null)
  const [err, setErr] = useState({ fields: {}, text: '' })
  const [done, setDone] = useState('')
  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('name', f.name.trim())
      fd.append('phone', f.phone.trim())
      if (f.email.trim()) fd.append('email', f.email.trim())
      if (f.note.trim()) fd.append('note', f.note.trim())
      fd.append('consent', f.consent ? 'true' : 'false')
      if (file) fd.append('resume', file)
      return api.post(`/api/public/hiring/agency/${encodeURIComponent(token)}`, fd, PUBLIC).then((r) => r.data)
    },
    onSuccess: (page) => {
      setDone(`${f.name.trim()} is submitted.`)
      setF({ name: '', phone: '', email: '', note: '', consent: false })
      setFile(null)
      if (fileRef.current) fileRef.current.value = ''
      setErr({ fields: {}, text: '' })
      onDone(page)
    },
    onError: (e) => { setDone(''); setErr(splitErrors(e, ['name', 'phone', 'email', 'note', 'consent', 'resume'], 'Could not submit the candidate')); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const fields = checkForm(f, { phone: { pattern: 'phone' }, email: { pattern: 'email' } })
    if (f.name.trim().length < 2) fields.name = 'Their name, please'
    if (f.phone.trim().length < 6) fields.phone = 'Their phone number, please'
    if (!f.consent) fields.consent = 'Confirm the candidate agreed to share their details for this job'
    setErr({ fields, text: '' })
    if (Object.keys(fields).length) { focusFirstError(); return }
    send.mutate()
  }
  const pick = (e) => {
    const x = e.target.files?.[0] || null
    const bad = x && !/\.(pdf|docx|jpe?g|png|webp)$/i.test(x.name) ? 'A PDF, Word (.docx) or a photo (JPG, PNG, WebP), please' : x && x.size > MAX_RESUME ? 'The resume is over 10 MB' : ''
    setErr((o) => ({ ...o, fields: { ...o.fields, resume: bad || undefined } }))
    if (bad) { e.target.value = ''; return }
    setFile(x)
  }
  const set = (k) => (e) => {
    setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
    setErr((o) => ({ ...o, fields: { ...o.fields, [k]: undefined } }))
  }
  const fe = err.fields
  return (
    <form onSubmit={submit} className="card p-4 space-y-3" data-testid="agency-submit" noValidate aria-labelledby="ag-submit-title">
      <h2 id="ag-submit-title" className="text-lg font-semibold">Submit a Candidate</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label className="label label-req" htmlFor="ag-name">Full name</label>
          <input id="ag-name" className="input" value={f.name} onChange={set('name')} maxLength={120} autoComplete="off" {...errProps('ag-name', fe.name)} data-testid="agency-name" />
          <FieldError id="ag-name-error" text={fe.name} />
        </div>
        <div>
          <label className="label label-req" htmlFor="ag-phone">Phone number</label>
          <input id="ag-phone" type="tel" inputMode="tel" className="input" value={f.phone} onChange={set('phone')} maxLength={20} autoComplete="off" {...errProps('ag-phone', fe.phone)} data-testid="agency-phone" />
          <FieldError id="ag-phone-error" text={fe.phone} />
        </div>
        <div>
          <label className="label" htmlFor="ag-email">E-mail <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="ag-email" type="email" inputMode="email" className="input" value={f.email} onChange={set('email')} maxLength={120} autoComplete="off" {...errProps('ag-email', fe.email)} />
          <FieldError id="ag-email-error" text={fe.email} />
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="ag-resume">Resume <span className="font-normal text-slate-400">(PDF, Word or a photo, up to 10 MB, optional)</span></label>
          <div className="flex items-center gap-2 min-w-0">
            <input ref={fileRef} id="ag-resume" type="file" accept=".pdf,.docx,.jpg,.jpeg,.png,.webp" className="block w-full text-sm" onChange={pick} {...errProps('ag-resume', fe.resume)} data-testid="agency-resume" />
            {file && <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10" aria-label="Remove the file"
              onClick={() => { setFile(null); if (fileRef.current) fileRef.current.value = '' }}><X size={16} /></button>}
          </div>
          <FieldError id="ag-resume-error" text={fe.resume} />
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="ag-note">Note for HR <span className="font-normal text-slate-400">(optional)</span></label>
          <textarea id="ag-note" rows={2} className="input" value={f.note} onChange={set('note')} maxLength={500} {...errProps('ag-note', fe.note)} />
          <FieldError id="ag-note-error" text={fe.note} />
        </div>
      </div>
      <div>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5" checked={f.consent} onChange={set('consent')} {...errProps('ag-consent', fe.consent)} data-testid="agency-consent" />
          <span>The candidate agreed that we share their details with the company for this job.</span>
        </label>
        <FieldError id="ag-consent-error" text={fe.consent} />
      </div>
      <FormError text={err.text} testid="agency-error" />
      {done && <p className="text-sm text-emerald-700 flex items-center gap-1.5" role="status" data-testid="agency-done"><CheckCircle2 size={15} aria-hidden="true" /> {done}</p>}
      <div className="flex justify-end">
        <button type="submit" className="btn-primary" disabled={send.isPending} data-testid="agency-send">
          {send.isPending ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />} {send.isPending ? 'Sending…' : 'Submit'}
        </button>
      </div>
    </form>
  )
}

export default function AgencyLink() {
  const { token = '' } = useParams()
  const qc = useQueryClient()
  const key = ['agency-link', token]
  const q = useQuery({
    queryKey: key,
    queryFn: () => api.get(`/api/public/hiring/agency/${encodeURIComponent(token)}`, PUBLIC).then((r) => r.data),
    retry: (n, e) => ![404, 410].includes(statusOf(e)) && n < 2,
  })
  if (q.isLoading) return <Shell><LoadingSpinner /></Shell>
  if (q.isError) {
    const s = statusOf(q.error)
    if (s === 404 || s === 410) {
      return (
        <Shell>
          <div className="card p-5 border-amber-200 bg-amber-50/60 space-y-2" role="alert" data-testid="agency-link-gone">
            <p className="flex items-start gap-2 text-lg font-medium text-amber-900"><AlertTriangle size={20} className="mt-1 shrink-0" aria-hidden="true" />
              {s === 410 ? errorText(q.error, 'This link no longer works. Ask the company for a new one.') : 'This link is not valid. Check that you copied all of it, or ask the company for a new one.'}</p>
          </div>
        </Shell>
      )
    }
    return <Shell><LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /></Shell>
  }
  const d = q.data
  const v = d.vacancy
  const facts = [EMPLOYMENT[v.employment_type] || v.employment_type, v.openings ? `${v.openings} opening${v.openings === 1 ? '' : 's'}` : null,
    v.experience_min ? `${v.experience_min}+ years of experience` : null, v.education, v.closes_on ? `Open until ${fmtDay(v.closes_on)}` : null].filter(Boolean)
  return (
    <Shell company={d.company}>
      <div data-testid="agency-page" className="space-y-4">
        <section className="card p-4 space-y-2" aria-labelledby="ag-job">
          <p className="text-sm text-slate-500">For {d.agency || 'your agency'}</p>
          <h1 id="ag-job" className="text-xl font-semibold break-words">{v.title} <span className="font-mono text-sm text-slate-400">{v.code}</span></h1>
          {v.site && <p className="text-sm text-slate-600 flex items-center gap-1"><MapPin size={14} aria-hidden="true" /> {v.site}</p>}
          {facts.length > 0 && <p className="text-sm text-slate-600">{facts.join(' · ')}</p>}
          {v.pay && <p className="text-sm font-medium text-slate-800">{v.pay}</p>}
          {v.description && <p className="text-sm text-slate-700 whitespace-pre-wrap break-words">{v.description}</p>}
        </section>
        {d.open ? <Submit token={token} onDone={(page) => qc.setQueryData(key, page)} /> : (
          <p className="card p-4 text-sm text-amber-900 bg-amber-50/60 border-amber-200" role="status" data-testid="agency-closed">This job is closed: it takes no more submissions.</p>
        )}
        <section className="space-y-2" aria-labelledby="ag-subs">
          <h2 id="ag-subs" className="text-lg font-semibold">Your Submissions</h2>
          {d.submissions.length === 0 ? <div className="card"><EmptyState icon={Send} compact title="No Submissions Yet" text={d.open ? 'Submit a candidate above and follow their progress here.' : 'Candidates you submit show here.'} /></div> : (
            <ul className="card divide-y divide-slate-100">
              {d.submissions.map((s) => (
                <li key={s.id} className="p-3 flex flex-wrap items-center gap-2" data-testid="agency-submission">
                  <span className="flex-1 min-w-0 font-medium break-words">{s.name}</span>
                  <span className="text-xs text-slate-500 whitespace-nowrap">{fmtDay(s.submitted_on)}</span>
                  <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${WORD_TONE[s.where] || 'bg-slate-100 text-slate-700'}`}>{s.where}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Shell>
  )
}
