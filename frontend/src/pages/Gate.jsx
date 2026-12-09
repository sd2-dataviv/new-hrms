import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { DoorOpen, Users, Package, CheckCheck, ClipboardList, ShieldCheck, Plus, Trash2, Loader2, Send, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { LANGS } from '../i18n/langs'
import EmployeePick from '../components/EmployeePick'
import EmptyState from '../components/EmptyState'
import { checkForm, checkField, focusFirstError } from '../services/validate'

/* Roadmap 33: the gate for everyone. /gate
 *   My gate passes (ask: what for, the times; personal time shares the short-leave hours), My visitors (invite:
 *   a code for the gate; answer one waiting at the gate), Material (goods going out), To approve (a manager's
 *   gate passes and material passes, visitors for me), Records and Gate staff (HR; managers see their team's). */

const ME = ['gate-me']
const TONE = {
  pending: 'bg-amber-100 text-amber-800', approved: 'bg-emerald-100 text-emerald-800', out: 'bg-blue-100 text-blue-800',
  back: 'bg-slate-100 text-slate-700', not_back: 'bg-red-100 text-red-700', rejected: 'bg-red-100 text-red-700',
  cancelled: 'bg-slate-100 text-slate-500', unused: 'bg-slate-100 text-slate-500', expected: 'bg-blue-100 text-blue-800',
  waiting: 'bg-amber-100 text-amber-800', allowed: 'bg-emerald-100 text-emerald-800', declined: 'bg-red-100 text-red-700',
  in: 'bg-blue-100 text-blue-800', part_back: 'bg-amber-100 text-amber-800',
}
const today = () => new Date().toLocaleDateString('en-CA')
const plusDays = (iso, n) => { const d = new Date(`${iso}T00:00:00`); d.setDate(d.getDate() + n); return d.toLocaleDateString('en-CA') }
const toMin = (v) => { const [h, m] = String(v).split(':').map(Number); return h * 60 + m }
// a phone is optional; given: digits, +, - and spaces, 7 to 15 digits (services/gate.py)
export const phoneProblem = (v) => {
  if (!v) return ''
  const n = v.replace(/\D/g, '').length
  return !/^\+?[\d\s-]+$/.test(v.trim()) || n < 7 || n > 15 ? 'A phone number (7 to 15 digits), or leave it empty' : ''
}

export function Pill({ status, label, testid }) {
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${TONE[status] || 'bg-slate-100 text-slate-700'}`} data-testid={testid}>{label}</span>
}

function useInvalidate() {
  const qc = useQueryClient()
  return () => { ['gate-me', 'gate-approvals', 'gate-records', 'inbox-count', 'inbox'].forEach((k) => qc.invalidateQueries({ queryKey: [k] })) }
}

function useAct() {
  const { t } = useI18n()
  const refresh = useInvalidate()
  return useMutation({
    mutationFn: ({ path, body }) => api.post(path, body || {}).then((r) => r.data),
    onSuccess: (_, v) => { toast.success(v.done || t('gate.done')); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not save it')),
  })
}

/* ─────────────────────────────────────────────────────────────── my gate passes */

function PassForm({ me }) {
  const { t } = useI18n()
  const refresh = useInvalidate()
  const [f, setF] = useState({ kind: 'personal', day: me.today, out_time: '', back_time: '', reason: '' })
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const send = useMutation({
    mutationFn: () => api.post('/api/gate/passes', f).then((r) => r.data),
    onSuccess: () => { toast.success(t('gate.sent')); setF((x) => ({ ...x, out_time: '', back_time: '', reason: '' })); setErrors({}); setFormError(''); refresh() },
    onError: (e) => {
      const r = splitErrors(e, ['kind', 'day', 'out_time', 'back_time', 'reason'], 'Could not send the gate pass')
      setErrors(r.fields); setFormError(r.text); toast.error(r.toast); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      day: { required: true, label: t('gate.day'), minDate: me.today, maxDate: plusDays(me.today, 30), minDateText: 'Today or a day in the next 30 days', maxDateText: 'Today or a day in the next 30 days' },
      out_time: { required: true, label: t('gate.out') },
      back_time: { required: true, label: t('gate.back') },
      reason: { max: 300 },
    })
    if (!errs.out_time && !errs.back_time) {
      let mins = toMin(f.back_time) - toMin(f.out_time)
      if (mins <= 0) mins += 1440
      if (mins < 10 || mins > 8 * 60) errs.back_time = 'Between 10 minutes and 8 hours out'
    }
    if (!errs.reason && /[<>]/.test(f.reason)) errs.reason = "Can't contain < or >"
    setFormError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    send.mutate()
  }
  const field = (k, label, input) => (
    <div>
      <label htmlFor={`gp-${k}`} className={`label ${k === 'reason' ? '' : 'label-req'}`}>{label}</label>
      {input}
      <FieldError id={`gp-${k}-error`} text={errors[k]} />
    </div>
  )
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} data-testid="gate-pass-form" noValidate>
      <h2 className="font-semibold text-slate-900">{t('gate.new')}</h2>
      <fieldset>
        <legend className="label">{t('gate.kind')}</legend>
        <div className="flex flex-wrap gap-2">
          {['personal', 'official', 'medical'].map((k) => (
            <label key={k} className={`flex items-center gap-2 rounded-lg border px-3 min-h-11 sm:min-h-9 text-sm cursor-pointer ${f.kind === k ? 'border-brand-500 bg-brand-50 text-brand-800' : 'border-slate-200'}`}>
              <input type="radio" name="gp-kind" value={k} checked={f.kind === k} onChange={set('kind')} data-testid={`gate-kind-${k}`} /> {t(`gate.kind.${k}`)}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {field('day', t('gate.day'), <input id="gp-day" type="date" className="input min-h-11 sm:min-h-0" min={me.today} max={plusDays(me.today, 30)} value={f.day} onChange={set('day')} {...errProps('gp-day', errors.day)} data-testid="gate-day" />)}
        {field('out_time', t('gate.out'), <input id="gp-out_time" type="time" className="input min-h-11 sm:min-h-0" value={f.out_time} onChange={set('out_time')} {...errProps('gp-out_time', errors.out_time)} data-testid="gate-out" />)}
        {field('back_time', t('gate.back'), <input id="gp-back_time" type="time" className="input min-h-11 sm:min-h-0" value={f.back_time} onChange={set('back_time')} {...errProps('gp-back_time', errors.back_time)} data-testid="gate-back" />)}
      </div>
      {field('reason', t('gate.reason'), <input id="gp-reason" className="input min-h-11 sm:min-h-0" maxLength={300} placeholder={t('gate.reason_ph')} value={f.reason} onChange={set('reason')} {...errProps('gp-reason', errors.reason)} data-testid="gate-reason" />)}
      {f.kind === 'personal' && <p className="text-xs text-slate-600">{t('gate.personal_note')}</p>}
      <FormError text={formError} testid="gate-pass-error" />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending || !f.out_time || !f.back_time} data-testid="gate-send">
        {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {t('gate.send')}
      </button>
    </form>
  )
}

export function PassRow({ p, actions, showName = false }) {
  const { t } = useI18n()
  return (
    <li className="py-3 flex flex-wrap items-start gap-x-3 gap-y-1" data-testid={`gate-pass-${p.id}`}>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">
          {showName && p.employee ? `${p.employee.name} · ` : ''}{t(`gate.kind.${p.kind}`)} · {p.day} · {p.out_time}–{p.back_time}
        </p>
        <p className="text-xs text-slate-600 break-words">
          {[p.reason, p.out_at && t('gate.out_at', { time: p.out_at }), p.in_at && t('gate.in_at', { time: p.in_at }),
            p.minutes != null && t('gate.minutes', { n: p.minutes }), p.note].filter(Boolean).join(' · ')}
        </p>
        {p.over_allowance && <p className="text-xs font-medium text-red-700" data-testid={`gate-over-${p.id}`}>{t('gate.over')}</p>}
      </div>
      <Pill status={p.status} label={t(`gate.status.${p.status}`)} testid={`gate-status-${p.id}`} />
      {actions}
    </li>
  )
}

function MyPasses({ me }) {
  const { t } = useI18n()
  const act = useAct()
  const a = me.allowance
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-700" data-testid="gate-allowance">
        {t('gate.allowance', { used: a.used_hours, total: a.hours_per_month, gate: a.gate_hours })}
      </p>
      <PassForm me={me} />
      <section className="card p-4" aria-labelledby="gate-mine-h">
        <h2 id="gate-mine-h" className="font-semibold text-slate-900">{t('gate.tab.mine')}</h2>
        {!me.passes.length ? <EmptyState icon={DoorOpen} title={t('gate.none')} compact /> : (
          <ul className="divide-y divide-slate-100" data-testid="gate-my-passes">
            {me.passes.map((p) => (
              <PassRow key={p.id} p={p} actions={['pending', 'approved'].includes(p.status) && (
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" disabled={act.isPending}
                  onClick={() => act.mutate({ path: `/api/gate/passes/${p.id}/cancel`, done: t('gate.cancelled') })} data-testid={`gate-cancel-${p.id}`}>
                  <X size={13} aria-hidden="true" /> {t('gate.cancel')}
                </button>
              )} />
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── my visitors */

export function VisitorRow({ v, actions }) {
  const { t } = useI18n()
  return (
    <li className="py-3 flex flex-wrap items-start gap-x-3 gap-y-1" data-testid={`gate-visitor-${v.id}`}>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">{v.name}{v.company ? ` · ${v.company}` : ''}{v.people > 1 ? ` · ${v.people}` : ''}</p>
        <p className="text-xs text-slate-600 break-words">
          {[v.purpose, v.host && t('gate.v.host', { name: v.host.name }), v.expected_on, v.badge && `#${v.badge}`,
            v.in_at && `→ ${v.in_at}`, v.out_at && `← ${v.out_at}`, v.host_note].filter(Boolean).join(' · ')}
        </p>
      </div>
      <Pill status={v.status} label={t(`gate.v.status.${v.status}`)} testid={`gate-vstatus-${v.id}`} />
      {actions}
    </li>
  )
}

