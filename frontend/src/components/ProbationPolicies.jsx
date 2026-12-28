/* Phase 12: probation rules per company (Organisation → Probation, HR).
 * A company without saved rules shows its country's default; Save makes them its own. */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BadgeCheck, Info, Loader2, Pencil } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { choiceLabel } from './journeyCommon'
import EmptyState from './EmptyState'
import { checkForm, focusFirstError } from '../services/validate'
import { splitErrors, FormError } from './expenseCommon'

const NUMBERS = [
  ['length_days', 'Length (days)', 7, 730],
  ['max_extension_days', 'Longest extension (days)', 0, 365],
  ['notice_days', 'Notice if not confirmed (days)', 0, 180],
  ['decision_lead_days', 'Decision due (days before the end)', 0, 60],
  // §77; a fifth item gives the field a placeholder, a p11 test id and a hint
  ['early_reminder_days', 'Early Reminder (Days Before Decision)', 0, 60,
    { placeholder: '14', testid: 'early-reminder', hint: '0 = off. The manager (or HR) is told once, this many days before the decision is due.' }],
]
const yesNo = (v) => (v ? 'Yes' : 'No')
const rowKey = (p) => `${p.entity_id}${p.employment_type ? `-${p.employment_type}` : ''}`

// "30, 60, 90" -> [30, 60, 90]; null when a part is not a whole number
export function parseDays(text) {
  const parts = String(text || '').split(/[,\s;]+/).map((s) => s.trim()).filter(Boolean)
  if (parts.some((s) => !/^\d+$/.test(s))) return null
  return [...new Set(parts.map(Number))].sort((a, b) => a - b)
}

