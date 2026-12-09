import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  ArrowLeft, Boxes, Package, Pencil, Printer, Loader2, UserPlus, Undo2, Wrench, CheckCircle2, Archive, SearchX, Search as SearchIcon,
  HandCoins, History,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { useAuth } from '../context/AuthContext'
import { FieldError, errProps, fmtDay, fmtWhen, todayIso, personText } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { checkForm, confirmDiscard } from '../services/validate'
import {
  useAssetMeta, useAssetRefresh, useAssetPeople, useSites, siteName, AssetStatusBadge, assetMoney, downloadLabels, conditionLabel,
  CONDITION_KEYS, historyLabel, useAcknowledge, LostForm, heldText,
} from '../components/assetCommon'
import { AssetForm, Holder } from './Assets'

/* Phase 14 C: one asset, /assets/:id.
 *   Managers (HR, the category's owners): the details and book value, edit, hand over, take back, repair,
 *   retire, lost / found, the exit charge (HR), the history, print its QR label.
 *   The holder: a simple view with "I have received it" and "Report it lost".
 * What each person may do comes from the server (`can`); it checks every rule again. */

/* ─────────────────────────────────────────────────────────────── a generic action form */

/* fields: [{ key (the server's field), id, label, type: select|textarea|date|number|text, options: [[v, l]], hint }]
 * validate(values) -> { key: message }; body(values) -> the request body */
