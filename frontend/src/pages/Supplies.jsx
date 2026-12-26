import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShoppingBasket, Minus, Plus, Trash2, Search, Loader2, Warehouse, PackageX, Inbox } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { invalidProps } from '../services/validate'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { ConfirmDialog } from '../components/hiringCommon'
import { useDebounced } from '../components/EmployeePick'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'

/* §76: Supplies for everyone (10 languages, phone first). /supplies
 *   Request: the store's items (in stock or back-ordered, never quantities or prices), a cart, Send.
 *   My Requests: progress per line. Team Requests: the manager (or stand-in) approves, lowers or rejects. */

const STATUS_TONE = { submitted: 'bg-amber-50 text-amber-900', approved: 'bg-brand-50 text-brand-800', rejected: 'bg-red-50 text-red-800',
  partly_issued: 'bg-amber-50 text-amber-900', issued: 'bg-emerald-50 text-emerald-800', cancelled: 'bg-slate-100 text-slate-700' }
const LINE_TONE = { open: 'bg-slate-100 text-slate-700', done: 'bg-emerald-50 text-emerald-800', cancelled: 'bg-slate-100 text-slate-700',
  back_ordered: 'bg-amber-50 text-amber-900' }
const num = (v) => (v == null ? '' : String(Number(v)))

