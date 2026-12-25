import { useState } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, CheckCircle2, UserX, XCircle, CalendarClock, CalendarDays, ClipboardCheck, Clock } from 'lucide-react'
import api from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { todayIso, addDays, fmtDay } from '../../components/journeyCommon'
import { Badge, useVacancyList } from '../../components/hiringCommon'
import { IvStatusBadge, IV_STATUS, ModeText, PanelStatus, RescheduleDialog, StatusDialog, nameList, dayOf } from './interviewCommon'
import { plural } from '../../services/plural'

// Agenda / open times (HR) under the Interviews tab
export function InterviewsNav() {
  const { user } = useAuth()
  if (user?.role !== 'admin') return null
  const cls = ({ isActive }) => `px-3 min-h-9 inline-flex items-center text-sm rounded-md ${isActive ? 'bg-brand-50 text-brand-700 font-medium' : 'text-slate-600 hover:bg-slate-100'}`
  return (
    <nav aria-label="Interviews" className="flex gap-1 overflow-x-auto whitespace-nowrap">
      <NavLink to="/hiring/interviews" end className={cls} data-testid="interviews-nav-agenda">Agenda</NavLink>
      <NavLink to="/hiring/interviews/slots" className={cls} data-testid="interviews-nav-slots">Open Times</NavLink>
    </nav>
  )
}

const monday = (iso) => { const d = new Date(`${iso}T00:00:00`); return addDays(iso, -((d.getDay() + 6) % 7)) }

const small = 'inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 min-h-8 text-xs text-slate-700 hover:bg-slate-50'

function Row({ iv, hr, onAct, my, me }) {
  const open = iv.status === 'scheduled'
  const started = new Date(iv.starts_at) <= new Date()
  // §70: a panel member who has not said whether they can come
  const toConfirm = open && !started && (iv.interviewer_ids || []).map(Number).includes(me) && !(iv.panel_replies || {})[String(me)]
  return (
    <li className="px-4 py-3 flex flex-wrap items-start gap-x-4 gap-y-2" data-testid="interview-row">
      <div className="w-20 shrink-0">
        <p className="text-sm font-semibold tabular-nums text-slate-900" dir="ltr">{iv.local.slice(11, 16)}</p>
        <p className="text-xs text-slate-500 flex items-center gap-1"><Clock size={11} aria-hidden="true" />{iv.minutes} min</p>
      </div>
      <div className="flex-1 min-w-[14rem] space-y-0.5 [overflow-wrap:anywhere]">
        <p className="text-sm">
          {my ? <span className="font-medium text-slate-900">{iv.applicant.name}</span>
            : <Link to={`/hiring/applicants/${iv.applicant.id}?application=${iv.application_id}`} className="font-medium text-slate-900 hover:text-brand-700">{iv.applicant.name}</Link>}
          <span className="text-slate-500"> · {iv.round_no}. {iv.round_name}</span>
        </p>
        <p className="text-xs text-slate-500">{my ? iv.vacancy.title : <Link to={`/hiring/vacancies/${iv.vacancy.id}`} className="hover:text-brand-700">{iv.vacancy.title}</Link>} <span className="font-mono" dir="ltr">{iv.vacancy.code}</span></p>
        <p className="text-xs flex flex-wrap gap-x-3"><ModeText mode={iv.mode} place={iv.place} />
          {!open && <span className="text-slate-600">{iv.interviewers.length ? nameList(iv.interviewers) : 'No interviewer set'}</span>}</p>
        {open && (iv.interviewers.length ? <PanelStatus iv={iv} testid="interview-panel-status" /> : <p className="text-xs text-slate-600">No interviewer set</p>)}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <IvStatusBadge status={iv.status} result={iv.result} testid="interview-status" />
        {iv.reschedules > 0 && <Badge title="Times moved">moved {iv.reschedules}×</Badge>}
        {iv.my_scorecard && <Badge tone={iv.my_scorecard === 'submitted' ? 'green' : 'amber'}>My scorecard: {iv.my_scorecard}</Badge>}
        {toConfirm && <Badge tone="amber" testid="interview-confirm-needed">Confirm You Can Come</Badge>}
      </div>
      <div className="flex flex-wrap gap-1.5 w-full sm:w-auto sm:ms-auto">
        {(iv.may_score || !my) && <Link to={`${my ? '/my-interviews' : '/hiring/interviews'}/${iv.id}`} className={small} data-testid="interview-scorecard"><ClipboardCheck size={13} aria-hidden="true" /> Scorecard</Link>}
        {hr && open && started && <button type="button" className={small} onClick={() => onAct(iv, 'done')} data-testid="interview-done"><CheckCircle2 size={13} aria-hidden="true" /> Done…</button>}
        {hr && iv.status === 'done' && <button type="button" className={small} onClick={() => onAct(iv, 'done')} data-testid="interview-result">Result…</button>}
        {hr && open && started && <button type="button" className={small} onClick={() => onAct(iv, 'no_show')} data-testid="interview-noshow"><UserX size={13} aria-hidden="true" /> No-show</button>}
        {hr && open && <button type="button" className={small} onClick={() => onAct(iv, 'move')} data-testid="interview-reschedule"><CalendarClock size={13} aria-hidden="true" /> Reschedule…</button>}
        {hr && open && <button type="button" className={`${small} text-red-700`} onClick={() => onAct(iv, 'cancelled')} data-testid="interview-cancel"><XCircle size={13} aria-hidden="true" /> Cancel…</button>}
      </div>
    </li>
  )
}