export function HostAnswer({ v }) {
  const { t } = useI18n()
  const act = useAct()
  if (v.status !== 'waiting') return null
  return (
    <span className="flex flex-wrap gap-2">
      <button type="button" className="btn-primary min-h-11 sm:min-h-0 text-xs" disabled={act.isPending} data-testid={`gate-allow-${v.id}`}
        onClick={() => act.mutate({ path: `/api/gate/visitors/${v.id}/allow`, done: t('gate.v.answered') })}>{t('gate.v.allow')}</button>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" disabled={act.isPending} data-testid={`gate-decline-${v.id}`}
        onClick={() => act.mutate({ path: `/api/gate/visitors/${v.id}/decline`, done: t('gate.v.answered') })}>{t('gate.v.decline')}</button>
    </span>
  )
}

function InviteForm({ me }) {
  const { t, lang } = useI18n()
  const refresh = useInvalidate()
  // a host invites to their own site or a gate they keep (HR: any of their sites)
  const sites = me.is_hr ? me.sites : me.sites.filter((s) => s.id === me.site?.id || me.desk_sites.some((d) => d.id === s.id))
  const blank = { name: '', phone: '', company: '', purpose: '', people: 1, vehicle: '', location_id: me.site?.id || sites[0]?.id || '', expected_on: me.today, language: lang }
  const [f, setF] = useState(blank)
  const [errors, setErrors] = useState({})
  const [code, setCode] = useState(null)
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const send = useMutation({
    mutationFn: () => api.post('/api/gate/visitors/invite', { ...f, location_id: Number(f.location_id) || null, people: Number(f.people) || 1 }).then((r) => r.data),
    onSuccess: (v) => { setCode({ code: v.code, name: v.name }); setF(blank); setErrors({}); refresh() },
    onError: (e) => { const r = splitErrors(e, Object.keys(blank), 'Could not invite the visitor'); setErrors(r.fields); toast.error(r.toast); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      name: { required: true, label: t('gate.v.name'), min: 2, max: 100 },
      company: { max: 120 }, purpose: { required: true, label: t('gate.v.purpose'), min: 3, max: 200 }, vehicle: { max: 20 }, phone: { max: 20 },
      people: { label: t('gate.v.people'), integer: true, minNum: 1, maxNum: 50 },
      expected_on: { required: true, label: t('gate.v.date'), minDate: me.today, maxDate: plusDays(me.today, 60), minDateText: 'Today or a day in the next 60 days', maxDateText: 'Today or a day in the next 60 days' },
    })
    if (!errs.phone && phoneProblem(f.phone)) errs.phone = phoneProblem(f.phone)
    for (const k of ['name', 'company', 'purpose', 'vehicle']) if (!errs[k] && /[<>]/.test(f[k])) errs[k] = "Can't contain < or >"
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    send.mutate()
  }
  const input = (k, label, props = {}) => (
    <div>
      <label htmlFor={`gi-${k}`} className={`label ${props.required ? 'label-req' : ''}`}>{label}</label>
      <input id={`gi-${k}`} className="input min-h-11 sm:min-h-0" value={f[k]} onChange={set(k)} {...errProps(`gi-${k}`, errors[k])} data-testid={`gate-invite-${k}`} {...props} />
      <FieldError id={`gi-${k}-error`} text={errors[k]} />
    </div>
  )
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} data-testid="gate-invite-form" noValidate>
      <h2 className="font-semibold text-slate-900">{t('gate.v.invite')}</h2>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {input('name', t('gate.v.name'), { maxLength: 100, required: true })}
        {input('phone', t('gate.v.phone'), { maxLength: 20, inputMode: 'tel' })}
        {input('company', t('gate.v.company'), { maxLength: 120 })}
        {input('purpose', t('gate.v.purpose'), { maxLength: 200, required: true })}
        {input('people', t('gate.v.people'), { type: 'number', min: 1, max: 50, step: 1, inputMode: 'numeric' })}
        {input('vehicle', t('gate.v.vehicle'), { maxLength: 20 })}
        <div>
          <label htmlFor="gi-site" className="label">{t('gate.v.site')}</label>
          <select id="gi-site" className="input min-h-11 sm:min-h-0" value={f.location_id} onChange={set('location_id')} {...errProps('gi-site', errors.location_id)} data-testid="gate-invite-site">
            {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <FieldError id="gi-site-error" text={errors.location_id} />
        </div>
        {input('expected_on', t('gate.v.date'), { type: 'date', min: me.today, max: plusDays(me.today, 60), required: true })}
        <div>
          <label htmlFor="gi-language" className="label">{t('common.language')}</label>
          <select id="gi-language" className="input min-h-11 sm:min-h-0" value={f.language} onChange={set('language')} data-testid="gate-invite-language">
            {LANGS.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
          </select>
        </div>
      </div>
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending || f.name.trim().length < 2} data-testid="gate-invite-send">
        {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />} {t('gate.v.send')}
      </button>
      {code && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3" role="status" data-testid="gate-invite-code">
          <p className="font-semibold text-emerald-900 text-lg tracking-widest">{t('gate.v.code', { code: code.code })}</p>
          <p className="text-xs text-emerald-800">{code.name} · {t('gate.v.code_note')}</p>
        </div>
      )}
    </form>
  )
}

