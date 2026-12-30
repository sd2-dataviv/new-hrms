/* Roadmap 29 E: shared bits of interviews (badges, rounds, slot picker) and the HR dialogs. */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, MapPin, Phone, Video, CalendarPlus, UserCheck, ExternalLink, Check, X, Clock, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorCode, errorText } from '../../services/errors'
import { useAuth } from '../../context/AuthContext'
import { Modal } from '../../components/salaryCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { usePeople, todayIso, fmtWhen } from '../../components/journeyCommon'
import { checkForm, focusFirstError, invalidProps, confirmDiscard, isoDaysFromToday } from '../../services/validate'
import { Badge, Field, PeoplePicker, ReasonField, MODES, EMPLOYMENT, PER, money, useSites, useShifts, useLookups, useReasonCodes, numOrNull, idOrNull, cap } from '../../components/hiringCommon'
import { plural } from '../../services/plural'

export const IV_STATUS = { scheduled: ['Scheduled', 'blue'], done: ['Done', 'green'], no_show: ['No-show', 'amber'], cancelled: ['Cancelled', 'slate'] }
export const RESULTS = { pass: ['Pass', 'green'], fail: ['Fail', 'red'], hold: ['Hold', 'amber'] }
export const RECS = { strong_yes: ['Strong yes', 'green'], yes: ['Yes', 'green'], no: ['No', 'red'], strong_no: ['Strong no', 'red'] }
export const CLOSED_STAGES = ['selected', 'rejected', 'withdrawn']
const SELECT_PAY = { monthly: 'Monthly salary', daily: 'Daily rate', hourly: 'Hourly rate', piece: 'Piece rate', stipend: 'Stipend (interns)', unpaid: 'Unpaid (interns)' }

export function IvStatusBadge({ status, result, testid }) {
  const [l, t] = IV_STATUS[status] || [cap(status), 'slate']
  return (
    <span className="inline-flex gap-1" data-testid={testid}>
      <Badge tone={t}>{l}</Badge>
      {status === 'done' && result && <Badge tone={RESULTS[result]?.[1]}>{RESULTS[result]?.[0] || result}</Badge>}
    </span>
  )
}
export const SCORE_TEXT = { 1: 'Poor', 2: 'Below the bar', 3: 'Meets the bar', 4: 'Good', 5: 'Excellent' }

// A 1-5 mark as five radio buttons (arrow keys move, a ring shows the focus); the scorecard and the joint sheet
export function ScoreRadios({ name, legend, value, onChange, disabled, testid, error }) {
  return (
    <fieldset disabled={disabled} data-testid={testid}>
      <legend className="sr-only">{legend}</legend>
      <div className="flex gap-1">
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n} title={SCORE_TEXT[n]} className={`relative inline-flex items-center justify-center min-h-11 min-w-11 sm:min-h-10 sm:min-w-10 rounded-md border text-sm font-medium cursor-pointer
            has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand-500 has-[:disabled]:cursor-default
            ${value === n ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}>
            <input type="radio" className="sr-only" name={name} value={n} checked={value === n} onChange={() => onChange(n)} aria-label={`${n}: ${SCORE_TEXT[n]}`} {...invalidProps(name, error)} />
            {n}
          </label>
        ))}
        {value && !disabled && <button type="button" className="text-xs text-slate-500 hover:text-slate-800 px-2 min-h-11 sm:min-h-0" onClick={() => onChange(null)} aria-label={`Clear ${legend}`}>Clear</button>}
      </div>
    </fieldset>
  )
}

export function RecBadge({ value }) {
  if (!value) return <span className="text-xs text-slate-400">—</span>
  const [l, t] = RECS[value] || [cap(value), 'slate']
  return <Badge tone={t}>{l}</Badge>
}
export function ModeText({ mode, place }) {
  const Icon = mode === 'phone' ? Phone : mode === 'video' ? Video : MapPin
  return (
    <span className="inline-flex items-center gap-1 text-slate-600 min-w-0">
      <Icon size={13} className="shrink-0" aria-hidden="true" />
      <span className="truncate">{MODES[mode] || mode}{place ? ` · ${place}` : ''}</span>
    </span>
  )
}

/* §70: each panel member's reply, the candidate's confirmation and their application form */
export function PanelStatus({ iv, testid = 'panel-status' }) {
  const replies = iv.panel_replies || {}
  const people = iv.interviewers || []
  const late = new Set(iv.not_confirmed || [])                    // §80 D2: no reply by the reply-by time
  if (!people.length && !iv.confirmed_at && !iv.form_submitted && !iv.form_overdue) return null
  return (
    <ul className="flex flex-wrap gap-1.5 text-xs" data-testid={testid} aria-label="Who confirmed">
      {people.map((p) => {
        const r = replies[String(p.id)]
        const name = p.name || `#${p.id}`
        if (r?.reply === 'yes') return <li key={p.id}><Badge tone="green" testid="panel-reply-yes" title={r.at ? `Confirmed ${fmtWhen(r.at)}` : undefined}><Check size={11} aria-hidden="true" /> {name}: Confirmed</Badge></li>
        if (r?.reply === 'no') {
          return (
            <li key={p.id} className="min-w-0 max-w-full">
              <Badge tone="red" testid="panel-reply-no" className="whitespace-normal [overflow-wrap:anywhere]"><X size={11} aria-hidden="true" /> {name}: Can't Come{r.note ? ` (${r.note})` : ''}</Badge>
            </li>
          )
        }
        if (late.has(p.id)) {
          return <li key={p.id}><Badge tone="amber" testid="p14-rec-not-confirmed" title={iv.panel_reply_by ? `Reply was due ${fmtWhen(iv.panel_reply_by)}` : undefined}><Clock size={11} aria-hidden="true" /> {name}: Not Confirmed</Badge></li>
        }
        return <li key={p.id}><Badge testid="panel-reply-none" title={iv.panel_reply_by ? `Reply by ${fmtWhen(iv.panel_reply_by)}` : undefined}><Clock size={11} aria-hidden="true" /> {name}: No reply yet</Badge></li>
      })}
      {iv.confirmed_at && <li><Badge tone="green" testid="candidate-confirmed" title={`Confirmed ${fmtWhen(iv.confirmed_at)}`}><UserCheck size={11} aria-hidden="true" /> Candidate Confirmed</Badge></li>}
      {iv.form_submitted && <li><Badge tone="blue" testid="candidate-form-filled">Form Filled</Badge></li>}
      {!iv.form_submitted && iv.form_overdue && <li><Badge tone="amber" testid="p14-rec-form-overdue" title={iv.form_due_at ? `Due ${fmtWhen(iv.form_due_at)}` : undefined}>Form Overdue</Badge></li>}
    </ul>
  )
}

