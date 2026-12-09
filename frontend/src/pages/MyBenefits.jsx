import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { HeartPulse, Loader2, Send, X, Plus, Pencil, Trash2, Download, Phone, ExternalLink, Info, Users, Save, LogOut, Check } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { errorText, fieldErrors } from '../services/errors'
import LoadError from '../components/LoadError'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError, confirmDiscard, invalidProps } from '../services/validate'
import { FieldError, errProps, safeUrl, todayIso } from '../components/journeyCommon'
import { FormError, splitErrors } from '../components/expenseCommon'
import { dateText, downloadFile } from '../components/taxCommon'
import { useAuth } from '../context/AuthContext'
import { Chip, ChangeChip, PremiumTable, ACTIONS, EVENTS, membersText, reasonText, periodText, sumInsuredText, depsProblem } from '../components/Benefits'

/* Roadmap 28 M: my group insurance (/benefits): who is covered, what it costs, the e-card, joining and changes, my family. */

const KEY = ['my-benefits']

const rulesText = (dd) => {
  const parts = ['you']
  if (dd?.spouse) parts.push('your spouse')
  if (Number(dd?.children) > 0) parts.push(`up to ${dd.children} ${Number(dd.children) === 1 ? 'child' : 'children'} (to age ${dd.child_age})`)
  if (dd?.parents === 'either') parts.push('your parents or parents-in-law')
  if (dd?.parents === 'both') parts.push('your parents and parents-in-law')
  return `Covers ${parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : 'you only'}.`
}

