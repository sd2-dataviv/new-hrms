import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Calculator, Lock, Unlock, CalendarDays, Save, Send, Download, Loader2, Plus, X, Camera, Upload, Eye, Trash2, Info, ChevronDown, Globe2,
  FileCheck2,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { confirmDiscard } from '../services/validate'
import { errorText } from '../services/errors'
import { FieldError, errProps } from '../components/journeyCommon'
import { splitErrors, FormError, receiptProblem, blobError, ReceiptViewer } from '../components/expenseCommon'
import {
  taxMeKey, taxMeQuery, ITEMS_80C, AMOUNT_ITEMS, PROOF_ITEMS, itemLabel, rupees, dateText, fyBefore, fyText, REGIME_NAMES,
  ProofStatusChip, fetchProof, downloadFile, RegimeCards, Breakdown, DeclStatusChip, MyCertificates,
} from '../components/taxCommon'

/* Phase 14 E: my income tax for the year (India only), /tax. Phone first.
 *   choose the regime (new / old) before the lock date; HR can unlock it for one change
 *   what I invest and pay (old regime): 80C, 80D, NPS, home loan, rent (HRA), and a previous employer
 *   my tax this year (declared vs counted), TDS a month; proofs in the proof window; send to HR; the PDF
 * The server checks every rule again. */

/* ─────────────────────────────────────────────────────────────── the form */

const str = (v) => (v === null || v === undefined || Number(v) === 0 ? '' : String(v))
const num = (v) => (String(v ?? '').trim() === '' ? 0 : Number(v))
const filled = (v) => String(v ?? '').trim() !== ''

function toForm(d) {
  const r = d.rent || {}
  const p = d.prev_employer || {}
  return {
    regime: d.regime || 'new',
    items: Object.fromEntries(AMOUNT_ITEMS.map((k) => [k, str(d.items?.[k])])),
    senior_self: !!d.senior_self, senior_parents: !!d.senior_parents,
    rent: { monthly: str(r.monthly), months: d.rent ? String(r.months || 12) : '12', metro: !!r.metro, landlord_name: r.landlord_name || '', landlord_pan: r.landlord_pan || '', address: r.address || '' },
    prev: { name: p.name || '', tan: p.tan || '', income: str(p.income), tds: str(p.tds), pf: str(p.pf), pt: str(p.pt) },
  }
}

// a server field -> the input that shows it (and the order to focus them in)
const RENT_IDS = { monthly: 'tx-rent-monthly', months: 'tx-rent-months', metro: 'tx-rent-metro', landlord_name: 'tx-rent-name', landlord_pan: 'tx-rent-pan', address: 'tx-rent-address' }
const PREV_IDS = { name: 'tx-prev-name', tan: 'tx-prev-tan', income: 'tx-prev-income', tds: 'tx-prev-tds', pf: 'tx-prev-pf', pt: 'tx-prev-pt' }
const FIELD_ORDER = [
  'tx-regime', ...AMOUNT_ITEMS.map((k) => `tx-${k}`), 'tx-senior-self', 'tx-senior-parents', ...Object.values(RENT_IDS), ...Object.values(PREV_IDS),
]
function inputFor(field) {
  if (field === 'regime') return 'tx-regime'
  if (field === 'senior_self') return 'tx-senior-self'
  if (field === 'senior_parents') return 'tx-senior-parents'
  let m = /^items\.(\w+)$/.exec(field)
  if (m) return AMOUNT_ITEMS.includes(m[1]) ? `tx-${m[1]}` : null
  m = /^rent\.(\w+)$/.exec(field)
  if (m) return RENT_IDS[m[1]] || (field === 'rent' ? null : 'tx-rent-monthly')
  m = /^prev_employer\.(\w+)$/.exec(field)
  if (m) return PREV_IDS[m[1]] || 'tx-prev-name'
  return null
}
function focusFirst(errs) {
  const id = FIELD_ORDER.find((k) => errs[k])
  if (!id) return
  const el = id === 'tx-regime' ? document.querySelector('input[name="tax-regime"]:not(:disabled)') || document.getElementById('tx-regime') : document.getElementById(id)
  el?.focus()
}

const PAN = /^[A-Z]{5}[0-9]{4}[A-Z]$/
const amountBad = (v, hi = 10_000_000) => filled(v) && !(Number.isFinite(Number(v)) && Number(v) >= 0 && Number(v) <= hi)