function PolicyForm({ p, onDone }) {
  const qc = useQueryClient()
  const id = `pol-${rowKey(p)}`
  const [form, setForm] = useState(() => ({
    length_days: String(p.length_days ?? ''), checkin_days: (p.checkin_days || []).join(', '),
    max_extension_days: String(p.max_extension_days ?? 0), notice_days: String(p.notice_days ?? 0),
    decision_lead_days: String(p.decision_lead_days ?? 7), early_reminder_days: String(p.early_reminder_days ?? 0),
    leave_after_confirmation: !!p.leave_after_confirmation,
    loans_after_confirmation: !!p.loans_after_confirmation, is_active: p.is_active !== false,
  }))
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/probation/policies/${p.entity_id}`, body).then((r) => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['probation-policies'] })
      qc.invalidateQueries({ queryKey: ['probation-person'] })
      toast.success(`Probation rules saved for ${p.entity}`)
      onDone()
    },
    onError: (e) => {
      const r = splitErrors(e, [...NUMBERS.map(([k]) => k), 'checkin_days'], 'Could not save the rules')
      setErrors({ ...r.fields, form: r.text })
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const set = (k) => (e) => {
    const v = e.target.type === 'checkbox' ? e.target.checked : e.target.value
    setForm((x) => ({ ...x, [k]: v }))
    setErrors((x) => ({ ...x, [k]: undefined, form: undefined }))
  }
  const submit = (e) => {
    e.preventDefault()
    // PolicyIn ranges (routers/probation.py)
    const rules = Object.fromEntries(NUMBERS.map(([k, , lo, hi]) => [k, { required: true, number: true, integer: true, minNum: lo, maxNum: hi }]))
    const errs = checkForm(form, rules)
    const nums = {}
    for (const [k, label, lo, hi] of NUMBERS) {
      if (errs[k]) errs[k] = `${label.replace(/ \(.*\)$/, '')}: a whole number from ${lo} to ${hi}`
      else nums[k] = Number(String(form[k]).trim())
    }
    const days = parseDays(form.checkin_days)
    if (days === null) errs.checkin_days = 'Whole numbers of days, with commas, e.g. 30, 60, 90'
    else if (days.some((d) => d < 1 || d > 730)) errs.checkin_days = 'Each check-in is 1 to 730 days after joining'
    else if (days.length > 12) errs.checkin_days = 'At most 12 check-ins'
    else if (nums.length_days && days.some((d) => d >= nums.length_days)) errs.checkin_days = `Each check-in must fall before day ${nums.length_days} (the end)`
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({
      employment_type: p.employment_type || null, ...nums, checkin_days: days,
      leave_after_confirmation: form.leave_after_confirmation, loans_after_confirmation: form.loans_after_confirmation, is_active: form.is_active,
    })
  }
  const err = (k) => (errors[k] ? { 'aria-invalid': true, 'aria-describedby': `${id}-${k}-error` } : {})
  const msg = (k) => errors[k] && <p id={`${id}-${k}-error`} className="field-error" role="alert">{errors[k]}</p>

  return (
    <form onSubmit={submit} noValidate className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid={`${id}-form`}>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {NUMBERS.slice(0, 1).map(([k, label, lo, hi]) => (
          <div key={k}>
            <label htmlFor={`${id}-${k}`} className="label label-req">{label}</label>
            <input id={`${id}-${k}`} type="number" inputMode="numeric" min={lo} max={hi} step={1} className="input min-h-11 sm:min-h-0" value={form[k]}
              onChange={set(k)} data-testid={`${id}-${k}`} {...err(k)} />
            {msg(k)}
          </div>
        ))}
        <div className="sm:col-span-1 lg:col-span-2">
          <label htmlFor={`${id}-checkin_days`} className="label">Check-ins (days after joining)</label>
          <input id={`${id}-checkin_days`} className="input min-h-11 sm:min-h-0" inputMode="numeric" maxLength={200} value={form.checkin_days} placeholder="30, 60, 90"
            onChange={set('checkin_days')} data-testid={`${id}-checkin_days`} {...err('checkin_days')} />
          {msg('checkin_days')}
        </div>
        {NUMBERS.slice(1).map(([k, label, lo, hi, more]) => (
          <div key={k}>
            <label htmlFor={`${id}-${k}`} className="label label-req">{label}</label>
            <input id={`${id}-${k}`} type="number" inputMode="numeric" min={lo} max={hi} step={1} className="input min-h-11 sm:min-h-0" value={form[k]}
              placeholder={more?.placeholder} onChange={set(k)} data-testid={more?.testid ? `p11-${id}-${more.testid}` : `${id}-${k}`} {...err(k)}
              {...(more?.hint ? { 'aria-describedby': [errors[k] && `${id}-${k}-error`, `${id}-${k}-hint`].filter(Boolean).join(' ') } : {})} />
            {msg(k)}
            {more?.hint && <p id={`${id}-${k}-hint`} className="text-xs text-slate-500 mt-1">{more.hint}</p>}
          </div>
        ))}
      </div>
      <div className="flex flex-col gap-1">
        {[['leave_after_confirmation', 'Earned leave only after confirmation'], ['loans_after_confirmation', 'Loans only after confirmation'],
          ['is_active', 'On (new joiners get a probation from these rules)']].map(([k, label]) => (
          <label key={k} htmlFor={`${id}-${k}`} className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
            <input id={`${id}-${k}`} type="checkbox" checked={form[k]} onChange={set(k)} data-testid={`${id}-${k}`} /> {label}
          </label>
        ))}
      </div>
      {!form.is_active && (
        <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded px-2 py-1" role="note">
          Off: new joiners at {p.entity} are not put on probation by themselves. HR can still start one by hand.
        </p>
      )}
      <FormError text={errors.form} />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid={`${id}-save`}>
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function PolicyCard({ p }) {
  const [editing, setEditing] = useState(false)
  const id = `pol-${rowKey(p)}`
  const rows = [
    ['Length', `${p.length_days} days`],
    ['Check-ins', p.checkin_days?.length ? `day ${p.checkin_days.join(', ')}` : 'none'],
    ['Longest extension', `${p.max_extension_days} days`],
    ['Notice if not confirmed', `${p.notice_days} days`],
    ['Decision due', `${p.decision_lead_days} days before the end`],
    ['Early Reminder', p.early_reminder_days ? `${p.early_reminder_days} days before the decision` : 'Off'],
    ['Earned leave only after confirmation', yesNo(p.leave_after_confirmation)],
    ['Loans only after confirmation', yesNo(p.loans_after_confirmation)],
  ]
  return (
    <li className="card p-4 space-y-3 min-w-0" data-testid={id}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900 break-words">{p.entity || `Company ${p.entity_id}`}</p>
          <p className="text-xs text-slate-500">{[p.country, p.employment_type ? choiceLabel('employment_type', p.employment_type) : 'All employment types'].filter(Boolean).join(' · ')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {p.default && <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-50 text-amber-800" data-testid={`${id}-default`}>country default — not saved</span>}
          {!p.is_active && <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-100 text-slate-500">Off</span>}
          {!editing && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs" onClick={() => setEditing(true)} data-testid={`${id}-edit`}>
              <Pencil size={13} aria-hidden="true" /> Edit
            </button>
          )}
        </div>
      </div>
      {editing ? <PolicyForm p={p} onDone={() => setEditing(false)} /> : (
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="flex justify-between gap-3 border-b border-slate-50 pb-1">
              <dt className="text-slate-500 min-w-0">{k}</dt><dd className="font-medium text-slate-900 text-end">{v}</dd>
            </div>
          ))}
        </dl>
      )}
    </li>
  )
}

export default function ProbationPolicies() {
  const q = useQuery({ queryKey: ['probation-policies'], queryFn: () => api.get('/api/probation/policies').then((r) => r.data) })
  return (
    <div className="space-y-4" data-testid="probation-policies">
      <div>
        <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2"><BadgeCheck size={16} className="text-brand-600" aria-hidden="true" /> Probation Rules</h2>
        <p className="text-sm text-slate-500 mt-0.5">How long probation lasts at each company, when the manager checks in, and what waits until confirmation.</p>
      </div>
      <p className="flex gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900" role="note">
        <Info size={14} className="shrink-0 mt-0.5" aria-hidden="true" /> Country figures are starting points; an advisor should confirm them.
      </p>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the probation rules" testId="probation-policies-error" />
      ) : !q.data?.length ? (
        <div className="card">
          <EmptyState icon={BadgeCheck} title="No Company Yet" text="Add one under Entities & divisions first, then set its probation rules here." testid="probation-policies-empty" />
        </div>
      ) : (
        <ul className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          {q.data.map((p) => <PolicyCard key={rowKey(p)} p={p} />)}
        </ul>
      )}
    </div>
  )
}