function Chip({ tone, children, testid }) {
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${tone}`} data-testid={testid}>{children}</span>
}

/* ─────────────────────────────── request */

function QtyControl({ item, qty, onChange }) {
  const { t } = useI18n()
  const max = item.max_per_request ?? 9999
  if (!qty) {
    return <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => onChange(1)} data-testid={`supplies-add-${item.id}`}><Plus size={14} aria-hidden="true" /> {t('supplies.add')}</button>
  }
  return (
    <div className="flex items-center gap-1" role="group" aria-label={`${t('supplies.qty')}: ${item.name}`}>
      <button type="button" className="btn-icon" onClick={() => onChange(qty - 1)} aria-label={t('supplies.less')} title={t('supplies.less')} data-testid={`supplies-minus-${item.id}`}><Minus size={15} aria-hidden="true" /></button>
      <input type="number" inputMode="numeric" min={1} max={max} className="input w-16 text-center min-h-11 sm:min-h-0" value={qty}
        onChange={(e) => onChange(Math.max(0, Math.min(max, Number(e.target.value) || 0)))} aria-label={`${t('supplies.qty')}: ${item.name}`} data-testid={`supplies-qty-${item.id}`} />
      <button type="button" className="btn-icon" onClick={() => onChange(Math.min(max, qty + 1))} disabled={qty >= max} aria-label={t('supplies.more')} title={t('supplies.more')} data-testid={`supplies-plus-${item.id}`}><Plus size={15} aria-hidden="true" /></button>
    </div>
  )
}

function RequestTab({ me, onSent }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [store, setStore] = useState(me.default_store_id ? String(me.default_store_id) : '')
  const [text, setText] = useState('')
  const [cat, setCat] = useState('')
  const [cart, setCart] = useState({})
  const [note, setNote] = useState('')
  const q = useDebounced(text)
  const stores = useQuery({ queryKey: ['supplies-stores'], queryFn: () => api.get('/api/supplies/stores').then((r) => r.data) })
  const list = useQuery({
    queryKey: ['supplies-catalogue', store, q, cat], placeholderData: (prev) => prev,
    queryFn: () => api.get('/api/supplies/catalogue', { params: { store_id: store || undefined, q: q || undefined, category_id: cat || undefined } }).then((r) => r.data),
  })
  const [names, setNames] = useState({})
  useEffect(() => { if (list.data) setNames((n) => ({ ...n, ...Object.fromEntries(list.data.items.map((i) => [i.id, i])) })) }, [list.data])
  const send = useMutation({
    mutationFn: () => api.post('/api/supplies/requests', { store_id: store ? Number(store) : list.data?.store?.id,
      note: note.trim() || null, lines: Object.entries(cart).filter(([, n]) => n > 0).map(([id, n]) => ({ item_id: Number(id), qty: n })) }).then((r) => r.data),
    onSuccess: (r) => {
      toast.success(r.status === 'approved' ? t('supplies.sent_store') : t('supplies.sent'))
      setCart({}); setNote('')
      qc.invalidateQueries({ queryKey: ['supplies-mine'] })
      qc.invalidateQueries({ queryKey: ['supplies-catalogue'] })
      onSent(r.id)
    },
    onError: (e) => toast.error(errorText(e, t('supplies.send_error'))),
  })
  const setQty = (id, n) => setCart((c) => { const x = { ...c }; if (n > 0) x[id] = n; else delete x[id]; return x })
  const chosen = Object.entries(cart).filter(([, n]) => n > 0)
  if (list.isError && list.error?.response?.status === 404) {
    return <div className="card"><EmptyState icon={Warehouse} title={t('supplies.no_store')} text={errorText(list.error)} testid="supplies-no-store" /></div>
  }
  if (list.isError) return <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} testId="supplies-error" />
  if (list.isLoading) return <LoadingSpinner />
  const d = list.data
  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-start">
      <div className="lg:col-span-2 space-y-3 min-w-0">
        <div className="flex flex-wrap items-end gap-3">
          {(stores.data || []).length > 1 && (
            <div className="min-w-0 max-w-full"><label htmlFor="supplies-store" className="label">{t('supplies.store')}</label>
              <select id="supplies-store" className="input min-h-11 sm:min-h-0 max-w-full" value={store || String(d.store.id)}
                onChange={(e) => { setStore(e.target.value); setCart({}) }} data-testid="supplies-store">
                {stores.data.map((s) => <option key={s.id} value={s.id}>{s.name}{s.site ? ` · ${s.site}` : ''}</option>)}
              </select></div>
          )}
          <div className="flex-1 min-w-[12rem]"><label htmlFor="supplies-search" className="label">{t('supplies.search')}</label>
            <div className="relative"><Search size={15} className="absolute start-2.5 top-1/2 -translate-y-1/2 text-slate-500" aria-hidden="true" />
              <input id="supplies-search" type="search" className="input ps-8 min-h-11 sm:min-h-0" value={text} onChange={(e) => setText(e.target.value)} data-testid="supplies-search" /></div></div>
        </div>
        {d.categories.length > 0 && (
          <div className="flex gap-2 overflow-x-auto scroll-thin pb-1" role="group" aria-label={t('supplies.category')}>
            {[{ id: '', name: t('supplies.all') }, ...d.categories].map((c) => (
              <button key={c.id || 'all'} type="button" aria-pressed={String(cat) === String(c.id)} onClick={() => setCat(c.id ? String(c.id) : '')}
                className={`chip whitespace-nowrap min-h-11 sm:min-h-0 ${String(cat) === String(c.id) ? 'bg-brand-600 text-white' : ''}`} data-testid={`supplies-cat-${c.id || 'all'}`}>{c.name}</button>
            ))}
          </div>
        )}
        {!d.items.length ? (
          <div className="card"><EmptyState icon={PackageX} title={q || cat ? t('supplies.no_match') : t('supplies.no_items')} text={q || cat ? '' : t('supplies.no_items_text')} testid="supplies-no-items" /></div>
        ) : (
          <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2" data-testid="supplies-items">
            {d.items.map((i) => (
              <li key={i.id} className="card p-3 flex flex-col gap-2" data-testid={`supplies-item-${i.id}`}>
                <div className="min-w-0">
                  <p className="font-medium text-slate-900 [overflow-wrap:anywhere]"><bdi>{i.name}</bdi></p>
                  <p className="text-xs text-slate-600">{i.code} · {t(`supplies.unit.${i.unit}`)}{i.category ? ` · ${i.category}` : ''}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2 justify-between">
                  <Chip tone={i.available ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-900'} testid={`supplies-avail-${i.id}`}>
                    {i.available ? t('supplies.in_stock') : t('supplies.back_order')}</Chip>
                  <QtyControl item={i} qty={cart[i.id] || 0} onChange={(n) => setQty(i.id, n)} />
                </div>
                {i.max_per_request != null && <p className="text-xs text-slate-600">{t('supplies.max', { n: num(i.max_per_request) })}</p>}
              </li>
            ))}
          </ul>
        )}
      </div>
      <section className="card p-4 space-y-3 lg:sticky lg:top-2" aria-labelledby="supplies-cart-h" data-testid="supplies-cart">
        <h2 id="supplies-cart-h" className="section-title flex items-center gap-2"><ShoppingBasket size={17} aria-hidden="true" /> {t('supplies.cart')}</h2>
        {!chosen.length ? <p className="text-sm text-slate-600">{t('supplies.cart_empty')}</p> : (
          <>
            <p className="text-sm text-slate-700" role="status">{chosen.length === 1 ? t('supplies.items_one') : t('supplies.items', { n: chosen.length })}</p>
            <ul className="divide-y divide-slate-100">
              {chosen.map(([id, n]) => (
                <li key={id} className="py-1.5 flex items-center gap-2 text-sm">
                  <bdi className="min-w-0 flex-1 [overflow-wrap:anywhere]">{names[id]?.name}</bdi>
                  <span className="text-slate-700">{n} {names[id]?.unit ? t(`supplies.unit.${names[id].unit}`) : ''}</span>
                  <button type="button" className="btn-icon text-red-700" onClick={() => setQty(id, 0)} aria-label={t('supplies.remove', { name: names[id]?.name || '' })} title={t('supplies.remove', { name: names[id]?.name || '' })}><Trash2 size={15} aria-hidden="true" /></button>
                </li>
              ))}
            </ul>
          </>
        )}
        <div><label htmlFor="supplies-note" className="label">{t('supplies.note')} <span className="font-normal text-slate-500">({t('supplies.optional')})</span></label>
          <textarea id="supplies-note" className="input" rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} data-testid="supplies-note" /></div>
        <button type="button" className="btn-primary w-full min-h-11 sm:min-h-0" disabled={!chosen.length || send.isPending} onClick={() => send.mutate()} data-testid="supplies-send">
          {send.isPending ? <><Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> {t('supplies.sending')}</> : t('supplies.send')}
        </button>
      </section>
    </div>
  )
}

/* ─────────────────────────────── one request (mine or my team's) */

function RequestCard({ r, team = false, focus = false, children }) {
  const { t, fmtDate } = useI18n()
  const ref = useRef(null)
  useEffect(() => { if (focus) ref.current?.scrollIntoView?.({ block: 'center' }) }, [focus])
  const noManager = r.status !== 'submitted' && !r.approver_id && r.decision_note
  return (
    <li ref={ref} className={`card p-3 space-y-2 ${focus ? 'ring-2 ring-brand-500/40' : ''}`} data-testid={`supplies-request-${r.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-900">{t('supplies.request_n', { n: r.id })}</span>
        <Chip tone={STATUS_TONE[r.status]} testid={`supplies-status-${r.id}`}>{t(`supplies.status.${r.status}`)}</Chip>
        <span className="ms-auto text-xs text-slate-600">{t('supplies.sent_on', { date: fmtDate(r.submitted_at, { day: 'numeric', month: 'short' }) })}</span>
      </div>
      <p className="text-sm text-slate-600 [overflow-wrap:anywhere]"><bdi>{team ? t('supplies.from', { name: r.requester }) : r.store}</bdi></p>
      <ul className="divide-y divide-slate-100">
        {r.lines.map((ln) => (
          <li key={ln.id} className="py-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" data-testid={`supplies-line-${ln.id}`}>
            <bdi className="min-w-[8rem] flex-1 font-medium text-slate-800 [overflow-wrap:anywhere]">{ln.name}</bdi>
            <span className="text-slate-600 text-xs">
              {t('supplies.asked', { n: num(ln.qty_requested) })}
              {ln.qty_approved != null && ` · ${t('supplies.approved_n', { n: num(ln.qty_approved) })}`}
              {ln.qty_issued > 0 && ` · ${t('supplies.issued_n', { n: num(ln.qty_issued) })}`}
            </span>
            {r.status !== 'submitted' && <Chip tone={LINE_TONE[ln.status]} testid={`supplies-line-status-${ln.id}`}>{t(`supplies.line.${ln.status}`)}</Chip>}
          </li>
        ))}
      </ul>
      {noManager ? <p className="text-xs text-slate-600">{t('supplies.no_manager')}</p>
        : r.decision_note && <p className="text-xs text-slate-700 [overflow-wrap:anywhere]">{t('supplies.note_from', { note: r.decision_note })}</p>}
      {children}
    </li>
  )
}