function check(f, limits) {
  const e = {}
  for (const k of AMOUNT_ITEMS) if (amountBad(f.items[k])) e[`tx-${k}`] = 'Enter an amount in rupees (0 or more)'
  const r = f.rent
  const rentStarted = filled(r.monthly) || filled(r.landlord_name) || filled(r.landlord_pan) || filled(r.address)
  if (rentStarted) {
    if (!filled(r.monthly) || amountBad(r.monthly, 1_000_000) || num(r.monthly) <= 0) e['tx-rent-monthly'] = 'The rent you pay a month'
    const months = Number(r.months)
    if (!Number.isInteger(months) || months < 1 || months > 12) e['tx-rent-months'] = '1 to 12'
    if (r.landlord_name.trim().length < 2) e['tx-rent-name'] = "The landlord's name, as on the rent receipts"
    const pan = r.landlord_pan.trim().toUpperCase()
    if (pan && !PAN.test(pan)) e['tx-rent-pan'] = 'A PAN is 10 characters, like ABCDE1234F'
    else if (!pan && num(r.monthly) * (Number.isInteger(months) ? months : 12) > Number(limits?.landlord_pan_above ?? 100000)) {
      e['tx-rent-pan'] = `The landlord's PAN is needed: the rent is over ${rupees(limits?.landlord_pan_above ?? 100000)} a year`
    }
  }
  const p = f.prev
  const prevStarted = Object.values(p).some(filled)
  if (prevStarted) {
    if (p.name.trim().length < 2) e['tx-prev-name'] = "The previous employer's name"
    if (!filled(p.income) || amountBad(p.income) || num(p.income) <= 0) e['tx-prev-income'] = 'The salary they paid you this year'
    if (amountBad(p.tds)) e['tx-prev-tds'] = 'Enter an amount in rupees'
    else if (!e['tx-prev-income'] && num(p.tds) > num(p.income)) e['tx-prev-tds'] = "The TDS can't be more than the salary"
    if (amountBad(p.pf)) e['tx-prev-pf'] = 'Enter an amount in rupees'
    if (amountBad(p.pt, Number(limits?.pt ?? 2500))) e['tx-prev-pt'] = `Between 0 and ${rupees(limits?.pt ?? 2500)}`
  }
  return e
}

function toBody(f) {
  const items = {}
  for (const k of AMOUNT_ITEMS) if (num(f.items[k]) > 0) items[k] = num(f.items[k])
  const r = f.rent
  const p = f.prev
  return {
    regime: f.regime, items, senior_self: f.senior_self, senior_parents: f.senior_parents,
    rent: num(r.monthly) > 0 ? {
      monthly: num(r.monthly), months: Number(r.months) || 12, metro: !!r.metro, landlord_name: r.landlord_name.trim(),
      landlord_pan: r.landlord_pan.trim().toUpperCase() || null, address: r.address.trim() || null,
    } : null,
    prev_employer: num(p.income) > 0 ? {
      name: p.name.trim(), tan: p.tan.trim().toUpperCase() || null, income: num(p.income), tds: num(p.tds), pf: num(p.pf), pt: num(p.pt),
    } : null,
  }
}

function Money({ id, label, value, onChange, error, disabled, hint, max }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="label">{label}</label>
      <div className="relative">
        <span className="absolute inset-y-0 start-3 flex items-center text-sm text-slate-400 pointer-events-none" aria-hidden="true">₹</span>
        <input id={id} type="number" inputMode="decimal" min={0} max={max} step="any" dir="ltr" className="input min-h-11 sm:min-h-0 ps-7"
          value={value} disabled={disabled} placeholder="0" onChange={(e) => onChange(e.target.value)}
          {...errProps(id, error)} aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined} />
      </div>
      <FieldError id={`${id}-error`} text={error} />
      {hint && !error && <p id={`${id}-hint`} className="text-xs text-slate-500 mt-1">{hint}</p>}
    </div>
  )
}

function Text({ id, label, value, onChange, error, disabled, hint, ...rest }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="label">{label}</label>
      <input id={id} className="input min-h-11 sm:min-h-0" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}
        {...rest} {...errProps(id, error)} aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined} />
      <FieldError id={`${id}-error`} text={error} />
      {hint && !error && <p id={`${id}-hint`} className="text-xs text-slate-500 mt-1">{hint}</p>}
    </div>
  )
}

function Check({ id, label, checked, onChange, disabled }) {
  return (
    <label htmlFor={id} className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0 cursor-pointer">
      <input id={id} type="checkbox" className="h-5 w-5 sm:h-4 sm:w-4 accent-brand-600" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  )
}

function Group({ title, sub, children, testid }) {
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3 space-y-3 min-w-0" data-testid={testid}>
      <legend className="px-1 text-sm font-semibold text-slate-900">{title}</legend>
      {sub && <p className="text-xs text-slate-500 -mt-1">{sub}</p>}
      {children}
    </fieldset>
  )
}

/* ─────────────────────────────────────────────────────────────── proofs */

