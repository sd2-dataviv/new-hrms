import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { CheckCircle2, Download, FileArchive, ShieldCheck, ShieldOff, UserX } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'
import { blobError } from '../components/expenseCommon'
import { FieldError } from '../components/journeyCommon'
import EmptyState from '../components/EmptyState'
import { checkField, focusFirstError, invalidProps, isoDaysFromToday, todayISO } from '../services/validate'
import { useI18n } from '../i18n'

/* Roadmap 34 K: /access-review. Managers confirm or remove their team's access (in their language); Group HR
 * starts reviews, decides HR accounts, signs the result off, exports it and downloads the evidence pack (English). */

async function saveBlob(url, fallbackName, params) {
  try {
    const res = await api.get(url, { responseType: 'blob', params })
    const cd = String(res.headers?.['content-disposition'] || '')
    const name = cd.match(/filename="?([^";]+)"?/)?.[1] || fallbackName
    const href = URL.createObjectURL(new Blob([res.data]))
    const a = document.createElement('a')
    a.href = href; a.download = name
    document.body.appendChild(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(href), 1000)
  } catch (e) { toast.error(await blobError(e, 'Could not download the file')) }
}

// The manager's list and the HR panel show the same review: refresh both
const refreshAll = (qc) => qc.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith('access-review') })

function PersonRow({ item, hr = false, onDone }) {
  const { t, fmtDate } = useI18n()
  const [removing, setRemoving] = useState(false)
  const [change, setChange] = useState(item.changes[0] || '')
  const [note, setNote] = useState('')
  const decide = useMutation({
    mutationFn: (body) => api.post(`/api/access-reviews/items/${item.id}/decide`, body).then((r) => r.data),
    onSuccess: () => { toast.success(hr ? 'Saved' : t('access.saved')); setRemoving(false); onDone() },
    onError: (e) => toast.error(errorText(e, 'Could not save the decision')),
  })
  const label = (c) => (hr ? { deactivate: 'Turn off sign-in (deactivate)', role_employee: 'Make an employee', role_manager: 'Make a manager (no HR access)', hr_assistant: 'HR assistant only', hr_payroll: 'Payroll officer only', hr_auditor: 'Auditor (read only)' }[c] : t(`access.change.${c}`))
  const role = hr ? `${item.role_label}${item.hr_role_label ? ` · ${item.hr_role_label}` : ''}` : t(`access.role.${item.role}`)
  const day = (d) => fmtDate(d, { day: 'numeric', month: 'short', year: 'numeric' })
  return (
    <li className="card p-3.5 space-y-2" data-testid={`ar-item-${item.id}`}>
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium text-slate-900 break-words" dir="auto">{item.name}</p>
          <p className="text-xs text-slate-500 flex flex-wrap gap-x-3 gap-y-1 mt-0.5">
            <span>{role}</span>
            {hr && item.email && <span dir="ltr" className="min-w-0 [overflow-wrap:anywhere]">{item.email}</span>}
            {hr && item.scope && <span>{item.scope}</span>}
            <span className={item.two_step ? 'text-emerald-700' : 'text-amber-700'}>
              {hr ? (item.two_step ? 'Two-step on' : 'Two-step off') : t(item.two_step ? 'access.two_step_on' : 'access.two_step_off')}
            </span>
            <span>{item.last_sign_in ? (hr ? `Last sign-in ${day(item.last_sign_in)}` : t('access.last_sign_in', { day: day(item.last_sign_in) }))
              : (hr ? 'Never signed in' : t('access.never_signed_in'))}</span>
            {hr && <span>Confirms: {item.reviewer_kind === 'hr' ? 'HR' : item.reviewer}</span>}
          </p>
        </div>
        {item.decision ? (
          <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${item.decision === 'keep' ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'}`} data-testid={`ar-done-${item.id}`}>
            {item.decision === 'keep' ? (hr ? 'Kept' : t('access.kept'))
              : (hr ? `Removed: ${label(item.change)}` : t('access.removed', { change: label(item.change) }))}
          </span>
        ) : !removing && (
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" disabled={decide.isPending}
              onClick={() => decide.mutate({ decision: 'keep' })} data-testid={`ar-keep-${item.id}`}>
              <CheckCircle2 size={14} aria-hidden="true" /> {hr ? 'Keep' : t('access.keep')}
            </button>
            {item.changes.length > 0 && (
              <button type="button" className="btn-secondary text-xs text-red-700 min-h-11 sm:min-h-0" onClick={() => setRemoving(true)}
                data-testid={`ar-remove-${item.id}`}>
                <UserX size={14} aria-hidden="true" /> {hr ? 'Remove' : t('access.remove')}
              </button>
            )}
          </div>
        )}
      </div>
      {removing && (
        <div className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2">
          <label className="block text-xs font-medium text-slate-700">
            {hr ? 'What to remove' : t('access.change')}
            <select className="input mt-1" value={change} onChange={(e) => setChange(e.target.value)} data-testid={`ar-change-${item.id}`}>
              {item.changes.map((c) => <option key={c} value={c}>{label(c)}</option>)}
            </select>
          </label>
          <label className="block text-xs font-medium text-slate-700">
            {hr ? 'Note (optional)' : t('access.note')}
            <input className="input mt-1 min-h-11 sm:min-h-0" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} dir="auto" />
          </label>
          <p className="text-sm text-red-800">{hr ? 'Remove this access now? It is changed at once and recorded.' : t('access.confirm_remove')}</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn bg-red-600 text-white hover:bg-red-700 text-sm" disabled={decide.isPending || !change}
              onClick={() => decide.mutate({ decision: 'remove', change, note: note || null })} data-testid={`ar-confirm-${item.id}`}>
              {hr ? (decide.isPending ? 'Saving…' : 'Yes, Remove') : t('access.confirm')}
            </button>
            <button type="button" className="btn-secondary text-sm" onClick={() => setRemoving(false)}>{hr ? 'Cancel' : t('access.cancel')}</button>
          </div>
        </div>
      )}
    </li>
  )
}

