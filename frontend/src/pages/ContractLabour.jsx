import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { HardHat, Building2, ClipboardList, Users, Scale, Bell, Plus, Pencil, Download, Upload, Loader2, X, RefreshCw, IdCard, FileBadge, Search, Wallet, BookOpen } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { errorText } from '../services/errors'
import { checkForm, focusFirstError, invalidProps, confirmDiscard, todayISO, isoDaysFromToday } from '../services/validate'
import { splitErrors, FormError } from '../components/expenseCommon'
import ContractWages from '../components/ContractWages'
import ContractRegisters from '../components/ContractRegisters'

/* Roadmap 36 A-B: contract labour (OSH Code / CLRA) for HR: licences, sites, work orders, the register, alerts.
   36 G: search and filters kept in the URL, a work order's rule over its cap. */

const pill = 'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium'
const LICENCE = {
  ok: ['Valid', 'bg-emerald-50 text-emerald-700'], ending: ['Ending soon', 'bg-amber-50 text-amber-700'],
  lapsed: ['Lapsed', 'bg-rose-50 text-rose-700'], missing: ['No licence', 'bg-slate-100 text-slate-600'],
}
const ORDER = { running: ['Running', 'bg-emerald-50 text-emerald-700'], ended: ['Ended', 'bg-slate-100 text-slate-600'],
  not_started: ['Not started', 'bg-sky-50 text-sky-700'], closed: ['Closed', 'bg-slate-100 text-slate-500'] }
const ALERT = { licence_ending: 'Licence ending', licence_lapsed: 'Licence lapsed', over_licence: 'Over the licence',
  over_order: 'Over the work order', after_order: 'After the work order', threshold: '50 threshold', no_order: 'No work order',
  order_ending: 'Work Order Ending', wage_check_due: 'Wage Check Due' }
const EVENTS = ['over_licence', 'over_order', 'after_order']
const CAP = { warn: ['Warn', 'bg-slate-100 text-slate-600', 'More workers than the cap are allowed and raise an alert'],
  refuse: ['Refuse', 'bg-violet-50 text-violet-700', 'No new worker can be added once the order is full'] }
