import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, FileText, Loader2, Wallet, Receipt } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import MyPayslips from '../components/MyPayslips'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'
import { fmtDay, letterLabel } from '../components/journeyCommon'
import { SettlementStatement, downloadDocument } from '../components/exitCommon'
import { MyCertificates } from '../components/taxCommon'

/* Phase 13: a former employee's read-only sign-in (alumni, for a while after the last day).
 * The server lets them reach only their payslips, their letters and their F&F statement
 * (everything else answers 403), so the shell shows only this page (components/Layout.jsx). */

function Letters({ employeeId }) {
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState('')
  const q = useQuery({
    queryKey: ['documents', String(employeeId)],
    queryFn: () => api.get(`/api/documents/list/${employeeId}`).then((r) => r.data),
    enabled: !!employeeId,
  })
  const download = async (d) => {
    setBusy(d.id)
    setError('')
    try {
      await downloadDocument(d.filename)
    } catch (e) {
      const text = errorText(e, 'Could not download the letter')
      setError(text)
      toast.error(text)
    } finally {
      setBusy(null)
    }
  }
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your letters" testId="alumni-docs-load-error" />
  const rows = q.data || []
  if (!rows.length) return <p className="text-sm text-slate-500" data-testid="alumni-docs-empty">No letters yet. HR publishes your relieving and experience letters here.</p>
  return (
    <>
      <ul className="divide-y divide-slate-100" data-testid="alumni-docs">
        {rows.map((d) => {
          const label = letterLabel(d.document_type)
          return (
            <li key={d.id} className="py-2 flex flex-col sm:flex-row sm:items-center gap-2" data-testid={`alumni-doc-${d.id}`}>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-900 break-words">{label}{d.version > 1 ? ` (version ${d.version})` : ''}</p>
                <p className="text-xs text-slate-500">{d.published_at || d.created_at ? fmtDay(d.published_at || d.created_at) : ''}{d.is_expired ? ' · expired' : ''}</p>
              </div>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" disabled={busy === d.id}
                onClick={() => download(d)} aria-label={`Download ${label}`} data-testid={`alumni-doc-download-${d.id}`}>
                {busy === d.id ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Download size={14} aria-hidden="true" />} Download
              </button>
            </li>
          )
        })}
      </ul>
      {error && <p className="text-sm text-red-700 mt-2" role="alert">{error}</p>}
    </>
  )
}

export default function Alumni() {
  const { user } = useAuth()
  const id = user?.employee_id ?? user?.id
  const me = useQuery({ queryKey: ['my-exit'], queryFn: () => api.get('/api/exits/me').then((r) => r.data) })
  const x = me.data?.exit
  const lastDay = user?.last_working_day || x?.last_day
  const until = x?.alumni_until
  return (
    <div className="space-y-4 max-w-3xl" data-testid="alumni-home">
      <div>
        <h1 className="page-title">Hello{user?.name ? `, ${user.name}` : ''}</h1>
        <p className="text-sm text-slate-600 mt-1" data-testid="alumni-intro">
          {lastDay ? <>You worked here until <b>{fmtDay(lastDay)}</b>. </> : null}
          {until ? <>You can download your payslips and letters until <b>{fmtDay(until)}</b>.</> : 'You can still download your payslips and letters for a while.'}
        </p>
        {me.isError && <div className="mt-2"><LoadError compact error={me.error} onRetry={me.refetch} retrying={me.isFetching} fallback="Could not load your exit details" testId="alumni-exit-load-error" /></div>}
      </div>

      {x?.settlement && (
        <section className="card p-4 sm:p-5 space-y-2" aria-labelledby="alumni-fnf-title" data-testid="alumni-fnf">
          <h2 id="alumni-fnf-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><Wallet size={18} className="text-brand-600" aria-hidden="true" /> Your full & final</h2>
          {x.settlement.last_working_day && <p className="text-xs text-slate-500">Last working day {fmtDay(x.settlement.last_working_day)}</p>}
          <SettlementStatement s={x.settlement} testid="alumni-fnf-statement" />
        </section>
      )}

      <section className="card p-4 sm:p-5 space-y-2" aria-labelledby="alumni-letters-title">
        <h2 id="alumni-letters-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><FileText size={18} className="text-brand-600" aria-hidden="true" /> Your letters</h2>
        <Letters employeeId={id} />
      </section>

      <MyCertificates />

      <section className="space-y-2" aria-labelledby="alumni-payslips-title">
        <h2 id="alumni-payslips-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><Receipt size={18} className="text-brand-600" aria-hidden="true" /> Your payslips</h2>
        <MyPayslips />
      </section>
    </div>
  )
}
