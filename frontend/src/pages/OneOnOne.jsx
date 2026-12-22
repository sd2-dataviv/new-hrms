import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  ArrowLeft, Handshake, Lock, Plus, Loader2, Trash2, CheckCircle2, Circle, Save, CalendarClock, Repeat, XCircle, ListChecks,
  MessageSquare, CornerDownRight,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay } from '../components/journeyCommon'
import { splitErrors } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { useConfirm } from '../components/hiringCommon'
import { checkField, todayISO } from '../services/validate'
import { CADENCE_LABELS, OneOnOneStatus, fmtSlot, useRefresh } from '../components/okrCommon'

/* Phase 15 C: one 1:1. Both add to the agenda and the action items and tick them off; the shared notes are
 * for both. The manager's private notes are only ever sent to the manager. */

function ItemRow({ o, i, me }) {
  const refresh = useRefresh('o3')
  const tick = useMutation({
    mutationFn: () => api.patch(`/api/one-on-ones/items/${i.id}`, { done: !i.done }).then((r) => r.data),
    onSuccess: () => refresh(),
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change it').toast),
  })
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/one-on-ones/items/${i.id}`).then((r) => r.data),
    onSuccess: () => refresh(),
    onError: (e) => toast.error(splitErrors(e, [], 'Could not remove it').toast),
  })
  const canRemove = i.added_by === me || o.i_am === 'manager'
  const [ask, dialog] = useConfirm()
  return (
    <li className="flex items-start gap-2 py-1" data-testid={`o3-item-${i.id}`}>
      <button type="button" className="min-h-11 min-w-11 -ms-2 inline-flex items-center justify-center shrink-0" onClick={() => tick.mutate()}
        disabled={tick.isPending || o.status === 'cancelled'} aria-pressed={i.done} aria-label={`${i.done ? 'Not done' : 'Done'}: ${i.text}`}
        data-testid={`o3-tick-${i.id}`}>
        {tick.isPending ? <Loader2 size={18} className="animate-spin" aria-hidden="true" />
          : i.done ? <CheckCircle2 size={20} className="text-emerald-600" aria-hidden="true" /> : <Circle size={20} className="text-slate-400" aria-hidden="true" />}
      </button>
      <div className="min-w-0 flex-1 py-2.5">
        <p className={`text-sm break-words ${i.done ? 'line-through text-slate-500' : 'text-slate-900'}`} dir="auto">{i.text}</p>
        <p className="text-xs text-slate-500">
          {i.done ? 'Done' : 'To do'}
          {i.kind === 'action' && i.owner && <> · {i.owner.id === me ? 'you' : i.owner.name}</>}
          {i.carried && <> · <CornerDownRight size={11} className="inline rtl:-scale-x-100" aria-hidden="true" /> from the last 1:1</>}
        </p>
      </div>
      {canRemove && o.status === 'scheduled' && (
        <button type="button" className="min-h-11 min-w-11 inline-flex items-center justify-center text-slate-400 hover:text-red-600 shrink-0"
          onClick={async () => { if (await ask({ title: 'Remove the Item?', text: `Remove "${i.text}"?`, confirmLabel: 'Remove', danger: true })) remove.mutate() }} disabled={remove.isPending}
          aria-label={`Remove: ${i.text}`} data-testid={`o3-remove-${i.id}`}>
          <Trash2 size={15} aria-hidden="true" />
        </button>
      )}
      {dialog}
    </li>
  )
}

function AddItem({ o, kind, me }) {
  const refresh = useRefresh('o3')
  const [text, setText] = useState('')
  const [owner, setOwner] = useState(String(me))
  const [err, setErr] = useState('')
  const id = `o3-add-${kind}`
  const save = useMutation({
    mutationFn: () => api.post(`/api/one-on-ones/${o.id}/items`, { kind, text: text.trim(), owner_id: kind === 'action' ? Number(owner) : null }).then((r) => r.data),
    onSuccess: () => { setText(''); refresh() },
    onError: (e) => {
      const x = splitErrors(e, ['text', 'owner_id'], 'Could not add it')
      setErr(x.fields.text || x.fields.owner_id || x.text)
      toast.error(x.toast)
      setTimeout(() => document.getElementById(id)?.focus(), 0)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const m = checkField(text, { required: true, min: 2, max: 300, requiredText: 'A few words' })
    if (m) { setErr(m); document.getElementById(id)?.focus(); return }
    setErr('')
    save.mutate()
  }
  return (
    <form onSubmit={submit} noValidate className="mt-2 space-y-2">
      <div className="flex gap-2">
        <label htmlFor={id} className="sr-only">{kind === 'agenda' ? 'Add to the agenda' : 'Add an action item'}</label>
        <input id={id} className="input min-h-11" value={text} maxLength={300} dir="auto" data-testid={`${id}-text`}
          onChange={(e) => { setText(e.target.value); setErr('') }} placeholder={kind === 'agenda' ? 'Something to talk about' : 'Something to do'}
          {...errProps(id, err)} />
        <button type="submit" className="btn-secondary min-h-11 shrink-0" disabled={save.isPending} data-testid={`${id}-save`}>
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Add'}
        </button>
      </div>
      {kind === 'action' && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <label htmlFor={`${id}-owner`} className="text-slate-600">Who does it</label>
          <select id={`${id}-owner`} className="input min-h-11 w-auto" value={owner} onChange={(e) => setOwner(e.target.value)}>
            <option value={me}>Me</option>
            <option value={o.with?.id}>{o.with?.name}</option>
          </select>
        </div>
      )}
      <FieldError id={`${id}-error`} text={err} />
    </form>
  )
}

function NotesBox({ o, privateNotes }) {
  const refresh = useRefresh('o3')
  const initial = (privateNotes ? o.private_notes : o.shared_notes) || ''
  const [text, setText] = useState(initial)
  const [err, setErr] = useState('')
  const id = privateNotes ? 'o3-private' : 'o3-shared'
  useEffect(() => { setText(initial) }, [initial])
  const save = useMutation({
    mutationFn: () => (privateNotes ? api.put(`/api/one-on-ones/${o.id}/private-notes`, { private_notes: text })
      : api.put(`/api/one-on-ones/${o.id}`, { shared_notes: text })).then((r) => r.data),
    onSuccess: () => { toast.success(privateNotes ? 'Private notes saved' : 'Notes saved'); refresh() },
    onError: (e) => {
      const x = splitErrors(e, ['private_notes', 'shared_notes'], 'Could not save the notes')
      setErr(x.fields.private_notes || x.fields.shared_notes || x.text)
      toast.error(x.toast)
      setTimeout(() => document.getElementById(id)?.focus(), 0)
    },
  })
  return (
    <section className={`card p-4 space-y-2 ${privateNotes ? 'border-amber-200 bg-amber-50/30' : ''}`} aria-labelledby={`${id}-h`}>
      <h2 id={`${id}-h`} className="font-semibold text-slate-900 flex items-center gap-2">
        {privateNotes ? <><Lock size={15} className="text-amber-700" aria-hidden="true" /> My Private Notes</> : <><MessageSquare size={15} aria-hidden="true" /> Shared Notes</>}
      </h2>
      <p className="text-xs text-slate-500">{privateNotes ? `Only you see these. ${o.with?.name || 'Your report'} never does.` : 'You both see these.'}</p>
      <label htmlFor={id} className="sr-only">{privateNotes ? 'My private notes' : 'Shared notes'}</label>
      <textarea id={id} className="input" rows={4} value={text} maxLength={5000} dir="auto" onChange={(e) => { setText(e.target.value); setErr('') }}
        data-testid={id} {...errProps(id, err)} />
      <FieldError id={`${id}-error`} text={err} />
      <div className="flex justify-end">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => save.mutate()} disabled={save.isPending || text === initial}
          data-testid={`${id}-save`}>
          {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </section>
  )
}

// round 3 tester: a cancel says why; the other person is told
function CancelForm({ o, onDone }) {
  const navigate = useNavigate()
  const refresh = useRefresh('o3')
  const [reason, setReason] = useState('')
  const [endSeries, setEndSeries] = useState(false)
  const [err, setErr] = useState('')
  const series = o.i_am === 'manager' && o.cadence !== 'none'
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/one-on-ones/${o.id}/cancel`, { reason: reason.trim(), end_series: series && endSeries }).then((r) => r.data),
    onSuccess: (r) => {
      refresh()
      onDone()
      if (r.next_id) { toast.success('Cancelled. The next one is booked.'); navigate(`/one-on-ones/${r.next_id}`) } else toast.success('Cancelled')
    },
    onError: (e) => {
      const x = splitErrors(e, ['reason'], 'Could not cancel it')
      setErr(x.fields.reason || x.text)
      toast.error(x.toast)
      setTimeout(() => document.getElementById('o3-cancel-reason')?.focus(), 0)
    },
  })
  return (
    <form onSubmit={(e) => {
      e.preventDefault()
      const m = checkField(reason, { required: true, min: 3, max: 300, requiredText: `Say why: ${o.with?.name || 'the other person'} is told` })
      if (m) { setErr(m); document.getElementById('o3-cancel-reason')?.focus(); return }
      cancel.mutate()
    }} noValidate className="rounded-lg border border-red-200 bg-red-50/40 p-3 space-y-2" data-testid="o3-cancel-form">
      <div>
        <label htmlFor="o3-cancel-reason" className="label label-req">Why Cancel It?</label>
        <textarea id="o3-cancel-reason" className="input" rows={2} maxLength={300} dir="auto" value={reason} data-testid="o3-cancel-reason"
          placeholder="e.g. On leave that week" onChange={(e) => { setReason(e.target.value); setErr('') }} {...errProps('o3-cancel-reason', err)} />
        <FieldError id="o3-cancel-reason-error" text={err} />
      </div>
      {series && (
        <label className="flex items-start gap-2 text-sm text-slate-700 min-h-11">
          <input type="checkbox" className="h-5 w-5 mt-0.5 rounded border-slate-300" checked={endSeries} onChange={(e) => setEndSeries(e.target.checked)}
            data-testid="o3-cancel-series" />
          <span>Stop the series too: no more 1:1s. Leave it unticked to book the next one.</span>
        </label>
      )}
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone}>Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center bg-red-600 hover:bg-red-700" disabled={cancel.isPending} data-testid="o3-cancel-yes">
          {cancel.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <XCircle size={14} aria-hidden="true" />} {cancel.isPending ? 'Cancelling…' : 'Cancel the 1:1'}
        </button>
      </div>
    </form>
  )
}

