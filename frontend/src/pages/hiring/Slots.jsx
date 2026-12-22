import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarClock, Loader2, Plus, Sparkles, Trash2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { todayIso, addDays } from '../../components/journeyCommon'
import { checkForm, focusFirstError, invalidProps } from '../../services/validate'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Field, PeoplePicker, MODES, ConfirmDialog, useVacancyList, numOrNull } from '../../components/hiringCommon'
import { roundsOf, useVacancy, useStaff, ModeText, nameList, dayOf, req } from './interviewCommon'
import { InterviewsNav } from './Interviews'
import { plural } from '../../services/plural'

const SLOT_FIELDS = ['day', 'day_to', 'from', 'to', 'minutes', 'gap', 'capacity', 'interviewer_ids', 'mode', 'place', 'round_no']
// SlotsIn / SuggestIn limits (routers/interviews.py) and _days (at most 60 days)
const dayRules = (v) => ({
  day: { required: true, requiredText: 'Pick the first day' },
  day_to: v.day ? { minDate: v.day, minDateText: 'The last day is before the first', maxDate: addDays(v.day, 60), maxDateText: 'At most 60 days at a time' } : {},
})
const NUM = {
  minutes: { number: true, integer: true, minNum: 5, maxNum: 480 },
  gap: { number: true, integer: true, minNum: 0, maxNum: 240 },
  capacity: { number: true, integer: true, minNum: 1, maxNum: 500 },
}
const PLACE = { place: { max: 300 } }
const BULK_RULES = (v) => ({
  ...dayRules(v),
  from: { required: true, requiredText: 'Pick the start time' },
  to: { required: true, requiredText: 'Pick the end time', after: [v.from, 'The end must be after the start'] },
  ...NUM, ...PLACE,
})