export default function MyBenefits() {
  const { user } = useAuth()
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get('/api/benefits/me').then((r) => r.data) })
  const prof = useQuery({
    queryKey: ['my-profile', user?.id], enabled: !!user?.id, staleTime: 300_000, retry: false,
    queryFn: () => api.get(`/api/employees/${user.id}`).then((r) => r.data),
  })
  const cur = prof.data?.currency || 'INR'
  const d = q.data
  return (
    <div className="space-y-4 max-w-4xl" data-testid="benefits-page">
      <div className="min-w-0">
        <h1 className="page-title flex items-center gap-2"><HeartPulse size={22} className="text-brand-600" aria-hidden="true" /> My Benefits</h1>
        <p className="text-sm text-slate-500 mt-0.5">Your group insurance: who is covered, what it costs, your e-card and how to claim.</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError || !d ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your benefits" testId="my-benefits-load-error" />
      ) : (
        <>
          {!d.plans?.length ? (
            <div className="card"><EmptyState icon={HeartPulse} title="No Insurance Plan Yet" text="No insurance plan covers you yet. Add your family below so they are ready when one does." testid="my-benefits-none" /></div>
          ) : d.plans.map((p) => <PlanCard key={p.id} p={p} d={d} cur={cur} />)}
          <MyFamily deps={d.dependants || []} relations={d.relations || {}} />
          {d.changes?.length > 0 && <MyRequests rows={d.changes} />}
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── a plan */

function PlanCard({ p, d, cur }) {
  const qc = useQueryClient()
  const e = p.enrolment
  const pending = (d.changes || []).find((c) => c.plan_id === p.id && c.status === 'requested')
  const [open, setOpen] = useState(false)
  const [opening, setOpening] = useState(false)
  const fmt = (n) => money(Number(n) || 0, cur)
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/benefits/me/changes/${pending.id}/cancel`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: KEY }); toast.success('Request cancelled') },
    onError: (err) => toast.error(errorText(err, 'Could not cancel the request')),
  })
  const card = async () => {
    setOpening(true)
    const err = await downloadFile(`/api/benefits/cards/${p.card_id}/file`, undefined, 'e-card.pdf', 'Could not download the e-card')
    setOpening(false)
    if (err) toast.error(err)
  }
  const claim = safeUrl(p.claim_url)
  const tid = `my-plan-${p.id}`
  return (
    <section className="card p-4 sm:p-5 space-y-4" data-testid={tid} aria-labelledby={`${tid}-title`}>
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <Chip tone="bg-brand-50 text-brand-700">{p.kind_label}</Chip>
          {e ? <Chip tone="bg-emerald-100 text-emerald-800" testid={`${tid}-status`}>Covered</Chip> : <Chip testid={`${tid}-status`}>Not covered</Chip>}
          <Chip>{p.mandatory ? 'Company plan' : 'Optional'}</Chip>
          {p.window_open && <Chip tone="bg-amber-50 text-amber-800">Window open until {dateText(p.window_to)}</Chip>}
        </div>
        <h2 id={`${tid}-title`} className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{p.name}</h2>
        <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{[p.insurer, p.policy_no && `Policy ${p.policy_no}`].filter(Boolean).join(' · ')}</p>
      </div>

      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-2 text-sm">
        <div><dt className="text-xs text-slate-500">Sum insured</dt><dd className="font-medium text-slate-900" dir="ltr">{sumInsuredText(p, e?.sum_insured, cur)}</dd></div>
        <div><dt className="text-xs text-slate-500">Valid</dt><dd className="text-slate-900">{periodText(p.valid_from, p.valid_to)}</dd></div>
        <div><dt className="text-xs text-slate-500">Covered now</dt><dd className="text-slate-900" data-testid={`${tid}-members`}>{e ? membersText(e.members) || 'You' : '—'}</dd></div>
        {e && (
          <>
            <div><dt className="text-xs text-slate-500">You pay a year</dt><dd className="font-semibold text-slate-900 tabular-nums" dir="ltr" data-testid={`${tid}-you-pay`}>{fmt(e.employee_year)}</dd></div>
            <div><dt className="text-xs text-slate-500">The company pays a year</dt><dd className="font-medium text-slate-900 tabular-nums" dir="ltr">{fmt(e.employer_year)}</dd></div>
            <div><dt className="text-xs text-slate-500">Covered</dt><dd className="text-slate-900">{periodText(e.from_date, e.to_date)}</dd></div>
          </>
        )}
      </dl>
      <p className="text-xs text-slate-500">{rulesText(p.dependants)}{p.recovery === 'once' ? ' Your share is taken from one salary.' : ' Your share is taken from the salary each month.'}</p>
      {!p.eligible && p.why_not && (
        <p className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
          <Info size={15} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" /> {p.why_not}
        </p>
      )}

      {(p.card_id || p.tpa_name || p.tpa_helpline || claim) && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          {p.card_id && e && (
            <button type="button" className="btn-secondary text-sm" disabled={opening} onClick={card} data-testid={`${tid}-card`}>
              {opening ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} aria-hidden="true" />} E-card</button>
          )}
          {(p.tpa_name || p.tpa_helpline) && (
            <span className="text-slate-700">
              {p.tpa_name && <>TPA: {p.tpa_name}</>}
              {p.tpa_helpline && <a className="ms-2 inline-flex items-center gap-1 text-brand-700 underline" href={`tel:${p.tpa_helpline.replace(/[^\d+]/g, '')}`} dir="ltr"><Phone size={13} aria-hidden="true" /> {p.tpa_helpline}</a>}
            </span>
          )}
          {claim && (
            <a className="inline-flex items-center gap-1 text-brand-700 hover:underline" href={claim} target="_blank" rel="noopener noreferrer">
              <ExternalLink size={13} aria-hidden="true" /> How to claim</a>
          )}
        </div>
      )}

      {pending ? (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-2 text-sm" role="status" data-testid={`${tid}-pending`}>
          <p className="text-amber-900"><strong>Waiting for HR:</strong> {ACTIONS[pending.action] || pending.action} · {reasonText(pending)} · from {dateText(pending.effective)}</p>
          {pending.action !== 'leave' && pending.preview && (
            <p className="text-amber-900">{membersText(pending.preview.members)} · you pay <span dir="ltr">{fmt(pending.preview.employee)}</span> a year</p>
          )}
          <button type="button" className="btn-secondary text-xs" disabled={cancel.isPending} onClick={() => cancel.mutate()} data-testid={`${tid}-cancel`}>
            {cancel.isPending ? <Loader2 size={13} className="animate-spin" /> : <X size={13} />} Cancel the Request</button>
        </div>
      ) : open ? (
        <ChangePanel p={p} deps={d.dependants || []} events={d.events || Object.keys(EVENTS)} cur={cur} onDone={() => setOpen(false)} />
      ) : (
        <button type="button" className="btn-primary" onClick={() => setOpen(true)} data-testid={`${tid}-open`}>
          <Users size={15} aria-hidden="true" /> {e ? 'Change / Life Event' : 'Enrol / Change'}
        </button>
      )}
    </section>
  )
}

function ChangePanel({ p, deps, events, cur, onDone }) {
  const qc = useQueryClient()
  const e = p.enrolment
  const reasons = [p.can_join && 'joining', p.can_change && 'window', 'life_event'].filter(Boolean)
  const active = deps.filter((x) => x.is_active)
  const [f, setF] = useState(() => ({
    reason: reasons[0], event: events[0] || 'marriage', event_date: '',
    dependant_ids: e ? (e.members || []).map((m) => m.dependant_id).filter((id) => id && active.some((x) => x.id === id)) : [],
    top_up: e?.top_up || '', note: '',
  }))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const [leaving, setLeaving] = useState(false)
  const [start] = useState(() => JSON.stringify(f))
  const close = () => { if (confirmDiscard(JSON.stringify(f) !== start)) onDone() }
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const ids = [...f.dependant_ids].sort((a, b) => a - b)
  const [pk, setPk] = useState({ ids: ids.join(','), top: f.top_up })
  useEffect(() => {
    const t = setTimeout(() => setPk({ ids: ids.join(','), top: f.top_up }), 400)
    return () => clearTimeout(t)
  }, [ids.join(','), f.top_up])   // eslint-disable-line react-hooks/exhaustive-deps
  const pv = useQuery({
    queryKey: ['my-benefit-preview', p.id, pk.ids, pk.top], retry: false, placeholderData: (prev) => prev,
    queryFn: () => api.post('/api/benefits/me/preview', { plan_id: p.id, dependant_ids: pk.ids ? pk.ids.split(',').map(Number) : [], top_up: pk.top || null }).then((r) => r.data),
  })
  const pvError = pv.isError ? Object.values(fieldErrors(pv.error))[0] || errorText(pv.error, 'Could not work out the premium') : ''
  const ask = useMutation({
    mutationFn: (action) => api.post('/api/benefits/me/changes', {
      plan_id: p.id, action, reason: f.reason,
      ...(f.reason === 'life_event' ? { event: f.event, event_date: f.event_date || null } : {}),
      dependant_ids: action === 'leave' ? [] : f.dependant_ids, top_up: action !== 'leave' && f.top_up ? f.top_up : null,
      note: f.note.trim() || null,
    }).then((r) => r.data),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: KEY })
      toast.success(c.status === 'approved' ? 'Done' : c.action === 'leave' ? 'Sent: HR will take you off the plan' : 'Sent to HR to approve')
      onDone()
    },
    onError: (err) => { setErrs(splitErrors(err, ['reason', 'event', 'event_date', 'dependant_ids', 'top_up', 'note'], 'Could not send the request')); focusFirstError() },
  })
  const send = (action) => {
    const bad = checkForm(f, {
      event_date: f.reason === 'life_event' ? { required: true, requiredText: 'The date of the event', notFuture: true } : {},
      note: { max: 300 },
    })
    const depBad = action !== 'leave' && depsProblem(p.dependants, active.filter((x) => f.dependant_ids.includes(x.id)))
    if (depBad) bad.dependant_ids = depBad
    if (Object.keys(bad).length) { setErrs({ fields: bad, text: '' }); focusFirstError(); return }
    setErrs({ fields: {}, text: '' })
    ask.mutate(action)
  }
  const toggle = (id) => set('dependant_ids', f.dependant_ids.includes(id) ? f.dependant_ids.filter((x) => x !== id) : [...f.dependant_ids, id])
  const fe = errs.fields
  const busy = ask.isPending
  const id = (k) => `mb-${k}-${p.id}`
  const reasonLabel = {
    joining: `I just joined (within ${p.join_days} days of joining)`,
    window: `The yearly window${p.window_to ? ` (until ${dateText(p.window_to)})` : ''}`,
    life_event: `A life event (within ${p.life_event_days} days)`,
  }
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 sm:p-4 space-y-4" noValidate aria-label={`Enrol or change: ${p.name}`}
      onSubmit={(x) => { x.preventDefault(); send(e ? 'change' : 'enrol') }} data-testid={`my-plan-form-${p.id}`}>
      <fieldset>
        <legend className="label">Why now</legend>
        <div className="space-y-1">
          {reasons.map((r) => (
            <label key={r} className="flex items-center gap-2 text-sm">
              <input type="radio" name={id('reason')} value={r} checked={f.reason === r} onChange={() => set('reason', r)} disabled={busy} /> {reasonLabel[r]}
            </label>
          ))}
        </div>
        <FieldError id={`${id('reason')}-error`} text={fe.reason} />
      </fieldset>
      {f.reason === 'life_event' && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor={id('event')}>What happened</label>
            <select id={id('event')} className="input" value={f.event} onChange={(x) => set('event', x.target.value)} disabled={busy} {...errProps(id('event'), fe.event)}>
              {events.map((k) => <option key={k} value={k}>{EVENTS[k] || k}</option>)}
            </select>
            <FieldError id={`${id('event')}-error`} text={fe.event} />
          </div>
          <div>
            <label className="label label-req" htmlFor={id('date')}>On</label>
            <input id={id('date')} type="date" className="input" max={todayIso()} value={f.event_date} onChange={(x) => set('event_date', x.target.value)} disabled={busy} {...errProps(id('date'), fe.event_date)} />
            <FieldError id={`${id('date')}-error`} text={fe.event_date} />
          </div>
        </div>
      )}
      <fieldset>
        <legend className="label">Who is covered</legend>
        <p className="text-xs text-slate-500 mb-1">You are always covered. {rulesText(p.dependants)}</p>
        {!active.length ? <p className="text-sm text-slate-500">Add your family under My family to cover them.</p> : (
          <div className="flex flex-wrap gap-x-5 gap-y-1">
            {active.map((x) => (
              <label key={x.id} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={f.dependant_ids.includes(x.id)} onChange={() => toggle(x.id)} disabled={busy} data-testid={`mb-dep-${p.id}-${x.id}`} {...invalidProps(id('deps'), fe.dependant_ids)} />
                <span className="[overflow-wrap:anywhere]">{x.name}</span> <span className="text-xs text-slate-500">{x.relation_label}{x.age != null ? ` · ${x.age} y` : ''}</span>
              </label>
            ))}
          </div>
        )}
        <FieldError id={`${id('deps')}-error`} text={fe.dependant_ids} />
      </fieldset>
      {p.top_ups?.length > 0 && (
        <div className="max-w-xs">
          <label className="label" htmlFor={id('top')}>Extra cover (top-up)</label>
          <select id={id('top')} className="input" value={f.top_up} onChange={(x) => set('top_up', x.target.value)} disabled={busy} {...errProps(id('top'), fe.top_up)}>
            <option value="">None</option>
            {p.top_ups.map((t) => <option key={t.code} value={t.code}>{t.label || t.code} (+{money(Number(t.sum_insured) || 0, cur)})</option>)}
          </select>
          <FieldError id={`${id('top')}-error`} text={fe.top_up} />
        </div>
      )}
      <div aria-live="polite">
        {pvError ? <p className="text-sm text-red-700" data-testid={`my-plan-preview-error-${p.id}`}>{pvError}</p>
          : pv.data ? <PremiumTable pv={pv.data} cur={cur} testid={`my-plan-preview-${p.id}`} />
            : pv.isFetching ? <p className="text-sm text-slate-400">Working out the premium…</p> : null}
      </div>
      <div className="max-w-md">
        <label className="label" htmlFor={id('note')}>Note for HR <span className="font-normal text-slate-400">(optional)</span></label>
        <input id={id('note')} className="input" maxLength={300} value={f.note} onChange={(x) => set('note', x.target.value)} disabled={busy} {...errProps(id('note'), fe.note)} />
        <FieldError id={`${id('note')}-error`} text={fe.note} />
      </div>
      <FormError text={errs.text} testid={`my-plan-error-${p.id}`} />
      <div className="flex flex-wrap gap-2 justify-end">
        {e && !p.mandatory && (leaving ? (
          <span className="flex flex-wrap items-center gap-2 text-sm me-auto">Leave {p.name}?
            <button type="button" className="btn-primary text-xs bg-red-600 hover:bg-red-700" disabled={busy} onClick={() => send('leave')} data-testid={`my-plan-leave-yes-${p.id}`}>
              {busy && ask.variables === 'leave' ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Yes, Leave</button>
            <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => setLeaving(false)}>No</button>
          </span>
        ) : (
          <button type="button" className="btn-secondary text-red-700 me-auto" disabled={busy} onClick={() => setLeaving(true)} data-testid={`my-plan-leave-${p.id}`}>
            <LogOut size={15} aria-hidden="true" /> Leave This Plan</button>
        ))}
        <button type="button" className="btn-secondary" onClick={close} disabled={busy}><X size={15} aria-hidden="true" /> Close</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid={`my-plan-send-${p.id}`}>
          {busy && ask.variables !== 'leave' ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} aria-hidden="true" />} {busy && ask.variables !== 'leave' ? 'Sending…' : 'Send to HR'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── my family */

function MyFamily({ deps, relations }) {
  const qc = useQueryClient()
  const [edit, setEdit] = useState(null)
  const [removing, setRemoving] = useState(null)
  const active = deps.filter((x) => x.is_active)
  const remove = useMutation({
    mutationFn: (x) => api.put(`/api/benefits/me/dependants/${x.id}`, { is_active: false }).then((r) => r.data),
    onSuccess: (_, x) => { setRemoving(null); qc.invalidateQueries({ queryKey: KEY }); toast.success(`${x.name} removed`) },
    onError: (err) => toast.error(errorText(err, 'Could not remove them')),
  })
  return (
    <section className="card p-4 sm:p-5 space-y-3" data-testid="my-family" aria-labelledby="my-family-title">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 id="my-family-title" className="font-semibold text-slate-900 flex items-center gap-2"><Users size={17} className="text-brand-600" aria-hidden="true" /> My Family</h2>
          <p className="text-xs text-slate-500">The people you can cover. Removing someone here does not take them off a plan: ask for a change.</p>
        </div>
        {!edit && (
          <button type="button" className="btn-secondary text-sm" onClick={() => setEdit('new')} data-testid="my-family-add">
            <Plus size={14} aria-hidden="true" /> Add Someone</button>
        )}
      </div>
      {edit === 'new' && <DependantForm relations={relations} others={active} onDone={() => setEdit(null)} />}
      {!active.length ? (edit !== 'new' && <EmptyState compact icon={Users} title="No Family Added Yet" text="Add your spouse, children or parents with Add Someone so a plan can cover them." testid="my-family-empty" />) : (
        <ul className="divide-y divide-slate-100" data-testid="my-family-list">
          {active.map((x) => (
            <li key={x.id} className="py-2" data-testid={`my-family-${x.id}`}>
              {edit?.id === x.id ? <DependantForm dep={x} relations={relations} others={active} onDone={() => setEdit(null)} /> : (
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                  <span className="font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{x.name}</span>
                  <span className="text-slate-600">{x.relation_label}</span>
                  <span className="text-xs text-slate-500 flex-1 min-w-[8rem]">{x.date_of_birth ? `Born ${dateText(x.date_of_birth)}${x.age != null ? ` · ${x.age} years` : ''}` : 'No date of birth'}</span>
                  {removing === x.id ? (
                    <span className="flex flex-wrap items-center gap-2">Remove {x.name}?
                      <button type="button" className="btn-primary text-xs bg-red-600 hover:bg-red-700" disabled={remove.isPending} onClick={() => remove.mutate(x)} data-testid={`my-family-remove-yes-${x.id}`}>
                        {remove.isPending ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Yes</button>
                      <button type="button" className="btn-secondary text-xs" disabled={remove.isPending} onClick={() => setRemoving(null)}>No</button>
                    </span>
                  ) : (
                    <span className="flex gap-1">
                      <button type="button" className="btn-secondary text-xs" onClick={() => { setEdit(x); setRemoving(null) }} aria-label={`Edit ${x.name}`}><Pencil size={13} /> Edit</button>
                      <button type="button" className="btn-secondary text-xs text-red-700" onClick={() => setRemoving(x.id)} aria-label={`Remove ${x.name}`} data-testid={`my-family-remove-${x.id}`}><Trash2 size={13} /> Remove</button>
                    </span>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

// A child is covered up to 25 (services/benefits.py DEFAULT_DEPENDANTS): born after this day
const CHILD_AGE = 25
function childDobMin() {
  const d = new Date()
  d.setFullYear(d.getFullYear() - CHILD_AGE - 1)
  d.setDate(d.getDate() + 1)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function DependantForm({ dep, relations, others = [], onDone }) {
  const qc = useQueryClient()
  const rels = Object.entries(relations)
  const [f, setF] = useState(() => ({ name: dep?.name || '', relation: dep?.relation || rels[0]?.[0] || 'spouse', date_of_birth: dep?.date_of_birth || '', gender: dep?.gender || '' }))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const save = useMutation({
    mutationFn: () => {
      const body = { name: f.name.trim(), relation: f.relation, date_of_birth: f.date_of_birth || null, gender: f.gender || null }
      return (dep ? api.put(`/api/benefits/me/dependants/${dep.id}`, body) : api.post('/api/benefits/me/dependants', body)).then((r) => r.data)
    },
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: KEY }); toast.success(`${x.name} saved`); onDone() },
    onError: (err) => { setErrs(splitErrors(err, ['name', 'relation', 'date_of_birth', 'gender'], 'Could not save them')); focusFirstError() },
  })
  const pre = `fam-${dep?.id || 'new'}`
  const [start] = useState(() => JSON.stringify(f))
  const cancel = () => { if (confirmDiscard(JSON.stringify(f) !== start)) onDone() }
  const minChild = childDobMin()
  const submit = (e) => {
    e.preventDefault()
    const bad = checkForm(f, {
      name: { required: true, requiredText: 'Their name', min: 2, max: 120, name: true },
      relation: { required: true, label: 'The relation' },
      date_of_birth: { notFuture: true, ...(f.relation === 'child' ? { minDate: minChild, minDateText: `Children up to ${CHILD_AGE} years` } : {}) },
    })
    if (!bad.relation && f.relation === 'spouse' && others.some((x) => x.relation === 'spouse' && x.id !== dep?.id)) bad.relation = 'You have a spouse listed already'
    if (Object.keys(bad).length) { setErrs({ fields: bad, text: '' }); focusFirstError(); return }
    setErrs({ fields: {}, text: '' })
    save.mutate()
  }
  const fe = errs.fields
  const busy = save.isPending
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" noValidate onSubmit={submit} aria-label={dep ? `Edit ${dep.name}` : 'Add a family member'} data-testid="my-family-form">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <label className="label label-req" htmlFor={`${pre}-name`}>Name</label>
          <input id={`${pre}-name`} className="input" maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} disabled={busy} {...errProps(`${pre}-name`, fe.name)} data-testid="my-family-name" />
          <FieldError id={`${pre}-name-error`} text={fe.name} />
        </div>
        <div>
          <label className="label label-req" htmlFor={`${pre}-relation`}>Relation</label>
          <select id={`${pre}-relation`} className="input" value={f.relation} onChange={(e) => set('relation', e.target.value)} disabled={busy} {...errProps(`${pre}-relation`, fe.relation)} data-testid="my-family-relation">
            {rels.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <FieldError id={`${pre}-relation-error`} text={fe.relation} />
        </div>
        <div>
          <label className="label" htmlFor={`${pre}-dob`}>Date of birth</label>
          <input id={`${pre}-dob`} type="date" className="input" max={todayIso()} min={f.relation === 'child' ? minChild : undefined} value={f.date_of_birth} onChange={(e) => set('date_of_birth', e.target.value)} disabled={busy} {...errProps(`${pre}-dob`, fe.date_of_birth)} data-testid="my-family-dob" />
          <FieldError id={`${pre}-dob-error`} text={fe.date_of_birth} />
        </div>
        <div>
          <label className="label" htmlFor={`${pre}-gender`}>Gender</label>
          <select id={`${pre}-gender`} className="input" value={f.gender} onChange={(e) => set('gender', e.target.value)} disabled={busy} {...errProps(`${pre}-gender`, fe.gender)}>
            <option value="">Not given</option>
            <option value="female">Female</option>
            <option value="male">Male</option>
            <option value="other">Other</option>
          </select>
          <FieldError id={`${pre}-gender-error`} text={fe.gender} />
        </div>
      </div>
      <FormError text={errs.text} testid="my-family-error" />
      <div className="flex gap-2 justify-end">
        <button type="button" className="btn-secondary text-sm" onClick={cancel} disabled={busy}><X size={14} aria-hidden="true" /> Cancel</button>
        <button type="submit" className="btn-primary text-sm" disabled={busy} data-testid="my-family-save">
          {busy ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── my requests */

function MyRequests({ rows }) {
  return (
    <section className="card p-4 sm:p-5 space-y-2" data-testid="my-benefit-requests" aria-labelledby="my-benefit-requests-title">
      <h2 id="my-benefit-requests-title" className="font-semibold text-slate-900">My Requests</h2>
      <ul className="divide-y divide-slate-100">
        {rows.map((c) => (
          <li key={c.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-2 text-sm" data-testid={`my-benefit-request-${c.id}`}>
            <span className="text-slate-500 whitespace-nowrap">{dateText(c.created_at)}</span>
            <span className="font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{c.plan}</span>
            <span className="text-slate-700">{ACTIONS[c.action] || c.action}</span>
            <ChangeChip status={c.status} testid={`my-benefit-request-status-${c.id}`} />
            <span className="flex-1 min-w-[10rem] text-xs text-slate-500 space-y-0.5">
              <span className="block">{reasonText(c)} · from {dateText(c.effective)}</span>
              {c.status === 'rejected' && c.reject_reason && <span className="block text-red-700 break-words">{c.reject_reason}</span>}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
