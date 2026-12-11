import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Handshake, CalendarPlus, Loader2, Repeat, ListChecks, X, CalendarClock } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, todayIso } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { Avatar } from '../components/profileCommon'
import EmptyState from '../components/EmptyState'
import { checkForm, confirmDiscard, isoDaysFromToday } from '../services/validate'
import { CADENCE_LABELS, OneOnOneStatus, fmtSlot, useRefresh, focusFirst } from '../components/okrCommon'

/* Phase 15 C: 1:1s between a manager and each direct report. The manager books them (once, weekly,
 * every 2 weeks or monthly: marking one done books the next); both add to the agenda. */

const ORDER = ['report_id', 'date', 'time', 'duration_minutes', 'cadence', 'agenda']

function ScheduleForm({ reports, reportId, onDone }) {
  const navigate = useNavigate()
  const refresh = useRefresh('o3')
  const [start] = useState(() => ({ report_id: reportId ? String(reportId) : '', date: '', time: '10:00', duration_minutes: '30',
    cadence: 'fortnightly', agenda: '' }))
  const [f, setF] = useState(start)
  const close = () => { if (confirmDiscard(JSON.stringify(f) !== JSON.stringify(start))) onDone() }
  const [errors, setErrors] = useState({})
  const idOf = (k) => `o3-new-${k}`
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined, ...(k === 'date' || k === 'time' ? { scheduled_at: undefined } : {}) })) }
  const save = useMutation({
    mutationFn: (body) => api.post('/api/one-on-ones', body).then((r) => r.data),
    onSuccess: (o) => { toast.success(`1:1 booked with ${o.report?.name || 'them'}`); refresh(); onDone(); navigate(`/one-on-ones/${o.id}`) },
    onError: (e) => {
      const x = splitErrors(e, ['report_id', 'scheduled_at', 'duration_minutes', 'cadence'], 'Could not book the 1:1')
      const fe = { ...x.fields, ...(x.fields.scheduled_at ? { date: x.fields.scheduled_at } : {}) }
      setErrors({ ...fe, _form: x.text })
      toast.error(x.toast)
      focusFirst(fe, ORDER, idOf)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      report_id: { required: true, requiredText: 'Who are you meeting?' },
      date: { required: true, requiredText: 'Pick the day', minDate: isoDaysFromToday(-1), minDateText: 'Pick today or a day ahead' },
      duration_minutes: { required: true, integer: true, minNum: 10, maxNum: 240 },
      agenda: { min: 2, max: 300 },
    })
    if (!/^\d{2}:\d{2}$/.test(f.time)) errs.time = 'Pick the time'
    if (Object.keys(errs).length) { setErrors(errs); focusFirst(errs, ORDER, idOf); return }
    save.mutate({ report_id: Number(f.report_id), scheduled_at: `${f.date}T${f.time}:00`, duration_minutes: Number(f.duration_minutes),
      cadence: f.cadence, agenda: f.agenda.trim() ? [f.agenda.trim()] : [] })
  }
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" data-testid="o3-new-form">
      <div className="flex items-center gap-2">
        <h2 className="font-semibold text-slate-900 me-auto">Book a 1:1</h2>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close}><X size={15} aria-hidden="true" /> Close</button>
      </div>
      <div>
        <label htmlFor={idOf('report_id')} className="label label-req">With</label>
        <select id={idOf('report_id')} className="input min-h-11" value={f.report_id} onChange={(e) => set('report_id', e.target.value)}
          data-testid="o3-new-report" {...errProps(idOf('report_id'), errors.report_id)}>
          <option value="">Choose…</option>
          {reports.map((r) => <option key={r.id} value={r.id}>{r.name}{r.employee_code ? ` (#${r.employee_code})` : ''}</option>)}
        </select>
        <FieldError id={`${idOf('report_id')}-error`} text={errors.report_id} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor={idOf('date')} className="label label-req">Day</label>
          <input id={idOf('date')} type="date" className="input min-h-11" min={todayIso()} value={f.date} onChange={(e) => set('date', e.target.value)}
            data-testid="o3-new-date" {...errProps(idOf('date'), errors.date)} />
          <FieldError id={`${idOf('date')}-error`} text={errors.date} />
        </div>
        <div>
          <label htmlFor={idOf('time')} className="label label-req">Time</label>
          <input id={idOf('time')} type="time" className="input min-h-11" value={f.time} onChange={(e) => set('time', e.target.value)}
            data-testid="o3-new-time" {...errProps(idOf('time'), errors.time)} />
          <FieldError id={`${idOf('time')}-error`} text={errors.time} />
        </div>
        <div>
          <label htmlFor={idOf('duration_minutes')} className="label">How long</label>
          <select id={idOf('duration_minutes')} className="input min-h-11" value={f.duration_minutes} onChange={(e) => set('duration_minutes', e.target.value)}
            {...errProps(idOf('duration_minutes'), errors.duration_minutes)}>
            {[15, 30, 45, 60].map((m) => <option key={m} value={m}>{m} min</option>)}
          </select>
          <FieldError id={`${idOf('duration_minutes')}-error`} text={errors.duration_minutes} />
        </div>
        <div>
          <label htmlFor={idOf('cadence')} className="label">Repeat</label>
          <select id={idOf('cadence')} className="input min-h-11" value={f.cadence} onChange={(e) => set('cadence', e.target.value)}
            data-testid="o3-new-cadence" {...errProps(idOf('cadence'), errors.cadence)}>
            {Object.entries(CADENCE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <FieldError id={`${idOf('cadence')}-error`} text={errors.cadence} />
        </div>
      </div>
      <div>
        <label htmlFor={idOf('agenda')} className="label">First thing to talk about <span className="text-slate-400 font-normal">(optional)</span></label>
        <input id={idOf('agenda')} className="input min-h-11" value={f.agenda} maxLength={300} dir="auto" onChange={(e) => set('agenda', e.target.value)}
          placeholder="e.g. How the new shift pattern is going" {...errProps(idOf('agenda'), errors.agenda)} />
        <FieldError id={`${idOf('agenda')}-error`} text={errors.agenda} />
      </div>
      <FormError text={errors._form} testid="o3-new-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 w-full sm:w-auto justify-center" disabled={save.isPending} data-testid="o3-new-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CalendarPlus size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Book It'}
        </button>
      </div>
    </form>
  )
}