function BulkForm({ vacancyId, round, people, onMade }) {
  const qc = useQueryClient()
  const [v, setV] = useState({ day: todayIso(), day_to: '', from: '09:00', to: '17:00', minutes: round.minutes, gap: 0, capacity: 1, mode: round.mode, place: '', interviewer_ids: round.interviewer_ids, skip_off_days: true })
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const set = (k) => (e) => { const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV((x) => ({ ...x, [k]: val })); setErrs((x) => ({ ...x, [k]: '' })); setErr('') }
  const submit = (e) => {
    e.preventDefault()
    const es = checkForm(v, BULK_RULES(v))
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => api.post('/api/recruit/interviews/slots', {
      vacancy_id: vacancyId, round_no: round.no, day: v.day, day_to: v.day_to || null, from: v.from, to: v.to, minutes: numOrNull(v.minutes) ?? 30,
      gap: numOrNull(v.gap) ?? 0, capacity: numOrNull(v.capacity) ?? 1, interviewer_ids: v.interviewer_ids, mode: v.mode, place: v.mode === 'phone' ? null : v.place.trim() || null,
      skip_off_days: v.skip_off_days,
    }).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['hiring', 'slots'] }); onMade?.(v.day, v.day_to || v.day); toast.success(d.made ? `${d.made} open time(s) made` : 'No new times: they exist already or are past') },
    onError: (e) => { const x = splitErrors(e, SLOT_FIELDS, 'Could not make the open times'); setErrs(x.fields); setErr(x.text); if (x.text) toast.error(x.toast); focusFirstError() },
  })
  const f = (k, label, input, hint) => <Field id={`bs-${k}`} label={label} hint={hint} error={errs[k]}>{input}</Field>
  return (
    <form className="card p-4 space-y-3" noValidate onSubmit={submit} aria-labelledby="bs-h" data-testid="slots-bulk">
      <h3 id="bs-h" className="text-sm font-semibold text-slate-900">Open Times in Bulk</h3>
      <p className="text-xs text-slate-500">A slot every so many minutes from the start to the end of each day, in the site's local time. Times that exist already are skipped.</p>
      <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
        {f('day', req('First day'), <input id="bs-day" type="date" className="input" min={todayIso()} value={v.day} onChange={set('day')} data-testid="slots-bulk-day" {...invalidProps('bs-day', errs.day)} />)}
        {f('day_to', 'Last day', <input id="bs-day_to" type="date" className="input" min={v.day} value={v.day_to} onChange={set('day_to')} {...invalidProps('bs-day_to', errs.day_to)} />, 'optional')}
        {f('from', req('From'), <input id="bs-from" type="time" className="input" value={v.from} onChange={set('from')} {...invalidProps('bs-from', errs.from)} />)}
        {f('to', req('To'), <input id="bs-to" type="time" className="input" value={v.to} onChange={set('to')} {...invalidProps('bs-to', errs.to)} />)}
        {f('minutes', 'Minutes each', <input id="bs-minutes" type="number" min="5" max="480" step="1" inputMode="numeric" className="input" value={v.minutes} onChange={set('minutes')} {...invalidProps('bs-minutes', errs.minutes)} />)}
        {f('gap', 'Gap between', <input id="bs-gap" type="number" min="0" max="240" step="1" inputMode="numeric" className="input" value={v.gap} onChange={set('gap')} {...invalidProps('bs-gap', errs.gap)} />, 'minutes')}
        {f('capacity', 'People per slot', <input id="bs-capacity" type="number" min="1" max="500" step="1" inputMode="numeric" className="input" value={v.capacity} onChange={set('capacity')} {...invalidProps('bs-capacity', errs.capacity)} />)}
        {f('mode', 'Mode', (
          <select id="bs-mode" className="input" value={v.mode} onChange={set('mode')}>
            {Object.entries(MODES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        ))}
        {f('place', v.mode === 'video' ? 'Video link' : 'Place', <input id="bs-place" className="input" maxLength={300} value={v.place} onChange={set('place')} disabled={v.mode === 'phone'} {...invalidProps('bs-place', errs.place)} />, 'optional')}
        <div className="sm:col-span-2 lg:col-span-3">
          <PeoplePicker id="bs-people" label="Interviewers" value={v.interviewer_ids} people={people} onChange={(ids) => { setV((x) => ({ ...x, interviewer_ids: ids })); setErrs((x) => ({ ...x, interviewer_ids: '' })) }} />
          {errs.interviewer_ids && <p className="field-error" role="alert">{errs.interviewer_ids}</p>}
        </div>
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.skip_off_days} onChange={set('skip_off_days')} /> Skip weekly offs and holidays</label>
      <FormError text={err} />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="slots-bulk-save">{save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : <><Plus size={15} /> Make the Times</>}</button>
      </div>
    </form>
  )
}