function MineTab({ focus }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [cancelling, setCancelling] = useState(null)
  const q = useQuery({ queryKey: ['supplies-mine'], queryFn: () => api.get('/api/supplies/requests').then((r) => r.data) })
  const cancel = useMutation({
    mutationFn: (id) => api.post(`/api/supplies/requests/${id}/cancel`).then((r) => r.data),
    onSuccess: () => { toast.success(t('supplies.cancelled_ok')); setCancelling(null); qc.invalidateQueries({ queryKey: ['supplies-mine'] }) },
    onError: (e) => toast.error(errorText(e, t('supplies.save_error'))),
  })
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="supplies-mine-error" />
  if (q.isLoading) return <LoadingSpinner />
  if (!q.data.length) return <div className="card"><EmptyState icon={Inbox} title={t('supplies.none_mine')} text={t('supplies.none_mine_text')} testid="supplies-mine-empty" /></div>
  return (
    <>
      <ul className="space-y-2" data-testid="supplies-mine">
        {q.data.map((r) => (
          <RequestCard key={r.id} r={r} focus={String(r.id) === focus}>
            {['submitted', 'approved'].includes(r.status) && r.lines.every((ln) => !ln.qty_issued) && (
              <div className="flex justify-end">
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setCancelling(r)} data-testid={`supplies-cancel-${r.id}`}>{t('supplies.cancel')}</button>
              </div>
            )}
          </RequestCard>
        ))}
      </ul>
      {cancelling && (
        <ConfirmDialog title={t('supplies.cancel_q')} danger busy={cancel.isPending} confirmLabel={t('supplies.cancel')} cancelLabel={t('supplies.keep')}
          testid="supplies-cancel-dialog" onConfirm={() => cancel.mutate(cancelling.id)} onClose={() => setCancelling(null)}>
          <p>{t('supplies.request_n', { n: cancelling.id })}: {t('supplies.cancel_text')}</p>
        </ConfirmDialog>
      )}
    </>
  )
}