// The joint rating sheet in one line: "47 of 60 · Exceptional · Signed by 2 of 3" (or Final)
export function sheetText(s) {
  if (!s) return ''
  if (s.status === 'empty') return `Not filled yet · ${s.panel ? `Signed by 0 of ${s.panel}` : 'No panel yet'}`
  const score = `${s.total ?? '—'} of ${s.max_total ?? '—'}`
  return [score, s.band, s.status === 'final' ? 'Final' : `Signed by ${s.signed} of ${s.panel}`].filter(Boolean).join(' · ')
}

// The vacancy's rounds as the server reads them (recruit_interviews.rounds_of)
export function roundsOf(v) {
  const raw = (v?.rounds || []).length ? v.rounds : [{ name: 'Interview', kind: 'hr', minutes: 30, mode: 'in_person' }]
  return raw.map((r, i) => {
    const x = typeof r === 'string' ? { name: r } : r || {}
    return { no: i + 1, name: x.name || 'Interview', kind: x.kind || 'hr', minutes: Number(x.minutes) || 30,
      mode: MODES[x.mode] ? x.mode : 'in_person', interviewer_ids: (x.interviewer_ids || []).map(Number), scorecard: x.scorecard || [] }
  })
}
export function useVacancy(vid) {
  return useQuery({
    queryKey: ['hiring', 'vacancy', Number(vid)],
    queryFn: () => api.get(`/api/recruit/vacancies/${vid}`).then((r) => r.data),
    enabled: !!vid,
  })
}
// HR: everyone; a manager: their team (lookups)
export function useStaff(hr) {
  const all = usePeople(hr)
  const look = useLookups(!hr)
  return hr ? (all.data || []) : (look.data?.people || [])
}
export function useAppInterviews(appId) {
  return useQuery({
    queryKey: ['hiring', 'interviews', { application_id: appId }],
    queryFn: () => api.get('/api/recruit/interviews', { params: { application_id: appId } }).then((r) => r.data),
    enabled: !!appId,
  })
}
export const nameList = (people) => (people || []).map((p) => p.name || `#${p.id}`).join(', ')
export const dayOf = (label) => String(label || '').split(',')[0]
// A required field's label (red *)
export const req = (text) => <span className="label-req">{text}</span>
// Errors left after the keys of a patch changed
export const dropErrs = (errs, patch) => { const n = { ...errs }; for (const k of Object.keys(patch)) delete n[k]; return n }
const hasErrs = (errs) => Object.keys(errs).length > 0

/* Open times of a round, as a select; shows the site's timezone */
export function SlotPick({ id, vacancyId, roundNo, value, onChange, exclude, error }) {
  const q = useQuery({
    queryKey: ['hiring', 'slots', { vacancy_id: vacancyId, round_no: roundNo, open_only: true }],
    queryFn: () => api.get('/api/recruit/interviews/slots', { params: { vacancy_id: vacancyId, round_no: roundNo, open_only: true } }).then((r) => r.data),
    enabled: !!vacancyId && !!roundNo,
  })
  const rows = (q.data || []).filter((s) => s.id !== exclude)
  const tz = rows[0]?.timezone
  return (
    <Field id={id} label={req('Open time')} hint={tz ? `site time, ${tz}` : 'site time'} error={error}>
      {q.isLoading ? <p className="text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p> : (
        <select id={id} className="input" value={value || ''} onChange={(e) => onChange(idOrNull(e.target.value))} data-testid="slot-pick" {...invalidProps(id, error)}>
          <option value="">{rows.length ? 'Choose…' : 'No open times for this round'}</option>
          {rows.map((s) => (
            <option key={s.id} value={s.id}>{s.label} · {s.minutes} min · {s.left} of {s.capacity} left{s.interviewers?.length ? ` · ${nameList(s.interviewers)}` : ''}</option>
          ))}
        </select>
      )}
      {q.isError && <p className="text-xs text-red-700 mt-1">Could not load the open times.</p>}
    </Field>
  )
}

