import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, ShieldOff, LogOut, RotateCcw, Unlock, Loader2, Lock } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadError from './LoadError'
import { splitErrors } from './expenseCommon'
import { SignInRow } from './securityCommon'

/* Phase 17 A: one person's sign-in security on the employee page (HR only). Sign them
 * out everywhere (every session and remembered device), reset their two-step sign-in
 * (a lost phone), unlock after too many wrong tries, and their last sign-ins. Each
 * action asks once more on the card (no browser dialog) and is audited. Not on yourself. */

function Confirmable({ icon, label, confirmText, onConfirm, busy, disabled, testid, danger = false }) {
  const [asking, setAsking] = useState(false)
  if (!asking) {
    return (
      <button type="button" disabled={disabled || busy} onClick={() => setAsking(true)} data-testid={testid}
        className={`btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs ${danger ? 'text-red-700' : ''}`}>
        {icon} {label}
      </button>
    )
  }
  return (
    <div className="flex w-full flex-wrap items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900" role="alert">
      <span className="min-w-0 flex-1">{confirmText}</span>
      <button type="button" disabled={busy} data-testid={`${testid}-yes`}
        onClick={() => { onConfirm(); setAsking(false) }}
        className="btn min-h-11 sm:min-h-0 bg-red-600 px-3 py-1.5 text-xs text-white hover:bg-red-700">
        {busy && <Loader2 size={13} className="animate-spin" aria-hidden="true" />} Yes, {label}
      </button>
      <button type="button" onClick={() => setAsking(false)} className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs">Cancel</button>
    </div>
  )
}

export default function EmployeeSecurityCard({ employeeId }) {
  const qc = useQueryClient()
  const key = ['security-employee', String(employeeId)]
  const q = useQuery({ queryKey: key, queryFn: () => api.get(`/api/security/employees/${employeeId}`).then((r) => r.data), enabled: !!employeeId })
  const [showAll, setShowAll] = useState(false)
  const act = useMutation({
    mutationFn: ({ path }) => api.post(`/api/security/employees/${employeeId}/${path}`).then((r) => r.data),
    onSuccess: (_d, { done }) => { toast.success(done); qc.invalidateQueries({ queryKey: key }) },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change their sign-in security').toast),
  })

  if (q.isLoading) return <div className="card p-4 text-sm text-slate-500" data-testid="emp-security">Loading sign-in security…</div>
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact testId="emp-security-error" />
  const d = q.data
  const signIns = showAll ? d.sign_ins : d.sign_ins.slice(0, 5)

  return (
    <section className="card p-4 sm:p-5" aria-labelledby="emp-security-title" data-testid="emp-security">
      <h2 id="emp-security-title" className="flex items-center gap-2 text-base font-semibold text-slate-900">
        <ShieldCheck size={18} className="text-brand-600" aria-hidden="true" /> Sign-in Security
      </h2>
      <dl className="mt-3 grid grid-cols-1 gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
        <div className="flex flex-wrap items-center gap-2">
          <dt className="text-slate-500">Two-step sign-in:</dt>
          <dd className="inline-flex items-center gap-1 font-medium text-slate-900" data-testid="emp-security-mfa">
            {d.mfa.enabled ? <ShieldCheck size={14} className="text-emerald-600" aria-hidden="true" /> : <ShieldOff size={14} className="text-slate-400" aria-hidden="true" />}
            {d.mfa.enabled ? 'On' : d.mfa.required ? 'Off (required)' : 'Off'}
          </dd>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <dt className="text-slate-500">Signed in on:</dt>
          <dd className="font-medium text-slate-900" data-testid="emp-security-sessions">
            {d.sessions} device{d.sessions === 1 ? '' : 's'}{d.devices ? ` (${d.devices} remembered)` : ''}
          </dd>
        </div>
        {d.locked_minutes && (
          <div className="flex items-center gap-2 sm:col-span-2 text-red-700" data-testid="emp-security-locked">
            <Lock size={14} aria-hidden="true" /> Locked for {d.locked_minutes} more minute{d.locked_minutes === 1 ? '' : 's'} after too many wrong tries
          </div>
        )}
      </dl>

      {d.self ? (
        <p className="mt-3 text-xs text-slate-500">This is you: use your own Sign-in security page. Another HR person can reset or sign you out.</p>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          <Confirmable testid="emp-security-signout" icon={<LogOut size={14} className="rtl:rotate-180" aria-hidden="true" />} label="Sign Out Everywhere"
            confirmText={`${d.name} is signed out on every device and remembered devices are forgotten.`} danger
            busy={act.isPending} onConfirm={() => act.mutate({ path: 'sign-out-everywhere', done: `${d.name} is signed out everywhere` })} />
          {d.mfa.enabled && (
            <Confirmable testid="emp-security-resetmfa" icon={<RotateCcw size={14} aria-hidden="true" />} label="Reset Two-step Sign-in"
              confirmText={d.mfa.required ? 'They set it up again at their next sign-in.' : 'It is turned off; they can set it up again.'} danger
              busy={act.isPending} onConfirm={() => act.mutate({ path: 'reset-mfa', done: 'Two-step sign-in was reset' })} />
          )}
          {d.locked_minutes && (
            <button type="button" disabled={act.isPending} data-testid="emp-security-unlock"
              onClick={() => act.mutate({ path: 'unlock', done: `${d.name} can sign in again` })}
              className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs">
              <Unlock size={14} aria-hidden="true" /> Unlock
            </button>
          )}
        </div>
      )}

      <h3 className="mt-4 text-sm font-semibold text-slate-900">Last Sign-ins</h3>
      {!d.sign_ins.length ? <p className="mt-1 text-sm text-slate-500">No sign-ins yet.</p> : (
        <>
          <ul className="divide-y divide-slate-100" data-testid="emp-security-signins">{signIns.map((r) => <SignInRow key={r.id} r={r} />)}</ul>
          {d.sign_ins.length > 5 && (
            <button type="button" onClick={() => setShowAll((v) => !v)} className="mt-1 min-h-11 text-sm font-medium text-brand-600 hover:text-brand-700">
              {showAll ? 'Show Fewer' : `Show All ${d.sign_ins.length}`}
            </button>
          )}
        </>
      )}
    </section>
  )
}
