import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeft, Receipt, Plus, Pencil, Trash2, Camera, Upload, Eye, Loader2, Send, X, Check, AlertTriangle, Plane, Undo2, Ban, Paperclip,
  CheckCircle2, Info,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkForm, confirmDiscard, focusFirstError } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'
import { money } from '../services/money'
import { FieldKmHint } from '../components/fieldCommon'   // 34 I1: the day's km from the GPS trail
import { FieldError, errProps, fmtDay, fmtWhen, todayIso } from '../components/journeyCommon'
import {
  useExpenseMeta, useExpenseRefresh, ClaimStatusBadge, categoryLabel, splitErrors, problemMessages, FormError, fmtMoney, payText,
  receiptProblem, fetchReceipt, blobError, ReceiptViewer, CATEGORY_KEYS, ScanBill, BillRead, BillChecks,
} from '../components/expenseCommon'
import { Modal } from '../components/salaryCommon'
import { ConfirmDialog } from '../components/hiringCommon'
import { RouteSteps, stepText } from '../components/approvalSteps'
import { useI18n } from '../i18n'

/* Phase 14 A: one expense claim, /expenses/claims/:id.
 *   the person (a draft): add / edit / delete lines, a receipt per line (a photo or a PDF), the policy's
 *     hints and flags, "Send for approval"; sent back: the reason and "Edit and send again"; cancel
 *   the manager (can.manager_decide): approve, or send back with a reason
 *   HR / Finance (can.hr_decide): approve (cutting a line's amount with a reason), or send back
 *   after approval: approved, set against the travel advance, to be paid, now (a payment batch) or with the salary
 * The server checks every rule again; `can` says what this viewer may do. */

function useApply(id) {
  const qc = useQueryClient()
  const refresh = useExpenseRefresh()
  return (claim) => {
    if (claim?.id) qc.setQueryData(['expense-claim', String(id)], claim)
    refresh()
  }
}

// "Limit ₹1,000 a day", "Receipt needed above ₹500"
function policyHints(policy, cat, t) {
  if (!policy || !cat) return []
  const c = policy.categories?.[cat] || {}
  const cur = policy.currency
  const hard = c.mode === 'block' ? t('exp.hint.hard') : ''
  const out = []
  if (cat === 'mileage') {
    const r = policy.km_rates || {}
    out.push(t('exp.hint.paid', { what: [r.car ? t('exp.hint.km_car', { amt: money(r.car, cur) }) : '', r.two_wheeler ? t('exp.hint.km_bike', { amt: money(r.two_wheeler, cur) }) : ''].filter(Boolean).join(', ') || t('exp.hint.km_rate') }))
  }
  if (c.limit_per_day) out.push(t('exp.hint.day', { amt: money(c.limit_per_day, cur), hard }))
  if (c.limit_per_claim) out.push(t('exp.hint.claim', { amt: money(c.limit_per_claim, cur), hard }))
  if (cat !== 'mileage' && policy.receipt_above != null) {
    out.push(Number(policy.receipt_above) > 0 ? t('exp.hint.receipt_above', { amt: money(policy.receipt_above, cur) }) : t('exp.hint.receipt'))
  }
  return out
}

/* ─────────────────────────────────────────────────────────────── the line form */

const LINE_IDS = {
  date: 'el-date', category: 'el-category', description: 'el-description', merchant: 'el-merchant', amount: 'el-amount',
  currency: 'el-currency', rate: 'el-rate', km: 'el-km', vehicle: 'el-vehicle', days: 'el-days',
}
const LINE_ORDER = Object.keys(LINE_IDS)
const MAX_AMOUNT = 10_000_000      // the server's ranges (services/expenses.py _line_values)
const MAX_RATE = 100_000
const KNOWN_CURRENCIES = (() => { try { return new Set(Intl.supportedValuesOf('currency')) } catch { return null } })()
const addDays = (iso, n) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10) }