function WaySwitch({ name, value, onChange }) {
  return (
    <fieldset>
      <legend className="label">When</legend>
      <div className="flex flex-wrap gap-2">
        {[['slot', 'An open time'], ['time', 'A time I type']].map(([k, l]) => (
          <label key={k} className={`flex items-center gap-2 rounded-md border px-3 min-h-10 text-sm cursor-pointer ${value === k ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
            <input type="radio" name={name} value={k} checked={value === k} onChange={() => onChange(k)} data-testid={`${name}-${k}`} /> {l}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

function DetailFields({ idp, v, set, errs, people }) {
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field id={`${idp}-minutes`} label="Minutes" error={errs.minutes}>
          <input id={`${idp}-minutes`} type="number" min="5" max="480" step="1" inputMode="numeric" className="input" value={v.minutes} onChange={(e) => set({ minutes: e.target.value })} {...invalidProps(`${idp}-minutes`, errs.minutes)} />
        </Field>
        <Field id={`${idp}-mode`} label="Mode" error={errs.mode}>
          <select id={`${idp}-mode`} className="input" value={v.mode} onChange={(e) => set({ mode: e.target.value })}>
            {Object.entries(MODES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <Field id={`${idp}-place`} label={v.mode === 'video' ? 'Video link' : 'Place'} hint="optional" error={errs.place}>
          <input id={`${idp}-place`} className="input" maxLength={300} value={v.place} onChange={(e) => set({ place: e.target.value })} disabled={v.mode === 'phone'} {...invalidProps(`${idp}-place`, errs.place)} />
        </Field>
      </div>
      <PeoplePicker id={`${idp}-people`} label="Interviewers" value={v.interviewer_ids} people={people} onChange={(ids) => set({ interviewer_ids: ids })} />
      {errs.interviewer_ids && <p className="field-error" role="alert">{errs.interviewer_ids}</p>}
    </>
  )
}

// §70: who meets the candidate at the gate (the site's gate keepers when left empty on a new interview)
function ReceptionPicker({ idp, value, onChange, people, error, hint }) {
  return (
    <div data-testid="reception-picker">
      <PeoplePicker id={`${idp}-reception`} label="Reception" value={value} people={people} onChange={(ids) => onChange(ids.slice(0, 10))} />
      <p className="text-xs text-slate-500 mt-1">{hint}</p>
      {error && <p className="field-error" role="alert">{error}</p>}
    </div>
  )
}

const FIELDS = ['round_no', 'slot_id', 'starts_at', 'minutes', 'mode', 'place', 'interviewer_ids', 'reception_ids']
// Same limits as ScheduleIn / RescheduleIn (routers/interviews.py)
const SLOT_RULES = { slot_id: { required: true, requiredText: 'Pick an open time' } }
const TIME_RULES = {
  starts_at: { required: true, requiredText: 'Pick the day and time', maxDate: isoDaysFromToday(366), maxDateText: 'Pick a time within the next year' },
  minutes: { number: true, integer: true, minNum: 5, maxNum: 480 },
  place: { max: 300 },
}
const whenErrs = (v) => checkForm(v, v.way === 'slot' ? SLOT_RULES : TIME_RULES)

/* §80 D2: inside the minimum notice HR is warned and may go ahead with a reason (kept in the audit log) */
function NoticeAsk({ idp, text, reason, onChange, error }) {
  return (
    <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 space-y-2" data-testid="p14-rec-notice-warning">
      <p className="text-sm text-amber-900 flex items-start gap-1.5" role="alert"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{text}</span></p>
      <Field id={`${idp}-notice`} label={req('Why Go Ahead')} error={error}>
        <input id={`${idp}-notice`} className="input" maxLength={300} value={reason} onChange={(e) => onChange(e.target.value)} placeholder="e.g. The candidate agreed by phone"
          data-testid="p14-rec-notice-reason" {...invalidProps(`${idp}-notice`, error)} />
      </Field>
    </div>
  )
}
// The reason when the warning is shown; a short one is asked for again
const noticeErr = (notice, reason) => (notice && reason.trim().length < 3 ? 'Say why to go ahead' : '')
const focusNotice = (id) => setTimeout(() => document.getElementById(id)?.focus(), 0)

/* Schedule a round for an application (HR): an open slot or a typed time */
export function ScheduleDialog({ app, onClose }) {
  const qc = useQueryClient()
  const vac = useVacancy(app.vacancy_id)
  const ivs = useAppInterviews(app.id)
  const people = useStaff(true)
  const rounds = roundsOf(vac.data)
  const taken = new Set((ivs.data || []).filter((i) => i.status === 'scheduled' || (i.status === 'done' && i.result !== 'fail')).map((i) => i.round_no))
  const firstFree = rounds.find((r) => !taken.has(r.no))?.no || 1
  const [v, setV] = useState(null)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const [notice, setNotice] = useState('')
  const [reason, setReason] = useState('')
  const ready = vac.data && ivs.data
  const cur = v || (ready ? (() => { const r = rounds[firstFree - 1]; return { round_no: firstFree, way: 'slot', slot_id: null, starts_at: '', minutes: r.minutes, mode: r.mode, place: '', interviewer_ids: r.interviewer_ids, reception_ids: [], notify: true } })() : null)
  const set = (patch) => { setV({ ...cur, ...patch }); setErrs((x) => dropErrs(x, patch)); setErr(''); if ('starts_at' in patch || 'slot_id' in patch || 'way' in patch) setNotice('') }
  const pickRound = (n) => { const r = rounds[n - 1]; set({ round_no: n, slot_id: null, minutes: r.minutes, mode: r.mode, interviewer_ids: r.interviewer_ids }) }
  const close = () => confirmDiscard(v !== null) && onClose()
  const submit = (e) => {
    e.preventDefault()
    const es = { ...whenErrs(cur), ...(noticeErr(notice, reason) ? { notice_reason: noticeErr(notice, reason) } : {}) }
    if (hasErrs(es)) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => api.post('/api/recruit/interviews', {
      ...(cur.way === 'slot'
        ? { application_id: app.id, slot_id: cur.slot_id, notify: cur.notify }
        : { application_id: app.id, round_no: cur.round_no, starts_at: cur.starts_at, minutes: numOrNull(cur.minutes), mode: cur.mode,
            place: cur.mode === 'phone' ? null : cur.place.trim() || null, interviewer_ids: cur.interviewer_ids, notify: cur.notify }),
      ...(cur.reception_ids.length ? { reception_ids: cur.reception_ids } : {}),
      ...(notice ? { notice_reason: reason.trim() } : {}),
    }).then((r) => r.data),
    onSuccess: (iv) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${app.name}: ${iv.round_name} on ${iv.label}`); onClose() },
    onError: (e) => {
      if (errorCode(e) === 'short_notice') { setNotice(errorText(e, 'This is inside the minimum notice')); setErr(''); focusNotice('sch-notice'); return }
      const x = splitErrors(e, FIELDS, 'Could not schedule the interview'); setErrs(x.fields); setErr(x.text); if (x.text) toast.error(x.toast); focusFirstError()
    },
  })
  return (
    <Modal title={`Schedule an Interview: ${app.name}`} titleId="schedule-title" onClose={close} testid="schedule-dialog">
      {!cur ? <p className="text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p> : (
        <form className="space-y-3" noValidate onSubmit={submit}>
          <Field id="sch-round" label="Round" error={errs.round_no}>
            <select id="sch-round" className="input" value={cur.round_no} onChange={(e) => pickRound(Number(e.target.value))} data-testid="schedule-round">
              {rounds.map((r) => <option key={r.no} value={r.no}>{r.no}. {r.name}{taken.has(r.no) ? ' (scheduled or passed)' : ''}</option>)}
            </select>
          </Field>
          <WaySwitch name="schedule-way" value={cur.way} onChange={(w) => set({ way: w })} />
          {cur.way === 'slot' ? (
            <SlotPick id="sch-slot" vacancyId={app.vacancy_id} roundNo={cur.round_no} value={cur.slot_id} onChange={(id) => set({ slot_id: id })} error={errs.slot_id} />
          ) : (
            <>
              <Field id="sch-at" label={req('Starts')} hint={vac.data?.timezone ? `site time, ${vac.data.timezone}` : "the site's local time"} error={errs.starts_at}>
                <input id="sch-at" type="datetime-local" className="input" min={`${todayIso()}T00:00`} max={`${isoDaysFromToday(366)}T23:59`} value={cur.starts_at} onChange={(e) => set({ starts_at: e.target.value })}
                  data-testid="schedule-at" {...invalidProps('sch-at', errs.starts_at)} />
              </Field>
              <DetailFields idp="sch" v={cur} set={set} errs={errs} people={people} />
            </>
          )}
          <ReceptionPicker idp="sch" value={cur.reception_ids} people={people} onChange={(ids) => set({ reception_ids: ids })} error={errs.reception_ids}
            hint="Optional, up to 10. Left empty: the site's gate keepers. They get the name and time, never the resume." />
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={cur.notify} onChange={(e) => set({ notify: e.target.checked })} /> Tell the candidate (WhatsApp / SMS in their language)</label>
          {notice && <NoticeAsk idp="sch" text={notice} reason={reason} error={errs.notice_reason} onChange={(x) => { setReason(x); setErrs((y) => ({ ...y, notice_reason: '' })) }} />}
          <FormError text={err} />
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="schedule-save">{save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : notice ? 'Schedule Anyway' : 'Schedule'}</button>
          </div>
        </form>
      )}
    </Modal>
  )
}