// my: /my-interviews for any signed-in interviewer (only theirs, no HR actions)
export default function Interviews({ my = false }) {
  const { user } = useAuth()
  const hr = !my && user?.role === 'admin'
  const [span, setSpan] = useState('week')
  const [from, setFrom] = useState(() => monday(todayIso()))
  const [to, setTo] = useState(() => addDays(monday(todayIso()), 6))
  const [mine, setMine] = useState(my || user?.role !== 'admin')
  const [vacancy, setVacancy] = useState('')
  const [status, setStatus] = useState('')
  const [act, setAct] = useState(null)
  const vacs = useVacancyList({}, !my)
  const params = { from, to, ...(mine ? { mine: true } : {}), ...(vacancy ? { vacancy_id: Number(vacancy) } : {}), ...(status ? { status } : {}) }
  const q = useQuery({ queryKey: ['hiring', 'interviews', params], queryFn: () => api.get('/api/recruit/interviews', { params }).then((r) => r.data) })
  const pickSpan = (s) => {
    setSpan(s)
    const start = s === 'week' ? monday(todayIso()) : todayIso()
    setFrom(start); setTo(s === 'week' ? addDays(start, 6) : start)
  }
  const shift = (dir) => { const n = span === 'week' ? 7 : 1; setFrom(addDays(from, dir * n)); setTo(addDays(to, dir * n)) }
  const rows = q.data || []
  const days = []
  for (const iv of rows) {
    const key = iv.local.slice(0, 10)
    if (!days.length || days[days.length - 1].key !== key) days.push({ key, label: dayOf(iv.label), items: [] })
    days[days.length - 1].items.push(iv)
  }
  const zones = [...new Set(rows.map((r) => r.timezone))]
  const btn = (x) => `px-3 min-h-9 text-sm ${span === x ? 'bg-brand-600 text-white' : 'bg-white text-slate-600 hover:bg-slate-50'}`
  return (
    <div className="space-y-4" data-testid="interviews-page">
      {my ? <h1 className="page-title">My Interviews</h1> : <InterviewsNav />}
      <div className="card p-4 flex flex-wrap items-end gap-3">
        <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden" role="group" aria-label="Range">
          <button type="button" className={btn('day')} aria-pressed={span === 'day'} onClick={() => pickSpan('day')} data-testid="interviews-day">Day</button>
          <button type="button" className={btn('week')} aria-pressed={span === 'week'} onClick={() => pickSpan('week')} data-testid="interviews-week">Week</button>
        </div>
        <div className="flex items-center gap-1">
          <button type="button" className="btn-secondary px-2" onClick={() => shift(-1)} aria-label={`Previous ${span}`} data-testid="interviews-prev"><ChevronLeft size={16} /></button>
          <button type="button" className="btn-secondary text-sm" onClick={() => pickSpan(span)}>Today</button>
          <button type="button" className="btn-secondary px-2" onClick={() => shift(1)} aria-label={`Next ${span}`} data-testid="interviews-next"><ChevronRight size={16} /></button>
        </div>
        <div>
          <label className="label" htmlFor="iv-from">From</label>
          <input id="iv-from" type="date" className="input" value={from} onChange={(e) => { if (e.target.value) { setFrom(e.target.value); if (e.target.value > to) setTo(e.target.value) } }} data-testid="interviews-from" />
        </div>
        <div>
          <label className="label" htmlFor="iv-to">To</label>
          <input id="iv-to" type="date" className="input" value={to} min={from} onChange={(e) => e.target.value && setTo(e.target.value)} data-testid="interviews-to" />
        </div>
        {!my && <div>
          <label className="label" htmlFor="iv-vac">Vacancy</label>
          <select id="iv-vac" className="input" value={vacancy} onChange={(e) => setVacancy(e.target.value)} data-testid="interviews-vacancy">
            <option value="">All</option>
            {(vacs.data || []).map((v) => <option key={v.id} value={v.id}>{v.code} · {v.title}</option>)}
          </select>
        </div>}
        <div>
          <label className="label" htmlFor="iv-status">Status</label>
          <select id="iv-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="interviews-status">
            <option value="">All</option>
            {Object.entries(IV_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        {!my && <label className="flex items-center gap-2 text-sm min-h-10"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} data-testid="interviews-mine" /> Only mine</label>}
      </div>
      <p className="text-xs text-slate-500" aria-live="polite">
        {fmtDay(from)}{to !== from ? ` to ${fmtDay(to)}` : ''} · {plural(rows.length, 'interview')}{zones.length ? ` · times are each site's local time (${zones.join(', ')})` : ''}
      </p>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : rows.length === 0 ? (
        <div className="card"><EmptyState icon={CalendarDays} testid="interviews-empty" title="No Interviews in This Range"
          text={`Nothing is scheduled${mine ? ' for you' : ''} on these days. Try other dates${hr ? ", or schedule one from an applicant's page" : ''}.`} /></div>
      ) : (
        <div className="space-y-3" data-testid="interviews-agenda">
          {days.map((d) => (
            <section key={d.key} className="card overflow-hidden" aria-labelledby={`ivd-${d.key}`}>
              <h3 id={`ivd-${d.key}`} className="px-4 py-2 bg-slate-50 border-b border-slate-100 text-sm font-semibold text-slate-700">{d.label} <span className="font-normal text-slate-500">({d.items.length})</span></h3>
              <ul className="divide-y divide-slate-100">
                {d.items.map((iv) => <Row key={iv.id} iv={iv} hr={hr} my={my} me={user?.id} onAct={(x, a) => setAct({ iv: x, a })} />)}
              </ul>
            </section>
          ))}
        </div>
      )}
      {act?.a === 'move' && <RescheduleDialog iv={act.iv} onClose={() => setAct(null)} />}
      {act && act.a !== 'move' && <StatusDialog iv={act.iv} status={act.a} onClose={() => setAct(null)} />}
    </div>
  )
}