/* ─────────────────────────────── team requests (managers, stand-ins) */

function RejectModal({ r, onClose, onDone }) {
  const { t } = useI18n()
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.post(`/api/supplies/requests/${r.id}/reject`, { note: note.trim() }).then((x) => x.data),
    onSuccess: () => { toast.success(t('supplies.rejected_ok')); onDone() },
    onError: (e) => setErr(errorText(e, t('supplies.save_error'))),
  })
  const submit = (e) => { e.preventDefault(); if (!note.trim()) return setErr(t('supplies.reason_req')); setErr(''); save.mutate() }
  return (
    <Modal title={t('supplies.reject_title')} titleId="supplies-reject-title" onClose={onClose} testid="supplies-reject-modal">
      <form onSubmit={submit} noValidate className="space-y-3">
        <p className="text-sm text-slate-700">{t('supplies.request_n', { n: r.id })} · <bdi>{r.requester}</bdi></p>
        <div><label htmlFor="supplies-reject-note" className="label label-req">{t('supplies.reason')}</label>
          <textarea id="supplies-reject-note" className="input" rows={3} maxLength={300} value={note} onChange={(e) => { setNote(e.target.value); if (err) setErr('') }}
            {...invalidProps('supplies-reject-note', err)} data-testid="supplies-reject-note" />
          {err && <p id="supplies-reject-note-error" className="field-error" role="alert">{err}</p>}</div>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>{t('supplies.cancel_btn')}</button>
          <button type="submit" className="btn bg-red-600 text-white hover:bg-red-700 min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="supplies-reject-save">{t('supplies.reject')}</button>
        </div>
      </form>
    </Modal>
  )
}

function TeamCard({ r, focus, onRejecting }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [qty, setQty] = useState(() => Object.fromEntries(r.lines.map((ln) => [ln.id, Number(ln.qty_requested)])))
  const approve = useMutation({
    mutationFn: () => api.post(`/api/supplies/requests/${r.id}/approve`, { lines: r.lines.map((ln) => ({ id: ln.id, qty: Number(qty[ln.id] || 0) })) }).then((x) => x.data),
    onSuccess: () => { toast.success(t('supplies.approved_ok')); qc.invalidateQueries({ queryKey: ['supplies-team'] }); qc.invalidateQueries({ queryKey: ['inbox'] }) },
    onError: (e) => toast.error(errorText(e, t('supplies.save_error'))),
  })
  return (
    <RequestCard r={r} team focus={focus}>
      {r.status === 'submitted' && (
        <>
          <div className="space-y-2">
            {r.lines.map((ln) => (
              <div key={ln.id} className="flex items-center gap-2 text-sm">
                <label htmlFor={`supplies-approve-qty-${ln.id}`} className="min-w-0 flex-1 text-slate-700 [overflow-wrap:anywhere]">{t('supplies.approve_qty', { name: ln.name })}</label>
                <input id={`supplies-approve-qty-${ln.id}`} type="number" inputMode="numeric" min={0} max={ln.qty_requested} className="input w-20 text-center min-h-11 sm:min-h-0"
                  value={qty[ln.id]} onChange={(e) => setQty((x) => ({ ...x, [ln.id]: Math.max(0, Math.min(Number(ln.qty_requested), Number(e.target.value) || 0)) }))}
                  data-testid={`supplies-approve-qty-${ln.id}`} />
              </div>
            ))}
          </div>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => onRejecting(r)} data-testid={`supplies-reject-${r.id}`}>{t('supplies.reject')}</button>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={approve.isPending} onClick={() => approve.mutate()} data-testid={`supplies-approve-${r.id}`}>
              {approve.isPending ? t('supplies.approving') : t('supplies.approve')}</button>
          </div>
        </>
      )}
    </RequestCard>
  )
}