/* A new time (or other details) for a scheduled interview */
export function RescheduleDialog({ iv, onClose }) {
  const qc = useQueryClient()
  const people = useStaff(true)
  const [v, setV] = useState({ way: 'slot', slot_id: null, starts_at: iv.local, minutes: iv.minutes, mode: iv.mode, place: iv.place || '', interviewer_ids: iv.interviewer_ids || [], reception_ids: iv.reception_ids || [], notify: true })
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const [notice, setNotice] = useState('')
  const [reason, setReason] = useState('')
  const set = (patch) => { setV((x) => ({ ...x, ...patch })); setDirty(true); setErrs((x) => dropErrs(x, patch)); setErr(''); if ('starts_at' in patch || 'slot_id' in patch || 'way' in patch) setNotice('') }
  const close = () => confirmDiscard(dirty) && onClose()
  const submit = (e) => {
    e.preventDefault()
    const es = { ...whenErrs(v), ...(noticeErr(notice, reason) ? { notice_reason: noticeErr(notice, reason) } : {}) }
    if (hasErrs(es)) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const why = notice ? { notice_reason: reason.trim() } : {}
  const save = useMutation({
    mutationFn: () => api.put(`/api/recruit/interviews/${iv.id}`, v.way === 'slot' ? { slot_id: v.slot_id, reception_ids: v.reception_ids, notify: v.notify, ...why }
      : { starts_at: v.starts_at, minutes: numOrNull(v.minutes), mode: v.mode, place: v.mode === 'phone' ? '' : v.place.trim(), interviewer_ids: v.interviewer_ids,
          reception_ids: v.reception_ids, notify: v.notify, ...why }).then((r) => r.data),
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`Now ${x.label}`); onClose() },
    onError: (e) => {
      if (errorCode(e) === 'short_notice') { setNotice(errorText(e, 'This is inside the minimum notice')); setErr(''); focusNotice('rs-notice'); return }
      const x = splitErrors(e, FIELDS, 'Could not reschedule the interview'); setErrs(x.fields); setErr(x.text); if (x.text) toast.error(x.toast); focusFirstError()
    },
  })
  return (
    <Modal title={`Reschedule: ${iv.applicant?.name}`} titleId="resched-title" onClose={close} testid="reschedule-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-600">{iv.round_name}, now <b>{iv.label}</b> <span className="text-slate-400">({iv.timezone})</span>{iv.reschedules ? ` · moved ${plural(iv.reschedules, 'time')}` : ''}</p>
        <WaySwitch name="resched-way" value={v.way} onChange={(w) => set({ way: w })} />
        {v.way === 'slot' ? (
          <SlotPick id="rs-slot" vacancyId={iv.vacancy?.id} roundNo={iv.round_no} value={v.slot_id} exclude={iv.slot_id} onChange={(id) => set({ slot_id: id })} error={errs.slot_id} />
        ) : (
          <>
            <Field id="rs-at" label={req('Starts')} hint={`site time, ${iv.timezone}`} error={errs.starts_at}>
              <input id="rs-at" type="datetime-local" className="input" min={`${todayIso()}T00:00`} max={`${isoDaysFromToday(366)}T23:59`} value={v.starts_at} onChange={(e) => set({ starts_at: e.target.value })} data-testid="reschedule-at" {...invalidProps('rs-at', errs.starts_at)} />
            </Field>
            <DetailFields idp="rs" v={v} set={set} errs={errs} people={people} />
          </>
        )}
        <ReceptionPicker idp="rs" value={v.reception_ids} people={people} onChange={(ids) => set({ reception_ids: ids })} error={errs.reception_ids}
          hint="Optional, up to 10. They get the name and time, never the resume." />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.notify} onChange={(e) => set({ notify: e.target.checked })} /> Tell the candidate the new time</label>
        {notice && <NoticeAsk idp="rs" text={notice} reason={reason} error={errs.notice_reason} onChange={(x) => { setReason(x); setErrs((y) => ({ ...y, notice_reason: '' })) }} />}
        <FormError text={err} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="reschedule-save">{save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : notice ? 'Save Anyway' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

const STATUS_TITLE = { done: 'Mark Done', no_show: 'Mark as No-show', cancelled: 'Cancel the Interview' }

/* done (with a result) / no-show / cancel */
export function StatusDialog({ iv, status, onClose }) {
  const qc = useQueryClient()
  const [result, setResult] = useState(iv.result || '')
  const [reason, setReason] = useState('')
  const [notify, setNotify] = useState(true)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const close = () => confirmDiscard(!!reason.trim() || result !== (iv.result || '')) && onClose()
  const submit = (e) => {
    e.preventDefault()
    const es = checkForm({ reason }, { reason: { max: 300 } })
    if (hasErrs(es)) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => api.post(`/api/recruit/interviews/${iv.id}/status`, { status, result: status === 'done' ? result || null : null, reason: reason.trim() || null, notify }).then((r) => r.data),
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${iv.applicant?.name}: ${IV_STATUS[x.status]?.[0] || x.status}`); onClose() },
    onError: (e) => { const x = splitErrors(e, ['result', 'reason'], 'Could not save the interview'); setErrs(x.fields); setErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  return (
    <Modal title={`${STATUS_TITLE[status]}: ${iv.applicant?.name}`} titleId="ivstatus-title" onClose={close} testid="iv-status-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-600">{iv.round_name} · {iv.label} <span className="text-slate-400">({iv.timezone})</span></p>
        {status === 'done' && (
          <fieldset>
            <legend className="label">Result</legend>
            <div className="flex flex-wrap gap-2">
              {[['pass', 'Pass'], ['fail', 'Fail'], ['hold', 'Hold'], ['', 'Not decided']].map(([k, l]) => (
                <label key={k || 'none'} className={`flex items-center gap-2 rounded-md border px-3 min-h-10 text-sm cursor-pointer ${result === k ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                  <input type="radio" name="iv-result" value={k} checked={result === k} onChange={() => { setResult(k); setErrs((x) => dropErrs(x, { result: 1 })) }} data-testid={`iv-result-${k || 'none'}`} /> {l}
                </label>
              ))}
            </div>
            {errs.result && <p className="field-error" role="alert">{errs.result}</p>}
          </fieldset>
        )}
        {status === 'no_show' && <p className="text-sm text-slate-700">They did not come. The application stays open: you can schedule the round again.</p>}
        {status === 'cancelled' && (
          <>
            <Field id="ivs-reason" label="Reason" hint="kept in the record" error={errs.reason}>
              <input id="ivs-reason" className="input" maxLength={300} value={reason} onChange={(e) => { setReason(e.target.value); setErrs((x) => dropErrs(x, { reason: 1 })) }} data-testid="iv-cancel-reason" {...invalidProps('ivs-reason', errs.reason)} />
            </Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} /> Tell the candidate</label>
          </>
        )}
        <FormError text={err} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Back</button>
          <button type="submit" className={status === 'cancelled' ? 'btn bg-red-600 text-white hover:bg-red-700' : 'btn-primary'} disabled={save.isPending} data-testid="iv-status-save">
            {save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : STATUS_TITLE[status]}
          </button>
        </div>
      </form>
    </Modal>
  )
}

