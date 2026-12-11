import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { UserCheck, CheckCircle2, XCircle, Loader2, ArrowRight, ShieldAlert, Lock } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay } from '../components/journeyCommon'
import { splitErrors } from '../components/expenseCommon'
import { FileButton } from '../components/vaultCommon'
import { valueText, RequestStatus, useProfileRefresh } from '../components/profileCommon'
import { useAuth } from '../context/AuthContext'
import EmptyState from '../components/EmptyState'
import { checkField, focusFirstError, confirmDiscard } from '../services/validate'

/* Phase 14 F: HR approves the changes people asked for (name, phone, address, emergency contact, bank).
 * Before → after side by side, the proof one tap away. Approving applies it at once; rejecting needs a
 * reason the person sees. */

function Reject({ r, onDone }) {
  const refresh = useProfileRefresh()
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const id = `pc-reason-${r.id}`
  const save = useMutation({
    mutationFn: () => api.post(`/api/profile/requests/${r.id}/reject`, { reason: reason.trim() }).then((x) => x.data),
    onSuccess: () => { toast.success('Rejected. They see your reason.'); refresh(); onDone() },
    onError: (e) => {
      const x = splitErrors(e, ['reason'], 'Could not reject it')
      setErr(x.fields.reason || x.text)
      if (!x.fields.reason) toast.error(x.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const msg = checkField(reason, { required: true, min: 3, max: 300, requiredText: 'Say why, so they can ask again correctly' })
    if (msg) { setErr(msg); focusFirstError(); return }
    save.mutate()
  }
  return (
    <form onSubmit={submit} noValidate className="space-y-2" data-testid={`pc-reject-form-${r.id}`}>
      <label htmlFor={id} className="label label-req">Why not? They see this</label>
      <input id={id} className="input min-h-11 sm:min-h-0" value={reason} maxLength={300} disabled={save.isPending} autoFocus
        onChange={(e) => { setReason(e.target.value); setErr('') }} placeholder={HINT[r.group] || 'e.g. The proof does not match'} {...errProps(id, err)} />
      <FieldError id={`${id}-error`} text={err} />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => confirmDiscard(!!reason.trim()) && onDone()} disabled={save.isPending}>Back</button>
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={save.isPending}
          data-testid={`pc-reject-yes-${r.id}`}>
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Rejecting…' : 'Reject'}
        </button>
      </div>
    </form>
  )
}

const HINT = { bank: 'e.g. The cheque photo is blurred', name: 'e.g. The name does not match the ID proof',
  address: 'e.g. The PIN code does not match the city', phone: 'e.g. This number is not reachable' }

function Row({ r, decided }) {
  const refresh = useProfileRefresh()
  const [rejecting, setRejecting] = useState(false)
  const { user } = useAuth()
  const e = r.employee || {}
  const own = user?.id != null && e.id === user.id
  const approve = useMutation({
    mutationFn: () => api.post(`/api/profile/requests/${r.id}/approve`).then((x) => x.data),
    onSuccess: () => { toast.success(`${r.label} changed for ${e.name || 'them'}`); refresh() },
    onError: (err) => toast.error(splitErrors(err, [], 'Could not approve it').toast),
  })
  return (
    <li className="card p-4 space-y-3" data-testid={`pc-row-${r.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 flex items-center gap-1.5">{r.label}{r.group === 'bank' && <Lock size={13} aria-label="private" />}</p>
          <p className="text-sm text-slate-700 break-words">
            <Link to={`/employees/${e.id}`} className="text-brand-700 hover:underline [overflow-wrap:anywhere]">{e.name}</Link>
            {e.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-500" dir="ltr">#{e.employee_code}</span>}
            {e.department && <span className="text-slate-500"> · {e.department}</span>}
          </p>
          <p className="text-xs text-slate-500">asked {fmtDay(r.created_at)}{decided && r.decided_at ? ` · decided ${fmtDay(r.decided_at)}` : ''}</p>
        </div>
        {decided && <RequestStatus status={r.status} />}
      </div>
      <div className="grid gap-2 sm:grid-cols-[1fr_auto_1fr] sm:items-center text-sm">
        <div className="rounded-lg bg-slate-50 p-2.5 min-w-0">
          <p className="text-[11px] font-semibold uppercase text-slate-500">Now</p>
          <p className="text-slate-700 break-words" dir="auto" data-testid={`pc-old-${r.id}`}>{valueText(r.group, r.old_values) || '—'}</p>
        </div>
        <ArrowRight size={16} className="hidden sm:block text-slate-400 rtl:rotate-180" aria-hidden="true" />
        <div className="rounded-lg bg-emerald-50 p-2.5 min-w-0">
          <p className="text-[11px] font-semibold uppercase text-emerald-700">New</p>
          <p className="text-slate-900 font-medium break-words" dir="auto" data-testid={`pc-new-${r.id}`}>{valueText(r.group, r.new_values)}</p>
        </div>
      </div>
      {r.note && <p className="text-xs text-slate-600 break-words">Their note: {r.note}</p>}
      {r.reject_reason && <p className="text-xs text-red-700 break-words">Reason: {r.reject_reason}</p>}
      {r.proof ? (
        <FileButton url={r.proof.url} name={r.proof.name} title={`${r.label}: ${e.name || ''}`} label="Look at the Proof" testid={`pc-proof-${r.id}`} />
      ) : ['name', 'bank'].includes(r.group) ? (
        <p className="text-xs text-amber-800 flex items-center gap-1.5"><ShieldAlert size={13} aria-hidden="true" /> No proof attached</p>
      ) : null}
      {!decided && own && (
        <p className="text-xs text-slate-500" data-testid={`pc-own-${r.id}`}>Your own change: another HR person approves it.</p>
      )}
      {!decided && !own && (rejecting ? <Reject r={r} onDone={() => setRejecting(false)} /> : (
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 justify-center" onClick={() => setRejecting(true)}
            disabled={approve.isPending} data-testid={`pc-reject-${r.id}`} aria-label={`Reject the ${r.label.toLowerCase()} change of ${e.name || ''}`}>
            <XCircle size={15} aria-hidden="true" /> Reject
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => approve.mutate()} disabled={approve.isPending}
            data-testid={`pc-approve-${r.id}`} aria-label={`Approve the ${r.label.toLowerCase()} change of ${e.name || ''}`}>
            {approve.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} Approve
          </button>
        </div>
      ))}
    </li>
  )
}


export default function ProfileChanges() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'decided' ? 'decided' : 'pending'
  const q = useQuery({
    queryKey: ['profile-requests', tab],
    queryFn: () => api.get('/api/profile/requests', { params: { status: tab === 'pending' ? 'pending' : 'all' } }).then((r) => r.data),
  })
  const rows = (q.data || []).filter((r) => (tab === 'pending' ? r.status === 'pending' : r.status !== 'pending'))
  return (
    <div className="space-y-4 max-w-4xl" data-testid="profilechanges-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><UserCheck size={22} className="text-brand-600" aria-hidden="true" /> Profile Changes</h1>
        <p className="text-sm text-slate-500 mt-0.5">Check the proof, then approve: the change applies at once. A new bank account is flagged on that month's payroll.</p>
      </div>
      <div className="flex border-b border-slate-200 overflow-x-auto whitespace-nowrap scroll-thin" role="tablist" aria-label="Profile changes">
        {[['pending', 'To Approve'], ['decided', 'Decided']].map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`pc-tab-${key}`}
            onClick={() => setParams(key === 'pending' ? {} : { tab: key }, { replace: true })}
            className={`shrink-0 px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            {label}
          </button>
        ))}
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the requests" testId="pc-load-error" />
      ) : !rows.length ? (
        <div className="card">
          <EmptyState icon={CheckCircle2} testid="pc-empty" title={tab === 'pending' ? 'Nothing to Approve' : 'No Decided Requests Yet'}
            text="People ask from My Profile → Ask to Change. Their requests show here." />
        </div>
      ) : (
        <ul className="space-y-3" data-testid="pc-list">{rows.map((r) => <Row key={r.id} r={r} decided={tab === 'decided'} />)}</ul>
      )}
    </div>
  )
}
