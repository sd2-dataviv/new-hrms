import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Package, UserCheck, Wrench, Archive, SearchX, Loader2, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { FieldError, errProps, fmtDay } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'
import { downloadFile } from './taxCommon'
import { useI18n } from '../i18n'

/* Phase 14 C: what the asset screens share (pages/MyAssets.jsx, pages/Assets.jsx, pages/AssetDetail.jsx,
 * the employee page's card, the exit pages, the journey "issue an asset" step).
 * The server's labels (GET /api/assets/meta) win over these; these only stop a slow meta call showing raw keys. */

export const DEFAULT_ASSET_META = {
  statuses: { in_stock: 'In stock', assigned: 'Assigned', in_repair: 'In repair', retired: 'Retired', lost: 'Lost' },
  conditions: { new: 'New', good: 'Good', fair: 'Fair', damaged: 'Damaged' },
}
export const STATUS_KEYS = Object.keys(DEFAULT_ASSET_META.statuses)
export const CONDITION_KEYS = Object.keys(DEFAULT_ASSET_META.conditions)

export const assetMetaQuery = {
  queryKey: ['asset-meta'],
  queryFn: () => api.get('/api/assets/meta').then((r) => r.data),
  staleTime: 300_000,
}

// { categories, statuses, conditions, manager, query }
export function useAssetMeta(enabled = true) {
  const q = useQuery({ ...assetMetaQuery, enabled })
  const meta = useMemo(() => {
    const m = q.data || {}
    return {
      categories: m.categories || [],
      statuses: { ...DEFAULT_ASSET_META.statuses, ...(m.statuses || {}) },
      conditions: { ...DEFAULT_ASSET_META.conditions, ...(m.conditions || {}) },
      manager: !!m.manager,
    }
  }, [q.data])
  return { ...meta, query: q }
}

// After an asset changed: everything that shows one refreshed
export const ASSET_KEYS = [['assets'], ['asset'], ['my-assets'], ['asset-alerts'], ['asset-report'], ['asset-meta'],
  ['employee-assets'], ['exit'], ['my-exit'], ['inbox'], ['inbox-count']]
export function useAssetRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of ASSET_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

/* ─────────────────────────────────────────────────────────────── people and sites */

// HR: everyone (GET /api/employees); a manager: their direct reports (GET /api/team/members).
// A category owner who is neither gets an empty list (no endpoint lists people for them).
export function useAssetPeople(isHR, enabled = true) {
  return useQuery({
    queryKey: ['asset-people'],
    // GET /api/assets/people: everyone active, for any asset manager (HR or a category's owners)
    queryFn: async () => {
      try {
        return (await api.get('/api/assets/people')).data || []
      } catch (e) {
        if ([401, 403].includes(e?.response?.status)) return []
        throw e
      }
    },
    select: (rows) => [...(rows || [])].filter((p) => p.is_active !== false)
      .sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''))),
    staleTime: 60_000,
    enabled,
  })
}

// Sites: asked only for an asset manager (HR or a category's owner); [] for everyone else
export function useSites(isManager) {
  return useQuery({
    queryKey: ['asset-sites'],
    // GET /api/assets/sites: the sites, for any asset manager (GET /api/locations is HR only)
    queryFn: () => api.get('/api/assets/sites').then((r) => r.data).catch(() => []),
    staleTime: 300_000,
    enabled: !!isManager,
  })
}
export function siteName(sites, id) {
  if (!id) return ''
  return (sites || []).find((s) => String(s.id) === String(id))?.name || `Site ${id}`
}

/* ─────────────────────────────────────────────────────────────── status */

const STATUS_STYLE = {
  in_stock: ['bg-sky-50 text-sky-800', Package],
  assigned: ['bg-emerald-50 text-emerald-800', UserCheck],
  in_repair: ['bg-amber-50 text-amber-800', Wrench],
  retired: ['bg-slate-100 text-slate-600', Archive],
  lost: ['bg-red-50 text-red-700', SearchX],
}
const nice = (s) => String(s || '').replace(/_/g, ' ')
export const statusLabel = (meta, s) => meta?.statuses?.[s] || DEFAULT_ASSET_META.statuses[s] || nice(s)
export const conditionLabel = (meta, c) => meta?.conditions?.[c] || DEFAULT_ASSET_META.conditions[c] || nice(c)

