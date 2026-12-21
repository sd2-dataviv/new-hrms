import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Plus, Pencil, Ticket } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { checkForm, focusFirstError, invalidProps, confirmDiscard, isoDaysFromToday } from '../../services/validate'
import { Modal } from '../../components/salaryCommon'
import { fmtDay, todayIso } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Badge, Field, cap, useSites, useVacancyList, numOrNull } from '../../components/hiringCommon'
import { req } from './interviewCommon'

export const DRIVE_STATUS = { planned: ['Planned', 'blue'], running: ['Running', 'green'], done: ['Done', 'slate'], cancelled: ['Cancelled', 'slate'] }
export function DriveBadge({ status, testid }) {
  const [l, t] = DRIVE_STATUS[status] || [cap(status), 'slate']
  return <Badge tone={t} testid={testid}>{l}</Badge>
}

const FIELDS = ['location_id', 'title', 'vacancy_ids', 'day', 'starts', 'ends', 'capacity', 'venue', 'status']
// DriveIn / DriveUpdate limits (routers/interviews.py)
const driveRules = (v, isNew, dayChanged = true) => ({
  ...(isNew ? { location_id: { required: true, requiredText: 'Choose a site' } } : {}),
  title: { required: true, requiredText: 'Give the drive a title', min: 2, max: 150 },
  day: { required: true, requiredText: 'Pick the day', ...(dayChanged ? { minDate: todayIso(), minDateText: 'Pick today or a later day' } : {}), maxDate: isoDaysFromToday(366), maxDateText: 'Pick a day within the next year' },
  starts: { required: true, requiredText: 'Pick the start time' },
  ends: { required: true, requiredText: 'Pick the end time', after: [v.starts, 'The end must be after the start'] },
  capacity: { number: true, integer: true, minNum: 1, maxNum: 5000 },
  venue: { max: 300 },
})

