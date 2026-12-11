import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, Download, Loader2, Check, X, Undo2, Info, UserCog, Clock } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { fmtDay, fmtWhen } from '../components/journeyCommon'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import { useConsentStatus } from '../components/ConsentGate'

/* Phase 17 C: my privacy (everyone, phone first). The notice I agreed to and when; withdraw an optional
 * choice (WhatsApp, the directory phone) or attendance by face and location (HR then offers a PIN or kiosk);
 * download everything held about me (a ZIP, a few times a day). Corrections go through My profile. */

function PurposeRow({ p, record, version, onChanged }) {
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState(false)
  const [error, setError] = useState('')
  const withdrawn = record?.withdrawn?.[p.key]
  const agreed = p.required ? !withdrawn : (record?.purposes || []).includes(p.key)
  const sameVersion = record?.version === version
  const done = () => { qc.invalidateQueries({ queryKey: ['privacy-me'] }); qc.invalidateQueries({ queryKey: ['profile-me'] }); onChanged?.() }
  const withdraw = useMutation({
    mutationFn: () => api.post('/api/privacy/me/withdraw', { purpose: p.key }).then((r) => r.data),
    onSuccess: () => { toast.success(p.key === 'attendance' ? 'Withdrawn. HR will offer you another way to punch.' : 'Withdrawn'); setConfirm(false); done() },
    onError: (e) => { const r = splitErrors(e, [], 'Could not withdraw it'); setError(r.toast); toast.error(r.toast) },
  })
  const agree = useMutation({
    mutationFn: () => api.post('/api/privacy/me/accept', {
      version, purposes: [...new Set([...(record?.purposes || []), ...(p.required ? [] : [p.key])])],
    }).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); done() },
    onError: (e) => { const r = splitErrors(e, [], 'Could not save it'); setError(r.toast); toast.error(r.toast) },
  })
  const canWithdraw = agreed && p.withdrawable !== false && sameVersion
  return (
    <li className="p-4 space-y-2" data-testid={`pv-purpose-${p.key}`}>
      <div className="flex flex-wrap items-start gap-2">
        <span className="min-w-0 flex-1 text-sm text-slate-900 break-words" dir="auto">{p.label}</span>
        {agreed ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700" data-testid={`pv-state-${p.key}`}>
            <Check size={12} aria-hidden="true" /> {p.required ? 'In use' : 'Agreed'}
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600" data-testid={`pv-state-${p.key}`}>
            <X size={12} aria-hidden="true" /> {withdrawn ? `Withdrawn ${fmtDay(withdrawn)}` : 'Not chosen'}
          </span>
        )}
      </div>
      <p className="text-xs text-slate-500">
        {p.required ? (p.withdrawable === false ? 'Needed while you work here (the law requires it).' : 'Needed for your work; you may withdraw it, and HR will offer another way.') : 'Optional: your choice.'}
      </p>
      {canWithdraw && !confirm && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" onClick={() => setConfirm(true)} data-testid={`pv-withdraw-${p.key}`}>
          <Undo2 size={14} aria-hidden="true" /> Withdraw
        </button>
      )}
      {confirm && (
        <div className="rounded-lg bg-amber-50 p-3 space-y-2" role="group" aria-label={`Withdraw: ${p.label}`}>
          <p className="text-sm text-amber-900">
            {p.key === 'attendance' ? 'HR will be told to offer you a PIN or kiosk punch instead of face and location.' : 'This stops from today. You can agree again later.'}
          </p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => withdraw.mutate()} disabled={withdraw.isPending}
              data-testid={`pv-withdraw-yes-${p.key}`}>
              {withdraw.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Undo2 size={14} aria-hidden="true" />} Yes, Withdraw
            </button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setConfirm(false)}>
              <X size={14} aria-hidden="true" /> Keep It
            </button>
          </div>
        </div>
      )}
      {!agreed && sameVersion && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => agree.mutate()} disabled={agree.isPending} data-testid={`pv-agree-${p.key}`}>
          {agree.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Check size={14} aria-hidden="true" />} Agree to This
        </button>
      )}
      <FormError text={error} testid={`pv-error-${p.key}`} />
    </li>
  )
}

