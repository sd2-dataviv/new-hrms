import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CalendarClock, Check, CheckCircle2, ClipboardCheck, ExternalLink, FileText, HeartHandshake, Landmark, Loader2, Mail,
  Megaphone, Package, Pencil, PhoneCall, Plus, Send, Trash2, Upload, Users, X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { money } from '../services/money'
import { useAuth } from '../context/AuthContext'
import { useI18n, fillParts } from '../i18n'
import { checkForm, confirmDiscard, focusFirstError, isoDaysFromToday } from '../services/validate'
import { FieldError, errProps, fmtDay, fmtWhen, todayIso } from './journeyCommon'
import { FormError, splitErrors } from './expenseCommon'
import { Modal } from './salaryCommon'
import { Field } from './hiringCommon'
import { meetingWhen } from './exitCommon'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'

/* §80 (phase 14): the SOP's offboarding details on the exit screens.
 *   HR (pages/Exits.jsx): the pension administrator's notice, the separation checklist (e-sign), the fixed asset
 *   notice, the redundancy meetings and counselling, final documents by e-mail, a death's notice and nominee split,
 *   an absence's confirmations, the exit interview form and counselling in Exit Settings
 *   The person (pages/MyExit.jsx): HR's interview form, the counselling information, the meetings, the checklist */

const READY = ['approved', 'completed']
const PERSONAL = (kind) => !['death', 'absconding'].includes(kind)
const btn = 'min-h-11 sm:min-h-0 justify-center'

function useExitApply(id) {
  const qc = useQueryClient()
  return (data) => {
    if (data?.id) qc.setQueryData(['exit', String(id)], data)
    for (const key of [['exit', String(id)], ['exits'], ['journeys'], ['journey'], ['exit-alerts'], ['my-exit']]) {
      qc.invalidateQueries({ queryKey: key })
    }
  }
}

function usePayHR() {
  const { can, meChecked } = useAuth()
  return !meChecked || can('payroll.read.all')          // the server checks the pay area again
}

function Card({ id, icon: Icon, title, children, testid }) {
  return (
    <section className="card p-4 space-y-3" data-testid={testid} aria-labelledby={id}>
      <h2 id={id} className="section-title mb-0 flex items-center gap-2"><Icon size={16} className="text-brand-600" aria-hidden="true" /> {title}</h2>
      {children}
    </section>
  )
}

function Busy({ on, icon: Icon }) {
  return on ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Icon size={15} aria-hidden="true" />
}

/* ─────────────────────────────────────────────────────────────── D11 the pension administrator's notice */