function ProofForm({ d, fy, form, onDone }) {
  const qc = useQueryClient()
  const [item, setItem] = useState('')
  const [amount, setAmount] = useState('')
  const [file, setFile] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const firstRef = useRef(null)
  useEffect(() => { firstRef.current?.focus() }, [])
  const suggest = (k) => {
    if (AMOUNT_ITEMS.includes(k)) return str(d.items?.[k])
    if (k === 'rent' && d.rent) return str(Number(d.rent.monthly) * Number(d.rent.months || 12))
    if (k === 'prev_employer' && d.prev_employer) return str(d.prev_employer.tds)
    return ''
  }
  const up = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('item', item)
      fd.append('amount', String(Number(amount)))
      fd.append('file', file, file.name || 'proof')
      return api.post('/api/tax/me/proofs', fd, { params: { fy } }).then((r) => r.data)
    },
    onSuccess: (data) => {
      if (data?.declaration) qc.setQueryData(taxMeKey(form.fyKey), data.declaration)
      qc.invalidateQueries({ queryKey: ['tax-me'] })
      toast.success('Proof added. HR will check it.')
      onDone()
    },
    onError: (e) => {
      const r = splitErrors(e, ['item', 'amount', 'file'], 'Could not add the proof')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      const k = ['item', 'amount', 'file'].find((x) => r.fields[x])
      if (k) document.getElementById(`pf-${k}`)?.focus()
    },
  })
  const pick = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    const bad = receiptProblem(f)
    setErrors((er) => ({ ...er, file: bad || undefined }))
    setFile(bad ? null : f)
  }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!item) errs.item = 'Choose what this proof is for'
    if (!filled(amount) || !(Number(amount) > 0)) errs.amount = 'The amount this proof shows'
    else if (Number(amount) > 10_000_000) errs.amount = 'Between 0 and 10,000,000'
    if (!file) errs.file = errors.file || 'Take a photo or choose a PDF'
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) {
      const k = ['item', 'amount', 'file'].find((x) => errs[x])
      document.getElementById(k === 'file' ? 'pf-file' : `pf-${k}`)?.focus()
      return
    }
    up.mutate()
  }
  const busy = up.isPending
  const close = () => { if (confirmDiscard(!!(item || filled(amount) || file))) onDone() }
  return (
    <form className="rounded-lg border border-brand-200 bg-brand-50/30 p-3 space-y-3" onSubmit={submit} noValidate data-testid="proof-form" aria-labelledby="pf-title">
      <div className="flex items-start justify-between gap-2">
        <h3 id="pf-title" className="text-sm font-semibold text-slate-900">Add a Proof</h3>
        <button type="button" className="p-2 -m-1 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
          aria-label="Close the proof form" onClick={close}><X size={16} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="min-w-0">
          <label htmlFor="pf-item" className="label">What is it for</label>
          <select id="pf-item" ref={firstRef} className="input min-h-11 sm:min-h-0" value={item} disabled={busy} data-testid="proof-item"
            onChange={(e) => { const k = e.target.value; setItem(k); setErrors((er) => ({ ...er, item: undefined })); if (!filled(amount)) setAmount(suggest(k)) }}
            {...errProps('pf-item', errors.item)}>
            <option value="">Choose…</option>
            {PROOF_ITEMS.map((k) => <option key={k} value={k}>{itemLabel(d.labels, k)}</option>)}
          </select>
          <FieldError id="pf-item-error" text={errors.item} />
        </div>
        <div className="min-w-0">
          <label htmlFor="pf-amount" className="label">Amount on the proof (₹)</label>
          <input id="pf-amount" type="number" inputMode="decimal" min={0} max={10000000} step="any" dir="ltr" className="input min-h-11 sm:min-h-0" value={amount}
            disabled={busy} data-testid="proof-amount" onChange={(e) => { setAmount(e.target.value); setErrors((er) => ({ ...er, amount: undefined })) }}
            {...errProps('pf-amount', errors.amount)} aria-describedby={errors.amount ? 'pf-amount-error' : item === 'prev_employer' ? 'pf-amount-hint' : undefined} />
          <FieldError id="pf-amount-error" text={errors.amount} />
          {item === 'prev_employer' && !errors.amount && <p id="pf-amount-hint" className="text-xs text-slate-500 mt-1">The TDS shown on Form 12B / Form 16.</p>}
        </div>
      </div>
      <div className="space-y-1.5">
        <div className="flex flex-wrap gap-2">
          <input id="pf-camera" type="file" accept="image/*" capture="environment" className="sr-only peer/cam" onChange={pick} disabled={busy}
            data-testid="proof-camera" aria-label="Take a photo of the proof" />
          <label htmlFor="pf-camera"
            className={`btn-secondary sm:hidden min-h-11 justify-center cursor-pointer text-sm peer-focus-visible/cam:ring-2 peer-focus-visible/cam:ring-brand-500 ${busy ? 'opacity-60 pointer-events-none' : ''}`}>
            <Camera size={15} aria-hidden="true" /> Take a Photo
          </label>
          <input id="pf-file" type="file" accept="image/*,application/pdf" className="sr-only peer/file" onChange={pick} disabled={busy}
            data-testid="proof-file" aria-label="Choose the proof (a photo or a PDF, at most 8 MB)" {...errProps('pf-file', errors.file)} />
          <label htmlFor="pf-file"
            className={`btn-secondary min-h-11 sm:min-h-0 justify-center cursor-pointer text-sm peer-focus-visible/file:ring-2 peer-focus-visible/file:ring-brand-500 ${busy ? 'opacity-60 pointer-events-none' : ''}`}>
            <Upload size={15} aria-hidden="true" /> {file ? 'Choose Another' : 'Photo or PDF'}
          </label>
        </div>
        {file && <p className="text-xs text-slate-700 break-all" data-testid="proof-file-name">Chosen: {file.name}</p>}
        <FieldError id="pf-file-error" text={errors.file} />
        <p className="text-xs text-slate-500">A photo (JPG, PNG, WebP) or a PDF, at most 8 MB.</p>
      </div>
      <FormError text={error} testid="proof-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="proof-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileCheck2 size={15} aria-hidden="true" />} {busy ? 'Uploading…' : 'Add the Proof'}
        </button>
      </div>
    </form>
  )
}

