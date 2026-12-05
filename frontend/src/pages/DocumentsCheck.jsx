import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { FileCheck2, CheckCircle2, XCircle, Loader2, CalendarClock, ExternalLink, ShieldAlert } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { fmtDay } from '../components/journeyCommon'
import {
  useVerify, RejectForm, ExpiryBadge, DocFacts, FileButton, sourceText,
} from '../components/vaultCommon'

/* Phase 14 D: HR checks the documents people added (or replaced): look at the photo or PDF, then Verify,
 * or Reject with a reason the person sees. A second tab lists what has expired or expires soon. */

function QueueRow({ d }) {
  const verify = useVerify()
  const [rejecting, setRejecting] = useState(false)
  const e = d.employee || {}
  return (
    <li className="card p-4 space-y-3" data-testid={`dc-row-${d.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 break-words">{d.label}</p>
          <p className="text-sm text-slate-700 break-words">
            <Link to={`/employees/${e.id || d.employee_id}`} className="text-brand-700 hover:underline" data-testid={`dc-person-${d.id}`}>
              {e.name || `Employee ${d.employee_id}`}
            </Link>
            {e.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-500" dir="ltr">#{e.employee_code}</span>}
            {e.department && <span className="text-slate-500"> · {e.department}</span>}
          </p>
          <p className="text-xs text-slate-500">{[sourceText(d.source), d.created_at ? `added ${fmtDay(d.created_at)}` : ''].filter(Boolean).join(' · ')}</p>
        </div>
        <ExpiryBadge doc={d} />
      </div>
      <DocFacts doc={d} />
      {d.notes && <p className="text-xs text-slate-600 break-words">Note: {d.notes}</p>}
      {d.file ? (
        <div className="flex flex-col sm:flex-row gap-2">
          <FileButton url={d.file.url} name={d.file.name} title={`${d.label}: ${e.name || ''}`} label="Look at the file" testid={`dc-view-${d.id}`} />
        </div>
      ) : <p className="text-xs text-amber-800 flex items-center gap-1.5"><ShieldAlert size={13} aria-hidden="true" /> No file attached</p>}
      {rejecting ? (
        <RejectForm doc={d} reasonId={`dc-reason-${d.id}`} yesTestid={`dc-reject-yes-${d.id}`} onCancel={() => setRejecting(false)} onDone={() => setRejecting(false)} />
      ) : (
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 justify-center" onClick={() => setRejecting(true)}
            disabled={verify.isPending} data-testid={`dc-reject-${d.id}`} aria-label={`Reject ${d.label} of ${e.name || ''}`}>
            <XCircle size={15} aria-hidden="true" /> Reject
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => verify.mutate(d.id)}
            disabled={verify.isPending} data-testid={`dc-verify-${d.id}`} aria-label={`Verify ${d.label} of ${e.name || ''}`}>
            {verify.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} Verify
          </button>
        </div>
      )}
    </li>
  )
}

function Queue() {
  const q = useQuery({ queryKey: ['vault-queue'], queryFn: () => api.get('/api/vault/queue').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the documents to check" testId="dc-load-error" />
  const rows = q.data || []
  if (!rows.length) {
    return (
      <div className="card p-8 text-center" data-testid="dc-empty">
        <CheckCircle2 size={28} className="mx-auto text-emerald-500" aria-hidden="true" />
        <p className="mt-2 font-medium text-slate-900">Nothing to check</p>
        <p className="text-sm text-slate-500">When someone adds or renews a document, it shows here.</p>
      </div>
    )
  }
  return (
    <div className="space-y-2">
      <p className="text-sm text-slate-600" data-testid="dc-count">{rows.length === 1 ? '1 document waits' : `${rows.length} documents wait`} for a check.</p>
      <ul className="space-y-3" data-testid="dc-list">{rows.map((d) => <QueueRow key={d.id} d={d} />)}</ul>
    </div>
  )
}

const withState = (d) => ({
  ...d, expiry_state: d.days_left == null ? null : d.days_left < 0 ? 'expired' : d.days_left <= 60 ? 'soon' : 'ok',
})

function Expiring() {
  const [days, setDays] = useState(90)
  const q = useQuery({ queryKey: ['expiring', days], queryFn: () => api.get('/api/org/expiring', { params: { days } }).then((r) => r.data) })
  const rows = (q.data || []).map(withState)
  return (
    <div className="space-y-3" data-testid="dc-expiring">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor="dc-days" className="text-slate-600">Expired, or expiring within</label>
        <select id="dc-days" className="input w-32 min-h-11 sm:min-h-0" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[30, 60, 90, 180, 365].map((d) => <option key={d} value={d}>{d} days</option>)}
        </select>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the list" testId="dc-expiring-error" />
      ) : !rows.length ? (
        <div className="card p-8 text-center" data-testid="dc-expiring-empty">
          <CalendarClock size={28} className="mx-auto text-slate-300" aria-hidden="true" />
          <p className="mt-2 font-medium text-slate-900">Nothing expiring</p>
          <p className="text-sm text-slate-500">No document of an active employee expires within {days} days.</p>
        </div>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="dc-expiring-list">
          {rows.map((d) => (
            <li key={d.id} className="px-4 py-3 flex flex-col sm:flex-row sm:items-center gap-2" data-testid={`dc-exp-${d.id}`}>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-900 break-words">
                  <Link to={`/employees/${d.employee_id}`} className="text-brand-700 hover:underline">{d.employee_name}</Link>
                </p>
                <p className="text-xs text-slate-600 break-words">
                  {d.label}
                  {d.work_authorisation && <span className="font-semibold text-red-700"> · needed to work</span>}
                  {d.number && <span className="font-mono" dir="ltr"> · {d.number}</span>}
                  {d.expiry_date && <> · {fmtDay(d.expiry_date)}</>}
                </p>
              </div>
              <ExpiryBadge doc={d} testid={`dc-exp-badge-${d.id}`} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function DocumentsCheck() {
  const [params, setParams] = useSearchParams()
  const tabs = [['queue', 'To check', FileCheck2], ['expiring', 'Expiring', CalendarClock]]
  const tab = params.get('tab') === 'expiring' ? 'expiring' : 'queue'
  return (
    <div className="space-y-4 max-w-4xl" data-testid="docscheck-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><FileCheck2 size={22} className="text-brand-600" aria-hidden="true" /> Check documents</h1>
          <p className="text-sm text-slate-500 mt-0.5">Look at each file. Verify it when it matches, or reject it with a reason the person sees.</p>
        </div>
        <Link to="/employees" className="inline-flex items-center gap-1.5 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0">
          <ExternalLink size={14} aria-hidden="true" /> Add a document for someone: open their profile
        </Link>
      </div>
      <div className="flex border-b border-slate-200 overflow-x-auto overflow-y-hidden" role="tablist" aria-label="Check documents">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`dc-tab-${key}`}
            onClick={() => setParams(key === 'queue' ? {} : { tab: key }, { replace: true })}
            className={`flex items-center gap-1.5 px-2.5 sm:px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} aria-hidden="true" /> {label}
          </button>
        ))}
      </div>
      {tab === 'queue' ? <Queue /> : <Expiring />}
    </div>
  )
}
