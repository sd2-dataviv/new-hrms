import { Fragment, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Save, Check, X, Ban, Plus, Pencil, RefreshCw, Users, Download, Upload, Send, Trash2, UserPlus, FileText, HeartPulse, ClipboardList, BarChart3 } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { ifMatch } from '../services/api'
import { money, currencySymbol } from '../services/money'
import { errorText } from '../services/errors'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import EmptyState from './EmptyState'
import { focusFirstError, confirmDiscard, invalidProps } from '../services/validate'
import { FieldError, errProps, usePeople, personText, todayIso, addDays } from './journeyCommon'
import { FormError, splitErrors } from './expenseCommon'
import { dateText, downloadFile } from './taxCommon'

/* Roadmap 28 M: Payroll → Benefits: group insurance plans, enrolment changes, members, insurer files, the report. */

const th = 'px-3 py-2 text-start font-medium'
const td = 'px-3 py-2 align-top'
const num = 'px-3 py-2 align-top text-end tabular-nums whitespace-nowrap'
const thisMonth = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }
const ym = (v) => (/^\d{4}-\d{2}$/.test(v || '') ? v.split('-').map(Number) : [null, null])
const LONG = { timeout: 15 * 60_000 }
const KEYS = [['benefit-plans'], ['benefit-changes'], ['benefit-members'], ['benefit-endorse'], ['benefit-cards'], ['benefit-report']]
const refreshAll = (qc) => { for (const k of KEYS) qc.invalidateQueries({ queryKey: k }) }

/* ─────────────────────────────────────────────────────────────── shared with My benefits */

export const KINDS = [['health', 'Group health (GMC)'], ['accident', 'Group personal accident (GPA)'], ['life', 'Group term life (GTL)'],
  ['medical_gulf', 'Mandatory medical (Gulf)'], ['other', 'Other']]
export const COVER_TYPES = [['individual', 'Per person'], ['floater', 'Family floater'], ['ctc_multiple', 'A multiple of the CTC']]
export const ACTIONS = { enrol: 'Join', change: 'Change', leave: 'Leave' }
export const REASONS = { joining: 'Joining', window: 'Enrolment window', life_event: 'Life event', exit: 'Leaving the company', hr: 'By HR' }
export const EVENTS = { marriage: 'Marriage', birth: 'Birth', adoption: 'Adoption', other: 'Other' }
export const RELATIONS = { self: 'Self', spouse: 'Spouse', child: 'Child', father: 'Father', mother: 'Mother', father_in_law: 'Father-in-law', mother_in_law: 'Mother-in-law' }
const CHANGE = {
  requested: ['Waiting for HR', 'bg-amber-50 text-amber-800'], approved: ['Approved', 'bg-emerald-100 text-emerald-800'],
  rejected: ['Rejected', 'bg-red-50 text-red-700'], cancelled: ['Cancelled', 'bg-slate-100 text-slate-500'],
}

export function Chip({ tone = 'bg-slate-100 text-slate-600', children, testid }) {
  return <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>{children}</span>
}
export function ChangeChip({ status, testid }) {
  const [label, tone] = CHANGE[status] || [status, undefined]
  return <Chip tone={tone} testid={testid}>{label}</Chip>
}
export const relText = (m) => RELATIONS[m?.relation] || m?.relation_label || m?.relation || ''
export const membersText = (list) => (list || []).map((m) => `${m.name} (${relText(m)})`).join(', ')
export const reasonText = (c) => [REASONS[c.reason] || c.reason,
  c.event && `${EVENTS[c.event] || c.event}${c.event_date ? ` ${dateText(c.event_date)}` : ''}`].filter(Boolean).join(' · ')
export const periodText = (a, b) => `${dateText(a)} – ${dateText(b)}`

// The plan's family rules (services/benefits.py check_dependants); ages as of today, so never stricter than the server
export function depsProblem(rule, chosen) {
  const r = { spouse: true, children: 2, child_age: 25, parents: 'either', ...(rule || {}) }
  const of = (...rels) => chosen.filter((d) => rels.includes(d.relation))
  const spouse = of('spouse'); const children = of('child'); const parents = of('father', 'mother'); const inLaws = of('father_in_law', 'mother_in_law')
  if (spouse.length && !r.spouse) return 'This plan does not cover a spouse'
  if (spouse.length > 1) return 'One spouse'
  if (children.length > Number(r.children)) return `At most ${r.children} children`
  for (const c of children) {
    if (!c.date_of_birth) return `${c.name}: the date of birth is needed`
    if (c.age != null && c.age > Number(r.child_age)) return `${c.name}: children up to ${r.child_age} years`
  }
  if ((parents.length || inLaws.length) && r.parents === 'none') return 'This plan does not cover parents'
  if (parents.length && inLaws.length && r.parents === 'either') return 'Parents or parents-in-law, not both'
  if (parents.length > 2 || inLaws.length > 2) return 'Two parents (or parents-in-law) at most'
  return ''
}
export function sumInsuredText(p, si, cur) {
  if (si != null) return money(Number(si) || 0, cur)
  if (p?.cover_type === 'ctc_multiple' && p.ctc_multiple) return `${Number(p.ctc_multiple)}× the yearly CTC`
  return p?.sum_insured != null ? money(Number(p.sum_insured) || 0, cur) : '—'
}