/* Make or change a walk-in drive */
export function DriveDialog({ drive, onClose, onSaved }) {
  const qc = useQueryClient()
  const sites = useSites()
  const vacs = useVacancyList({})
  const [start] = useState(() => drive
    ? { location_id: drive.location_id, title: drive.title, vacancy_ids: drive.vacancy_ids || [], day: drive.day, starts: drive.starts, ends: drive.ends, capacity: drive.capacity, venue: drive.venue || '', status: drive.status }
    : { location_id: '', title: '', vacancy_ids: [], day: todayIso(), starts: '09:00', ends: '17:00', capacity: 100, venue: '', status: 'planned' })
  const [v, setV] = useState(start)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })); setErr('') }
  const site = (sites.data || []).find((s) => s.id === Number(v.location_id))
  const choices = (vacs.data || []).filter((x) => (!site || x.entity_id === site.entity_id) && (!['closed', 'filled'].includes(x.status) || v.vacancy_ids.includes(x.id)))
  const toggle = (id) => setV((x) => ({ ...x, vacancy_ids: x.vacancy_ids.includes(id) ? x.vacancy_ids.filter((y) => y !== id) : [...x.vacancy_ids, id] }))
  const close = () => confirmDiscard(JSON.stringify(v) !== JSON.stringify(start)) && onClose()
  const submit = (e) => {
    e.preventDefault()
    const es = checkForm(v, driveRules(v, !drive, !drive || v.day !== drive.day))
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => {
      const body = { title: v.title.trim(), vacancy_ids: v.vacancy_ids, day: v.day, starts: v.starts, ends: v.ends, capacity: numOrNull(v.capacity) ?? 100, venue: v.venue.trim() || null }
      return (drive ? api.put(`/api/recruit/interviews/drives/${drive.id}`, { ...body, status: v.status })
        : api.post('/api/recruit/interviews/drives', { ...body, location_id: Number(v.location_id) })).then((r) => r.data)
    },
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['hiring', 'drives'] }); qc.invalidateQueries({ queryKey: ['hiring', 'drive'] }); toast.success(drive ? 'Drive saved' : 'Drive made'); onSaved?.(d); onClose() },
    onError: (e) => { const x = splitErrors(e, FIELDS, 'Could not save the drive'); setErrs(x.fields); setErr(x.text); if (x.text) toast.error(x.toast); focusFirstError() },
  })
  const f = (k, label, input, hint) => <Field id={`dr-${k}`} label={label} hint={hint} error={errs[k]}>{input}</Field>
  return (
    <Modal title={drive ? `Edit ${drive.title}` : 'New Walk-in Drive'} titleId="drive-title" onClose={close} testid="drive-dialog" wide>
      <form className="space-y-3" noValidate onSubmit={submit}>
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-3">
          {f('location_id', drive ? 'Site' : req('Site'), (
            <select id="dr-location_id" className="input" value={v.location_id} onChange={(e) => { set('location_id')(e); setV((x) => ({ ...x, vacancy_ids: [] })) }} disabled={!!drive} data-testid="drive-site" {...invalidProps('dr-location_id', errs.location_id)}>
              <option value="">Choose…</option>
              {(sites.data || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          ), drive ? 'fixed' : undefined)}
          <div className="sm:col-span-2">{f('title', req('Title'), <input id="dr-title" className="input" minLength={2} maxLength={150} value={v.title} onChange={set('title')} placeholder="CNC operators walk-in" data-testid="drive-title" {...invalidProps('dr-title', errs.title)} />)}</div>
          {f('day', req('Day'), <input id="dr-day" type="date" className="input" min={!drive || v.day !== drive.day ? todayIso() : undefined} max={isoDaysFromToday(366)} value={v.day} onChange={set('day')} data-testid="drive-day" {...invalidProps('dr-day', errs.day)} />)}
          {f('starts', req('Starts'), <input id="dr-starts" type="time" className="input" value={v.starts} onChange={set('starts')} {...invalidProps('dr-starts', errs.starts)} />, 'site time')}
          {f('ends', req('Ends'), <input id="dr-ends" type="time" className="input" value={v.ends} onChange={set('ends')} {...invalidProps('dr-ends', errs.ends)} />, 'site time')}
          {f('capacity', 'Tokens at most', <input id="dr-capacity" type="number" min="1" max="5000" step="1" inputMode="numeric" className="input" value={v.capacity} onChange={set('capacity')} {...invalidProps('dr-capacity', errs.capacity)} />)}
          <div className="sm:col-span-2">{f('venue', 'Venue', <input id="dr-venue" className="input" maxLength={300} value={v.venue} onChange={set('venue')} placeholder="Gate 2, training hall" {...invalidProps('dr-venue', errs.venue)} />, 'optional')}</div>
          {drive && f('status', 'Status', (
            <select id="dr-status" className="input" value={v.status} onChange={set('status')} data-testid="drive-status">
              {Object.entries(DRIVE_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
            </select>
          ))}
        </div>
        <fieldset>
          <legend className="label">Vacancies</legend>
          {!v.location_id ? <p className="text-sm text-slate-500">Pick the site first.</p> : choices.length === 0 ? <p className="text-sm text-slate-500">No open vacancies in this site's company.</p> : (
            <ul className="relative grid gap-1 sm:grid-cols-2 max-h-48 overflow-y-auto scroll-thin" data-testid="drive-vacancies">
              {choices.map((x) => (
                <li key={x.id}>
                  <label className="flex items-center gap-2 rounded-md border border-slate-200 px-2.5 min-h-10 text-sm cursor-pointer">
                    <input type="checkbox" checked={v.vacancy_ids.includes(x.id)} onChange={() => toggle(x.id)} /> <span className="min-w-0 [overflow-wrap:anywhere]">{x.title} <span className="font-mono text-xs text-slate-500" dir="ltr">{x.code}</span></span>
                  </label>
                </li>
              ))}
            </ul>
          )}
          {errs.vacancy_ids && <p className="field-error" role="alert">{errs.vacancy_ids}</p>}
        </fieldset>
        <FormError text={err} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="drive-save">{save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

export default function Drives() {
  const navigate = useNavigate()
  const [status, setStatus] = useState('')
  const [past, setPast] = useState(false)
  const [editing, setEditing] = useState(null)
  const params = { ...(status ? { status } : {}), ...(past ? {} : { from: todayIso() }) }
  const q = useQuery({ queryKey: ['hiring', 'drives', params], queryFn: () => api.get('/api/recruit/interviews/drives', { params }).then((r) => r.data) })
  const rows = q.data || []
  return (
    <div className="space-y-4" data-testid="drives-page">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="dr-f-status">Status</label>
          <select id="dr-f-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="drives-status">
            <option value="">All</option>
            {Object.entries(DRIVE_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <label className="flex items-center gap-2 text-sm min-h-10"><input type="checkbox" checked={past} onChange={(e) => setPast(e.target.checked)} data-testid="drives-past" /> Show past drives</label>
        <button type="button" className="btn-primary ms-auto" onClick={() => setEditing('new')} data-testid="drive-new"><Plus size={16} /> New Drive</button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : rows.length === 0 ? (
        <div className="card"><EmptyState icon={Ticket} testid="drives-empty" title={past ? 'No Walk-in Drives' : 'No Walk-in Drives Coming Up'}
          text="A drive gives numbered tokens at the gate and keeps the queue. Plan one with New Drive."
          action={<button type="button" className="btn-secondary" onClick={() => setEditing('new')}><Plus size={16} /> New Drive</button>} /></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm" data-testid="drives-table">
            <thead className="table-head"><tr>
              {['Day', 'Drive', 'Site', 'Time', 'Tokens', 'Status', ''].map((h, i) => <th key={i} scope="col" className="px-4 py-3 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((d) => (
                <tr key={d.id} className="hover:bg-slate-50 cursor-pointer" onClick={() => navigate(`/hiring/drives/${d.id}`)} data-testid="drive-row">
                  <td className="px-4 py-3 whitespace-nowrap">{fmtDay(d.day)}</td>
                  <td className="px-4 py-3">
                    <Link to={`/hiring/drives/${d.id}`} className="font-medium text-slate-900 hover:text-brand-700 [overflow-wrap:anywhere]" onClick={(e) => e.stopPropagation()}>{d.title}</Link>
                    {(d.venue || (d.vacancies || []).length > 0) && <div className="text-xs text-slate-500 max-w-xs [overflow-wrap:anywhere]">{[d.venue, (d.vacancies || []).map((x) => x.title).join(', ')].filter(Boolean).join(' · ')}</div>}
                  </td>
                  <td className="px-4 py-3 text-slate-600">{d.location || '—'}</td>
                  <td className="px-4 py-3 tabular-nums whitespace-nowrap"><span dir="ltr">{d.starts}–{d.ends}</span>{d.timezone && <div className="text-xs text-slate-400">{d.timezone}</div>}</td>
                  <td className="px-4 py-3 tabular-nums text-slate-700">{d.tokens} / {d.capacity}{d.counts?.checked_in ? <span className="text-xs text-slate-500"> · {d.counts.checked_in} waiting</span> : ''}</td>
                  <td className="px-4 py-3"><DriveBadge status={d.status} /></td>
                  <td className="px-4 py-3 text-end">
                    <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-9 min-w-9 inline-flex items-center justify-center" aria-label={`Edit ${d.title}`}
                      onClick={(e) => { e.stopPropagation(); setEditing(d) }} data-testid="drive-edit"><Pencil size={15} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && <DriveDialog drive={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onSaved={(d) => editing === 'new' && navigate(`/hiring/drives/${d.id}`)} />}
    </div>
  )
}
