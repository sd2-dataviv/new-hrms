import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Plus, Search, UserPlus, Briefcase } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { fmtDay } from '../../components/journeyCommon'
import { VAC_STATUSES, STAGE_LABEL, StatusBadge, Empty, cap, useSites, useVacancyList, useDebounced } from '../../components/hiringCommon'
import AddApplicant from './AddApplicant'

const COUNT_STAGES = ['applied', 'screening', 'hr_review', 'shortlisted', 'interview', 'selected']

function Counts({ counts = {} }) {
  const shown = COUNT_STAGES.filter((s) => counts[s])
  if (!counts.total) return <span className="text-xs text-slate-400">No applicants yet</span>
  return (
    <div className="flex flex-wrap gap-1" aria-label={`${counts.total} applicants`}>
      <span className="text-xs font-semibold text-slate-700 me-1 tabular-nums">{counts.total}</span>
      {shown.map((s) => (
        <span key={s} className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600 tabular-nums" title={STAGE_LABEL[s]}>
          {STAGE_LABEL[s]} {counts[s]}
        </span>
      ))}
    </div>
  )
}

export default function Vacancies() {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const navigate = useNavigate()
  const [status, setStatus] = useState('')
  const [site, setSite] = useState('')
  const [q, setQ] = useState('')
  const [adding, setAdding] = useState(false)
  const words = useDebounced(q.trim())
  const params = { ...(status ? { status } : {}), ...(site ? { location_id: Number(site) } : {}), ...(words ? { q: words } : {}) }
  const list = useVacancyList(params)
  const sites = useSites(hr)
  const rows = list.data || []
  const filtered = !!(status || site || words)
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[12rem]">
          <label className="label" htmlFor="vac-q">Search</label>
          <div className="relative">
            <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input id="vac-q" className="input ps-9" placeholder="Title, designation or code" value={q} onChange={(e) => setQ(e.target.value)} data-testid="vacancy-search" />
          </div>
        </div>
        <div>
          <label className="label" htmlFor="vac-status">Status</label>
          <select id="vac-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="vacancy-status-filter">
            <option value="">All</option>
            {VAC_STATUSES.map((s) => <option key={s} value={s}>{cap(s)}</option>)}
          </select>
        </div>
        {hr && (
          <div>
            <label className="label" htmlFor="vac-site">Site</label>
            <select id="vac-site" className="input" value={site} onChange={(e) => setSite(e.target.value)} data-testid="vacancy-site-filter">
              <option value="">All sites</option>
              {(sites.data || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </div>
        )}
        {hr && (
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary" onClick={() => setAdding(true)} data-testid="applicant-add"><UserPlus size={16} /> Add Applicant</button>
            <Link to="/hiring/vacancies/new" className="btn-primary" data-testid="vacancy-new"><Plus size={16} /> New Vacancy</Link>
          </div>
        )}
      </div>
      {list.isLoading ? <LoadingSpinner /> : list.isError ? <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} /> : rows.length === 0 ? (
        <Empty testid="vacancy-empty" icon={Briefcase}
          title={filtered ? 'No Vacancies Match' : hr ? 'No Vacancies Yet' : 'No Vacancies for You'}
          text={filtered ? 'Try another status, site or search.' : hr ? 'Make one, or turn an approved requisition into one.' : 'Vacancies where you are the hiring manager show here.'} />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[820px]" data-testid="vacancy-table">
            <thead className="table-head"><tr>
              {['Vacancy', 'Site', 'Openings', 'Status', 'Applicants', 'Closes'].map((h) => <th key={h} scope="col" className="px-4 py-3 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((v) => (
                <tr key={v.id} className="hover:bg-slate-50 cursor-pointer" data-testid="vacancy-row" onClick={() => navigate(`/hiring/vacancies/${v.id}`)}>
                  <td className="px-4 py-3">
                    <Link to={`/hiring/vacancies/${v.id}`} className="font-medium text-slate-900 hover:text-brand-700 [overflow-wrap:anywhere]" onClick={(e) => e.stopPropagation()}>{v.title}</Link>
                    <div className="text-xs text-slate-500"><span className="font-mono" dir="ltr">{v.code}</span>{v.designation !== v.title ? ` · ${v.designation}` : ''}{!v.is_public ? ' · internal' : ''}</div>
                  </td>
                  <td className="px-4 py-3 text-slate-600">{v.location || '—'}</td>
                  <td className="px-4 py-3 tabular-nums">{v.openings}</td>
                  <td className="px-4 py-3"><StatusBadge status={v.status} /></td>
                  <td className="px-4 py-3"><Counts counts={v.counts} /></td>
                  <td className="px-4 py-3 text-slate-600 whitespace-nowrap">{v.closes_on ? fmtDay(v.closes_on) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {adding && <AddApplicant onClose={() => setAdding(false)} />}
    </div>
  )
}