function SuggestForm({ vacancyId, round, people, onMade }) {
  const qc = useQueryClient()
  const [v, setV] = useState({ day: todayIso(), day_to: addDays(todayIso(), 6), minutes: round.minutes, interviewer_ids: round.interviewer_ids, capacity: 1, mode: round.mode, place: '' })
  const [found, setFound] = useState(null)
  const [picked, setPicked] = useState(new Set())
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })); setErr('') }
  const body = (extra) => ({ vacancy_id: vacancyId, round_no: round.no, day: v.day, day_to: v.day_to || null, minutes: numOrNull(v.minutes), interviewer_ids: v.interviewer_ids, ...extra })
  const fail = (e, what) => { const x = splitErrors(e, SLOT_FIELDS, what); setErrs(x.fields); setErr(x.text); if (x.text) toast.error(x.toast); focusFirstError() }
  const check = (rules) => { const es = checkForm(v, rules); if (Object.keys(es).length) { setErrs(es); focusFirstError(); return false } return true }
  const ask = useMutation({
    mutationFn: () => api.post('/api/recruit/interviews/slots/suggest', body({ create: false })).then((r) => r.data),
    onSuccess: (d) => { setFound(d.items); setPicked(new Set(d.items.map((x) => x.starts_at))) },
    onError: (e) => fail(e, 'Could not find free times'),
  })
  const make = useMutation({
    mutationFn: () => api.post('/api/recruit/interviews/slots/suggest', body({ create: true, pick: [...picked], capacity: numOrNull(v.capacity) ?? 1, mode: v.mode, place: v.mode === 'phone' ? null : v.place.trim() || null })).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['hiring', 'slots'] }); onMade?.(v.day, v.day_to || v.day); toast.success(`${d.made} open time(s) made`); setFound(null) },
    onError: (e) => fail(e, 'Could not make the open times'),
  })
  const toggle = (k) => setPicked((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n })
  const f = (k, label, input, hint) => <Field id={`sg-${k}`} label={label} hint={hint} error={errs[k]}>{input}</Field>
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sg-h" data-testid="slots-suggest">
      <h3 id="sg-h" className="text-sm font-semibold text-slate-900">Suggest Times</h3>
      <p className="text-xs text-slate-500">Free times all the interviewers share: their shifts, minus weekly offs, holidays, approved leave, booked interviews and times already open.</p>
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); if (check({ ...dayRules(v), minutes: NUM.minutes })) ask.mutate() }}>
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-3">
          {f('day', req('First day'), <input id="sg-day" type="date" className="input" min={todayIso()} value={v.day} onChange={set('day')} {...invalidProps('sg-day', errs.day)} />)}
          {f('day_to', 'Last day', <input id="sg-day_to" type="date" className="input" min={v.day} value={v.day_to} onChange={set('day_to')} {...invalidProps('sg-day_to', errs.day_to)} />)}
          {f('minutes', 'Minutes each', <input id="sg-minutes" type="number" min="5" max="480" step="1" inputMode="numeric" className="input" value={v.minutes} onChange={set('minutes')} {...invalidProps('sg-minutes', errs.minutes)} />)}
        </div>
        <PeoplePicker id="sg-people" label="Interviewers" value={v.interviewer_ids} people={people} onChange={(ids) => { setV((x) => ({ ...x, interviewer_ids: ids })); setErrs((x) => ({ ...x, interviewer_ids: '' })) }} />
        {errs.interviewer_ids && <p className="field-error" role="alert">{errs.interviewer_ids}</p>}
        <FormError text={err} />
        <div className="flex justify-end">
          <button type="submit" className="btn-secondary" disabled={ask.isPending} data-testid="slots-suggest-find">{ask.isPending ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />} Find Free Times</button>
        </div>
      </form>
      {found && (found.length === 0 ? <div role="status"><EmptyState compact icon={CalendarClock} title="No Shared Free Time" text="The interviewers have no free time together on these days. Try more days or fewer interviewers." /></div> : (
        <form className="space-y-3 border-t border-slate-100 pt-3" noValidate onSubmit={(e) => { e.preventDefault(); if (picked.size && check({ capacity: NUM.capacity, ...PLACE })) make.mutate() }} data-testid="slots-suggest-results">
          <fieldset>
            <legend className="label">{plural(found.length, 'free time')}: tick the ones to open ({picked.size} ticked)</legend>
            <div className="flex flex-wrap gap-3 text-xs mb-1">
              <button type="button" className="text-brand-700 hover:underline" onClick={() => setPicked(new Set(found.map((x) => x.starts_at)))}>All</button>
              <button type="button" className="text-brand-700 hover:underline" onClick={() => setPicked(new Set())}>None</button>
            </div>
            <ul className="relative grid gap-1 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 max-h-72 overflow-y-auto scroll-thin">
              {found.map((x) => (
                <li key={x.starts_at}>
                  <label className="flex items-center gap-2 rounded-md border border-slate-200 px-2.5 min-h-10 text-sm cursor-pointer">
                    <input type="checkbox" checked={picked.has(x.starts_at)} onChange={() => toggle(x.starts_at)} data-testid="slots-suggest-pick" /> {x.label} <span className="text-xs text-slate-400">{x.minutes} min</span>
                  </label>
                </li>
              ))}
            </ul>
          </fieldset>
          <div className="grid gap-3 sm:grid-cols-3">
            {f('capacity', 'People per slot', <input id="sg-capacity" type="number" min="1" max="500" step="1" inputMode="numeric" className="input" value={v.capacity} onChange={set('capacity')} {...invalidProps('sg-capacity', errs.capacity)} />)}
            {f('mode', 'Mode', (
              <select id="sg-mode" className="input" value={v.mode} onChange={set('mode')}>
                {Object.entries(MODES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            ))}
            {f('place', v.mode === 'video' ? 'Video link' : 'Place', <input id="sg-place" className="input" maxLength={300} value={v.place} onChange={set('place')} disabled={v.mode === 'phone'} {...invalidProps('sg-place', errs.place)} />, 'optional')}
          </div>
          <div className="flex justify-end">
            <button type="submit" className="btn-primary" disabled={!picked.size || make.isPending} data-testid="slots-suggest-make">{make.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : <><Plus size={15} /> Open {picked.size} Time(s)</>}</button>
          </div>
        </form>
      ))}
    </section>
  )
}