export function PensionNotice({ x, labels }) {
  const apply = useExitApply(x.id)
  const payHR = usePayHR()
  const types = labels?.member_exit_types || {}
  const p = x.pension
  const [type, setType] = useState(p?.type || x.member_exit_type || 'resignation')
  const [plan, setPlan] = useState(p?.plan_number || '')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const make = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/pension-notice`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); setErrors({}); setError(''); toast.success('Pension notice made: a draft for you to send') },
    onError: (e) => {
      const r = splitErrors(e, ['member_type', 'plan_number'], 'Could not make the pension notice')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
    },
  })
  if (!READY.includes(x.status) || !x.last_day) return null
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ plan_number: plan }, { plan_number: { max: 60, label: 'Plan number' } })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    make.mutate({ member_type: type, plan_number: plan.trim() || null })
  }
  return (
    <Card id="p14-exit-pension-title" icon={Landmark} title="Pension Exit Notice" testid="p14-exit-pension">
      <p className="text-xs text-slate-500">The notification of member exit for the pension administrator. Kept as your draft under their documents to send; the person does not see it.</p>
      {p && (
        <p className="text-sm text-slate-800" data-testid="p14-exit-pension-due">
          Made {fmtDay(p.made_on)} ({types[p.type] || p.type}). The administrator's statement is due <b className="font-semibold">{fmtDay(p.statement_due)}</b> ({p.days} working days); the step reminds its owner.
        </p>
      )}
      {!payHR ? <p className="text-xs text-amber-800" data-testid="p14-exit-pension-pay">Made by HR with pay access (it shows the contributions).</p> : (
        <form className="space-y-3" onSubmit={submit} noValidate>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-1 gap-3">
            <Field id="p14-exit-pension-type" label="Type of Exit" error={errors.member_type}>
              <select id="p14-exit-pension-type" className="input min-h-11 sm:min-h-0" value={type} disabled={make.isPending}
                data-testid="p14-exit-pension-type" onChange={(e) => { setType(e.target.value); setErrors((er) => ({ ...er, member_type: undefined })) }}
                {...errProps('p14-exit-pension-type', errors.member_type)}>
                {Object.entries(types).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </Field>
            <Field id="p14-exit-pension-plan" label="Plan Number" hint="optional" error={errors.plan_number}>
              <input id="p14-exit-pension-plan" className="input min-h-11 sm:min-h-0" maxLength={60} value={plan} disabled={make.isPending}
                data-testid="p14-exit-pension-plan" onChange={(e) => { setPlan(e.target.value); setErrors((er) => ({ ...er, plan_number: undefined })) }}
                {...errProps('p14-exit-pension-plan', errors.plan_number)} />
            </Field>
          </div>
          <FormError text={error} testid="p14-exit-pension-error" />
          <button type="submit" className={`${p ? 'btn-secondary' : 'btn-primary'} ${btn} w-full sm:w-auto`} disabled={make.isPending} data-testid="p14-exit-pension-make">
            <Busy on={make.isPending} icon={FileText} /> {make.isPending ? 'Making…' : p ? 'Make It Again' : 'Make Pension Notice'}
          </button>
        </form>
      )}
    </Card>
  )
}

/* ─────────────────────────────────────────────────────────────── D13 the separation checklist */

const SIGN_STATE = { sent: 'Waiting for their signature', partly_signed: 'Waiting for their signature', completed: 'Signed',
  declined: 'Declined', expired: 'Expired: send it again', cancelled: 'Cancelled' }

export function SeparationChecklist({ x }) {
  const apply = useExitApply(x.id)
  const [error, setError] = useState('')
  const ch = x.checklist
  const send = useMutation({
    mutationFn: () => api.post(`/api/exits/${x.id}/checklist`).then((r) => r.data),
    onSuccess: (data) => { apply(data); setError(''); toast.success('Checklist sent: they sign it under My Documents') },
    onError: (e) => { const text = errorText(e, 'Could not send the checklist'); setError(text); toast.error(text) },
  })
  if (!PERSONAL(x.kind) || !READY.includes(x.status)) return null
  const open = x.status === 'approved'
  return (
    <Card id="p14-exit-checklist-title" icon={ClipboardCheck} title="Separation Checklist" testid="p14-exit-checklist">
      <p className="text-xs text-slate-500">The items they returned (from the assets register) and the clearance steps with their dates. They sign it in the app; the signed copy is kept here and in their documents.</p>
      {ch && (
        <div className="text-sm text-slate-800 space-y-1" data-testid="p14-exit-checklist-state">
          <p><span className={`chip ${ch.status === 'completed' ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'}`}>{SIGN_STATE[ch.status] || ch.status}</span>
            {ch.sent_at && <span className="ms-2 text-xs text-slate-500">Sent {fmtWhen(ch.sent_at)}</span>}</p>
          {ch.signed_at && <p className="text-xs text-emerald-700" data-testid="p14-exit-checklist-signed">Signed {fmtWhen(ch.signed_at)}{ch.document_id ? ` · document #${ch.document_id}` : ''}</p>}
          {ch.request_id && (
            <Link to={`/agreements/${ch.request_id}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" data-testid="p14-exit-checklist-link">
              <ExternalLink size={14} aria-hidden="true" /> Open It Under Agreements
            </Link>
          )}
        </div>
      )}
      {x.hidden && <p id="p14-exit-checklist-hidden" className="text-xs text-amber-800">Release the exit first: the person signs it.</p>}
      {open && (
        <button type="button" className={`${ch ? 'btn-secondary' : 'btn-primary'} ${btn} w-full sm:w-auto`} disabled={send.isPending || !!x.hidden}
          aria-describedby={x.hidden ? 'p14-exit-checklist-hidden' : undefined} onClick={() => send.mutate()} data-testid="p14-exit-checklist-send">
          <Busy on={send.isPending} icon={Send} /> {send.isPending ? 'Sending…' : ch ? 'Send a New One' : 'Send for Signature'}
        </button>
      )}
      {ch && open && ch.status !== 'completed' && <p className="text-xs text-slate-500">A new one cancels the one still waiting.</p>}
      <FormError text={error} testid="p14-exit-checklist-error" />
    </Card>
  )
}

/* ─────────────────────────────────────────────────────────────── D17 the fixed asset transfer notice */

export function FixedAssetNotice({ x }) {
  const apply = useExitApply(x.id)
  const [error, setError] = useState('')
  const made = x.letters?.fixed_asset_notice
  const make = useMutation({
    mutationFn: () => api.post(`/api/exits/${x.id}/fixed-asset-notice`).then((r) => r.data),
    onSuccess: (data) => { apply(data); setError(''); toast.success('Fixed asset notice made and Finance told') },
    onError: (e) => { const text = errorText(e, 'Could not make the notice'); setError(text); toast.error(text) },
  })
  if (!READY.includes(x.status)) return null
  return (
    <Card id="p14-exit-assets-title" icon={Package} title="Fixed Asset Transfer Notice" testid="p14-exit-fixed-asset">
      <p className="text-xs text-slate-500">For Finance: each company asset returned (tag, item, serial, condition, date) and what is still held. The Finance step is marked done and its owner gets the notice by e-mail.</p>
      {made && <p className="text-sm text-emerald-700 flex items-center gap-1.5" data-testid="p14-exit-fixed-asset-made"><CheckCircle2 size={15} aria-hidden="true" /> Made (#{made}), a draft under their documents</p>}
      {x.hidden && <p id="p14-exit-fa-hidden" className="text-xs text-amber-800">Release the exit before telling Finance.</p>}
      <button type="button" className={`${made ? 'btn-secondary' : 'btn-primary'} ${btn} w-full sm:w-auto`} disabled={make.isPending || !!x.hidden}
        aria-describedby={x.hidden ? 'p14-exit-fa-hidden' : undefined} onClick={() => make.mutate()} data-testid="p14-exit-fixed-asset-make">
        <Busy on={make.isPending} icon={FileText} /> {make.isPending ? 'Making…' : made ? 'Make It Again' : 'Make and Send to Finance'}
      </button>
      <FormError text={error} testid="p14-exit-fixed-asset-error" />
    </Card>
  )
}

/* ─────────────────────────────────────────────────────────────── D15 the redundancy meetings, counselling */

const toMeet = (m) => ({ at: m?.at ? String(m.at).slice(0, 16) : '', minutes: String(m?.minutes ?? 30), place: m?.place || '', note: m?.note || '' })

function MeetingRow({ x, which, title, hint, blockedText }) {
  const apply = useExitApply(x.id)
  const m = x.meetings?.[which]
  const [editing, setEditing] = useState(!m?.at)
  const [f, setF] = useState(() => toMeet(m))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const id = `p14-exit-meeting-${which}`
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/exits/${x.id}/meetings/${which}`, body).then((r) => r.data),
    onSuccess: (data, body) => { apply(data); setEditing(false); setError(''); toast.success(body.send ? 'Meeting saved and the invite sent' : 'Meeting saved') },
    onError: (e) => {
      const r = splitErrors(e, ['at', 'minutes', 'place', 'note'], 'Could not save the meeting')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const set = (k) => (e) => { setF((o) => ({ ...o, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const go = (send) => {
    const errs = checkForm(f, {
      at: { required: true, requiredText: 'Pick the date and time.', minDate: todayIso(), maxDate: isoDaysFromToday(365), minDateText: 'From today to a year ahead', maxDateText: 'From today to a year ahead' },
      minutes: { required: true, requiredText: '10 to 240 minutes', number: true, integer: true, minNum: 10, maxNum: 240 },
      place: { max: 120, label: 'Place' }, note: { max: 300, label: 'Note' },
    })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({ at: f.at, minutes: Number(f.minutes), place: f.place.trim() || null, note: f.note.trim() || null, send })
  }
  const open = x.status === 'approved'
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={id}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        {m?.at && <span className={`text-xs ${m.sent_at ? 'text-emerald-700' : 'text-slate-500'}`} data-testid={`${id}-sent`}>{m.sent_at ? `Invite sent ${fmtWhen(m.sent_at)}` : 'Not sent yet'}</span>}
      </div>
      <p className="text-xs text-slate-500">{hint}</p>
      {blockedText ? <p className="text-xs text-amber-800" data-testid={`${id}-blocked`}>{blockedText}</p> : !editing && m?.at ? (
        <div className="space-y-2">
          <p className="text-sm text-slate-900" data-testid={`${id}-when`}>{meetingWhen(m.at)} · {m.minutes} min{m.place ? ` · ${m.place}` : ''}</p>
          {m.note && <p className="text-sm text-slate-600 whitespace-pre-line [overflow-wrap:anywhere]">{m.note}</p>}
          {open && (
            <div className="flex flex-col sm:flex-row gap-2">
              <button type="button" className={`btn-secondary ${btn}`} onClick={() => { setF(toMeet(m)); setErrors({}); setError(''); setEditing(true) }} data-testid={`${id}-edit`}>
                <Pencil size={15} aria-hidden="true" /> Change
              </button>
              <button type="button" className={`btn-primary ${btn}`} disabled={save.isPending || !!x.hidden} onClick={() => save.mutate({ ...toMeet(m), minutes: Number(m.minutes), place: m.place || null, note: m.note || null, send: true })}
                data-testid={`${id}-resend`}><Busy on={save.isPending} icon={Send} /> {m.sent_at ? 'Send Again' : 'Send Invite'}</button>
            </div>
          )}
        </div>
      ) : open ? (
        <form className="space-y-2" noValidate onSubmit={(e) => { e.preventDefault(); go(false) }}>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <Field id={`${id}-at`} label="Date and Time" required error={errors.at}>
              <input id={`${id}-at`} type="datetime-local" className="input min-h-11 sm:min-h-0" value={f.at} disabled={save.isPending}
                min={`${todayIso()}T00:00`} max={`${isoDaysFromToday(365)}T23:59`} data-testid={`${id}-at`} onChange={set('at')} {...errProps(`${id}-at`, errors.at)} />
            </Field>
            <Field id={`${id}-minutes`} label="Minutes" required error={errors.minutes}>
              <input id={`${id}-minutes`} type="number" inputMode="numeric" min={10} max={240} step={5} className="input min-h-11 sm:min-h-0" dir="ltr"
                value={f.minutes} disabled={save.isPending} data-testid={`${id}-minutes`} onChange={set('minutes')} {...errProps(`${id}-minutes`, errors.minutes)} />
            </Field>
          </div>
          <Field id={`${id}-place`} label="Place" hint="optional" error={errors.place}>
            <input id={`${id}-place`} className="input min-h-11 sm:min-h-0" maxLength={120} value={f.place} disabled={save.isPending}
              data-testid={`${id}-place`} onChange={set('place')} {...errProps(`${id}-place`, errors.place)} />
          </Field>
          <Field id={`${id}-note`} label="Note to Them" hint="optional" error={errors.note}>
            <textarea id={`${id}-note`} rows={2} className="input" maxLength={300} value={f.note} disabled={save.isPending}
              data-testid={`${id}-note`} onChange={set('note')} {...errProps(`${id}-note`, errors.note)} />
          </Field>
          <FormError text={error} testid={`${id}-error`} />
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            {m?.at && <button type="button" className={`btn-secondary ${btn}`} onClick={() => setEditing(false)} disabled={save.isPending}>Cancel</button>}
            <button type="submit" className={`btn-secondary ${btn}`} disabled={save.isPending} data-testid={`${id}-save`}><Check size={15} aria-hidden="true" /> Save</button>
            <button type="button" className={`btn-primary ${btn}`} disabled={save.isPending || !!x.hidden} onClick={() => go(true)} data-testid={`${id}-send`}>
              <Busy on={save.isPending} icon={Send} /> Save & Send Invite
            </button>
          </div>
        </form>
      ) : <p className="text-sm text-slate-500">Not set.</p>}
    </div>
  )
}

export function RedundancyMeetings({ x }) {
  if (x.kind !== 'redundancy' || !READY.includes(x.status)) return null
  const manager = x.meetings?.manager
  return (
    <Card id="p14-exit-meetings-title" icon={CalendarClock} title="Redundancy Meetings" testid="p14-exit-meetings">
      <p className="text-xs text-slate-500">The manager tells the person first; HR's meeting comes after it. Each invite goes by e-mail to the person and the one who holds it.</p>
      {x.hidden && <p className="text-xs text-amber-800">You can plan them now; the invites go once the exit is released.</p>}
      <MeetingRow x={x} which="manager" title="1. Meeting With the Manager" hint={x.manager?.name ? `Held by ${x.manager.name}.` : 'Held by their manager.'} />
      <MeetingRow x={x} which="hr" title="2. Meeting With HR" hint="The redundancy package and the documents to come."
        blockedText={manager?.at ? '' : "Set the manager's meeting first."} />
    </Card>
  )
}

export function Counselling({ x }) {
  const apply = useExitApply(x.id)
  const [error, setError] = useState('')
  const c = x.counselling
  const share = useMutation({
    mutationFn: () => api.post(`/api/exits/${x.id}/counselling`).then((r) => r.data),
    onSuccess: (data) => { apply(data); setError(''); toast.success('Shared with them: it is in their documents') },
    onError: (e) => { const text = errorText(e, 'Could not share it'); setError(text); toast.error(text) },
  })
  if (!PERSONAL(x.kind) || !READY.includes(x.status) || (x.kind !== 'redundancy' && x.kind !== 'retirement' && !c)) return null
  return (
    <Card id="p14-exit-counselling-title" icon={HeartHandshake} title="Counselling and Support" testid="p14-exit-counselling">
      <p className="text-xs text-slate-500">The counselling and financial advice information from Exit Settings, as a document in their documents and on their exit page. A redundancy gets it when the exit opens.</p>
      {c ? <p className="text-sm text-emerald-700 flex items-center gap-1.5" data-testid="p14-exit-counselling-shared"><CheckCircle2 size={15} aria-hidden="true" /> Shared {fmtWhen(c.at)}{c.file ? ` (with ${c.file})` : ''}</p>
        : <p className="text-sm text-slate-600" data-testid="p14-exit-counselling-none">Not shared yet.</p>}
      {!x.counselling_ready && <p id="p14-exit-counselling-hint" className="text-xs text-amber-800" data-testid="p14-exit-counselling-hint">Write the text or add a file under Exit Settings → Counselling and Support first.</p>}
      {x.hidden && <p className="text-xs text-amber-800">Release the exit first.</p>}
      <button type="button" className={`${c ? 'btn-secondary' : 'btn-primary'} ${btn} w-full sm:w-auto`} disabled={share.isPending || !x.counselling_ready || !!x.hidden}
        aria-describedby={!x.counselling_ready ? 'p14-exit-counselling-hint' : undefined} onClick={() => share.mutate()} data-testid="p14-exit-counselling-share">
        <Busy on={share.isPending} icon={Send} /> {share.isPending ? 'Sharing…' : c ? 'Share Again' : 'Share With Them'}
      </button>
      <FormError text={error} testid="p14-exit-counselling-error" />
    </Card>
  )
}

/* ─────────────────────────────────────────────────────────────── D16 e-mail, a death's notice and nominees */

export function EmailDocuments({ x }) {
  const apply = useExitApply(x.id)
  const [to, setTo] = useState(x.default_email || '')
  const [err, setErr] = useState('')
  const [error, setError] = useState('')
  const sent = x.emailed
  const send = useMutation({
    mutationFn: (body) => api.post(`/api/exits/${x.id}/email-documents`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); setError(''); toast.success('Final documents e-mailed') },
    onError: (e) => {
      const r = splitErrors(e, ['to'], 'Could not e-mail the documents')
      setErr(r.fields.to || '')
      setError(r.text)
      toast.error(r.toast)
    },
  })
  if (!['absconding', 'death'].includes(x.kind) || !READY.includes(x.status)) return null
  const submit = (e) => {
    e.preventDefault()
    const m = checkForm({ to }, { to: { required: true, requiredText: 'The e-mail address to send them to.', pattern: 'email', max: 120 } }).to
    setErr(m || '')
    setError('')
    if (m) { focusFirstError(); return }
    send.mutate({ to: to.trim() })
  }
  return (
    <Card id="p14-exit-email-title" icon={Mail} title="E-mail Final Documents" testid="p14-exit-email">
      <p className="text-xs text-slate-500">{x.kind === 'death' ? 'The final documents to the next of kin by e-mail, as well as by hand or post.' : 'The final documents to the e-mail address on file, as well as posting them.'} Their published exit documents go as attachments.</p>
      {sent && <p className="text-sm text-emerald-700 [overflow-wrap:anywhere]" data-testid="p14-exit-email-sent">E-mailed {fmtWhen(sent.at)} to <bdi dir="ltr">{sent.to}</bdi>: {(sent.names || []).join(', ')}</p>}
      <form className="space-y-2" noValidate onSubmit={submit}>
        <Field id="p14-exit-email-to" label="Send To" required error={err}>
          <input id="p14-exit-email-to" type="email" dir="ltr" className="input min-h-11 sm:min-h-0" maxLength={120} value={to} disabled={send.isPending}
            data-testid="p14-exit-email-to" onChange={(e) => { setTo(e.target.value); setErr('') }} {...errProps('p14-exit-email-to', err)} />
        </Field>
        <FormError text={error} testid="p14-exit-email-error" />
        <button type="submit" className={`${sent ? 'btn-secondary' : 'btn-primary'} ${btn} w-full sm:w-auto`} disabled={send.isPending || !!x.hidden} data-testid="p14-exit-email-send">
          <Busy on={send.isPending} icon={Mail} /> {send.isPending ? 'Sending…' : sent ? 'Send Again' : 'E-mail the Documents'}
        </button>
      </form>
    </Card>
  )
}

export function DeathNotice({ x }) {
  const apply = useExitApply(x.id)
  const [error, setError] = useState('')
  const done = x.notice_emailed
  const show = useMutation({
    mutationFn: () => api.post(`/api/exits/${x.id}/death-notice/show`).then((r) => r.data),
    onSuccess: (data) => { apply(data); setError(''); toast.success('The notice is in the feed') },
    onError: (e) => { const text = errorText(e, 'Could not show the notice'); setError(text); toast.error(text) },
  })
  if (x.kind !== 'death' || !x.letters?.notice_post || !READY.includes(x.status)) return null
  return (
    <Card id="p14-exit-notice-title" icon={Megaphone} title="All-Staff Notice" testid="p14-exit-notice">
      <p className="text-xs text-slate-500">Edit the announcement in the feed first. When the family agrees, show it: it goes to the feed and by e-mail to all active staff it reaches.</p>
      {done && (
        <p className={`text-sm ${done.email_off ? 'text-amber-800' : 'text-emerald-700'}`} data-testid="p14-exit-notice-state">
          {done.email_off ? 'Shown in the feed. E-mail is not set up, so it was not e-mailed: set it up and show it again.' : `Shown and e-mailed to ${done.count} ${done.count === 1 ? 'person' : 'people'} ${fmtWhen(done.at)}.`}
        </p>
      )}
      <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
        <Link to={`/feed?post=${x.letters.notice_post}`} className={`btn-secondary ${btn}`} data-testid="p14-exit-notice-edit"><Pencil size={15} aria-hidden="true" /> Edit in the Feed</Link>
        {(!done || done.email_off) && (
          <button type="button" className={`btn-primary ${btn}`} disabled={show.isPending} onClick={() => show.mutate()} data-testid="p14-exit-notice-show">
            <Busy on={show.isPending} icon={Megaphone} /> {show.isPending ? 'Showing…' : 'Show and E-mail Staff'}
          </button>
        )}
      </div>
      <FormError text={error} testid="p14-exit-notice-error" />
    </Card>
  )
}

const blankRow = () => ({ name: '', relation: '', share: '' })

export function NomineeSplit({ x }) {
  const apply = useExitApply(x.id)
  const payHR = usePayHR()
  const n = x.nominees
  const [rows, setRows] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/exits/${x.id}/payee-split`, body).then((r) => r.data),
    onSuccess: (data, body) => { apply(data); setRows(null); setErrors({}); setError(''); toast.success(body.nominees.length ? 'The F&F is split among the nominees' : 'The F&F goes to the next of kin') },
    onError: (e) => {
      const r = splitErrors(e, (k) => k.startsWith('nominees'), 'Could not save the split')
      setErrors(r.fields)
      setError(r.fields.nominees || r.text)
      toast.error(r.toast)
    },
  })
  if (x.kind !== 'death' || !n) return null
  const split = n.split || []
  const draft = n.settlement_status === 'draft'
  const cur = x.settlement_summary?.currency
  const total = rows ? rows.reduce((s, r) => s + (Number(r.share) || 0), 0) : 0
  const edit = (from) => { setRows((from.length ? from : [blankRow()]).map((r) => ({ name: r.name || '', relation: r.relation || '', share: String(r.share ?? '') }))); setErrors({}); setError('') }
  const setCell = (i, k, v) => { setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r))); setErrors((er) => ({ ...er, [`nominees.${i}.${k}`]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    rows.forEach((r, i) => {
      if (r.name.trim().length < 2) errs[`nominees.${i}.name`] = "The nominee's name"
      const s = Number(r.share)
      if (!(s > 0 && s <= 100)) errs[`nominees.${i}.share`] = 'More than 0, up to 100'
    })
    setErrors(errs)
    if (Math.abs(total - 100) > 0.01) setError(`The shares add up to ${total} %; they must add up to 100 %`)
    else setError('')
    if (Object.keys(errs).length || Math.abs(total - 100) > 0.01) { focusFirstError(); return }
    save.mutate({ nominees: rows.map((r) => ({ name: r.name.trim(), relation: r.relation.trim(), share: Number(r.share) })) })
  }
  return (
    <Card id="p14-exit-split-title" icon={Users} title="Paid to the Nominees" testid="p14-exit-split">
      <p className="text-xs text-slate-500">The F&F can be split among the nominees from pre-boarding by their shares, one payee line each; otherwise it is paid to the next of kin.</p>
      {split.length > 0 ? (
        <ul className="divide-y divide-slate-100 text-sm" data-testid="p14-exit-split-lines">
          {split.map((r, i) => (
            <li key={`${r.name}-${i}`} className="py-1.5 flex flex-wrap items-baseline gap-x-3" data-testid={`p14-exit-split-line-${i}`}>
              <span className="font-medium text-slate-900 me-auto min-w-0 [overflow-wrap:anywhere]">{r.name}{r.relation ? ` (${r.relation})` : ''}</span>
              <span className="tabular-nums text-slate-600">{r.share} %</span>
              {r.amount != null && <span className="tabular-nums font-medium text-slate-900" dir="ltr">{money(r.amount, cur)}</span>}
            </li>
          ))}
        </ul>
      ) : <p className="text-sm text-slate-600" data-testid="p14-exit-split-none">Paid to the next of kin.</p>}
      {!x.settlement_id ? <p className="text-xs text-slate-500">Make the F&F first.</p> : !draft ? (
        <p className="text-xs text-slate-500">The F&F is {n.settlement_status}: the split is fixed.</p>
      ) : !payHR ? <p className="text-xs text-amber-800">Changed by HR with pay access.</p> : rows ? (
        <form className="space-y-2" noValidate onSubmit={submit} data-testid="p14-exit-split-form">
          {rows.map((r, i) => (
            <fieldset key={i} className="grid grid-cols-1 sm:grid-cols-[1fr_8rem_6rem_auto] gap-2 items-start">
              <legend className="sr-only">Nominee {i + 1}</legend>
              <Field id={`p14-exit-split-name-${i}`} label="Name" required error={errors[`nominees.${i}.name`]}>
                <input id={`p14-exit-split-name-${i}`} className="input min-h-11 sm:min-h-0" maxLength={120} value={r.name} data-testid={`p14-exit-split-name-${i}`}
                  onChange={(e) => setCell(i, 'name', e.target.value)} {...errProps(`p14-exit-split-name-${i}`, errors[`nominees.${i}.name`])} />
              </Field>
              <Field id={`p14-exit-split-relation-${i}`} label="Relation" error={errors[`nominees.${i}.relation`]}>
                <input id={`p14-exit-split-relation-${i}`} className="input min-h-11 sm:min-h-0" maxLength={60} value={r.relation}
                  onChange={(e) => setCell(i, 'relation', e.target.value)} {...errProps(`p14-exit-split-relation-${i}`, errors[`nominees.${i}.relation`])} />
              </Field>
              <Field id={`p14-exit-split-share-${i}`} label="Share %" required error={errors[`nominees.${i}.share`]}>
                <input id={`p14-exit-split-share-${i}`} type="number" inputMode="decimal" min={0} max={100} step="any" dir="ltr" className="input min-h-11 sm:min-h-0" value={r.share}
                  data-testid={`p14-exit-split-share-${i}`} onChange={(e) => setCell(i, 'share', e.target.value)} {...errProps(`p14-exit-split-share-${i}`, errors[`nominees.${i}.share`])} />
              </Field>
              <button type="button" className="btn-icon sm:mt-6" onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))} disabled={rows.length === 1}
                aria-label={`Remove nominee ${i + 1}`} title={`Remove nominee ${i + 1}`}><Trash2 size={15} aria-hidden="true" /></button>
            </fieldset>
          ))}
          <p className={`text-xs tabular-nums ${Math.abs(total - 100) > 0.01 ? 'text-amber-800' : 'text-emerald-700'}`} data-testid="p14-exit-split-total">Total {total} %</p>
          <FormError text={error} testid="p14-exit-split-error" />
          <div className="flex flex-col-reverse sm:flex-row sm:flex-wrap sm:justify-end gap-2">
            <button type="button" className={`btn-secondary ${btn}`} onClick={() => setRows(null)} disabled={save.isPending}>Cancel</button>
            {rows.length < 5 && <button type="button" className={`btn-secondary ${btn}`} onClick={() => setRows((rs) => [...rs, blankRow()])} data-testid="p14-exit-split-add"><Plus size={15} aria-hidden="true" /> Add Nominee</button>}
            <button type="submit" className={`btn-primary ${btn}`} disabled={save.isPending} data-testid="p14-exit-split-save"><Busy on={save.isPending} icon={Check} /> Save Split</button>
          </div>
        </form>
      ) : (
        <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
          {n.on_file?.length > 0 && !split.length && (
            <button type="button" className={`btn-primary ${btn}`} onClick={() => edit(n.on_file)} data-testid="p14-exit-split-start">
              <Users size={15} aria-hidden="true" /> Split by the {n.on_file.length} Nominees on File
            </button>
          )}
          <button type="button" className={`btn-secondary ${btn}`} onClick={() => edit(split.length ? split : [])} data-testid="p14-exit-split-edit">
            <Pencil size={15} aria-hidden="true" /> {split.length ? 'Change the Split' : 'Enter Nominees'}
          </button>
          {split.length > 0 && (
            <button type="button" className={`btn-secondary ${btn}`} disabled={save.isPending} onClick={() => save.mutate({ nominees: [] })} data-testid="p14-exit-split-clear">
              <X size={15} aria-hidden="true" /> Pay the Next of Kin Instead
            </button>
          )}
        </div>
      )}
      {!rows && <FormError text={error} testid="p14-exit-split-error" />}
    </Card>
  )
}

/* ─────────────────────────────────────────────────────────────── D16 an absence confirmed before the exit */

const WHO = { manager: 'Manager', kin: 'Next of Kin' }
const HOW = { phone: 'Phone call', email: 'E-mail', in_person: 'In person', message: 'Message (WhatsApp or SMS)', letter: 'Letter', other: 'Other' }
const confirmText = (c, how) => `${c.name}${c.relation ? ` (${c.relation})` : ''}, ${(how || HOW)[c.how] || c.how}, ${meetingWhen(c.at)}`   // as typed (site time)

function ConfirmForm({ a, who, onClose }) {
  const qc = useQueryClient()
  const e = a.employee || {}
  const kin = e.emergency_contact || {}
  const start = who === 'manager' ? { name: e.manager?.name || '', relation: '' } : { name: kin.name || '', relation: kin.relation || '' }
  const [f, setF] = useState({ ...start, at: `${todayIso()}T${new Date().toTimeString().slice(0, 5)}`, how: 'phone', note: '' })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = f.note || f.name !== start.name
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/exits/alerts/${a.id}/confirmations/${who}`, body).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['exit-alerts'] }); toast.success(`${WHO[who]}'s confirmation recorded`); onClose() },
    onError: (er) => {
      const r = splitErrors(er, ['name', 'relation', 'at', 'how', 'note'], 'Could not record it')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const set = (k) => (ev) => { setF((o) => ({ ...o, [k]: ev.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const submit = (ev) => {
    ev.preventDefault()
    const errs = checkForm(f, {
      name: { required: true, requiredText: 'Who confirmed it.', min: 2, max: 120 },
      relation: { max: 60, label: 'Relation' },
      at: { required: true, requiredText: 'When they confirmed it.', maxDate: todayIso(), maxDateText: "Can't be in the future" },
      note: { max: 300, label: 'Note' },
    })
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({ name: f.name.trim(), relation: f.relation.trim() || null, at: f.at, how: f.how, note: f.note.trim() || null })
  }
  const shut = () => { if (!save.isPending && confirmDiscard(dirty)) onClose() }
  const id = 'p14-exit-confirm'
  return (
    <Modal title={`${WHO[who]}'s Confirmation`} subtitle={e.name} onClose={shut} testid={`${id}-modal`}>
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-700">{who === 'manager' ? 'The manager confirms they have not come to work or been in touch.' : 'The next of kin confirms they have not heard from them either.'}</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field id={`${id}-name`} label="Who Confirmed It" required error={errors.name}>
            <input id={`${id}-name`} className="input min-h-11 sm:min-h-0" maxLength={120} value={f.name} disabled={save.isPending} data-testid={`${id}-name`}
              onChange={set('name')} {...errProps(`${id}-name`, errors.name)} />
          </Field>
          {who === 'kin' && (
            <Field id={`${id}-relation`} label="Relation" hint="optional" error={errors.relation}>
              <input id={`${id}-relation`} className="input min-h-11 sm:min-h-0" maxLength={60} value={f.relation} disabled={save.isPending} data-testid={`${id}-relation`}
                onChange={set('relation')} {...errProps(`${id}-relation`, errors.relation)} />
            </Field>
          )}
          <Field id={`${id}-at`} label="When" required error={errors.at}>
            <input id={`${id}-at`} type="datetime-local" className="input min-h-11 sm:min-h-0" value={f.at} max={`${todayIso()}T23:59`} disabled={save.isPending}
              data-testid={`${id}-at`} onChange={set('at')} {...errProps(`${id}-at`, errors.at)} />
          </Field>
          <Field id={`${id}-how`} label="How" required error={errors.how}>
            <select id={`${id}-how`} className="input min-h-11 sm:min-h-0" value={f.how} disabled={save.isPending} data-testid={`${id}-how`}
              onChange={set('how')} {...errProps(`${id}-how`, errors.how)}>
              {Object.entries(HOW).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
        </div>
        <Field id={`${id}-note`} label="Note" hint="optional" error={errors.note}>
          <input id={`${id}-note`} className="input min-h-11 sm:min-h-0" maxLength={300} value={f.note} disabled={save.isPending} data-testid={`${id}-note`}
            onChange={set('note')} {...errProps(`${id}-note`, errors.note)} />
        </Field>
        <FormError text={error} testid={`${id}-error`} />
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className={`btn-secondary ${btn}`} onClick={shut} disabled={save.isPending}>Cancel</button>
          <button type="submit" className={`btn-primary ${btn}`} disabled={save.isPending} data-testid={`${id}-save`}><Busy on={save.isPending} icon={Check} /> Record</button>
        </div>
      </form>
    </Modal>
  )
}

// On an open absence alert: the two confirmations HR records before starting the exit
export function AlertConfirmations({ a }) {
  const [asking, setAsking] = useState(null)
  if (a.kind !== 'abandonment') return null
  const c = a.confirmations || {}
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2 space-y-1.5" data-testid={`p14-exit-confirms-${a.id}`}>
      {Object.keys(WHO).map((who) => (
        <div key={who} className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
          <span className="font-medium text-slate-700">{WHO[who]}:</span>
          {c[who] ? (
            <span className="text-emerald-700 min-w-0 [overflow-wrap:anywhere]" data-testid={`p14-exit-confirm-${who}-${a.id}-done`}><CheckCircle2 size={12} className="inline me-1" aria-hidden="true" />{confirmText(c[who])}</span>
          ) : <span className="text-amber-800">not confirmed yet</span>}
          {a.status === 'open' && (
            <button type="button" className="inline-flex items-center gap-1 font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={() => setAsking(who)}
              data-testid={`p14-exit-confirm-${who}-${a.id}`}><PhoneCall size={12} aria-hidden="true" /> {c[who] ? 'Change' : 'Record'}</button>
          )}
        </div>
      ))}
      {asking && <ConfirmForm a={a} who={asking} onClose={() => setAsking(null)} />}
    </div>
  )
}

export const confirmationsDone = (a) => a.kind !== 'abandonment' || Object.keys(WHO).every((w) => a.confirmations?.[w])

// On the absconding exit: what was confirmed before it started
export function AbandonmentConfirmations({ x, labels }) {
  const c = x.alert?.confirmations
  if (x.kind !== 'absconding' || !c || !Object.keys(c).length) return null
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm space-y-1" data-testid="p14-exit-abandon-confirms">
      <p className="text-xs text-slate-500">Confirmed Before the Exit</p>
      {Object.keys(WHO).filter((w) => c[w]).map((w) => (
        <p key={w} className="text-slate-800 [overflow-wrap:anywhere]"><span className="font-medium">{WHO[w]}:</span> {confirmText(c[w], labels?.confirm_how)}{c[w].note ? `: “${c[w].note}”` : ''}</p>
      ))}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── D12 HR: the form's answers and totals */

export function FormAnswers({ iv }) {
  const form = iv?.form
  if (!form) return null
  const a = iv.answers || {}
  return (
    <div className="space-y-3" data-testid="p14-exit-iv-answers">
      {form.sections.map((s) => {
        const got = a[s.key] || {}
        return (
          <div key={s.key} className="space-y-1" data-testid={`p14-exit-iv-section-${s.key}`}>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">{s.title}</h3>
            {s.kind === 'scale' ? (
              <ul className="text-sm space-y-0.5">
                {s.statements.map((st, i) => (
                  <li key={st} className="flex justify-between gap-3"><span className="text-slate-700 min-w-0 break-words">{st}</span>
                    <b className="shrink-0 text-end font-medium text-slate-900">{got.ratings?.[String(i)] ? s.scale[got.ratings[String(i)] - 1] : '—'}</b></li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-slate-800">{(got.choices || []).join(', ') || '—'}{got.other ? ` (${got.other})` : ''}</p>
            )}
            {got.comments && <p className="text-sm text-slate-700 whitespace-pre-line break-words">“{got.comments}”</p>}
          </div>
        )
      })}
    </div>
  )
}

export function FormTotals({ sections }) {
  if (!sections?.length) return null
  return (
    <div className="space-y-3" data-testid="p14-exit-ivs-sections">
      {sections.map((s) => (
        <div key={`${s.title}-${s.kind}`}>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1">{s.title}{s.kind === 'scale' && s.scale ? ` (1 to ${s.scale.length})` : ''}</h3>
          <ul className="space-y-0.5 text-sm">
            {s.items.map((i) => (
              <li key={i.text} className="flex justify-between gap-2"><span className="text-slate-700 min-w-0 break-words">{i.text}</span>
                <span className="tabular-nums text-slate-600 shrink-0">{s.kind === 'scale' ? (i.average == null ? '—' : Number(i.average).toFixed(1)) : i.count}</span></li>
            ))}
          </ul>
          {s.comments > 0 && <p className="text-xs text-slate-500">{s.comments} {s.comments === 1 ? 'comment' : 'comments'}</p>}
        </div>
      ))}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── Exit Settings: form, counselling, pension */

const lines = (v) => String(v || '').split('\n').map((s) => s.trim()).filter(Boolean)
const toEdit = (form) => (form?.sections || []).map((s) => ({
  key: s.key, title: s.title || '', kind: s.kind || 'scale', comments: s.comments !== false, comment_label: s.comment_label || '',
  scale: (s.scale || ['Strongly Disagree', 'Disagree', 'Agree', 'Strongly Agree']).join('\n'), statements: (s.statements || []).join('\n'),
  options: (s.options || []).join('\n'), other: !!s.other,
}))
const fromEdit = (name, rows) => ({ name: name.trim() || 'Exit Interview', sections: rows.map((s) => ({
  key: s.key, title: s.title.trim(), kind: s.kind, comments: s.comments, comment_label: s.comment_label.trim() || null,
  ...(s.kind === 'scale' ? { scale: lines(s.scale), statements: lines(s.statements) } : { options: lines(s.options), other: s.other }),
})) })
const newSection = () => ({ key: '', title: '', kind: 'scale', comments: true, comment_label: '', scale: 'Strongly Disagree\nDisagree\nAgree\nStrongly Agree', statements: '', options: '', other: false })

export function ExitDetailSettings() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['exit-settings'], queryFn: () => api.get('/api/exits/settings').then((r) => r.data) })
  const tpl = useQuery({ queryKey: ['exit-interview-templates'], queryFn: () => api.get('/api/exits/interview-templates').then((r) => r.data), staleTime: 600_000 })
  const s = q.data
  const [mode, setMode] = useState(null)            // null: as saved; 'standard' / 'own'
  const [name, setName] = useState('')
  const [rows, setRows] = useState(null)            // null: not editing the sections
  const [text, setText] = useState(null)
  const [days, setDays] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [fileErr, setFileErr] = useState('')
  const saved = s?.interview_form
  const mine = mode ? mode === 'own' : !!saved
  const begin = (form) => {
    setMode('own')
    setName(form?.name || 'Exit Interview')
    setRows(form ? toEdit(form) : [newSection()])
    setErrors({})
  }
  const save = useMutation({
    mutationFn: (body) => api.put('/api/exits/settings', body).then((r) => r.data),
    onSuccess: (data) => { qc.setQueryData(['exit-settings'], data); setMode(null); setRows(null); setText(null); setDays(null); setErrors({}); setError(''); toast.success('Exit settings saved') },
    onError: (e) => {
      const r = splitErrors(e, (k) => k.startsWith('interview_form') || ['counselling_text', 'pension_statement_days'].includes(k), 'Could not save the exit settings')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const upload = useMutation({
    mutationFn: (file) => { const fd = new FormData(); fd.append('file', file, file.name); return api.post('/api/exits/settings/counselling-file', fd).then((r) => r.data) },
    onSuccess: (data) => { qc.setQueryData(['exit-settings'], data); setFileErr(''); toast.success('Counselling file saved') },
    onError: (e) => { const t = errorText(e, 'Could not save the file'); setFileErr(t); toast.error(t) },
  })
  const remove = useMutation({
    mutationFn: () => api.delete('/api/exits/settings/counselling-file').then((r) => r.data),
    onSuccess: (data) => { qc.setQueryData(['exit-settings'], data); toast.success('Counselling file removed') },
    onError: (e) => toast.error(errorText(e, 'Could not remove the file')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the exit settings" testId="p14-exit-settings-error-load" />
  const editing = mine && rows !== null
  const counselText = text ?? s.counselling?.text ?? ''
  const statementDays = days ?? String(s.pension_statement_days ?? 5)
  const setRow = (i, k, v) => { setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r))); setErrors((er) => ({ ...er, [`interview_form.sections.${i}.${k}`]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ pension_statement_days: statementDays, counselling_text: counselText }, {
      pension_statement_days: { required: true, requiredText: '1 to 30 working days', number: true, integer: true, minNum: 1, maxNum: 30 },
      counselling_text: { max: 4000, label: 'Counselling text' },
    })
    if (editing) {
      if (!rows.length) errs['interview_form.sections'] = 'Add at least one section, or choose the five ratings.'
      rows.forEach((r, i) => {
        if (r.title.trim().length < 2) errs[`interview_form.sections.${i}.title`] = 'A title, 2 to 120 characters'
        if (r.kind === 'scale' && lines(r.statements).length < 1) errs[`interview_form.sections.${i}.statements`] = 'At least one statement'
        if (r.kind === 'scale' && lines(r.scale).length < 2) errs[`interview_form.sections.${i}.scale`] = 'At least 2 scale points'
        if (r.kind === 'choices' && lines(r.options).length < 2) errs[`interview_form.sections.${i}.options`] = 'At least 2 options'
      })
    }
    setErrors(errs)
    setError(errs['interview_form.sections'] || '')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({
      pension_statement_days: Number(statementDays), counselling_text: counselText,
      ...(mode === 'standard' ? { interview_form: {} } : editing ? { interview_form: fromEdit(name, rows) } : {}),
    })
  }
  const sop = tpl.data?.[0]?.form
  return (
    <form className="space-y-4 border-t border-slate-100 pt-4" noValidate onSubmit={submit} data-testid="p14-exit-settings">
      <fieldset className="space-y-2" data-testid="p14-exit-settings-form">
        <legend className="text-xs font-medium text-slate-600 mb-1">Exit Interview Form</legend>
        <p className="text-xs text-slate-500">What the person fills in on their exit page. An interview keeps the form it was given.</p>
        <div className="flex flex-col sm:flex-row gap-2 sm:gap-4 text-sm">
          <label className="flex items-center gap-2 min-h-11 sm:min-h-0 cursor-pointer">
            <input type="radio" name="p14-exit-form-kind" checked={!mine} onChange={() => { setMode('standard'); setRows(null) }} data-testid="p14-exit-settings-standard" className="h-4 w-4 text-brand-600" />
            The Five Ratings (Standard)
          </label>
          <label className="flex items-center gap-2 min-h-11 sm:min-h-0 cursor-pointer">
            <input type="radio" name="p14-exit-form-kind" checked={mine} onChange={() => { if (saved) { setMode('own'); setRows(null) } else begin(null) }} data-testid="p14-exit-settings-own" className="h-4 w-4 text-brand-600" />
            A Form With Sections
          </label>
        </div>
        {mine && !editing && saved && (
          <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="p14-exit-settings-saved">
            <span className="text-slate-800">{saved.name}: {saved.sections.length} sections</span>
            <button type="button" className={`btn-secondary ${btn}`} onClick={() => begin(saved)} data-testid="p14-exit-settings-edit"><Pencil size={15} aria-hidden="true" /> Edit Sections</button>
          </div>
        )}
        {editing && (
          <div className="space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-end gap-2">
              <Field id="p14-exit-form-name" label="Form Name" className="sm:flex-1" error={errors['interview_form.name']}>
                <input id="p14-exit-form-name" className="input min-h-11 sm:min-h-0" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} data-testid="p14-exit-form-name" />
              </Field>
              {sop && <button type="button" className={`btn-secondary ${btn}`} onClick={() => begin(sop)} data-testid="p14-exit-settings-sop"><FileText size={15} aria-hidden="true" /> Start From the SOP's Form</button>}
            </div>
            {rows.map((r, i) => {
              const k = (f) => `interview_form.sections.${i}.${f}`
              const fid = (f) => `p14-exit-form-${i}-${f}`
              return (
                <fieldset key={i} className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`p14-exit-form-section-${i}`}>
                  <legend className="px-1 text-xs font-medium text-slate-600">Section {i + 1}</legend>
                  <div className="grid grid-cols-1 sm:grid-cols-[1fr_12rem] gap-2">
                    <Field id={fid('title')} label="Title" required error={errors[k('title')]}>
                      <input id={fid('title')} className="input min-h-11 sm:min-h-0" maxLength={120} value={r.title} data-testid={fid('title')} onChange={(e) => setRow(i, 'title', e.target.value)} {...errProps(fid('title'), errors[k('title')])} />
                    </Field>
                    <Field id={fid('kind')} label="Answers" error={errors[k('kind')]}>
                      <select id={fid('kind')} className="input min-h-11 sm:min-h-0" value={r.kind} data-testid={fid('kind')} onChange={(e) => setRow(i, 'kind', e.target.value)}>
                        <option value="scale">A scale per statement</option>
                        <option value="choices">Options to tick</option>
                      </select>
                    </Field>
                  </div>
                  {r.kind === 'scale' ? (
                    <div className="grid grid-cols-1 sm:grid-cols-[12rem_1fr] gap-2">
                      <Field id={fid('scale')} label="Scale Points" hint="one per line" error={errors[k('scale')]}>
                        <textarea id={fid('scale')} rows={4} className="input" value={r.scale} data-testid={fid('scale')} onChange={(e) => setRow(i, 'scale', e.target.value)} {...errProps(fid('scale'), errors[k('scale')])} />
                      </Field>
                      <Field id={fid('statements')} label="Statements" hint="one per line" error={errors[k('statements')]}>
                        <textarea id={fid('statements')} rows={4} className="input" value={r.statements} data-testid={fid('statements')} onChange={(e) => setRow(i, 'statements', e.target.value)} {...errProps(fid('statements'), errors[k('statements')])} />
                      </Field>
                    </div>
                  ) : (
                    <>
                      <Field id={fid('options')} label="Options" hint="one per line" error={errors[k('options')]}>
                        <textarea id={fid('options')} rows={4} className="input" value={r.options} data-testid={fid('options')} onChange={(e) => setRow(i, 'options', e.target.value)} {...errProps(fid('options'), errors[k('options')])} />
                      </Field>
                      <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0"><input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={r.other} onChange={(e) => setRow(i, 'other', e.target.checked)} /> A box for another reason</label>
                    </>
                  )}
                  <div className="flex flex-col sm:flex-row sm:items-end gap-2">
                    <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0 shrink-0"><input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={r.comments} onChange={(e) => setRow(i, 'comments', e.target.checked)} data-testid={fid('comments')} /> A comment box</label>
                    {r.comments && (
                      <Field id={fid('comment_label')} label="Comment Question" hint="optional" className="sm:flex-1" error={errors[k('comment_label')]}>
                        <input id={fid('comment_label')} className="input min-h-11 sm:min-h-0" maxLength={200} value={r.comment_label} onChange={(e) => setRow(i, 'comment_label', e.target.value)} />
                      </Field>
                    )}
                    <button type="button" className={`btn-secondary ${btn}`} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))} aria-label={`Remove section ${i + 1}`} data-testid={fid('remove')}>
                      <Trash2 size={15} aria-hidden="true" /> Remove
                    </button>
                  </div>
                </fieldset>
              )
            })}
            {rows.length < 12 && <button type="button" className={`btn-secondary ${btn}`} onClick={() => setRows((rs) => [...rs, newSection()])} data-testid="p14-exit-form-add"><Plus size={15} aria-hidden="true" /> Add Section</button>}
          </div>
        )}
      </fieldset>
      <fieldset className="space-y-2" data-testid="p14-exit-settings-counselling">
        <legend className="text-xs font-medium text-slate-600 mb-1">Counselling and Support</legend>
        <p className="text-xs text-slate-500">Shared with the person on a redundancy (and when you share it from an exit): counselling services and financial advice. A text, a PDF, or both.</p>
        <Field id="p14-exit-counselling-text" label="Text" error={errors.counselling_text}>
          <textarea id="p14-exit-counselling-text" rows={4} className="input" maxLength={4000} value={counselText} data-testid="p14-exit-counselling-text"
            onChange={(e) => { setText(e.target.value); setErrors((er) => ({ ...er, counselling_text: undefined })) }} {...errProps('p14-exit-counselling-text', errors.counselling_text)} />
        </Field>
        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2 text-sm">
          {s.counselling?.file ? <span className="text-slate-800 [overflow-wrap:anywhere]" data-testid="p14-exit-counselling-file">{s.counselling.file.name}</span> : <span className="text-slate-500">No file.</span>}
          <input id="p14-exit-counselling-upload" type="file" accept="application/pdf" className="sr-only peer" disabled={upload.isPending} data-testid="p14-exit-counselling-upload"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) upload.mutate(f) }} aria-describedby={fileErr ? 'p14-exit-counselling-upload-error' : undefined} />
          <label htmlFor="p14-exit-counselling-upload" className={`btn-secondary ${btn} cursor-pointer peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500`}>
            <Busy on={upload.isPending} icon={Upload} /> {s.counselling?.file ? 'Replace PDF' : 'Add a PDF'}
          </label>
          {s.counselling?.file && <button type="button" className={`btn-secondary ${btn}`} disabled={remove.isPending} onClick={() => remove.mutate()} data-testid="p14-exit-counselling-remove"><Trash2 size={15} aria-hidden="true" /> Remove PDF</button>}
        </div>
        <FieldError id="p14-exit-counselling-upload-error" text={fileErr} />
      </fieldset>
      <div className="max-w-xs">
        <Field id="p14-exit-statement-days" label="Pension Statement Due (Working Days)" required error={errors.pension_statement_days}>
          <input id="p14-exit-statement-days" type="number" inputMode="numeric" min={1} max={30} step={1} dir="ltr" className="input min-h-11 sm:min-h-0" value={statementDays}
            data-testid="p14-exit-statement-days" onChange={(e) => { setDays(e.target.value); setErrors((er) => ({ ...er, pension_statement_days: undefined })) }}
            {...errProps('p14-exit-statement-days', errors.pension_statement_days)} />
        </Field>
        <p className="text-xs text-slate-500 mt-1">After the pension exit notice is made, the administrator's statement is due this many working days later.</p>
      </div>
      <FormError text={error} testid="p14-exit-settings-error" />
      <div className="flex justify-end">
        <button type="submit" className={`btn-primary ${btn} w-full sm:w-auto`} disabled={save.isPending} data-testid="p14-exit-settings-save">
          <Busy on={save.isPending} icon={Check} /> {save.isPending ? 'Saving…' : 'Save These Settings'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── the person (10 languages) */

export function FormInterviewFields({ form, answers, onChange, disabled, errors }) {
  const { t } = useI18n()
  const set = (key, part) => onChange({ ...answers, [key]: { ...(answers[key] || {}), ...part } })
  return (
    <div className="space-y-5" data-testid="p14-exit-iv-form">
      <p className="text-xs text-slate-500">{t('myexit.p14.form_note')}</p>
      {form.sections.map((s) => {
        const a = answers[s.key] || {}
        return (
          <fieldset key={s.key} className="space-y-2 min-w-0" data-testid={`p14-exit-iv-${s.key}`}>
            <legend className="text-sm font-semibold text-slate-900">{s.title}</legend>
            {s.kind === 'choices' ? (
              <>
                <p className="text-xs text-slate-500">{t('myexit.p14.tick_all')}</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1">
                  {s.options.map((o, i) => (
                    <label key={o} htmlFor={`p14-exit-iv-${s.key}-${i}`} className="flex items-start gap-2 text-sm text-slate-800 min-h-11 sm:min-h-0 cursor-pointer">
                      <input id={`p14-exit-iv-${s.key}-${i}`} type="checkbox" className="mt-0.5 h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" disabled={disabled}
                        checked={(a.choices || []).includes(o)} data-testid={`p14-exit-iv-${s.key}-opt-${i}`}
                        onChange={(e) => set(s.key, { choices: e.target.checked ? [...(a.choices || []), o] : (a.choices || []).filter((x) => x !== o) })} />
                      <span>{o}</span>
                    </label>
                  ))}
                </div>
                {s.other && (
                  <div>
                    <label htmlFor={`p14-exit-iv-${s.key}-other`} className="label">{t('myexit.p14.other_reason')} <span className="font-normal text-slate-400">{t('myexit.optional')}</span></label>
                    <input id={`p14-exit-iv-${s.key}-other`} className="input min-h-11 sm:min-h-0" maxLength={300} value={a.other || ''} disabled={disabled}
                      data-testid={`p14-exit-iv-${s.key}-other`} onChange={(e) => set(s.key, { other: e.target.value })} />
                  </div>
                )}
              </>
            ) : (
              <div className="space-y-3">
                {s.statements.map((st, i) => {
                  const name = `p14-exit-iv-${s.key}-${i}`
                  const v = a.ratings?.[String(i)]
                  const err = errors?.[`answers.${s.key}.ratings.${i}`]
                  return (
                    <fieldset key={st} id={name} className="min-w-0" {...(err ? { 'aria-describedby': `${name}-error` } : {})}>
                      <legend className="text-sm text-slate-800 mb-1">{st}</legend>
                      <div className="flex flex-wrap gap-1.5">
                        {s.scale.map((p, n) => (
                          <div key={p}>
                            <input type="radio" id={`${name}-${n}`} name={name} className="peer sr-only" checked={Number(v) === n + 1} disabled={disabled}
                              data-testid={`${name}-${n + 1}`} onChange={() => set(s.key, { ratings: { ...(a.ratings || {}), [String(i)]: n + 1 } })} />
                            <label htmlFor={`${name}-${n}`} aria-label={t('myexit.p14.scale_aria', { statement: st, point: p })}
                              className="inline-flex items-center min-h-11 sm:min-h-9 px-3 rounded-full border border-slate-200 bg-white text-xs font-medium text-slate-700 cursor-pointer hover:border-brand-400 peer-checked:bg-brand-600 peer-checked:border-brand-600 peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500">
                              {p}
                            </label>
                          </div>
                        ))}
                        {v ? <button type="button" className="ms-1 text-xs text-slate-500 hover:text-slate-800 underline min-h-11 sm:min-h-0" disabled={disabled}
                          onClick={() => { const r = { ...(a.ratings || {}) }; delete r[String(i)]; set(s.key, { ratings: r }) }}
                          aria-label={t('myexit.clear_aria', { label: st })}>{t('myexit.clear')}</button> : null}
                      </div>
                      <FieldError id={`${name}-error`} text={err} />
                    </fieldset>
                  )
                })}
              </div>
            )}
            {s.comments && (
              <div>
                <label htmlFor={`p14-exit-iv-${s.key}-comments`} className="label">{s.comment_label || t('myexit.p14.your_comments')} <span className="font-normal text-slate-400">{t('myexit.optional')}</span></label>
                <textarea id={`p14-exit-iv-${s.key}-comments`} rows={2} className="input" maxLength={2000} value={a.comments || ''} disabled={disabled}
                  data-testid={`p14-exit-iv-${s.key}-comments`} onChange={(e) => set(s.key, { comments: e.target.value })} />
              </div>
            )}
          </fieldset>
        )
      })}
    </div>
  )
}

export function MyCounselling({ c }) {
  const { t } = useI18n()
  if (!c) return null
  return (
    <section className="card p-4 sm:p-5 space-y-2" data-testid="p14-exit-my-counselling" aria-labelledby="p14-my-counselling-title">
      <h2 id="p14-my-counselling-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><HeartHandshake size={18} className="text-brand-600" aria-hidden="true" /> {t('myexit.p14.counselling_title')}</h2>
      {c.text && <p className="text-sm text-slate-800 whitespace-pre-line [overflow-wrap:anywhere]" data-testid="p14-exit-my-counselling-text">{c.text}</p>}
      <p className="text-sm text-slate-600">{fillParts(t('myexit.p14.counselling_docs'), { link: <Link to="/documents" className="font-medium text-brand-700 underline">{t('nav.documents')}</Link> })}</p>
    </section>
  )
}

export function MyMeetings({ meetings }) {
  const { t, locale } = useI18n()
  const rows = [['manager', t('myexit.p14.meeting_manager')], ['hr', t('myexit.p14.meeting_hr')]].filter(([k]) => meetings?.[k]?.at && meetings[k].sent_at)
  if (!rows.length) return null
  return (
    <section className="card p-4 sm:p-5 space-y-2" data-testid="p14-exit-my-meetings" aria-labelledby="p14-my-meetings-title">
      <h2 id="p14-my-meetings-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><CalendarClock size={18} className="text-brand-600" aria-hidden="true" /> {t('myexit.p14.meetings_title')}</h2>
      <ul className="space-y-2 text-sm">
        {rows.map(([k, label]) => {
          const m = meetings[k]
          return (
            <li key={k} className="rounded-lg bg-slate-50 px-3 py-2" data-testid={`p14-exit-my-meeting-${k}`}>
              <p className="font-medium text-slate-900">{label}</p>
              <p className="text-slate-700">{meetingWhen(m.at, locale)} · {t('myexit.meeting_mins', { n: m.minutes })}{m.place ? ` · ${m.place}` : ''}</p>
              {m.note && <p className="text-slate-600 whitespace-pre-line break-words">{m.note}</p>}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function MyChecklist({ ch }) {
  const { t } = useI18n()
  if (!ch || !['sent', 'partly_signed', 'completed'].includes(ch.status)) return null
  const done = ch.status === 'completed'
  return (
    <section className="card p-4 space-y-1" data-testid="p14-exit-my-checklist" aria-labelledby="p14-my-checklist-title">
      <h2 id="p14-my-checklist-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><ClipboardCheck size={18} className="text-brand-600" aria-hidden="true" /> {t('myexit.p14.checklist_title')}</h2>
      <p className="text-sm text-slate-700">
        {done ? fillParts(t('myexit.p14.checklist_signed'), { date: fmtDay(ch.signed_at), link: <Link to="/documents" className="font-medium text-brand-700 underline">{t('nav.documents')}</Link> })
          : fillParts(t('myexit.p14.checklist_sign'), { link: <Link to="/my-documents?tab=sign" className="font-medium text-brand-700 underline">{t('myexit.p14.to_sign')}</Link> })}
      </p>
    </section>
  )
}