const SELECT_FIELDS = ['location_id', 'joining_date', 'pay_basis', 'monthly_salary', 'pay_rate', 'salary_structure_id', 'ctc_annual', 'shift_id', 'reporting_manager_id',
  'designation', 'employment_type', 'internship_end', 'internship_track', 'notes', 'phone']
const RATE_BASES = ['daily', 'hourly', 'piece']
// SelectIn limits plus candidates._check_pay / _check_intern
function selectRules(c) {
  const rate = RATE_BASES.includes(c.pay_basis)
  const pay = c.pay_basis === 'unpaid' ? {} : rate
    ? { pay_rate: { required: ['daily', 'hourly'].includes(c.pay_basis), requiredText: 'Enter the rate', number: true, minNum: 0, maxNum: 1_000_000 } }
    : c.pay_basis === 'monthly' && c.salary_structure_id ? { ctc_annual: { required: true, requiredText: 'Enter the CTC a year', number: true, minNum: 1, maxNum: 1_000_000_000 } }
    : { monthly_salary: { required: true, requiredText: 'Enter the monthly amount', number: true, minNum: 0, maxNum: 10_000_000 } }
  return {
    joining_date: { required: true, requiredText: 'Pick the joining date', minDate: todayIso(), minDateText: 'Choose today or a later day', maxDate: isoDaysFromToday(366), maxDateText: 'Choose a day within the next year' },
    designation: { min: 2, max: 100 },
    ...pay,
    notes: { max: 2000 },
    ...(c.employment_type === 'intern' ? { internship_end: { required: true, requiredText: "Pick the internship's last day", after: [c.joining_date, 'The last day must be after the joining day'] } } : {}),
  }
}