function LineForm({ c, meta, line, onDone }) {
  const { t } = useI18n()
  const apply = useApply(c.id)
  const policy = c.policy
  const today = todayIso()
  const [f, setF] = useState(() => ({
    date: line?.date || today, category: line?.category || '', description: line?.description || '', merchant: line?.merchant || '',
    amount: line && line.category !== 'mileage' && Number(line.amount) > 0 ? String(line.amount) : '', currency: line?.currency || c.currency,
    rate: line && line.currency !== c.currency ? String(line.rate ?? '') : '', km: line?.km != null ? String(line.km) : '',
    vehicle: line?.vehicle || 'car', days: line?.days ? String(line.days) : '1',
  }))
  const [start] = useState(() => JSON.stringify(f))
  const close = () => { if (confirmDiscard(JSON.stringify(f) !== start)) onDone(null) }
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const firstRef = useRef(null)
  useEffect(() => { firstRef.current?.focus() }, [])
  const set = (k) => (e) => { const v = e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const mileage = f.category === 'mileage'
  const perDay = !mileage && !!policy?.categories?.[f.category]?.limit_per_day   // a hotel for 4 nights on one line
  const cur = (f.currency || '').trim().toUpperCase()
  const foreign = !mileage && cur && cur !== c.currency
  const kmRate = Number(policy?.km_rates?.[f.vehicle]) || 0
  const kmAmount = mileage && Number(f.km) > 0 ? Math.round(Number(f.km) * kmRate * 100) / 100 : null
  const base = foreign && Number(f.amount) > 0 && Number(f.rate) > 0 ? Math.round(Number(f.amount) * Number(f.rate) * 100) / 100 : null
  const cats = CATEGORY_KEYS.filter((k) => !policy || policy.categories?.[k]?.enabled !== false || k === line?.category)
  const save = useMutation({
    mutationFn: (body) => (line ? api.put(`/api/expenses/claims/${c.id}/lines/${line.id}`, body) : api.post(`/api/expenses/claims/${c.id}/lines`, body)).then((r) => r.data),
    onSuccess: (data) => { apply(data?.claim); toast.success(line ? t('exp.changed') : t('exp.added')); onDone(data?.line) },
    onError: (e) => {
      const r = splitErrors(e, LINE_ORDER, t('exp.err.save'))
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { description: { max: 300 }, merchant: { max: 120 } })
    if (!f.date) errs.date = t('exp.v.date')
    else if (f.date > today) errs.date = t('exp.v.future')
    else if (f.date < addDays(today, -366)) errs.date = t('exp.v.old')
    if (!f.category) errs.category = t('exp.v.category')
    const nDays = Number(f.days || 1)
    if (perDay && (!Number.isInteger(nDays) || nDays < 1 || nDays > 60)) errs.days = t('exp.v.days')
    else if (perDay && f.date && nDays > 1 && addDays(f.date, nDays - 1) > today) errs.days = t('exp.v.days_future')
    if (f.description.trim().length < 2) errs.description = t('exp.v.what')
    if (mileage) {
      const km = Number(f.km)
      if (!f.km || !Number.isFinite(km) || km < 0.1 || km > 5000) errs.km = t('exp.v.km')
      if (!kmRate) errs.vehicle = t('exp.no_rate')
    } else {
      const a = Number(f.amount)
      if (!f.amount) errs.amount = t('exp.v.amount')
      else if (!Number.isFinite(a) || a <= 0) errs.amount = t('exp.v.above0')
      else if (a > MAX_AMOUNT) errs.amount = t('exp.v.max_amount')
      if (!/^[A-Z]{3}$/.test(cur)) errs.currency = t('exp.v.cur')
      else if (foreign && KNOWN_CURRENCIES && !KNOWN_CURRENCIES.has(cur)) errs.currency = t('exp.v.cur_bad')
      else if (foreign && !(Number(f.rate) > 0)) errs.rate = t('exp.v.rate', { base: c.currency, cur })
      else if (foreign && Number(f.rate) > MAX_RATE) errs.rate = t('exp.v.max_rate')
      else if (base != null && base > MAX_AMOUNT) errs.rate = t('exp.v.rate_big', { base: c.currency })
    }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const body = { date: f.date, category: f.category, description: f.description.trim(), merchant: f.merchant.trim() || null }
    if (mileage) Object.assign(body, { km: Number(f.km), vehicle: f.vehicle })
    else Object.assign(body, { days: perDay ? Number(f.days || 1) : 1, amount: Number(f.amount), currency: cur, ...(foreign ? { rate: Number(f.rate) } : {}) })
    save.mutate(body)
  }
  const hints = policyHints(policy, f.category, t)
  const busy = save.isPending
  const baseText = t('exp.base', { base: c.currency }).split('{amt}')
  return (
    <form className="rounded-lg border border-brand-200 bg-brand-50/30 p-3 sm:p-4 space-y-3" onSubmit={submit} noValidate data-testid="el-form"
      aria-labelledby="el-form-title">
      <div className="flex items-start justify-between gap-2">
        <h3 id="el-form-title" className="text-sm font-semibold text-slate-900">{line ? t('exp.form.change') : t('exp.form.add')}</h3>
        <button type="button" className="p-2 -m-1 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"
          aria-label={t('exp.form.close')} onClick={close}><X size={16} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="el-date" className="label label-req">{t('common.date')}</label>
          <input id="el-date" ref={firstRef} type="date" className="input min-h-11 sm:min-h-0" min={addDays(today, -366)} max={today} value={f.date} onChange={set('date')} disabled={busy}
            {...errProps('el-date', errors.date)} />
          <FieldError id="el-date-error" text={errors.date} />
        </div>
        <div>
          <label htmlFor="el-category" className="label label-req">{t('exp.category')}</label>
          <select id="el-category" className="input min-h-11 sm:min-h-0" value={f.category} onChange={set('category')} disabled={busy}
            {...errProps('el-category', errors.category)} aria-describedby={errors.category ? 'el-category-error' : hints.length ? 'el-category-hint' : undefined}>
            <option value="">{t('exp.choose')}</option>
            {cats.map((k) => <option key={k} value={k}>{categoryLabel(meta, k)}</option>)}
          </select>
          <FieldError id="el-category-error" text={errors.category} />
          {hints.length > 0 && (
            <p id="el-category-hint" className="text-xs text-slate-600 mt-1 flex items-start gap-1" data-testid="el-policy-hint">
              <Info size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> <span>{hints.join(' · ')}</span>
            </p>
          )}
        </div>
        <div className="sm:col-span-2">
          <label htmlFor="el-description" className="label label-req">{t('exp.what')}</label>
          <input id="el-description" className="input min-h-11 sm:min-h-0" maxLength={300} value={f.description} onChange={set('description')} disabled={busy}
            placeholder={mileage ? t('exp.ph.km') : t('exp.ph.what')} {...errProps('el-description', errors.description)} />
          <FieldError id="el-description-error" text={errors.description} />
        </div>
        <div className="sm:col-span-2">
          <label htmlFor="el-merchant" className="label">{t('exp.merchant')} <span className="font-normal text-slate-400">{t('exp.optional')}</span></label>
          <input id="el-merchant" className="input min-h-11 sm:min-h-0" maxLength={120} value={f.merchant} onChange={set('merchant')} disabled={busy}
            {...errProps('el-merchant', errors.merchant)} />
          <FieldError id="el-merchant-error" text={errors.merchant} />
        </div>
        {perDay && (
          <div>
            <label htmlFor="el-days" className="label label-req">{t('exp.days')} <span className="font-normal text-slate-400">{t('exp.days_first')}</span></label>
            <input id="el-days" type="number" inputMode="numeric" min={1} max={60} step={1} dir="ltr" className="input min-h-11 sm:min-h-0" value={f.days}
              onChange={set('days')} disabled={busy} {...errProps('el-days', errors.days)} />
            <FieldError id="el-days-error" text={errors.days} />
          </div>
        )}
        {mileage ? (
          <>
            <div>
              <label htmlFor="el-km" className="label label-req">{t('exp.km')}</label>
              <input id="el-km" type="number" inputMode="decimal" min={0.1} max={5000} step="any" dir="ltr" className="input min-h-11 sm:min-h-0" value={f.km}
                onChange={set('km')} disabled={busy} {...errProps('el-km', errors.km)} />
              <FieldError id="el-km-error" text={errors.km} />
            </div>
            <div>
              <label htmlFor="el-vehicle" className="label label-req">{t('exp.vehicle')}</label>
              <select id="el-vehicle" className="input min-h-11 sm:min-h-0" value={f.vehicle} onChange={set('vehicle')} disabled={busy} {...errProps('el-vehicle', errors.vehicle)}>
                {Object.entries(meta.vehicles).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
              <FieldError id="el-vehicle-error" text={errors.vehicle} />
            </div>
            <p className="sm:col-span-2 text-sm text-slate-700" data-testid="el-km-amount" aria-live="polite">
              {kmRate ? <>{f.km || 0} km × {money(kmRate, c.currency)} = <b className="tabular-nums" dir="ltr">{kmAmount != null ? money(kmAmount, c.currency) : '—'}</b></>
                : `${t('exp.no_rate')}.`}
            </p>
            {!line && <FieldKmHint day={f.date} onUse={(km, vehicle) => setF((o) => ({ ...o, km: String(km), vehicle: vehicle || o.vehicle }))} />}
          </>
        ) : (
          <>
            <div>
              <label htmlFor="el-amount" className="label label-req">{t('exp.amount')}</label>
              <input id="el-amount" type="number" inputMode="decimal" min={0.01} max={MAX_AMOUNT} step="any" dir="ltr" className="input min-h-11 sm:min-h-0" value={f.amount}
                onChange={set('amount')} disabled={busy} {...errProps('el-amount', errors.amount)} />
              <FieldError id="el-amount-error" text={errors.amount} />
            </div>
            <div>
              <label htmlFor="el-currency" className="label label-req">{t('exp.currency')}</label>
              <input id="el-currency" className="input min-h-11 sm:min-h-0 uppercase" maxLength={3} dir="ltr" autoCapitalize="characters" value={f.currency}
                onChange={(e) => { const v = e.target.value.toUpperCase(); setF((o) => ({ ...o, currency: v })); setErrors((er) => ({ ...er, currency: undefined, rate: undefined })) }}
                disabled={busy} {...errProps('el-currency', errors.currency)} />
              <FieldError id="el-currency-error" text={errors.currency} />
              {!foreign && <p className="text-xs text-slate-400 mt-1">{t('exp.cur_hint')}</p>}
            </div>
            {foreign && (
              <div className="sm:col-span-2">
                <label htmlFor="el-rate" className="label label-req">{t('exp.rate', { cur, base: c.currency })}</label>
                <input id="el-rate" type="number" inputMode="decimal" min={0} max={MAX_RATE} step="any" dir="ltr" className="input min-h-11 sm:min-h-0 sm:max-w-xs" value={f.rate}
                  placeholder={`1 ${cur} = ? ${c.currency}`} onChange={set('rate')} disabled={busy} {...errProps('el-rate', errors.rate)} />
                <FieldError id="el-rate-error" text={errors.rate} />
                <p className="text-xs text-slate-600 mt-1" data-testid="el-base" aria-live="polite">
                  {base != null ? <>{baseText[0]}<b className="tabular-nums" dir="ltr">{money(base, c.currency)}</b>{baseText[1]}</> : t('exp.base_hint')}
                </p>
              </div>
            )}
          </>
        )}
      </div>
      <FormError text={error} testid="el-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}>{t('common.cancel')}</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="el-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {busy ? t('exp.saving') : line ? t('exp.save_change') : t('exp.add_btn')}
        </button>
      </div>
      {!line && <p className="text-xs text-slate-500">{t('exp.after_add')}</p>}
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── a line */

function ReceiptPick({ c, ln }) {
  const { t } = useI18n()
  const apply = useApply(c.id)
  const [err, setErr] = useState('')
  const up = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file, file.name || 'receipt')
      return api.post(`/api/expenses/claims/${c.id}/lines/${ln.id}/receipt`, fd).then((r) => r.data)
    },
    onSuccess: (data) => { apply(data?.claim); setErr(''); toast.success(t('exp.r.attached')) },
    onError: (e) => { const msg = errorText(e, t('exp.r.err_attach')); setErr(msg); toast.error(msg) },
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/expenses/claims/${c.id}/lines/${ln.id}/receipt`).then((r) => r.data),
    onSuccess: (data) => { apply(data?.claim); setErr(''); toast.success(t('exp.r.removed')) },
    onError: (e) => { const msg = errorText(e, t('exp.r.err_remove')); setErr(msg); toast.error(msg) },
  })
  const pick = (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''                                     // the same file can be picked again
    if (!file) return
    const bad = receiptProblem(file)
    if (bad) { setErr(bad); return }
    setErr('')
    up.mutate(file)
  }
  const busy = up.isPending || del.isPending
  const what = ln.description || t('exp.r.this')
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-2">
        <input id={`line-receipt-camera-${ln.id}`} type="file" accept="image/*" capture="environment" className="sr-only peer/cam" onChange={pick} disabled={busy}
          data-testid={`line-receipt-camera-${ln.id}`} aria-label={t('exp.r.photo_aria', { what })} />
        <label htmlFor={`line-receipt-camera-${ln.id}`}
          className={`btn-secondary sm:hidden min-h-11 justify-center cursor-pointer text-sm peer-focus-visible/cam:ring-2 peer-focus-visible/cam:ring-brand-500 ${busy ? 'opacity-60 pointer-events-none' : ''}`}>
          <Camera size={15} aria-hidden="true" /> {t('exp.r.take')}
        </label>
        <input id={`line-receipt-input-${ln.id}`} type="file" accept="image/*,application/pdf" className="sr-only peer/file" onChange={pick} disabled={busy}
          data-testid={`line-receipt-input-${ln.id}`} aria-label={t(ln.receipt ? 'exp.r.replace_aria' : 'exp.r.attach_aria', { what })} />
        <label htmlFor={`line-receipt-input-${ln.id}`}
          className={`btn-secondary min-h-11 sm:min-h-0 justify-center cursor-pointer text-sm peer-focus-visible/file:ring-2 peer-focus-visible/file:ring-brand-500 ${busy ? 'opacity-60 pointer-events-none' : ''}`}>
          {up.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />}
          {ln.receipt ? t('exp.r.replace') : t('exp.r.photo_pdf')}
        </label>
        {ln.receipt && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm text-red-700" disabled={busy}
            onClick={() => del.mutate()} data-testid={`line-receipt-remove-${ln.id}`} aria-label={t('exp.r.remove_aria', { what })}>
            {del.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <X size={15} aria-hidden="true" />} {t('exp.r.remove')}
          </button>
        )}
      </div>
      {up.isPending && <p className="text-xs text-slate-600" role="status">{t('exp.r.uploading')}</p>}
      <FormError text={err} testid={`line-receipt-error-${ln.id}`} />
    </div>
  )
}

function LineCard({ ln, c, meta, flagged, canEdit, onEdit, onView, hr, cut, setCut, cutErrors }) {
  const { t } = useI18n()
  const apply = useApply(c.id)
  const [confirm, setConfirm] = useState(false)
  const [opening, setOpening] = useState(false)
  const del = useMutation({
    mutationFn: () => api.delete(`/api/expenses/claims/${c.id}/lines/${ln.id}`).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success(t('exp.deleted')) },
    onError: (e) => { setConfirm(false); toast.error(errorText(e, t('exp.err.delete'))) },
  })
  const view = async () => {
    setOpening(true)
    try {
      onView({ ...(await fetchReceipt(ln)), title: t('exp.r.title', { what: ln.description }) })
    } catch (e) {
      toast.error(await blobError(e, t('exp.r.err_open')))
    } finally {
      setOpening(false)
    }
  }
  const foreign = ln.currency && ln.currency !== c.currency
  const hints = canEdit ? policyHints(c.policy, ln.category, t) : []
  const cutId = `cut-amount-${ln.id}`
  const noteId = `cut-note-${ln.id}`
  return (
    <li className="py-3 space-y-2" data-testid={`line-${ln.id}`}>
      <div className="flex flex-wrap items-start gap-x-3 gap-y-1">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">{ln.description}</p>
          <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
            {fmtDay(ln.date)} · {ln.category_label || categoryLabel(meta, ln.category)}
            {ln.merchant && <> · {ln.merchant}</>}
            {ln.category === 'mileage' && ln.km != null && <> · {t('exp.km_by', { km: ln.km, vehicle: meta.vehicles[ln.vehicle] || ln.vehicle })}</>}
            {ln.days > 1 && <> · {t('exp.n_days', { n: ln.days })}</>}
          </p>
          {foreign && (
            <p className="text-xs text-slate-500" dir="ltr">{money(ln.amount, ln.currency)} × {ln.rate}</p>
          )}
        </div>
        <div className="text-end shrink-0">
          <p className={`text-sm font-semibold tabular-nums ${ln.approved_amount != null ? 'text-slate-400 line-through' : 'text-slate-900'}`} dir="ltr"
            data-testid={`line-amount-${ln.id}`}>{money(ln.base_amount, c.currency)}</p>
          {ln.approved_amount != null && (
            <p className="text-sm font-semibold tabular-nums text-slate-900" dir="ltr" data-testid={`line-approved-${ln.id}`}>
              <span className="sr-only">{t('exp.approved')}: </span>{money(ln.approved_amount, c.currency)}
            </p>
          )}
        </div>
      </div>
      {ln.approved_amount != null && ln.hr_note && (
        <p className="text-xs text-slate-700 rounded bg-slate-50 px-2 py-1 break-words" data-testid={`line-cut-note-${ln.id}`}>
          {t('exp.cut_note', { amt: money(ln.approved_amount, c.currency), total: money(ln.base_amount, c.currency), note: ln.hr_note })}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        {ln.category === 'mileage' ? <span className="text-slate-500">{t('exp.r.no_need')}</span> : ln.receipt ? (
          <span className="inline-flex items-center gap-1 text-emerald-700 font-medium" data-testid={`line-has-receipt-${ln.id}`}>
            <Paperclip size={12} aria-hidden="true" /> {t('exp.r.attached')}
          </span>
        ) : <span className="inline-flex items-center gap-1 text-slate-500" data-testid={`line-no-receipt-${ln.id}`}>{t('exp.r.none')}</span>}
        {ln.receipt && (
          <button type="button" className="inline-flex items-center gap-1 font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={view} disabled={opening}
            data-testid={`line-receipt-${ln.id}`} aria-label={t('exp.r.view_aria', { what: ln.description })}>
            {opening ? <Loader2 size={12} className="animate-spin" aria-hidden="true" /> : <Eye size={12} aria-hidden="true" />} {t('exp.r.view')}
          </button>
        )}
        {flagged > 0 && (
          <span className="inline-flex items-center gap-1 font-medium text-amber-800" data-testid={`line-flagged-${ln.id}`}>
            <AlertTriangle size={12} aria-hidden="true" /> {t(flagged === 1 ? 'exp.flag_one' : 'exp.flag_many', { n: flagged })}
          </span>
        )}
      </div>
      {hints.length > 0 && <p className="text-xs text-slate-500" data-testid={`line-hint-${ln.id}`}>{hints.join(' · ')}</p>}
      <BillChecks ln={ln} />
      <BillRead ln={ln} currency={ln.currency || c.currency} />
      {canEdit && (
        <div className="space-y-2">
          {ln.category !== 'mileage' && <ReceiptPick c={c} ln={ln} />}
          {!confirm ? (
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" onClick={onEdit} data-testid={`line-edit-${ln.id}`}
                aria-label={t('exp.change_aria', { what: ln.description })}>
                <Pencil size={14} aria-hidden="true" /> {t('exp.change')}
              </button>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm text-red-700" onClick={() => setConfirm(true)}
                data-testid={`line-delete-${ln.id}`} aria-label={t('exp.delete_aria', { what: ln.description })}>
                <Trash2 size={14} aria-hidden="true" /> {t('exp.delete')}
              </button>
            </div>
          ) : (
            <div className="rounded-lg border border-red-200 bg-red-50 p-2.5 flex flex-col sm:flex-row sm:items-center gap-2" role="group" aria-label={t('exp.delete_q_aria', { what: ln.description })}>
              <p className="text-sm text-red-800 flex-1">{t(ln.receipt ? 'exp.delete_q_r' : 'exp.delete_q')}</p>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" onClick={() => setConfirm(false)} disabled={del.isPending}>{t('exp.keep')}</button>
              <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center text-sm" disabled={del.isPending}
                onClick={() => del.mutate()} data-testid={`line-delete-yes-${ln.id}`}>
                {del.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />} {t('exp.yes_delete')}
              </button>
            </div>
          )}
        </div>
      )}
      {hr && (
        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 grid grid-cols-1 sm:grid-cols-[10rem_1fr] gap-2" data-testid={`line-cut-${ln.id}`}>
          <div>
            <label htmlFor={cutId} className="label">Approve ({c.currency})</label>
            <input id={cutId} type="number" inputMode="decimal" min={0} max={ln.base_amount} step="any" dir="ltr" className="input min-h-11 sm:min-h-0"
              placeholder={String(ln.base_amount)} value={cut?.amount ?? ''} onChange={(e) => setCut({ ...cut, amount: e.target.value })} {...errProps(cutId, cutErrors[cutId])} />
            <FieldError id={`${cutId}-error`} text={cutErrors[cutId]} />
          </div>
          <div>
            <label htmlFor={noteId} className="label">Why Less <span className="font-normal text-slate-400">(needed when you approve less)</span></label>
            <input id={noteId} className="input min-h-11 sm:min-h-0" maxLength={300} value={cut?.note ?? ''} placeholder="e.g. Over the food limit for the day"
              onChange={(e) => setCut({ ...cut, note: e.target.value })} {...errProps(noteId, cutErrors[noteId])} />
            <FieldError id={`${noteId}-error`} text={cutErrors[noteId]} />
          </div>
        </div>
      )}
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── flags, totals, history */

function Flags({ flags }) {
  const { t } = useI18n()
  if (!flags?.length) return null
  const blocking = flags.some((f) => f.block)
  return (
    <section className={`card p-4 space-y-2 ${blocking ? 'border-red-200 bg-red-50/40' : 'border-amber-200 bg-amber-50/40'}`} aria-labelledby="claim-flags-title">
      <h2 id="claim-flags-title" className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
        <AlertTriangle size={15} className={blocking ? 'text-red-600' : 'text-amber-600'} aria-hidden="true" /> {t(flags.length === 1 ? 'exp.check_one' : 'exp.check_many', { n: flags.length })}
      </h2>
      <ul className="space-y-1.5" data-testid="claim-flags">
        {flags.map((f, i) => (
          <li key={`${f.code}-${f.line_id}-${i}`} className={`text-sm flex items-start gap-2 ${f.block ? 'text-red-800' : 'text-amber-900'}`} data-testid={`claim-flag-${i}`}>
            <span className={`shrink-0 mt-0.5 px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase ${f.block ? 'bg-red-100 text-red-700' : 'bg-amber-100 text-amber-800'}`}>
              {f.block ? t('exp.stops') : t('exp.flag')}
            </span>
            <span className="min-w-0 break-words">{f.message}</span>
          </li>
        ))}
      </ul>
      {blocking && <p className="text-xs text-red-700">{t('exp.fix_stops')}</p>}
    </section>
  )
}

function Totals({ c }) {
  const { t } = useI18n()
  const done = c.status === 'approved' || c.status === 'paid'
  const rows = [
    [t('exp.claimed'), money(c.total, c.currency), 'claim-total'],
    ...(done && c.approved_total != null ? [[t('exp.approved'), money(c.approved_total, c.currency), 'claim-approved']] : []),
    ...(done && c.advance_offset > 0 ? [[t('exp.advance'), money(c.advance_offset, c.currency), 'claim-advance-offset']] : []),
    ...(done && c.payable != null ? [[t('exp.to_pay'), money(c.payable, c.currency), 'claim-payable']] : []),
  ]
  return (
    <div className="space-y-2">
      <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {rows.map(([k, v, tid]) => (
          <div key={k} className="rounded-lg bg-slate-50 px-3 py-2 min-w-0">
            <dt className="text-xs text-slate-500">{k}</dt>
            <dd className={`font-semibold tabular-nums break-words ${tid === 'claim-payable' ? 'text-brand-700 text-lg' : 'text-slate-900'}`} dir="ltr" data-testid={tid}>{v}</dd>
          </div>
        ))}
      </dl>
      {done && <p className="text-sm text-slate-700 flex items-center gap-1.5" data-testid="claim-paytext"><CheckCircle2 size={15} className="text-emerald-600" aria-hidden="true" /> {payText(c)}</p>}
    </div>
  )
}

function History({ c }) {
  const { t } = useI18n()
  const sentBack = c.status === 'rejected'
  const steps = [
    { k: 'created', when: c.created_at, text: t('exp.h.started') },
    ...(c.submitted_at ? [{ k: 'sent', when: c.submitted_at, text: t('exp.h.sent') }] : []),
    ...(c.manager_by ? [{
      k: 'manager', when: c.manager_at, note: c.manager_note,
      text: t(sentBack && !c.hr_by ? 'exp.h.mgr_back' : 'exp.h.mgr_ok', { name: c.manager_by.name }),
    }] : []),
    ...(c.hr_by ? [{ k: 'hr', when: c.hr_at, note: c.hr_note, text: t(sentBack ? 'exp.h.hr_back' : 'exp.h.hr_ok', { name: c.hr_by.name }) }] : []),
    ...(c.status === 'paid' ? [{ k: 'paid', when: c.paid_at, text: payText(c) }] : []),
  ]
  const waiting = stepText(t, 'exp.step', c.route)                   // §78 A: "Step 2 of 3: Finance" on a route
    || (c.status === 'submitted' ? t('exp.h.wait', { name: c.manager?.name || t('exp.h.the_mgr') })
      : c.status === 'pending_hr' ? t('exp.h.wait_hr') : c.status === 'approved' ? payText(c) : '')
  return (
    <section className="card p-4" aria-labelledby="claim-history-title" data-testid="claim-history">
      <h2 id="claim-history-title" className="section-title">{t('exp.h.title')}</h2>
      <ol className="relative border-s-2 border-slate-100 ms-2">
        {steps.map((s) => (
          <li key={s.k} className="relative ps-6 pb-4 last:pb-0" data-testid={`claim-step-${s.k}`}>
            <span className="absolute -start-[7px] top-1.5 h-3 w-3 rounded-full ring-4 ring-white bg-emerald-500" aria-hidden="true" />
            {s.when && <p className="text-xs text-slate-500"><time dateTime={s.when}>{fmtWhen(s.when)}</time></p>}
            <p className="text-sm text-slate-900 break-words">{s.text}</p>
            {s.note && <p className="text-sm text-slate-600 whitespace-pre-line break-words">“{s.note}”</p>}
          </li>
        ))}
        {waiting && (
          <li className="relative ps-6" data-testid="claim-step-waiting">
            <span className="absolute -start-[7px] top-1.5 h-3 w-3 rounded-full ring-4 ring-white bg-slate-200" aria-hidden="true" />
            <p className="text-sm text-slate-500">{waiting}</p>
          </li>
        )}
      </ol>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the person's actions */

function SubmitBox({ c }) {
  const { t } = useI18n()
  const apply = useApply(c.id)
  const [step, setStep] = useState('idle')
  const [problems, setProblems] = useState([])
  const [payNow, setPayNow] = useState(!!c.pay_now_asked)
  const send = useMutation({
    mutationFn: () => api.post(`/api/expenses/claims/${c.id}/submit`, { pay_now: payNow }).then((r) => r.data),
    onSuccess: (data) => { apply(data); setStep('idle'); setProblems([]); toast.success(data?.status === 'pending_hr' ? t('exp.s.to_hr') : t('exp.s.to_mgr')) },
    onError: (e) => setProblems(problemMessages(e, t('exp.s.err'))),
  })
  const warn = (c.flags || []).filter((f) => !f.block)
  const block = (c.flags || []).filter((f) => f.block)
  const empty = !(c.lines || []).length
  const problemBox = problems.length > 0 && (
    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2" role="alert" data-testid="claim-submit-errors">
      <p className="text-sm font-medium text-red-800">{t('exp.s.cant')}</p>
      <ul className="list-disc ps-5 text-sm text-red-800">{problems.map((m) => <li key={m} className="break-words">{m}</li>)}</ul>
    </div>
  )
  const back = () => { if (!send.isPending) setStep('idle') }
  const summary = t('exp.s.summary', { count: t((c.lines || []).length === 1 ? 'exp.s.n_one' : 'exp.s.n_many', { n: (c.lines || []).length }) }).split('{amt}')
  return (
    <div className="space-y-2" data-testid="claim-submit-box">
      {step === 'idle' && problemBox}
      {!empty && (
        <label htmlFor="cs-pay-now" className="flex items-start gap-2.5 text-sm text-slate-800 cursor-pointer min-h-11 sm:min-h-0">
          <input id="cs-pay-now" type="checkbox" className="mt-0.5 h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" checked={payNow}
            disabled={send.isPending} onChange={(e) => setPayNow(e.target.checked)} data-testid="claim-submit-pay-now" />
          <span>{t('exp.s.pay_now')}</span>
        </label>
      )}
      <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={empty}
        onClick={() => { setProblems([]); setStep('confirm') }} data-testid="claim-submit">
        <Send size={15} aria-hidden="true" /> {t('exp.s.send')}
      </button>
      {empty && <p className="text-xs text-slate-500">{t('exp.s.add_first')}</p>}
      {step !== 'idle' && (
        <Modal title={t('exp.s.title', { title: c.title })} onClose={back} testid="claim-submit-confirm" initialFocus='[data-testid="claim-submit-yes"]'
          footer={(
            <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={back} disabled={send.isPending}>{t('exp.s.back')}</button>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => send.mutate()} disabled={send.isPending}
                data-testid="claim-submit-yes">
                {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? t('exp.s.sending') : t('exp.s.yes')}
              </button>
            </div>
          )}>
        <div className="space-y-2">
          {problemBox}
          <p className="text-sm text-slate-700">
            {summary[0]}<b dir="ltr">{money(c.total, c.currency)}</b>{summary[1]}{payNow && ` ${t('exp.s.paynow_note')}`}
          </p>
          {warn.length > 0 && (
            <div className="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2" data-testid="claim-submit-warnings">
              <p className="text-sm font-medium text-amber-900">{t(warn.length === 1 ? 'exp.s.see_one' : 'exp.s.see_many', { n: warn.length })}</p>
              <ul className="list-disc ps-5 text-sm text-amber-900">{warn.map((f, i) => <li key={i} className="break-words">{f.message}</li>)}</ul>
            </div>
          )}
          {block.length > 0 && (
            <p className="text-sm text-red-700 flex items-start gap-1.5"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {t(block.length === 1 ? 'exp.s.stop_one' : 'exp.s.stop_many', { n: block.length })}</p>
          )}
        </div>
        </Modal>
      )}
    </div>
  )
}

function CancelBox({ c }) {
  const { t } = useI18n()
  const apply = useApply(c.id)
  const [open, setOpen] = useState(false)
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/expenses/claims/${c.id}/cancel`).then((r) => r.data),
    onSuccess: (data) => { apply(data); setOpen(false); toast.success(t('exp.c.done')) },
    onError: (e) => toast.error(errorText(e, t('exp.c.err'))),
  })
  return (
    <>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center text-red-700" onClick={() => setOpen(true)} data-testid="claim-cancel">
        <Ban size={15} aria-hidden="true" /> {t('exp.c.btn')}
      </button>
      {open && (
        <ConfirmDialog title={t('exp.c.title')} confirmLabel={t('exp.c.yes')} cancelLabel={t('exp.keep')} danger busy={cancel.isPending}
          onConfirm={() => cancel.mutate()} onClose={() => { if (!cancel.isPending) setOpen(false) }} testid="claim-cancel-confirm" okTestid="claim-cancel-yes">
          <p>{t('exp.c.text')}</p>
        </ConfirmDialog>
      )}
    </>
  )
}