function Row({ o }) {
  return (
    <li>
      <Link to={`/one-on-ones/${o.id}`} className="flex items-center gap-3 p-3 min-h-11 hover:bg-slate-50" data-testid={`o3-row-${o.id}`}>
        <Avatar name={o.with?.name} id={o.with?.id} photo={o.with?.photo} size="sm" />
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-medium text-slate-900 truncate">{o.with?.name}
            <span className="text-xs text-slate-500 font-normal"> · {o.i_am === 'manager' ? 'your report' : 'your manager'}</span></span>
          <span className="block text-xs text-slate-500">{fmtSlot(o.scheduled_at)} · {o.duration_minutes} min
            {o.cadence !== 'none' && <> · <Repeat size={11} className="inline" aria-hidden="true" /> {CADENCE_LABELS[o.cadence]}</>}</span>
        </span>
        <span className="flex flex-col items-end gap-1 shrink-0">
          <OneOnOneStatus status={o.status} />
          {o.open_actions > 0 && <span className="inline-flex items-center gap-1 text-[11px] text-slate-600"><ListChecks size={11} aria-hidden="true" /> {o.open_actions} to do</span>}
        </span>
      </Link>
    </li>
  )
}

export default function OneOnOnes() {
  const q = useQuery({ queryKey: ['one-on-ones'], queryFn: () => api.get('/api/one-on-ones').then((r) => r.data) })
  const [booking, setBooking] = useState(null)        // null, or { reportId }
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your 1:1s" />
  const { upcoming, past, reports } = q.data
  return (
    <div className="space-y-4 max-w-3xl" data-testid="oneonones-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex items-center gap-2"><Handshake size={22} className="text-brand-600" aria-hidden="true" /> 1:1s</h1>
          <p className="text-sm text-slate-500 mt-0.5">Regular talks with your manager or your team: a shared agenda, action items, and notes.</p>
        </div>
        {reports.length > 0 && !booking && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setBooking({})} data-testid="o3-new">
            <CalendarPlus size={15} aria-hidden="true" /> Book a 1:1
          </button>
        )}
      </div>
      {booking && <ScheduleForm reports={reports} reportId={booking.reportId} onDone={() => setBooking(null)} />}
      {reports.length > 0 && (
        <section aria-labelledby="o3-team-h" className="space-y-2">
          <h2 id="o3-team-h" className="font-semibold text-slate-900">Your Team</h2>
          <ul className="card divide-y divide-slate-100" data-testid="o3-team">
            {reports.map((r) => (
              <li key={r.id} className="p-3 flex flex-wrap items-center gap-3" data-testid={`o3-report-${r.id}`}>
                <Avatar name={r.name} id={r.id} photo={r.photo} size="sm" />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-slate-900 truncate">{r.name}</span>
                  <span className="block text-xs text-slate-500">
                    {r.next_at ? <>Next: {fmtSlot(r.next_at)}</> : 'Nothing booked'}{r.last_at ? <> · last {fmtSlot(r.last_at)}</> : ''}
                  </span>
                </span>
                {r.next_id ? (
                  <Link to={`/one-on-ones/${r.next_id}`} className="btn-secondary min-h-11 sm:min-h-0"><CalendarClock size={14} aria-hidden="true" /> Open</Link>
                ) : (
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setBooking({ reportId: r.id })}
                    data-testid={`o3-book-${r.id}`} aria-label={`Book a 1:1 with ${r.name}`}>
                    <CalendarPlus size={14} aria-hidden="true" /> Book
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="o3-up-h" className="space-y-2">
        <h2 id="o3-up-h" className="font-semibold text-slate-900">Coming Up</h2>
        {upcoming.length ? <ul className="card divide-y divide-slate-100" data-testid="o3-upcoming">{upcoming.map((o) => <Row key={o.id} o={o} />)}</ul>
          : <div className="card"><EmptyState compact icon={CalendarClock} title="No 1:1s Booked" testid="o3-upcoming-empty"
            text={reports.length ? 'Book one with each person in your team.' : 'Your manager books them.'}
            action={reports.length && !booking ? <button type="button" className="btn-primary" onClick={() => setBooking({})}><CalendarPlus size={15} aria-hidden="true" /> Book a 1:1</button> : null} /></div>}
      </section>
      {past.length > 0 && (
        <section aria-labelledby="o3-past-h" className="space-y-2">
          <h2 id="o3-past-h" className="font-semibold text-slate-900">Earlier</h2>
          <ul className="card divide-y divide-slate-100" data-testid="o3-past">{past.map((o) => <Row key={o.id} o={o} />)}</ul>
        </section>
      )}
    </div>
  )
}
