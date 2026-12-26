import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { PackageCheck, Truck, ArrowLeftRight, ClipboardList, Plus, Trash2, Undo2, XCircle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { Modal } from './salaryCommon'
import { Field } from './hiringCommon'
import { ADJUST_KIND, Chip, DownloadButton, ORDER_STATUS, REQUEST_STATUS, StorePicker, Table, amount, day, qty, useStoreParam, when } from './suppliesCommon'

/* §76: the storekeeper's work on the Supplies Desk: issue approved requests (in part: the rest is back-ordered),
 * receive approved orders, transfer to another store of the company, count (blind) and adjust. Buyers approve the
 * adjustments above the limit here too. */

const toNum = (v) => (v === '' || v == null ? 0 : Number(v))

function ReasonModal({ title, needQty, max, onClose, onSave, busy, testid }) {
  const [n, setN] = useState(needQty ? String(max) : '')
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const submit = (e) => {
    e.preventDefault()
    if (needQty && !(toNum(n) > 0 && toNum(n) <= max)) return setErr(`Between 1 and ${max}`)
    if (!reason.trim()) return setErr('Give the reason')
    onSave({ qty: toNum(n), reason: reason.trim() }, setErr)
  }
  return (
    <Modal title={title} titleId={`${testid}-title`} onClose={onClose} testid={testid}>
      <form onSubmit={submit} noValidate className="space-y-3">
        {needQty && <Field id={`${testid}-qty`} label="Quantity" required><input id={`${testid}-qty`} type="number" min={0} step="any" className="input min-h-11 sm:min-h-0" value={n} onChange={(e) => setN(e.target.value)} data-testid={`${testid}-qty`} /></Field>}
        <Field id={`${testid}-reason`} label="Reason" required><textarea id={`${testid}-reason`} className="input" rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`${testid}-reason`} /></Field>
        {err && <p className="field-error" role="alert">{err}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid={`${testid}-save`}>{busy ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────── issue */

function IssueCard({ r, onDone }) {
  const [n, setN] = useState(() => Object.fromEntries(r.lines.filter((l) => l.status !== 'done' && l.status !== 'cancelled')
    .map((l) => [l.id, String(Math.max(0, Math.min(l.left, l.on_hand)))])))
  const [act, setAct] = useState(null)        // {kind: 'cancel' | 'return', line}
  const issue = useMutation({
    mutationFn: () => api.post(`/api/supplies/requests/${r.id}/issue`, { lines: Object.entries(n).filter(([, v]) => toNum(v) > 0).map(([id, v]) => ({ id: Number(id), qty: toNum(v) })) }).then((x) => x.data),
    onSuccess: (d) => { toast.success(d.status === 'issued' ? 'Issued' : 'Issued in part: the rest is back-ordered'); onDone() },
    onError: (e) => toast.error(errorText(e, 'Could not issue')),
  })
  const lineAct = useMutation({
    mutationFn: ({ line, kind, body }) => api.post(`/api/supplies/request-lines/${line.id}/${kind}`, body).then((x) => x.data),
    onSuccess: () => { toast.success('Saved'); setAct(null); onDone() },
  })
  const open = r.lines.filter((l) => l.status !== 'done' && l.status !== 'cancelled')
  return (
    <li className="card p-3 space-y-2" data-testid={`sup-issue-${r.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">Request {r.id}</span><span className="text-sm text-slate-700">{r.requester}</span>
        <Chip tone={r.ready ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-900'}>{r.ready ? 'Ready to Issue' : 'Waiting for Stock'}</Chip>
        <span className="ms-auto text-xs text-slate-600">{REQUEST_STATUS[r.status]}{r.decided_at ? ` · ${day(r.decided_at)}` : ''}</span>
      </div>
      {r.note && <p className="text-xs text-slate-600 [overflow-wrap:anywhere]">Note: {r.note}</p>}
      <ul className="divide-y divide-slate-100">
        {r.lines.map((l) => (
          <li key={l.id} className="py-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" data-testid={`sup-issue-line-${l.id}`}>
            <span className="min-w-[10rem] flex-1 [overflow-wrap:anywhere]">{l.name} <span className="text-xs text-slate-600">({l.code})</span></span>
            <span className="text-xs text-slate-600">Approved {qty(l.qty_approved)} · Issued {qty(l.qty_issued)} · On hand {qty(l.on_hand)}</span>
            {l.status === 'back_ordered' && <Chip tone="bg-amber-50 text-amber-900">Back-Ordered</Chip>}
            {l.id in n && (
              <input type="number" min={0} max={l.left} step="any" className="input w-20 text-center min-h-11 sm:min-h-0" value={n[l.id]} aria-label={`Issue how many of ${l.name}`}
                onChange={(e) => setN((x) => ({ ...x, [l.id]: e.target.value }))} data-testid={`sup-issue-qty-${l.id}`} />
            )}
            {l.id in n && <button type="button" className="btn-icon" onClick={() => setAct({ kind: 'cancel', line: l })} aria-label={`Cancel the line ${l.name}`} title="Cancel Line" data-testid={`sup-line-cancel-${l.id}`}><XCircle size={15} aria-hidden="true" /></button>}
            {l.qty_issued > l.qty_returned && <button type="button" className="btn-icon" onClick={() => setAct({ kind: 'return', line: l })} aria-label={`Return ${l.name}`} title="Return to Store" data-testid={`sup-line-return-${l.id}`}><Undo2 size={15} aria-hidden="true" /></button>}
          </li>
        ))}
      </ul>
      {open.length > 0 && (
        <div className="flex justify-end">
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={issue.isPending} onClick={() => issue.mutate()} data-testid={`sup-issue-btn-${r.id}`}><PackageCheck size={15} aria-hidden="true" /> {issue.isPending ? 'Issuing…' : 'Issue'}</button>
        </div>
      )}
      {act && (
        <ReasonModal title={act.kind === 'cancel' ? `Cancel the Line: ${act.line.name}` : `Return to Store: ${act.line.name}`} testid={`sup-line-${act.kind}`}
          needQty={act.kind === 'return'} max={act.line.qty_issued - act.line.qty_returned} busy={lineAct.isPending} onClose={() => setAct(null)}
          onSave={(v, setErr) => lineAct.mutate({ line: act.line, kind: act.kind, body: act.kind === 'return' ? v : { reason: v.reason } }, { onError: (e) => setErr(errorText(e, 'Could not save it')) })} />
      )}
    </li>
  )
}

function IssueTab({ me }) {
  const qc = useQueryClient()
  const [store, choose, stores] = useStoreParam(me, true)
  const [find, setFind] = useState('')
  const q = useQuery({ queryKey: ['sup-queue', store?.id], enabled: !!store, queryFn: () => api.get('/api/supplies/issue-queue', { params: { store_id: store.id } }).then((r) => r.data) })
  const one = useQuery({ queryKey: ['sup-request', find], enabled: /^\d+$/.test(find), retry: false, queryFn: () => api.get(`/api/supplies/requests/${find}`).then((r) => r.data) })
  const done = () => { qc.invalidateQueries({ queryKey: ['sup-queue'] }); qc.invalidateQueries({ queryKey: ['sup-request'] }); qc.invalidateQueries({ queryKey: ['sup-stock'] }) }
  if (!store) return <div className="card"><EmptyState icon={PackageCheck} title="You keep no store" compact /></div>
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <StorePicker stores={stores} value={store.id} onChange={choose} id="sup-issue-store" />
        <div><label htmlFor="sup-find" className="label">Find a Request (to return items)</label>
          <input id="sup-find" inputMode="numeric" className="input w-40 min-h-11 sm:min-h-0" placeholder="Request number" value={find} onChange={(e) => setFind(e.target.value.replace(/\D/g, ''))} data-testid="sup-find" /></div>
      </div>
      {find && one.data && <ul><IssueCard key={`f-${one.data.id}`} r={one.data} onDone={done} /></ul>}
      {find && one.isError && <p className="text-sm text-slate-600" role="status">No request {find} at your stores.</p>}
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : q.isLoading ? <LoadingSpinner /> : !q.data.length
        ? <div className="card"><EmptyState icon={PackageCheck} title="Nothing to issue" text="Approved requests for this store show here." compact testid="sup-issue-empty" /></div>
        : <ul className="space-y-2" data-testid="sup-issue-list">{q.data.map((r) => <IssueCard key={r.id} r={r} onDone={done} />)}</ul>}
    </div>
  )
}

/* ─────────────────────────────── receive */

function ReceiveCard({ o, onDone }) {
  const d = useQuery({ queryKey: ['sup-order', o.id], queryFn: () => api.get(`/api/supplies/orders/${o.id}`).then((r) => r.data) })
  const [n, setN] = useState({})
  const [note, setNote] = useState('')
  const receive = useMutation({
    mutationFn: () => api.post(`/api/supplies/orders/${o.id}/receive`, { delivery_note: note.trim() || null,
      lines: Object.entries(n).filter(([, v]) => toNum(v) > 0).map(([id, v]) => ({ id: Number(id), qty: toNum(v) })) }).then((x) => x.data),
    onSuccess: (x) => { toast.success(x.status === 'received' ? 'Received in full' : 'Received in part'); setN({}); setNote(''); onDone() },
    onError: (e) => toast.error(errorText(e, 'Could not receive it')),
  })
  const [label, tone] = ORDER_STATUS[o.status]
  return (
    <li className="card p-3 space-y-2" data-testid={`sup-receive-${o.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{o.number}</span><span className="text-sm text-slate-700">{o.supplier}</span><Chip tone={tone}>{label}</Chip>
        <span className="ms-auto text-xs text-slate-600">{o.expected_date ? `Expected ${o.expected_date}` : ''}</span>
      </div>
      {d.isLoading ? <LoadingSpinner /> : d.data && (
        <ul className="divide-y divide-slate-100">
          {d.data.lines_detail.map((l) => {
            const left = l.qty - l.qty_received
            return (
              <li key={l.id} className="py-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <span className="min-w-[10rem] flex-1 [overflow-wrap:anywhere]">{l.name} <span className="text-xs text-slate-600">({l.code})</span></span>
                <span className="text-xs text-slate-600">Ordered {qty(l.qty)} · Received {qty(l.qty_received)}</span>
                {left > 0 && <input type="number" min={0} max={left} step="any" className="input w-20 text-center min-h-11 sm:min-h-0" value={n[l.id] ?? ''} placeholder={String(left)}
                  aria-label={`Received now of ${l.name}`} onChange={(e) => setN((x) => ({ ...x, [l.id]: e.target.value }))} data-testid={`sup-receive-qty-${l.id}`} />}
              </li>
            )
          })}
        </ul>
      )}
      <div className="flex flex-wrap items-end justify-end gap-2">
        <div><label htmlFor={`sup-dn-${o.id}`} className="label">Delivery Note</label><input id={`sup-dn-${o.id}`} className="input min-h-11 sm:min-h-0" maxLength={100} value={note} onChange={(e) => setNote(e.target.value)} /></div>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={receive.isPending || !Object.values(n).some((v) => toNum(v) > 0)} onClick={() => receive.mutate()} data-testid={`sup-receive-btn-${o.id}`}>
          <Truck size={15} aria-hidden="true" /> {receive.isPending ? 'Saving…' : 'Receive'}</button>
      </div>
    </li>
  )
}

function ReceiveTab({ me }) {
  const qc = useQueryClient()
  const [store, choose, stores] = useStoreParam(me, true)
  const q = useQuery({ queryKey: ['sup-orders', 'receive', store?.id], enabled: !!store, queryFn: () => api.get('/api/supplies/orders', { params: { store_id: store.id, status: 'approved,part_received' } }).then((r) => r.data) })
  const done = () => { qc.invalidateQueries({ queryKey: ['sup-orders'] }); qc.invalidateQueries({ queryKey: ['sup-order'] }); qc.invalidateQueries({ queryKey: ['sup-stock'] }); qc.invalidateQueries({ queryKey: ['sup-queue'] }) }
  if (!store) return <div className="card"><EmptyState icon={Truck} title="You keep no store" compact /></div>
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3"><StorePicker stores={stores} value={store.id} onChange={choose} id="sup-receive-store" /></div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : q.isLoading ? <LoadingSpinner /> : !q.data.length
        ? <div className="card"><EmptyState icon={Truck} title="Nothing to receive" text="Orders a buyer approved for this store show here." compact testid="sup-receive-empty" /></div>
        : <ul className="space-y-2">{q.data.map((o) => <ReceiveCard key={o.id} o={o} onDone={done} />)}</ul>}
    </div>
  )
}

/* ─────────────────────────────── transfers */

function useItems(entityId) {
  return useQuery({ queryKey: ['sup-items', entityId, 'active'], enabled: !!entityId, queryFn: () => api.get('/api/supplies/items', { params: { entity_id: entityId, active: true } }).then((r) => r.data) })
}

function TransfersTab({ me }) {
  const qc = useQueryClient()
  const [store, choose, stores] = useStoreParam(me, true)
  const others = (me.stores || []).filter((s) => store && s.entity_id === store.entity_id && s.id !== store.id)
  const items = useItems(store?.entity_id)
  const [to, setTo] = useState('')
  const [lines, setLines] = useState([{ item_id: '', qty: '' }])
  const [note, setNote] = useState('')
  const recent = useQuery({ queryKey: ['sup-ledger', 'transfers', store?.id], enabled: !!store, queryFn: () => api.get('/api/supplies/ledger', { params: { store_id: store.id, kind: 'transfer_out' } }).then((r) => r.data) })
  const send = useMutation({
    mutationFn: () => api.post('/api/supplies/transfers', { from_store_id: store.id, to_store_id: Number(to), note: note.trim() || null,
      lines: lines.filter((l) => l.item_id && toNum(l.qty) > 0).map((l) => ({ item_id: Number(l.item_id), qty: toNum(l.qty) })) }).then((r) => r.data),
    onSuccess: () => { toast.success('Transferred'); setLines([{ item_id: '', qty: '' }]); setNote(''); qc.invalidateQueries({ queryKey: ['sup-ledger'] }); qc.invalidateQueries({ queryKey: ['sup-stock'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not transfer')),
  })
  if (!store) return <div className="card"><EmptyState icon={ArrowLeftRight} title="You keep no store" compact /></div>
  const ok = to && lines.some((l) => l.item_id && toNum(l.qty) > 0)
  return (
    <div className="space-y-3">
      <section className="card p-4 space-y-3" aria-labelledby="sup-tr-h">
        <h2 id="sup-tr-h" className="section-title">Move Stock to Another Store</h2>
        <div className="flex flex-wrap items-end gap-3">
          <StorePicker stores={stores} value={store.id} onChange={choose} id="sup-tr-from" label="From" />
          <div><label htmlFor="sup-tr-to" className="label label-req">To</label>
            <select id="sup-tr-to" className="input min-h-11 sm:min-h-0" value={to} onChange={(e) => setTo(e.target.value)} data-testid="sup-tr-to">
              <option value="">Choose…</option>{others.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></div>
        </div>
        {!others.length && <p className="text-sm text-slate-600">Your company has no other store.</p>}
        {lines.map((l, i) => (
          <div key={i} className="flex flex-wrap items-end gap-2">
            <div className="flex-1 min-w-[12rem]"><label htmlFor={`sup-tr-item-${i}`} className="label">Item</label>
              <select id={`sup-tr-item-${i}`} className="input min-h-11 sm:min-h-0" value={l.item_id} onChange={(e) => setLines((x) => x.map((y, j) => (j === i ? { ...y, item_id: e.target.value } : y)))} data-testid={`sup-tr-item-${i}`}>
                <option value="">Choose…</option>{(items.data || []).map((it) => <option key={it.id} value={it.id}>{it.name} ({it.code})</option>)}
              </select></div>
            <div><label htmlFor={`sup-tr-qty-${i}`} className="label">Quantity</label>
              <input id={`sup-tr-qty-${i}`} type="number" min={0} step="any" className="input w-24 min-h-11 sm:min-h-0" value={l.qty} onChange={(e) => setLines((x) => x.map((y, j) => (j === i ? { ...y, qty: e.target.value } : y)))} data-testid={`sup-tr-qty-${i}`} /></div>
            {lines.length > 1 && <button type="button" className="btn-icon text-red-700" onClick={() => setLines((x) => x.filter((_, j) => j !== i))} aria-label="Remove the line" title="Remove"><Trash2 size={15} aria-hidden="true" /></button>}
          </div>
        ))}
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setLines((x) => [...x, { item_id: '', qty: '' }])}><Plus size={14} aria-hidden="true" /> Add a Line</button>
        <div><label htmlFor="sup-tr-note" className="label">Note</label><input id="sup-tr-note" className="input min-h-11 sm:min-h-0" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></div>
        <div className="flex justify-end"><button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={!ok || send.isPending} onClick={() => send.mutate()} data-testid="sup-tr-send"><ArrowLeftRight size={15} aria-hidden="true" /> {send.isPending ? 'Moving…' : 'Transfer'}</button></div>
      </section>
      <h2 className="section-title">Sent from {store.name}</h2>
      {recent.isLoading ? <LoadingSpinner /> : !(recent.data || []).length ? <p className="text-sm text-slate-600">No transfers yet.</p> : (
        <Table head={['When', 'Item', ['Quantity', true], ['Value', true], 'Transfer', 'By']} testid="sup-transfers">
          {recent.data.map((r) => <tr key={r.id}><td className="p-2">{when(r.at)}</td><td className="p-2">{r.item}</td><td className="p-2 text-end">{qty(-r.qty)}</td><td className="p-2 text-end">{amount(-r.value, r.currency)}</td><td className="p-2">{r.transfer_no}</td><td className="p-2">{r.by}</td></tr>)}
        </Table>
      )}
    </div>
  )
}

/* ─────────────────────────────── counts and adjustments */

function CountForm({ store }) {
  const qc = useQueryClient()
  const items = useItems(store.entity_id)
  const local = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16) }
  const [at, setAt] = useState(local)
  const [counts, setCounts] = useState({})
  const [reasons, setReasons] = useState({})
  const [asks, setAsks] = useState({})          // item id -> the server's message: a difference needs a reason
  const save = useMutation({
    mutationFn: () => api.post('/api/supplies/counts', { store_id: store.id, counted_at: new Date(at).toISOString(),
      lines: Object.entries(counts).filter(([, v]) => v !== '').map(([id, v]) => ({ item_id: Number(id), counted: toNum(v), reason: (reasons[id] || '').trim() || null })) }).then((r) => r.data),
    onSuccess: (d) => {
      toast.success(`Count saved: ${d.posted} posted, ${d.waiting} waiting for approval, ${d.unchanged} unchanged`)
      setCounts({}); setReasons({}); setAsks({})
      qc.invalidateQueries({ queryKey: ['sup-adjustments'] }); qc.invalidateQueries({ queryKey: ['sup-stock'] })
    },
    onError: (e) => {
      const list = Array.isArray(e?.response?.data?.detail) ? e.response.data.detail : []
      const per = Object.fromEntries(list.filter((x) => x.loc?.[1] === 'lines' && x.loc?.[2]).map((x) => [String(x.loc[2]), x.msg]))
      if (Object.keys(per).length) { setAsks(per); toast.error('Some counts differ from the book: give a reason for each') } else toast.error(errorText(e, 'Could not save the count'))
    },
  })
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sup-count-h">
      <div className="flex flex-wrap items-end gap-3">
        <h2 id="sup-count-h" className="section-title flex-1">Count Stock at {store.name}</h2>
        <DownloadButton url="/api/supplies/count-sheet.xlsx" params={{ store_id: store.id }} name="count-sheet.xlsx" label="Count Sheet" testid="sup-count-sheet" />
      </div>
      <p className="text-sm text-slate-600">A blind count: type what you count; the book quantity is not shown. Leave an item empty to skip it.</p>
      <div><label htmlFor="sup-count-at" className="label">Counted At</label><input id="sup-count-at" type="datetime-local" className="input min-h-11 sm:min-h-0 sm:w-64" value={at} onChange={(e) => setAt(e.target.value)} data-testid="sup-count-at" /></div>
      {items.isLoading ? <LoadingSpinner /> : (
        <ul className="divide-y divide-slate-100" data-testid="sup-count-list">
          {(items.data || []).map((it) => (
            <li key={it.id} className="py-1.5 space-y-1">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <label htmlFor={`sup-count-${it.id}`} className="min-w-0 flex-1 [overflow-wrap:anywhere]">{it.name} <span className="text-xs text-slate-600">({it.code}, {it.unit})</span></label>
                <input id={`sup-count-${it.id}`} type="number" min={0} step="any" className="input w-24 text-center min-h-11 sm:min-h-0" value={counts[it.id] ?? ''}
                  onChange={(e) => setCounts((x) => ({ ...x, [it.id]: e.target.value }))} data-testid={`sup-count-${it.id}`} />
              </div>
              {asks[it.id] && (
                <div><label htmlFor={`sup-count-reason-${it.id}`} className="label label-req">Reason for the difference</label>
                  <input id={`sup-count-reason-${it.id}`} className="input min-h-11 sm:min-h-0" maxLength={300} value={reasons[it.id] || ''} aria-describedby={`sup-count-ask-${it.id}`}
                    onChange={(e) => setReasons((x) => ({ ...x, [it.id]: e.target.value }))} data-testid={`sup-count-reason-${it.id}`} />
                  <p id={`sup-count-ask-${it.id}`} className="field-error" role="alert">{asks[it.id]}</p></div>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="flex justify-end"><button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending || !Object.values(counts).some((v) => v !== '')} onClick={() => save.mutate()} data-testid="sup-count-save">
        <ClipboardList size={15} aria-hidden="true" /> {save.isPending ? 'Saving…' : 'Save Count'}</button></div>
    </section>
  )
}

function AdjustForm({ store }) {
  const qc = useQueryClient()
  const items = useItems(store.entity_id)
  const [f, setF] = useState({ item_id: '', kind: 'damaged', qty: '', reason: '' })
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => {
      const n = Math.abs(toNum(f.qty))
      return api.post('/api/supplies/adjustments', { store_id: store.id, item_id: Number(f.item_id), kind: f.kind, reason: f.reason.trim(),
        qty: f.kind === 'found' ? n : f.kind === 'other' ? toNum(f.qty) : -n }).then((r) => r.data)
    },
    onSuccess: (d) => { toast.success(d.status === 'posted' ? 'Adjusted' : 'Above the limit: waiting for a buyer'); setF({ item_id: '', kind: 'damaged', qty: '', reason: '' }); setErr(''); qc.invalidateQueries({ queryKey: ['sup-adjustments'] }); qc.invalidateQueries({ queryKey: ['sup-stock'] }) },
    onError: (e) => setErr(errorText(e, 'Could not save it')),
  })
  const ok = f.item_id && toNum(f.qty) !== 0 && f.reason.trim()
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sup-adj-h">
      <h2 id="sup-adj-h" className="section-title">Damaged, Expired, Lost or Found</h2>
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
        <Field id="sup-adj-item" label="Item" required className="sm:col-span-2"><select id="sup-adj-item" className="input min-h-11 sm:min-h-0" value={f.item_id} onChange={(e) => setF({ ...f, item_id: e.target.value })} data-testid="sup-adj-item">
          <option value="">Choose…</option>{(items.data || []).map((it) => <option key={it.id} value={it.id}>{it.name} ({it.code})</option>)}</select></Field>
        <Field id="sup-adj-kind" label="What Happened" required><select id="sup-adj-kind" className="input min-h-11 sm:min-h-0" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} data-testid="sup-adj-kind">
          {Object.entries(ADJUST_KIND).filter(([k]) => k !== 'count').map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field id="sup-adj-qty" label={f.kind === 'other' ? 'Change (+ / -)' : 'Quantity'} required><input id="sup-adj-qty" type="number" step="any" className="input min-h-11 sm:min-h-0" value={f.qty} onChange={(e) => setF({ ...f, qty: e.target.value })} data-testid="sup-adj-qty" /></Field>
        <Field id="sup-adj-reason" label="Reason" required className="sm:col-span-4"><input id="sup-adj-reason" className="input min-h-11 sm:min-h-0" maxLength={300} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} data-testid="sup-adj-reason" /></Field>
      </div>
      {err && <p className="field-error" role="alert">{err}</p>}
      <div className="flex justify-end"><button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={!ok || save.isPending} onClick={() => save.mutate()} data-testid="sup-adj-save">{save.isPending ? 'Saving…' : 'Save Adjustment'}</button></div>
    </section>
  )
}

function AdjustmentsList({ me }) {
  const qc = useQueryClient()
  const [which, setWhich] = useState('waiting')
  const [deciding, setDeciding] = useState(null)       // {row, approve}
  const [note, setNote] = useState('')
  const q = useQuery({ queryKey: ['sup-adjustments', which], queryFn: () => api.get('/api/supplies/adjustments', { params: { status: which || undefined } }).then((r) => r.data) })
  const decide = useMutation({
    mutationFn: () => api.post(`/api/supplies/adjustments/${deciding.row.id}/${deciding.approve ? 'approve' : 'reject'}`, { note: note.trim() || null }).then((r) => r.data),
    onSuccess: () => { toast.success(deciding.approve ? 'Approved and posted' : 'Rejected'); setDeciding(null); setNote(''); qc.invalidateQueries({ queryKey: ['sup-adjustments'] }); qc.invalidateQueries({ queryKey: ['sup-stock'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not save it')),
  })
  const entityOf = (storeId) => (me.stores.find((s) => s.id === storeId) || {}).entity_id
  const buyerOf = (row) => me.buyer_of.includes(entityOf(row.store_id))
  const curOf = (storeId) => me.companies.find((c) => c.id === entityOf(storeId))?.currency
  return (
    <section className="space-y-2" aria-labelledby="sup-adjs-h">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="sup-adjs-h" className="section-title flex-1">Adjustments</h2>
        {[['waiting', 'Waiting for Approval'], ['', 'All']].map(([k, l]) => <button key={k || 'all'} type="button" aria-pressed={which === k} onClick={() => setWhich(k)} className={`chip min-h-11 sm:min-h-0 ${which === k ? 'bg-brand-600 text-white' : ''}`} data-testid={`sup-adj-f-${k || 'all'}`}>{l}</button>)}
      </div>
      {q.isLoading ? <LoadingSpinner /> : !(q.data || []).length ? <div className="card"><EmptyState icon={ClipboardList} title={which ? 'Nothing waits for approval' : 'No adjustments yet'} compact testid="sup-adj-empty" /></div> : (
        <Table testid="sup-adjustments" minWidth="56rem" head={['Item', 'What', ['Change', true], ['Value', true], 'Reason', 'By', 'Status', '']}>
          {q.data.map((a) => (
            <tr key={a.id} data-testid={`sup-adj-${a.id}`}>
              <td className="p-2">{a.item}<p className="text-xs text-slate-600">{a.code}</p></td>
              <td className="p-2">{ADJUST_KIND[a.kind]}{a.kind === 'count' && a.book_qty != null && <p className="text-xs text-slate-600">book {qty(a.book_qty)}, counted {qty(a.counted_qty)}</p>}</td>
              <td className="p-2 text-end">{qty(a.qty)}</td><td className="p-2 text-end">{amount(a.value, curOf(a.store_id))}</td>
              <td className="p-2 text-xs [overflow-wrap:anywhere]">{a.reason}{a.decision_note && <p className="text-slate-600">Decision: {a.decision_note}</p>}</td>
              <td className="p-2">{a.raised_by_name}</td><td className="p-2">{a.status === 'waiting' ? 'Waiting' : a.status === 'posted' ? 'Posted' : 'Rejected'}</td>
              <td className="p-2 text-end whitespace-nowrap">{a.status === 'waiting' && buyerOf(a) && (
                <>
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0 me-1" onClick={() => setDeciding({ row: a, approve: false })} data-testid={`sup-adj-reject-${a.id}`}>Reject</button>
                  <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setDeciding({ row: a, approve: true })} data-testid={`sup-adj-approve-${a.id}`}>Approve</button>
                </>
              )}</td>
            </tr>
          ))}
        </Table>
      )}
      {deciding && (
        <Modal title={`${deciding.approve ? 'Approve' : 'Reject'} the Adjustment: ${deciding.row.item}`} titleId="sup-adj-decide-title" onClose={() => setDeciding(null)} testid="sup-adj-decide">
          <form onSubmit={(e) => { e.preventDefault(); decide.mutate() }} className="space-y-3">
            <p className="text-sm text-slate-700">{qty(deciding.row.qty)} {deciding.row.unit} ({ADJUST_KIND[deciding.row.kind]}): {deciding.row.reason}</p>
            <Field id="sup-adj-note" label={deciding.approve ? 'Note' : 'Why it is rejected'} required={!deciding.approve}>
              <textarea id="sup-adj-note" className="input" rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} data-testid="sup-adj-note" /></Field>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDeciding(null)}>Cancel</button>
              <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={decide.isPending || (!deciding.approve && !note.trim())} data-testid="sup-adj-decide-save">{deciding.approve ? 'Approve' : 'Reject'}</button>
            </div>
          </form>
        </Modal>
      )}
    </section>
  )
}

function CountsTab({ me }) {
  const [store, choose, stores] = useStoreParam(me, true)
  const keeper = me.storekeeper_of.length > 0
  return (
    <div className="space-y-4">
      {keeper && store && (
        <>
          <div className="flex flex-wrap items-end gap-3"><StorePicker stores={stores} value={store.id} onChange={choose} id="sup-count-store" /></div>
          <CountForm key={`c-${store.id}`} store={store} />
          <AdjustForm key={`a-${store.id}`} store={store} />
        </>
      )}
      <AdjustmentsList me={me} />
    </div>
  )
}

export default function SuppliesStoreWork({ tab, me }) {
  if (tab === 'issue') return <IssueTab me={me} />
  if (tab === 'receive') return <ReceiveTab me={me} />
  if (tab === 'transfers') return <TransfersTab me={me} />
  return <CountsTab me={me} />
}
