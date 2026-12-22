// Roadmap 38 A: HR's leave types (add, edit, switch off), per company
import { useEffect, useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { CalendarPlus, Loader2, Pencil, Plus, ShieldCheck, Trash2, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { confirmDiscard, focusFirstError, invalidProps } from '../services/validate'
import { BUILTIN_CODES, leaveRulesText, leaveTypeName } from '../services/leaveTypes'
import { useI18n } from '../i18n'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from './LoadingSpinner'
import EmptyState from './EmptyState'
import { FormError } from './expenseCommon'
import { useConfirm } from './hiringCommon'

const OTHER_LANGS = [['hi', 'हिन्दी'], ['ar', 'العربية'], ['mr', 'मराठी'], ['ta', 'தமிழ்'], ['te', 'తెలుగు'],
  ['kn', 'ಕನ್ನಡ'], ['bn', 'বাংলা'], ['ml', 'മലയാളം'], ['ur', 'اردو']]
const CODE_RE = /^[a-z][a-z0-9_]{1,19}$/
const MUSTER_RE = /^[A-Za-z0-9()/.\-½]{1,8}$/
const RESERVED = ['paid', 'unpaid', 'lop', 'on', 'leave', 'half', 'holiday', 'weekend', 'present', 'absent', 'late',
  'pending', 'types', 'approve', 'reject', 'cancel', 'withdraw', 'balance', 'history', 'request', 'extras']
const SHARES = [[1, 'full'], [0.5, 'half'], [0, 'unpaid']]
// the muster's own codes (present, absent, holiday ...): the server refuses them too
const SYSTEM_MUSTER = ['P', 'A', 'H', 'WO', 'LOP', 'HD', 'LV']
const EMPTY = { names: { en: '' }, code: '', entity_id: '', kind: 'yearly', days: '', day_basis: 'working', pay: 'full',
  pay_tiers: [], over_balance: 'lop', carry_cap: '', muster_code: '', half_day_allowed: true, encashable: false,
  needs_hr: false, hide_from_team: false, holidays: 'charged', gender: '', min_service_days: '', times_per_service: '',
  worked_days_12m: '', event: '', reduced_days: '' }
const EVENTS = ['delivery', 'birth', 'adoption', 'death', 'marriage']
// 38 C: whole-number rules and their ranges (the server's too)
const WHOLE = [['min_service_days', 'lt.f.service', 1, 3650], ['times_per_service', 'lt.f.times', 1, 20],
  ['worked_days_12m', 'lt.f.worked', 1, 366]]
const badWhole = (v, lo, hi) => !/^\d+$/.test(String(v)) || Number(v) < lo || Number(v) > hi
const whole = (v) => (v === '' || v === null || v === undefined ? null : Number(v))

const num = (v) => (v === '' || v === null || v === undefined ? null : Number(v))
const badNum = (v, lo, hi) => !Number.isFinite(Number(v)) || Number(v) < lo || Number(v) > hi
const notHalf = (v) => Number(v) * 2 !== Math.trunc(Number(v) * 2)
const shareKey = (s) => (Number(s) >= 1 ? 'full' : Number(s) > 0 ? 'half' : 'unpaid')

function startOf(type) {
  if (!type) return EMPTY
  return {
    names: { ...(type.names || {}), en: type.names?.en || type.name || '' }, code: type.code,
    entity_id: type.entity_id ? String(type.entity_id) : '', kind: type.kind, days: type.days ?? '',
    day_basis: type.day_basis, pay: type.pay, pay_tiers: (type.pay_tiers || []).map((x) => ({ days: String(x.days), share: x.share })),
    over_balance: type.over_balance, carry_cap: type.carry_cap ?? '', muster_code: type.muster_code || '',
    half_day_allowed: !!type.half_day_allowed, encashable: !!type.encashable, needs_hr: !!type.needs_hr,
    hide_from_team: !!type.hide_from_team, holidays: type.holidays || 'charged', gender: type.gender || '',
    min_service_days: type.min_service_days ?? '', times_per_service: type.times_per_service ?? '',
    worked_days_12m: type.worked_days_12m ?? '', event: type.event || '', reduced_days: type.reduced_days ?? '',
  }
}

function AdvisorBadge({ testid }) {
  const { t } = useI18n()
  return (
    <span className="ms-2 inline-flex items-center gap-1 rounded bg-amber-50 px-1.5 py-0.5 text-xs font-normal text-amber-800"
      data-testid={testid}><ShieldCheck size={12} aria-hidden="true" /> {t('lt.advisor')}</span>
  )
}

function Msg({ id, text }) {
  return text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null
}

function TypeForm({ type, meta, onDone, onDirty }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const start = startOf(type)
  const [f, setF] = useState(start)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [showNames, setShowNames] = useState(OTHER_LANGS.some(([l]) => start.names[l]))
  const builtin = !!type?.builtin
  const used = !!type?.used
  const locked = type?.locked_rules || []                 // leave was taken: pay, steps, basis and company stay
  const canPay = meta.can_change_pay !== false            // pay fields need HR's pay access
  const yearly = f.kind === 'yearly'
  const hasDays = f.kind === 'yearly' || f.kind === 'per_event'
  const perEvent = f.kind === 'per_event'
  const dirty = JSON.stringify(f) !== JSON.stringify(start)
  useEffect(() => { onDirty?.(dirty) }, [dirty, onDirty])
  const set = (patch) => {
    setF((x) => ({ ...x, ...patch }))
    setErrs((er) => { const n = { ...er }; for (const k of Object.keys(patch)) delete n[k]; return n })
  }
  const setName = (lang, v) => { setF((x) => ({ ...x, names: { ...x.names, [lang]: v } })); setErrs((er) => ({ ...er, [`names.${lang}`]: '' })) }
  const setTier = (i, patch) => {
    setF((x) => ({ ...x, pay_tiers: x.pay_tiers.map((s, j) => (j === i ? { ...s, ...patch } : s)) }))
    setErrs((er) => ({ ...er, [`pay_tiers.${i}.days`]: '' }))
  }

  const check = () => {
    const e = {}
    const en = (f.names.en || '').trim()
    if (!en && !builtin) e['names.en'] = t('lt.err.name')
    for (const [l, v] of Object.entries(f.names)) {
      const s = (v || '').trim()
      if (s && (/[<>]/.test(s) || /^[=+\-@]/.test(s))) e[`names.${l}`] = t('lt.err.plain')
    }
    if (!type || (!builtin && !used)) {
      if (!CODE_RE.test(f.code)) e.code = t('lt.err.code')
      else if (!type && (BUILTIN_CODES.includes(f.code) || RESERVED.includes(f.code))) e.code = t('lt.err.code_taken')
    }
    if (!builtin && !meta.all_companies && !f.entity_id) e.entity_id = t('lt.err.company')
    if (hasDays && (f.days === '' || badNum(f.days, 0.5, 366))) e.days = t('lt.err.days')
    else if (hasDays && notHalf(f.days)) e.days = t('lt.err.half')
    if (yearly && f.carry_cap !== '' && badNum(f.carry_cap, 0, 366)) e.carry_cap = t('lt.err.carry')
    else if (yearly && f.carry_cap !== '' && notHalf(f.carry_cap)) e.carry_cap = t('lt.err.half')
    const m = f.muster_code.trim().toUpperCase()
    if (m && !MUSTER_RE.test(m)) e.muster_code = t('lt.err.muster')
    else if (m && m !== (start.muster_code || '').toUpperCase() && type?.code !== 'wfh' && (SYSTEM_MUSTER.includes(m) || m.startsWith('P'))) {
      e.muster_code = t('lt.err.muster_system')
    }
    f.pay_tiers.forEach((s, i) => {
      if (s.days === '' || badNum(s.days, 0.5, 366)) e[`pay_tiers.${i}.days`] = t('lt.err.days')
      else if (notHalf(s.days)) e[`pay_tiers.${i}.days`] = t('lt.err.half')
    })
    if (!builtin) {
      for (const [k, , lo, hi] of WHOLE) if (f[k] !== '' && badWhole(f[k], lo, hi)) e[k] = t('lt.err.whole', { lo, hi })
      if (perEvent && f.reduced_days !== '') {
        if (badNum(f.reduced_days, 0.5, 366)) e.reduced_days = t('lt.err.days')
        else if (notHalf(f.reduced_days)) e.reduced_days = t('lt.err.half')
        else if (f.days !== '' && Number(f.reduced_days) >= Number(f.days)) e.reduced_days = t('lt.err.reduced')
      }
    }
    return e
  }

  const body = () => {
    const names = Object.fromEntries(Object.entries(f.names).map(([l, v]) => [l, (v || '').trim()]).filter(([, v]) => v))
    const namesChanged = JSON.stringify(f.names) !== JSON.stringify(start.names)
    const common = {
      half_day_allowed: f.half_day_allowed, needs_hr: f.needs_hr, hide_from_team: f.hide_from_team,
      muster_code: f.muster_code.trim() || null,
      ...(namesChanged || !builtin ? { names } : {}),
      ...(yearly ? { days: num(f.days), carry_cap: num(f.carry_cap), encashable: f.encashable } : {}),
      ...(builtin && yearly ? { holidays: f.holidays } : {}),
    }
    if (builtin) return common
    return {
      ...common, ...(type && used ? {} : { code: f.code.trim() }), entity_id: f.entity_id ? Number(f.entity_id) : null,
      ...(type && used ? {} : { kind: f.kind }), days: hasDays ? num(f.days) : null, day_basis: f.day_basis,
      pay: f.pay, over_balance: f.over_balance,
      pay_tiers: f.pay_tiers.map((s) => ({ days: Number(s.days), share: Number(s.share) })),
      holidays: f.holidays, gender: f.gender || null, event: f.event || null,
      min_service_days: whole(f.min_service_days), times_per_service: whole(f.times_per_service),
      worked_days_12m: whole(f.worked_days_12m), reduced_days: perEvent ? num(f.reduced_days) : null,
    }
  }

  const save = useMutation({
    mutationFn: (data) => (type
      ? api.put(`/api/leaves/types/${type.code}`, data, { headers: { 'If-Match': `"${type.version || '0'}"` } })
      : api.post('/api/leaves/types', data)),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['leave-types'] })
      qc.invalidateQueries({ queryKey: ['leave-types-admin'] })
      qc.invalidateQueries({ queryKey: ['leave-balance'] })
      toast.success(t(type ? 'lt.saved' : 'lt.added', { name: r.data.names?.en || r.data.name }))
      if (r.data.balances_changed > 0) toast.success(t('lt.balances_changed', { n: r.data.balances_changed }), { duration: 6000 })
      onDone()
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      setErrs(fe)
      const shown = (k) => k.startsWith('names.') || k.startsWith('pay_tiers.') || ['code', 'entity_id', 'kind', 'days',
        'day_basis', 'pay', 'over_balance', 'carry_cap', 'muster_code', 'holidays', 'gender', 'min_service_days',
        'times_per_service', 'worked_days_12m', 'event', 'reduced_days'].includes(k)
      setFormErr(Object.keys(fe).length && Object.keys(fe).every(shown) ? '' : errorText(e, t('lt.save_failed')))
      focusFirstError()
    },
  })

  const submit = (e) => {
    e.preventDefault()
    const found = check()
    setErrs(found)
    setFormErr('')
    if (Object.keys(found).length) {
      if (Object.keys(found).some((k) => k.startsWith('names.') && k !== 'names.en')) setShowNames(true)
      focusFirstError()
      return
    }
    save.mutate(body())
  }
  const close = () => { if (confirmDiscard(dirty)) onDone() }
  const err = (k) => errs[k]
  const fixed = builtin ? t('lt.f.builtin_note') : null
  const holidaysField = (
    <div>
      <label htmlFor="lt-holidays" className="label">{t('lt.f.holidays')}</label>
      <select id="lt-holidays" className="input" value={f.holidays} disabled={locked.includes('holidays')}
        onChange={(e) => set({ holidays: e.target.value })} data-testid="lt-holidays" {...invalidProps('lt-holidays', err('holidays'))}>
        {['charged', 'skipped'].map((k) => <option key={k} value={k}>{t(`lt.holidays.${k}`)}</option>)}
      </select>
      <Msg id="lt-holidays" text={err('holidays')} />
    </div>
  )

  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="lt-form"
      onKeyDown={(e) => { if (e.key === 'Escape') close() }}>
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold text-slate-800 [overflow-wrap:anywhere]">{type ? t('lt.edit_name', { name: start.names.en || type.code }) : t('lt.add')}</h3>
        <button type="button" onClick={close} aria-label={t('lt.close')} className="p-1 text-slate-400 hover:text-slate-600"><X size={18} /></button>
      </div>
      {fixed && <p className="text-xs text-slate-500" data-testid="lt-builtin-note">{fixed}</p>}
      {locked.length > 0 && <p className="text-xs text-amber-700" data-testid="lt-locked-note">{t('lt.f.locked_note')}</p>}
      {!canPay && <p className="text-xs text-slate-500" data-testid="lt-pay-note">{t('lt.f.pay_note')}</p>}
      {type?.advisor && <p className="text-xs text-amber-800" data-testid="lt-advisor-note">{t('lt.advisor_note')}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="lt-name-en" className={`label ${builtin ? '' : 'label-req'}`}>{t('lt.f.name')}</label>
          <input id="lt-name-en" className="input" maxLength={60} value={f.names.en || ''} onChange={(e) => setName('en', e.target.value)}
            placeholder={t('lt.f.name_ph')} data-testid="lt-name" {...invalidProps('lt-name-en', err('names.en'))} />
          <Msg id="lt-name-en" text={err('names.en')} />
        </div>
        <div>
          <label htmlFor="lt-code" className={`label ${builtin || used ? '' : 'label-req'}`}>{t('lt.f.code')}</label>
          <input id="lt-code" className="input font-mono" maxLength={20} value={f.code} disabled={builtin || used}
            onChange={(e) => set({ code: e.target.value.toLowerCase().replace(/\s+/g, '_') })} placeholder="marriage"
            aria-describedby={err('code') ? 'lt-code-error' : 'lt-code-hint'} data-testid="lt-code"
            aria-invalid={err('code') ? true : undefined} />
          {err('code') ? <Msg id="lt-code" text={err('code')} /> : <p id="lt-code-hint" className="mt-1 text-xs text-slate-500">{t('lt.f.code_hint')}</p>}
        </div>
      </div>

      <div>
        <button type="button" className="text-sm text-brand-600 hover:underline" aria-expanded={showNames}
          onClick={() => setShowNames((v) => !v)} data-testid="lt-names-toggle">{t('lt.f.names')}</button>
        {showNames && (
          <div className="mt-2 grid gap-3 sm:grid-cols-3">
            {OTHER_LANGS.map(([l, word]) => (
              <div key={l}>
                <label htmlFor={`lt-name-${l}`} className="label">{word}</label>
                <input id={`lt-name-${l}`} className="input" maxLength={60} value={f.names[l] || ''} dir="auto"
                  onChange={(e) => setName(l, e.target.value)} {...invalidProps(`lt-name-${l}`, err(`names.${l}`))} />
                <Msg id={`lt-name-${l}`} text={err(`names.${l}`)} />
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {!builtin && (
          <div>
            <label htmlFor="lt-entity" className={`label ${meta.all_companies ? '' : 'label-req'}`}>{t('lt.f.company')}</label>
            <select id="lt-entity" className="input" value={f.entity_id} onChange={(e) => set({ entity_id: e.target.value })}
              disabled={locked.includes('entity_id')} data-testid="lt-entity" {...invalidProps('lt-entity', err('entity_id'))}>
              {meta.all_companies ? <option value="">{t('lt.all_companies')}</option> : <option value="">{t('lt.pick')}</option>}
              {(meta.entities || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
            <Msg id="lt-entity" text={err('entity_id')} />
          </div>
        )}
        <div>
          <label htmlFor="lt-kind" className="label label-req">{t('lt.f.kind')}</label>
          <select id="lt-kind" className="input" value={f.kind} disabled={builtin || used} data-testid="lt-kind"
            onChange={(e) => set({ kind: e.target.value })} {...invalidProps('lt-kind', err('kind'))}>
            {(builtin ? [f.kind] : meta.kinds || ['yearly', 'per_event', 'none']).map((k) => <option key={k} value={k}>{t(`lt.kind.${k}`)}</option>)}
          </select>
          <Msg id="lt-kind" text={err('kind')} />
        </div>
        {hasDays && (
          <div>
            <label htmlFor="lt-days" className="label label-req">{t(yearly ? 'lt.f.days_year' : 'lt.f.days_event')}</label>
            <input id="lt-days" type="number" inputMode="decimal" step="0.5" min="0.5" max="366" className="input" value={f.days}
              onChange={(e) => set({ days: e.target.value })} data-testid="lt-days" {...invalidProps('lt-days', err('days'))} />
            <Msg id="lt-days" text={err('days')} />
          </div>
        )}
        <div>
          <label htmlFor="lt-basis" className="label">{t('lt.f.basis')}</label>
          <select id="lt-basis" className="input" value={f.day_basis} disabled={builtin || locked.includes('day_basis')} data-testid="lt-basis"
            onChange={(e) => set({ day_basis: e.target.value })} {...invalidProps('lt-basis', err('day_basis'))}>
            {['working', 'calendar'].map((k) => <option key={k} value={k}>{t(`lt.basis.${k}`)}</option>)}
          </select>
          <Msg id="lt-basis" text={err('day_basis')} />
        </div>
        <div>
          <label htmlFor="lt-pay" className="label">{t(f.pay_tiers.length ? 'lt.f.pay_after' : 'lt.f.pay')}</label>
          <select id="lt-pay" className="input" value={f.pay} disabled={builtin || !canPay || locked.includes('pay')} data-testid="lt-pay"
            onChange={(e) => set({ pay: e.target.value })} {...invalidProps('lt-pay', err('pay'))}>
            {['full', 'half', 'unpaid'].map((k) => <option key={k} value={k}>{t(`lt.pay.${k}`)}</option>)}
          </select>
          <Msg id="lt-pay" text={err('pay')} />
        </div>
        {f.kind !== 'none' && !['comp_off', 'short', 'wfh'].includes(f.kind) && (
          <div>
            <label htmlFor="lt-over" className="label">{t('lt.f.over')}</label>
            <select id="lt-over" className="input" value={f.over_balance} disabled={builtin || !canPay} data-testid="lt-over"
              onChange={(e) => set({ over_balance: e.target.value })} {...invalidProps('lt-over', err('over_balance'))}>
              {['lop', 'refuse'].map((k) => <option key={k} value={k}>{t(`lt.over.${k}`)}</option>)}
            </select>
            <Msg id="lt-over" text={err('over_balance')} />
          </div>
        )}
        {builtin && yearly && holidaysField}
        {yearly && (
          <div>
            <label htmlFor="lt-carry" className="label">{t('lt.f.carry')}</label>
            <input id="lt-carry" type="number" inputMode="decimal" step="0.5" min="0" max="366" className="input" value={f.carry_cap}
              placeholder={builtin ? t('lt.f.carry_default') : '0'} onChange={(e) => set({ carry_cap: e.target.value })}
              data-testid="lt-carry" {...invalidProps('lt-carry', err('carry_cap'))} />
            <Msg id="lt-carry" text={err('carry_cap')} />
          </div>
        )}
        <div>
          <label htmlFor="lt-muster" className="label">{t('lt.f.muster')}</label>
          <input id="lt-muster" className="input font-mono" maxLength={8} value={f.muster_code} placeholder="ML"
            onChange={(e) => set({ muster_code: e.target.value.toUpperCase() })} data-testid="lt-muster"
            {...invalidProps('lt-muster', err('muster_code'))} />
          <Msg id="lt-muster" text={err('muster_code')} />
        </div>
      </div>

      {!builtin && (
        <fieldset className="space-y-2" disabled={!canPay || locked.includes('pay_tiers')} data-testid="lt-steps">
          <legend className="label">{t('lt.f.steps')}</legend>
          <p className="text-xs text-slate-500">{t('lt.f.steps_hint')}</p>
          {f.pay_tiers.map((s, i) => (
            <div key={i} className="flex flex-wrap items-start gap-2" data-testid={`lt-step-${i}`}>
              <div className="w-28">
                <label htmlFor={`lt-step-days-${i}`} className="sr-only">{t('lt.f.step_days', { n: i + 1 })}</label>
                <input id={`lt-step-days-${i}`} type="number" inputMode="decimal" step="0.5" min="0.5" className="input"
                  value={s.days} placeholder={t('lt.f.days_ph')} onChange={(e) => setTier(i, { days: e.target.value })}
                  {...invalidProps(`lt-step-days-${i}`, err(`pay_tiers.${i}.days`))} />
              </div>
              <div className="w-36">
                <label htmlFor={`lt-step-share-${i}`} className="sr-only">{t('lt.f.step_pay', { n: i + 1 })}</label>
                <select id={`lt-step-share-${i}`} className="input" value={shareKey(s.share)}
                  onChange={(e) => setTier(i, { share: SHARES.find(([, k]) => k === e.target.value)[0] })}>
                  {SHARES.map(([, k]) => <option key={k} value={k}>{t(`lt.pay.${k}`)}</option>)}
                </select>
              </div>
              <button type="button" className="btn-secondary px-2 py-2" aria-label={t('lt.f.remove_step', { n: i + 1 })}
                onClick={() => set({ pay_tiers: f.pay_tiers.filter((_, j) => j !== i) })}><Trash2 size={14} /></button>
              <div className="basis-full"><Msg id={`lt-step-days-${i}`} text={err(`pay_tiers.${i}.days`) || err(`pay_tiers.${i}.share`)} /></div>
            </div>
          ))}
          {f.pay_tiers.length < 5 && (
            <button type="button" className="btn-secondary flex items-center gap-1.5 text-sm" data-testid="lt-add-step"
              onClick={() => set({ pay_tiers: [...f.pay_tiers, { days: '', share: 1 }] })}><Plus size={14} /> {t('lt.f.add_step')}</button>
          )}
        </fieldset>
      )}

      {!builtin && (
        <fieldset className="space-y-2" data-testid="lt-rules">
          <legend className="label">{t('lt.f.rules')}</legend>
          <p className="text-xs text-slate-500">{t('lt.f.rules_hint')}</p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="lt-gender" className="label">{t('lt.f.gender')}</label>
              <select id="lt-gender" className="input" value={f.gender} onChange={(e) => set({ gender: e.target.value })}
                aria-describedby={err('gender') ? 'lt-gender-error' : 'lt-gender-hint'} data-testid="lt-gender"
                aria-invalid={err('gender') ? true : undefined}>
                {[['', 'any'], ['female', 'female'], ['male', 'male']].map(([v, k]) => <option key={k} value={v}>{t(`lt.gender.${k}`)}</option>)}
              </select>
              {err('gender') ? <Msg id="lt-gender" text={err('gender')} />
                : f.gender && <p id="lt-gender-hint" className="mt-1 text-xs text-slate-500">{t('lt.f.gender_hint')}</p>}
            </div>
            {WHOLE.map(([k, label, lo, hi]) => (
              <div key={k}>
                <label htmlFor={`lt-${k}`} className="label">{t(label)}</label>
                <input id={`lt-${k}`} type="number" inputMode="numeric" step="1" min={lo} max={hi} className="input" value={f[k]}
                  onChange={(e) => set({ [k]: e.target.value })} data-testid={`lt-${k}`} {...invalidProps(`lt-${k}`, err(k))} />
                <Msg id={`lt-${k}`} text={err(k)} />
              </div>
            ))}
            <div>
              <label htmlFor="lt-event" className="label">{t('lt.f.event')}</label>
              <select id="lt-event" className="input" value={f.event} onChange={(e) => set({ event: e.target.value })}
                data-testid="lt-event" {...invalidProps('lt-event', err('event'))}>
                <option value="">{t('lt.event.none')}</option>
                {EVENTS.map((k) => <option key={k} value={k}>{t(`lt.event.${k}`)}</option>)}
              </select>
              <Msg id="lt-event" text={err('event')} />
            </div>
            {perEvent && (
              <div>
                <label htmlFor="lt-reduced" className="label">{t('lt.f.reduced')}</label>
                <input id="lt-reduced" type="number" inputMode="decimal" step="0.5" min="0.5" className="input" value={f.reduced_days}
                  onChange={(e) => set({ reduced_days: e.target.value })} data-testid="lt-reduced"
                  aria-describedby={err('reduced_days') ? 'lt-reduced-error' : 'lt-reduced-hint'}
                  aria-invalid={err('reduced_days') ? true : undefined} />
                {err('reduced_days') ? <Msg id="lt-reduced" text={err('reduced_days')} />
                  : <p id="lt-reduced-hint" className="mt-1 text-xs text-slate-500">{t('lt.f.reduced_hint')}</p>}
              </div>
            )}
            {hasDays && f.day_basis === 'working' && holidaysField}
          </div>
        </fieldset>
      )}

      <div className="grid gap-2 sm:grid-cols-2">
        {[['half_day_allowed', 'lt.f.half'], ...(yearly ? [['encashable', 'lt.f.encash']] : []), ['needs_hr', 'lt.f.needs_hr'],
          ['hide_from_team', 'lt.f.hide']].map(([k, label]) => (
          <label key={k} className="flex items-start gap-2 text-sm text-slate-700">
            <input type="checkbox" className="mt-0.5" checked={!!f[k]} onChange={(e) => set({ [k]: e.target.checked })} data-testid={`lt-${k}`}
              disabled={k === 'encashable' && !canPay} />
            <span>{t(label)}</span>
          </label>
        ))}
      </div>

      <FormError text={formErr} testid="lt-form-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={close} data-testid="lt-cancel">{t('lt.cancel')}</button>
        <button type="submit" className="btn-primary flex items-center gap-1.5" disabled={save.isPending} data-testid="lt-save">
          {save.isPending && <Loader2 size={14} className="animate-spin" aria-hidden="true" />} {save.isPending ? t('lt.saving') : t('lt.save')}
        </button>
      </div>
    </form>
  )
}

// 38 C: one-click statutory leave types per company (India, UAE, Saudi), each to confirm with an advisor
function PresetsPanel({ meta, onClose }) {
  const { t, lang } = useI18n()
  const qc = useQueryClient()
  const ents = meta.entities || []
  const [entity, setEntity] = useState(ents[0] ? String(ents[0].id) : '')
  const q = useQuery({ queryKey: ['leave-types-presets'], queryFn: () => api.get('/api/leaves/types/presets').then((r) => r.data) })
  const add = useMutation({
    mutationFn: (p) => api.post(`/api/leaves/types/presets/${p.key}`, { entity_id: entity ? Number(entity) : null }),
    onSuccess: (r, p) => {
      for (const k of ['leave-types', 'leave-types-admin', 'leave-types-presets']) qc.invalidateQueries({ queryKey: [k] })
      toast.success(t('lt.preset_ok', { name: p.names?.[lang] || p.name }), { duration: 6000 })
    },
    onError: (e) => toast.error(errorText(e, t('lt.preset_failed'))),
  })
  const ent = ents.find((x) => String(x.id) === entity)
  const all = q.data?.presets || []
  const known = ['IN', 'AE', 'SA']
  const list = ent?.country && known.includes(ent.country) ? all.filter((p) => p.country === ent.country) : all
  const countries = known.filter((c) => list.some((p) => p.country === c))
  const added = (p) => p.added.some((a) => a.active && String(a.entity_id ?? '') === entity)

  return (
    <section className="card p-4 space-y-3" data-testid="lt-presets" aria-labelledby="lt-presets-title">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 id="lt-presets-title" className="font-semibold text-slate-800">{t('lt.presets')}</h3>
          <p className="text-xs text-slate-500">{t('lt.presets_hint')}</p>
        </div>
        <button type="button" onClick={onClose} aria-label={t('lt.close')} className="p-1 text-slate-400 hover:text-slate-600"><X size={18} /></button>
      </div>
      {ents.length > 0 && (
        <div className="max-w-xs">
          <label htmlFor="lt-presets-entity" className="label">{t('lt.presets_for')}</label>
          <select id="lt-presets-entity" className="input" value={entity} onChange={(e) => setEntity(e.target.value)} data-testid="lt-presets-entity">
            {ents.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </div>
      )}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <FormError text={errorText(q.error, t('lt.presets_failed'))} testid="lt-presets-error" />
      ) : countries.map((c) => (
        <div key={c} className="space-y-2" data-testid={`lt-presets-${c}`}>
          <h4 className="text-sm font-medium text-slate-700">{t(`lt.country.${c}`)}</h4>
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-100">
            {list.filter((p) => p.country === c).map((p) => (
              <li key={p.key} className="flex flex-wrap items-start justify-between gap-2 p-3" data-testid={`lt-preset-${p.key}`}>
                <div className="min-w-0 flex-1 space-y-0.5">
                  <p className="text-sm font-medium text-slate-800 [overflow-wrap:anywhere]">
                    {p.names?.[lang] || p.name}<AdvisorBadge testid={`lt-preset-advisor-${p.key}`} />
                  </p>
                  <p className="text-xs text-slate-600 [overflow-wrap:anywhere]">{leaveRulesText(t, p)}</p>
                  <p className="text-xs text-slate-400 [overflow-wrap:anywhere]" dir="ltr">{p.note}</p>
                </div>
                {added(p) ? (
                  <span className="shrink-0 text-xs text-green-700" data-testid={`lt-preset-added-${p.key}`}>{t('lt.preset_added')}</span>
                ) : (
                  <button type="button" className="btn-secondary shrink-0 flex items-center gap-1 px-2 py-1 text-xs"
                    disabled={add.isPending || (!entity && !meta.all_companies)} onClick={() => add.mutate(p)}
                    aria-label={`${t('lt.preset_add')}: ${p.names?.[lang] || p.name}`} data-testid={`lt-preset-add-${p.key}`}>
                    {add.isPending && add.variables?.key === p.key ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Plus size={13} />}
                    {t('lt.preset_add')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  )
}

export default function LeaveTypesAdmin() {
  const { t, lang } = useI18n()
  const { can } = useAuth()
  const qc = useQueryClient()
  const canEdit = can('leave.approve')
  const [showOff, setShowOff] = useState(false)
  const [editing, setEditing] = useState(null)        // null, 'new' or a type
  const [presets, setPresets] = useState(false)
  const dirtyRef = useRef(false)
  const onDirty = useRef((d) => { dirtyRef.current = d }).current
  const open = (x) => {
    if (editing && dirtyRef.current && !confirmDiscard(true)) return
    dirtyRef.current = false
    setEditing(x)
  }
  const q = useQuery({ queryKey: ['leave-types-admin'], queryFn: () => api.get('/api/leaves/types/admin').then((r) => r.data) })
  const toggle = useMutation({
    mutationFn: (x) => (x.active ? api.delete(`/api/leaves/types/${x.code}`) : api.put(`/api/leaves/types/${x.code}`, { active: true })),
    onSuccess: (_, x) => {
      qc.invalidateQueries({ queryKey: ['leave-types'] })
      qc.invalidateQueries({ queryKey: ['leave-types-admin'] })
      toast.success(t(x.active ? 'lt.switched_off' : 'lt.switched_on', { name: label(x) }))
    },
    onError: (e) => toast.error(errorText(e, t('lt.switch_failed'))),
  })
  const meta = q.data || {}
  const all = (meta.types || []).filter((x) => showOff || x.active)
  const label = (x) => leaveTypeName(t, lang, x, x.code)
  const [ask, askDialog] = useConfirm()
  const off = async (x) => {
    const inUse = (x.pending || 0) + (x.approved_this_year || 0) > 0
    const text = inUse ? t('lt.off_confirm_used', { name: label(x), pending: x.pending || 0, approved: x.approved_this_year || 0 })
      : t('lt.off_confirm', { name: label(x) })
    if (await ask({ title: label(x), text, confirmLabel: t('lt.switch_off'), cancelLabel: t('common.cancel'), danger: true })) toggle.mutate(x)
  }
  const daysText = (x) => (x.days ? t('lt.days_n', { n: x.days }) : '—')
  const payText = (x) => t(`lt.pay.${x.pay}`) + (x.pay_tiers?.length ? ` · ${t('lt.with_steps')}` : '')
  const company = (x) => x.entity_name || t('lt.all_companies')
  const actions = (x) => canEdit && x.can_change !== false && (
    <div className="flex flex-wrap justify-end gap-2">
      {x.active && (
        <button type="button" className="btn-secondary flex items-center gap-1 px-2 py-1 text-xs" onClick={() => open(x)}
          aria-label={t('lt.edit_name', { name: label(x) })} data-testid={`lt-edit-${x.code}`}><Pencil size={13} /> {t('lt.edit')}</button>
      )}
      <button type="button" className="btn-secondary px-2 py-1 text-xs" disabled={toggle.isPending}
        onClick={() => (x.active ? off(x) : toggle.mutate(x))} data-testid={`lt-${x.active ? 'off' : 'on'}-${x.code}`}
        aria-label={`${t(x.active ? 'lt.switch_off' : 'lt.switch_on')}: ${label(x)}`}>
        {t(x.active ? 'lt.switch_off' : 'lt.switch_on')}
      </button>
    </div>
  )

  return (
    <div className="space-y-4" data-testid="leave-types-admin">
      {askDialog}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-semibold text-slate-800">{t('lt.title')}</h2>
          <p className="text-sm text-slate-500">{t('lt.hint')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={showOff} onChange={(e) => setShowOff(e.target.checked)} data-testid="lt-show-off" /> {t('lt.show_off')}
          </label>
          {canEdit && (
            <button type="button" className="btn-secondary flex items-center gap-1.5" onClick={() => setPresets((v) => !v)}
              aria-expanded={presets} data-testid="lt-presets-toggle"><ShieldCheck size={15} /> {t('lt.presets')}</button>
          )}
          {canEdit && (
            <button type="button" className="btn-primary flex items-center gap-1.5" onClick={() => open('new')} disabled={editing === 'new'}
              data-testid="lt-add"><Plus size={15} /> {t('lt.add')}</button>
          )}
        </div>
      </div>
      {presets && canEdit && q.data && <PresetsPanel meta={meta} onClose={() => setPresets(false)} />}
      {editing && <TypeForm key={editing === 'new' ? 'new' : editing.code} type={editing === 'new' ? null : editing} meta={meta}
        onDirty={onDirty} onDone={() => { dirtyRef.current = false; setEditing(null) }} />}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <FormError text={errorText(q.error, t('lt.load_failed'))} testid="lt-load-error" />
      ) : !all.length ? (
        <EmptyState icon={CalendarPlus} title={t('lt.none')} text={t('lt.none_hint')} testid="lt-empty"
          action={canEdit && <button type="button" className="btn-primary" onClick={() => open('new')}>{t('lt.add')}</button>} />
      ) : (
        <>
          <ul className="space-y-2 sm:hidden" data-testid="lt-cards">
            {all.map((x) => (
              <li key={x.code} className={`card p-3 space-y-1 ${x.active ? '' : 'text-slate-400'}`} data-testid={`lt-card-${x.code}`}>
                <div className="flex items-start justify-between gap-2">
                  <span className="font-medium [overflow-wrap:anywhere]">{label(x)}{x.advisor && <AdvisorBadge testid={`lt-card-advisor-${x.code}`} />}</span>
                  <span className="shrink-0 text-xs">{x.active ? t('lt.active') : t('lt.off')}</span>
                </div>
                <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
                  <span className="font-mono">{x.code}</span> · {t(`lt.kind.${x.kind}`)} · {daysText(x)} · {payText(x)} · {company(x)}
                </p>
                {actions(x)}
              </li>
            ))}
          </ul>
          <div className="card hidden overflow-x-auto sm:block">
            <table className="w-full text-sm" data-testid="lt-table">
              <thead className="bg-slate-50 text-start text-slate-600">
                <tr>
                  {['name', 'code', 'kind', 'days', 'pay', 'company', 'status'].map((h) => (
                    <th key={h} className="px-3 py-2 text-start font-medium">{t(`lt.col.${h}`)}</th>
                  ))}
                  <th className="px-3 py-2"><span className="sr-only">{t('lt.col.actions')}</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {all.map((x) => (
                  <tr key={x.code} data-testid={`lt-row-${x.code}`} className={x.active ? '' : 'text-slate-400'}>
                    <td className="px-3 py-2 font-medium [overflow-wrap:anywhere]">
                      {label(x)}
                      {x.builtin && <span className="ms-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs font-normal text-slate-500">{t('lt.builtin')}</span>}
                      {x.advisor && <AdvisorBadge testid={`lt-advisor-${x.code}`} />}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs">{x.code}</td>
                    <td className="px-3 py-2">{t(`lt.kind.${x.kind}`)}</td>
                    <td className="px-3 py-2">{daysText(x)}</td>
                    <td className="px-3 py-2">{payText(x)}</td>
                    <td className="px-3 py-2 [overflow-wrap:anywhere]">{company(x)}</td>
                    <td className="px-3 py-2">{x.active ? t('lt.active') : t('lt.off')}</td>
                    <td className="px-3 py-2">{actions(x)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