const digits = (v) => (/^\d+$/.test(v || '') ? v : '')
const ifMatch = (version) => (version ? { headers: { 'If-Match': `"${version}"` } } : undefined)
const isoPlusDays = (iso, days) => {
  const d = new Date(`${iso}T00:00:00`)
  if (Number.isNaN(d.getTime())) return undefined
  d.setDate(d.getDate() + days)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const usable = (o) => o.state !== 'closed' && o.state !== 'ended'
const PAGE = 500

// 36 G: the filters live in the URL (?q=&agency=&order=), so a reload keeps them
function useUrlFilters() {
  const [params, setParams] = useSearchParams()
  const set = (changes) => setParams((p) => {
    const n = new URLSearchParams(p)
    for (const [k, v] of Object.entries(changes)) { if (v) n.set(k, String(v)); else n.delete(k) }
    return n
  }, { replace: true })
  return { q: params.get('q') || '', agency: digits(params.get('agency')), order: digits(params.get('order')), set }
}

function SearchBox({ value, onChange, label, placeholder, testid }) {
  const [text, setText] = useState(value)
  const latest = useRef(onChange)
  latest.current = onChange
  useEffect(() => { setText((t) => (t.trim() === value ? t : value)) }, [value])
  useEffect(() => {
    if (text.trim() === value) return undefined
    const t = setTimeout(() => latest.current(text.trim()), 300)
    return () => clearTimeout(t)
  }, [text]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="relative w-full sm:w-72">
      <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" aria-hidden="true" />
      <input type="search" className="input pl-9" aria-label={label} placeholder={placeholder} maxLength={100} value={text}
        onChange={(e) => setText(e.target.value)} data-testid={testid} />
    </div>
  )
}

const NoMatches = ({ what, onClear }) => (
  <EmptyState icon={Search} compact title="No Matches" text={`No ${what} match these filters.`}
    action={<button type="button" className="btn-secondary" onClick={onClear} data-testid="cl-clear-filters">Clear Filters</button>} />
)
const selectCls = 'input w-full sm:w-auto sm:max-w-[16rem]'

async function saveFile(path, fallbackName, params) {
  const r = await api.get(path, { params, responseType: 'blob' })
  const href = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = href
  a.download = (r.headers?.['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(href), 30_000)
}

function Modal({ title, onClose, children, testid, dirty = false }) {
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()} onKeyDown={(e) => e.key === 'Escape' && close()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-lg p-6 space-y-3 max-h-[90dvh] overflow-y-auto" data-testid={testid}>
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]">{title}</h2>
          <button type="button" onClick={close} aria-label="Close" className="p-1 rounded-md text-slate-400 hover:bg-slate-100"><X size={18} /></button>
        </div>
        {children}
      </div>
    </div>
  )
}

const Field = ({ id, label, children, req, error }) => (
  <div><label className={`label${req ? ' label-req' : ''}`} htmlFor={id}>{label}</label>{children}
    {error && <p id={`${id}-error`} className="field-error" role="alert">{error}</p>}</div>
)
// One form's values, errors and dirty flag
function useFormState(init) {
  const [start] = useState(init)
  const [f, setF] = useState(start)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const set = (k) => (e) => { const v = e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const fail = (fields, fallback) => (e) => { const r = splitErrors(e, fields, fallback); setErrors(r.fields); setError(r.text); focusFirstError() }
  const check = (rules, extra = {}) => {
    const errs = { ...checkForm(f, rules), ...extra }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return false }
    return true
  }
  return { f, setF, set, errors, error, fail, check, dirty: JSON.stringify(f) !== JSON.stringify(start) }
}
const LICENCE_RULES = {
  licence_no: { max: 60 }, licence_max_workers: { integer: true, minNum: 1, maxNum: 100000 }, licence_state: { max: 40 },
  licence_work: { max: 200 }, pf_code: { max: 30 }, esic_code: { max: 20 }, deposit_note: { max: 200 },
}

function LicenceModal({ agency, onClose }) {
  const qc = useQueryClient()
  const { f, set, errors, error, fail, check, dirty } = useFormState({
    licence_no: agency.licence_no || '', licence_from: agency.licence_from || '', licence_expiry: agency.licence_expiry || '',
    licence_max_workers: agency.licence_max_workers ?? '', licence_state: agency.licence_state || '', licence_work: agency.licence_work || '',
    pf_code: agency.pf_code || '', esic_code: agency.esic_code || '', deposit_note: agency.deposit_note || '',
  })
  const save = useMutation({
    mutationFn: () => api.put(`/api/agencies/${agency.id}`, Object.fromEntries(Object.entries(f).map(([k, v]) =>
      [k, v === '' ? null : k === 'licence_max_workers' ? Number(v) : v]))),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['contract-labour'] }); toast.success('Licence saved'); onClose() },
    onError: fail(Object.keys(f), 'Could not save the licence'),
  })
  const inp = (id, k) => ({ id, className: 'input', value: f[k], onChange: set(k), ...invalidProps(id, errors[k]) })
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <Modal title={`${agency.name}: Licence`} onClose={onClose} dirty={dirty} testid="cl-licence-modal">
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); if (check({ ...LICENCE_RULES, licence_expiry: { minDate: f.licence_from || undefined, minDateText: 'Valid to is before Valid from' } })) save.mutate() }}>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field id="cl-lic-no" label="Licence no." error={errors.licence_no}><input {...inp('cl-lic-no', 'licence_no')} maxLength={60} /></Field>
          <Field id="cl-lic-max" label="Most workers allowed" error={errors.licence_max_workers}><input {...inp('cl-lic-max', 'licence_max_workers')} type="number" inputMode="numeric" min="1" max="100000" step="1" /></Field>
          <Field id="cl-lic-from" label="Valid from" error={errors.licence_from}><input {...inp('cl-lic-from', 'licence_from')} type="date" /></Field>
          <Field id="cl-lic-to" label="Valid to" error={errors.licence_expiry}><input {...inp('cl-lic-to', 'licence_expiry')} type="date" min={f.licence_from || undefined} /></Field>
          <Field id="cl-lic-state" label="State" error={errors.licence_state}><input {...inp('cl-lic-state', 'licence_state')} maxLength={40} /></Field>
          <Field id="cl-lic-work" label="Nature of work" error={errors.licence_work}><input {...inp('cl-lic-work', 'licence_work')} maxLength={200} /></Field>
          <Field id="cl-pf" label="Contractor's PF code" error={errors.pf_code}><input {...inp('cl-pf', 'pf_code')} maxLength={30} /></Field>
          <Field id="cl-esic" label="Contractor's ESIC code" error={errors.esic_code}><input {...inp('cl-esic', 'esic_code')} maxLength={20} /></Field>
        </div>
        <Field id="cl-deposit" label="Security deposit" error={errors.deposit_note}><input {...inp('cl-deposit', 'deposit_note')} maxLength={200} placeholder="e.g. ₹50,000 paid on 2 Apr 2026, receipt 118" /></Field>
        <FormError text={error} testid="cl-licence-error" />
        <div className="flex flex-wrap justify-end gap-2 pt-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="cl-licence-save">{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