function SlotList({ vacancyId, roundNo, win, setWin }) {
  const qc = useQueryClient()
  const { from, to } = win
  const setFrom = (x) => setWin((w) => ({ from: x, to: w.to < x ? x : w.to }))
  const setTo = (x) => setWin((w) => ({ ...w, to: x }))
  const [del, setDel] = useState(null)
  const params = { vacancy_id: vacancyId, round_no: roundNo, from, to }
  const q = useQuery({ queryKey: ['hiring', 'slots', params], queryFn: () => api.get('/api/recruit/interviews/slots', { params }).then((r) => r.data) })
  const drop = useMutation({
    mutationFn: (id) => api.delete(`/api/recruit/interviews/slots/${id}`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring', 'slots'] }); toast.success('Time deleted'); setDel(null) },
    onError: (e) => { toast.error(splitErrors(e, [], 'Could not delete the open time').toast); setDel(null) },
  })
  const rows = q.data || []
  return (
    <section className="card overflow-hidden" aria-labelledby="sl-h" data-testid="slots-list">
      <div className="p-4 flex flex-wrap items-end gap-3">
        <h3 id="sl-h" className="text-sm font-semibold text-slate-900 me-auto">Open Times {rows[0] && <span className="font-normal text-slate-500">(site time, {rows[0].timezone})</span>}</h3>
        <div><label className="label" htmlFor="sl-from">From</label><input id="sl-from" type="date" className="input" value={from} onChange={(e) => e.target.value && setFrom(e.target.value)} /></div>
        <div><label className="label" htmlFor="sl-to">To</label><input id="sl-to" type="date" className="input" min={from} value={to} onChange={(e) => e.target.value && setTo(e.target.value)} /></div>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} compact /> : rows.length === 0 ? (
        <EmptyState compact icon={CalendarClock} testid="slots-empty" title="No Open Times" text="No times are open on these days. Make them in bulk or let the app suggest free times below." />
      ) : (
        <div className="overflow-x-auto border-t border-slate-100">
          <table className="w-full text-sm min-w-[720px]">
            <thead className="table-head"><tr>
              {['Day', 'Time', 'Mode', 'Interviewers', 'Booked', ''].map((h, i) => <th key={i} scope="col" className="px-4 py-2.5 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((s) => (
                <tr key={s.id} data-testid="slot-row">
                  <td className="px-4 py-2 whitespace-nowrap">{dayOf(s.label)}</td>
                  <td className="px-4 py-2 tabular-nums whitespace-nowrap" dir="ltr">{s.time} <span className="text-xs text-slate-400">{s.minutes} min</span></td>
                  <td className="px-4 py-2 text-xs"><ModeText mode={s.mode} place={s.place} /></td>
                  <td className="px-4 py-2 text-xs text-slate-600 max-w-[16rem] truncate" title={nameList(s.interviewers)}>{nameList(s.interviewers) || '—'}</td>
                  <td className="px-4 py-2 tabular-nums"><span className={s.left ? '' : 'font-semibold text-amber-700'}>{s.booked} / {s.capacity}</span></td>
                  <td className="px-4 py-2 text-end">
                    <button type="button" className="p-2 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50 disabled:opacity-30 disabled:hover:bg-transparent min-h-9 min-w-9 inline-flex items-center justify-center"
                      disabled={s.booked > 0} onClick={() => setDel(s)} aria-label={s.booked > 0 ? `${s.label}: booked, can't delete` : `Delete ${s.label}`}
                      title={s.booked > 0 ? 'Booked: move or cancel those interviews first' : 'Delete'} data-testid="slot-delete"><Trash2 size={15} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {del && (
        <ConfirmDialog title="Delete this time?" confirmLabel="Delete" danger busy={drop.isPending} onConfirm={() => drop.mutate(del.id)} onClose={() => setDel(null)} testid="slot-delete-confirm">
          <p>{del.label} ({del.timezone}), {del.minutes} min.</p>
        </ConfirmDialog>
      )}
    </section>
  )
}

export default function Slots() {
  const [params, setParams] = useSearchParams()
  const vid = Number(params.get('vacancy')) || null
  const roundNo = Number(params.get('round')) || 1
  const vacs = useVacancyList({})
  const vac = useVacancy(vid)
  const people = useStaff(true)
  const rounds = vac.data ? roundsOf(vac.data) : []
  const round = rounds[roundNo - 1] || rounds[0]
  const pick = (k, val) => { const p = new URLSearchParams(params); if (val) p.set(k, val); else p.delete(k); if (k === 'vacancy') p.delete('round'); setParams(p, { replace: true }) }
  const open = (vacs.data || []).filter((v) => !['closed', 'filled'].includes(v.status) || v.id === vid)
  // the list's days; times just made outside them widen it, so they show at once
  const [win, setWin] = useState(() => ({ from: todayIso(), to: addDays(todayIso(), 30) }))
  const made = (a, b) => setWin((w) => ({ from: a < w.from ? a : w.from, to: b > w.to ? b : w.to }))
  return (
    <div className="space-y-4" data-testid="slots-page">
      <InterviewsNav />
      <div className="card p-4 flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[14rem]">
          <label className="label" htmlFor="sl-vac">Vacancy</label>
          <select id="sl-vac" className="input" value={vid || ''} onChange={(e) => pick('vacancy', e.target.value)} data-testid="slots-vacancy">
            <option value="">Choose…</option>
            {open.map((v) => <option key={v.id} value={v.id}>{v.code} · {v.title}{v.location ? ` · ${v.location}` : ''}</option>)}
          </select>
        </div>
        {rounds.length > 0 && (
          <div>
            <label className="label" htmlFor="sl-round">Round</label>
            <select id="sl-round" className="input" value={round.no} onChange={(e) => pick('round', e.target.value)} data-testid="slots-round">
              {rounds.map((r) => <option key={r.no} value={r.no}>{r.no}. {r.name} ({r.minutes} min)</option>)}
            </select>
          </div>
        )}
      </div>
      {!vid ? <div className="card"><EmptyState icon={CalendarClock} testid="slots-pick" title="Pick a Vacancy" text="Pick a vacancy above to open interview times for it." /></div>
        : vac.isLoading ? <LoadingSpinner /> : vac.isError ? <LoadError error={vac.error} onRetry={vac.refetch} /> : (
          <>
            <SlotList vacancyId={vid} roundNo={round.no} win={win} setWin={setWin} />
            <div className="grid gap-4 xl:grid-cols-2 items-start">
              <BulkForm key={`b-${vid}-${round.no}`} vacancyId={vid} round={round} people={people} onMade={made} />
              <SuggestForm key={`s-${vid}-${round.no}`} vacancyId={vid} round={round} people={people} onMade={made} />
            </div>
          </>
        )}
    </div>
  )
}