function MyTeam() {
  const { t, fmtDate } = useI18n()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['access-review-mine'], queryFn: () => api.get('/api/access-reviews/mine').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.error) return <LoadError error={q.error} fallback={t('access.error')} onRetry={q.refetch} />
  const { review, items } = q.data
  if (!review) return <div className="card"><EmptyState icon={ShieldCheck} title={t('access.none')} testid="ar-none" compact /></div>
  const day = fmtDate(review.due_on, { day: 'numeric', month: 'short', year: 'numeric' })
  const done = items.filter((i) => i.decision).length
  return (
    <section aria-labelledby="ar-team" className="space-y-3">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 id="ar-team" className="section-title" dir="auto">{review.name}</h2>
        <span className={`text-sm ${review.overdue ? 'text-red-700' : 'text-slate-600'}`}>
          {review.overdue ? t('access.overdue', { day }) : t('access.due', { day })}
        </span>
        {items.length > 0 && <span className="text-sm text-slate-600">{t('access.progress', { done, total: items.length })}</span>}
      </div>
      {items.length ? (
        <ul className="space-y-2">{items.map((i) => <PersonRow key={i.id} item={i} onDone={() => { refreshAll(qc); qc.invalidateQueries({ queryKey: ['inbox'] }) }} />)}</ul>
      ) : <div className="card"><EmptyState icon={CheckCircle2} title={t('access.nothing_mine')} testid="ar-mine-empty" compact /></div>}
      <p className="text-xs text-slate-500">{t('access.hr_note')}</p>
    </section>
  )
}