function ProofRow({ p, canRemove, onView, fyKey }) {
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState(false)
  const [opening, setOpening] = useState(false)
  const del = useMutation({
    mutationFn: () => api.delete(`/api/tax/me/proofs/${p.id}`).then((r) => r.data),
    onSuccess: (data) => { if (data) qc.setQueryData(taxMeKey(fyKey), data); qc.invalidateQueries({ queryKey: ['tax-me'] }); toast.success('Proof removed') },
    onError: (e) => { setConfirm(false); toast.error(errorText(e, 'Could not remove the proof')) },
  })
  const view = async () => {
    setOpening(true)
    try { onView(await fetchProof(p)) } catch (e) { toast.error(await blobError(e, 'Could not open the proof')) } finally { setOpening(false) }
  }
  return (
    <li className="py-2.5 space-y-1.5" data-testid={`proof-${p.id}`}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-sm font-semibold text-slate-900 tabular-nums" dir="ltr">{rupees(p.amount)}</span>
        <ProofStatusChip p={p} testid={`proof-status-${p.id}`} />
        <span className="text-xs text-slate-500 min-w-0 break-all">{p.name}</span>
      </div>
      {p.note && <p className="text-xs text-slate-700" data-testid={`proof-note-${p.id}`}>HR: {p.note}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm justify-center" onClick={view} disabled={opening}
          data-testid={`proof-view-${p.id}`} aria-label={`View the proof: ${p.label}, ${rupees(p.amount)}`}>
          {opening ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />} View
        </button>
        {canRemove && !confirm && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm justify-center text-red-700" onClick={() => setConfirm(true)}
            data-testid={`proof-remove-${p.id}`} aria-label={`Remove the proof: ${p.label}, ${rupees(p.amount)}`}>
            <Trash2 size={14} aria-hidden="true" /> Remove
          </button>
        )}
        {confirm && (
          <span className="flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="Remove this proof?">
            <span className="text-red-800">Remove this proof?</span>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm text-red-700" onClick={() => del.mutate()} disabled={del.isPending}
              data-testid={`proof-remove-yes-${p.id}`}>
              {del.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />} Yes, Remove
            </button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => setConfirm(false)}>Keep It</button>
          </span>
        )}
      </div>
    </li>
  )
}