function SiteRow({ s }) {
  const qc = useQueryClient()
  const [reg, setReg] = useState(s.pe_registration_no || '')
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/contract-labour/sites/${s.id}`, body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['contract-labour'] }); toast.success(`${s.name} saved`) },
    onError: (e) => toast.error(errorText(e, `Could not save ${s.name}`)),
  })
  return (
    <tr data-testid={`cl-site-${s.id}`}>
      <td className="px-3 py-2 font-medium text-slate-900 max-w-[14rem]"><div className="truncate" title={s.name}>{s.name}</div><div className="text-xs text-slate-400">{s.state || 'State not set'}</div></td>
      <td className="px-3 py-2"><input aria-label={`Registration no. at ${s.name}`} className="input py-1" maxLength={60} value={reg} onChange={(e) => setReg(e.target.value)}
        onBlur={() => reg !== (s.pe_registration_no || '') && save.mutate({ pe_registration_no: reg })} /></td>
      <td className="px-3 py-2"><select aria-label={`Rules at ${s.name}`} className="input py-1" value={s.labour_rules} onChange={(e) => save.mutate({ labour_rules: e.target.value })}>
        <option value="osh">OSH Code (state rules)</option><option value="clra">CLRA 1971 forms</option></select></td>
      <td className="px-3 py-2 tabular-nums">{s.peak_12m}{s.peak_day && <span className="text-xs text-slate-400"> on {s.peak_day}</span>}
        {s.registration_needed && !s.pe_registration_no && <span className={`${pill} ml-2 bg-rose-50 text-rose-700`}>Registration needed</span>}</td>
    </tr>
  )
}

function Overview({ data }) {
  const [editing, setEditing] = useState(null)
  const f = useUrlFilters()
  const s = f.q.toLowerCase()
  const has = (...vals) => !s || vals.some((v) => String(v || '').toLowerCase().includes(s))
  const agencies = data.agencies.filter((a) => has(a.name, a.licence_no, a.licence_state))
  const sites = data.sites.filter((x) => has(x.name, x.state, x.pe_registration_no))
  const clear = () => f.set({ q: '' })
  return (
    <div className="space-y-5">
      <SearchBox value={f.q} onChange={(v) => f.set({ q: v })} label="Search Contractors and Sites" placeholder="Contractor, licence no., site or state" testid="cl-search-overview" />
      <div className="card overflow-x-auto">
        <div className="px-4 pt-4"><h2 className="text-sm font-semibold text-slate-800">Contractors</h2>
          <p className="text-xs text-slate-500">A licence is needed once a contractor has {data.threshold} or more workers on any day of the last 12 months.</p></div>
        <table className="w-full min-w-full text-sm sm:min-w-[760px] mt-2">
          <thead className="table-head"><tr>{['Contractor', 'Licence', 'Valid to', 'Workers', 'Today', 'Most in 12 Months', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {agencies.map((a) => {
              const [label, cls] = LICENCE[a.licence]
              return (
                <tr key={a.id} data-testid={`cl-agency-${a.id}`}>
                  <td className="px-3 py-2 font-medium text-slate-900 max-w-[14rem] truncate" title={a.name}>{a.name}</td>
                  <td className="px-3 py-2"><span className={`${pill} ${cls}`}>{label}</span>{a.licence_no && <div className="text-xs text-slate-500 mt-0.5 max-w-[12rem] truncate" title={a.licence_no}>{a.licence_no}</div>}</td>
                  <td className="px-3 py-2">{a.licence_expiry || '—'}{a.days_left != null && a.days_left >= 0 && a.days_left <= 60 && <div className="text-xs text-amber-700">{a.days_left} days left</div>}</td>
                  <td className="px-3 py-2 tabular-nums">{a.workers}{a.licence_max_workers ? <span className="text-slate-400"> / {a.licence_max_workers}</span> : ''}</td>
                  <td className="px-3 py-2 tabular-nums">{a.present_today}</td>
                  <td className="px-3 py-2 tabular-nums">{a.peak_12m}{a.licence_needed && !a.licence_no && <span className={`${pill} ml-2 bg-rose-50 text-rose-700`}>Licence needed</span>}</td>
                  <td className="px-3 py-2 text-right"><button className="btn-secondary text-xs" onClick={() => setEditing(a)} data-testid={`cl-licence-${a.id}`}><Pencil size={13} /> Licence</button></td>
                </tr>
              )
            })}
            {data.agencies.length === 0 && <tr><td colSpan={7}><EmptyState icon={Building2} compact title="No Contractors Yet" text="No contractors yet. Add them on the Agencies page." /></td></tr>}
            {data.agencies.length > 0 && agencies.length === 0 && <tr><td colSpan={7}><NoMatches what="contractors" onClear={clear} /></td></tr>}
          </tbody>
        </table>
      </div>
      <div className="card overflow-x-auto">
        <div className="px-4 pt-4"><h2 className="text-sm font-semibold text-slate-800">Sites (Principal Employer)</h2>
          <p className="text-xs text-slate-500">The registration is needed once a site has {data.threshold} or more contract workers on any day. Forms differ by state: confirm the format with your labour law advisor.</p></div>
        <table className="w-full min-w-full text-sm sm:min-w-[640px] mt-2">
          <thead className="table-head"><tr>{['Site', 'Registration No.', 'Rules', 'Most in 12 Months'].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">{sites.map((x) => <SiteRow key={x.id} s={x} />)}
            {data.sites.length === 0 && <tr><td colSpan={4}><EmptyState icon={Building2} compact title="No Sites Yet" text="Add your sites (locations) in Organisation; they show here." /></td></tr>}
            {data.sites.length > 0 && sites.length === 0 && <tr><td colSpan={4}><NoMatches what="sites" onClear={clear} /></td></tr>}</tbody>
        </table>
      </div>
      {editing && <LicenceModal agency={editing} onClose={() => setEditing(null)} />}
    </div>
  )
}

function OrderModal({ order, agencies, sites, onClose }) {
  const qc = useQueryClient()
  const { f, setF, set, errors, error, fail, check, dirty } = useFormState({
    agency_id: order?.agency_id ? String(order.agency_id) : '', location_id: order?.location_id ? String(order.location_id) : '',
    number: order?.number || '', nature_of_work: order?.nature_of_work || '', starts_on: order?.starts_on || '',
    ends_on: order?.ends_on || '', max_workers: order?.max_workers ?? '', over_cap: order?.over_cap || 'warn', core: !!order?.core,
    core_reason: order?.core_reason || '', is_active: order?.is_active ?? true,
  })
  // a closed order changes only once Active is ticked again
  const locked = !!order && !order.is_active && !f.is_active
  const startMin = order?.starts_on && order.starts_on === f.starts_on ? undefined : isoDaysFromToday(-20 * 366)
  const startMax = order?.starts_on && order.starts_on === f.starts_on ? undefined : isoDaysFromToday(2 * 366)
  const endMax = f.starts_on ? isoPlusDays(f.starts_on, 10 * 366) : undefined
  const rules = locked ? {} : {
    agency_id: { required: true, requiredText: 'Pick the contractor' }, location_id: { required: true, requiredText: 'Pick the site' },
    number: { required: true, label: 'Work order no.', max: 40, plain: true }, nature_of_work: { required: true, label: 'Nature of work', min: 3, max: 200, plain: true },
    starts_on: { required: true, label: 'Starts on', minDate: startMin, minDateText: 'Starts on: at most 20 years back', maxDate: startMax, maxDateText: 'Starts on: at most 2 years ahead' },
    ends_on: { minDate: f.starts_on || undefined, minDateText: 'Ends on is before Starts on', maxDate: endMax, maxDateText: 'Ends on: at most 10 years after Starts on' },
    max_workers: { integer: true, minNum: 1, maxNum: 100000 },
    ...(f.core ? { core_reason: { required: true, label: 'The listed case', min: 10, max: 2000, plain: true } } : {}),
  }
  const save = useMutation({
    mutationFn: () => {
      const body = locked ? { is_active: false } : { ...f, agency_id: Number(f.agency_id), location_id: Number(f.location_id), ends_on: f.ends_on || null,
        max_workers: f.max_workers === '' ? null : Number(f.max_workers), core_reason: f.core ? f.core_reason : null }
      if (!order) delete body.is_active
      return order ? api.put(`/api/contract-labour/work-orders/${order.id}`, body, ifMatch(order.version))
        : api.post('/api/contract-labour/work-orders', body)
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['contract-labour'] }); toast.success('Work order saved'); onClose() },
    onError: (e) => { if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['contract-labour'] }); fail(Object.keys(f), 'Could not save the work order')(e) },
  })
  const withCurrent = (list, id, name) => (id && !list.some((x) => String(x.id) === String(id)) ? [{ id, name: `${name} (Inactive)` }, ...list] : list)
  const inp = (id, k) => ({ id, className: 'input', value: f[k], onChange: set(k), disabled: locked, ...invalidProps(id, errors[k]) })
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <Modal title={order ? `Work Order ${order.number}` : 'New Work Order'} onClose={onClose} dirty={dirty} testid="cl-order-modal">
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); if (check(rules)) save.mutate() }}>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field id="cl-o-agency" label="Contractor" req error={errors.agency_id}><select {...inp('cl-o-agency', 'agency_id')} disabled={!!order}>
            <option value="">Pick…</option>{withCurrent(agencies, order?.agency_id, order?.agency).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></Field>
          <Field id="cl-o-site" label="Site" req error={errors.location_id}><select {...inp('cl-o-site', 'location_id')}>
            <option value="">Pick…</option>{withCurrent(sites, order?.location_id, order?.location).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field id="cl-o-number" label="Work Order No." req error={errors.number}><input {...inp('cl-o-number', 'number')} maxLength={40} /></Field>
          <Field id="cl-o-max" label="Most Workers" error={errors.max_workers}><input {...inp('cl-o-max', 'max_workers')} type="number" inputMode="numeric" min="1" max="100000" step="1" /></Field>
          <Field id="cl-o-from" label="Starts On" req error={errors.starts_on}><input {...inp('cl-o-from', 'starts_on')} type="date" min={startMin} max={startMax} /></Field>
          <Field id="cl-o-to" label="Ends On" error={errors.ends_on}><input {...inp('cl-o-to', 'ends_on')} type="date" min={f.starts_on || undefined} max={endMax} /></Field>
        </div>
        <Field id="cl-o-cap" label="Over the Cap" error={errors.over_cap}><select {...inp('cl-o-cap', 'over_cap')} aria-describedby={errors.over_cap ? 'cl-o-cap-error cl-o-cap-hint' : 'cl-o-cap-hint'}>
          <option value="warn">Warn (Allow and Alert)</option><option value="refuse">Refuse New Workers</option></select>
          <p id="cl-o-cap-hint" className="text-xs text-slate-500 mt-1">{f.over_cap === 'refuse'
            ? 'Once the order has its most workers, no one new can be added to it. Attendance is never refused.'
            : 'More workers than the cap can be added; the order shows over the cap and an alert is raised.'}{f.max_workers === '' ? ' It applies when Most workers is set.' : ''}</p></Field>
        <Field id="cl-o-work" label="Nature of Work" req error={errors.nature_of_work}><input {...inp('cl-o-work', 'nature_of_work')} maxLength={200} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.core} disabled={locked} onChange={(e) => setF({ ...f, core: e.target.checked })} data-testid="cl-o-core" /> A core activity of the establishment</label>
        {f.core && <Field id="cl-o-reason" label="Which listed case allows it" req error={errors.core_reason}><textarea {...inp('cl-o-reason', 'core_reason')} rows={2} maxLength={2000} /></Field>}
        {order && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} data-testid="cl-o-active" /> Active</label>}
        {locked && <p className="text-sm text-slate-600" data-testid="cl-order-locked">This work order is closed. Tick Active to reopen it before changing it.</p>}
        <FormError text={error} testid="cl-order-error" />
        <div className="flex flex-wrap justify-end gap-2 pt-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="cl-order-save">{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

function Orders({ overview }) {
  const [editing, setEditing] = useState(null)
  const f = useUrlFilters()
  const [, setParams] = useSearchParams()
  const params = { ...(f.q && { q: f.q }), ...(f.agency && { agency_id: f.agency }) }
  const filtered = Object.keys(params).length > 0
  const q = useQuery({ queryKey: ['contract-labour', 'orders', params], placeholderData: keepPreviousData,
    queryFn: () => api.get('/api/contract-labour/work-orders', { params }).then((r) => r.data.rows) })
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={f.q} onChange={(v) => f.set({ q: v })} label="Search Work Orders" placeholder="No., contractor, site or work" testid="cl-search-orders" />
        <select aria-label="Filter by Contractor" className={selectCls} value={f.agency} onChange={(e) => f.set({ agency: e.target.value })} data-testid="cl-filter-agency">
          <option value="">All Contractors</option>{overview.agencies.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
        <button className="btn-primary sm:ml-auto" onClick={() => setEditing({})} data-testid="cl-new-order"><Plus size={16} /> New Work Order</button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the work orders" /> : (
      <div className="card overflow-x-auto">
        <table className="w-full min-w-full text-sm sm:min-w-[900px]">
          <thead className="table-head"><tr>{['No.', 'Contractor', 'Site', 'Nature of Work', 'Period', 'Workers', 'Today', 'Over the Cap', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {q.data.map((o) => {
              const [label, cls] = ORDER[o.state]
              const [capLabel, capCls, capTitle] = CAP[o.over_cap] || CAP.warn
              const full = o.max_workers && o.assigned >= o.max_workers
              return (
                <tr key={o.id} data-testid={`cl-order-${o.id}`}>
                  <td className="px-3 py-2 font-medium text-slate-900">{o.number}{o.core && <span className={`${pill} ml-2 bg-violet-50 text-violet-700`}>Core</span>}</td>
                  <td className="px-3 py-2 max-w-[12rem] truncate" title={o.agency}>{o.agency}</td><td className="px-3 py-2 max-w-[12rem] truncate" title={o.location}>{o.location}</td>
                  <td className="px-3 py-2 max-w-[14rem] truncate" title={o.nature_of_work}>{o.nature_of_work}</td>
                  <td className="px-3 py-2 text-xs">{o.starts_on} → {o.ends_on || 'open'}<div><span className={`${pill} ${cls}`}>{label}</span></div></td>
                  <td className="px-3 py-2 tabular-nums"><button type="button" className="hover:underline text-brand-700" aria-label={`Workers on ${o.number}`}
                    onClick={() => setParams({ tab: 'workers', agency: String(o.agency_id), order: String(o.id) })}>{o.assigned}</button>{o.max_workers ? <span className="text-slate-400"> / {o.max_workers}</span> : ''}</td>
                  <td className={`px-3 py-2 tabular-nums ${o.max_workers && o.present_today > o.max_workers ? 'text-rose-700 font-semibold' : ''}`}>{o.present_today}</td>
                  <td className="px-3 py-2 whitespace-nowrap" data-testid={`cl-order-cap-${o.id}`}>{o.max_workers
                    ? <><span className={`${pill} ${capCls}`} title={capTitle}>{capLabel}</span>
                      {full && <span className={`${pill} ml-1 ${o.assigned > o.max_workers ? 'bg-rose-50 text-rose-700' : 'bg-amber-50 text-amber-700'}`}>{o.assigned > o.max_workers ? 'Over' : 'Full'}</span>}</>
                    : <span className="text-xs text-slate-400">No cap</span>}</td>
                  <td className="px-3 py-2 text-right"><button className="p-1.5 rounded-md text-slate-400 hover:text-brand-600 hover:bg-slate-100" aria-label={`Edit ${o.number}`} onClick={() => setEditing(o)}><Pencil size={15} /></button></td>
                </tr>
              )
            })}
            {q.data.length === 0 && <tr><td colSpan={9}>{filtered ? <NoMatches what="work orders" onClear={() => f.set({ q: '', agency: '' })} />
              : <EmptyState icon={ClipboardList} compact title="No Work Orders Yet" text="Add a work order for each contractor and site with New Work Order." />}</td></tr>}
          </tbody>
        </table>
      </div>)}
      {editing && <OrderModal order={editing.id ? editing : null} agencies={overview.agencies} sites={overview.sites} onClose={() => setEditing(null)} />}
    </div>
  )
}

function WorkerModal({ w, orders, onClose }) {
  const qc = useQueryClient()
  const { f, set, errors, error, fail, check, dirty } = useFormState({
    work_order_id: w.work_order_id ? String(w.work_order_id) : '', relative_name: w.relative_name || '', relation: w.relation || '',
    aadhaar_last4: w.aadhaar_last4 || '', permanent_address: w.permanent_address || '', joined_site_on: w.joined_site_on || '',
    nature_of_work: w.nature_of_work || '', left_site_on: w.left_site_on || '',
  })
  const rules = {
    relative_name: { max: 120, plain: true }, nature_of_work: { max: 200, plain: true }, permanent_address: { max: 1000, plain: true },
    joined_site_on: { maxDate: todayISO(), maxDateText: 'Joined the site on is in the future', minDate: isoDaysFromToday(-60 * 366), minDateText: 'Joined the site on: within the last 60 years' },
    left_site_on: { minDate: f.joined_site_on || undefined, minDateText: 'Left the site on is before the day they joined', maxDate: todayISO(), maxDateText: 'Left the site on is in the future: set it on or after the day they leave' },
  }
  const save = useMutation({
    mutationFn: () => api.put(`/api/contract-labour/workers/${w.employee_id}`, { ...Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v === '' ? null : v])),
      aadhaar_last4: f.aadhaar_last4.trim() || null, work_order_id: f.work_order_id ? Number(f.work_order_id) : null }, ifMatch(w.version)),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['contract-labour'] }); toast.success(`${w.name} saved`); onClose() },
    onError: (e) => { if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['contract-labour'] }); fail(Object.keys(f), `Could not save ${w.name}`)(e) },
  })
  const submit = (e) => {
    e.preventDefault()
    const a = f.aadhaar_last4.trim()
    if (check(rules, a && !/^\d{4}$/.test(a) ? { aadhaar_last4: 'Keep only the last 4 digits of the Aadhaar number (4 digits)' } : {})) save.mutate()
  }
  // closed and ended orders are not offered, except the one the worker is on
  const mine = orders.filter((o) => o.agency_id === w.agency_id && (usable(o) || o.id === w.work_order_id))
  const full = (o) => o.over_cap === 'refuse' && o.max_workers && o.assigned >= o.max_workers && o.id !== w.work_order_id
  const inp = (id, k) => ({ id, className: 'input', value: f[k], onChange: set(k), ...invalidProps(id, errors[k]) })
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <Modal title={`${w.name}: Register`} onClose={onClose} dirty={dirty} testid="cl-worker-modal">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <Field id="cl-w-order" label="Work order" error={errors.work_order_id}><select {...inp('cl-w-order', 'work_order_id')}>
          <option value="">None</option>{mine.map((o) => <option key={o.id} value={o.id}>{o.number} · {o.location} · {o.nature_of_work}{full(o) ? ' (Full)' : ''}</option>)}</select></Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field id="cl-w-rel" label="Father's / spouse's name" error={errors.relative_name}><input {...inp('cl-w-rel', 'relative_name')} maxLength={120} /></Field>
          <Field id="cl-w-relation" label="Relation" error={errors.relation}><select {...inp('cl-w-relation', 'relation')}>
            <option value="">—</option><option value="father">Father</option><option value="spouse">Spouse</option><option value="mother">Mother</option><option value="guardian">Guardian</option></select></Field>
          <Field id="cl-w-aadhaar" label="Aadhaar: last 4 digits" error={errors.aadhaar_last4}><input {...inp('cl-w-aadhaar', 'aadhaar_last4')} inputMode="numeric" maxLength={4} /></Field>
          <Field id="cl-w-joined" label="Joined the site on" error={errors.joined_site_on}><input {...inp('cl-w-joined', 'joined_site_on')} type="date" min={isoDaysFromToday(-60 * 366)} max={todayISO()} /></Field>
          <Field id="cl-w-work" label="Nature of work" error={errors.nature_of_work}><input {...inp('cl-w-work', 'nature_of_work')} maxLength={200} /></Field>
          <Field id="cl-w-left" label="Left the site on" error={errors.left_site_on}><input {...inp('cl-w-left', 'left_site_on')} type="date" min={f.joined_site_on || undefined} max={todayISO()} /></Field>
        </div>
        <Field id="cl-w-address" label="Permanent address" error={errors.permanent_address}><textarea {...inp('cl-w-address', 'permanent_address')} rows={2} maxLength={1000} /></Field>
        <p className="text-xs text-slate-500">Only the last 4 digits of the Aadhaar number are kept. UAN and ESIC numbers come from the person's statutory details.</p>
        <FormError text={error} testid="cl-worker-error" />
        <div className="flex flex-wrap justify-end gap-2 pt-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="cl-worker-save">{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

function Workers({ overview }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)
  const [left, setLeft] = useState(false)
  const [lang, setLang] = useState('en')
  const file = useRef(null)
  const f = useUrlFilters()
  const filters = { ...(f.q && { q: f.q }), ...(f.agency && { agency_id: f.agency }), ...(f.order && { work_order_id: f.order }) }
  const filtered = Object.keys(filters).length > 0
  const [page, setPage] = useState(0)
  const pageKey = JSON.stringify([left, filters])
  useEffect(() => { setPage(0) }, [pageKey])
  const q = useQuery({ queryKey: ['contract-labour', 'workers', left, filters, page], placeholderData: keepPreviousData,
    queryFn: () => api.get('/api/contract-labour/workers', { params: { include_left: left, ...filters, limit: PAGE, offset: page * PAGE } }).then((r) => r.data) })
  const orders = useQuery({ queryKey: ['contract-labour', 'orders'], queryFn: () => api.get('/api/contract-labour/work-orders').then((r) => r.data.rows) })
  const orderChoices = (orders.data || []).filter((o) => !f.agency || String(o.agency_id) === f.agency)
  const pickAgency = (v) => f.set({ agency: v, order: !v || (orders.data || []).some((o) => String(o.id) === f.order && String(o.agency_id) === v) ? f.order : '' })
  const clear = () => f.set({ q: '', agency: '', order: '' })
  const upload = useMutation({
    mutationFn: (f) => { const fd = new FormData(); fd.append('file', f); return api.post('/api/contract-labour/workers/import', fd).then((r) => r.data) },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['contract-labour'] })
      if (r.errors.length) toast.error(`${r.updated} saved; ${r.errors.length} row(s) skipped: ${r.errors.slice(0, 3).map((e) => `row ${e.row}: ${e.error}`).join('; ')}`, { duration: 9000 })
      else toast.success(`${r.updated} worker(s) saved`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not read the sheet')),
  })
  const pdf = (w, kind) => saveFile(`/api/contract-labour/workers/${w.employee_id}/${kind}.pdf`, `${kind}-${w.employee_code || w.employee_id}.pdf`, { lang })
    .catch((e) => toast.error(errorText(e, 'Could not make the PDF')))
  const rows = q.data?.rows || []
  const total = q.data?.total ?? rows.length
  const pages = Math.max(1, Math.ceil(total / PAGE))
  const incomplete = rows.filter((w) => w.missing.length).length
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={f.q} onChange={(v) => f.set({ q: v })} label="Search Workers" placeholder="Name, code, Aadhaar last 4 or UAN" testid="cl-search-workers" />
        <select aria-label="Filter by Contractor" className={selectCls} value={f.agency} onChange={(e) => pickAgency(e.target.value)} data-testid="cl-filter-agency">
          <option value="">All Contractors</option>{overview.agencies.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
        <select aria-label="Filter by Work Order" className={selectCls} value={f.order} onChange={(e) => f.set({ order: e.target.value })} data-testid="cl-filter-order">
          <option value="">All Work Orders</option>{orderChoices.map((o) => <option key={o.id} value={o.id}>{o.number}{f.agency ? '' : ` · ${o.agency}`}</option>)}</select>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm text-slate-600 flex-1 min-w-[14rem]" data-testid="cl-worker-count">{total} contract worker(s){filtered ? ' match' : ''}{incomplete ? `, ${incomplete} with missing register fields` : ''}. Add people (with their contractor) on the Employees page.</p>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={left} onChange={(e) => setLeft(e.target.checked)} /> Show those who left</label>
        <select aria-label="Language of the card" className="input py-1 w-auto" value={lang} onChange={(e) => setLang(e.target.value)}><option value="en">English</option><option value="hi">हिन्दी</option></select>
        <button className="btn-secondary" onClick={() => saveFile('/api/contract-labour/workers/template.xlsx', 'contract_workers_template.xlsx').catch((e) => toast.error(errorText(e, 'Could not download the template')))}><Download size={15} /> Template</button>
        <button className="btn-secondary" onClick={() => file.current?.click()} disabled={upload.isPending}>{upload.isPending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />} Import Sheet</button>
        <input ref={file} type="file" accept=".xlsx" className="hidden" data-testid="cl-import-file" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) upload.mutate(f) }} />
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the register" /> : (
      <div className="card overflow-x-auto">
        <table className="w-full min-w-full text-sm sm:min-w-[880px]">
          <thead className="table-head"><tr>{['Worker', 'Contractor', 'Work Order', 'Nature of Work', 'Joined', 'Register', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((w) => (
              <tr key={w.employee_id} className={w.is_active ? '' : 'is-off'} data-testid={`cl-worker-${w.employee_id}`}>
                <td className="px-3 py-2 font-medium text-slate-900 max-w-[14rem]"><div className="truncate" title={w.name}>{w.name}</div><div className="text-xs text-slate-400 font-mono">{w.employee_code}</div></td>
                <td className="px-3 py-2 max-w-[12rem] truncate" title={w.agency}>{w.agency}</td><td className="px-3 py-2">{w.work_order || '—'}</td>
                <td className="px-3 py-2 max-w-[14rem] truncate" title={w.nature_of_work || ''}>{w.nature_of_work || '—'}</td>
                <td className="px-3 py-2 text-xs">{w.joined_site_on || '—'}{w.left_site_on && <div>left {w.left_site_on}</div>}</td>
                <td className="px-3 py-2">{w.missing.length ? <span className={`${pill} bg-amber-50 text-amber-700`} title={`Missing: ${w.missing.join(', ')}`}>{w.missing.length} missing</span> : <span className={`${pill} bg-emerald-50 text-emerald-700`}>Complete</span>}</td>
                <td className="px-3 py-2"><div className="flex justify-end gap-1">
                  <button className="p-1.5 rounded-md text-slate-400 hover:text-brand-600 hover:bg-slate-100" aria-label={`Employment card for ${w.name}`} title="Employment card" onClick={() => pdf(w, 'card')}><IdCard size={15} /></button>
                  {w.left_site_on && <button className="p-1.5 rounded-md text-slate-400 hover:text-brand-600 hover:bg-slate-100" aria-label={`Service certificate for ${w.name}`} title="Service certificate" onClick={() => pdf(w, 'certificate')}><FileBadge size={15} /></button>}
                  <button className="p-1.5 rounded-md text-slate-400 hover:text-brand-600 hover:bg-slate-100" aria-label={`Edit ${w.name}`} onClick={() => setEditing(w)} data-testid={`cl-edit-${w.employee_id}`}><Pencil size={15} /></button>
                </div></td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={7}>{filtered ? <NoMatches what="contract workers" onClear={clear} />
              : <EmptyState icon={Users} compact title="No Contract Workers" text="Add people with their contractor on the Employees page; they show here." />}</td></tr>}
          </tbody>
        </table>
      </div>)}
      {total > PAGE && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-600" data-testid="cl-worker-pages">
          <span>Showing {page * PAGE + 1}–{Math.min(total, (page + 1) * PAGE)} of {total}. Search or filter to narrow the list.</span>
          <span className="flex gap-2">
            <button type="button" className="btn-secondary" disabled={page === 0 || q.isFetching} onClick={() => setPage((p) => p - 1)}>Previous</button>
            <button type="button" className="btn-secondary" disabled={page + 1 >= pages || q.isFetching} onClick={() => setPage((p) => p + 1)} data-testid="cl-worker-next">Next</button>
          </span>
        </div>
      )}
      {editing && <WorkerModal w={editing} orders={orders.data || []} onClose={() => setEditing(null)} />}
    </div>
  )
}

function Parity() {
  const q = useQuery({ queryKey: ['contract-labour', 'parity'], queryFn: () => api.get('/api/contract-labour/parity').then((r) => r.data.rows) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the parity check" />
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-600">Contract workers doing the same job as regular staff at the same site should get the same hours and conditions. These are paid less per day than the lowest-paid regular person in that job, or worked an hour or more longer a day over the last 30 days. Nothing is changed: check them with the contractor.</p>
      <div className="card overflow-x-auto">
        <table className="w-full min-w-full text-sm sm:min-w-[760px]">
          <thead className="table-head"><tr>{['Worker', 'Contractor', 'Job', 'Day Rate', 'Regular: Lowest', 'Hours a Day', 'Regular: Average'].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {q.data.map((r) => (
              <tr key={r.employee_id} data-testid={`cl-parity-${r.employee_id}`}>
                <td className="px-3 py-2 font-medium text-slate-900">{r.name}</td><td className="px-3 py-2">{r.agency}</td><td className="px-3 py-2">{r.designation}</td>
                <td className={`px-3 py-2 tabular-nums ${r.pay_gap ? 'text-rose-700 font-semibold' : ''}`}>{r.day_rate ?? '—'}</td>
                <td className="px-3 py-2 tabular-nums">{r.regular_lowest_day_rate ?? '—'}</td>
                <td className={`px-3 py-2 tabular-nums ${r.hours_gap ? 'text-rose-700 font-semibold' : ''}`}>{r.avg_minutes ? (r.avg_minutes / 60).toFixed(1) : '—'}</td>
                <td className="px-3 py-2 tabular-nums">{r.regular_avg_minutes ? (r.regular_avg_minutes / 60).toFixed(1) : '—'}</td>
              </tr>
            ))}
            {q.data.length === 0 && <tr><td colSpan={7}><EmptyState icon={Scale} compact title="No Gaps Found" text="Contract workers are paid and work hours like the regular staff in the same job." /></td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function Alerts() {
  const qc = useQueryClient()
  const [all, setAll] = useState(false)
  const q = useQuery({ queryKey: ['contract-labour', 'alerts', all], queryFn: () => api.get('/api/contract-labour/alerts', { params: { all } }).then((r) => r.data.rows) })
  const check = useMutation({
    mutationFn: () => api.post('/api/contract-labour/alerts/check').then((r) => r.data),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['contract-labour'] }); toast.success(`${r.open} open, ${r.resolved} cleared`) },
    onError: (e) => toast.error(errorText(e, 'Could not check')),
  })
  const seen = useMutation({
    mutationFn: (id) => api.post(`/api/contract-labour/alerts/${id}/seen`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['contract-labour'] }),
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the alerts" />
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm text-slate-600 flex-1 min-w-[14rem]">Checked every morning. Licence, work order ending and threshold alerts clear by themselves once fixed; a day over a cap or after a work order stays until you mark it seen.</p>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Show cleared</label>
        <button className="btn-secondary" onClick={() => check.mutate()} disabled={check.isPending} data-testid="cl-check-now">{check.isPending ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />} Check Now</button>
      </div>
      <div className="card divide-y divide-slate-100">
        {q.data.map((a) => (
          <div key={a.id} className={`flex flex-wrap sm:flex-nowrap items-start gap-3 px-4 py-3 ${a.resolved_at ? 'opacity-60' : ''}`} data-testid={`cl-alert-${a.id}`}>
            <span className={`${pill} ${EVENTS.includes(a.kind) || a.kind === 'licence_lapsed' ? 'bg-rose-50 text-rose-700' : 'bg-amber-50 text-amber-700'}`}>{ALERT[a.kind] || a.kind}</span>
            <p className="text-sm text-slate-700 flex-1 min-w-0 [overflow-wrap:anywhere]">{a.message}</p>
            {!a.resolved_at && EVENTS.includes(a.kind) && <button className="btn-secondary text-xs" onClick={() => seen.mutate(a.id)}>Seen</button>}
          </div>
        ))}
        {q.data.length === 0 && <EmptyState icon={Bell} compact title="No Alerts" text="Nothing to look at. Alerts show here after the morning check." />}
      </div>
    </div>
  )
}

export default function ContractLabour() {
  const [params, setParams] = useSearchParams()
  const ov = useQuery({ queryKey: ['contract-labour', 'overview'], queryFn: () => api.get('/api/contract-labour/overview').then((r) => r.data) })
  const tabs = [['overview', 'Contractors & Sites', Building2], ['orders', 'Work Orders', ClipboardList], ['workers', 'Workers', Users],
    ['wages', 'Wages', Wallet], ['registers', 'Registers', BookOpen], ['parity', 'Parity', Scale], ['alerts', `Alerts${ov.data?.open_alerts ? ` (${ov.data.open_alerts})` : ''}`, Bell]]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'overview'
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><HardHat size={22} className="text-brand-600" /> Contract Labour</h1>
        <p className="text-sm text-slate-500 mt-0.5">Contractors' licences, work orders and the register of contract workers, as the principal employer keeps them under the OSH Code (or the CLRA rules a state still uses). Confirm each form with your labour law advisor.</p>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden" role="tablist">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => setParams({ tab: key })} data-testid={`cl-tab-${key}`}
            className={`flex items-center gap-1.5 px-3 py-2 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>
      {ov.isLoading ? <LoadingSpinner /> : ov.isError ? <LoadError error={ov.error} onRetry={ov.refetch} fallback="Could not load contract labour" /> : (
        tab === 'overview' ? <Overview data={ov.data} /> : tab === 'orders' ? <Orders overview={ov.data} /> : tab === 'workers' ? <Workers overview={ov.data} />
          : tab === 'wages' ? <ContractWages overview={ov.data} /> : tab === 'registers' ? <ContractRegisters overview={ov.data} /> : tab === 'parity' ? <Parity /> : <Alerts />
      )}
    </div>
  )
}
