import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Boxes, Plus, Loader2, X, Save, Printer, FileSpreadsheet, ListChecks, BellRing, BarChart3, Tags, Package, Pencil, CheckCircle2,
  Search, ShieldAlert, UserX, Clock, Wrench,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { useAuth } from '../context/AuthContext'
import { FieldError, errProps, fmtDay, todayIso, usePeople, personText } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { checkForm, confirmDiscard } from '../services/validate'
import { errorCode, errorText } from '../services/errors'
import {
  useAssetMeta, useAssetRefresh, useSites, siteName, AssetStatusBadge, assetMoney, downloadLabels, STATUS_KEYS, CONDITION_KEYS,
  conditionLabel,
} from '../components/assetCommon'

/* Phase 14 C: the assets register, /assets (HR, and the owners of an asset category).
 *   Register     search, filters (kind, status, site, warranty / AMC ending), add an asset, tick rows and print QR labels
 *   Alerts       warranty / AMC ending within 30 days, held by people who have left, not confirmed by the person
 *   Reports      by kind (count, cost, book value, statuses) and the people holding the most
 *   Categories   HR: the kinds of asset (tag prefix, life in years for the book value, owners, active)
 * One asset (hand over, take back, repair, retire, lost, exit charge, history) is /assets/:id (pages/AssetDetail.jsx).
 * The server checks every rule again (who manages which kind, unique serials, notes where needed). */

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

function Empty({ text, sub, testid, icon: Icon = CheckCircle2 }) {
  return (
    <div className="card"><EmptyState icon={Icon} title={text} text={sub} testid={testid} /></div>
  )
}

const num = (n) => (Number(n) || 0).toLocaleString(undefined, { maximumFractionDigits: 2 })

/* ─────────────────────────────────────────────────────────────── add / edit an asset */

const ASSET_FIELDS = [
  ['category_id', 'af-category'], ['tag', 'af-tag'], ['name', 'af-name'], ['serial', 'af-serial'], ['location_id', 'af-site'],
  ['purchase_date', 'af-purchase'], ['cost', 'af-cost'], ['supplier', 'af-supplier'], ['invoice_no', 'af-invoice'],
  ['warranty_end', 'af-warranty'], ['amc_end', 'af-amc'], ['condition', 'af-condition'], ['notes', 'af-notes'],
]
const fieldId = Object.fromEntries(ASSET_FIELDS)
const focusFirst = (errs) => {
  const k = ASSET_FIELDS.find(([key]) => errs[key])?.[0]
  if (k) document.getElementById(fieldId[k])?.focus()
}
const DAY = /^\d{4}-\d{2}-\d{2}$/