// An icon and the word: the status is never shown by colour alone
export function AssetStatusBadge({ status, label, meta, testid }) {
  const [tone, Icon] = STATUS_STYLE[status] || ['bg-slate-100 text-slate-600', Package]
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>
      <Icon size={12} aria-hidden="true" /> {label || statusLabel(meta, status)}
    </span>
  )
}

export const assetMoney = (n, cur) => (n == null || n === '' ? '–' : money(Number(n) || 0, cur || 'INR'))

// "Since 12 Nov"; t (optional) for the person's language
export function heldText(a, t) {
  if (!a?.assigned_at) return ''
  return t ? t('myassets.since', { date: fmtDay(a.assigned_at) }) : `Since ${fmtDay(a.assigned_at)}`
}

/* ─────────────────────────────────────────────────────────────── labels (PDF) */

// The QR labels for these assets, saved with an <a download>. Returns an error text, or ''.
export function downloadLabels(ids) {
  const list = (ids || []).map(Number).filter(Boolean)
  return downloadFile('/api/assets/labels.pdf', { ids: list.join(',') },
    list.length === 1 ? `asset-label-${list[0]}.pdf` : 'asset-labels.pdf', 'Could not make the labels')
}

/* ─────────────────────────────────────────────────────────────── history */

export const HISTORY_LABELS = {
  added: 'Added to the register', assigned: 'Handed over', acknowledged: 'Receipt confirmed', returned: 'Taken back',
  repair_out: 'Sent to repair', repair_back: 'Back from repair', retired: 'Retired', lost: 'Reported lost', found: 'Found',
  moved: 'Moved', charge: 'Exit charge set', edited: 'Details changed',
}
export const historyLabel = (k) => HISTORY_LABELS[k] || nice(k)

/* ─────────────────────────────────────────────────────────────── one-step actions */

// "I have received it": the holder confirms (POST /acknowledge)
export function useAcknowledge() {
  const { t } = useI18n()
  const refresh = useAssetRefresh()
  return useMutation({
    mutationFn: (id) => api.post(`/api/assets/${id}/acknowledge`).then((r) => r.data),
    onSuccess: () => { toast.success(t('myassets.ack_done')); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], t('myassets.ack_fail')).toast),
  })
}

/* "Report it lost": a note is required (what happened, where and when). Used by the holder (My assets,
 * the asset page) and by managers. idPrefix keeps the ids unique: ma-lost-note-<id> on My assets. */
export function LostForm({ asset, onDone, onCancel, noteId, yesTestid, hint = true }) {
  const { t } = useI18n()
  const refresh = useAssetRefresh()
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const ref = useRef(null)
  useEffect(() => { ref.current?.focus() }, [])
  const lost = useMutation({
    mutationFn: (body) => api.post(`/api/assets/${asset.id}/lost`, body).then((r) => r.data),
    onSuccess: () => { toast.success(t('myassets.lost_done', { tag: asset.tag })); refresh(); onDone?.() },
    onError: (e) => {
      const r = splitErrors(e, ['note'], t('myassets.lost_fail'))
      setErrors(r.fields)
      setError(r.text)
      toast.error(r.toast)
      if (r.fields.note) ref.current?.focus()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (note.trim().length < 3) {
      setErrors({ note: t('myassets.lost_err') })
      ref.current?.focus()
      return
    }
    setErrors({})
    setError('')
    lost.mutate({ note: note.trim() })
  }
  return (
    <form className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" onSubmit={submit} noValidate aria-label={t('myassets.lost_aria', { tag: asset.tag })}>
      <label htmlFor={noteId} className="label label-req">{t('myassets.lost_q')}</label>
      <textarea id={noteId} ref={ref} rows={3} className="input" maxLength={300} value={note} disabled={lost.isPending}
        placeholder={t('myassets.lost_ph')}
        onChange={(e) => { setNote(e.target.value); setErrors({}) }} {...errProps(noteId, errors.note)} />
      <FieldError id={`${noteId}-error`} text={errors.note} />
      {hint && (
        <p className="text-xs text-slate-600 flex items-start gap-1.5">
          <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{t('myassets.lost_hint')}</span>
        </p>
      )}
      <FormError text={error} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onCancel} disabled={lost.isPending}>{t('common.cancel')}</button>
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={lost.isPending} data-testid={yesTestid}>
          {lost.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <SearchX size={15} aria-hidden="true" />} {t('myassets.report_lost')}
        </button>
      </div>
    </form>
  )
}
