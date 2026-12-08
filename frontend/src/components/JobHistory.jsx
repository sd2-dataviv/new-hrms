import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { History, Plus, UserPlus } from 'lucide-react'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import EmptyState from './EmptyState'
import { fmtDay } from './journeyCommon'
import { KindChip, ChangeStatus, ChangeLines, Warnings, fmtPay, fmtCompa } from './jobCommon'

/* Phase 15 D: the job and pay history card for the employee page: <JobHistory employeeId={id} />.
 * The hire and every change, newest first; the pay grade and compa-ratio now. HR and managers
 * get "Propose a change". */

export default function JobHistory({ employeeId }) {
  const { user } = useAuth()
  const q = useQuery({
    queryKey: ['job-timeline', employeeId],
    queryFn: () => api.get(`/api/job-changes/employee/${employeeId}`).then((r) => r.data),
    enabled: !!employeeId,
  })
  const canPropose = (user?.role === 'admin' || user?.role === 'manager') && (user?.employee_id ?? user?.id) !== employeeId
  return (
    <section className="card p-4 space-y-3" aria-labelledby="jh-title" data-testid="job-history">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="jh-title" className="font-semibold text-slate-900 flex items-center gap-2 me-auto">
          <History size={17} className="text-brand-600" aria-hidden="true" /> Job and Pay History
        </h2>
        {canPropose && (
          <Link to={`/job-changes?employee=${employeeId}`} className="btn-secondary min-h-11 sm:min-h-0" data-testid="jh-propose">
            <Plus size={15} aria-hidden="true" /> Propose a Change
          </Link>
        )}
      </div>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the history" testId="jh-error" />
      ) : (
        <>
          {q.data.grade && (
            <p className="text-sm text-slate-700 [overflow-wrap:anywhere]" data-testid="jh-grade">
              Grade <span className="font-semibold">{q.data.grade.name}</span> ({fmtPay(q.data.grade.min_pay, q.data.grade.currency)} – {fmtPay(q.data.grade.max_pay, q.data.grade.currency)} a month)
              · compa-ratio <span className="font-semibold">{fmtCompa(q.data.compa_ratio)}</span>
            </p>
          )}
          <Warnings items={q.data.band_warning ? [q.data.band_warning] : []} testid="jh-band" />
          {!q.data.events.length ? (
            <EmptyState compact icon={History} title="No Changes Yet" text="Promotions, transfers and pay changes show here." testid="jh-empty" />
          ) : (
            <ol className="relative border-s border-slate-200 ms-2 space-y-4" data-testid="jh-events">
              {q.data.events.map((ev) => (
                <li key={ev.id} className="ms-4" data-testid={`jh-event-${ev.id}`}>
                  <span className="absolute -start-1.5 mt-1.5 h-3 w-3 rounded-full border-2 border-white bg-brand-500" aria-hidden="true" />
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900">{fmtDay(ev.effective_date)}</span>
                    <KindChip kind={ev.kind} label={ev.kind_label} />
                    {ev.type === 'change' && ev.status !== 'applied' && <ChangeStatus status={ev.status} />}
                  </div>
                  {ev.type === 'hire' ? (
                    <p className="text-sm text-slate-600 flex items-center gap-1.5 mt-1"><UserPlus size={14} aria-hidden="true" /> Joined the company</p>
                  ) : (
                    <div className="mt-1.5 space-y-1.5">
                      <ChangeLines changes={ev.changes} />
                      {ev.arrears_total > 0 && (
                        <p className="text-xs text-slate-600">Salary arrears {fmtPay(ev.arrears_total, ev.currency)}{ev.arrears_paid ? ` · paid in ${ev.arrears_paid}` : ' · with the next payroll'}</p>
                      )}
                      {ev.reason && ev.source !== 'edit' && <p className="text-xs text-slate-500 break-words">{ev.reason}</p>}
                    </div>
                  )}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  )
}
