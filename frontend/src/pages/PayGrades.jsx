import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Layers, Plus, Pencil, Save, Loader2, X, Eye, EyeOff } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { fmtPay, useJobRefresh, focusFirst } from '../components/jobCommon'
import EmptyState from '../components/EmptyState'
import { checkForm, confirmDiscard } from '../services/validate'

// The currencies the server takes (services/job_changes.py CURRENCIES)
const CURRENCIES = ['AED', 'BHD', 'EUR', 'GBP', 'INR', 'KWD', 'OMR', 'QAR', 'SAR', 'USD']

/* Phase 15 D: pay grades (bands). A monthly minimum, mid-point and maximum in a currency, for one company
 * or all. Compa-ratio = pay / mid-point; pay outside the band is a warning on job changes and revisions. */

const FIELDS = [['name', 'Name'], ['min_pay', 'Minimum (a month)'], ['mid_pay', 'Mid-point'], ['max_pay', 'Maximum']]
const gid = (f, id) => `pg-${id || 'new'}-${f}`

function GradeForm({ grade, entities, onDone }) {
  const refresh = useJobRefresh()
  const start = () => ({
    name: grade?.name || '', min_pay: grade?.min_pay ?? '', mid_pay: grade?.mid_pay ?? '', max_pay: grade?.max_pay ?? '',
    entity_id: grade?.entity_id ? String(grade.entity_id) : '', currency: grade?.currency || '',
    level: grade?.level ?? '',
  })
  const [v, setV] = useState(start)
  const [first] = useState(start)
  const dirty = Object.keys(first).some((k) => String(first[k]) !== String(v[k]))
  const close = () => { if (confirmDiscard(dirty)) onDone() }
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const id = grade?.id
  const save = useMutation({
    mutationFn: () => {
      const ent = entities.find((e) => String(e.id) === v.entity_id)
      const body = {
        name: v.name.trim(), min_pay: Number(v.min_pay), mid_pay: Number(v.mid_pay), max_pay: Number(v.max_pay),
        entity_id: v.entity_id ? Number(v.entity_id) : null, currency: (v.currency || ent?.currency || 'INR').toUpperCase(),
        level: String(v.level).trim() === '' ? null : Number(v.level),
      }
      return (id ? api.put(`/api/pay-grades/${id}`, body) : api.post('/api/pay-grades', body)).then((r) => r.data)
    },
    onSuccess: (g) => { toast.success(`${g.name} saved`); refresh(); onDone() },
    onError: (e) => {
      const shown = ['name', 'min_pay', 'mid_pay', 'max_pay', 'entity_id', 'currency', 'level']
      const x = splitErrors(e, shown, 'Could not save the grade')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirst(x.fields, (f) => gid(f, id))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const amt = { required: true, requiredText: 'A monthly amount', minNum: 0, maxNum: 100_000_000 }
    const local = checkForm(v, { name: { max: 60 }, min_pay: amt, mid_pay: amt, max_pay: amt })
    if (!v.name.trim()) local.name = 'A name, e.g. G3 or Operator II'
    if (v.currency.trim() && !CURRENCIES.includes(v.currency.trim().toUpperCase())) local.currency = `One of ${CURRENCIES.join(', ')}`
    if (!local.min_pay && !local.mid_pay && !local.max_pay && !(Number(v.min_pay) <= Number(v.mid_pay) && Number(v.mid_pay) <= Number(v.max_pay))) local.mid_pay = 'Minimum ≤ mid-point ≤ maximum'
    if (!local.mid_pay && Number(v.mid_pay) <= 0) local.mid_pay = 'The mid-point (more than 0)'
    const lv = String(v.level).trim()
    if (lv !== '' && !(/^\d{1,2}$/.test(lv))) local.level = 'A whole number from 0 to 99, or blank'
    if (Object.keys(local).length) { setErrs(local); focusFirst(local, (f) => gid(f, id)); return }
    save.mutate()
  }
  const set = (f) => (e) => { setV((x) => ({ ...x, [f]: e.target.value })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }
  const busy = save.isPending
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" data-testid={`pg-form-${id || 'new'}`}>
      <div className="flex items-center gap-2">
        <h2 className="font-semibold text-slate-900 me-auto min-w-0 [overflow-wrap:anywhere]">{id ? `Edit ${grade.name}` : 'New Pay Grade'}</h2>
        <button type="button" onClick={close} className="p-2 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center" aria-label="Close the form">
          <X size={18} />
        </button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={gid('entity_id', id)} className="label">Company</label>
          <select id={gid('entity_id', id)} className="input min-h-11 sm:min-h-0" value={v.entity_id} onChange={set('entity_id')} disabled={busy} {...errProps(gid('entity_id', id), errs.entity_id)}>
            <option value="">All companies</option>
            {entities.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.currency})</option>)}
          </select>
          <FieldError id={`${gid('entity_id', id)}-error`} text={errs.entity_id} />
        </div>
        <div>
          <label htmlFor={gid('currency', id)} className="label">Currency</label>
          <input id={gid('currency', id)} className="input min-h-11 sm:min-h-0 uppercase" maxLength={3} dir="ltr" value={v.currency} onChange={set('currency')} disabled={busy}
            placeholder={entities.find((e) => String(e.id) === v.entity_id)?.currency || 'INR'} {...errProps(gid('currency', id), errs.currency)} />
          <FieldError id={`${gid('currency', id)}-error`} text={errs.currency} />
        </div>
        <div>
          <label htmlFor={gid('level', id)} className="label">Grade Level</label>
          <input id={gid('level', id)} className="input min-h-11 sm:min-h-0" type="number" inputMode="numeric" min={0} max={99} step={1} dir="ltr"
            value={v.level} onChange={set('level')} disabled={busy} placeholder="e.g. 7" data-testid="p14-onb-pg-level"
            {...errProps(gid('level', id), errs.level)} aria-describedby={errs.level ? `${gid('level', id)}-error` : `${gid('level', id)}-help`} />
          {errs.level ? <FieldError id={`${gid('level', id)}-error`} text={errs.level} />
            : <p id={`${gid('level', id)}-help`} className="text-xs text-slate-500 mt-1">Higher = more senior. Used for rules like &quot;AVP and above&quot; (journey steps, disclosures). Blank: no level.</p>}
        </div>
        {FIELDS.map(([f, label]) => (
          <div key={f}>
            <label htmlFor={gid(f, id)} className="label label-req">{label}</label>
            <input id={gid(f, id)} className="input min-h-11 sm:min-h-0" value={v[f]} onChange={set(f)} disabled={busy} data-testid={`pg-${f}`}
              {...(f === 'name' ? { maxLength: 60 } : { type: 'number', inputMode: 'decimal', min: 0, step: '0.01', dir: 'ltr' })} {...errProps(gid(f, id), errs[f])} />
            <FieldError id={`${gid(f, id)}-error`} text={errs[f]} />
          </div>
        ))}
      </div>
      <FormError text={formErr} testid="pg-form-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}>Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="pg-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function Band({ g }) {
  // where the mid-point sits between the minimum and the maximum
  const span = Math.max(1, g.max_pay - g.min_pay)
  const mid = Math.max(0, Math.min(100, ((g.mid_pay - g.min_pay) / span) * 100))
  return (
    <div className="relative h-2 rounded-full bg-gradient-to-r from-sky-100 via-emerald-200 to-sky-100" aria-hidden="true">
      <span className="absolute top-1/2 -translate-y-1/2 h-3.5 w-1 rounded bg-emerald-700" style={{ insetInlineStart: `calc(${mid}% - 2px)` }} />
    </div>
  )
}

export default function PayGrades() {
  const refresh = useJobRefresh()
  const [editing, setEditing] = useState(null)        // 'new' | grade id
  const [showOff, setShowOff] = useState(false)
  const q = useQuery({
    queryKey: ['pay-grades', showOff],
    queryFn: () => api.get('/api/pay-grades', { params: { include_inactive: showOff } }).then((r) => r.data),
  })
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const toggle = useMutation({
    mutationFn: (g) => api.put(`/api/pay-grades/${g.id}`, { is_active: !g.is_active }).then((r) => r.data),
    onSuccess: (g) => { toast.success(g.is_active ? `${g.name} in use again` : `${g.name} no longer offered`); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change it').toast),
  })
  const ents = entities.data || []
  const entName = (id) => ents.find((e) => e.id === id)?.name
  return (
    <div className="space-y-4 max-w-4xl" data-testid="paygrades-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex items-center gap-2"><Layers size={22} className="text-brand-600" aria-hidden="true" /> Pay Grades</h1>
          <p className="text-sm text-slate-500 mt-0.5">Bands of monthly pay. Daily rates count as 26 days, hourly as 208 hours. Outside the band is a warning, never a block.</p>
        </div>
        {editing !== 'new' && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setEditing('new')} data-testid="pg-new">
            <Plus size={16} aria-hidden="true" /> New Grade
          </button>
        )}
      </div>
      {editing === 'new' && <GradeForm entities={ents} onDone={() => setEditing(null)} />}
      <label className="inline-flex items-center gap-2 text-sm text-slate-600 min-h-11 sm:min-h-0">
        <input type="checkbox" checked={showOff} onChange={(e) => setShowOff(e.target.checked)} /> Show Grades No Longer Offered
      </label>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the pay grades" testId="pg-load-error" />
      ) : !q.data.length ? (
        <div className="card">
          <EmptyState icon={Layers} title="No pay grades yet" text="Add one for each band, e.g. Operator I to III, Supervisor." testid="pg-empty"
            action={editing !== 'new' && <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setEditing('new')}><Plus size={16} aria-hidden="true" /> New Grade</button>} />
        </div>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2" data-testid="pg-list">
          {q.data.map((g) => (editing === g.id ? (
            <li key={g.id} className="sm:col-span-2"><GradeForm grade={g} entities={ents} onDone={() => setEditing(null)} /></li>
          ) : (
            <li key={g.id} className={`card p-4 space-y-2 ${g.is_active ? '' : 'is-off'}`} data-testid={`pg-row-${g.id}`}>
              <div className="flex flex-wrap items-start gap-2">
                <div className="min-w-0 me-auto">
                  <p className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{g.name}</p>
                  <p className="text-xs text-slate-500">{entName(g.entity_id) || 'All companies'} · {g.currency} · {g.people ?? 0} {g.people === 1 ? 'person' : 'people'}{g.level != null && <> · <span data-testid={`p14-onb-pg-level-${g.id}`}>Level {g.level}</span></>}</p>
                </div>
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(g.id)} aria-label={`Edit ${g.name}`} data-testid={`pg-edit-${g.id}`}>
                  <Pencil size={14} aria-hidden="true" /> Edit
                </button>
              </div>
              <Band g={g} />
              <div className="grid grid-cols-3 gap-2 text-xs [&>span]:min-w-0 [&>span]:[overflow-wrap:anywhere]">
                <span><span className="block text-slate-500">Min</span><span className="font-medium text-slate-800">{fmtPay(g.min_pay, g.currency)}</span></span>
                <span className="text-center"><span className="block text-slate-500">Mid</span><span className="font-medium text-slate-800">{fmtPay(g.mid_pay, g.currency)}</span></span>
                <span className="text-end"><span className="block text-slate-500">Max</span><span className="font-medium text-slate-800">{fmtPay(g.max_pay, g.currency)}</span></span>
              </div>
              <button type="button" className="text-xs text-slate-600 hover:text-slate-900 inline-flex items-center gap-1.5 min-h-11 sm:min-h-0"
                onClick={() => toggle.mutate(g)} disabled={toggle.isPending}>
                {g.is_active ? <EyeOff size={13} aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />} {g.is_active ? 'Stop Offering It' : 'Offer It Again'}
              </button>
            </li>
          )))}
        </ul>
      )}
    </div>
  )
}