/* The decision: makes the joiner (Candidate) for the offer flow */
export function SelectDialog({ app, onClose }) {
  const qc = useQueryClient()
  const vac = useVacancy(app.vacancy_id)
  const sites = useSites()
  const shifts = useShifts()
  const people = useStaff(true)
  const [v, setV] = useState(null)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const [done, setDone] = useState(null)
  const d = vac.data
  const cur = v || (d ? {
    location_id: d.location_id || '', joining_date: '', employment_type: EMPLOYMENT[d.employment_type] && d.employment_type !== 'seasonal' ? d.employment_type : 'full_time',
    pay_basis: d.pay_basis === 'daily' ? 'daily' : 'monthly', monthly_salary: d.pay_basis === 'monthly' ? (d.pay_target ?? '') : '', pay_rate: d.pay_basis === 'daily' ? (d.pay_target ?? '') : '',
    salary_structure_id: '', ctc_annual: '', shift_id: d.shift_id || '', reporting_manager_id: d.hiring_manager_id || '', designation: d.designation || '', internship_end: '', internship_track: 'intern', notes: '', tell: false,
  } : null)
  const set = (k) => (e) => { const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV({ ...cur, [k]: val }); setErrs((x) => ({ ...x, [k]: '' })); setErr('') }
  const { can } = useAuth()
  const payHr = can('payroll.compute')
  const structures = useQuery({ queryKey: ['salary-structures', false], queryFn: () => api.get('/api/salary/structures').then((r) => r.data), enabled: payHr, staleTime: 60_000 })
  const siteRow = (sites.data || []).find((s) => String(s.id) === String(cur?.location_id))
  const siteEntity = siteRow?.entity_id ?? null
  const india = (siteRow?.payroll_pack || 'india') === 'india'             // structures and Basic + 40 % HRA: India only
  const onStructure = india && cur?.pay_basis === 'monthly' && !!cur?.salary_structure_id
  const [ctcAsked, setCtcAsked] = useState('')
  const ctcTyped = onStructure ? cur.ctc_annual : ''
  useEffect(() => { const h = setTimeout(() => setCtcAsked(ctcTyped), 400); return () => clearTimeout(h) }, [ctcTyped])
  const ctcPreview = useQuery({
    queryKey: ['jn-ctc-preview', cur?.salary_structure_id, ctcAsked, siteEntity], enabled: onStructure && Number(ctcAsked) > 0, retry: false, staleTime: 30_000,
    queryFn: () => api.post('/api/salary/calculator', { structure_id: Number(cur.salary_structure_id), ctc_annual: Number(ctcAsked), entity_id: siteEntity }).then((r) => r.data),
  })
  const close = () => (done || confirmDiscard(v !== null)) && onClose()
  const submit = (e) => {
    e.preventDefault()
    const es = checkForm(cur, selectRules(cur))
    if (hasErrs(es)) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => {
      const rate = RATE_BASES.includes(cur.pay_basis)
      return api.post(`/api/recruit/interviews/applications/${app.id}/select`, {
        location_id: idOrNull(cur.location_id), joining_date: cur.joining_date, pay_basis: cur.pay_basis,
        monthly_salary: rate || onStructure ? null : numOrNull(cur.monthly_salary), pay_rate: rate ? numOrNull(cur.pay_rate) : null,
        salary_structure_id: onStructure ? Number(cur.salary_structure_id) : null, ctc_annual: onStructure ? numOrNull(cur.ctc_annual) : null,
        shift_id: idOrNull(cur.shift_id), reporting_manager_id: idOrNull(cur.reporting_manager_id), designation: cur.designation.trim() || null,
        employment_type: cur.employment_type, notes: cur.notes.trim() || null, tell: cur.tell,
        ...(cur.employment_type === 'intern' ? { internship_end: cur.internship_end || null, internship_track: cur.internship_track } : {}),
      }).then((r) => r.data)
    },
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${app.name} selected`); setDone(x) },
    onError: (e) => { const x = splitErrors(e, SELECT_FIELDS, 'Could not select the applicant'); setErrs(x.fields); setErr(x.text); if (x.text) toast.error(x.toast); focusFirstError() },
  })
  const rate = cur && RATE_BASES.includes(cur.pay_basis)
  const amount = cur ? (onStructure ? ctcPreview.data?.gross ?? null : numOrNull(rate ? cur.pay_rate : cur.monthly_salary)) : null
  const bandSame = d && ((d.pay_basis === 'monthly' && cur?.pay_basis === 'monthly') || (d.pay_basis === 'daily' && cur?.pay_basis === 'daily'))
  const outOfBand = bandSame && amount !== null && ((d.pay_min && amount < d.pay_min) || (d.pay_max && amount > d.pay_max))
  const field = (k, label, input, hint) => <Field id={`sel-${k}`} label={label} hint={hint} error={errs[k]}>{input}</Field>
  const ep = (k) => invalidProps(`sel-${k}`, errs[k])
  return (
    <Modal title={`Select ${app.name}`} titleId="select-title" onClose={close} testid="select-dialog" wide>
      {done ? (
        <div className="space-y-3" data-testid="select-done">
          <p className="text-sm text-slate-700 flex items-center gap-2"><UserCheck size={16} className="text-emerald-600" aria-hidden="true" /> {app.name} is selected. Their joiner record is ready for the offer.</p>
          {done.band_warning && <p className="text-sm text-amber-800 bg-amber-50 rounded-md p-2" role="status" data-testid="select-band-warning">{done.band_warning}</p>}
          {done.vacancy_filled && <p className="text-sm text-slate-600">Every opening of this vacancy is now filled; it is marked filled.</p>}
          {(done.possible_rejoin || []).length > 0 && (
            <p className="text-sm text-amber-800 bg-amber-50 rounded-md p-2">Possibly worked here before: {done.possible_rejoin.map((p) => `${p.name}${p.employee_code ? ` (#${p.employee_code})` : ''}`).join(', ')}. Link the old record on the joiner page if it is the same person.</p>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={onClose}>Close</button>
            <Link to={`/joiners/${done.candidate.id}`} className="btn-primary" data-testid="select-open-joiner"><ExternalLink size={15} /> Open the Joiner</Link>
          </div>
        </div>
      ) : !cur ? (vac.isError ? <FormError text="Could not load the vacancy." /> : <p className="text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p>) : (
        <form className="space-y-4" noValidate onSubmit={submit}>
          <div className="rounded-lg bg-slate-50 p-3 text-sm text-slate-700 space-y-0.5" data-testid="select-band">
            <p><b>{d.title}</b> <span className="font-mono text-xs text-slate-500" dir="ltr">{d.code}</span>{d.location ? ` · ${d.location}` : ''}</p>
            <p>Pay band: {d.pay_min || d.pay_max || d.pay_target
              ? `${money(d.pay_min, d.currency) || '—'} to ${money(d.pay_max, d.currency) || '—'}${d.pay_target ? `, target ${money(d.pay_target, d.currency)}` : ''} ${PER[d.pay_basis] || ''}`
              : 'not set'}</p>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {field('location_id', 'Site', (
              <select id="sel-location_id" className="input" value={cur.location_id} onChange={set('location_id')} {...ep('location_id')}>
                <option value="">The vacancy's site</option>
                {(sites.data || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            ))}
            {field('joining_date', req('Joining date'), <input id="sel-joining_date" type="date" className="input" min={todayIso()} max={isoDaysFromToday(366)} value={cur.joining_date} onChange={set('joining_date')} data-testid="select-joining" {...ep('joining_date')} />)}
            {field('designation', 'Designation', <input id="sel-designation" className="input" minLength={2} maxLength={100} value={cur.designation} onChange={set('designation')} {...ep('designation')} />)}
            {field('employment_type', 'Employment', (
              <select id="sel-employment_type" className="input" value={cur.employment_type} onChange={set('employment_type')}>
                {['full_time', 'part_time', 'contract', 'intern'].map((k) => <option key={k} value={k}>{EMPLOYMENT[k]}</option>)}
              </select>
            ))}
            {field('shift_id', 'Shift', (
              <select id="sel-shift_id" className="input" value={cur.shift_id} onChange={set('shift_id')} {...ep('shift_id')}>
                <option value="">None</option>
                {(shifts.data || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            ))}
            {field('reporting_manager_id', 'Reporting manager', (
              <select id="sel-reporting_manager_id" className="input" value={cur.reporting_manager_id} onChange={set('reporting_manager_id')} {...ep('reporting_manager_id')}>
                <option value="">None</option>
                {people.map((p) => <option key={p.id} value={p.id}>{p.name}{p.designation ? ` · ${p.designation}` : ''}</option>)}
              </select>
            ))}
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {field('pay_basis', 'Pay basis', (
              <select id="sel-pay_basis" className="input" value={cur.pay_basis} onChange={set('pay_basis')} data-testid="select-pay-basis" {...ep('pay_basis')}>
                {Object.entries(SELECT_PAY).filter(([k]) => cur.employment_type === 'intern' || !['stipend', 'unpaid'].includes(k)).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            ))}
            {cur.pay_basis !== 'unpaid' && (rate
              ? field('pay_rate', ['daily', 'hourly'].includes(cur.pay_basis) ? req(`Rate (${d.currency || ''})`) : `Rate (${d.currency || ''})`, <input id="sel-pay_rate" type="number" min="0" max="1000000" step="any" inputMode="decimal" className="input" value={cur.pay_rate} onChange={set('pay_rate')} data-testid="select-pay" {...ep('pay_rate')} />, cur.pay_basis === 'daily' ? 'a day' : cur.pay_basis === 'hourly' ? 'an hour' : 'a piece')
              : !onStructure && field('monthly_salary', req(`${cur.pay_basis === 'monthly' ? (india ? 'Monthly basic' : 'Monthly salary') : 'Monthly stipend'} (${d.currency || ''})`), <input id="sel-monthly_salary" type="number" min="0" max="10000000" step="any" inputMode="decimal" className="input" value={cur.monthly_salary} onChange={set('monthly_salary')} data-testid="select-pay" {...ep('monthly_salary')} />, cur.pay_basis === 'monthly' && india ? 'Gross = basic + 40 % HRA' : null))}
            {payHr && india && cur.pay_basis === 'monthly' && field('salary_structure_id', 'Salary structure', (
              <select id="sel-salary_structure_id" className="input" value={cur.salary_structure_id} onChange={set('salary_structure_id')} disabled={structures.isLoading} data-testid="select-structure" {...ep('salary_structure_id')}>
                <option value="">{structures.isError ? 'Could not load the structures' : 'None (basic + 40 % HRA)'}</option>
                {(structures.data || []).filter((x) => x.is_active && (x.entity_id == null || siteEntity == null || x.entity_id === siteEntity)).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
            ))}
            {onStructure && field('ctc_annual', req(`CTC a year (${d.currency || ''})`), <input id="sel-ctc_annual" type="number" min="0" max="1000000000" step="any" inputMode="decimal" className="input" value={cur.ctc_annual} onChange={set('ctc_annual')} data-testid="select-ctc" {...ep('ctc_annual')} />)}
          </div>
          {onStructure && Number(ctcAsked) > 0 && (
            <p className={`text-sm rounded-md p-2 ${ctcPreview.isError ? 'text-red-700' : 'bg-slate-50 text-slate-700'}`} role="status" aria-live="polite" data-testid="select-ctc-preview">
              {ctcPreview.isError ? splitErrors(ctcPreview.error, [], 'Could not work out the pay').text
                : ctcPreview.data ? <>Gross <b dir="ltr">{money(ctcPreview.data.gross, d.currency)}</b> a month · CTC <b dir="ltr">{money(ctcPreview.data.ctc_annual, d.currency)}</b> a year</> : 'Working out the pay…'}
            </p>
          )}
          {outOfBand && <p className="text-sm text-amber-800 bg-amber-50 rounded-md p-2" role="status" data-testid="select-out-of-band">This pay is outside the vacancy's band.</p>}
          {cur.employment_type === 'intern' && (
            <div className="grid gap-3 sm:grid-cols-3">
              {field('internship_track', 'Track', (
                <select id="sel-internship_track" className="input" value={cur.internship_track} onChange={set('internship_track')}>
                  <option value="intern">Intern</option><option value="apprentice">Apprentice</option>
                </select>
              ))}
              {field('internship_end', req('Last day'), <input id="sel-internship_end" type="date" className="input" min={cur.joining_date || undefined} value={cur.internship_end} onChange={set('internship_end')} {...ep('internship_end')} />)}
            </div>
          )}
          {field('notes', 'Notes', <textarea id="sel-notes" className="input" rows={2} maxLength={2000} value={cur.notes} onChange={set('notes')} {...ep('notes')} />, 'for the joiner record')}
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={cur.tell} onChange={set('tell')} data-testid="select-tell" /> Tell the candidate they are selected (the offer letter follows)</label>
          {errs.phone && <FormError text={errs.phone} />}
          <FormError text={err} />
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="select-save">{save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : <><UserCheck size={15} /> Select</>}</button>
          </div>
        </form>
      )}
    </Modal>
  )
}

// §70: a rejection's coded reason, with the words required for "other" (recruit_core.check_reason)
export const rejectErrs = (code, reason) => ({
  ...(code ? {} : { reason_code: 'Choose a reason' }),
  ...checkForm({ reason }, { reason: { max: 300, required: code === 'other', requiredText: 'Write why' } }),
})

export function RejectDialog({ app, onClose }) {
  const qc = useQueryClient()
  const codes = useReasonCodes()
  const [code, setCode] = useState('')
  const [reason, setReason] = useState('')
  const [tell, setTell] = useState(true)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const close = () => confirmDiscard(!!reason.trim() || !!code) && onClose()
  const submit = (e) => {
    e.preventDefault()
    const es = rejectErrs(code, reason)
    if (hasErrs(es)) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => api.post(`/api/recruit/interviews/applications/${app.id}/reject`, { reason: reason.trim(), reason_code: code, tell }).then((r) => r.data),
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${app.name}: rejected${x.told ? ', regret letter sent' : ''}`); onClose() },
    onError: (e) => { const x = splitErrors(e, ['reason', 'reason_code'], 'Could not reject the applicant'); setErrs(x.fields); setErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  return (
    <Modal title={`Reject ${app.name}?`} titleId="reject-title" onClose={close} testid="reject-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-600">Interviews still scheduled are cancelled.</p>
        <ReasonField id="rej-code" value={code} codes={codes.data || []} error={errs.reason_code} testid="reject-code"
          onChange={(c) => { setCode(c); setErrs((x) => dropErrs(x, { reason_code: 1, reason: 1 })) }} />
        {codes.isError && <p className="text-xs text-red-700">Could not load the reasons: close and try again.</p>}
        <Field id="rej-reason" label={code === 'other' ? req('Why') : 'Note'} hint={code === 'other' ? 'kept in the record; never sent' : 'optional; kept in the record, never sent'} error={errs.reason}>
          <textarea id="rej-reason" className="input" rows={2} maxLength={300} value={reason} onChange={(e) => { setReason(e.target.value); setErrs((x) => dropErrs(x, { reason: 1 })) }} data-testid="reject-reason" {...invalidProps('rej-reason', errs.reason)} />
        </Field>
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5" checked={tell} onChange={(e) => setTell(e.target.checked)} data-testid="reject-tell" /> <span>Send the Regret Letter <span className="text-slate-500">(e-mail with the letter, or a polite WhatsApp / SMS)</span></span></label>
        <FormError text={err} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn bg-red-600 text-white hover:bg-red-700" disabled={save.isPending} data-testid="reject-save">{save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : 'Reject'}</button>
        </div>
      </form>
    </Modal>
  )
}

/* The pipeline card's extra actions: schedule here, select on the applicant page */
export function BoardInterviewActions({ c, vacancyId }) {
  const [scheduling, setScheduling] = useState(false)
  if (CLOSED_STAGES.includes(c.stage)) return null
  return (
    <>
      <button type="button" className="inline-flex items-center justify-center gap-1 rounded-md border border-slate-200 text-xs text-slate-600 hover:bg-slate-50 min-h-8 px-2"
        onClick={() => setScheduling(true)} aria-label={`Schedule an interview for ${c.name}`} data-testid="app-card-schedule">
        <CalendarPlus size={12} aria-hidden="true" /> Schedule…
      </button>
      <Link to={`/hiring/applicants/${c.applicant_id}?application=${c.id}&act=select`} className="inline-flex items-center justify-center gap-1 rounded-md border border-slate-200 text-xs text-slate-600 hover:bg-slate-50 min-h-8 px-2"
        aria-label={`Select ${c.name}`} data-testid="app-card-select">
        <UserCheck size={12} aria-hidden="true" /> Select…
      </Link>
      {scheduling && <ScheduleDialog app={{ id: c.id, name: c.name, vacancy_id: vacancyId }} onClose={() => setScheduling(false)} />}
    </>
  )
}