function ActForm({ asset, path, method = 'post', title, intro, fields, initial, validate, body, submitLabel, icon: Icon, saveTestid,
  successText, danger, onDone, onCancel, testid }) {
  const refresh = useAssetRefresh()
  const [v, setV] = useState(initial)
  const [start] = useState(() => JSON.stringify(initial))
  const cancel = () => { if (confirmDiscard(JSON.stringify(v) !== start)) onCancel() }
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => { document.getElementById(fields[0]?.id)?.focus() }, [])   // eslint-disable-line react-hooks/exhaustive-deps
  const focusErr = (errs) => { const f = fields.find((x) => errs[x.key]); if (f) document.getElementById(f.id)?.focus() }
  const act = useMutation({
    mutationFn: (b) => api[method](`/api/assets/${asset.id}/${path}`, b).then((r) => r.data),
    onSuccess: () => { toast.success(successText); refresh(); onDone() },
    onError: (e) => {
      const r = splitErrors(e, fields.map((f) => f.key), 'That did not work')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      setTimeout(() => focusErr(r.fields), 0)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const lengths = Object.fromEntries(fields.filter((f) => f.type === 'textarea' || !f.type || f.type === 'text').map((f) => [f.key, { max: 300 }]))
    const errs = { ...checkForm(v, lengths), ...(validate ? validate(v) : {}) }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusErr(errs); return }
    act.mutate(body(v))
  }
  const busy = act.isPending
  return (
    <form className={`rounded-lg border p-3 space-y-3 ${danger ? 'border-red-200 bg-red-50/40' : 'border-slate-200'}`} onSubmit={submit} noValidate
      data-testid={testid} aria-label={title}>
      <div className="min-w-0">
        <h3 className="text-sm font-semibold text-slate-900 [overflow-wrap:anywhere]">{title}</h3>
        {intro && <p className="text-xs text-slate-500 mt-0.5">{intro}</p>}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {fields.map((f) => {
          const common = {
            id: f.id, value: v[f.key] ?? '', disabled: busy, 'data-testid': f.id,
            onChange: (e) => { const val = e.target.value; setV((o) => ({ ...o, [f.key]: val })); setErrors((er) => ({ ...er, [f.key]: undefined })) },
            ...errProps(f.id, errors[f.key]),
          }
          return (
            <div key={f.key} className={f.type === 'textarea' ? 'sm:col-span-2' : ''}>
              <label htmlFor={f.id} className={f.req ? 'label label-req' : 'label'}>{f.label}</label>
              {f.type === 'select' ? (
                <select className="input min-h-11 sm:min-h-0" {...common}>
                  {f.options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              ) : f.type === 'textarea' ? (
                <textarea rows={2} className="input" maxLength={300} placeholder={f.placeholder} {...common} />
              ) : (
                <input className="input min-h-11 sm:min-h-0" type={f.type || 'text'} placeholder={f.placeholder}
                  {...(f.type === 'number' ? { inputMode: 'decimal', min: 0, step: 'any', dir: 'ltr' } : {})} {...(f.input || {})} {...common} />
              )}
              <FieldError id={`${f.id}-error`} text={errors[f.key]} />
              {!errors[f.key] && f.hint && <p className="text-xs text-slate-400 mt-1">{typeof f.hint === 'function' ? f.hint(v) : f.hint}</p>}
            </div>
          )
        })}
      </div>
      <FormError text={error} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={cancel} disabled={busy}>Cancel</button>
        <button type="submit" className={`btn-primary min-h-11 sm:min-h-0 justify-center ${danger ? 'bg-red-600 hover:bg-red-700' : ''}`} disabled={busy} data-testid={saveTestid}>
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : Icon ? <Icon size={15} aria-hidden="true" /> : null} {submitLabel}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── hand over */

function AssignForm({ asset, isHR, onDone, onCancel }) {
  const refresh = useAssetRefresh()
  const people = useAssetPeople(isHR)
  const [find, setFind] = useState('')
  const [person, setPerson] = useState('')
  const [back, setBack] = useState('')
  const [note, setNote] = useState('')
  const cancel = () => { if (confirmDiscard(!!(person || back || note.trim()))) onCancel() }
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const list = people.data || []
  const noList = !people.isLoading && !list.length
  const firstRef = useRef(null)
  useEffect(() => { firstRef.current?.focus() }, [people.isLoading])
  const needle = find.trim().toLowerCase()
  const shown = useMemo(() => list.filter((p) => String(p.id) === person
    || !needle || `${p.name} ${p.employee_code || ''} ${p.department || ''}`.toLowerCase().includes(needle)).slice(0, 300), [list, needle, person])
  const ids = { employee_id: 'aa-person', expected_return: 'aa-return', note: 'aa-note' }
  const focusErr = (errs) => { const k = Object.keys(ids).find((x) => errs[x]); if (k) document.getElementById(ids[k])?.focus() }
  const assign = useMutation({
    mutationFn: (b) => api.post(`/api/assets/${asset.id}/assign`, b).then((r) => r.data),
    onSuccess: (a) => { toast.success(`Handed over to ${a?.holder?.name || 'them'}. They are asked to confirm.`); refresh(); onDone() },
    onError: (e) => {
      const r = splitErrors(e, Object.keys(ids), 'Could not hand it over')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      setTimeout(() => focusErr(r.fields), 0)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ note }, { note: { max: 300 } })
    const pid = Number(person)
    if (!person || !Number.isInteger(pid) || pid < 1) errs.employee_id = noList ? 'Enter their employee ID (a number)' : 'Choose who gets it'
    if (back && back < todayIso()) errs.expected_return = 'Not in the past'
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusErr(errs); return }
    assign.mutate({ employee_id: pid, expected_return: back || null, note: note.trim() || null })
  }
  const busy = assign.isPending
  return (
    <form className="rounded-lg border border-slate-200 p-3 space-y-3" onSubmit={submit} noValidate data-testid="aa-form" aria-label="Hand It Over">
      <div>
        <h3 className="text-sm font-semibold text-slate-900">Hand It Over</h3>
        <p className="text-xs text-slate-500 mt-0.5">They get a message and confirm on their phone that they received it.</p>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="sm:col-span-2 space-y-2">
          {people.isLoading ? <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Loading people…</p>
            : people.isError ? <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the people" />
              : noList ? (
                <div>
                  <label htmlFor="aa-person" className="label label-req">Their employee ID</label>
                  <input id="aa-person" ref={firstRef} className="input min-h-11 sm:min-h-0" inputMode="numeric" dir="ltr" value={person} disabled={busy}
                    onChange={(e) => { setPerson(e.target.value.replace(/\D/g, '')); setErrors((er) => ({ ...er, employee_id: undefined })) }}
                    {...errProps('aa-person', errors.employee_id)} />
                  <FieldError id="aa-person-error" text={errors.employee_id} />
                  {!errors.employee_id && <p className="text-xs text-slate-400 mt-1">Ask HR for the number if you don't know it.</p>}
                </div>
              ) : (
                <>
                  <div>
                    <label htmlFor="aa-person-search" className="label">Find the person</label>
                    <div className="relative">
                      <SearchIcon size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" aria-hidden="true" />
                      <input id="aa-person-search" type="search" className="input ps-9 min-h-11 sm:min-h-0" value={find} onChange={(e) => setFind(e.target.value)}
                        placeholder="Name, code or department" disabled={busy} />
                    </div>
                  </div>
                  <div>
                    <label htmlFor="aa-person" className="label label-req">Give it to</label>
                    <select id="aa-person" ref={firstRef} className="input min-h-11 sm:min-h-0" value={person} disabled={busy}
                      onChange={(e) => { setPerson(e.target.value); setErrors((er) => ({ ...er, employee_id: undefined })) }}
                      {...errProps('aa-person', errors.employee_id)}>
                      <option value="">{shown.length ? 'Choose…' : 'No one matches'}</option>
                      {shown.map((p) => <option key={p.id} value={String(p.id)}>{personText(p)}{p.department ? ` · ${p.department}` : ''}</option>)}
                    </select>
                    <FieldError id="aa-person-error" text={errors.employee_id} />
                    {!isHR && !errors.employee_id && <p className="text-xs text-slate-400 mt-1">Your team. For anyone else, ask HR.</p>}
                  </div>
                </>
              )}
        </div>
        <div>
          <label htmlFor="aa-return" className="label">Give back by <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="aa-return" type="date" className="input min-h-11 sm:min-h-0" min={todayIso()} value={back} disabled={busy} data-testid="aa-return"
            onChange={(e) => { setBack(e.target.value); setErrors((er) => ({ ...er, expected_return: undefined })) }} {...errProps('aa-return', errors.expected_return)} />
          <FieldError id="aa-return-error" text={errors.expected_return} />
        </div>
        <div>
          <label htmlFor="aa-note" className="label">Note <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="aa-note" className="input min-h-11 sm:min-h-0" maxLength={300} value={note} disabled={busy} data-testid="aa-note"
            placeholder="e.g. With charger and bag" onChange={(e) => setNote(e.target.value)} {...errProps('aa-note', errors.note)} />
          <FieldError id="aa-note-error" text={errors.note} />
        </div>
      </div>
      <FormError text={error} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={cancel} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy || people.isLoading} data-testid="aa-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <UserPlus size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Hand It Over'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── exit charge (HR) */

function ChargeForm({ asset, onDone, onCancel }) {
  const refresh = useAssetRefresh()
  const bv = Number(asset.book_value) || 0
  const [mode, setMode] = useState(asset.exit_charge == null ? 'book' : Number(asset.exit_charge) === 0 ? 'waive' : 'amount')
  const [amount, setAmount] = useState(asset.exit_charge != null && Number(asset.exit_charge) > 0 ? String(asset.exit_charge) : '')
  const [note, setNote] = useState(asset.exit_charge_note || '')
  const [start] = useState(() => JSON.stringify([mode, amount, note]))
  const cancel = () => { if (confirmDiscard(JSON.stringify([mode, amount, note]) !== start)) onCancel() }
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const firstRef = useRef(null)
  useEffect(() => { firstRef.current?.focus() }, [])
  const save = useMutation({
    mutationFn: (b) => api.put(`/api/assets/${asset.id}/exit-charge`, b).then((r) => r.data),
    onSuccess: () => { toast.success('Exit charge saved. It goes into their full & final.'); refresh(); onDone() },
    onError: (e) => {
      const r = splitErrors(e, ['amount', 'note'], 'Could not save the exit charge')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      if (r.fields.amount) document.getElementById('ac-amount')?.focus()
      else if (r.fields.note) document.getElementById('ac-note')?.focus()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    let value = null
    if (mode === 'waive') value = 0
    else if (mode === 'amount') {
      const raw = String(amount).replace(/,/g, '')
      value = Number(raw)
      const m = checkForm({ amount: raw }, { amount: { required: true, requiredText: 'An amount, e.g. 15000', minNum: 0, maxNum: 100_000_000 } }).amount
      if (m) errs.amount = m
    }
    const nm = checkForm({ note }, { note: { max: 200 } }).note
    if (nm) errs.note = nm
    if (value !== null && !errs.amount && value < bv - 0.004 && !note.trim()) errs.note = 'Say why it is less than the book value'
    setErrors(errs)
    setError('')
    if (errs.amount) { document.getElementById('ac-amount')?.focus(); return }
    if (errs.note) { document.getElementById('ac-note')?.focus(); return }
    save.mutate({ amount: value, note: note.trim() || null })
  }
  const busy = save.isPending
  const radio = (k, label) => (
    <label className="flex items-center gap-2.5 min-h-11 cursor-pointer">
      <input type="radio" name="ac-mode" value={k} checked={mode === k} disabled={busy} className="h-5 w-5 accent-brand-600"
        ref={k === 'book' ? firstRef : undefined} data-testid={`ac-mode-${k}`}
        onChange={() => { setMode(k); setErrors({}) }} />
      <span className="text-sm text-slate-800">{label}</span>
    </label>
  )
  return (
    <form className="rounded-lg border border-slate-200 p-3 space-y-3" onSubmit={submit} noValidate data-testid="ac-form" aria-label="Exit Charge">
      <div>
        <h3 className="text-sm font-semibold text-slate-900">Exit Charge</h3>
        <p className="text-xs text-slate-500 mt-0.5">If it is not returned, this is taken from {asset.holder?.name || 'their'}{asset.holder ? "'s" : ''} full & final.</p>
      </div>
      <fieldset>
        <legend className="sr-only">How much to charge</legend>
        {radio('book', <>The book value, <b dir="ltr">{assetMoney(asset.book_value, asset.currency)}</b></>)}
        {radio('amount', 'Another amount')}
        {radio('waive', 'Nothing (waive it)')}
      </fieldset>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {mode === 'amount' && (
          <div>
            <label htmlFor="ac-amount" className="label label-req">Amount ({asset.currency || 'INR'})</label>
            <input id="ac-amount" type="number" inputMode="decimal" min={0} step="any" dir="ltr" className="input min-h-11 sm:min-h-0" value={amount} disabled={busy}
              data-testid="ac-amount" onChange={(e) => { setAmount(e.target.value); setErrors((er) => ({ ...er, amount: undefined })) }} {...errProps('ac-amount', errors.amount)} />
            <FieldError id="ac-amount-error" text={errors.amount} />
          </div>
        )}
        <div className={mode === 'amount' ? '' : 'sm:col-span-2'}>
          <label htmlFor="ac-note" className="label">Why <span className="font-normal text-slate-400">(needed when less than the book value)</span></label>
          <input id="ac-note" className="input min-h-11 sm:min-h-0" maxLength={200} value={note} disabled={busy} data-testid="ac-note"
            onChange={(e) => { setNote(e.target.value); setErrors((er) => ({ ...er, note: undefined })) }} {...errProps('ac-note', errors.note)} />
          <FieldError id="ac-note-error" text={errors.note} />
        </div>
      </div>
      <FormError text={error} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={cancel} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="ac-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <HandCoins size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save the Charge'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── history */

function Timeline({ rows, meta }) {
  const list = [...(rows || [])].sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')) || (b.id - a.id))
  if (!list.length) return <EmptyState icon={History} title="No History Yet" compact />
  return (
    <ol className="space-y-3" data-testid="asset-history-list">
      {list.map((m) => (
        <li key={m.id} className="relative ps-5" data-testid={`asset-history-${m.id}`}>
          <span className="absolute start-0 top-1.5 h-2.5 w-2.5 rounded-full bg-brand-500" aria-hidden="true" />
          <p className="text-sm font-medium text-slate-900">
            {historyLabel(m.kind)}{m.person && ['assigned', 'acknowledged', 'returned', 'lost', 'charge'].includes(m.kind) ? `: ${m.person.name}` : ''}
          </p>
          <p className="text-xs text-slate-500">
            {fmtWhen(m.created_at)}{m.by?.name ? ` · by ${m.by.name}` : ''}
            {m.condition ? ` · ${conditionLabel(meta, m.condition)}` : ''}{m.vendor ? ` · ${m.vendor}` : ''}
            {m.cost != null && m.cost !== '' ? ` · cost ${m.cost}` : ''}
          </p>
          {m.note && <p className="text-sm text-slate-700 break-words whitespace-pre-line">“{m.note}”</p>}
        </li>
      ))}
    </ol>
  )
}

/* ─────────────────────────────────────────────────────────────── details */

function Details({ a, meta, sites, isHR, full }) {
  const life = Number(a.category?.life_years) || 0
  const rows = [
    ['Kind', a.category?.name],
    ['Serial number', a.serial, 'ltr'],
    ['Site', a.location_id ? siteName(sites, a.location_id) : null],
    ['Condition', a.condition ? conditionLabel(meta, a.condition) : null],
    ['With', a.holder ? <Holder h={a.holder} isHR={isHR} /> : null],
    ['Since', a.assigned_at ? fmtDay(a.assigned_at) : null],
    ['Receipt confirmed', a.holder ? (a.acknowledged_at ? fmtDay(a.acknowledged_at) : 'Not yet') : null],
    ['Give back by', a.expected_return ? fmtDay(a.expected_return) : null],
    ['Bought on', a.purchase_date ? fmtDay(a.purchase_date) : null],
    ['Cost', full && a.cost != null ? assetMoney(a.cost, a.currency) : null, 'ltr'],
    ['Warranty ends', a.warranty_end ? fmtDay(a.warranty_end) : null],
    ['AMC ends', a.amc_end ? fmtDay(a.amc_end) : null],
    ['Supplier', full ? a.supplier : null],
    ['Invoice number', full ? a.invoice_no : null, 'ltr'],
    ['Exit charge', full && a.exit_charge != null ? `${Number(a.exit_charge) === 0 ? 'Waived' : assetMoney(a.exit_charge, a.currency)}${a.exit_charge_note ? `: ${a.exit_charge_note}` : ''}` : null],
  ].filter(([, v]) => v)
  return (
    <div className="space-y-3">
      {full && (
        <div className="rounded-lg bg-slate-50 px-3 py-2">
          <p className="text-xs text-slate-500">Book value today</p>
          <p className="text-xl font-semibold text-slate-900 tabular-nums" dir="ltr" data-testid="asset-book-value">{assetMoney(a.book_value, a.currency)}</p>
          <p className="text-xs text-slate-500">{life > 0 ? `Falls to 0 in equal steps over ${life} years from the purchase date.` : 'This kind has no book value.'}</p>
        </div>
      )}
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 text-sm">
        {rows.map(([k, v, dir]) => (
          <div key={k} className="min-w-0">
            <dt className="text-xs text-slate-500">{k}</dt>
            <dd className="text-slate-900 break-words" dir={dir}>{v}</dd>
          </div>
        ))}
      </dl>
      {full && a.notes && <p className="text-sm text-slate-700 rounded-lg bg-slate-50 px-3 py-2 break-words whitespace-pre-line">{a.notes}</p>}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

const ACTIONS = [
  ['assign', 'Hand Over', UserPlus, 'asset-assign'],
  ['return', 'Take Back', Undo2, 'asset-return'],
  ['repair', 'Send to Repair', Wrench, 'asset-repair'],
  ['repair_back', 'Back from Repair', CheckCircle2, 'asset-repair-back'],
  ['found', 'Found', SearchIcon, 'asset-found'],
  ['exit_charge', 'Exit Charge', HandCoins, 'asset-charge'],
  ['retire', 'Retire', Archive, 'asset-retire'],
  ['lost', 'Report Lost', SearchX, 'asset-lost'],
]

export default function AssetDetail() {
  const { id } = useParams()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const meta = useAssetMeta()
  const sites = useSites(isHR || meta.manager)
  const ack = useAcknowledge()
  const [panel, setPanel] = useState(null)
  const [printing, setPrinting] = useState(false)
  const q = useQuery({ queryKey: ['asset', String(id)], queryFn: () => api.get(`/api/assets/${id}`).then((r) => r.data) })
  const a = q.data
  const can = a?.can || {}
  const manager = !!can.edit
  const back = meta.manager ? (
    <Link to="/asset-register" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Assets
    </Link>
  ) : (
    <Link to="/my-assets" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> My Assets
    </Link>
  )
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError || !a) {
    return <div className="space-y-4">{back}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load this asset" testId="asset-load-error" /></div>
  }
  const close = () => setPanel(null)
  const toggle = (k) => setPanel((p) => (p === k ? null : k))
  const print = async () => {
    setPrinting(true)
    const err = await downloadLabels([a.id])
    setPrinting(false)
    if (err) toast.error(err)
    else toast.success('Label downloaded. Print it on A4.')
  }
  const conditions = CONDITION_KEYS.map((k) => [k, conditionLabel(meta, k)])
  const actions = ACTIONS.filter(([k]) => can[k] && (manager || k === 'lost'))
  const isMine = a.holder?.id === user?.id

  return (
    <div className="space-y-4" data-testid="asset-page">
      {back}
      <div className="card p-4 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="page-title min-w-0 [overflow-wrap:anywhere]">
            <span className="font-mono" dir="ltr">{a.tag}</span> <span className="text-slate-700 font-medium">{a.name}</span>
          </h1>
          <AssetStatusBadge status={a.status} label={a.status_label} meta={meta} testid="asset-status" />
        </div>
        <p className="text-sm text-slate-600">{a.category?.name}{a.holder ? <> · with <Holder h={a.holder} isHR={isHR} /></> : ''}</p>
        {manager && (
          <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2 pt-1">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={print} disabled={printing} data-testid="asset-label">
              {printing ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Printer size={15} aria-hidden="true" />} Print Label
            </button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" aria-expanded={panel === 'edit'} onClick={() => toggle('edit')} data-testid="asset-edit">
              <Pencil size={15} aria-hidden="true" /> Edit Details
            </button>
          </div>
        )}
      </div>

      {panel === 'edit' && manager && (
        <AssetForm asset={a} meta={meta} isHR={isHR} onCancel={close} onDone={close} />
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-start">
        <div className="lg:col-span-2 space-y-4 min-w-0">
          {(can.acknowledge || (isMine && !manager)) && (
            <section className="card p-4 space-y-3" aria-labelledby="asset-mine-title" data-testid="asset-mine">
              <h2 id="asset-mine-title" className="section-title mb-0 flex items-center gap-2"><Package size={16} className="text-brand-600" aria-hidden="true" /> It Is with You</h2>
              {can.acknowledge ? (
                <div className="rounded-lg bg-amber-50 border border-amber-200 p-3 space-y-2">
                  <p className="text-sm text-amber-900">Did you get it? Please confirm.</p>
                  <button type="button" className="btn-primary w-full sm:w-auto min-h-11 justify-center" disabled={ack.isPending}
                    onClick={() => ack.mutate(a.id)} data-testid="asset-ack">
                    {ack.isPending ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />} I Have Received It
                  </button>
                </div>
              ) : a.acknowledged_at ? (
                <p className="text-sm text-emerald-800 flex items-center gap-1.5"><CheckCircle2 size={15} aria-hidden="true" /> You confirmed it on {fmtDay(a.acknowledged_at)}. {heldText(a)}.</p>
              ) : null}
              {!manager && <p className="text-xs text-slate-500">Damaged or not working? Take it to IT / Admin.</p>}
            </section>
          )}

          {actions.length > 0 && (
            <section className="card p-4 space-y-3" aria-labelledby="asset-actions-title" data-testid="asset-actions">
              <h2 id="asset-actions-title" className="section-title mb-0">{manager ? 'What to Do' : 'Lost It?'}</h2>
              <div className="grid grid-cols-1 sm:flex sm:flex-wrap gap-2">
                {actions.map(([k, label, Icon, tid]) => (
                  <button key={k} type="button" aria-expanded={panel === k} onClick={() => toggle(k)} data-testid={tid}
                    className={`btn-secondary min-h-11 sm:min-h-0 justify-center ${panel === k ? 'ring-2 ring-brand-500' : ''} ${k === 'lost' || k === 'retire' ? 'text-red-700' : ''}`}>
                    <Icon size={15} aria-hidden="true" /> {k === 'lost' && !manager ? 'Report It Lost' : label}
                  </button>
                ))}
              </div>

              {panel === 'assign' && can.assign && <AssignForm asset={a} isHR={isHR} onDone={close} onCancel={close} />}
              {panel === 'return' && can.return && (
                <ActForm asset={a} path="return" title="Take It Back" testid="ar-form" saveTestid="ar-save" icon={Undo2} submitLabel="Take It Back"
                  intro={a.holder ? `From ${a.holder.name}.` : null} successText={`${a.tag} is taken back`} onDone={close} onCancel={close}
                  initial={{ condition: 'good', to: 'stock', note: '' }}
                  fields={[
                    { key: 'condition', id: 'ar-condition', label: 'Condition now', type: 'select', options: conditions },
                    { key: 'to', id: 'ar-to', label: 'Where it goes', type: 'select', options: [['stock', 'Back to stock'], ['repair', 'Send to repair'], ['retired', 'Retire it']] },
                    { key: 'note', id: 'ar-note', label: 'Note', type: 'textarea', hint: 'Needed when it is damaged or retired.', placeholder: 'e.g. Screen cracked' },
                  ]}
                  validate={(v) => (v.note.trim() ? {} : v.condition === 'damaged' ? { note: 'Say what is damaged' } : v.to === 'retired' ? { note: 'Say why it is retired' } : {})}
                  body={(v) => ({ condition: v.condition, to: v.to, note: v.note.trim() || null })} />
              )}
              {panel === 'repair' && can.repair && (
                <ActForm asset={a} path="repair" title="Send to Repair" testid="rp-form" saveTestid="rp-save" icon={Wrench} submitLabel="Send to Repair"
                  successText={`${a.tag} is in repair`} onDone={close} onCancel={close} initial={{ vendor: '', note: '' }}
                  fields={[
                    { key: 'vendor', id: 'rp-vendor', label: 'Repair shop (optional)', input: { maxLength: 120 } },
                    { key: 'note', id: 'rp-note', label: "What's wrong (optional)", type: 'textarea' },
                  ]}
                  body={(v) => ({ vendor: v.vendor.trim() || null, note: v.note.trim() || null })} />
              )}
              {panel === 'repair_back' && can.repair_back && (
                <ActForm asset={a} path="repair-back" title="Back from Repair" testid="rb-form" saveTestid="rb-save" icon={CheckCircle2} submitLabel="Back to Stock"
                  successText={`${a.tag} is back in stock`} onDone={close} onCancel={close} initial={{ cost: '', condition: 'good', note: '' }}
                  fields={[
                    { key: 'cost', id: 'rb-cost', label: `Repair cost (${a.currency || 'INR'}, optional)`, type: 'number' },
                    { key: 'condition', id: 'rb-condition', label: 'Condition now', type: 'select', options: conditions },
                    { key: 'note', id: 'rb-note', label: 'Note (optional)', type: 'textarea' },
                  ]}
                  validate={(v) => {
                    const c = String(v.cost).trim()
                    return c && (!Number.isFinite(Number(c)) || Number(c) < 0) ? { cost: 'An amount, e.g. 2500 (or leave it empty)' } : {}
                  }}
                  body={(v) => ({ cost: String(v.cost).trim() ? Number(v.cost) : null, condition: v.condition, note: v.note.trim() || null })} />
              )}
              {panel === 'retire' && can.retire && (
                <ActForm asset={a} path="retire" title="Retire It" testid="rt-form" saveTestid="rt-save" icon={Archive} submitLabel="Retire It" danger
                  intro="It leaves the register's book value. It can't be handed over again." successText={`${a.tag} is retired`} onDone={close} onCancel={close}
                  initial={{ note: '' }}
                  fields={[{ key: 'note', id: 'rt-note', label: 'Why', req: true, type: 'textarea', placeholder: 'Sold, scrapped, beyond repair, …' }]}
                  validate={(v) => (v.note.trim() ? {} : { note: 'Say why: sold, scrapped, beyond repair, …' })}
                  body={(v) => ({ note: v.note.trim() })} />
              )}
              {panel === 'found' && can.found && (
                <ActForm asset={a} path="found" title="It Was Found" testid="fd-form" saveTestid="fd-save" icon={SearchIcon} submitLabel="Mark Found"
                  successText={`${a.tag} is found`} onDone={close} onCancel={close} initial={{ note: '' }}
                  fields={[{ key: 'note', id: 'fd-note', label: 'Where (optional)', type: 'textarea' }]}
                  body={(v) => ({ note: v.note.trim() || null })} />
              )}
              {panel === 'exit_charge' && can.exit_charge && <ChargeForm asset={a} onDone={close} onCancel={close} />}
              {panel === 'lost' && can.lost && (
                <LostForm asset={a} noteId="al-note" yesTestid="al-save" hint={!manager} onDone={close} onCancel={close} />
              )}
            </section>
          )}

          <section className="card p-4" aria-labelledby="asset-details-title">
            <h2 id="asset-details-title" className="section-title">Details</h2>
            <Details a={a} meta={meta} sites={sites.data} isHR={isHR} full={manager} />
          </section>
        </div>

        {manager && (
          <section className="card p-4 min-w-0" aria-labelledby="asset-history-title" data-testid="asset-history">
            <h2 id="asset-history-title" className="section-title flex items-center gap-2"><History size={16} className="text-brand-600" aria-hidden="true" /> History</h2>
            <Timeline rows={a.history} meta={meta} />
          </section>
        )}
      </div>
      {!manager && !isMine && (
        <p className="text-sm text-slate-500 flex items-center gap-1.5"><Boxes size={14} aria-hidden="true" /> This asset is no longer with you.</p>
      )}
    </div>
  )
}

