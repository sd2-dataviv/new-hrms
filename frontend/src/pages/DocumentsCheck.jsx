import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileCheck2, CheckCircle2, XCircle, Loader2, CalendarClock, ExternalLink, ShieldAlert, Settings2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { fmtDay, FieldError, errProps } from '../components/journeyCommon'
import {
  useVerify, RejectForm, ExpiryBadge, DocFacts, FileButton, sourceText, RestrictedBadge, RestrictedNote,
  useVaultMeta, CATEGORY_ORDER, DEFAULT_CATEGORIES,
} from '../components/vaultCommon'
import RestrictToggle from '../components/RestrictToggle'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { Switch } from '../components/hiringCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { confirmDiscard, focusFirstError } from '../services/validate'

/* Phase 14 D: HR checks the documents people added (or replaced): look at the photo or PDF, then Verify,
 * or Reject with a reason the person sees. A second tab lists what has expired or expires soon.
 * §77: Category Settings, per category: new documents restricted by default, and a review every N months. */

function QueueRow({ d }) {
  const verify = useVerify()
  const [rejecting, setRejecting] = useState(false)
  const e = d.employee || {}
  return (
    <li className="card p-4 space-y-3" data-testid={`dc-row-${d.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 break-words">{d.label}</p>
          <p className="text-sm text-slate-700 break-words">
            <Link to={`/employees/${e.id || d.employee_id}`} className="text-brand-700 hover:underline" data-testid={`dc-person-${d.id}`}>
              {e.name || `Employee ${d.employee_id}`}
            </Link>
            {e.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-500" dir="ltr">#{e.employee_code}</span>}
            {e.department && <span className="text-slate-500"> · {e.department}</span>}
          </p>
          <p className="text-xs text-slate-500">{[sourceText(d.source), d.created_at ? `added ${fmtDay(d.created_at)}` : ''].filter(Boolean).join(' · ')}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {d.restricted && <RestrictedBadge testid={`dc-restricted-${d.id}`} />}
          <ExpiryBadge doc={d} />
        </div>
      </div>
      <DocFacts doc={d} />
      {d.notes && <p className="text-xs text-slate-600 break-words">Note: {d.notes}</p>}
      {/* Phase 5: a restricted document this HR person may not open is listed, nothing more */}
      {d.hidden ? <RestrictedNote testid={`dc-hidden-${d.id}`} /> : (
        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2">
          {d.file ? (
            <FileButton url={d.file.url} name={d.file.name} title={`${d.label}: ${e.name || ''}`} label="Look at the File" testid={`dc-view-${d.id}`} />
          ) : <p className="text-xs text-amber-800 flex items-center gap-1.5"><ShieldAlert size={13} aria-hidden="true" /> No file attached</p>}
          <RestrictToggle doc={d} className="sm:ms-auto" testid={`dc-restrict-${d.id}`} />
        </div>
      )}
      {d.hidden ? null : rejecting ? (
        <RejectForm doc={d} reasonId={`dc-reason-${d.id}`} yesTestid={`dc-reject-yes-${d.id}`} onCancel={() => setRejecting(false)} onDone={() => setRejecting(false)} />
      ) : (
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 justify-center" onClick={() => setRejecting(true)}
            disabled={verify.isPending} data-testid={`dc-reject-${d.id}`} aria-label={`Reject ${d.label} of ${e.name || ''}`}>
            <XCircle size={15} aria-hidden="true" /> Reject
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => verify.mutate(d.id)}
            disabled={verify.isPending} data-testid={`dc-verify-${d.id}`} aria-label={`Verify ${d.label} of ${e.name || ''}`}>
            {verify.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} Verify
          </button>
        </div>
      )}
    </li>
  )
}

function Queue() {
  const q = useQuery({ queryKey: ['vault-queue'], queryFn: () => api.get('/api/vault/queue').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the documents to check" testId="dc-load-error" />
  // the ones this HR person cannot open go last (the order is kept within each group)
  const rows = [...(q.data || [])].sort((a, b) => Number(!!a.hidden) - Number(!!b.hidden))
  const hidden = rows.filter((d) => d.hidden).length
  if (!rows.length) {
    return (
      <div className="card">
        <EmptyState icon={CheckCircle2} testid="dc-empty" title="Nothing to Check" text="When someone adds or renews a document, it shows here." />
      </div>
    )
  }
  return (
    <div className="space-y-2">
      <p className="text-sm text-slate-600" data-testid="dc-count">
        {rows.length === 1 ? '1 document waits' : `${rows.length} documents wait`} for a check.
        {hidden > 0 && ` ${hidden === rows.length ? (hidden === 1 ? 'It is' : 'They are') : `${hidden} of them ${hidden === 1 ? 'is' : 'are'}`} restricted: only HR who see restricted documents check ${hidden === 1 ? 'it' : 'them'}.`}
      </p>
      <ul className="space-y-3" data-testid="dc-list">{rows.map((d) => <QueueRow key={d.id} d={d} />)}</ul>
    </div>
  )
}

const withState = (d) => ({
  ...d, expiry_state: d.days_left == null ? null : d.days_left < 0 ? 'expired' : d.days_left <= 60 ? 'soon' : 'ok',
})

function Expiring() {
  const [days, setDays] = useState(90)
  const q = useQuery({ queryKey: ['expiring', days], queryFn: () => api.get('/api/org/expiring', { params: { days } }).then((r) => r.data) })
  const rows = (q.data || []).map(withState)
  return (
    <div className="space-y-3" data-testid="dc-expiring">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor="dc-days" className="text-slate-600">Expired, or expiring within</label>
        <select id="dc-days" className="input w-32 min-h-11 sm:min-h-0" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[30, 60, 90, 180, 365].map((d) => <option key={d} value={d}>{d} days</option>)}
        </select>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the list" testId="dc-expiring-error" />
      ) : !rows.length ? (
        <div className="card">
          <EmptyState icon={CalendarClock} testid="dc-expiring-empty" title="Nothing Expiring"
            text={`No document of an active employee expires within ${days} days. Choose a longer period to look further ahead.`} />
        </div>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="dc-expiring-list">
          {rows.map((d) => (
            <li key={d.id} className="px-4 py-3 flex flex-col sm:flex-row sm:items-center gap-2" data-testid={`dc-exp-${d.id}`}>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-900 break-words">
                  <Link to={`/employees/${d.employee_id}`} className="text-brand-700 hover:underline">{d.employee_name}</Link>
                </p>
                <p className="text-xs text-slate-600 break-words">
                  {d.label}
                  {d.work_authorisation && <span className="font-semibold text-red-700"> · needed to work</span>}
                  {d.number && <span className="font-mono" dir="ltr"> · {d.number}</span>}
                  {d.expiry_date && <> · {fmtDay(d.expiry_date)}</>}
                </p>
              </div>
              <ExpiryBadge doc={d} testid={`dc-exp-badge-${d.id}`} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const CAT_KEY = ['vault-category-settings']
const toRows = (d) => Object.fromEntries(Object.entries(d?.settings || {})
  .map(([c, s]) => [c, { restricted: !!s?.restricted, review_months: String(s?.review_months ?? 0) }]))

// §77: what a new document of each category gets (GET / PUT /api/vault/category-settings)
function CategorySettings({ onClose }) {
  const qc = useQueryClient()
  const meta = useVaultMeta()
  const q = useQuery({ queryKey: CAT_KEY, queryFn: () => api.get('/api/vault/category-settings').then((r) => r.data) })
  const [rows, setRows] = useState(() => (q.data ? toRows(q.data) : null))
  const [start, setStart] = useState(rows)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => {
    if (!q.data || rows) return
    const r = toRows(q.data)
    setRows(r)
    setStart(r)
  }, [q.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const save = useMutation({
    mutationFn: (settings) => api.put('/api/vault/category-settings', { settings }).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(CAT_KEY, d); toast.success('Category settings saved'); onClose() },
    onError: (e) => {
      const r = splitErrors(e, (k) => k.endsWith('.review_months'), 'Could not save the category settings')
      setErrors(r.fields)
      setError(r.text)
      focusFirstError()
    },
  })
  const order = rows ? [...CATEGORY_ORDER, ...Object.keys(rows).filter((c) => !CATEGORY_ORDER.includes(c))].filter((c) => rows[c]) : []
  const label = (c) => q.data?.labels?.[c] || DEFAULT_CATEGORIES[c] || c
  const kinds = (c) => (meta.groups.find((g) => g.id === c)?.kinds || []).map((k) => k.label).join(', ')
  const setRow = (c, patch) => {
    setRows((r) => ({ ...r, [c]: { ...r[c], ...patch } }))
    if ('review_months' in patch) setErrors(({ [`${c}.review_months`]: _drop, ...rest }) => rest)
    setError('')
  }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    for (const c of order) {
      const v = String(rows[c].review_months).trim()
      if (!/^\d+$/.test(v) || Number(v) > 120) errs[`${c}.review_months`] = 'A whole number from 0 to 120'
    }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate(Object.fromEntries(order.map((c) => [c, { restricted: !!rows[c].restricted, review_months: Number(rows[c].review_months) }])))
  }
  const busy = save.isPending
  const close = () => { if (!busy && confirmDiscard(JSON.stringify(rows) !== JSON.stringify(start))) onClose() }
  return (
    <Modal title="Document Category Settings" subtitle="For documents added from now on. Documents already saved keep their own settings."
      size="2xl" testid="p11-dc-cat-dialog" onClose={close} initialFocus='[role="switch"]'
      footer={rows && (
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy} data-testid="p11-dc-cat-cancel">Cancel</button>
          <button type="submit" form="p11-dc-cat-form" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="p11-dc-cat-save">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
          </button>
        </div>
      )}>
      {!rows ? (q.isError
        ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the category settings" testId="p11-dc-cat-load-error" />
        : <LoadingSpinner />) : (
        <form id="p11-dc-cat-form" onSubmit={submit} noValidate className="space-y-3">
          <div className="text-sm text-slate-600 space-y-1">
            <p><span className="font-medium text-slate-800">Restricted by Default:</span> a new document of the category opens only for HR who see restricted documents.</p>
            <p><span className="font-medium text-slate-800">Review Every (Months):</span> a new document gets a review date that many months ahead, unless one is typed in, and HR is reminded 30 days before. 0 means no review.</p>
          </div>
          <ul className="divide-y divide-slate-100 border-y border-slate-100">
            {order.map((c) => {
              const mid = `p11-dc-cat-months-${c}`
              const fieldErr = errors[`${c}.review_months`]
              const list = kinds(c)
              return (
                <li key={c} className="py-3 grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto_8.5rem] sm:items-center" data-testid={`p11-dc-cat-row-${c}`}>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-slate-900 break-words">{label(c)}</p>
                    {list && <p className="text-xs text-slate-500 break-words">{list}</p>}
                  </div>
                  <Switch id={`p11-dc-cat-restricted-${c}`} checked={rows[c].restricted} disabled={busy} testid={`p11-dc-cat-restricted-${c}`}
                    label={<><span className="sr-only">{label(c)}: </span>Restricted by Default</>} onChange={(v) => setRow(c, { restricted: v })} />
                  <div>
                    <label htmlFor={mid} className="label"><span className="sr-only">{label(c)}: </span>Review Every (Months)</label>
                    <input id={mid} type="number" inputMode="numeric" min={0} max={120} step={1} dir="ltr" className="input min-h-11 sm:min-h-0 text-start"
                      value={rows[c].review_months} disabled={busy} onChange={(e) => setRow(c, { review_months: e.target.value })}
                      data-testid={mid} {...errProps(mid, fieldErr)} />
                    <FieldError id={`${mid}-error`} text={fieldErr} />
                  </div>
                </li>
              )
            })}
          </ul>
          <FormError text={error} testid="p11-dc-cat-error" />
        </form>
      )}
    </Modal>
  )
}

export default function DocumentsCheck() {
  const [params, setParams] = useSearchParams()
  const [catOpen, setCatOpen] = useState(false)
  const tabs = [['queue', 'To Check', FileCheck2], ['expiring', 'Expiring', CalendarClock]]
  const tab = params.get('tab') === 'expiring' ? 'expiring' : 'queue'
  return (
    <div className="space-y-4 max-w-4xl" data-testid="docscheck-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><FileCheck2 size={22} className="text-brand-600" aria-hidden="true" /> Check Documents</h1>
          <p className="text-sm text-slate-500 mt-0.5">Look at each file. Verify it when it matches, or reject it with a reason the person sees.</p>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Link to="/employees" className="inline-flex items-center gap-1.5 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0">
            <ExternalLink size={14} aria-hidden="true" /> Add a document for someone: open their profile
          </Link>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setCatOpen(true)} data-testid="p11-dc-cat-settings">
            <Settings2 size={15} aria-hidden="true" /> Category Settings
          </button>
        </div>
      </div>
      {catOpen && <CategorySettings onClose={() => setCatOpen(false)} />}
      <Tabs label="Check Documents" value={tab} onChange={(key) => setParams(key === 'queue' ? {} : { tab: key }, { replace: true })}
        tabs={tabs.map(([key, label, Icon]) => ({ id: key, label, icon: Icon, testid: `dc-tab-${key}` }))} />
      {tab === 'queue' ? <Queue /> : <Expiring />}
    </div>
  )
}