function Reschedule({ o, onDone }) {
  const refresh = useRefresh('o3')
  const [date, setDate] = useState(String(o.scheduled_at).slice(0, 10))
  const [time, setTime] = useState(String(o.scheduled_at).slice(11, 16))
  const [cadence, setCadence] = useState(o.cadence)
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.put(`/api/one-on-ones/${o.id}`, { scheduled_at: `${date}T${time}:00`, ...(o.i_am === 'manager' ? { cadence } : {}) }).then((r) => r.data),
    onSuccess: () => { toast.success('1:1 moved'); refresh(); onDone() },
    onError: (e) => {
      const x = splitErrors(e, ['scheduled_at', 'cadence'], 'Could not move it')
      setErr(x.fields.scheduled_at || x.fields.cadence || x.text)
      toast.error(x.toast)
      setTimeout(() => document.getElementById('o3-move-date')?.focus(), 0)
    },
  })
  return (
    <form onSubmit={(e) => {
      e.preventDefault()
      if (!date || !time) { setErr('Pick the day and time'); return }
      if (date < todayISO()) { setErr('Pick today or a day ahead'); return }
      save.mutate()
    }} noValidate
      className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid="o3-move-form">
      <div className="grid grid-cols-2 gap-2">
        <div>
          <label htmlFor="o3-move-date" className="text-xs text-slate-600">Day</label>
          <input id="o3-move-date" type="date" className="input min-h-11" min={todayISO()} value={date}
            onChange={(e) => { setDate(e.target.value); setErr('') }} {...errProps('o3-move-date', err)} />
        </div>
        <div>
          <label htmlFor="o3-move-time" className="text-xs text-slate-600">Time</label>
          <input id="o3-move-time" type="time" className="input min-h-11" value={time} onChange={(e) => setTime(e.target.value)} />
        </div>
      </div>
      {o.i_am === 'manager' && (
        <div>
          <label htmlFor="o3-move-cadence" className="text-xs text-slate-600">Repeat</label>
          <select id="o3-move-cadence" className="input min-h-11" value={cadence} onChange={(e) => setCadence(e.target.value)}>
            {Object.entries(CADENCE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
      )}
      <FieldError id="o3-move-date-error" text={err} />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone}>Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending}>
          {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

export default function OneOnOne() {
  const { id } = useParams()
  const navigate = useNavigate()
  const refresh = useRefresh('o3')
  const [mode, setMode] = useState(null)        // 'move' | 'cancel'
  const q = useQuery({ queryKey: ['one-on-one', id], queryFn: () => api.get(`/api/one-on-ones/${id}`).then((r) => r.data) })
  useEffect(() => setMode(null), [id])
  const complete = useMutation({
    mutationFn: () => api.post(`/api/one-on-ones/${id}/complete`).then((r) => r.data),
    onSuccess: (r) => {
      refresh()
      if (r.next_id) { toast.success('Done. The next one is booked.'); navigate(`/one-on-ones/${r.next_id}`) } else toast.success('Marked done')
    },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not mark it done').toast),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the 1:1" testId="o3-error" />
  const o = q.data
  const me = o.i_am === 'manager' ? o.manager?.id : o.report?.id
  const agenda = (o.items || []).filter((i) => i.kind === 'agenda')
  const actions = (o.items || []).filter((i) => i.kind === 'action')
  const open = o.status === 'scheduled'
  return (
    <div className="space-y-4 max-w-3xl" data-testid="oneonone-page">
      <Link to="/one-on-ones" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> 1:1s
      </Link>
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-start gap-2">
          <h1 className="page-title flex items-center gap-2 min-w-0 me-auto break-words" data-testid="o3-title">
            <Handshake size={22} className="text-brand-600 shrink-0" aria-hidden="true" /> 1:1 with {o.with?.name}
          </h1>
          <OneOnOneStatus status={o.status} testid="o3-status" />
        </div>
        <p className="text-sm text-slate-600 flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="inline-flex items-center gap-1"><CalendarClock size={14} aria-hidden="true" /> {fmtSlot(o.scheduled_at)} · {o.duration_minutes} min</span>
          <span className="inline-flex items-center gap-1"><Repeat size={14} aria-hidden="true" /> {CADENCE_LABELS[o.cadence]}</span>
          {o.previous_id && <Link to={`/one-on-ones/${o.previous_id}`} className="text-brand-700 hover:underline">The one before</Link>}
        </p>
        {o.cancelled && (
          <p className="text-sm rounded-lg bg-red-50 text-red-900 p-2.5 break-words" dir="auto" data-testid="o3-cancelled">
            Cancelled{o.cancelled.by ? ` by ${o.cancelled.by.name}` : ''}{o.cancelled.at ? ` on ${fmtDay(o.cancelled.at)}` : ''}{o.cancelled.reason ? `: ${o.cancelled.reason}` : '.'}
          </p>
        )}
        {mode === 'move' ? <Reschedule o={o} onDone={() => setMode(null)} />
          : mode === 'cancel' ? <CancelForm o={o} onDone={() => setMode(null)} /> : open && (
          <div className="grid grid-cols-2 sm:flex gap-2">
            {o.i_am === 'manager' && (
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center col-span-2 sm:col-span-1" onClick={() => complete.mutate()}
                disabled={complete.isPending} data-testid="o3-complete">
                {complete.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} Mark Done
              </button>
            )}
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setMode('move')} data-testid="o3-move">
              <CalendarClock size={15} aria-hidden="true" /> Move
            </button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-red-700" data-testid="o3-cancel"
              onClick={() => setMode('cancel')}>
              <XCircle size={15} aria-hidden="true" /> Cancel
            </button>
          </div>
        )}
      </div>

      <section className="card p-4" aria-labelledby="o3-agenda-h">
        <h2 id="o3-agenda-h" className="font-semibold text-slate-900 flex items-center gap-2"><MessageSquare size={15} aria-hidden="true" /> Agenda</h2>
        {agenda.length ? <ul className="mt-1" data-testid="o3-agenda">{agenda.map((i) => <ItemRow key={i.id} o={o} i={i} me={me} />)}</ul>
          : <EmptyState compact title="Nothing on the Agenda Yet" text={open ? 'Either of you can add to it.' : ''} />}
        {open ? <AddItem o={o} kind="agenda" me={me} /> : o.status === 'completed' && <p className="text-xs text-slate-500 mt-1">This 1:1 is done: nothing more can be added.</p>}
      </section>

      <section className="card p-4" aria-labelledby="o3-actions-h">
        <h2 id="o3-actions-h" className="font-semibold text-slate-900 flex items-center gap-2"><ListChecks size={15} aria-hidden="true" /> Action Items</h2>
        {actions.length ? <ul className="mt-1" data-testid="o3-actions">{actions.map((i) => <ItemRow key={i.id} o={o} i={i} me={me} />)}</ul>
          : <EmptyState compact title="No Action Items" text="Undone ones move to the next 1:1." />}
        {open && <AddItem o={o} kind="action" me={me} />}
      </section>

      <NotesBox o={o} />
      {o.i_am === 'manager' && <NotesBox o={o} privateNotes />}
    </div>
  )
}