function SentBack({ c }) {
  const { t } = useI18n()
  const apply = useApply(c.id)
  const reopen = useMutation({
    mutationFn: () => api.post(`/api/expenses/claims/${c.id}/reopen`).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success(t('exp.b.reopened')) },
    onError: (e) => toast.error(errorText(e, t('exp.b.err'))),
  })
  const byHR = !!c.hr_by
  const who = byHR ? c.hr_by?.name : c.manager_by?.name
  const note = byHR ? c.hr_note : c.manager_note
  return (
    <section className="card p-4 space-y-2 border-red-200 bg-red-50/40" data-testid="claim-sent-back" aria-labelledby="sb-title">
      <h2 id="sb-title" className="text-sm font-semibold text-red-800 flex items-center gap-1.5"><Undo2 size={15} aria-hidden="true" /> <span className="min-w-0 [overflow-wrap:anywhere]">{who ? t('exp.b.title_by', { name: who }) : t('exp.b.title')}</span></h2>
      {note && <p className="text-sm text-slate-800 whitespace-pre-line break-words" data-testid="claim-sent-back-note">“{note}”</p>}
      {c.can?.reopen && (
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" onClick={() => reopen.mutate()} disabled={reopen.isPending}
          data-testid="claim-reopen">
          {reopen.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Pencil size={15} aria-hidden="true" />} {t('exp.b.edit')}
        </button>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the approvers */

function Decision({ c, cuts, setCutErrors }) {
  const apply = useApply(c.id)
  const hr = !!c.can?.hr_decide
  const step = hr ? 'hr' : 'manager'
  const [note, setNote] = useState('')
  const [mode, setMode] = useState('idle')          // 'reject': the send-back confirm
  const [noteErr, setNoteErr] = useState('')
  const [error, setError] = useState('')
  // null: not touched, the company's setting decides (the page has no policy here)
  const [payNow, setPayNow] = useState(c.pay_now_asked ? true : null)
  const lines = c.lines || []
  const approvedOf = (ln) => {
    const v = String(cuts[ln.id]?.amount ?? '').trim()
    return v === '' ? ln.base_amount : Number(v)
  }
  const approvedTotal = Math.round(lines.reduce((s, ln) => s + (Number.isFinite(approvedOf(ln)) ? approvedOf(ln) : 0), 0) * 100) / 100
  const onErr = (fallback) => (e) => {
    const fe = {}
    const r = splitErrors(e, (k) => k === 'note' || /^lines\.\d+\.(note|approved_amount)$/.test(k), fallback)
    for (const [k, v] of Object.entries(r.fields)) {
      const m = /^lines\.(\d+)\.(note|approved_amount)$/.exec(k)
      const ln = m && lines[Number(m[1])]
      if (ln) fe[`${m[2] === 'note' ? 'cut-note' : 'cut-amount'}-${ln.id}`] = v
    }
    setCutErrors(fe)
    setNoteErr(r.fields.note || '')
    setError(r.text)
    toast.error(r.toast)
    if (r.fields.note) document.getElementById('cd-note')?.focus()
    else if (Object.keys(fe)[0]) document.getElementById(Object.keys(fe)[0])?.focus()
  }
  const approve = useMutation({
    mutationFn: (body) => api.post(`/api/expenses/claims/${c.id}/${step}/approve`, body).then((r) => r.data),
    onSuccess: (data) => {
      apply(data); setCutErrors({})
      toast.success(data?.route?.status === 'open' ? 'Approved. It goes to the next step.'
        : ['approved', 'paid'].includes(data?.status) ? `Approved: ${money(data?.approved_total ?? approvedTotal, c.currency)}` : 'Approved. HR / Finance check it next.')
    },
    onError: onErr('Could not approve the claim'),
  })
  const reject = useMutation({
    mutationFn: (body) => api.post(`/api/expenses/claims/${c.id}/${step}/reject`, body).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success(`Sent back to ${c.employee?.name || 'them'}`) },
    onError: onErr('Could not send the claim back'),
  })
  const busy = approve.isPending || reject.isPending
  const doApprove = () => {
    setError('')
    setNoteErr('')
    if (!hr) { approve.mutate({ note: note.trim() || null }); return }
    const errs = {}
    const body = lines.map((ln) => {
      const raw = String(cuts[ln.id]?.amount ?? '').trim()
      const why = String(cuts[ln.id]?.note ?? '').trim()
      if (raw === '') return { line_id: ln.id, approved_amount: null, note: null }
      const a = Number(raw)
      if (!Number.isFinite(a) || a < 0 || a > ln.base_amount + 0.004) errs[`cut-amount-${ln.id}`] = `0 to ${money(ln.base_amount, c.currency)}`
      else if (a < ln.base_amount - 0.004 && why.length < 3) errs[`cut-note-${ln.id}`] = 'Say why the amount is cut'
      return { line_id: ln.id, approved_amount: a, note: why || null }
    })
    setCutErrors(errs)
    if (Object.keys(errs).length) { document.getElementById(Object.keys(errs)[0])?.focus(); return }
    approve.mutate({ note: note.trim() || null, lines: body, ...(payNow != null ? { pay_now: payNow } : {}) })
  }
  const doReject = () => {
    setError('')
    if (note.trim().length < 3) { setNoteErr('Say why, so they can fix it'); document.getElementById('cd-note')?.focus(); return }
    setNoteErr('')
    reject.mutate({ note: note.trim() })
  }
  const less = approvedTotal < c.total - 0.004
  const route = c.route?.status === 'open' ? c.route : null          // §78 A: this claim's own steps
  const routeLine = route ? `Step ${route.step} of ${route.steps_count}: ${route.current_name}${route.as === 'stepped_in' ? ' (you step in as HR)' : ''}. ` : ''
  return (
    <section className="card p-4 space-y-3 border-brand-200" data-testid="claim-decision" aria-labelledby="cd-title">
      <div>
        <h2 id="cd-title" className="section-title mb-0">{hr ? 'Approve and Pay (HR / Finance)' : 'Your Decision'}</h2>
        <p className="text-xs text-slate-500 mt-0.5">
          {routeLine}
          {hr ? 'Check the receipts and flags. To pay less for a line, type the amount you approve and why, on the line above.'
            : route ? 'After you approve it, it goes on to the next step of its route.'
              : `${c.employee?.name || 'They'} reports to you. After you approve it, HR / Finance check it and pay it with the salary.`}
        </p>
      </div>
      {hr && (
        <p className="text-sm text-slate-800" data-testid="cd-approve-total">
          You approve <b className="tabular-nums" dir="ltr">{money(approvedTotal, c.currency)}</b>
          {less && <> of <span className="tabular-nums" dir="ltr">{money(c.total, c.currency)}</span></>}.
        </p>
      )}
      {hr && (
        <div className="space-y-1">
          {c.pay_now_asked && (
            <span className="inline-block px-2 py-0.5 rounded-full text-[11px] font-semibold bg-sky-50 text-sky-700" data-testid="cd-pay-now-asked">Asked to be paid now</span>
          )}
          <label htmlFor="cd-pay-now" className="flex items-start gap-2.5 text-sm text-slate-800 cursor-pointer min-h-11 sm:min-h-0">
            <input id="cd-pay-now" type="checkbox" className="mt-0.5 h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" checked={!!payNow}
              disabled={busy} onChange={(e) => setPayNow(e.target.checked)} data-testid="cd-pay-now" aria-describedby="cd-pay-now-hint" />
            <span>Pay now (a payment batch, not the salary)
              <span id="cd-pay-now-hint" className="block text-xs text-slate-500">
                {payNow == null ? "Left as it is, the company's expense policy decides." : 'Paid in a payment batch (bank file or RazorpayX), approved by a second person.'}
              </span></span>
          </label>
        </div>
      )}
      <div>
        <label htmlFor="cd-note" className="label">Note to {c.employee?.name || 'them'} <span className="font-normal text-slate-400">(needed to send it back)</span></label>
        <textarea id="cd-note" rows={2} className="input" maxLength={500} value={note} disabled={busy}
          placeholder={mode === 'reject' ? 'What should they fix? e.g. Attach the hotel bill' : 'Optional when you approve'}
          onChange={(e) => { setNote(e.target.value); setNoteErr('') }} {...errProps('cd-note', noteErr)} />
        <FieldError id="cd-note-error" text={noteErr} />
      </div>
      <FormError text={error} testid="cd-error" />
      {mode === 'reject' ? (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 space-y-2" role="group" aria-label="Send it back?">
          <p className="text-sm text-red-800">Send it back to {c.employee?.name || 'them'}? They can fix it and send it again.</p>
          <div className="flex flex-col-reverse sm:flex-row gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setMode('idle'); setNoteErr('') }} disabled={busy}>Go Back</button>
            <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" onClick={doReject} disabled={busy} data-testid="claim-reject-yes">
              {reject.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} Yes, Send It Back
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy}
            onClick={() => { setMode('reject'); setError(''); setTimeout(() => document.getElementById('cd-note')?.focus(), 0) }} data-testid="claim-reject">
            <Undo2 size={15} aria-hidden="true" /> Send Back…
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={doApprove} data-testid="claim-approve">
            {approve.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />}
            {hr ? (less ? `Approve ${money(approvedTotal, c.currency)}` : 'Approve') : 'Approve'}
          </button>
        </div>
      )}
    </section>
  )
}

// HR / Finance, an approved claim: paid at once (a payment batch) or with the salary
function PayWhen({ c }) {
  const apply = useApply(c.id)
  const set = useMutation({
    mutationFn: (on) => api.post(`/api/expenses/claims/${c.id}/pay-now`, { pay_now: on }).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success(data?.pay_now ? 'It will be paid now, in a payment batch' : 'It will be paid with the salary') },
    onError: (e) => toast.error(errorText(e, 'Could not change how it is paid')),
  })
  const opts = [[true, 'Pay Now'], [false, 'With the Salary']]
  return (
    <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2" data-testid="claim-pay-when">
      <span className="text-sm text-slate-700" id="claim-pay-when-label">How it is paid</span>
      <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 self-start" role="group" aria-labelledby="claim-pay-when-label">
        {opts.map(([on, l]) => (
          <button key={l} type="button" aria-pressed={!!c.pay_now === on} disabled={set.isPending || !!c.pay_now === on} onClick={() => set.mutate(on)}
            data-testid={`claim-pay-when-${on ? 'now' : 'salary'}`}
            className={`px-3 py-1.5 min-h-11 sm:min-h-0 rounded-md text-sm font-medium inline-flex items-center gap-1.5 ${!!c.pay_now === on ? 'bg-brand-600 text-white' : 'text-slate-600 hover:bg-slate-50'}`}>
            {set.isPending && set.variables === on && <Loader2 size={13} className="animate-spin" aria-hidden="true" />} {l}
          </button>
        ))}
      </div>
      {c.pay_now_asked && <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-sky-50 text-sky-700 self-start sm:self-auto">Asked to be paid now</span>}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function ExpenseClaim() {
  const { id } = useParams()
  const { t } = useI18n()
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const meta = useExpenseMeta()
  const q = useQuery({
    queryKey: ['expense-claim', String(id)], queryFn: () => api.get(`/api/expenses/claims/${id}`).then((r) => r.data),
    refetchInterval: (query) => ((query.state.data?.lines || []).some((ln) => ln.ocr?.status === 'pending') ? 10_000 : false),
  })
  const c = q.data
  const apply = useApply(id)
  const [editing, setEditing] = useState(null)       // null | 'new' | a line id
  const [view, setView] = useState(null)
  const [cuts, setCuts] = useState({})
  const [cutErrors, setCutErrors] = useState({})
  useEffect(() => { if (!c?.can?.edit) setEditing(null) }, [c?.can?.edit])
  const mine = c?.employee?.id === user?.id
  const back = (
    <Link to={mine || !c ? '/expenses' : isHR ? '/expenses?tab=all' : '/expenses?tab=team'}
      className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {t('exp.back')}
    </Link>
  )
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError || !c) {
    return <div className="space-y-4">{back}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('exp.err.load')} testId="claim-load-error" /></div>
  }
  const can = c.can || {}
  const lines = c.lines || []
  const flagsByLine = (c.flags || []).reduce((m, f) => ({ ...m, [f.line_id]: (m[f.line_id] || 0) + 1 }), {})
  const decide = can.manager_decide || can.hr_decide

  return (
    <div className="space-y-4 max-w-4xl" data-testid="claim-detail">
      {back}
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="page-title break-words min-w-0 flex items-center gap-2"><Receipt size={20} className="text-brand-600 shrink-0" aria-hidden="true" /> {c.title}</h1>
          <ClaimStatusBadge status={c.status} meta={meta} testid="claim-status" />
        </div>
        <p className="text-sm text-slate-600 flex flex-wrap items-center gap-x-3 gap-y-1">
          {!mine && c.employee && (
            <span>
              <span className="font-medium text-slate-900">{c.employee.name}</span>
              {c.employee.employee_code && <span className="ms-1.5 font-mono text-slate-400" dir="ltr">#{c.employee.employee_code}</span>}
              {(c.employee.designation || c.employee.department) && <span> · {[c.employee.designation, c.employee.department].filter(Boolean).join(' · ')}</span>}
            </span>
          )}
          {c.trip && (
            <Link to={`/expenses/travel/${c.trip.id}`} className="inline-flex items-center gap-1 font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" data-testid="claim-trip">
              <Plane size={14} aria-hidden="true" /> {t('exp.trip', { place: c.trip.to_place, day: fmtDay(c.trip.start_date) })}
            </Link>
          )}
        </p>
        <Totals c={c} />
        {!mine && c.route && (
          <div data-testid="claim-route">
            <p className="text-xs text-slate-500">Approval route: {c.route.route_name}</p>
            <RouteSteps flow={c.route} testid="claim-route-steps" />
          </div>
        )}
        {isHR && c.status === 'approved' && Number(c.payable) > 0 && <PayWhen c={c} />}
      </div>

      {c.status === 'rejected' && <SentBack c={c} />}
      <Flags flags={c.flags} />

      <section className="card p-4 space-y-2" aria-labelledby="claim-lines-title">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="claim-lines-title" className="section-title mb-0">{t('exp.lines', { n: lines.length })}</h2>
          {can.edit && editing !== 'new' && (
            <div className="flex flex-wrap gap-2">
              <ScanBill claimId={c.id} testid="claim-scan-bill" onDone={(d) => apply(d?.claim)} />
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => setEditing('new')} data-testid="el-add">
                <Plus size={15} aria-hidden="true" /> {t('exp.form.add')}
              </button>
            </div>
          )}
        </div>
        {can.edit && editing === 'new' && <LineForm key="new" c={c} meta={meta} onDone={() => setEditing(null)} />}
        {lines.length === 0 ? (
          editing !== 'new' && <EmptyState icon={Receipt} compact title={t('exp.none')} text={can.edit ? t('exp.none_edit') : t('exp.none_view')} testid="claim-no-lines" />
        ) : (
          <ul className="divide-y divide-slate-100">
            {lines.map((ln) => (editing === ln.id && can.edit ? (
              <li key={ln.id} className="py-3"><LineForm key={`edit-${ln.id}`} c={c} meta={meta} line={ln} onDone={() => setEditing(null)} /></li>
            ) : (
              <LineCard key={ln.id} ln={ln} c={c} meta={meta} flagged={flagsByLine[ln.id] || 0} canEdit={!!can.edit && !editing}
                onEdit={() => setEditing(ln.id)} onView={setView} hr={!!can.hr_decide}
                cut={cuts[ln.id]} setCut={(v) => { setCuts((x) => ({ ...x, [ln.id]: v })); setCutErrors((er) => ({ ...er, [`cut-amount-${ln.id}`]: undefined, [`cut-note-${ln.id}`]: undefined })) }}
                cutErrors={cutErrors} />
            )))}
          </ul>
        )}
      </section>

      {decide && <Decision c={c} cuts={cuts} setCutErrors={setCutErrors} />}

      {(can.submit || can.cancel) && (
        <section className="card p-4 space-y-3" aria-label={t('exp.send_cancel')}>
          {can.submit && <SubmitBox c={c} />}
          {can.cancel && <CancelBox c={c} />}
        </section>
      )}

      <History c={c} />
      {view && <ReceiptViewer view={view} onClose={() => setView(null)} />}
    </div>
  )
}