function MyVisitors({ me }) {
  const { t } = useI18n()
  const act = useAct()
  return (
    <div className="space-y-4">
      <section className="card p-4" aria-labelledby="gate-myv-h">
        <h2 id="gate-myv-h" className="font-semibold text-slate-900">{t('gate.tab.visitors')}</h2>
        {!me.visitors.length ? <EmptyState icon={Users} title={t('gate.v.none')} compact /> : (
          <ul className="divide-y divide-slate-100" data-testid="gate-my-visitors">
            {me.visitors.map((v) => (
              <VisitorRow key={v.id} v={v} actions={v.status === 'waiting' ? <HostAnswer v={v} /> : ['expected', 'allowed'].includes(v.status) && (
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" disabled={act.isPending}
                  onClick={() => act.mutate({ path: `/api/gate/visitors/${v.id}/cancel`, done: t('gate.cancelled') })}>{t('gate.cancel')}</button>
              )} />
            ))}
          </ul>
        )}
      </section>
      <InviteForm me={me} />
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── material */

const UNITS = ['nos', 'kg', 'm', 'litre', 'box', 'set']

export function MaterialRow({ m, actions }) {
  const { t } = useI18n()
  return (
    <li className="py-3 space-y-1" data-testid={`gate-material-${m.id}`}>
      <div className="flex flex-wrap items-start gap-x-3 gap-y-1">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">{m.number} · {t(`gate.m.kind.${m.kind}`)} · {m.purpose}</p>
          <p className="text-xs text-slate-600 break-words">
            {[m.requested_by?.name, m.party, m.carrier, m.vehicle, m.expected_back && `${t('gate.m.back_by')}: ${m.expected_back}`, m.note].filter(Boolean).join(' · ')}
          </p>
        </div>
        {m.overdue && <Pill status="not_back" label={t('gate.m.overdue')} />}
        <Pill status={m.status} label={t(`gate.m.status.${m.status}`)} testid={`gate-mstatus-${m.id}`} />
        {actions}
      </div>
      <ul className="text-xs text-slate-700 ps-3 list-disc [overflow-wrap:anywhere]">
        {m.items.map((it) => (
          <li key={it.id}>{it.description}: {it.qty} {t(`gate.unit.${it.unit}`)}{m.kind === 'returnable' && m.status !== 'approved' && m.status !== 'pending' ? ` · ${t('gate.m.back_of', { back: it.back_qty, qty: it.qty })}` : ''}</li>
        ))}
      </ul>
    </li>
  )
}

function MaterialForm({ me }) {
  const { t } = useI18n()
  const refresh = useInvalidate()
  const blank = { kind: 'returnable', purpose: '', party: '', carrier: '', vehicle: '', expected_back: '', location_id: me.site?.id || '', items: [{ description: '', qty: 1, unit: 'nos' }] }
  const [f, setF] = useState(blank)
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const setItem = (i, k) => (e) => {
    setF((x) => ({ ...x, items: x.items.map((it, j) => (j === i ? { ...it, [k]: e.target.value } : it)) }))
    setErrors((er) => ({ ...er, [`items.${i}.${k}`]: undefined }))
  }
  const send = useMutation({
    mutationFn: () => api.post('/api/gate/material', {
      ...f, location_id: Number(f.location_id) || null, expected_back: f.kind === 'returnable' ? f.expected_back || null : null,
      items: f.items.map((it) => ({ ...it, qty: Number(it.qty) || 0 })),
    }).then((r) => r.data),
    onSuccess: (m) => { toast.success(m.number); setF(blank); setErrors({}); setFormError(''); refresh() },
    onError: (e) => {
      const r = splitErrors(e, (k) => /^items\.\d+\.(description|qty)$/.test(k) || (!k.startsWith('items') && Object.keys(blank).includes(k)), 'Could not send the material pass')
      setErrors(r.fields); setFormError(r.text); toast.error(r.toast); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      purpose: { required: true, label: t('gate.m.purpose'), min: 3, max: 300 },
      party: { max: 150 }, carrier: { max: 100 }, vehicle: { max: 20 },
      ...(f.kind === 'returnable' ? { expected_back: { required: true, label: t('gate.m.back_by'), minDate: me.today, minDateText: 'Not in the past', maxDate: plusDays(me.today, 366), maxDateText: 'Within a year from today' } } : {}),
    })
    f.items.forEach((it, i) => {
      const d = checkField(it.description, { required: true, label: t('gate.m.item'), max: 200 }) || (/[<>]/.test(it.description) ? "Can't contain < or >" : '')
      if (d) errs[`items.${i}.description`] = d
      const q = checkField(it.qty, { required: true, label: t('gate.m.qty'), number: true, maxNum: 1_000_000 }) || (Number(it.qty) <= 0 ? 'More than 0' : '')
      if (q) errs[`items.${i}.qty`] = q
    })
    for (const k of ['purpose', 'party', 'carrier', 'vehicle']) if (!errs[k] && /[<>]/.test(f[k] || '')) errs[k] = "Can't contain < or >"
    setFormError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    send.mutate()
  }
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} data-testid="gate-material-form" noValidate>
      <h2 className="font-semibold text-slate-900">{t('gate.m.new')}</h2>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t('gate.m.new')}>
        {['returnable', 'non_returnable'].map((k) => (
          <label key={k} className={`flex items-center gap-2 rounded-lg border px-3 min-h-11 sm:min-h-9 text-sm cursor-pointer ${f.kind === k ? 'border-brand-500 bg-brand-50 text-brand-800' : 'border-slate-200'}`}>
            <input type="radio" name="gm-kind" value={k} checked={f.kind === k} onChange={set('kind')} data-testid={`gate-mkind-${k}`} /> {t(`gate.m.kind.${k}`)}
          </label>
        ))}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {[['purpose', 300], ['party', 150], ['carrier', 100], ['vehicle', 20]].map(([k, n]) => (
          <div key={k}>
            <label htmlFor={`gm-${k}`} className={`label ${k === 'purpose' ? 'label-req' : ''}`}>{t(`gate.m.${k}`)}</label>
            <input id={`gm-${k}`} className="input min-h-11 sm:min-h-0" maxLength={n} value={f[k]} onChange={set(k)} {...errProps(`gm-${k}`, errors[k])} data-testid={`gate-m-${k}`} />
            <FieldError id={`gm-${k}-error`} text={errors[k]} />
          </div>
        ))}
        {f.kind === 'returnable' && (
          <div>
            <label htmlFor="gm-back" className="label label-req">{t('gate.m.back_by')}</label>
            <input id="gm-back" type="date" className="input min-h-11 sm:min-h-0" min={me.today} max={plusDays(me.today, 366)} value={f.expected_back} onChange={set('expected_back')} {...errProps('gm-back', errors.expected_back)} data-testid="gate-m-back" />
            <FieldError id="gm-back-error" text={errors.expected_back} />
          </div>
        )}
        <div>
          <label htmlFor="gm-site" className="label">{t('gate.v.site')}</label>
          <select id="gm-site" className="input min-h-11 sm:min-h-0" value={f.location_id} onChange={set('location_id')}>
            {me.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </div>
      </div>
      <fieldset className="space-y-2">
        <legend className="label">{t('gate.m.items')}</legend>
        {f.items.map((it, i) => (
          <div key={i} className="flex flex-wrap items-start gap-2" data-testid={`gate-m-item-${i}`}>
            <div className="flex-1 min-w-[10rem]">
              <label htmlFor={`gm-d-${i}`} className="sr-only">{t('gate.m.item')} {i + 1}</label>
              <input id={`gm-d-${i}`} className="input min-h-11 sm:min-h-0" placeholder={t('gate.m.item')} maxLength={200} value={it.description} onChange={setItem(i, 'description')} {...errProps(`gm-d-${i}`, errors[`items.${i}.description`])} />
              <FieldError id={`gm-d-${i}-error`} text={errors[`items.${i}.description`]} />
            </div>
            <div className="w-24">
              <label htmlFor={`gm-q-${i}`} className="sr-only">{t('gate.m.qty')}</label>
              <input id={`gm-q-${i}`} type="number" min="0" max="1000000" step="any" inputMode="decimal" className="input min-h-11 sm:min-h-0" value={it.qty} onChange={setItem(i, 'qty')} {...errProps(`gm-q-${i}`, errors[`items.${i}.qty`])} />
              <FieldError id={`gm-q-${i}-error`} text={errors[`items.${i}.qty`]} />
            </div>
            <div className="w-28">
              <label htmlFor={`gm-u-${i}`} className="sr-only">{t('gate.m.unit')}</label>
              <select id={`gm-u-${i}`} className="input min-h-11 sm:min-h-0" value={it.unit} onChange={setItem(i, 'unit')}>
                {UNITS.map((u) => <option key={u} value={u}>{t(`gate.unit.${u}`)}</option>)}
              </select>
            </div>
            {f.items.length > 1 && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setF((x) => ({ ...x, items: x.items.filter((_, j) => j !== i) }))}>
                <Trash2 size={14} aria-hidden="true" /><span className="sr-only">{t('gate.m.remove')}</span>
              </button>
            )}
          </div>
        ))}
        {f.items.length < 50 && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => setF((x) => ({ ...x, items: [...x.items, { description: '', qty: 1, unit: 'nos' }] }))} data-testid="gate-m-add">
            <Plus size={14} aria-hidden="true" /> {t('gate.m.add')}
          </button>
        )}
      </fieldset>
      <FormError text={formError} testid="gate-material-error" />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending} data-testid="gate-m-send">
        {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {t('gate.m.send')}
      </button>
    </form>
  )
}