function DownloadMyData({ left, nextAt }) {
  const qc = useQueryClient()
  const [error, setError] = useState('')
  const dl = useMutation({
    // no automatic retry: each request counts against the 3 in 24 hours
    mutationFn: () => api.get('/api/privacy/me/export', { responseType: 'blob', __noRetry: true }),
    onSettled: () => qc.invalidateQueries({ queryKey: ['privacy-me'] }),
    onSuccess: (r) => {
      const cd = r.headers?.['content-disposition'] || ''
      const name = (cd.match(/filename="([^"]+)"/) || [])[1] || 'my-data.zip'
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = url
      a.download = name
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
      toast.success('Your data is downloading')
      setError('')
    },
    onError: async (e) => { const t = await blobError(e, 'Could not prepare your data'); setError(t); toast.error(t) },
  })
  return (
    <section className="card p-4 space-y-2" aria-labelledby="pv-dl-title" data-testid="pv-download">
      <h2 id="pv-dl-title" className="font-semibold text-slate-900 flex items-center gap-1.5"><Download size={16} aria-hidden="true" /> Download My Data</h2>
      <p className="text-sm text-slate-600">A ZIP of everything held about you: your record, attendance, leave, payslips, requests and your documents.</p>
      <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => dl.mutate()} disabled={dl.isPending || left === 0}
        data-testid="pv-download-btn">
        {dl.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />}
        {dl.isPending ? 'Preparing…' : 'Download (ZIP)'}
      </button>
      <p className="text-xs text-slate-500" data-testid="pv-left">
        <Clock size={12} className="inline me-1" aria-hidden="true" />
        {left === 0
          ? (nextAt ? `You have used your 3 downloads for 24 hours. The next one opens on ${fmtWhen(nextAt)}.` : 'You have used your 3 downloads for 24 hours.')
          : `${left ?? 3} of 3 left in 24 hours`}
      </p>
      <FormError text={error} testid="pv-download-error" />
    </section>
  )
}

export default function Privacy() {
  const q = useConsentStatus()
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your privacy settings" testId="pv-load-error" />
  const d = q.data
  const n = d.notice
  const rec = d.record
  return (
    <div className="space-y-4 max-w-3xl" data-testid="privacy-page">
      <h1 className="page-title flex items-center gap-2"><ShieldCheck size={22} className="text-brand-600" aria-hidden="true" /> Privacy</h1>
      <section className="card" aria-labelledby="pv-consent-title" data-testid="pv-consent">
        <div className="p-4 border-b border-slate-100">
          <h2 id="pv-consent-title" className="font-semibold text-slate-900">What You Agreed To</h2>
          {n ? (
            <p className="text-sm text-slate-600" data-testid="pv-consent-summary">
              {rec?.version === n.version
                ? `Version ${n.version}, agreed on ${fmtDay(rec.accepted_at)}.`
                : `Version ${n.version} is waiting for your answer.`}
            </p>
          ) : (
            <p className="text-sm text-slate-600" data-testid="pv-no-notice">
              <Info size={14} className="inline me-1 text-brand-600" aria-hidden="true" />
              No privacy notice is in force yet.{rec ? ` You agreed to version ${rec.version} on ${fmtDay(rec.accepted_at)}.` : ''}
            </p>
          )}
        </div>
        {n && (
          <>
            <details className="px-4 py-3 border-b border-slate-100">
              <summary className="cursor-pointer text-sm font-medium text-slate-800 min-h-11 sm:min-h-0 flex items-center">Read the notice: {n.title}</summary>
              <p className="mt-2 text-sm text-slate-700 whitespace-pre-line break-words" dir="auto">{n.body}</p>
            </details>
            <ul className="divide-y divide-slate-100">
              {n.purposes.map((p) => <PurposeRow key={p.key} p={p} record={rec} version={n.version} />)}
            </ul>
          </>
        )}
      </section>
      <DownloadMyData left={d.exports_left_today} nextAt={d.next_export_at} />
      <p className="text-sm text-slate-600 flex flex-wrap items-center gap-2">
        Something wrong in your details?
        <Link to="/my-profile" className="btn-secondary min-h-11 sm:min-h-0"><UserCog size={15} aria-hidden="true" /> Ask to Change It in My Profile</Link>
      </p>
    </div>
  )
}