function TeamTab({ focus }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [which, setWhich] = useState('submitted')
  const [rejecting, setRejecting] = useState(null)
  const q = useQuery({ queryKey: ['supplies-team', which], queryFn: () => api.get('/api/supplies/team-requests', { params: { status: which || undefined } }).then((r) => r.data) })
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="supplies-team-error" />
  return (
    <div className="space-y-3">
      <div className="flex gap-2" role="group" aria-label={t('supplies.tab.team')}>
        {[['submitted', t('supplies.f.waiting')], ['', t('supplies.f.all')]].map(([k, l]) => (
          <button key={k || 'all'} type="button" aria-pressed={which === k} onClick={() => setWhich(k)}
            className={`chip min-h-11 sm:min-h-0 ${which === k ? 'bg-brand-600 text-white' : ''}`} data-testid={`supplies-team-f-${k || 'all'}`}>{l}</button>
        ))}
      </div>
      {q.isLoading ? <LoadingSpinner /> : !q.data.length ? (
        <div className="card"><EmptyState icon={Inbox} title={t('supplies.team_none')} text={t('supplies.team_none_text')} testid="supplies-team-empty" /></div>
      ) : (
        <ul className="space-y-2" data-testid="supplies-team">
          {q.data.map((r) => <TeamCard key={r.id} r={r} focus={String(r.id) === focus} onRejecting={setRejecting} />)}
        </ul>
      )}
      {rejecting && <RejectModal r={rejecting} onClose={() => setRejecting(null)}
        onDone={() => { setRejecting(null); qc.invalidateQueries({ queryKey: ['supplies-team'] }); qc.invalidateQueries({ queryKey: ['inbox'] }) }} />}
    </div>
  )
}

export default function Supplies() {
  const { t } = useI18n()
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const me = useQuery({ queryKey: ['supplies-me'], queryFn: () => api.get('/api/supplies/me').then((r) => r.data) })
  const team = useQuery({ queryKey: ['supplies-team', 'submitted'], queryFn: () => api.get('/api/supplies/team-requests', { params: { status: 'submitted' } }).then((r) => r.data) })
  const showTeam = !!me.data?.manager || (team.data || []).length > 0 || params.get('tab') === 'team'
  const tabs = useMemo(() => [
    { id: 'request', label: t('supplies.tab.request'), testid: 'supplies-tab-request' },
    { id: 'mine', label: t('supplies.tab.mine'), testid: 'supplies-tab-mine' },
    { id: 'team', label: t('supplies.tab.team'), testid: 'supplies-tab-team', hidden: !showTeam,
      badge: (team.data || []).length > 0 && <span className="rounded-full bg-brand-600 text-white text-[10px] px-1.5" aria-label={`${team.data.length} ${t('supplies.f.waiting')}`}>{team.data.length}</span> },
  ], [t, showTeam, team.data])
  const tab = ['request', 'mine', 'team'].includes(params.get('tab')) ? params.get('tab') : 'request'
  const focus = params.get('request')
  if (me.isError) return <LoadError error={me.error} onRetry={me.refetch} retrying={me.isFetching} testId="supplies-me-error" />
  if (me.isLoading) return <LoadingSpinner />
  return (
    <div className="space-y-4 max-w-6xl" data-testid="supplies-page">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[14rem]">
          <h1 className="page-title flex items-center gap-2"><ShoppingBasket size={22} className="text-brand-600" aria-hidden="true" /> {t('supplies.title')}</h1>
          <p className="page-subtitle">{t('supplies.intro')}</p>
        </div>
        {can('supplies.desk') && <Link to="/supplies/desk" className="btn-secondary min-h-11 sm:min-h-0" data-testid="supplies-desk-link"><Warehouse size={15} aria-hidden="true" /> {t('supplies.desk')}</Link>}
      </div>
      <Tabs label={t('supplies.title')} value={tab} onChange={(k) => setParams(k === 'request' ? {} : { tab: k })} tabs={tabs} />
      {tab === 'request' && <RequestTab me={me.data} onSent={(id) => setParams({ tab: 'mine', request: String(id) })} />}
      {tab === 'mine' && <MineTab focus={focus} />}
      {tab === 'team' && <TeamTab focus={focus} />}
    </div>
  )
}