function ReviewDetail({ id, mayManage, onChanged }) {
  const qc = useQueryClient()
  const [who, setWho] = useState('')
  const [pending, setPending] = useState(false)
  const [search, setSearch] = useState('')
  const [force, setForce] = useState(false)
  const q = useQuery({
    queryKey: ['access-review', id, who, pending, search],
    queryFn: () => api.get(`/api/access-reviews/${id}`, { params: { who: who || undefined, pending: pending || undefined, q: search || undefined } }).then((r) => r.data),
  })
  const refresh = () => { refreshAll(qc); onChanged() }
  const close = useMutation({
    mutationFn: () => api.post(`/api/access-reviews/${id}/close`, { force }).then((r) => r.data),
    onSuccess: () => { toast.success('Signed off'); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not sign it off')),
  })
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/access-reviews/${id}/cancel`).then((r) => r.data),
    onSuccess: () => { toast.success('Cancelled'); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not cancel the review')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.error) return <LoadError error={q.error} fallback="Could not load the review" onRetry={q.refetch} />
  const { review: r, verify, items } = q.data
  const c = r.counts
  return (
    <div className="space-y-3" data-testid="ar-detail">
      <div className="card p-4 space-y-2">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h3 className="font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]" dir="auto">{r.name}</h3>
          <span className="text-sm text-slate-600">Started by {r.started_by} · due {r.due_on}{r.overdue ? ' (late)' : ''}</span>
          <span className="text-sm text-slate-600">{c.decided} of {c.total} decided · kept {c.kept} · removed {c.removed} · waiting: managers {c.pending_managers}, HR {c.pending_hr}</span>
        </div>
        {r.status === 'closed' && (
          <p className={`text-sm flex items-center gap-1.5 ${verify.intact ? 'text-emerald-700' : 'text-red-700'}`} data-testid="ar-verify">
            {verify.intact ? <ShieldCheck size={15} aria-hidden="true" /> : <ShieldOff size={15} aria-hidden="true" />}
            Signed off by {r.closed_by} · {verify.intact ? 'the signed result is intact' : 'the stored result does not match its signature'}
            <span className="font-mono text-xs text-slate-500 break-all">SHA-256 {r.sha256}</span>
          </p>
        )}
        {r.status === 'cancelled' && <p className="text-sm text-slate-600">Cancelled by {r.closed_by}</p>}
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary text-sm" onClick={() => saveBlob(`/api/access-reviews/${id}/export.xlsx`, `access-review-${id}.xlsx`)}><Download size={14} aria-hidden="true" /> Excel</button>
          <button type="button" className="btn-secondary text-sm" onClick={() => saveBlob(`/api/access-reviews/${id}/export.pdf`, `access-review-${id}.pdf`)}><Download size={14} aria-hidden="true" /> PDF</button>
          {mayManage && r.status === 'open' && (
            <>
              <label className="flex items-center gap-1.5 text-sm text-slate-700">
                <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} /> sign off with undecided people as "not decided"
              </label>
              <button type="button" className="btn-primary text-sm" disabled={close.isPending} onClick={() => close.mutate()} data-testid="ar-close">{close.isPending ? 'Signing off…' : 'Sign Off the Review'}</button>
              <button type="button" className="btn-secondary text-sm" disabled={cancel.isPending}
                onClick={() => { if (window.confirm('Cancel this review? Decisions made so far stay in the audit log.')) cancel.mutate() }}>Cancel the Review</button>
            </>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs font-medium text-slate-700">Who confirms
          <select className="input mt-1" value={who} onChange={(e) => setWho(e.target.value)}>
            <option value="">Everyone</option><option value="hr">HR</option><option value="manager">Managers</option>
          </select>
        </label>
        <label className="text-xs font-medium text-slate-700">Search
          <input type="search" className="input mt-1" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name or email" />
        </label>
        <label className="flex items-center gap-1.5 text-sm text-slate-700 pb-2">
          <input type="checkbox" checked={pending} onChange={(e) => setPending(e.target.checked)} /> Waiting only
        </label>
      </div>
      <ul className="space-y-2">
        {items.map((i) => (r.status === 'open' && mayManage
          ? <PersonRow key={i.id} item={i} hr onDone={refresh} />
          : <PersonRow key={i.id} item={{ ...i, changes: [] }} hr onDone={refresh} />))}
      </ul>
      {!items.length && <div className="card"><EmptyState icon={UserX} title="Nobody matches" text="Try another name, or show everyone." testid="ar-detail-empty" compact /></div>}
    </div>
  )
}

function EvidencePack() {
  const today = new Date().toISOString().slice(0, 10)
  const ago = new Date(Date.now() - 90 * 86400000).toISOString().slice(0, 10)
  const [start, setStart] = useState(ago)
  const [end, setEnd] = useState(today)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    const m = !start || !end ? 'Pick both days' : end < start ? 'The end is on or after the start' : ''
    setErr(m)
    if (m) { focusFirstError(); return }
    setBusy(true); await saveBlob('/api/evidence-pack', 'evidence-pack.zip', { start, end }); setBusy(false)
  }
  return (
    <section aria-labelledby="ar-evidence" className="card p-4 space-y-2" data-testid="ar-evidence">
      <h2 id="ar-evidence" className="section-title flex items-center gap-2"><FileArchive size={16} aria-hidden="true" /> Evidence Pack for the Auditor</h2>
      <p className="text-sm text-slate-600">One ZIP: people and roles, two-step sign-in, HR accounts and last sign-in, the access reviews,
        the audit log and security events of the period, sign-ins, backups and restore checks, encryption status, the password and session
        policy, retention runs, API keys, SSO set-up and the breach log. No passwords, keys or secrets. The download is recorded in the audit log.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs font-medium text-slate-700">From<input type="date" className="input mt-1" value={start} max={end} onChange={(e) => { setStart(e.target.value); setErr('') }} {...invalidProps('ar-ev', err)} /></label>
        <label className="text-xs font-medium text-slate-700">To<input type="date" className="input mt-1" value={end} min={start} max={today} onChange={(e) => { setEnd(e.target.value); setErr('') }} /></label>
        <button type="button" className="btn-primary text-sm" disabled={busy} onClick={go} data-testid="ar-evidence-download">
          <Download size={14} aria-hidden="true" /> {busy ? 'Preparing…' : 'Download the Evidence Pack'}
        </button>
      </div>
      <FieldError id="ar-ev-error" text={err} />
      <p className="text-xs text-slate-500">The policies, the risk register and the Statement of Applicability are in docs/compliance in the HRMS folder.</p>
    </section>
  )
}

function HrConsole() {
  const qc = useQueryClient()
  const [open, setOpen] = useState(null)
  const [name, setName] = useState('')
  const [due, setDue] = useState('')
  const [dueErr, setDueErr] = useState('')
  const scope = useQuery({ queryKey: ['org-scope'], queryFn: () => api.get('/api/org/scope').then((r) => r.data) })
  const group = scope.data?.group_hr === true
  const q = useQuery({ queryKey: ['access-reviews'], queryFn: () => api.get('/api/access-reviews').then((r) => r.data), retry: false, enabled: group })
  const start = useMutation({
    mutationFn: () => api.post('/api/access-reviews', { name: name || null, due_on: due || null }).then((r) => r.data),
    onSuccess: (r) => { toast.success('Review started: managers and HR are told'); setOpen(r.id); refreshAll(qc) },
    onError: (e) => toast.error(errorText(e, 'Could not start the review')),
  })
  if (scope.isLoading) return <LoadingSpinner />
  if (scope.error) return <LoadError error={scope.error} onRetry={scope.refetch} />
  if (scope.data && !group) return <p className="text-sm text-slate-500">Access reviews and the evidence pack are for Group HR.</p>
  if (q.isLoading) return <LoadingSpinner />
  if (q.error?.response?.status === 403) return <p className="text-sm text-slate-500">Access reviews and the evidence pack are for Group HR.</p>
  if (q.error) return <LoadError error={q.error} fallback="Could not load the access reviews" onRetry={q.refetch} />
  if (!q.data) return <LoadingSpinner />
  const { reviews, may_manage: mayManage } = q.data
  const anyOpen = reviews.some((r) => r.status === 'open')
  const begin = (e) => {
    e.preventDefault()
    const m = due ? checkField(due, { minDate: todayISO(), minDateText: 'A due day from today to 90 days ahead', maxDate: isoDaysFromToday(90), maxDateText: 'A due day from today to 90 days ahead' }) : ''
    setDueErr(m || '')
    if (m) { focusFirstError(); return }
    start.mutate()
  }
  const shown = open ?? reviews[0]?.id
  return (
    <div className="space-y-5">
      <section aria-labelledby="ar-hr" className="space-y-3">
        <h2 id="ar-hr" className="section-title">Access Reviews (HR)</h2>
        <p className="text-sm text-slate-600">Every quarter: each manager confirms or removes their direct reports' access; HR confirms HR accounts
          and people without a manager. A removal changes the person's account at once (the same as editing them) and is audit-logged.
          The signed-off result is kept with its SHA-256.</p>
        {mayManage && !anyOpen && (
          <form className="card p-4 flex flex-wrap items-end gap-3" noValidate onSubmit={begin} data-testid="ar-start">
            <label className="text-xs font-medium text-slate-700">Name<input className="input mt-1" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} placeholder="Access review 2026 Q4" /></label>
            <div>
              <label className="text-xs font-medium text-slate-700">Due on<input type="date" className="input mt-1" value={due} min={todayISO()} max={isoDaysFromToday(90)}
                onChange={(e) => { setDue(e.target.value); setDueErr('') }} {...invalidProps('ar-due', dueErr)} /></label>
              <FieldError id="ar-due-error" text={dueErr} />
            </div>
            <button type="submit" className="btn-primary text-sm" disabled={start.isPending} data-testid="ar-start-btn">{start.isPending ? 'Starting…' : 'Start a Review'}</button>
          </form>
        )}
        {reviews.length > 0 && (
          <div className="flex flex-wrap gap-2" role="tablist" aria-label="Reviews">
            {reviews.map((r) => (
              <button key={r.id} type="button" role="tab" aria-selected={r.id === shown}
                className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium cursor-pointer ${r.id === shown ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-700'}`}
                onClick={() => setOpen(r.id)}>
                {r.name} · {r.status}{r.status === 'open' ? ` · ${r.counts.decided}/${r.counts.total}` : ''}
              </button>
            ))}
          </div>
        )}
        {shown ? <ReviewDetail id={shown} mayManage={mayManage} onChanged={() => qc.invalidateQueries({ queryKey: ['access-reviews'] })} />
          : <div className="card"><EmptyState icon={ShieldCheck} title="No access review yet" text={mayManage ? 'Start one above: managers and HR are told.' : undefined} testid="ar-hr-none" compact /></div>}
      </section>
      <EvidencePack />
    </div>
  )
}

export default function AccessReview() {
  const { t } = useI18n()
  const { user } = useAuth()
  return (
    <div className="space-y-5">
      <header>
        <h1 className="page-title">{t('access.title')}</h1>
        <p className="page-subtitle">{t('access.subtitle')}</p>
      </header>
      <MyTeam />
      {user?.role === 'admin' && <HrConsole />}
    </div>
  )
}