function MyMaterial({ me }) {
  const { t } = useI18n()
  const act = useAct()
  return (
    <div className="space-y-4">
      <MaterialForm me={me} />
      <section className="card p-4">
        <h2 className="font-semibold text-slate-900">{t('gate.tab.material')}</h2>
        {!me.material.length ? <EmptyState icon={Package} title={t('gate.m.none')} compact /> : (
          <ul className="divide-y divide-slate-100" data-testid="gate-my-material">
            {me.material.map((m) => (
              <MaterialRow key={m.id} m={m} actions={['pending', 'approved'].includes(m.status) && (
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" disabled={act.isPending}
                  onClick={() => act.mutate({ path: `/api/gate/material/${m.id}/cancel`, done: t('gate.cancelled') })}>{t('gate.cancel')}</button>
              )} />
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── to approve */

function Decide({ path, id }) {
  const { t } = useI18n()
  const act = useAct()
  const [note, setNote] = useState('')
  return (
    <span className="flex flex-wrap items-center gap-2">
      <label htmlFor={`gd-note-${id}`} className="sr-only">Note</label>
      <input id={`gd-note-${id}`} className="input min-h-11 sm:min-h-0 w-full sm:w-40 text-xs" placeholder="Note (optional)" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      <button type="button" className="btn-primary min-h-11 sm:min-h-0 text-xs" disabled={act.isPending} data-testid={`${id}-approve`}
        onClick={() => act.mutate({ path: `${path}/approve`, body: { note: note || null } })}>{t('gate.approve')}</button>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" disabled={act.isPending} data-testid={`${id}-reject`}
        onClick={() => act.mutate({ path: `${path}/reject`, body: { note: note || null } })}>{t('gate.reject')}</button>
    </span>
  )
}

function Approve() {
  const { t } = useI18n()
  const q = useQuery({ queryKey: ['gate-approvals'], queryFn: () => api.get('/api/gate/approvals').then((r) => r.data), refetchInterval: 30_000 })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const { passes, material, visitors } = q.data
  if (!passes.length && !material.length && !visitors.length) return <div className="card"><EmptyState icon={CheckCheck} title={t('gate.nothing')} testid="gate-approve-empty" /></div>
  return (
    <section className="card p-4" data-testid="gate-approve">
      <ul className="divide-y divide-slate-100">
        {visitors.map((v) => <VisitorRow key={`v${v.id}`} v={v} actions={<HostAnswer v={v} />} />)}
        {passes.map((p) => <PassRow key={`p${p.id}`} p={p} showName actions={<Decide path={`/api/gate/passes/${p.id}`} id={`gate-pass-${p.id}`} />} />)}
        {material.map((m) => <MaterialRow key={`m${m.id}`} m={m} actions={<Decide path={`/api/gate/material/${m.id}`} id={`gate-mat-${m.id}`} />} />)}
      </ul>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── records and staff (HR; English) */

function Records({ me }) {
  const isHR = me.is_hr
  const [f, setF] = useState({ kind: 'passes', start: '', end: today(), location_id: '', status: '', over: false })
  const [month, setMonth] = useState(today().slice(0, 7))
  const params = { ...f, start: f.start || undefined, end: f.end || undefined, location_id: f.location_id || undefined, status: f.status || undefined, over: f.over || undefined }
  const badRange = f.kind !== 'material' && !!f.start && !!f.end && f.start > f.end
  const q = useQuery({
    queryKey: ['gate-records', params], enabled: !badRange,
    queryFn: () => api.get('/api/gate/records', { params }).then((r) => ({ rows: r.data, total: Number(r.headers?.['x-total-count']) || r.data.length })),
  })
  const rep = useQuery({
    queryKey: ['gate-report', month, f.location_id], enabled: isHR && f.kind === 'passes' && /^\d{4}-\d{2}$/.test(month),
    queryFn: () => api.get('/api/gate/report', { params: { year: Number(month.slice(0, 4)), month: Number(month.slice(5, 7)), location_id: f.location_id || undefined } }).then((r) => r.data),
  })
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))
  return (
    <div className="space-y-4" data-testid="gate-records">
      <div className="card p-4 flex flex-wrap items-end gap-3">
        {isHR && (
          <div><label htmlFor="gr-kind" className="label">Records</label>
            <select id="gr-kind" className="input" value={f.kind} onChange={set('kind')} data-testid="gate-records-kind">
              <option value="passes">Gate Passes</option><option value="visitors">Visitors</option><option value="material">Material Passes</option>
            </select></div>
        )}
        {f.kind !== 'material' && (
          <div><label htmlFor="gr-start" className="label">From</label>
            <input id="gr-start" type="date" className="input" max={f.end || undefined} value={f.start} onChange={set('start')} {...errProps('gr-start', badRange ? 'On or before the To date' : undefined)} data-testid="gate-records-start" />
            <FieldError id="gr-start-error" text={badRange ? 'On or before the To date' : undefined} /></div>
        )}
        {f.kind !== 'material' && <div><label htmlFor="gr-end" className="label">To</label><input id="gr-end" type="date" className="input" min={f.start || undefined} value={f.end} onChange={set('end')} /></div>}
        <div><label htmlFor="gr-site" className="label">Site</label>
          <select id="gr-site" className="input" value={f.location_id} onChange={set('location_id')}>
            <option value="">All</option>{me.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select></div>
        <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0"><input type="checkbox" checked={f.over} onChange={set('over')} data-testid="gate-records-over" />
          {f.kind === 'material' ? 'Late Only' : 'Past Short-Leave Hours Only'}</label>
      </div>
      <section className="card p-4">
        {badRange ? <EmptyState icon={ClipboardList} title="Check the Dates" text="The From date is after the To date." compact />
          : q.isError ? <LoadError error={q.error} onRetry={q.refetch} /> : q.isLoading || !q.data ? <LoadingSpinner /> : !q.data.rows.length ? <EmptyState icon={ClipboardList} title="Nothing in This Period" text="Change the dates or the site to see more." compact /> : (
          <>
            {q.data.total > q.data.rows.length && (
              <p className="text-sm text-amber-800 bg-amber-50 rounded-lg px-3 py-2 mb-2" role="status" data-testid="gate-records-capped">
                Showing the newest {q.data.rows.length.toLocaleString()} of {q.data.total.toLocaleString()}. Narrow the dates or pick a site to see the rest.
              </p>
            )}
            <ul className="divide-y divide-slate-100">
              {f.kind === 'passes' && q.data.rows.map((p) => <PassRow key={p.id} p={p} showName />)}
              {f.kind === 'visitors' && q.data.rows.map((v) => <VisitorRow key={v.id} v={v} />)}
              {f.kind === 'material' && q.data.rows.map((m) => <MaterialRow key={m.id} m={m} />)}
            </ul>
          </>
        )}
      </section>
      {isHR && f.kind === 'passes' && (
        <section className="card p-4 space-y-3" aria-labelledby="gr-rep-h">
          <div className="flex flex-wrap items-end gap-3">
            <h2 id="gr-rep-h" className="font-semibold text-slate-900 flex-1">Month Report</h2>
            <label htmlFor="gr-month" className="sr-only">Month</label>
            <input id="gr-month" type="month" className="input w-full sm:w-44" value={month} onChange={(e) => setMonth(e.target.value)} data-testid="gate-report-month" />
          </div>
          {rep.isLoading ? <LoadingSpinner size="sm" /> : rep.isError ? <LoadError error={rep.error} onRetry={rep.refetch} retrying={rep.isFetching} compact fallback="Could not load the month report" testId="gate-report-error" /> : !rep.data?.length ? <p className="text-sm text-slate-500">No gate passes used this month.</p> : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-sm" data-testid="gate-report">
                <thead><tr className="text-start text-xs text-slate-500">
                  {['Employee', 'Passes', 'Personal (Min)', 'Company Work (Min)', 'Medical (Min)', 'Not Back', ''].map((h) => <th key={h} scope="col" className="px-2 py-1 text-start">{h}</th>)}
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {rep.data.map((r) => (
                    <tr key={r.employee.id}>
                      <td className="px-2 py-1.5 max-w-[14rem] truncate" title={r.employee.name}>{r.employee.name}{r.employee.code ? ` (${r.employee.code})` : ''}</td>
                      <td className="px-2 py-1.5">{r.passes}</td><td className="px-2 py-1.5">{r.personal_minutes}</td>
                      <td className="px-2 py-1.5">{r.official_minutes}</td><td className="px-2 py-1.5">{r.medical_minutes}</td>
                      <td className="px-2 py-1.5">{r.not_back}</td>
                      <td className="px-2 py-1.5">{r.over_allowance && <Pill status="not_back" label="Past short-leave hours" />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  )
}

function Staff() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['gate-staff'], queryFn: () => api.get('/api/gate/staff').then((r) => r.data) })
  const [who, setWho] = useState('')
  const [site, setSite] = useState('')
  const save = useMutation({
    mutationFn: ({ id, location_id }) => api.put(`/api/gate/staff/${id}`, { location_id }).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['gate-staff'], d); setWho(''); toast.success('Saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save the gate duty')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const sites = q.data.sites
  return (
    <section className="card p-4 space-y-3" data-testid="gate-staff">
      <div>
        <h2 className="font-semibold text-slate-900">Gate Staff</h2>
        <p className="text-sm text-slate-600">People who keep a site's gate. They get the <Link to="/gate/desk" className="text-brand-700 underline">Gate desk</Link> for that site; HR sees every site.</p>
      </div>
      {!q.data.staff.length ? <EmptyState icon={ShieldCheck} title="No Gate Staff Yet" text="Give someone gate duty below and they get the Gate Desk for that site." compact /> : (
        <ul className="divide-y divide-slate-100">
          {q.data.staff.map((s) => (
            <li key={s.id} className="py-2 flex flex-wrap items-center gap-3" data-testid={`gate-staff-${s.id}`}>
              <span className="flex-1 min-w-0 text-sm [overflow-wrap:anywhere]">{s.name}{s.code ? ` (${s.code})` : ''} · {s.site}</span>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" disabled={save.isPending} onClick={() => save.mutate({ id: s.id, location_id: null })}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex-1 min-w-0 sm:min-w-[12rem]"><label htmlFor="gs-who" className="label">Employee</label>
          <EmployeePick id="gs-who" value={who} onChange={(e) => setWho(e.target.value)} data-testid="gate-staff-who" placeholder="Choose…" /></div>
        <div className="min-w-[10rem]"><label htmlFor="gs-site" className="label">Site</label>
          <select id="gs-site" className="input" value={site} onChange={(e) => setSite(e.target.value)} data-testid="gate-staff-site">
            <option value="">Choose…</option>{sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select></div>
        <button type="button" className="btn-primary" disabled={!who || !site || save.isPending} onClick={() => save.mutate({ id: Number(who), location_id: Number(site) })} data-testid="gate-staff-add">
          <ShieldCheck size={14} aria-hidden="true" /> Give Gate Duty
        </button>
      </div>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function Gate() {
  const { t } = useI18n()
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const q = useQuery({ queryKey: ME, queryFn: () => api.get('/api/gate/me').then((r) => r.data), refetchInterval: 60_000 })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} fallback={t('gate.error')} />
  const me = q.data
  const manager = me.is_hr || user?.role === 'manager'
  const waiting = (me.counts?.to_approve || 0) + (me.counts?.visitors_waiting || 0)
  const tabs = [
    ['mine', t('gate.tab.mine'), DoorOpen], ['visitors', t('gate.tab.visitors'), Users], ['material', t('gate.tab.material'), Package],
    ...(manager || waiting ? [['approve', `${t('gate.tab.approve')}${waiting ? ` (${waiting})` : ''}`, CheckCheck]] : []),
    ...(manager ? [['records', 'Records', ClipboardList]] : []),
    ...(me.is_hr ? [['staff', 'Gate Staff', ShieldCheck]] : []),
  ]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'mine'
  return (
    <div className="space-y-4 max-w-4xl">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex-1 min-w-[min(100%,14rem)]">
          <h1 className="text-2xl font-bold text-slate-900 [overflow-wrap:anywhere]">{t('gate.title')}</h1>
          <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">{t('gate.subtitle')}</p>
        </div>
        {me.desk_sites.length > 0 && <Link to="/gate/desk" className="btn-secondary min-h-11 sm:min-h-0" data-testid="gate-open-desk"><ShieldCheck size={15} aria-hidden="true" /> {t('gate.desk.title')}</Link>}
      </div>
      <div className="flex sm:gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden" role="tablist" aria-label={t('gate.title')}>
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`gate-tab-${key}`} onClick={() => setParams({ tab: key })}
            className={`flex items-center gap-1.5 px-2.5 sm:px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} className="hidden sm:block" aria-hidden="true" /> {label}
          </button>
        ))}
      </div>
      {tab === 'mine' && <MyPasses me={me} />}
      {tab === 'visitors' && <MyVisitors me={me} />}
      {tab === 'material' && <MyMaterial me={me} />}
      {tab === 'approve' && <Approve />}
      {tab === 'records' && <Records me={me} />}
      {tab === 'staff' && <Staff />}
    </div>
  )
}
