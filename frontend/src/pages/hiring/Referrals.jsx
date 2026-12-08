import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { UserPlus, XCircle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { fmtDay } from '../../components/journeyCommon'
import { Badge, ConfirmDialog, cap, money, useVacancyList } from '../../components/hiringCommon'

/* Roadmap 29 F: employees' referrals (HR). GET /api/recruit/channels/referrals?status&vacancy_id   POST /referrals/{id}/close */

const BASE = '/api/recruit/channels/referrals'
export const REF_STATUS = {
  submitted: ['Submitted', 'slate'], in_process: ['In process', 'blue'], joined: ['Joined: bonus waiting', 'blue'],
  bonus_due: ['Bonus in payroll', 'amber'], bonus_paid: ['Bonus paid', 'green'], closed: ['Closed', 'slate'],
}

export default function Referrals() {
  const qc = useQueryClient()
  const [status, setStatus] = useState('')
  const [vacancy, setVacancy] = useState('')
  const [closing, setClosing] = useState(null)
  const params = { ...(status ? { status } : {}), ...(vacancy ? { vacancy_id: Number(vacancy) } : {}) }
  const q = useQuery({ queryKey: ['hiring', 'referrals', params], queryFn: () => api.get(BASE, { params }).then((r) => r.data) })
  const vacancies = useVacancyList({})
  const close = useMutation({
    mutationFn: (r) => api.post(`${BASE}/${r.id}/close`, {}).then((x) => x.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring', 'referrals'] }); toast.success('Referral closed'); setClosing(null) },
    onError: (e) => { toast.error(errorText(e, 'Could not close the referral')); setClosing(null) },
  })
  const rows = q.data || []
  return (
    <div className="space-y-4" data-testid="referrals-page">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="ref-status">Status</label>
          <select id="ref-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="ref-status-filter">
            <option value="">All</option>
            {Object.entries(REF_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <div className="min-w-0 w-full sm:w-auto sm:min-w-[14rem]">
          <label className="label" htmlFor="ref-vacancy">Vacancy</label>
          <select id="ref-vacancy" className="input" value={vacancy} onChange={(e) => setVacancy(e.target.value)} data-testid="ref-vacancy-filter">
            <option value="">All vacancies</option>
            {(vacancies.data || []).map((v) => <option key={v.id} value={v.id}>{v.code} · {v.title}</option>)}
          </select>
        </div>
        <p className="text-xs text-slate-500 flex-1 min-w-[14rem]">The bonus is added to the referrer's payroll once the joiner has stayed the waiting days (Hiring → Settings). Closing a referral takes back a bonus not yet paid.</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : rows.length === 0 ? (
        <div className="card">{status || vacancy
          ? <EmptyState icon={UserPlus} testid="ref-empty" title="No Referrals Match" text="Try another status or vacancy." />
          : <EmptyState icon={UserPlus} testid="ref-empty" title="No Referrals Yet" text="Employees refer people from Jobs & Referrals; their referrals show here." />}</div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[860px] text-sm" data-testid="ref-table">
            <thead className="table-head"><tr>
              {['Person', 'Job', 'Referred by', 'Where They Are', 'Status', 'Bonus', ''].map((h, i) => <th key={i} scope="col" className="px-4 py-3 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => {
                const [label, tone] = REF_STATUS[r.status] || [cap(r.status), 'slate']
                return (
                  <tr key={r.id} data-testid="ref-row" className="align-top">
                    <td className="px-4 py-3 max-w-[16rem] [overflow-wrap:anywhere]">
                      {r.applicant_id ? <Link className="font-medium text-slate-900 hover:text-brand-700" to={`/hiring/applicants/${r.applicant_id}${r.application_id ? `?application=${r.application_id}` : ''}`}>{r.name || '—'}</Link> : r.name}
                      <span className="block text-xs text-slate-500">{fmtDay(r.created_at)}</span>
                      {r.note && <span className="block text-xs text-slate-600 break-words max-w-xs">“{r.note}”</span>}
                    </td>
                    <td className="px-4 py-3 max-w-[14rem] [overflow-wrap:anywhere]"><Link className="hover:text-brand-700" to={`/hiring/vacancies/${r.vacancy_id}`}><span className="font-mono text-xs" dir="ltr">{r.code}</span> {r.job}</Link></td>
                    <td className="px-4 py-3">{r.referrer || '—'}</td>
                    <td className="px-4 py-3">{r.where}</td>
                    <td className="px-4 py-3"><Badge tone={tone}>{label}</Badge></td>
                    <td className="px-4 py-3 tabular-nums">
                      {r.bonus_amount ? money(r.bonus_amount, r.currency || 'INR') : '—'}
                      {r.bonus_due_on && <span className="block text-xs text-slate-500">due {fmtDay(r.bonus_due_on)}</span>}
                    </td>
                    <td className="px-4 py-3 text-end">
                      {!['closed', 'bonus_paid'].includes(r.status) && (
                        <button type="button" className="btn-secondary text-xs" onClick={() => setClosing(r)} data-testid="ref-close"><XCircle size={14} /> Close</button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {closing && (
        <ConfirmDialog title={`Close the referral of ${closing.name}?`} confirmLabel="Close It" danger busy={close.isPending}
          onConfirm={() => close.mutate(closing)} onClose={() => setClosing(null)} testid="ref-close-confirm">
          <p>No bonus is paid for it.{closing.status === 'bonus_due' ? ' The bonus already added to payroll is taken back (if that month is not final).' : ''} The application itself stays in the pipeline.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}