// Add (no asset) or edit (asset) one asset. onDone(savedAsset).
export function AssetForm({ asset, meta, isHR, onDone, onCancel }) {
  const refresh = useAssetRefresh()
  const sites = useSites(isHR || meta.manager)
  const cats = meta.categories.filter((c) => c.manage && (c.is_active || c.id === asset?.category?.id))
  const editing = !!asset
  const [f, setF] = useState(() => ({
    category_id: asset?.category?.id ? String(asset.category.id) : cats.length === 1 ? String(cats[0].id) : '',
    tag: asset?.tag || '', name: asset?.name || '', serial: asset?.serial || '',
    location_id: asset?.location_id ? String(asset.location_id) : '',
    purchase_date: asset?.purchase_date ? String(asset.purchase_date).slice(0, 10) : '',
    cost: asset?.cost != null ? String(asset.cost) : '', supplier: asset?.supplier || '', invoice_no: asset?.invoice_no || '',
    warranty_end: asset?.warranty_end ? String(asset.warranty_end).slice(0, 10) : '',
    amc_end: asset?.amc_end ? String(asset.amc_end).slice(0, 10) : '',
    condition: asset?.condition || 'new', notes: asset?.notes || '',
  }))
  const [start] = useState(() => JSON.stringify(f))
  const cancel = () => { if (confirmDiscard(JSON.stringify(f) !== start)) onCancel?.() }
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const firstRef = useRef(null)
  useEffect(() => { firstRef.current?.focus() }, [])
  const set = (k) => (e) => { const v = e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const save = useMutation({
    mutationFn: (body) => (editing
      ? api.put(`/api/assets/${asset.id}`, body, asset.version ? { headers: { 'If-Match': asset.version } } : undefined)
      : api.post('/api/assets', body)).then((r) => r.data),
    onSuccess: (data) => { refresh(); toast.success(editing ? 'Saved' : `Added ${data?.tag || 'the asset'}`); onDone?.(data) },
    onError: (e) => {
      // Someone saved it after this form opened: reload theirs
      if (errorCode(e) === 'edit_conflict') { refresh(); toast.error(errorText(e), { duration: 8000 }); onCancel?.(); return }
      const r = splitErrors(e, Object.keys(fieldId), editing ? 'Could not save the asset' : 'Could not add the asset')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      setTimeout(() => focusFirst(r.fields), 0)       // after the fields are enabled again (not while saving)
    },
  })
  const cat = cats.find((c) => String(c.id) === f.category_id)
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      name: { max: 120 }, serial: { max: 80 }, supplier: { max: 120 }, invoice_no: { max: 60 }, notes: { max: 500 },
      warranty_end: { minDate: DAY.test(f.purchase_date) ? f.purchase_date : undefined, minDateText: 'On or after the day it was bought' },
      amc_end: { minDate: DAY.test(f.purchase_date) ? f.purchase_date : undefined, minDateText: 'On or after the day it was bought' },
    })
    if (!f.category_id) errs.category_id = 'Choose what kind of asset it is'
    if (f.tag.trim() && !/^[A-Za-z0-9-]+$/.test(f.tag.trim())) errs.tag = 'Letters, digits and dashes, e.g. LAP-0042'
    if (f.name.trim().length < 2) errs.name = 'The model or a short description, e.g. Dell Latitude 5440'
    if (f.purchase_date && !DAY.test(f.purchase_date)) errs.purchase_date = 'Pick a date'
    else if (f.purchase_date && f.purchase_date > todayIso()) errs.purchase_date = 'Not in the future'
    const cost = f.cost.trim() === '' ? null : Number(f.cost.replace(/,/g, ''))
    if (cost !== null && (!Number.isFinite(cost) || cost < 0)) errs.cost = 'An amount, e.g. 72000 (or leave it empty)'
    else if (cost !== null && cost > 100_000_000) errs.cost = '0 to 10 crore'
    if (f.warranty_end && !DAY.test(f.warranty_end)) errs.warranty_end = 'Pick a date'
    if (f.amc_end && !DAY.test(f.amc_end)) errs.amc_end = 'Pick a date'
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirst(errs); return }
    const body = {
      category_id: Number(f.category_id), name: f.name.trim(), serial: f.serial.trim() || null,
      purchase_date: f.purchase_date || null, cost, supplier: f.supplier.trim() || null, invoice_no: f.invoice_no.trim() || null,
      warranty_end: f.warranty_end || null, amc_end: f.amc_end || null, condition: f.condition, notes: f.notes.trim() || null,
    }
    if (!editing || f.tag.trim()) body.tag = f.tag.trim() || null
    if (isHR) body.location_id = f.location_id ? Number(f.location_id) : null
    save.mutate(body)
  }
  const busy = save.isPending
  const input = (k, label, props = {}, hint = null) => (
    <div className={props.wide ? 'sm:col-span-2' : ''}>
      <label htmlFor={fieldId[k]} className={props.req ? 'label label-req' : 'label'}>{label}</label>
      <input id={fieldId[k]} className="input min-h-11 sm:min-h-0" value={f[k]} onChange={set(k)} disabled={busy}
        data-testid={fieldId[k]} {...props.input} {...errProps(fieldId[k], errors[k])} />
      <FieldError id={`${fieldId[k]}-error`} text={errors[k]} />
      {hint}
    </div>
  )
  const opt = <span className="font-normal text-slate-400">(optional)</span>
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="asset-form" aria-labelledby="af-title">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 id="af-title" className="section-title mb-0 [overflow-wrap:anywhere]">{editing ? `Edit ${asset.tag}` : 'Add an Asset'}</h2>
          <p className="text-xs text-slate-500 mt-0.5">{editing ? 'Change the details. Hand-overs and returns are separate buttons.' : 'It goes into stock. Hand it over from its page.'}</p>
        </div>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
          aria-label="Close the form" onClick={cancel}><X size={16} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="af-category" className="label label-req">Kind of asset</label>
          <select id="af-category" ref={firstRef} className="input min-h-11 sm:min-h-0" value={f.category_id} onChange={set('category_id')} disabled={busy}
            data-testid="af-category" {...errProps('af-category', errors.category_id)}>
            <option value="">Choose…</option>
            {cats.map((c) => <option key={c.id} value={String(c.id)}>{c.name}</option>)}
          </select>
          <FieldError id="af-category-error" text={errors.category_id} />
        </div>
        {input('tag', <>Tag {opt}</>, { input: { maxLength: 30, dir: 'ltr', placeholder: cat ? `Empty: the next ${cat.prefix}- number` : 'Empty: the next number' } })}
        {input('name', 'Model or description', { req: true, input: { maxLength: 120, placeholder: 'e.g. Dell Latitude 5440' } })}
        {input('serial', <>Serial number {opt}</>, { input: { maxLength: 80, dir: 'ltr' } })}
        {(sites.data || []).length > 0 && (
          <div>
            <label htmlFor="af-site" className="label">Site {opt}</label>
            <select id="af-site" className="input min-h-11 sm:min-h-0" value={f.location_id} onChange={set('location_id')} disabled={busy || sites.isLoading}
              data-testid="af-site" {...errProps('af-site', errors.location_id)}>
              <option value="">{sites.isLoading ? 'Loading the sites…' : 'No site'}</option>
              {(sites.data || []).filter((s) => s.is_active !== false || String(s.id) === f.location_id)
                .map((s) => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
            </select>
            <FieldError id="af-site-error" text={errors.location_id} />
          </div>
        )}
        <div>
          <label htmlFor="af-condition" className="label">Condition</label>
          <select id="af-condition" className="input min-h-11 sm:min-h-0" value={f.condition} onChange={set('condition')} disabled={busy}
            data-testid="af-condition" {...errProps('af-condition', errors.condition)}>
            {CONDITION_KEYS.map((k) => <option key={k} value={k}>{conditionLabel(meta, k)}</option>)}
          </select>
          <FieldError id="af-condition-error" text={errors.condition} />
        </div>
        {input('purchase_date', <>Bought on {opt}</>, { input: { type: 'date', max: todayIso() } })}
        {input('cost', <>Cost {opt}</>, { input: { type: 'number', inputMode: 'decimal', min: 0, max: 100000000, step: 'any', dir: 'ltr' } },
          cat && <p className="text-xs text-slate-400 mt-1">{Number(cat.life_years) > 0 ? `Book value falls to 0 over ${cat.life_years} years.` : 'No book value for this kind.'}</p>)}
        {input('supplier', <>Supplier {opt}</>, { input: { maxLength: 120 } })}
        {input('invoice_no', <>Invoice number {opt}</>, { input: { maxLength: 60, dir: 'ltr' } })}
        {input('warranty_end', <>Warranty ends {opt}</>, { input: { type: 'date', min: f.purchase_date || undefined } })}
        {input('amc_end', <>AMC ends {opt}</>, { input: { type: 'date', min: f.purchase_date || undefined } })}
        <div className="sm:col-span-2">
          <label htmlFor="af-notes" className="label">Notes {opt}</label>
          <textarea id="af-notes" rows={2} className="input" maxLength={500} value={f.notes} onChange={set('notes')} disabled={busy}
            data-testid="af-notes" {...errProps('af-notes', errors.notes)} />
          <FieldError id="af-notes-error" text={errors.notes} />
        </div>
      </div>
      <FormError text={error} testid="af-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={cancel} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="af-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : editing ? 'Save' : 'Add to the Register'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── a row */

export function Holder({ h, isHR }) {
  if (!h) return null
  const name = isHR
    ? <Link to={`/employees/${h.id}`} className="font-medium text-slate-800 hover:text-brand-700 hover:underline">{h.name}</Link>
    : <span className="font-medium text-slate-800">{h.name}</span>
  return (
    <span className="break-words">
      {name}
      {h.employee_code && <span className="ms-1 font-mono text-slate-400" dir="ltr">#{h.employee_code}</span>}
      {h.is_active === false && <span className="ms-1.5 inline-flex items-center gap-0.5 font-semibold text-red-700"><UserX size={11} aria-hidden="true" /> has left</span>}
    </span>
  )
}

function AssetRow({ a, meta, sites, isHR, picked, onPick, extra }) {
  return (
    <li className="p-3 flex items-start gap-2" data-testid={`as-row-${a.id}`}>
      {onPick && (
        <label className="min-h-11 min-w-11 -my-2 -ms-2 flex items-center justify-center shrink-0 cursor-pointer">
          <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600" checked={picked} onChange={(e) => onPick(a.id, e.target.checked)}
            data-testid={`as-pick-${a.id}`} aria-label={`Choose ${a.tag} for labels`} />
        </label>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Link to={`/asset-register/${a.id}`} className="font-mono font-semibold text-brand-700 hover:underline min-h-11 sm:min-h-0 inline-flex items-center" dir="ltr"
            data-testid={`as-link-${a.id}`}>{a.tag}</Link>
          <span className="text-slate-900 break-words min-w-0">{a.name}</span>
          <span className="ms-auto"><AssetStatusBadge status={a.status} label={a.status_label} meta={meta} testid={`as-status-${a.id}`} /></span>
        </div>
        <p className="text-xs text-slate-500 mt-0.5 break-words">
          {[a.category?.name, a.serial && `S/N ${a.serial}`, a.location_id && siteName(sites, a.location_id)].filter(Boolean).join(' · ')}
        </p>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-slate-600">
          {a.holder && <span>With <Holder h={a.holder} isHR={isHR} />{a.assigned_at ? ` since ${fmtDay(a.assigned_at)}` : ''}</span>}
          {a.status === 'assigned' && !a.acknowledged_at && <span className="inline-flex items-center gap-1 font-medium text-amber-800"><Clock size={11} aria-hidden="true" /> Not confirmed yet</span>}
          <span>Book value <b className="tabular-nums text-slate-800" dir="ltr">{assetMoney(a.book_value, a.currency)}</b></span>
          {extra}
        </div>
      </div>
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── register */

const STATUS_FILTERS = [['in_stock,assigned,in_repair,lost', 'Not retired'], ['', 'Every status'], ...STATUS_KEYS.map((k) => [k, null])]

function Register({ meta, isHR, adding, setAdding }) {
  const sites = useSites(isHR || meta.manager)
  const [text, setText] = useState('')
  const q = useDebounced(text.trim())
  const [category, setCategory] = useState('')
  const [status, setStatus] = useState(STATUS_FILTERS[0][0])
  const [site, setSite] = useState('')
  const [soon, setSoon] = useState(false)
  const [picks, setPicks] = useState(() => new Set())
  const [printing, setPrinting] = useState(false)
  const [added, setAdded] = useState(null)
  const list = useQuery({
    queryKey: ['assets', { q, category, status, site, soon }],
    queryFn: () => api.get('/api/assets', {
      params: { q: q || undefined, category_id: category || undefined, status: status || undefined, location_id: site || undefined, soon: soon ? 1 : undefined },
    }).then((r) => ({ rows: r.data, total: Number(r.headers?.['x-total-count']) || r.data.length })),
    placeholderData: (prev) => prev,
  })
  const rows = list.data?.rows || []
  const total = list.data?.total || rows.length
  const chosen = rows.filter((a) => picks.has(a.id)).map((a) => a.id)
  const allPicked = rows.length > 0 && chosen.length === rows.length
  const pick = (id, on) => setPicks((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n })
  const pickAll = (on) => setPicks(on ? new Set(rows.map((a) => a.id)) : new Set())
  const filtered = q || category || site || soon || status !== STATUS_FILTERS[0][0]
  const print = async () => {
    if (!chosen.length) return
    setPrinting(true)
    const err = await downloadLabels(chosen)
    setPrinting(false)
    if (err) toast.error(err)
    else toast.success(`Labels for ${chosen.length} asset${chosen.length === 1 ? '' : 's'} downloaded. Print on A4.`)
  }
  const cats = meta.categories.filter((c) => c.manage)
  return (
    <div className="space-y-3">
      {adding && (
        <AssetForm meta={meta} isHR={isHR} onCancel={() => setAdding(false)}
          onDone={(a) => { setAdding(false); setAdded(a) }} />
      )}
      {added && !adding && (
        <p className="text-sm text-emerald-900 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 flex flex-wrap items-center gap-x-2 gap-y-1" role="status" data-testid="as-added">
          <CheckCircle2 size={15} className="shrink-0" aria-hidden="true" />
          <span>Added <b className="font-mono" dir="ltr">{added.tag}</b>.</span>
          <Link to={`/asset-register/${added.id}`} className="font-medium underline min-h-11 sm:min-h-0 inline-flex items-center" data-testid="as-added-link">Open it to hand it over</Link>
          <button type="button" className="ms-auto p-2 rounded-md hover:bg-emerald-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
            aria-label="Close" onClick={() => setAdded(null)}><X size={14} /></button>
        </p>
      )}
      <div className="card p-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end">
        <div className="sm:col-span-2 lg:col-span-1">
          <label htmlFor="as-search" className="label">Search</label>
          <div className="relative">
            <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" aria-hidden="true" />
            <input id="as-search" type="search" className="input ps-9 min-h-11 sm:min-h-0" value={text} onChange={(e) => setText(e.target.value)}
              placeholder="Tag, model, serial or person" data-testid="as-search" />
          </div>
        </div>
        <div>
          <label htmlFor="as-filter-category" className="label">Kind</label>
          <select id="as-filter-category" className="input min-h-11 sm:min-h-0" value={category} onChange={(e) => setCategory(e.target.value)} data-testid="as-filter-category">
            <option value="">Every kind</option>
            {cats.map((c) => <option key={c.id} value={String(c.id)}>{c.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="as-filter-status" className="label">Status</label>
          <select id="as-filter-status" className="input min-h-11 sm:min-h-0" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="as-filter-status">
            {STATUS_FILTERS.map(([k, l]) => <option key={k || 'all'} value={k}>{l || meta.statuses[k]}</option>)}
          </select>
        </div>
        {(sites.data || []).length > 0 && (
          <div>
            <label htmlFor="as-filter-site" className="label">Site</label>
            <select id="as-filter-site" className="input min-h-11 sm:min-h-0" value={site} onChange={(e) => setSite(e.target.value)} data-testid="as-filter-site">
              <option value="">Every site</option>
              {(sites.data || []).map((s) => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
            </select>
          </div>
        )}
        <label className="flex items-center gap-2.5 cursor-pointer min-h-11 sm:col-span-2 lg:col-span-4">
          <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600" checked={soon} onChange={(e) => setSoon(e.target.checked)}
            data-testid="as-filter-soon" />
          <span className="text-sm text-slate-800">Only warranty or AMC ending within 30 days</span>
        </label>
      </div>

      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the register" testId="as-load-error" />
      ) : !rows.length ? (
        <Empty icon={Package} text={filtered ? 'No Assets Match' : 'The Register Is Empty'}
          sub={filtered ? 'Try other filters.' : 'Add the first asset, or import a list from Excel.'} testid="as-empty" />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 cursor-pointer min-h-11 me-auto">
              <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600" checked={allPicked} onChange={(e) => pickAll(e.target.checked)}
                data-testid="as-pick-all" />
              <span className="text-sm text-slate-700">
                {rows.length} asset{rows.length === 1 ? '' : 's'}{chosen.length ? ` · ${chosen.length} chosen` : ' · tick to print labels'}
              </span>
            </label>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" disabled={!chosen.length || printing}
              onClick={print} data-testid="as-print">
              {printing ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Printer size={15} aria-hidden="true" />}
              {' '}Print Labels{chosen.length ? ` (${chosen.length})` : ''}
            </button>
          </div>
          <ul className={`card divide-y divide-slate-100 ${list.isFetching ? 'opacity-70' : ''}`} data-testid="as-list">
            {rows.map((a) => <AssetRow key={a.id} a={a} meta={meta} sites={sites.data} isHR={isHR} picked={picks.has(a.id)} onPick={pick} />)}
          </ul>
          {total > rows.length && <p className="text-xs text-slate-500" role="status" data-testid="as-showing">Showing {num(rows.length)} of {num(total)}. Narrow the search to see the rest.</p>}
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── alerts */

const ALERTS = [
  ['warranty', 'Warranty Ends Within 30 Days', ShieldAlert, (a) => `Warranty ends ${fmtDay(a.warranty_end)}`],
  ['amc', 'AMC Ends Within 30 Days', Wrench, (a) => `AMC ends ${fmtDay(a.amc_end)}`],
  ['leavers', 'Held by People Who Have Left', UserX, () => 'Take it back or set the exit charge'],
  ['unacknowledged', 'Not Confirmed by the Person (Over 2 Days)', Clock, (a) => (a.assigned_at ? `Handed over ${fmtDay(a.assigned_at)}` : '')],
]

function Alerts({ meta, isHR }) {
  const q = useQuery({ queryKey: ['asset-alerts'], queryFn: () => api.get('/api/assets/alerts').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the alerts" testId="as-alerts-error" />
  const d = q.data || {}
  const total = ALERTS.reduce((n, [k]) => n + (d[k] || []).length, 0)
  if (!total) return <Empty text="Nothing Needs Attention" sub="Warranty and AMC endings, leavers' assets and unconfirmed hand-overs show up here." testid="as-alerts-empty" />
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start" data-testid="as-alerts">
      {ALERTS.map(([k, title, Icon, sub]) => {
        const rows = d[k] || []
        return (
          <section key={k} className="space-y-2 min-w-0" aria-labelledby={`as-al-${k}`} data-testid={`as-alerts-${k}`}>
            <h2 id={`as-al-${k}`} className="section-title mb-0 flex items-center gap-2">
              <Icon size={16} className="text-brand-600" aria-hidden="true" /> {title}
              <span className="text-sm font-normal text-slate-500">({rows.length})</span>
            </h2>
            {!rows.length ? <p className="text-sm text-slate-500 card p-3">None.</p> : (
              <ul className="card divide-y divide-slate-100">
                {rows.map((a) => <AssetRow key={a.id} a={a} meta={meta} isHR={isHR} extra={<span className="font-medium text-slate-800">{sub(a)}</span>} />)}
              </ul>
            )}
          </section>
        )
      })}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── reports */

function Reports({ meta, isHR }) {
  const q = useQuery({ queryKey: ['asset-report'], queryFn: () => api.get('/api/assets/report').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the report" testId="as-report-error" />
  const d = q.data || {}
  const cats = d.categories || []
  const holders = d.holders || []
  const totals = d.totals?.length ? d.totals : [{ currency: d.currency, book_value: d.book_value }]
  if (!d.total) return <Empty icon={BarChart3} text="No Assets Yet" sub="The report fills in as you add assets." testid="as-report-empty" />
  const th = 'px-3 py-2 text-start font-medium whitespace-nowrap'
  const td = 'px-3 py-2 text-end tabular-nums'
  return (
    <div className="space-y-4" data-testid="as-report">
      <div className="grid grid-cols-2 gap-3 max-w-md">
        <div className="card p-3"><p className="text-xs text-slate-500">Assets</p><p className="text-2xl font-semibold text-slate-900 tabular-nums" data-testid="as-report-total">{num(d.total)}</p></div>
        <div className="card p-3"><p className="text-xs text-slate-500">Book Value (In Use)</p>
          <div data-testid="as-report-value">
            {totals.map((t) => <p key={t.currency || 'one'} className={`${totals.length > 1 ? 'text-lg' : 'text-2xl'} font-semibold text-slate-900 tabular-nums break-all`} dir="ltr">{assetMoney(t.book_value, t.currency)}</p>)}
          </div>
        </div>
      </div>
      <section className="space-y-2" aria-labelledby="as-rep-cat">
        <h2 id="as-rep-cat" className="section-title mb-0">By Kind</h2>
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm" data-testid="as-report-categories">
            <thead className="bg-slate-50 text-xs text-slate-500">
              <tr>
                <th className={th}>Kind</th><th className={`${th} text-end`}>Total</th>
                {STATUS_KEYS.map((k) => <th key={k} className={`${th} text-end`}>{meta.statuses[k]}</th>)}
                <th className={`${th} text-end`}>Cost</th><th className={`${th} text-end`}>Book Value</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {cats.map((r) => (
                <tr key={`${r.category}-${r.currency || ''}`}>
                  <td className="px-3 py-2 font-medium text-slate-900 whitespace-nowrap">{r.category}</td>
                  <td className={td}>{r.total}</td>
                  {STATUS_KEYS.map((k) => <td key={k} className={td}>{r[k] || 0}</td>)}
                  <td className={td} dir="ltr">{assetMoney(r.cost, r.currency || d.currency)}</td>
                  <td className={td} dir="ltr">{assetMoney(r.book_value, r.currency || d.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-slate-500">Cost and book value count the assets still in use (not retired or lost), per currency.</p>
      </section>
      <section className="space-y-2" aria-labelledby="as-rep-holders">
        <h2 id="as-rep-holders" className="section-title mb-0">Who Holds the Most</h2>
        {!holders.length ? <p className="text-sm text-slate-500 card p-3">Nothing is handed over yet.</p> : (
          <ul className="card divide-y divide-slate-100" data-testid="as-report-holders">
            {holders.slice(0, 50).map((h) => (
              <li key={`${h.person?.id}-${h.currency || ''}`} className="p-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <span className="me-auto min-w-0"><Holder h={h.person} isHR={isHR} /></span>
                <span className="text-slate-700">{h.count} item{h.count === 1 ? '' : 's'}</span>
                <span className="text-slate-700">Book value <b className="tabular-nums" dir="ltr">{assetMoney(h.book_value, h.currency || d.currency)}</b></span>
                {h.person?.id && isHR && (
                  <Link to={`/employees/${h.person.id}`} className="text-brand-700 hover:underline min-h-11 sm:min-h-0 inline-flex items-center">See Their Assets</Link>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── categories (HR) */

const CAT_FIELDS = [['name', 'acf-name'], ['prefix', 'acf-prefix'], ['life_years', 'acf-life'], ['owners', 'acf-owners-search']]
const catId = Object.fromEntries(CAT_FIELDS)

function CategoryForm({ cat, people, onClose }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => ({
    name: cat?.name || '', prefix: cat?.prefix || '', life_years: cat ? String(cat.life_years ?? '') : '3',
    owners: (cat?.owners || []).map(Number), is_active: cat ? cat.is_active !== false : true,
  }))
  const [start] = useState(() => JSON.stringify(f))
  const close = () => { if (confirmDiscard(JSON.stringify(f) !== start)) onClose() }
  const [find, setFind] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const firstRef = useRef(null)
  useEffect(() => { firstRef.current?.focus() }, [])
  const set = (k) => (e) => { const v = e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const focusErr = (errs) => { const k = CAT_FIELDS.find(([key]) => errs[key])?.[0]; if (k) document.getElementById(catId[k])?.focus() }
  const save = useMutation({
    mutationFn: (body) => (cat ? api.put(`/api/assets/categories/${cat.id}`, body) : api.post('/api/assets/categories', body)).then((r) => r.data),
    onSuccess: () => {
      for (const key of [['asset-meta'], ['assets'], ['asset-report']]) qc.invalidateQueries({ queryKey: key })
      toast.success(cat ? 'Saved' : 'Category added')
      onClose()
    },
    onError: (e) => {
      const r = splitErrors(e, Object.keys(catId), 'Could not save the category')
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      setTimeout(() => focusErr(r.fields), 0)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { name: { max: 60, name: true } })
    if (f.name.trim().length < 2) errs.name = 'A name, e.g. Laptop'
    if (!/^[A-Za-z0-9]{2,8}$/.test(f.prefix.trim())) errs.prefix = '2 to 8 letters or digits, e.g. LAP'
    const life = Number(f.life_years)
    if (f.life_years === '' || !Number.isFinite(life) || life < 0 || life > 50) errs.life_years = 'Years, 0 to 50 (0: no book value)'
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusErr(errs); return }
    save.mutate({ name: f.name.trim(), prefix: f.prefix.trim().toUpperCase(), life_years: life, owners: f.owners, is_active: f.is_active })
  }
  const byId = useMemo(() => Object.fromEntries((people || []).map((p) => [Number(p.id), p])), [people])
  const needle = find.trim().toLowerCase()
  const shown = (people || []).filter((p) => !needle || `${p.name} ${p.employee_code || ''} ${p.department || ''}`.toLowerCase().includes(needle)).slice(0, 60)
  const toggle = (pid, on) => setF((o) => ({ ...o, owners: on ? [...new Set([...o.owners, pid])] : o.owners.filter((x) => x !== pid) }))
  const busy = save.isPending
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="asc-form" aria-labelledby="acf-title">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 id="acf-title" className="section-title mb-0 [overflow-wrap:anywhere]">{cat ? `Edit ${cat.name}` : 'Add a Category'}</h2>
          <p className="text-xs text-slate-500 mt-0.5">Owners (e.g. IT for laptops, Admin for cards) manage these assets. HR always can.</p>
        </div>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
          aria-label="Close the form" onClick={close}><X size={16} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label htmlFor="acf-name" className="label label-req">Name</label>
          <input id="acf-name" ref={firstRef} className="input min-h-11 sm:min-h-0" maxLength={60} value={f.name} onChange={set('name')} disabled={busy}
            {...errProps('acf-name', errors.name)} />
          <FieldError id="acf-name-error" text={errors.name} />
        </div>
        <div>
          <label htmlFor="acf-prefix" className="label label-req">Tag prefix</label>
          <input id="acf-prefix" className="input min-h-11 sm:min-h-0 uppercase" maxLength={8} dir="ltr" value={f.prefix} onChange={set('prefix')} disabled={busy}
            placeholder="e.g. LAP" {...errProps('acf-prefix', errors.prefix)} />
          <FieldError id="acf-prefix-error" text={errors.prefix} />
          {!errors.prefix && <p className="text-xs text-slate-400 mt-1">Tags become {(f.prefix.trim() || 'LAP').toUpperCase()}-0001, -0002, …</p>}
        </div>
        <div>
          <label htmlFor="acf-life" className="label label-req">Life in years</label>
          <input id="acf-life" type="number" inputMode="decimal" min={0} max={50} step="any" dir="ltr" className="input min-h-11 sm:min-h-0" value={f.life_years}
            onChange={set('life_years')} disabled={busy} {...errProps('acf-life', errors.life_years)} />
          <FieldError id="acf-life-error" text={errors.life_years} />
          {!errors.life_years && <p className="text-xs text-slate-400 mt-1">For the book value. 0: no book value (cards, SIMs).</p>}
        </div>
      </div>
      <fieldset className="space-y-2">
        <legend className="label">Owners</legend>
        {f.owners.length > 0 ? (
          <ul className="flex flex-wrap gap-1.5" data-testid="acf-owners">
            {f.owners.map((pid) => (
              <li key={pid} className="inline-flex items-center gap-1 rounded-full bg-brand-50 text-brand-800 ps-2.5 text-xs font-medium">
                {byId[pid] ? personText(byId[pid]) : `#${pid}`}
                <button type="button" className="p-1.5 rounded-full hover:bg-brand-100 min-h-9 min-w-9 inline-flex items-center justify-center"
                  aria-label={`Remove ${byId[pid]?.name || pid}`} onClick={() => toggle(pid, false)} disabled={busy}><X size={12} /></button>
              </li>
            ))}
          </ul>
        ) : <p className="text-xs text-slate-500">No owners: only HR manages these.</p>}
        <label htmlFor="acf-owners-search" className="sr-only">Find people to add as owners</label>
        <input id="acf-owners-search" type="search" className="input min-h-11 sm:min-h-0" value={find} onChange={(e) => setFind(e.target.value)}
          placeholder="Find a person by name or code" {...errProps('acf-owners-search', errors.owners)} />
        <FieldError id="acf-owners-search-error" text={errors.owners} />
        <ul className="relative max-h-56 overflow-auto rounded-lg border border-slate-200 divide-y divide-slate-100" aria-label="People">
          {shown.map((p) => (
            <li key={p.id}>
              <label className="flex items-center gap-2.5 px-3 py-2 min-h-11 cursor-pointer hover:bg-slate-50">
                <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600" checked={f.owners.includes(Number(p.id))}
                  onChange={(e) => toggle(Number(p.id), e.target.checked)} disabled={busy} data-testid={`acf-owner-${p.id}`} />
                <span className="text-sm text-slate-800 min-w-0 break-words">{personText(p)}{p.department ? <span className="text-slate-500"> · {p.department}</span> : ''}</span>
              </label>
            </li>
          ))}
          {!shown.length && <li className="px-3 py-2 text-sm text-slate-500">No one matches.</li>}
        </ul>
      </fieldset>
      <label className="flex items-center gap-2.5 cursor-pointer min-h-11">
        <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600" checked={f.is_active} disabled={busy}
          onChange={(e) => setF((o) => ({ ...o, is_active: e.target.checked }))} data-testid="acf-active" />
        <span className="text-sm text-slate-800">In use (new assets can be added to it)</span>
      </label>
      <FormError text={error} testid="acf-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="acf-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function Categories({ meta }) {
  const [editor, setEditor] = useState(null)        // { cat | null, seq }
  const peopleQ = usePeople(true)
  const people = (peopleQ.data || []).filter((p) => p.is_active !== false)
  const names = useMemo(() => Object.fromEntries((peopleQ.data || []).map((p) => [Number(p.id), p.name])), [peopleQ.data])
  const open = (cat) => setEditor((e) => ({ cat, seq: (e?.seq || 0) + 1 }))
  const rows = meta.categories
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500 max-w-2xl">The kinds of asset, their tag prefix, how many years they last (for the book value), and who manages them.</p>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={() => open(null)} data-testid="asc-new">
          <Plus size={15} aria-hidden="true" /> Add a Category
        </button>
      </div>
      {editor && <CategoryForm key={`${editor.cat?.id || 'new'}-${editor.seq}`} cat={editor.cat} people={people} onClose={() => setEditor(null)} />}
      {meta.query.isLoading ? <LoadingSpinner /> : !rows.length ? <Empty icon={Tags} text="No Categories Yet" sub="Add the kinds of asset you keep, e.g. Laptop or Phone." /> : (
        <ul className="card divide-y divide-slate-100" data-testid="asc-list">
          {rows.map((c) => (
            <li key={c.id} className="p-3 flex flex-col sm:flex-row sm:items-start gap-2" data-testid={`asc-${c.id}`}>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-medium text-slate-900 break-words">{c.name}</span>
                  <span className="px-2 py-0.5 rounded bg-slate-100 font-mono text-[11px] text-slate-700" dir="ltr">{c.prefix}</span>
                  {!c.is_active && <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-600">Not in use</span>}
                </div>
                <p className="text-xs text-slate-700 mt-1">{Number(c.life_years) > 0 ? `Lasts ${c.life_years} years` : 'No book value'}</p>
                <p className="text-xs text-slate-600 mt-0.5 break-words">
                  {(c.owners || []).length ? `Owners: ${c.owners.map((i) => names[Number(i)] || `#${i}`).join(', ')}` : 'No owners: HR manages them'}
                </p>
              </div>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm shrink-0" onClick={() => open(c)}
                data-testid={`asc-edit-${c.id}`} aria-label={`Edit ${c.name}`}><Pencil size={14} aria-hidden="true" /> Edit</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function Assets() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const meta = useAssetMeta()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(params.get('add') === '1')
  const tabs = [
    ['register', 'Register', ListChecks], ['alerts', 'Alerts', BellRing], ['reports', 'Reports', BarChart3],
    ...(isHR ? [['categories', 'Categories', Tags]] : []),
  ]
  const asked = params.get('tab')
  const tab = tabs.some(([k]) => k === asked) ? asked : 'register'
  const setTab = (k) => setParams(k === 'register' ? {} : { tab: k })

  if (meta.query.isLoading) return <LoadingSpinner />
  if (meta.query.isError) {
    return <LoadError error={meta.query.error} onRetry={meta.query.refetch} retrying={meta.query.isFetching} fallback="Could not load the assets" testId="assets-load-error" />
  }
  if (!meta.manager) {
    return (
      <div className="card p-8 text-center max-w-lg mx-auto" data-testid="assets-denied">
        <Boxes size={28} className="mx-auto text-slate-300" aria-hidden="true" />
        <p className="mt-2 font-medium text-slate-900">Only for the People Who Manage Assets</p>
        <p className="text-sm text-slate-500">HR, IT or Admin keep the register. To see what you hold, open My assets.</p>
        <Link to="/my-assets" className="btn-primary min-h-11 sm:min-h-0 justify-center mt-3"><Package size={15} aria-hidden="true" /> My Assets</Link>
      </div>
    )
  }

  return (
    <div className="space-y-4" data-testid="assets-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><Boxes size={22} className="text-brand-600" aria-hidden="true" /> Assets</h1>
          <p className="text-sm text-slate-500 mt-0.5">Laptops, phones, tools, cards: who has what, since when, and what it is worth now.</p>
        </div>
        <div className="grid grid-cols-1 sm:flex gap-2 w-full sm:w-auto">
          {isHR && (
            <Link to="/employees/import?tab=assets" className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="as-import">
              <FileSpreadsheet size={15} aria-hidden="true" /> Import from Excel
            </Link>
          )}
          <Link to="/my-assets" className="btn-secondary min-h-11 sm:min-h-0 justify-center"><Package size={15} aria-hidden="true" /> My Assets</Link>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" aria-expanded={adding}
            onClick={() => { setAdding((v) => !v); if (tab !== 'register') setTab('register') }} data-testid="as-add">
            <Plus size={15} aria-hidden="true" /> Add Asset
          </button>
        </div>
      </div>

      <div className="flex sm:gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden whitespace-nowrap" role="tablist" aria-label="Assets">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`as-tab-${key}`} onClick={() => setTab(key)}
            className={`flex items-center gap-1.5 px-2.5 sm:px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap shrink-0 ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} className="hidden sm:block" aria-hidden="true" /> {label}
          </button>
        ))}
      </div>

      {tab === 'register' && <Register meta={meta} isHR={isHR} adding={adding} setAdding={setAdding} />}
      {tab === 'alerts' && <Alerts meta={meta} isHR={isHR} />}
      {tab === 'reports' && <Reports meta={meta} isHR={isHR} />}
      {tab === 'categories' && isHR && <Categories meta={meta} />}
    </div>
  )
}