// Each member's yearly premium, GST, what the company and the person pay
export function PremiumTable({ pv, cur, you = 'You pay a year', testid }) {
  if (!pv) return null
  const fmt = (n) => money(Number(n) || 0, cur)
  return (
    <div className="space-y-2" data-testid={testid}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm min-w-[420px]">
          <thead className="text-xs text-slate-500"><tr>
            <th className="py-1 pe-2 text-start font-medium">Member</th>
            {['Premium', 'With GST', 'Company', 'Employee'].map((h) => <th key={h} className="py-1 ps-2 text-end font-medium">{h}</th>)}
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {(pv.members || []).map((m, i) => (
              <tr key={`${m.dependant_id ?? 'self'}-${i}`}>
                <td className="py-1 pe-2">{m.name} <span className="text-xs text-slate-500">{relText(m)}{m.age != null ? ` · ${m.age} y` : ''}</span></td>
                <td className="py-1 ps-2 text-end tabular-nums" dir="ltr">{fmt(m.premium)}</td>
                <td className="py-1 ps-2 text-end tabular-nums" dir="ltr">{fmt(m.total)}</td>
                <td className="py-1 ps-2 text-end tabular-nums" dir="ltr">{fmt(m.employer)}</td>
                <td className="py-1 ps-2 text-end tabular-nums" dir="ltr">{fmt(m.employee)}</td>
              </tr>
            ))}
            {pv.top_up && (
              <tr>
                <td className="py-1 pe-2">Top-up: {pv.top_up.label || pv.top_up.code}</td>
                <td className="py-1 ps-2 text-end tabular-nums" dir="ltr">{fmt(pv.top_up.premium)}</td>
                <td className="py-1 ps-2 text-end tabular-nums" dir="ltr">{fmt(pv.top_up_total)}</td>
                <td className="py-1 ps-2 text-end tabular-nums" dir="ltr">{fmt(0)}</td>
                <td className="py-1 ps-2 text-end tabular-nums" dir="ltr">{fmt(pv.top_up_total)}</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <dl className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-sm">
        {[['GST', pv.gst], ['Total a year', pv.total], ['Company pays', pv.employer], [you, pv.employee]].map(([l, v], i) => (
          <div key={l} className={`rounded-lg border px-3 py-2 ${i === 3 ? 'border-brand-200 bg-brand-50' : 'border-slate-200'}`}>
            <dt className="text-xs text-slate-500">{l}</dt>
            <dd className="font-semibold text-slate-900 tabular-nums" dir="ltr" data-testid={testid ? `${testid}-${i}` : undefined}>{fmt(v)}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── data */

const usePlans = () => useQuery({ queryKey: ['benefit-plans'], queryFn: () => api.get('/api/benefits/plans').then((r) => r.data) })
const useEntities = () => useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000 })
function useCurrency() {
  const ents = useEntities().data || []
  const dflt = ents.find((e) => e.is_default) || ents[0]
  return (entityId) => (ents.find((e) => e.id === entityId) || dflt)?.currency || 'INR'
}
// The picked plan (the first current one until HR picks)
function usePlanChoice(plans) {
  const [picked, setPicked] = useState('')
  const list = plans || []
  const first = list.find((p) => p.current && p.is_active) || list[0]
  const id = picked && list.some((p) => String(p.id) === picked) ? picked : first ? String(first.id) : ''
  return [id, setPicked, list.find((p) => String(p.id) === id) || null]
}
function PlanSelect({ id, plans, value, onChange }) {
  return (
    <div>
      <label className="label" htmlFor={id}>Plan</label>
      <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)} data-testid={id}>
        {plans.map((p) => <option key={p.id} value={p.id}>{p.name} · {dateText(p.valid_from)} – {dateText(p.valid_to)}{p.is_active ? '' : ' (off)'}</option>)}
      </select>
    </div>
  )
}
function NoPlans({ plans }) {
  if (plans.isLoading) return <LoadingSpinner />
  if (plans.isError) return <LoadError compact error={plans.error} onRetry={plans.refetch} retrying={plans.isFetching} fallback="Could not load the plans" />
  return <div className="card"><EmptyState icon={HeartPulse} title="No Plans Yet" text="Add a plan under Plans first." /></div>
}

/* ─────────────────────────────────────────────────────────────── the tab */

const VIEWS = [['plans', 'Plans'], ['changes', 'Changes'], ['members', 'Members'], ['files', 'Insurer Files'], ['report', 'Report']]

export default function Benefits() {
  const [params, setParams] = useSearchParams()
  const v = params.get('view')
  const view = VIEWS.some(([k]) => k === v) ? v : 'plans'
  const go = (k) => setParams(k === 'plans' ? { tab: 'benefits' } : { tab: 'benefits', view: k })
  return (
    <div className="space-y-5" data-testid="benefits">
      <div className="flex gap-1 overflow-x-auto whitespace-nowrap -mx-1 px-1" role="tablist" aria-label="Benefits">
        {VIEWS.map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={view === k} onClick={() => go(k)} data-testid={`benefits-view-${k}`}
            className={`shrink-0 px-3 py-1.5 rounded-full text-sm border ${view === k ? 'bg-brand-600 text-white border-brand-600' : 'border-slate-200 text-slate-600'}`}>{l}</button>
        ))}
      </div>
      {view === 'plans' && <Plans />}
      {view === 'changes' && <Changes />}
      {view === 'members' && <Members />}
      {view === 'files' && <Files />}
      {view === 'report' && <Report />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── plans */

function Plans() {
  const qc = useQueryClient()
  const plans = usePlans()
  const ents = useEntities()
  const cur = useCurrency()
  const [edit, setEdit] = useState(null)
  const [renewing, setRenewing] = useState(null)
  const companies = (ents.data || []).filter((x) => x.is_active)
  const entName = (id) => (ents.data || []).find((e) => e.id === id)?.name || 'Every company'
  const today = todayIso()
  const enrolAll = useMutation({
    mutationFn: (p) => api.post(`/api/benefits/plans/${p.id}/enrol-eligible`).then((r) => r.data),
    onSuccess: (r, p) => { refreshAll(qc); toast.success(`${p.name}: ${r.enrolled} enrolled`) },
    onError: (e) => toast.error(errorText(e, 'Could not enrol them')),
  })
  const download = async (p) => {
    const err = await downloadFile(`/api/benefits/plans/${p.id}/members.xlsx`, undefined, `Members_${p.id}.xlsx`, 'Could not download the members list')
    if (err) toast.error(err)
  }
  const cols = companies.length > 1 ? 7 : 6
  return (
    <div className="space-y-4" data-testid="benefit-plans">
      <div className="flex flex-wrap items-center gap-3">
        <p className="flex-1 min-w-0 text-xs text-slate-500">Group health, accident and life cover. People join, change and leave in the windows set here; the premium share is recovered from the salary.</p>
        {!edit && (
          <button type="button" className="btn-primary" onClick={() => { setEdit('new'); setRenewing(null) }} data-testid="benefit-plan-new">
            <Plus size={15} aria-hidden="true" /> New Plan
          </button>
        )}
      </div>
      {edit && (
        <PlanForm key={edit === 'new' ? 'new' : edit.id} plan={edit === 'new' ? null : edit} companies={companies}
          currency={cur(edit === 'new' ? null : edit.entity_id)} onDone={() => setEdit(null)} />
      )}
      <div className="card overflow-x-auto">
        {plans.isLoading ? <LoadingSpinner /> : plans.isError ? (
          <div className="p-4"><LoadError compact error={plans.error} onRetry={plans.refetch} retrying={plans.isFetching} fallback="Could not load the plans" /></div>
        ) : !plans.data?.length ? (
          <EmptyState icon={HeartPulse} title="No Plans Yet" text="Add a group health, accident or life plan with New Plan and it shows here." testid="benefit-plans-empty" />
        ) : (
          <table className="w-full text-sm min-w-[960px]" data-testid="benefit-plans-table">
            <thead className="table-head"><tr>
              <th className={th}>Plan</th>
              {companies.length > 1 && <th className={th}>Company</th>}
              <th className={th}>Valid</th>
              <th className={`${th} text-end`}>Sum Insured</th>
              <th className={`${th} text-end`}>Members</th>
              <th className={th}>Status</th>
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {plans.data.map((p) => (
                <Fragment key={p.id}>
                  <tr data-testid={`benefit-plan-${p.id}`}>
                    <td className={td}>
                      <span className="font-medium text-slate-900 [overflow-wrap:anywhere]">{p.name}</span>
                      <span className="block text-xs text-slate-500">{[p.kind_label, p.insurer, p.policy_no && `Policy ${p.policy_no}`].filter(Boolean).join(' · ')}</span>
                    </td>
                    {companies.length > 1 && <td className={`${td} text-xs`}>{entName(p.entity_id)}</td>}
                    <td className={`${td} whitespace-nowrap`}>{periodText(p.valid_from, p.valid_to)}
                      {p.window_from && <span className="block text-xs text-slate-500">Window {periodText(p.window_from, p.window_to)}</span>}</td>
                    <td className={num}>{sumInsuredText(p, null, cur(p.entity_id))}</td>
                    <td className={num}>{p.members}</td>
                    <td className={`${td} space-x-1 space-y-1`}>
                      {!p.is_active ? <Chip>Off</Chip> : p.current ? <Chip tone="bg-emerald-100 text-emerald-800">Current</Chip>
                        : p.valid_from > today ? <Chip tone="bg-sky-50 text-sky-700">Upcoming</Chip> : <Chip>Ended</Chip>}
                      {p.window_open && <Chip tone="bg-amber-50 text-amber-800">Window open</Chip>}
                      <Chip>{p.mandatory ? 'Everyone eligible' : 'Optional'}</Chip>
                    </td>
                    <td className={`${td} text-end whitespace-nowrap space-x-1`}>
                      <button type="button" className="btn-secondary text-xs" onClick={() => { setEdit(p); setRenewing(null) }} aria-label={`Edit ${p.name}`} data-testid={`benefit-plan-edit-${p.id}`}>
                        <Pencil size={13} /> Edit</button>
                      <button type="button" className="btn-secondary text-xs" aria-expanded={renewing === p.id} onClick={() => setRenewing(renewing === p.id ? null : p.id)} aria-label={`Renew ${p.name}`} data-testid={`benefit-plan-renew-${p.id}`}>
                        <RefreshCw size={13} /> Renew</button>
                      {p.mandatory && (
                        <button type="button" className="btn-secondary text-xs" disabled={enrolAll.isPending} onClick={() => enrolAll.mutate(p)} aria-label={`Enrol everyone eligible in ${p.name}`} data-testid={`benefit-plan-enrol-all-${p.id}`}>
                          {enrolAll.isPending && enrolAll.variables?.id === p.id ? <Loader2 size={13} className="animate-spin" /> : <Users size={13} />} Enrol Everyone Eligible</button>
                      )}
                      <button type="button" className="btn-secondary text-xs" onClick={() => download(p)} aria-label={`Download the members of ${p.name}`}>
                        <Download size={13} /> Members</button>
                    </td>
                  </tr>
                  {renewing === p.id && (
                    <tr><td colSpan={cols} className="px-3 pb-3"><RenewForm plan={p} onDone={() => setRenewing(null)} /></td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

const nextYear = (iso) => {
  if (!iso) return ''
  const s = `${Number(iso.slice(0, 4)) + 1}${iso.slice(4, 10)}`
  return s.endsWith('-02-29') ? s.replace('-02-29', '-02-28') : s
}

function RenewForm({ plan, onDone }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => ({
    name: plan.name, valid_from: addDays(plan.valid_to, 1), valid_to: nextYear(plan.valid_to),
    window_from: nextYear(plan.window_from), window_to: nextYear(plan.window_to),
  }))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const renew = useMutation({
    mutationFn: () => {
      const body = { valid_from: f.valid_from || null, valid_to: f.valid_to || null, window_from: f.window_from || null, window_to: f.window_to || null }
      if (f.name.trim() && f.name.trim() !== plan.name) body.name = f.name.trim()
      return api.post(`/api/benefits/plans/${plan.id}/renew`, body).then((r) => r.data)
    },
    onSuccess: (p) => { refreshAll(qc); toast.success(`Renewed: ${p.name} ${periodText(p.valid_from, p.valid_to)}, ${p.members} carried over`); onDone() },
    onError: (e) => { setErrs(splitErrors(e, ['name', 'valid_from', 'valid_to', 'window_from', 'window_to'], 'Could not renew the plan')); focusFirstError() },
  })
  const busy = renew.isPending
  const fe = errs.fields
  const submit = (e) => {
    e.preventDefault()
    const bad = periodErrors(f)
    if (f.name.trim() && f.name.trim().length < 2) bad.name = "The plan's name"
    setErrs({ fields: bad, text: '' })
    if (Object.keys(bad).length) { focusFirstError(); return }
    renew.mutate()
  }
  const input = (k, label, type = 'date') => (
    <div>
      <label className="label" htmlFor={`br-${k}-${plan.id}`}>{label}</label>
      <input id={`br-${k}-${plan.id}`} type={type} className="input" value={f[k]} onChange={(e) => set(k, e.target.value)} disabled={busy}
        {...(type === 'text' ? { maxLength: 120 } : {})} {...errProps(`br-${k}-${plan.id}`, fe[k])} />
      <FieldError id={`br-${k}-${plan.id}-error`} text={fe[k]} />
    </div>
  )
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" noValidate aria-label={`Renew ${plan.name}`}
      onSubmit={submit}>
      <p className="text-xs text-slate-500">A copy of the plan for the next period. Everyone covered on the last day is carried over; children past the age limit drop off. Change the premium afterwards with Edit.</p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {input('name', 'Name', 'text')}
        {input('valid_from', 'Valid from')}
        {input('valid_to', 'Valid to')}
        {input('window_from', 'Window from')}
        {input('window_to', 'Window to')}
      </div>
      <FormError text={errs.text} testid={`benefit-renew-error-${plan.id}`} />
      <div className="flex gap-2 justify-end">
        <button type="button" className="btn-secondary text-xs" onClick={onDone} disabled={busy}><X size={13} /> Close</button>
        <button type="submit" className="btn-primary text-xs" disabled={busy} data-testid={`benefit-renew-yes-${plan.id}`}>
          {busy ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} {busy ? 'Saving…' : 'Renew'}</button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── the plan form */

const MTYPES = [['self', 'Employee'], ['spouse', 'Spouse'], ['child', 'Child'], ['parent', 'Parent']]

// valid_to on or after valid_from; the window both or neither, its end on or after its start (services/benefits.py save_plan)
function periodErrors(f) {
  const e = {}
  if (f.valid_from && f.valid_to && f.valid_to < f.valid_from) e.valid_to = 'On or after the start'
  if (!!f.window_from !== !!f.window_to || (f.window_from && f.window_to < f.window_from)) e.window_to = "The window's start and end (or neither)"
  return e
}
const bad0 = (v, hi) => String(v ?? '').trim() !== '' && !(Number.isFinite(Number(v)) && Number(v) >= 0 && (hi == null || Number(v) <= hi))

// The plan form's checks, keyed like the server's fields
function planErrors(f) {
  const e = periodErrors(f)
  if (f.name.trim().length < 2) e.name = "The plan's name"
  if (!f.valid_from) e.valid_from = 'A date'
  if (!f.valid_to) e.valid_to = 'A date'
  const lens = { insurer: 120, policy_no: 60, tpa_name: 120, tpa_helpline: 60, claim_url: 300 }
  for (const [k, max] of Object.entries(lens)) if (f[k].trim().length > max) e[k] = `Keep it to ${max} characters (now ${f[k].trim().length})`
  if (!e.claim_url && f.claim_url.trim() && !/^https?:\/\//.test(f.claim_url.trim())) e.claim_url = 'A web address starting with https://'
  if (bad0(f.sum_insured)) e.sum_insured = '0 or more'
  if (bad0(f.ctc_multiple)) e.ctc_multiple = '0 or more'
  if (bad0(f.gst, 50)) e.gst = 'GST %, e.g. 18'
  if (f.mode === 'per_thousand' && bad0(f.rate)) e.rate = '0 or more'
  if (f.mode === 'flat') for (const [k] of MTYPES) if (bad0(f.flat[k])) e[`flat.${k}`] = '0 or more'
  for (const [k] of MTYPES) if (bad0(f.employer[k], 100)) e[`employer.${k}`] = 'A % from 0 to 100'
  if (f.mode === 'age_band' && (f.bands.filter((b) => String(b.age_upto).trim() === '').length !== 1 || f.bands.some((b) => bad0(b.amount))))
    e['premium.bands'] = 'Age bands, the last with no upper age'
  if (f.top_ups.some((t) => t.label.trim() && !t.code.trim().toLowerCase().replace(/[^a-z0-9_]/g, ''))) e.top_ups = 'Each top-up needs a code'
  for (const k of ['join_days', 'life_event_days']) {
    const v = String(f[k] ?? '').trim()
    if (v !== '' && !(Number.isInteger(Number(v)) && Number(v) >= 0 && Number(v) <= 365)) e[k] = '0 to 365 days'
  }
  return e
}
const EMPLOYMENT = ['full_time', 'part_time', 'contract', 'intern', 'apprentice']
const s = (v) => (v == null ? '' : String(v))
const n = (v) => (String(v ?? '').trim() === '' ? null : Number(v))

function toForm(p) {
  const pr = p?.premium || {}
  const el = p?.eligibility || {}
  const dd = p?.dependants || {}
  const kind = p?.kind || 'health'
  return {
    kind, name: s(p?.name), insurer: s(p?.insurer), policy_no: s(p?.policy_no), tpa_name: s(p?.tpa_name), tpa_helpline: s(p?.tpa_helpline),
    claim_url: s(p?.claim_url), valid_from: s(p?.valid_from), valid_to: s(p?.valid_to), window_from: s(p?.window_from), window_to: s(p?.window_to),
    cover_type: p?.cover_type || 'individual', sum_insured: s(p?.sum_insured), ctc_multiple: s(p?.ctc_multiple),
    mandatory: p ? !!p.mandatory : true, recovery: p?.recovery || 'monthly', refund_on_exit: p ? !!p.refund_on_exit : true,
    join_days: s(p?.join_days ?? 30), life_event_days: s(p?.life_event_days ?? 30), is_active: p ? p.is_active !== false : true,
    entity_id: s(p?.entity_id),
    spouse: dd.spouse ?? true, children: s(dd.children ?? 2), child_age: s(dd.child_age ?? 25), parents: dd.parents || 'either',
    types: el.employment_types || [], after_probation: !!el.after_probation, exclude_esi: el.exclude_esi ?? kind === 'health',
    mode: pr.mode || 'flat', gst: s(pr.gst ?? 18), rate: s(pr.rate),
    flat: Object.fromEntries(MTYPES.map(([k]) => [k, s(pr.flat?.[k])])),
    bands: (pr.bands?.length ? pr.bands : [{ age_upto: 35, amount: '' }, { age_upto: null, amount: '' }]).map((b) => ({ age_upto: s(b.age_upto), amount: s(b.amount) })),
    employer: Object.fromEntries(MTYPES.map(([k]) => [k, s(pr.employer?.[k] ?? (k === 'parent' ? 0 : 100))])),
    top_ups: (p?.top_ups || []).map((t) => ({ code: s(t.code), label: s(t.label), sum_insured: s(t.sum_insured), premium: s(t.premium) })),
  }
}

// server field -> the form's input
const FE = {
  name: ['name'], kind: ['kind'], insurer: ['insurer'], policy_no: ['policy_no'], tpa_name: ['tpa_name'], tpa_helpline: ['tpa_helpline'],
  claim_url: ['claim_url'], valid_from: ['valid_from'], valid_to: ['valid_to'], window_from: ['window_from'], window_to: ['window_to'],
  cover_type: ['cover_type'], sum_insured: ['sum_insured'], ctc_multiple: ['ctc_multiple'], entity_id: ['entity_id'],
  children: ['dependants.children'], child_age: ['dependants.child_age'], parents: ['dependants.parents'],
  mode: ['premium.mode'], gst: ['gst', 'premium.gst'], rate: ['rate'], bands: ['premium.bands', 'bands.amount'],
  top_ups: ['top_ups', 'top_ups.sum_insured', 'top_ups.premium'], recovery: ['recovery'], join_days: ['join_days'], life_event_days: ['life_event_days'],
  ...Object.fromEntries(MTYPES.map(([k]) => [`flat_${k}`, [`flat.${k}`]])),
  ...Object.fromEntries(MTYPES.map(([k]) => [`employer_${k}`, [`employer.${k}`, `premium.employer.${k}`]])),
}
const SHOWN = new Set(Object.values(FE).flat())

function PlanForm({ plan, companies, currency, onDone }) {
  const qc = useQueryClient()
  const start = useMemo(() => JSON.stringify(toForm(plan)), [plan])
  const [f, setF] = useState(() => toForm(plan))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const [tag, setTag] = useState('')
  const cancel = () => { if (confirmDiscard(JSON.stringify(f) !== start)) onDone() }
  const clear = () => setErrs((x) => (x.text || Object.keys(x.fields).length ? { fields: {}, text: '' } : x))
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); clear() }
  const setIn = (k, sub, v) => { setF((x) => ({ ...x, [k]: { ...x[k], [sub]: v } })); clear() }
  const setRow = (k, i, sub, v) => { setF((x) => ({ ...x, [k]: x[k].map((r, j) => (j === i ? { ...r, [sub]: v } : r)) })); clear() }
  const err = (k) => (FE[k] || [k]).map((x) => errs.fields[x]).find(Boolean)
  const save = useMutation({
    mutationFn: () => {
      const pr = { mode: f.mode, gst: n(f.gst) ?? 0, employer: Object.fromEntries(MTYPES.map(([k]) => [k, n(f.employer[k]) ?? 0])) }
      if (f.mode === 'flat') pr.flat = Object.fromEntries(MTYPES.map(([k]) => [k, n(f.flat[k]) ?? 0]))
      else if (f.mode === 'age_band') pr.bands = f.bands.map((b) => ({ age_upto: n(b.age_upto), amount: n(b.amount) ?? 0 }))
      else pr.rate = n(f.rate) ?? 0
      const body = {
        kind: f.kind, name: f.name.trim(), valid_from: f.valid_from || null, valid_to: f.valid_to || null,
        window_from: f.window_from || null, window_to: f.window_to || null, cover_type: f.cover_type,
        sum_insured: n(f.sum_insured), ctc_multiple: n(f.ctc_multiple), mandatory: f.mandatory, recovery: f.recovery,
        refund_on_exit: f.refund_on_exit, join_days: n(f.join_days), life_event_days: n(f.life_event_days), is_active: f.is_active,
        eligibility: { ...(plan?.eligibility || {}), employment_types: f.types, after_probation: f.after_probation, exclude_esi: f.exclude_esi },
        dependants: { spouse: f.spouse, children: n(f.children) ?? 0, child_age: n(f.child_age) ?? 0, parents: f.parents },
        premium: pr,
        top_ups: f.top_ups.filter((t) => t.code.trim() || t.label.trim()).map((t) => ({ code: t.code.trim(), label: t.label.trim(), sum_insured: n(t.sum_insured) ?? 0, premium: n(t.premium) ?? 0 })),
      }
      for (const k of ['insurer', 'policy_no', 'tpa_name', 'tpa_helpline', 'claim_url']) body[k] = f[k].trim() || null
      if (companies.length > 1) body.entity_id = f.entity_id ? Number(f.entity_id) : null
      return (plan ? api.put(`/api/benefits/plans/${plan.id}`, body, ifMatch(plan.version)) : api.post('/api/benefits/plans', body)).then((r) => r.data)
    },
    onSuccess: (p) => { refreshAll(qc); toast.success(`${p.name} saved`); onDone() },
    onError: (e) => { if (e?.response?.status === 412) refreshAll(qc); setErrs(splitErrors(e, (k) => SHOWN.has(k), 'Could not save the plan')); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const bad = planErrors(f)
    if (Object.keys(bad).length) { setErrs({ fields: bad, text: '' }); focusFirstError(); return }
    setErrs({ fields: {}, text: '' })
    save.mutate()
  }
  const busy = save.isPending
  const sym = currencySymbol(currency)
  const field = (k, label, extra = {}, req = false) => (
    <div>
      <label className={`label ${req ? 'label-req' : ''}`} htmlFor={`bp-${k}`}>{label}</label>
      <input id={`bp-${k}`} className="input" value={f[k]} onChange={(e) => set(k, e.target.value)} disabled={busy} {...extra} {...errProps(`bp-${k}`, err(k))} />
      <FieldError id={`bp-${k}-error`} text={err(k)} />
    </div>
  )
  const nested = (k, sub, label, extra = {}) => {
    const id = `bp-${k}_${sub}`
    return (
      <div>
        <label className="label" htmlFor={id}>{label}</label>
        <input id={id} className="input" type="number" min="0" step="any" inputMode="decimal" value={f[k][sub]} onChange={(e) => setIn(k, sub, e.target.value)} disabled={busy} {...extra} {...errProps(id, err(`${k}_${sub}`))} />
        <FieldError id={`${id}-error`} text={err(`${k}_${sub}`)} />
      </div>
    )
  }
  const check = (k, label, hint) => (
    <div>
      <label className="flex items-center gap-2 text-sm" htmlFor={`bp-${k}`}>
        <input id={`bp-${k}`} type="checkbox" checked={!!f[k]} onChange={(e) => set(k, e.target.checked)} disabled={busy} /> {label}
      </label>
      {hint && <p className="ms-6 text-xs text-slate-500">{hint}</p>}
    </div>
  )
  const addTag = () => {
    const t = tag.trim().toLowerCase().replace(/\s+/g, '_')
    if (t && !f.types.includes(t)) set('types', [...f.types, t])
    setTag('')
  }
  const legend = 'text-sm font-semibold text-slate-900 mb-2'
  return (
    <form className="card p-4 sm:p-5 space-y-5" noValidate onSubmit={submit} aria-label={plan ? `Edit ${plan.name}` : 'New plan'} data-testid="benefit-plan-form">
      <h3 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{plan ? `Edit ${plan.name}` : 'New Plan'}</h3>

      <fieldset>
        <legend className={legend}>The Policy</legend>
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label className="label" htmlFor="bp-kind">Kind</label>
            <select id="bp-kind" className="input" value={f.kind} disabled={busy} {...errProps('bp-kind', err('kind'))}
              onChange={(e) => {
                const k = e.target.value
                setF((x) => ({ ...x, kind: k, exclude_esi: k === 'health', ...(!plan && ['life', 'accident'].includes(k) ? { spouse: false, children: '0', parents: 'none' } : {}) }))
                clear()
              }}>
              {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <FieldError id="bp-kind-error" text={err('kind')} />
          </div>
          {field('name', 'Name', { maxLength: 120, 'data-testid': 'bp-name' }, true)}
          {companies.length > 1 ? (
            <div>
              <label className="label" htmlFor="bp-entity_id">Company</label>
              <select id="bp-entity_id" className="input" value={f.entity_id} onChange={(e) => set('entity_id', e.target.value)} disabled={busy} {...errProps('bp-entity_id', err('entity_id'))}>
                <option value="">Every company</option>
                {companies.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
              <FieldError id="bp-entity_id-error" text={err('entity_id')} />
            </div>
          ) : <span className="hidden sm:block" />}
          {field('insurer', 'Insurer', { maxLength: 120 })}
          {field('policy_no', 'Policy number', { maxLength: 60 })}
          <span className="hidden sm:block" />
          {field('valid_from', 'Valid from', { type: 'date', 'data-testid': 'bp-valid-from' }, true)}
          {field('valid_to', 'Valid to', { type: 'date', min: f.valid_from || undefined, 'data-testid': 'bp-valid-to' }, true)}
          <span className="hidden sm:block" />
          <div>
            <label className="label" htmlFor="bp-cover_type">Cover</label>
            <select id="bp-cover_type" className="input" value={f.cover_type} onChange={(e) => set('cover_type', e.target.value)} disabled={busy} {...errProps('bp-cover_type', err('cover_type'))}>
              {COVER_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <FieldError id="bp-cover_type-error" text={err('cover_type')} />
          </div>
          {f.cover_type === 'ctc_multiple'
            ? field('ctc_multiple', 'Times the yearly CTC', { type: 'number', min: 0, step: 'any', inputMode: 'decimal' })
            : field('sum_insured', `Sum insured (${sym})`, { type: 'number', min: 0, step: '1', inputMode: 'decimal' })}
        </div>
        <div className="mt-3 flex flex-wrap gap-x-6 gap-y-2">
          {check('mandatory', 'Everyone eligible is covered', 'Off: an optional plan people join themselves.')}
          {plan && check('is_active', 'In use')}
        </div>
      </fieldset>

      <fieldset>
        <legend className={legend}>Who Is Covered</legend>
        <div className="space-y-3">
          <div>
            <label className="label" htmlFor="bp-tag">Employment types <span className="font-normal text-slate-400">(none = everyone)</span></label>
            <div className="flex flex-wrap items-center gap-1.5">
              {f.types.map((t) => (
                <span key={t} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs">
                  {t.replace(/_/g, ' ')}
                  <button type="button" onClick={() => set('types', f.types.filter((x) => x !== t))} disabled={busy} aria-label={`Remove ${t.replace(/_/g, ' ')}`}><X size={12} /></button>
                </span>
              ))}
              <input id="bp-tag" className="input max-w-[12rem]" maxLength={40} list="bp-tag-list" value={tag} disabled={busy} placeholder="e.g. full_time"
                onChange={(e) => setTag(e.target.value)} onBlur={addTag}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); addTag() } }} />
              <datalist id="bp-tag-list">{EMPLOYMENT.map((t) => <option key={t} value={t} />)}</datalist>
            </div>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {check('after_probation', 'Only after probation')}
            {check('exclude_esi', 'Not for people covered by ESI')}
          </div>
          <div className="grid gap-3 sm:grid-cols-4 items-end">
            {check('spouse', 'Spouse')}
            {field('children', 'Children (at most)', { type: 'number', min: 0, max: 10, step: '1' })}
            {field('child_age', 'Children up to age', { type: 'number', min: 0, max: 40, step: '1' })}
            <div>
              <label className="label" htmlFor="bp-parents">Parents</label>
              <select id="bp-parents" className="input" value={f.parents} onChange={(e) => set('parents', e.target.value)} disabled={busy} {...errProps('bp-parents', err('parents'))}>
                <option value="none">None</option>
                <option value="either">Parents or parents-in-law</option>
                <option value="both">Both</option>
              </select>
              <FieldError id="bp-parents-error" text={err('parents')} />
            </div>
          </div>
        </div>
      </fieldset>

      <fieldset>
        <legend className={legend}>Premium (a Year, Before GST)</legend>
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label className="label" htmlFor="bp-mode">Worked out</label>
              <select id="bp-mode" className="input" value={f.mode} onChange={(e) => set('mode', e.target.value)} disabled={busy} {...errProps('bp-mode', err('mode'))}>
                <option value="flat">A flat amount per member</option>
                <option value="age_band">By age band</option>
                <option value="per_thousand">Per thousand of the sum insured</option>
              </select>
              <FieldError id="bp-mode-error" text={err('mode')} />
            </div>
            {field('gst', 'GST (%)', { type: 'number', min: 0, max: 50, step: 'any' })}
            {f.mode === 'per_thousand' && field('rate', `Rate per ${sym} 1,000`, { type: 'number', min: 0, step: 'any', inputMode: 'decimal' })}
          </div>
          {f.mode === 'flat' && (
            <div className="grid gap-3 grid-cols-2 sm:grid-cols-4">
              {MTYPES.map(([k, l]) => <Fragment key={k}>{nested('flat', k, `${l} (${sym})`, k === 'self' ? { 'data-testid': 'bp-flat-self' } : {})}</Fragment>)}
            </div>
          )}
          {f.mode === 'age_band' && (
            <div className="space-y-2">
              <div className="overflow-x-auto">
              <table className="text-sm">
                <thead className="text-xs text-slate-500"><tr><th className="pe-2 text-start font-medium">Up to Age</th><th className="pe-2 text-start font-medium">Amount ({sym})</th><th><span className="sr-only">Remove</span></th></tr></thead>
                <tbody>
                  {f.bands.map((b, i) => (
                    <tr key={i}>
                      <td className="pe-2 py-1"><input className="input w-28" type="number" min="0" max="120" step="1" aria-label={`Band ${i + 1}: up to age`} placeholder="and older" value={b.age_upto} onChange={(e) => setRow('bands', i, 'age_upto', e.target.value)} disabled={busy} {...(i === 0 ? invalidProps('bp-bands', err('bands')) : {})} /></td>
                      <td className="pe-2 py-1"><input className="input w-36" type="number" min="0" step="any" aria-label={`Band ${i + 1}: amount`} value={b.amount} onChange={(e) => setRow('bands', i, 'amount', e.target.value)} disabled={busy} /></td>
                      <td className="py-1"><button type="button" className="btn-secondary text-xs" disabled={busy || f.bands.length < 2} onClick={() => set('bands', f.bands.filter((_, j) => j !== i))} aria-label={`Remove band ${i + 1}`}><Trash2 size={13} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
              <p className="text-xs text-slate-500">Leave the last band's age blank: it covers everyone older.</p>
              <FieldError id="bp-bands-error" text={err('bands')} />
              <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => set('bands', [...f.bands, { age_upto: '', amount: '' }])}><Plus size={13} /> Add a Band</button>
            </div>
          )}
          <div>
            <p className="text-xs font-medium text-slate-700 mb-1">Paid by the company (% of each member's premium)</p>
            <div className="grid gap-3 grid-cols-2 sm:grid-cols-4">
              {MTYPES.map(([k, l]) => <Fragment key={k}>{nested('employer', k, `${l} (%)`, { max: 100 })}</Fragment>)}
            </div>
          </div>
        </div>
      </fieldset>

      <fieldset>
        <legend className={legend}>Top-ups <span className="font-normal text-xs text-slate-500">(optional extra cover; the person pays all of it)</span></legend>
        <div className="space-y-2">
          {f.top_ups.map((t, i) => (
            <div key={i} className="grid gap-2 grid-cols-2 sm:grid-cols-[8rem_1fr_9rem_9rem_auto] items-end">
              {[['code', 'Code'], ['label', 'Label'], ['sum_insured', `Extra sum insured (${sym})`], ['premium', `Premium (${sym})`]].map(([k, l]) => (
                <div key={k}>
                  <label className="label" htmlFor={`bp-top-${i}-${k}`}>{l}</label>
                  <input id={`bp-top-${i}-${k}`} className="input" value={t[k]} disabled={busy} onChange={(e) => setRow('top_ups', i, k, e.target.value)}
                    {...(k === 'code' ? invalidProps('bp-top_ups', t.label.trim() && !t.code.trim() ? err('top_ups') : '') : {})}
                    {...(['sum_insured', 'premium'].includes(k) ? { type: 'number', min: 0, step: 'any' } : { maxLength: k === 'code' ? 20 : 80 })} />
                </div>
              ))}
              <button type="button" className="btn-secondary text-xs mb-0.5" disabled={busy} onClick={() => set('top_ups', f.top_ups.filter((_, j) => j !== i))} aria-label={`Remove top-up ${i + 1}`}><Trash2 size={13} /></button>
            </div>
          ))}
          <FieldError id="bp-top_ups-error" text={err('top_ups')} />
          <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => set('top_ups', [...f.top_ups, { code: '', label: '', sum_insured: '', premium: '' }])}><Plus size={13} /> Add a Top-up</button>
        </div>
      </fieldset>

      <fieldset>
        <legend className={legend}>Joining, Changes and Recovery</legend>
        <div className="grid gap-3 sm:grid-cols-3">
          {field('join_days', 'Days to join after joining the company', { type: 'number', min: 0, max: 365, step: '1' })}
          {field('window_from', 'Yearly window from', { type: 'date' })}
          {field('window_to', 'Yearly window to', { type: 'date' })}
          {field('life_event_days', 'Days to report a life event', { type: 'number', min: 0, max: 365, step: '1' })}
          <div>
            <label className="label" htmlFor="bp-recovery">The employee's share</label>
            <select id="bp-recovery" className="input" value={f.recovery} onChange={(e) => set('recovery', e.target.value)} disabled={busy} {...errProps('bp-recovery', err('recovery'))}>
              <option value="monthly">Taken from the salary monthly</option>
              <option value="once">Taken at once</option>
            </select>
            <FieldError id="bp-recovery-error" text={err('recovery')} />
          </div>
          <div className="self-end pb-2">{check('refund_on_exit', 'Refund the unused share on exit')}</div>
        </div>
      </fieldset>

      <fieldset>
        <legend className={legend}>Claims</legend>
        <div className="grid gap-3 sm:grid-cols-3">
          {field('tpa_name', 'TPA', { maxLength: 120 })}
          {field('tpa_helpline', 'TPA helpline', { maxLength: 60, type: 'tel' })}
          {field('claim_url', 'How to claim (link)', { maxLength: 300, type: 'url', placeholder: 'https://' })}
        </div>
      </fieldset>

      <FormError text={errs.text} testid="benefit-plan-error" />
      <div className="flex gap-2 justify-end">
        <button type="button" className="btn-secondary" onClick={cancel} disabled={busy}><X size={15} aria-hidden="true" /> Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="benefit-plan-save">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save Plan'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── changes */

const STATUSES = [['requested', 'Waiting'], ['approved', 'Approved'], ['rejected', 'Rejected'], ['cancelled', 'Cancelled'], ['', 'All']]

function Changes() {
  const [status, setStatus] = useState('requested')
  const plans = usePlans()
  const cur = useCurrency()
  const q = useQuery({
    queryKey: ['benefit-changes', status],
    queryFn: () => api.get('/api/benefits/changes', { params: { status } }).then((r) => r.data),
  })
  const curOf = (planId) => cur((plans.data || []).find((p) => p.id === planId)?.entity_id)
  return (
    <div className="space-y-4" data-testid="benefit-changes">
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Change status">
        {STATUSES.map(([k, l]) => (
          <button key={k || 'all'} type="button" aria-pressed={status === k} onClick={() => setStatus(k)} data-testid={`benefit-changes-status-${k || 'all'}`}
            className={`px-3 py-1 rounded-full text-xs font-medium border ${status === k ? 'bg-brand-50 border-brand-200 text-brand-700' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>{l}</button>
        ))}
      </div>
      <div className="card overflow-x-auto">
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <div className="p-4"><LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the changes" /></div>
        ) : !q.data?.length ? (
          <EmptyState icon={ClipboardList} testid="benefit-changes-empty" title={status ? 'No Changes With This Status' : 'No Changes Yet'}
            text={status === 'requested' ? 'Nothing waits for you: requests people send from My Benefits show here.' : 'Pick another status to see more.'} />
        ) : (
          <table className="w-full text-sm min-w-[1100px]" data-testid="benefit-changes-table">
            <thead className="table-head"><tr>
              {['Person', 'Plan', 'Change', 'Effective', 'Members'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['Company a Year', 'Employee a Year'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              <th className={th}>Status</th>
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.map((c) => <ChangeRow key={c.id} c={c} cur={curOf(c.plan_id)} />)}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

function ChangeRow({ c, cur }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [fieldErr, setFieldErr] = useState('')
  const pv = c.preview || {}
  const approve = useMutation({
    mutationFn: () => api.post(`/api/benefits/changes/${c.id}/approve`).then((r) => r.data),
    onSuccess: () => { refreshAll(qc); toast.success(`${c.name}: approved`) },
    onError: (e) => toast.error(errorText(e, 'Could not approve the change')),
  })
  const reject = useMutation({
    mutationFn: () => api.post(`/api/benefits/changes/${c.id}/reject`, { reason: text.trim() }).then((r) => r.data),
    onSuccess: () => { setOpen(false); setText(''); refreshAll(qc); toast.success(`${c.name}: rejected`) },
    onError: (e) => {
      const x = splitErrors(e, ['reason'], 'Could not reject the change')
      if (x.fields.reason) setFieldErr(x.fields.reason)
      else toast.error(x.toast)
    },
  })
  const busy = approve.isPending || reject.isPending
  const fid = `bc-reason-${c.id}`
  return (
    <>
      <tr data-testid={`benefit-change-${c.id}`}>
        <td className={td}><span className="font-medium text-slate-900 [overflow-wrap:anywhere]">{c.name}</span><span className="block text-xs text-slate-500">{dateText(c.created_at)}</span></td>
        <td className={td}>{c.plan}</td>
        <td className={td}>{ACTIONS[c.action] || c.action}<span className="block text-xs text-slate-500">{reasonText(c)}</span>
          {c.note && <span className="block text-xs text-slate-500 break-words">{c.note}</span>}</td>
        <td className={`${td} whitespace-nowrap`}>{dateText(c.effective)}</td>
        <td className={`${td} text-xs text-slate-600 max-w-[16rem]`}>{c.action === 'leave' ? '—' : membersText(pv.members) || '—'}
          {pv.top_up && <span className="block">Top-up: {pv.top_up.label || pv.top_up.code}</span>}</td>
        <td className={num}>{c.action === 'leave' ? '—' : money(Number(pv.employer) || 0, cur)}</td>
        <td className={num}>{c.action === 'leave' ? '—' : money(Number(pv.employee) || 0, cur)}</td>
        <td className={td}><ChangeChip status={c.status} testid={`benefit-change-status-${c.id}`} />
          {c.reject_reason && <span className="block text-xs text-red-700 break-words">{c.reject_reason}</span>}</td>
        <td className={`${td} text-end whitespace-nowrap`}>
          {c.status === 'requested' && (
            <>
              <button type="button" className="btn-primary text-xs me-1" disabled={busy} onClick={() => approve.mutate()} aria-label={`Approve the change of ${c.name}`} data-testid={`benefit-change-approve-${c.id}`}>
                {approve.isPending ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Approve</button>
              <button type="button" className="btn-secondary text-xs text-red-700" disabled={busy} aria-expanded={open} onClick={() => { setOpen(!open); setFieldErr('') }} aria-label={`Reject the change of ${c.name}`} data-testid={`benefit-change-reject-${c.id}`}>
                <Ban size={13} /> Reject</button>
            </>
          )}
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={9} className="px-3 pb-3">
            <form className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" noValidate aria-label={`Reject the change of ${c.name}`}
              onSubmit={(e) => {
                e.preventDefault()
                if (text.trim().length < 3) { setFieldErr('Why it is not approved (at least 3 characters)'); focusFirstError(); return }
                setFieldErr('')
                reject.mutate()
              }}>
              <label className="label label-req" htmlFor={fid}>Why reject {c.name}'s change?</label>
              <input id={fid} className="input w-full max-w-md" value={text} maxLength={300} disabled={busy} onChange={(e) => { setText(e.target.value); setFieldErr('') }} {...errProps(fid, fieldErr)} />
              <FieldError id={`${fid}-error`} text={fieldErr} />
              <div className="flex gap-2 justify-end">
                <button type="button" className="btn-secondary text-xs" onClick={() => { if (confirmDiscard(!!text.trim())) { setOpen(false); setText('') } }} disabled={busy}><X size={13} /> Close</button>
                <button type="submit" className="btn-primary text-xs bg-red-600 hover:bg-red-700" disabled={busy} data-testid={`benefit-change-reject-yes-${c.id}`}>
                  {reject.isPending ? <Loader2 size={13} className="animate-spin" /> : <Ban size={13} />} Reject</button>
              </div>
            </form>
          </td>
        </tr>
      )}
    </>
  )
}

/* ─────────────────────────────────────────────────────────────── members */

function Members() {
  const plans = usePlans()
  const cur = useCurrency()
  const [planId, setPlanId, plan] = usePlanChoice(plans.data)
  const [enrolling, setEnrolling] = useState(false)
  const q = useQuery({
    queryKey: ['benefit-members', planId], enabled: !!planId,
    queryFn: () => api.get('/api/benefits/members', { params: { plan_id: Number(planId) } }).then((r) => r.data),
  })
  if (!plans.data?.length) return <NoPlans plans={plans} />
  const c = cur(plan?.entity_id)
  return (
    <div className="space-y-4" data-testid="benefit-members">
      <div className="flex flex-wrap items-end gap-3">
        <PlanSelect id="bm-plan" plans={plans.data} value={planId} onChange={setPlanId} />
        <span className="flex-1" />
        {!enrolling && (
          <button type="button" className="btn-primary" onClick={() => setEnrolling(true)} data-testid="benefit-enrol-open">
            <UserPlus size={15} aria-hidden="true" /> Enrol Someone
          </button>
        )}
      </div>
      {enrolling && <EnrolForm plans={plans.data} planId={planId} onDone={() => setEnrolling(false)} />}
      <div className="card overflow-x-auto">
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <div className="p-4"><LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the members" /></div>
        ) : !q.data?.length ? (
          <EmptyState icon={Users} testid="benefit-members-empty" title="No Members Yet" text="Nobody is enrolled in this plan. Use Enrol Someone, or people join from My Benefits." />
        ) : (
          <table className="w-full text-sm min-w-[1000px]" data-testid="benefit-members-table">
            <thead className="table-head"><tr>
              {['Person', 'Covered', 'From – to'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['Sum Insured', 'Company a Year', 'Employee a Year'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              <th className={th}>Member ID</th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.map((e) => (
                <tr key={e.id} data-testid={`benefit-member-${e.id}`}>
                  <td className={td}>
                    <span className="font-medium text-slate-900 [overflow-wrap:anywhere]">{e.name}</span>
                    <span className="block text-xs text-slate-500">{[e.code && `#${e.code}`, e.department].filter(Boolean).join(' · ') || '—'}</span>
                    {e.status !== 'active' && <Chip>{e.status}</Chip>}
                  </td>
                  <td className={`${td} text-xs text-slate-600 max-w-[16rem]`}>{membersText(e.members) || '—'}{e.top_up && <span className="block">Top-up: {e.top_up}</span>}</td>
                  <td className={`${td} whitespace-nowrap`}>{periodText(e.from_date, e.to_date)}</td>
                  <td className={num}>{sumInsuredText(plan, e.sum_insured, c)}</td>
                  <td className={num}>{money(Number(e.employer_year) || 0, c)}</td>
                  <td className={num}>{money(Number(e.employee_year) || 0, c)}</td>
                  <td className={td}><MemberIdCell e={e} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

function MemberIdCell({ e }) {
  const qc = useQueryClient()
  const [v, setV] = useState(e.member_id || '')
  const save = useMutation({
    mutationFn: () => api.put(`/api/benefits/members/${e.id}`, { member_id: v.trim() || null }).then((r) => r.data),
    onSuccess: (x) => { setV(x.member_id || ''); qc.invalidateQueries({ queryKey: ['benefit-members'] }); toast.success(`${e.name}: member id saved`) },
    onError: (err) => toast.error(errorText(err, 'Could not save the member id')),
  })
  const changed = v.trim() !== (e.member_id || '')
  return (
    <form className="flex items-center gap-1" noValidate onSubmit={(x) => { x.preventDefault(); if (changed) save.mutate() }}>
      <input className="input w-32 font-mono text-xs" value={v} maxLength={40} disabled={save.isPending} aria-label={`Insurer's member id of ${e.name}`}
        onChange={(x) => setV(x.target.value)} onBlur={() => { if (changed && !save.isPending) save.mutate() }} data-testid={`benefit-member-id-${e.id}`} />
      {save.isPending && <Loader2 size={13} className="animate-spin text-slate-400" aria-hidden="true" />}
    </form>
  )
}

function EnrolForm({ plans, planId, onDone }) {
  const qc = useQueryClient()
  const people = usePeople(true)
  const [f, setF] = useState({ employee_id: '', plan_id: planId, action: 'enrol', dependant_ids: [], top_up: '', effective: '', note: '' })
  const dirty = !!(f.employee_id || f.effective || f.note.trim() || f.dependant_ids.length)
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const deps = useQuery({
    queryKey: ['benefit-deps', f.employee_id], enabled: !!f.employee_id,
    queryFn: () => api.get(`/api/benefits/employees/${f.employee_id}/dependants`).then((r) => r.data),
  })
  const plan = plans.find((p) => String(p.id) === String(f.plan_id))
  const enrol = useMutation({
    mutationFn: () => api.post('/api/benefits/enrol', {
      employee_id: Number(f.employee_id), plan_id: Number(f.plan_id), action: f.action,
      dependant_ids: f.action === 'leave' ? [] : f.dependant_ids, top_up: f.action !== 'leave' && f.top_up ? f.top_up : null,
      effective: f.effective || null, note: f.note.trim() || null,
    }).then((r) => r.data),
    onSuccess: (c) => {
      refreshAll(qc)
      toast.success(c.status === 'approved' ? `${c.name}: done, from ${dateText(c.effective)}` : `${c.name}: sent to another pay HR person to approve`)
      onDone()
    },
    onError: (e) => { setErrs(splitErrors(e, ['employee_id', 'plan_id', 'action', 'dependant_ids', 'top_up', 'effective', 'note'], 'Could not enrol them')); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const bad = {}
    if (!f.employee_id) bad.employee_id = 'Pick the person'
    const depBad = f.action !== 'leave' && depsProblem(plan?.dependants, (deps.data || []).filter((d) => f.dependant_ids.includes(d.id)))
    if (depBad) bad.dependant_ids = depBad
    if (Object.keys(bad).length) { setErrs({ fields: bad, text: '' }); focusFirstError(); return }
    setErrs({ fields: {}, text: '' })
    enrol.mutate()
  }
  const fe = errs.fields
  const busy = enrol.isPending
  const toggle = (id) => set('dependant_ids', f.dependant_ids.includes(id) ? f.dependant_ids.filter((x) => x !== id) : [...f.dependant_ids, id])
  const active = (deps.data || []).filter((d) => d.is_active)
  return (
    <form className="card p-4 sm:p-5 space-y-3" noValidate onSubmit={submit} aria-label="Enrol someone" data-testid="benefit-enrol-form">
      <h3 className="font-semibold text-slate-900">Enrol Someone</h3>
      <p className="text-xs text-slate-500">On a person's behalf: done at once (your own is approved by another pay HR person).</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label className="label label-req" htmlFor="be-employee">Person</label>
          <select id="be-employee" className="input" value={f.employee_id} disabled={busy || people.isLoading}
            onChange={(e) => { setF((x) => ({ ...x, employee_id: e.target.value, dependant_ids: [] })); setErrs({ fields: {}, text: '' }) }} {...errProps('be-employee', fe.employee_id)}>
            <option value="">{people.isLoading ? 'Loading…' : 'Pick the person'}</option>
            {(people.data || []).map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}{p.designation ? ` · ${p.designation}` : ''}</option>)}
          </select>
          <FieldError id="be-employee-error" text={fe.employee_id} />
          {people.isError && <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the list of people" />}
        </div>
        <div>
          <label className="label" htmlFor="be-plan">Plan</label>
          <select id="be-plan" className="input" value={f.plan_id} disabled={busy} onChange={(e) => set('plan_id', e.target.value)} {...errProps('be-plan', fe.plan_id)}>
            {plans.map((p) => <option key={p.id} value={p.id}>{p.name} · {dateText(p.valid_from)} – {dateText(p.valid_to)}</option>)}
          </select>
          <FieldError id="be-plan-error" text={fe.plan_id} />
        </div>
        <div>
          <label className="label" htmlFor="be-action">Change</label>
          <select id="be-action" className="input" value={f.action} disabled={busy} onChange={(e) => set('action', e.target.value)} {...errProps('be-action', fe.action)}>
            <option value="enrol">Join</option>
            <option value="change">Change the family covered</option>
            <option value="leave">Leave the plan</option>
          </select>
          <FieldError id="be-action-error" text={fe.action} />
        </div>
      </div>
      {f.action !== 'leave' && f.employee_id && (
        <fieldset>
          <legend className="label">Family members covered (besides the person)</legend>
          {deps.isLoading ? <p className="text-sm text-slate-400">Loading…</p> : deps.isError ? (
            <LoadError compact error={deps.error} onRetry={deps.refetch} retrying={deps.isFetching} fallback="Could not load their family" />
          ) : !active.length ? <p className="text-sm text-slate-400">No family members on record.</p> : (
            <div className="flex flex-wrap gap-x-5 gap-y-1">
              {active.map((d) => (
                <label key={d.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={f.dependant_ids.includes(d.id)} onChange={() => toggle(d.id)} disabled={busy} {...invalidProps('be-deps', fe.dependant_ids)} />
                  {d.name} <span className="text-xs text-slate-500">{d.relation_label}{d.age != null ? ` · ${d.age} y` : ''}</span>
                </label>
              ))}
            </div>
          )}
          <FieldError id="be-deps-error" text={fe.dependant_ids} />
        </fieldset>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        {f.action !== 'leave' && plan?.top_ups?.length > 0 && (
          <div>
            <label className="label" htmlFor="be-top">Top-up</label>
            <select id="be-top" className="input" value={f.top_up} disabled={busy} onChange={(e) => set('top_up', e.target.value)} {...errProps('be-top', fe.top_up)}>
              <option value="">None</option>
              {plan.top_ups.map((t) => <option key={t.code} value={t.code}>{t.label || t.code}</option>)}
            </select>
            <FieldError id="be-top-error" text={fe.top_up} />
          </div>
        )}
        <div>
          <label className="label" htmlFor="be-effective">From <span className="font-normal text-slate-400">(blank = today)</span></label>
          <input id="be-effective" type="date" className="input" value={f.effective} disabled={busy} onChange={(e) => set('effective', e.target.value)} {...errProps('be-effective', fe.effective)} />
          <FieldError id="be-effective-error" text={fe.effective} />
        </div>
        <div>
          <label className="label" htmlFor="be-note">Note <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="be-note" className="input" maxLength={300} value={f.note} disabled={busy} onChange={(e) => set('note', e.target.value)} {...errProps('be-note', fe.note)} />
          <FieldError id="be-note-error" text={fe.note} />
        </div>
      </div>
      <FormError text={errs.text} testid="benefit-enrol-error" />
      <div className="flex gap-2 justify-end">
        <button type="button" className="btn-secondary" onClick={() => { if (confirmDiscard(dirty)) onDone() }} disabled={busy}><X size={15} aria-hidden="true" /> Close</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="benefit-enrol-save">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── insurer files */

function Files() {
  const qc = useQueryClient()
  const plans = usePlans()
  const cur = useCurrency()
  const [planId, setPlanId, plan] = usePlanChoice(plans.data)
  const [month, setMonth] = useState(thisMonth)
  const [y, m] = ym(month)
  const q = useQuery({
    queryKey: ['benefit-endorse', planId, y, m], enabled: !!planId && !!y,
    queryFn: () => api.get('/api/benefits/endorsements', { params: { plan_id: Number(planId), year: y, month: m } }).then((r) => r.data),
  })
  const sent = useMutation({
    mutationFn: () => api.post('/api/benefits/endorsements/sent', { plan_id: Number(planId), year: y, month: m }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['benefit-endorse'] }); toast.success('Marked as sent to the insurer') },
    onError: (e) => toast.error(errorText(e, 'Could not mark it sent')),
  })
  const [downloading, setDownloading] = useState(false)
  const download = async () => {
    setDownloading(true)
    const err = await downloadFile('/api/benefits/endorsements.xlsx', { plan_id: Number(planId), year: y, month: m }, `Endorsements_${planId}_${month}.xlsx`, 'Could not download the file')
    setDownloading(false)
    if (err) toast.error(err)
  }
  if (!plans.data?.length) return <NoPlans plans={plans} />
  const c = cur(plan?.entity_id)
  const d = q.data
  const rows = d?.rows || []
  return (
    <div className="space-y-5" data-testid="benefit-files">
      <div className="flex flex-wrap items-end gap-3">
        <PlanSelect id="bf-plan" plans={plans.data} value={planId} onChange={setPlanId} />
        <div>
          <label className="label" htmlFor="bf-month">Month</label>
          <input id="bf-month" type="month" className="input" value={month} onChange={(e) => setMonth(e.target.value)} />
        </div>
      </div>

      <section className="card p-4 space-y-3" aria-labelledby="bf-endorse-title">
        <div className="flex flex-wrap items-center gap-2">
          <div className="me-auto">
            <h3 id="bf-endorse-title" className="font-semibold text-slate-900">Endorsements</h3>
            <p className="text-xs text-slate-500">The month's additions and deletions, for the insurer.</p>
          </div>
          <button type="button" className="btn-secondary text-sm" disabled={!y || downloading} onClick={download} data-testid="benefit-endorse-download">
            {downloading ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} aria-hidden="true" />} Download Excel</button>
          <button type="button" className="btn-primary text-sm" disabled={!y || sent.isPending || !q.data} onClick={() => sent.mutate()} data-testid="benefit-endorse-sent">
            {sent.isPending ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} aria-hidden="true" />} Mark Sent</button>
        </div>
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the endorsements" />
        ) : d && (
          <>
            <p className="text-sm text-slate-700" data-testid="benefit-endorse-summary">
              {d.additions} {d.additions === 1 ? 'addition' : 'additions'} · {d.deletions} {d.deletions === 1 ? 'deletion' : 'deletions'} · premium <span dir="ltr">{money(Number(d.premium) || 0, c)}</span>
              {d.sent_at ? <span className="ms-2 text-emerald-700">Sent on {dateText(d.sent_at)}</span> : <span className="ms-2 text-slate-500">Not sent yet</span>}
            </p>
            {!rows.length ? <EmptyState compact icon={FileText} title="No Additions or Deletions" text="Nobody joined or left this plan in this month. Pick another month to see more." /> : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm min-w-[960px]" data-testid="benefit-endorse-table">
                  <thead className="table-head"><tr>
                    {['', 'Employee', 'Member', 'Relation', 'Date of Birth', 'Gender', 'Date'].map((h, i) => <th key={i} className={th}>{h || <span className="sr-only">Action</span>}</th>)}
                    {['Sum Insured', 'Premium'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
                    <th className={th}>Member ID</th>
                  </tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {rows.map((r, i) => (
                      <tr key={i}>
                        <td className={td}><Chip tone={r.action === 'Deletion' ? 'bg-red-50 text-red-700' : 'bg-emerald-100 text-emerald-800'}>{r.action}</Chip></td>
                        <td className={td}>{r.employee_name}{r.employee_code && <span className="block text-xs text-slate-500">#{r.employee_code}</span>}</td>
                        <td className={td}>{r.member_name}</td>
                        <td className={td}>{r.relation}</td>
                        <td className={`${td} whitespace-nowrap`}>{dateText(r.date_of_birth) || '—'}</td>
                        <td className={td}>{r.gender || '—'}</td>
                        <td className={`${td} whitespace-nowrap`}>{dateText(r.date)}</td>
                        <td className={num}>{r.sum_insured != null ? money(Number(r.sum_insured) || 0, c) : '—'}</td>
                        <td className={num}>{money(Number(r.premium) || 0, c)}</td>
                        <td className={`${td} font-mono text-xs`}>{r.member_id || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>

      <Cards planId={planId} />
    </div>
  )
}

function Cards({ planId }) {
  const qc = useQueryClient()
  const people = usePeople(true)
  const [file, setFile] = useState(null)
  const [fileKey, setFileKey] = useState(0)
  const [result, setResult] = useState(null)
  const [uploadError, setUploadError] = useState('')
  const [fileError, setFileError] = useState('')
  const list = useQuery({
    queryKey: ['benefit-cards', planId], enabled: !!planId,
    queryFn: () => api.get('/api/benefits/cards', { params: { plan_id: Number(planId) } }).then((r) => r.data),
  })
  const upload = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('file', file)
      return api.post('/api/benefits/cards/upload', fd, { params: { plan_id: Number(planId) }, ...LONG }).then((r) => r.data)
    },
    onSuccess: (r) => { setResult(r); setUploadError(''); setFile(null); setFileKey((k) => k + 1); qc.invalidateQueries({ queryKey: ['benefit-cards'] }); qc.invalidateQueries({ queryKey: ['benefit-report'] }) },
    onError: (e) => { setResult(null); setUploadError(errorText(e, 'Could not upload the file')) },
  })
  const rows = list.data || []
  const skipped = result?.skipped_same_file || []
  return (
    <section className="card p-4 space-y-3" aria-labelledby="bf-cards-title" data-testid="benefit-cards">
      <div>
        <h3 id="bf-cards-title" className="font-semibold text-slate-900">E-cards</h3>
        <p className="text-xs text-slate-500">Upload the insurer's zip of PDFs (or one PDF). Each is matched by the employee code or member id in its file name.</p>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto] gap-3 items-end">
        <div className="min-w-0">
          <label htmlFor="bf-file" className="label">Zip or PDF</label>
          <input key={fileKey} id="bf-file" type="file" accept=".zip,.pdf,application/zip,application/pdf" className="input text-sm"
            onChange={(e) => { const x = e.target.files?.[0] || null; const bad = cardFileProblem(x); setFileError(bad); setFile(bad ? null : x); setUploadError(''); setResult(null) }}
            data-testid="benefit-cards-file" {...invalidProps('bf-file', fileError)} />
          {fileError && <p id="bf-file-error" className="field-error" role="alert">{fileError}</p>}
        </div>
        <button type="button" className="btn-primary justify-center" disabled={!file || !planId || upload.isPending} onClick={() => upload.mutate()} data-testid="benefit-cards-upload">
          {upload.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} Upload
        </button>
      </div>
      <FormError text={uploadError} testid="benefit-cards-error" />
      {result && (
        <p className="text-sm text-slate-700" role="status" data-testid="benefit-cards-result">
          {result.matched} matched · {result.unmatched} not matched · {skipped.length} already uploaded
          {skipped.length > 0 && <span className="block text-xs text-slate-500 break-words">Already here: {skipped.join(', ')}</span>}
        </p>
      )}
      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the e-cards" />
      ) : !rows.length ? <EmptyState compact icon={FileText} title="No E-cards Yet" text="Upload the insurer's zip above and each person's e-card shows here." /> : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm min-w-[720px]" data-testid="benefit-cards-table">
            <thead className="table-head"><tr>
              {['Person', 'File', 'Uploaded'].map((h) => <th key={h} className={th}>{h}</th>)}
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {[...rows].sort((a, b) => (a.employee_id ? 1 : 0) - (b.employee_id ? 1 : 0)).map((c) => <CardRow key={c.id} c={c} people={people} />)}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

// A zip or a PDF: each PDF at most 5 MB, the upload at most 200 MB (routers/benefits.py, tds_certificates.pdfs_in)
function cardFileProblem(f) {
  if (!f) return ''
  const n = (f.name || '').toLowerCase()
  if (!n.endsWith('.zip') && !n.endsWith('.pdf')) return "Upload the insurer's zip of PDFs, or a PDF"
  if (n.endsWith('.pdf') && f.size > 5 * 1024 * 1024) return `${f.name} is larger than 5 MB`
  if (f.size > 200 * 1024 * 1024) return 'The upload is larger than 200 MB: split the zip'
  return ''
}

function CardRow({ c, people }) {
  const qc = useQueryClient()
  const [who, setWho] = useState('')
  const [opening, setOpening] = useState(false)
  const match = useMutation({
    mutationFn: () => api.post(`/api/benefits/cards/${c.id}/match`, { employee_id: Number(who) }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['benefit-cards'] }); qc.invalidateQueries({ queryKey: ['benefit-report'] }); toast.success(`${c.file_name}: matched`) },
    onError: (e) => toast.error(errorText(e, 'Could not match the card')),
  })
  const open = async () => {
    setOpening(true)
    const err = await downloadFile(`/api/benefits/cards/${c.id}/file`, undefined, c.file_name || 'e-card.pdf', 'Could not open the e-card')
    setOpening(false)
    if (err) toast.error(err)
  }
  const sid = `bf-match-${c.id}`
  return (
    <tr data-testid={`benefit-card-${c.id}`}>
      <td className={td}>
        {c.employee_id ? <span className="font-medium text-slate-900 [overflow-wrap:anywhere]">{c.name}</span> : (
          <div className="flex flex-wrap items-center gap-1">
            <label className="sr-only" htmlFor={sid}>Whose e-card is {c.file_name}?</label>
            <select id={sid} className="input w-full max-w-[16rem]" value={who} onChange={(e) => setWho(e.target.value)} disabled={match.isPending}>
              <option value="">Not matched: pick the person</option>
              {(people.data || []).map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}</option>)}
            </select>
            <button type="button" className="btn-secondary text-xs" disabled={!who || match.isPending} onClick={() => match.mutate()} data-testid={`benefit-card-match-${c.id}`}>
              {match.isPending ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Match</button>
          </div>
        )}
      </td>
      <td className={`${td} text-xs break-all`}>{c.file_name}{c.key_in_name && <span className="block text-slate-500">Matched on {c.key_in_name}</span>}</td>
      <td className={`${td} whitespace-nowrap`}>{dateText(c.uploaded_at)}</td>
      <td className={`${td} text-end`}>
        <button type="button" className="btn-secondary text-xs" disabled={opening} onClick={open} aria-label={`Open ${c.file_name}`}>
          {opening ? <Loader2 size={13} className="animate-spin" /> : <FileText size={13} />} Open</button>
      </td>
    </tr>
  )
}

/* ─────────────────────────────────────────────────────────────── report */

function Report() {
  const plans = usePlans()
  const cur = useCurrency()
  const [planId, setPlanId, plan] = usePlanChoice(plans.data)
  const [month, setMonth] = useState('')
  const [y, m] = ym(month)
  const q = useQuery({
    queryKey: ['benefit-report', planId, y, m], enabled: !!planId,
    queryFn: () => api.get('/api/benefits/report', { params: { plan_id: Number(planId), ...(y ? { year: y, month: m } : {}) } }).then((r) => r.data),
  })
  if (!plans.data?.length) return <NoPlans plans={plans} />
  const c = cur(plan?.entity_id)
  const d = q.data
  const fmt = (v) => money(Number(v) || 0, c)
  return (
    <div className="space-y-4" data-testid="benefit-report">
      <div className="flex flex-wrap items-end gap-3">
        <PlanSelect id="bq-plan" plans={plans.data} value={planId} onChange={setPlanId} />
        <div>
          <label className="label" htmlFor="bq-month">Month <span className="font-normal text-slate-400">(blank = the whole period)</span></label>
          <input id="bq-month" type="month" className="input" value={month} onChange={(e) => setMonth(e.target.value)} />
        </div>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the report" />
      ) : d && (
        <>
          <p className="text-xs text-slate-500">{periodText(d.from, d.to)}</p>
          <dl className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid="benefit-report-totals">
            {[['Company pays', fmt(d.employer)], ['Employees pay', fmt(d.employee)], ['Changes waiting', d.pending_changes], ['E-cards missing', d.cards_missing]].map(([l, v]) => (
              <div key={l} className="card p-3">
                <dt className="text-xs text-slate-500">{l}</dt>
                <dd className="text-lg font-semibold text-slate-900 tabular-nums" dir="ltr">{v}</dd>
              </div>
            ))}
          </dl>
          <div className="card overflow-x-auto">
            {!d.departments?.length ? <EmptyState icon={BarChart3} title="Nobody Covered" text="No one was covered by this plan in this period. Pick another month or plan." /> : (
              <table className="w-full text-sm min-w-[560px]" data-testid="benefit-report-table">
                <thead className="table-head"><tr>
                  <th className={th}>Department</th>
                  {['Members', 'Company', 'Employees'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {d.departments.map((x) => (
                    <tr key={x.department}>
                      <td className={td}>{x.department}</td>
                      <td className={num}>{x.members}</td>
                      <td className={num}>{fmt(x.employer)}</td>
                      <td className={num}>{fmt(x.employee)}</td>
                    </tr>
                  ))}
                  <tr className="font-semibold">
                    <td className={td}>Total</td>
                    <td className={num}>{d.departments.reduce((t, x) => t + (Number(x.members) || 0), 0)}</td>
                    <td className={num}>{fmt(d.employer)}</td>
                    <td className={num}>{fmt(d.employee)}</td>
                  </tr>
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  )
}