function Proofs({ d, fy, fyKey }) {
  const [adding, setAdding] = useState(false)
  const [view, setView] = useState(null)
  const dt = d.dates || {}
  const proofs = d.proofs || []
  const byItem = PROOF_ITEMS.map((k) => [k, proofs.filter((p) => p.item === k)]).filter(([, list]) => list.length)
  const windowText = d.proof_window_open ? `Open until ${dateText(dt.proof_end)}.`
    : d.editable ? `Opens on ${dateText(dt.proof_start)} and closes on ${dateText(dt.proof_end)}. You can add proofs now too.`
      : `Closed on ${dateText(dt.proof_end)}.`
  return (
    <section className="card p-4 space-y-3" aria-labelledby="tax-proofs-title" data-testid="tax-proofs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 id="tax-proofs-title" className="section-title mb-0">Proofs</h2>
          <p className="text-xs text-slate-600 mt-0.5" data-testid="tax-proof-window">
            <span className="font-medium">Proof window:</span> {windowText}
          </p>
        </div>
        {d.editable && !adding && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={() => setAdding(true)} data-testid="proof-add">
            <Plus size={15} aria-hidden="true" /> Add a Proof
          </button>
        )}
      </div>
      <p className="text-xs text-slate-500">
        A photo or PDF of each receipt: PPF passbook, insurance premium, rent receipts, Form 12B. After {dateText(dt.proof_end)} only the proofs HR accepted count.
      </p>
      {adding && <ProofForm d={d} fy={fy} form={{ fyKey }} onDone={() => setAdding(false)} />}
      {byItem.length === 0 ? (
        !adding && <EmptyState compact icon={FileCheck2} title="No Proofs Yet" text={d.editable ? 'Add a photo or PDF of each receipt and HR checks it.' : 'No proofs were added this year.'} testid="tax-no-proofs" />
      ) : (
        <div className="space-y-3">
          {byItem.map(([k, list]) => (
            <div key={k}>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">{itemLabel(d.labels, k)}</h3>
              <ul className="divide-y divide-slate-100">
                {list.map((p) => <ProofRow key={p.id} p={p} fyKey={fyKey} onView={setView} canRemove={d.editable && p.status === 'pending'} />)}
              </ul>
            </div>
          ))}
        </div>
      )}
      {view && <ReceiptViewer view={view} onClose={() => setView(null)} />}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

function Declaration({ d, fyKey, fyPicker }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => toForm(d))
  const [dirty, setDirty] = useState(false)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [showOld, setShowOld] = useState(false)
  const [downloading, setDownloading] = useState(false)
  useEffect(() => { if (!dirty) setF(toForm(d)) }, [d]) // eslint-disable-line react-hooks/exhaustive-deps
  const fy = d.fy
  const comp = d.computation
  const dt = d.dates || {}
  const lim = d.limits || {}
  const ro = !d.editable
  const apply = (data) => { qc.setQueryData(taxMeKey(fyKey), data); qc.invalidateQueries({ queryKey: ['tax-me'] }) }

  const touch = (ids) => { setDirty(true); setErrors((er) => { const n = { ...er }; for (const id of [].concat(ids)) delete n[id]; return n }) }
  const setItem = (k) => (v) => { setF((o) => ({ ...o, items: { ...o.items, [k]: v } })); touch(`tx-${k}`) }
  const setRent = (k) => (v) => { setF((o) => ({ ...o, rent: { ...o.rent, [k]: v } })); touch([RENT_IDS[k], ...(k === 'monthly' || k === 'months' ? ['tx-rent-pan'] : [])]) }
  const setPrev = (k) => (v) => { setF((o) => ({ ...o, prev: { ...o.prev, [k]: v } })); touch(PREV_IDS[k]) }
  const pickRegime = (r) => { setF((o) => ({ ...o, regime: r })); touch('tx-regime') }

  const save = useMutation({
    mutationFn: (body) => api.put('/api/tax/me', body, { params: { fy } }).then((r) => r.data),
  })
  const send = useMutation({
    mutationFn: () => api.post('/api/tax/me/submit', null, { params: { fy } }).then((r) => r.data),
  })
  const onSaveError = (e) => {
    const fe = {}
    const r = splitErrors(e, (k) => !!inputFor(k), 'Could not save')
    for (const [k, v] of Object.entries(r.fields)) { const id = inputFor(k); if (id && !fe[id]) fe[id] = v }
    setErrors(fe)
    setError(r.text)
    toast.error(r.toast)
    focusFirst(fe)
  }
  // Checks, then saves; true when saved
  const doSave = async () => {
    const errs = check(f, lim)
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirst(errs); toast.error('Check the marked fields'); return false }
    try {
      const data = await save.mutateAsync(toBody(f))
      setDirty(false)
      setF(toForm(data))
      apply(data)
      return true
    } catch (e) {
      onSaveError(e)
      return false
    }
  }
  const onSave = async (e) => { e?.preventDefault(); if (await doSave()) toast.success('Saved. Your tax is worked out again.') }
  const onSubmit = async () => {
    if (dirty && !(await doSave())) return
    try {
      const data = await send.mutateAsync()
      apply(data)
      toast.success('Sent to HR')
    } catch (e) {
      const t = errorText(e, 'Could not send it to HR')
      setError(t)
      toast.error(t)
    }
  }
  const statement = async () => {
    setDownloading(true)
    const err = await downloadFile('/api/tax/me/statement.pdf', { fy }, `tax-statement-${fy}.pdf`, 'Could not download the statement')
    setDownloading(false)
    if (err) toast.error(err)
  }

  const old = f.regime === 'old'
  const openOld = old || showOld
  // PF counted in 80C automatically: the old regime's 80C line less the 80C items saved
  const line80c = comp?.regimes?.old?.lines?.find((l) => l.code === '80c')
  const saved80c = ITEMS_80C.reduce((s, k) => s + (Number(d.items?.[k]) || 0), 0)
  const pf = Math.max(0, Number(line80c?.declared || 0) - saved80c)
  const total80c = pf + ITEMS_80C.reduce((s, k) => s + (Number(f.items[k]) || 0), 0)
  const cap80c = Number(lim['80c'] ?? 150000)
  const rentYear = num(f.rent.monthly) * (Number(f.rent.months) || 12)
  const panNeeded = rentYear > Number(lim.landlord_pan_above ?? 100000)
  const busy = save.isPending || send.isPending

  const lockedNow = d.regime_locked && !d.regime_unlocked
  return (
    <div className="space-y-4">
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          {fyPicker}
          <DeclStatusChip status={d.status} testid="tax-status" />
          <span className="text-xs text-slate-500">{REGIME_NAMES[d.regime]}</span>
        </div>
        <ul className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1 text-sm text-slate-700" data-testid="tax-dates">
          <li className="flex items-start gap-1.5"><Lock size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" /> Regime choice locks on <b>{dateText(dt.lock)}</b></li>
          <li className="flex items-start gap-1.5"><CalendarDays size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" /> Proofs: <b>{dateText(dt.proof_start)}</b> to <b>{dateText(dt.proof_end)}</b></li>
        </ul>
        <p className="text-xs text-slate-600 flex items-start gap-1.5">
          <Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
          {d.proven_only ? `The proof window closed on ${dateText(dt.proof_end)}. Only the proofs HR accepted count, and nothing can be changed now.`
            : `After ${dateText(dt.proof_end)} only the proofs HR accepted count.`}
        </p>
        {d.earlier_pay_missing?.length > 0 && (
          <p className="text-xs text-amber-800 bg-amber-50 rounded p-2 flex items-start gap-1.5" data-testid="tax-earlier-missing">
            <Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
            Your pay before the company moved to HR Manager ({d.earlier_pay_missing.length} month{d.earlier_pay_missing.length > 1 ? 's' : ''} this year) is not entered yet, so the tax shown counts only the pay paid here. HR enters it under Bulk Import, Year So Far.
          </p>
        )}
        {d.status === 'submitted' && d.submitted_at && (
          <p className="text-xs text-slate-600" data-testid="tax-sent-text">
            Sent to HR on {dateText(d.submitted_at)}.{d.editable ? ` You can still change it until ${dateText(dt.proof_end)}.` : ''}
          </p>
        )}
      </div>

      <form className="space-y-4" onSubmit={onSave} noValidate aria-label="My tax declaration">
        <section className="card p-4 space-y-3" aria-labelledby="tax-regime-title">
          <h2 id="tax-regime-title" className="section-title mb-0">Choose Your Regime</h2>
          <p className="text-xs text-slate-500">The new regime has lower rates but no deductions. The old one counts your investments, rent and loan interest.</p>
          <div id="tx-regime" tabIndex={-1} {...errProps('tx-regime', errors['tx-regime'])}>
            <RegimeCards comp={comp} value={f.regime} onPick={pickRegime} disabled={ro || busy || lockedNow} />
          </div>
          <FieldError id="tx-regime-error" text={errors['tx-regime']} />
          {lockedNow && !ro && (
            <p className="text-sm text-slate-700 flex items-start gap-1.5" data-testid="tax-locked">
              <Lock size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
              The choice was locked on {dateText(dt.lock)}. Ask HR to unlock it if you need to change it.
            </p>
          )}
          {d.regime_unlocked && !ro && (
            <p className="text-sm text-emerald-800 flex items-start gap-1.5" data-testid="tax-unlocked">
              <Unlock size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> HR unlocked it for one change. Choose, then Save.
            </p>
          )}
          {f.regime !== d.regime && <p className="text-xs text-amber-800">Not saved yet: press Save to switch to the {REGIME_NAMES[f.regime].toLowerCase()}.</p>}
        </section>

        <section className="card p-4 space-y-3" aria-labelledby="tax-invest-title">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 id="tax-invest-title" className="section-title mb-0">What You Invest and Pay</h2>
              <p className="text-xs text-slate-500 mt-0.5">These count only in the old regime. Write the amounts for the whole year.</p>
            </div>
            {!old && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm justify-center w-full sm:w-auto" aria-expanded={openOld}
                aria-controls="tax-old-fields" onClick={() => setShowOld((s) => !s)} data-testid="tax-show-old">
                <ChevronDown size={15} className={openOld ? 'rotate-180' : ''} aria-hidden="true" /> {openOld ? 'Hide Them' : 'Fill Them in to Compare'}
              </button>
            )}
          </div>
          {!old && (
            <p className="text-sm text-slate-600 rounded-lg bg-slate-50 p-2.5" data-testid="tax-new-note">
              You are on the new regime: these do not lower your tax. Fill them in only to compare the two regimes.
            </p>
          )}
          {openOld && (
            <div id="tax-old-fields" className={`space-y-3 ${old ? '' : 'opacity-80'}`}>
              <Group title="80C Savings" sub={`Up to ${rupees(cap80c)} in all, with your PF.`} testid="tax-80c">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {ITEMS_80C.map((k) => (
                    <Money key={k} id={`tx-${k}`} label={itemLabel(d.labels, k)} value={f.items[k]} onChange={setItem(k)} error={errors[`tx-${k}`]} disabled={ro || busy} />
                  ))}
                </div>
                <div className="rounded-lg bg-slate-50 p-2.5 text-sm space-y-0.5" aria-live="polite" data-testid="tax-80c-total">
                  <p className="flex justify-between gap-2"><span>PF from your salary (counted by itself)</span><b className="tabular-nums" dir="ltr">{rupees(pf)}</b></p>
                  <p className="flex justify-between gap-2"><span>80C in all</span><b className="tabular-nums" dir="ltr">{rupees(total80c)} of {rupees(cap80c)}</b></p>
                  {total80c > cap80c && <p className="text-xs text-amber-800">Only {rupees(cap80c)} counts: the rest saves no tax.</p>}
                </div>
              </Group>
              <Group title="80D Health Insurance" sub={`Up to ${rupees(f.senior_self ? lim['80d_self_senior'] : lim['80d_self'])} for you and family, ${rupees(f.senior_parents ? lim['80d_parents_senior'] : lim['80d_parents'])} for parents.`} testid="tax-80d">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Money id="tx-80d_self" label={itemLabel(d.labels, '80d_self')} value={f.items['80d_self']} onChange={setItem('80d_self')} error={errors['tx-80d_self']} disabled={ro || busy} />
                    <Check id="tx-senior-self" label="I am 60 or over" checked={f.senior_self} disabled={ro || busy}
                      onChange={(v) => { setF((o) => ({ ...o, senior_self: v })); touch('tx-senior-self') }} />
                  </div>
                  <div className="space-y-1">
                    <Money id="tx-80d_parents" label={itemLabel(d.labels, '80d_parents')} value={f.items['80d_parents']} onChange={setItem('80d_parents')} error={errors['tx-80d_parents']} disabled={ro || busy} />
                    <Check id="tx-senior-parents" label="A parent is 60 or over" checked={f.senior_parents} disabled={ro || busy}
                      onChange={(v) => { setF((o) => ({ ...o, senior_parents: v })); touch('tx-senior-parents') }} />
                  </div>
                </div>
              </Group>
              <Group title="NPS and Home Loan" testid="tax-other">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <Money id="tx-80ccd1b" label={itemLabel(d.labels, '80ccd1b')} value={f.items['80ccd1b']} onChange={setItem('80ccd1b')} error={errors['tx-80ccd1b']}
                    disabled={ro || busy} hint={`Up to ${rupees(lim['80ccd1b'])}`} />
                  <Money id="tx-24b" label={itemLabel(d.labels, '24b')} value={f.items['24b']} onChange={setItem('24b')} error={errors['tx-24b']}
                    disabled={ro || busy} hint={`Up to ${rupees(lim['24b'])}, for a house you live in`} />
                </div>
              </Group>
              <Group title="Rent (HRA)" sub="Leave the rent empty if you do not pay rent." testid="tax-rent">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <Money id="tx-rent-monthly" label="Rent a month" value={f.rent.monthly} onChange={setRent('monthly')} error={errors['tx-rent-monthly']} disabled={ro || busy} />
                  <Text id="tx-rent-months" label="Months" type="number" inputMode="numeric" min={1} max={12} dir="ltr" value={f.rent.months}
                    onChange={setRent('months')} error={errors['tx-rent-months']} disabled={ro || busy} hint="1 to 12, in this financial year" />
                  <div className="sm:col-span-2">
                    <Check id="tx-rent-metro" label="The house is in Delhi, Mumbai, Kolkata or Chennai" checked={f.rent.metro} disabled={ro || busy} onChange={setRent('metro')} />
                  </div>
                  <Text id="tx-rent-name" label="Landlord's name" maxLength={100} value={f.rent.landlord_name} onChange={setRent('landlord_name')}
                    error={errors['tx-rent-name']} disabled={ro || busy} autoComplete="off" />
                  <Text id="tx-rent-pan" label={<>Landlord's PAN {panNeeded ? <span className="font-semibold text-slate-700">(needed: rent over {rupees(lim.landlord_pan_above)} a year)</span> : <span className="font-normal text-slate-400">(optional)</span>}</>}
                    maxLength={10} dir="ltr" autoCapitalize="characters" autoComplete="off" placeholder="ABCDE1234F" className="input min-h-11 sm:min-h-0 uppercase"
                    value={f.rent.landlord_pan} onChange={(v) => setRent('landlord_pan')(v.toUpperCase())} error={errors['tx-rent-pan']} disabled={ro || busy}
                    required={panNeeded} />
                  <div className="sm:col-span-2">
                    <Text id="tx-rent-address" label={<>Address of the house <span className="font-normal text-slate-400">(optional)</span></>} maxLength={200}
                      value={f.rent.address} onChange={setRent('address')} error={errors['tx-rent-address']} disabled={ro || busy} />
                  </div>
                </div>
                {rentYear > 0 && <p className="text-xs text-slate-600" aria-live="polite">Rent for the year: <b dir="ltr">{rupees(rentYear)}</b></p>}
              </Group>
            </div>
          )}
          <Group title="Previous Employer This Year" sub="If you worked somewhere else since 1 April: their salary and TDS count in both regimes. Leave it empty if not." testid="tax-prev">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Text id="tx-prev-name" label="Company name" maxLength={120} value={f.prev.name} onChange={setPrev('name')} error={errors['tx-prev-name']} disabled={ro || busy} />
              <Text id="tx-prev-tan" label={<>TAN <span className="font-normal text-slate-400">(optional)</span></>} maxLength={10} dir="ltr" className="input min-h-11 sm:min-h-0 uppercase"
                value={f.prev.tan} onChange={(v) => setPrev('tan')(v.toUpperCase())} error={errors['tx-prev-tan']} disabled={ro || busy} autoComplete="off" />
              <Money id="tx-prev-income" label="Salary they paid" value={f.prev.income} onChange={setPrev('income')} error={errors['tx-prev-income']} disabled={ro || busy} />
              <Money id="tx-prev-tds" label="TDS they took" value={f.prev.tds} onChange={setPrev('tds')} error={errors['tx-prev-tds']} disabled={ro || busy} />
              <Money id="tx-prev-pf" label="PF they took" value={f.prev.pf} onChange={setPrev('pf')} error={errors['tx-prev-pf']} disabled={ro || busy} />
              <Money id="tx-prev-pt" label="Professional tax they took" value={f.prev.pt} onChange={setPrev('pt')} error={errors['tx-prev-pt']} disabled={ro || busy} max={lim.pt} />
            </div>
          </Group>
          <FormError text={error} testid="tax-error" />
          {!ro && (
            <div className="flex flex-col sm:flex-row sm:justify-end gap-2">
              <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="tax-save">
                {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
              </button>
            </div>
          )}
          {ro && <p className="text-sm text-slate-600" data-testid="tax-readonly">This year is closed: everything is read-only.</p>}
        </section>
      </form>

      <section className="card p-4 space-y-2" aria-labelledby="tax-year-title">
        <h2 id="tax-year-title" className="section-title mb-0">Your Tax This Year</h2>
        {dirty && <p className="text-xs text-amber-800">Save to see your changes here.</p>}
        <Breakdown comp={comp} regime={comp?.chosen || d.regime} />
      </section>

      <Proofs d={d} fy={fy} fyKey={fyKey} />

      <section className="card p-4 flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2" aria-label="Send and download">
        <p className="text-sm text-slate-600 sm:me-auto">
          {d.status === 'submitted' ? 'HR has your declaration. Send it again after you change something.' : 'When it is ready, send it to HR.'}
        </p>
        {!ro && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={onSubmit} disabled={busy} data-testid="tax-submit">
            {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {d.status === 'submitted' ? 'Send to HR Again' : 'Send to HR'}
          </button>
        )}
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={statement} disabled={downloading} data-testid="tax-statement">
          {downloading ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Annual Salary and Tax Statement <span className="text-xs font-normal">(for information — not the certificate)</span>
        </button>
      </section>
    </div>
  )
}

export default function MyTax() {
  const [fy, setFy] = useState('')                       // '' = the current financial year
  const cur = useQuery({ ...taxMeQuery(''), retry: 1 })
  const picked = useQuery({ ...taxMeQuery(fy), enabled: !!fy, placeholderData: (prev) => prev })
  const q = fy ? picked : cur
  const d = q.data
  const currentFy = cur.data?.fy
  const options = useMemo(() => (currentFy ? [currentFy, fyBefore(currentFy)].filter(Boolean) : []), [currentFy])

  const picker = options.length > 1 && (
    <div className="flex items-center gap-1.5">
      <label htmlFor="tax-fy" className="text-sm text-slate-600">Year</label>
      <select id="tax-fy" className="input min-h-11 sm:min-h-0 w-auto" data-testid="tax-fy" value={fy || currentFy}
        onChange={(e) => setFy(e.target.value === currentFy ? '' : e.target.value)}>
        {options.map((o) => <option key={o} value={o}>{fyText(o)}{o === currentFy ? ' (this year)' : ''}</option>)}
      </select>
    </div>
  )

  return (
    <div className="space-y-4 max-w-4xl" data-testid="tax-page">
      <div className="min-w-0">
        <h1 className="page-title flex items-center gap-2"><Calculator size={22} className="text-brand-600" aria-hidden="true" /> My Income Tax</h1>
        <p className="text-sm text-slate-500 mt-0.5">Choose your regime, tell us what you invest, and see the tax (TDS) taken from your salary each month.</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError || !d ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your tax" testId="tax-load-error" />
      ) : d.applies === false ? (
        <div className="card p-6 text-center" data-testid="tax-not-applicable">
          <Globe2 size={28} className="mx-auto text-slate-400" aria-hidden="true" />
          <p className="mt-2 font-medium text-slate-900">No Personal Income Tax Here</p>
          <p className="text-sm text-slate-500">Income tax declarations are for India only.</p>
        </div>
      ) : (
        <div className={q.isFetching && fy && picked.isPlaceholderData ? 'opacity-70' : ''}>
          <Declaration key={d.fy} d={d} fyKey={fy} fyPicker={picker} />
        </div>
      )}
      {d?.applies !== false && <MyCertificates />}
    </div>
  )
}
