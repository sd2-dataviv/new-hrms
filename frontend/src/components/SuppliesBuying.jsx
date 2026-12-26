import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShoppingCart, Plus, Trash2, FileDown, Wallet, BookOpen, Pencil, Copy } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { Modal } from './salaryCommon'
import { Field } from './hiringCommon'
import { FormModal } from './FormModal'
import { downloadFile } from './taxCommon'
import { Chip, ORDER_STATUS, Table, amount, day, qty } from './suppliesCommon'

/* §76: the buyer's side of the Supplies Desk: orders (suggested by the app or raised by a storekeeper) approved within
 * the department's budget for the month, budgets per department and month, and the catalogue. */

const UNITS = ['piece', 'box', 'pack', 'packet', 'ream', 'roll', 'bottle', 'can', 'litre', 'kg', 'pair', 'set', 'carton']
const toNum = (v) => (v === '' || v == null ? 0 : Number(v))

function NoteModal({ title, label, required = true, confirm, danger, busy, onClose, onSave, testid }) {
  const [note, setNote] = useState('')
  return (
    <Modal title={title} titleId={`${testid}-title`} onClose={onClose} testid={testid}>
      <form onSubmit={(e) => { e.preventDefault(); if (!required || note.trim()) onSave(note.trim()) }} className="space-y-3">
        <Field id={`${testid}-note`} label={label} required={required}><textarea id={`${testid}-note`} className="input" rows={3} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} data-testid={`${testid}-note`} /></Field>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Back</button>
          <button type="submit" className={danger ? 'btn bg-red-600 text-white hover:bg-red-700 min-h-11 sm:min-h-0' : 'btn-primary min-h-11 sm:min-h-0'} disabled={busy || (required && !note.trim())} data-testid={`${testid}-save`}>{confirm}</button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────── one order */

function OrderPanel({ id, me, onClose }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['sup-order', id], queryFn: () => api.get(`/api/supplies/orders/${id}`).then((r) => r.data) })
  const o = q.data
  const sups = useQuery({ queryKey: ['sup-suppliers', o?.entity_id], enabled: !!o, queryFn: () => api.get('/api/supplies/suppliers', { params: { entity_id: o.entity_id } }).then((r) => r.data) })
  const [f, setF] = useState(null)
  const [picked, setPicked] = useState([])
  const [moveTo, setMoveTo] = useState('')
  const [asking, setAsking] = useState(null)        // reject | cancel | close
  useEffect(() => {
    if (o) setF({ supplier_id: o.supplier_id ? String(o.supplier_id) : '', department_id: o.department_id ? String(o.department_id) : '', expected_date: o.expected_date || '',
      note: o.note || '', lines: o.lines_detail.map((l) => ({ id: l.id, item_id: l.item_id, name: l.name, code: l.code, unit: l.unit, qty: String(l.qty), price: String(l.price), why: l.why, basis: l.basis, received: l.qty_received })) })
  }, [o])
  const refresh = () => { qc.invalidateQueries({ queryKey: ['sup-orders'] }); qc.invalidateQueries({ queryKey: ['sup-order', id] }); qc.invalidateQueries({ queryKey: ['inbox'] }) }
  const body = () => ({ supplier_id: f.supplier_id ? Number(f.supplier_id) : null, department_id: f.department_id ? Number(f.department_id) : null,
    expected_date: f.expected_date || null, note: f.note.trim() || null, lines: f.lines.map((l) => ({ id: l.id, item_id: l.item_id, qty: toNum(l.qty), price: toNum(l.price) })) })
  const dirty = !!(o && f) && JSON.stringify(body()) !== JSON.stringify({ supplier_id: o.supplier_id, department_id: o.department_id, expected_date: o.expected_date, note: o.note,
    lines: o.lines_detail.map((l) => ({ id: l.id, item_id: l.item_id, qty: l.qty, price: l.price })) })
  const save = useMutation({ mutationFn: () => api.put(`/api/supplies/orders/${id}`, body()).then((r) => r.data), onSuccess: () => { toast.success('Saved'); refresh() }, onError: (e) => toast.error(errorText(e, 'Could not save it')) })
  const act = useMutation({
    mutationFn: async ({ kind, note }) => {
      if (kind === 'approve' && dirty) await api.put(`/api/supplies/orders/${id}`, body())
      return api.post(`/api/supplies/orders/${id}/${kind}`, kind === 'approve' ? undefined : { note: note || null }).then((r) => r.data)
    },
    onSuccess: (d, v) => { toast.success({ approve: `Approved: ${d.number}`, reject: 'Rejected', cancel: 'Cancelled', close: 'Closed short' }[v.kind]); setAsking(null); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not do that')),
  })
  const move = useMutation({
    mutationFn: () => api.post(`/api/supplies/orders/${id}/move-lines`, { line_ids: picked, supplier_id: Number(moveTo) }).then((r) => r.data),
    onSuccess: () => { toast.success('Lines moved'); setPicked([]); setMoveTo(''); refresh() }, onError: (e) => toast.error(errorText(e, 'Could not move the lines')),
  })
  const pdf = async () => { const err = await downloadFile(`/api/supplies/orders/${id}.pdf`, undefined, `${o.number}.pdf`); if (err) toast.error(err) }
  const title = o ? (o.number ? `Purchase Order ${o.number}` : `Suggested Order ${o.id}`) : 'Order'
  const setLine = (i, k, v) => setF((x) => ({ ...x, lines: x.lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)) }))
  return (
    <Modal title={title} titleId="sup-order-title" onClose={onClose} testid="sup-order" wide>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : !o || !f ? <LoadingSpinner /> : (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Chip tone={ORDER_STATUS[o.status][1]} testid="sup-order-status">{ORDER_STATUS[o.status][0]}</Chip>
            <span className="text-slate-700">{o.store}</span><span className="text-slate-600">· {o.raised_by ? `raised by ${o.raised_by_name}` : 'suggested by the app'} {day(o.raised_at)}</span>
            {o.approved_at && <span className="text-slate-600">· approved by {o.approved_by_name} {day(o.approved_at)}</span>}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field id="sup-o-supplier" label="Supplier" required>
              <select id="sup-o-supplier" className="input min-h-11 sm:min-h-0" disabled={!o.can.edit} value={f.supplier_id} onChange={(e) => setF({ ...f, supplier_id: e.target.value })} data-testid="sup-o-supplier">
                <option value="">Choose…</option>{(sups.data || []).filter((s) => s.is_active || String(s.id) === f.supplier_id).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select></Field>
            <Field id="sup-o-dept" label="Charged To (Budget)" required>
              <select id="sup-o-dept" className="input min-h-11 sm:min-h-0" disabled={!o.can.edit} value={f.department_id} onChange={(e) => setF({ ...f, department_id: e.target.value })} data-testid="sup-o-dept">
                <option value="">Choose…</option>{me.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select></Field>
            <Field id="sup-o-date" label="Expected By"><input id="sup-o-date" type="date" className="input min-h-11 sm:min-h-0" disabled={!o.can.edit} value={f.expected_date} onChange={(e) => setF({ ...f, expected_date: e.target.value })} /></Field>
          </div>
          <div className="overflow-x-auto scroll-thin">
            <table className="w-full min-w-[44rem]" data-testid="sup-o-lines">
              <thead className="table-head"><tr><th className="p-2 text-start w-8"><span className="sr-only">Pick</span></th><th className="p-2 text-start">Item</th><th className="p-2 text-end">Quantity</th><th className="p-2 text-end">Price</th><th className="p-2 text-end">Amount</th><th className="p-2 text-end">Received</th><th className="p-2"><span className="sr-only">Remove</span></th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {f.lines.map((l, i) => (
                  <tr key={l.id} data-testid={`sup-o-line-${l.id}`}>
                    <td className="p-2">{o.can.approve && <input type="checkbox" checked={picked.includes(l.id)} onChange={() => setPicked((p) => (p.includes(l.id) ? p.filter((x) => x !== l.id) : [...p, l.id]))} aria-label={`Pick ${l.name}`} />}</td>
                    <td className="p-2"><span className="font-medium [overflow-wrap:anywhere]">{l.name}</span> <span className="text-xs text-slate-600">({l.code}, {l.unit})</span>{l.why && <p className="text-xs text-slate-600 [overflow-wrap:anywhere]" title={l.basis?.basis}>{l.why}</p>}</td>
                    <td className="p-2 text-end">{o.can.edit ? <input type="number" min={0} step="any" className="input w-24 text-end min-h-11 sm:min-h-0" value={l.qty} onChange={(e) => setLine(i, 'qty', e.target.value)} aria-label={`Quantity of ${l.name}`} data-testid={`sup-o-qty-${l.id}`} /> : qty(l.qty)}</td>
                    <td className="p-2 text-end">{o.can.edit ? <input type="number" min={0} step="any" className="input w-28 text-end min-h-11 sm:min-h-0" value={l.price} onChange={(e) => setLine(i, 'price', e.target.value)} aria-label={`Price of ${l.name}`} data-testid={`sup-o-price-${l.id}`} /> : amount(l.price, o.currency)}</td>
                    <td className="p-2 text-end">{amount(toNum(l.qty) * toNum(l.price), o.currency)}</td>
                    <td className="p-2 text-end">{qty(l.received)}</td>
                    <td className="p-2 text-end">{o.can.edit && f.lines.length > 1 && <button type="button" className="btn-icon text-red-700" onClick={() => setF((x) => ({ ...x, lines: x.lines.filter((_, j) => j !== i) }))} aria-label={`Remove ${l.name}`} title="Remove"><Trash2 size={15} aria-hidden="true" /></button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-end font-medium" data-testid="sup-o-total">Total {amount(f.lines.reduce((s, l) => s + toNum(l.qty) * toNum(l.price), 0), o.currency)}</p>
          {picked.length > 0 && o.can.approve && (
            <div className="flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-2">
              <div><label htmlFor="sup-o-move" className="label">Move {picked.length} line(s) to the order of</label>
                <select id="sup-o-move" className="input min-h-11 sm:min-h-0" value={moveTo} onChange={(e) => setMoveTo(e.target.value)} data-testid="sup-o-move">
                  <option value="">Choose a supplier…</option>{(sups.data || []).filter((s) => s.is_active && String(s.id) !== f.supplier_id).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select></div>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={!moveTo || move.isPending} onClick={() => move.mutate()} data-testid="sup-o-move-btn">Move Lines</button>
            </div>
          )}
          {o.budget && (
            <div className={`rounded-lg p-2 ${o.budget.budget == null || o.budget.left_after < 0 ? 'bg-amber-50 text-amber-900' : 'bg-slate-50 text-slate-700'}`} data-testid="sup-o-budget">
              {o.budget.budget == null ? `No budget for ${o.department || 'this department'} in ${o.budget.month}: a buyer sets it under Budgets before approving.`
                : `Budget ${o.budget.month}: ${amount(o.budget.budget, o.currency)} · committed ${amount(o.budget.committed, o.currency)} · this order ${amount(o.budget.this_order, o.currency)} · left after ${amount(o.budget.left_after, o.currency)}`}
            </div>
          )}
          {o.budget_amount != null && <p className="text-xs text-slate-600">Approved against the {o.budget_month} budget of {amount(o.budget_amount, o.currency)} with {amount(o.committed_before, o.currency)} already committed.</p>}
          {o.decision_note && <p className="text-xs text-slate-700 [overflow-wrap:anywhere]">Note: {o.decision_note}</p>}
          <div className="flex flex-wrap justify-end gap-2 pt-1">
            {['approved', 'part_received', 'received', 'closed'].includes(o.status) && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={pdf} data-testid="sup-o-pdf"><FileDown size={15} aria-hidden="true" /> Purchase Order PDF</button>}
            {o.can.cancel && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAsking('cancel')} data-testid="sup-o-cancel">Cancel Order</button>}
            {o.can.close && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAsking('close')} data-testid="sup-o-close">Close Short</button>}
            {o.can.edit && dirty && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={save.isPending} onClick={() => save.mutate()} data-testid="sup-o-save">{save.isPending ? 'Saving…' : 'Save Changes'}</button>}
            {o.can.approve && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAsking('reject')} data-testid="sup-o-reject">Reject</button>}
            {o.can.approve && <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={act.isPending} onClick={() => act.mutate({ kind: 'approve' })} data-testid="sup-o-approve"><ShoppingCart size={15} aria-hidden="true" /> {act.isPending ? 'Approving…' : 'Approve Order'}</button>}
          </div>
          {!o.can.approve && o.status === 'suggested' && me.storekeeper_of.includes(o.store_id) && <p className="text-xs text-slate-600 text-end">A buyer of the company approves it; nothing is ordered before that.</p>}
        </div>
      )}
      {asking && (
        <NoteModal testid={`sup-o-${asking}-modal`} title={{ reject: 'Reject the Order', cancel: 'Cancel the Order', close: 'Close the Order Short' }[asking]}
          label={{ reject: 'Why it is rejected', cancel: 'Why (optional)', close: 'Why the rest will not come' }[asking]} required={asking !== 'cancel'}
          confirm={{ reject: 'Reject', cancel: 'Cancel Order', close: 'Close Short' }[asking]} danger={asking !== 'close'} busy={act.isPending}
          onClose={() => setAsking(null)} onSave={(note) => act.mutate({ kind: asking, note })} />
      )}
    </Modal>
  )
}

function NewOrderModal({ me, onClose }) {
  const qc = useQueryClient()
  const mine = me.stores.filter((s) => s.mine)
  const [store, setStore] = useState(mine[0]?.id || '')
  const entity = mine.find((s) => s.id === Number(store))?.entity_id
  const items = useQuery({ queryKey: ['sup-items', entity, 'active'], enabled: !!entity, queryFn: () => api.get('/api/supplies/items', { params: { entity_id: entity, active: true } }).then((r) => r.data) })
  const sups = useQuery({ queryKey: ['sup-suppliers', entity], enabled: !!entity, queryFn: () => api.get('/api/supplies/suppliers', { params: { entity_id: entity } }).then((r) => r.data) })
  const [supplier, setSupplier] = useState('')
  const [lines, setLines] = useState([{ item_id: '', qty: '' }])
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.post('/api/supplies/orders', { store_id: Number(store), supplier_id: supplier ? Number(supplier) : null, note: note.trim() || null,
      lines: lines.filter((l) => l.item_id && toNum(l.qty) > 0).map((l) => ({ item_id: Number(l.item_id), qty: toNum(l.qty) })) }).then((r) => r.data),
    onSuccess: () => { toast.success('Order raised: a buyer approves it'); qc.invalidateQueries({ queryKey: ['sup-orders'] }); onClose() },
    onError: (e) => setErr(errorText(e, 'Could not raise the order')),
  })
  return (
    <Modal title="Raise an Order" titleId="sup-new-order-title" onClose={onClose} testid="sup-new-order" wide>
      <div className="space-y-3 text-sm">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field id="sup-no-store" label="Store" required><select id="sup-no-store" className="input min-h-11 sm:min-h-0" value={store} onChange={(e) => setStore(e.target.value)}>{mine.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field id="sup-no-supplier" label="Supplier" hint="a buyer can choose it"><select id="sup-no-supplier" className="input min-h-11 sm:min-h-0" value={supplier} onChange={(e) => setSupplier(e.target.value)} data-testid="sup-no-supplier">
            <option value="">Not chosen</option>{(sups.data || []).filter((s) => s.is_active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        </div>
        {lines.map((l, i) => (
          <div key={i} className="flex flex-wrap items-end gap-2">
            <div className="flex-1 min-w-[12rem]"><label htmlFor={`sup-no-item-${i}`} className="label">Item</label>
              <select id={`sup-no-item-${i}`} className="input min-h-11 sm:min-h-0" value={l.item_id} onChange={(e) => setLines((x) => x.map((y, j) => (j === i ? { ...y, item_id: e.target.value } : y)))} data-testid={`sup-no-item-${i}`}>
                <option value="">Choose…</option>{(items.data || []).map((it) => <option key={it.id} value={it.id}>{it.name} ({it.code})</option>)}</select></div>
            <div><label htmlFor={`sup-no-qty-${i}`} className="label">Quantity</label><input id={`sup-no-qty-${i}`} type="number" min={0} step="any" className="input w-24 min-h-11 sm:min-h-0" value={l.qty} onChange={(e) => setLines((x) => x.map((y, j) => (j === i ? { ...y, qty: e.target.value } : y)))} data-testid={`sup-no-qty-${i}`} /></div>
            {lines.length > 1 && <button type="button" className="btn-icon text-red-700" onClick={() => setLines((x) => x.filter((_, j) => j !== i))} aria-label="Remove the line" title="Remove"><Trash2 size={15} aria-hidden="true" /></button>}
          </div>
        ))}
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setLines((x) => [...x, { item_id: '', qty: '' }])}><Plus size={14} aria-hidden="true" /> Add a Line</button>
        <Field id="sup-no-note" label="Note"><input id="sup-no-note" className="input min-h-11 sm:min-h-0" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        {err && <p className="field-error" role="alert">{err}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending || !lines.some((l) => l.item_id && toNum(l.qty) > 0)} onClick={() => save.mutate()} data-testid="sup-no-save">{save.isPending ? 'Saving…' : 'Raise Order'}</button>
        </div>
      </div>
    </Modal>
  )
}

function OrdersTab({ me }) {
  const [params, setParams] = useSearchParams()
  const buyer = me.buyer_of.length > 0
  const [status, setStatus] = useState(buyer ? 'suggested' : '')
  const [store, setStore] = useState('')
  const [adding, setAdding] = useState(false)
  const open = Number(params.get('order')) || null
  const setOpen = (id) => { const p = new URLSearchParams(params); if (id) p.set('order', String(id)); else p.delete('order'); setParams(p, { replace: true }) }
  const q = useQuery({ queryKey: ['sup-orders', 'list', status, store], queryFn: () => api.get('/api/supplies/orders', { params: { status: status || undefined, store_id: store || undefined } }).then((r) => r.data) })
  const FILTERS = [['suggested', 'Waiting for Approval'], ['approved,part_received', 'On Order'], ['received,closed', 'Done'], ['rejected,cancelled', 'Rejected or Cancelled'], ['', 'All']]
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex gap-2 overflow-x-auto scroll-thin pb-1" role="group" aria-label="Orders">
          {FILTERS.map(([k, l]) => <button key={k || 'all'} type="button" aria-pressed={status === k} onClick={() => setStatus(k)} className={`chip whitespace-nowrap min-h-11 sm:min-h-0 ${status === k ? 'bg-brand-600 text-white' : ''}`} data-testid={`sup-orders-f-${k.split(',')[0] || 'all'}`}>{l}</button>)}
        </div>
        {me.stores.length > 1 && (
          <div><label htmlFor="sup-orders-store" className="label">Store</label>
            <select id="sup-orders-store" className="input min-h-11 sm:min-h-0" value={store} onChange={(e) => setStore(e.target.value)}><option value="">All stores</option>{me.stores.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></div>
        )}
        {me.storekeeper_of.length > 0 && <button type="button" className="btn-primary min-h-11 sm:min-h-0 ms-auto" onClick={() => setAdding(true)} data-testid="sup-new-order-btn"><Plus size={15} aria-hidden="true" /> Raise an Order</button>}
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : q.isLoading ? <LoadingSpinner /> : !q.data.length
        ? <div className="card"><EmptyState icon={ShoppingCart} title="No orders here" text="The app suggests an order when an item goes below its reorder point; storekeepers can raise one by hand." compact testid="sup-orders-empty" /></div> : (
          <Table testid="sup-orders" minWidth="56rem" head={['Order', 'Store', 'Supplier', 'Charged To', ['Lines', true], ['Total', true], 'Raised By', 'Status']}>
            {q.data.map((o) => (
              <tr key={o.id} className="hover:bg-slate-50" data-testid={`sup-order-${o.id}`}>
                <td className="p-2"><button type="button" className="font-medium text-brand-700 underline min-h-11 sm:min-h-0" onClick={() => setOpen(o.id)} data-testid={`sup-order-open-${o.id}`}>{o.number || `Suggested ${o.id}`}</button></td>
                <td className="p-2">{o.store}</td><td className="p-2">{o.supplier || <span className="text-amber-800">Not chosen</span>}</td><td className="p-2">{o.department || '-'}</td>
                <td className="p-2 text-end">{o.lines}</td><td className="p-2 text-end">{amount(o.total, o.currency)}</td><td className="p-2">{o.raised_by_name}</td>
                <td className="p-2"><Chip tone={ORDER_STATUS[o.status][1]}>{ORDER_STATUS[o.status][0]}</Chip></td>
              </tr>
            ))}
          </Table>
        )}
      {open && <OrderPanel id={open} me={me} onClose={() => setOpen(null)} />}
      {adding && <NewOrderModal me={me} onClose={() => setAdding(false)} />}
    </div>
  )
}

/* ─────────────────────────────── budgets */

function BudgetModal({ entity, year, row, month, onClose }) {
  const qc = useQueryClient()
  const cell = row.months.find((m) => m.month === month)
  const [value, setValue] = useState(cell?.budget ?? '')
  const left = 12 - Number(month.slice(5, 7))
  const [more, setMore] = useState(0)
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => {
      const m0 = Number(month.slice(5, 7))
      const months = Array.from({ length: more + 1 }, (_, i) => `${year}-${String(m0 + i).padStart(2, '0')}`)
      return api.put('/api/supplies/budgets', { entity_id: entity.id, department_id: row.department_id, months, amount: value === '' ? null : Number(value) }).then((r) => r.data)
    },
    onSuccess: () => { toast.success('Budget saved'); qc.invalidateQueries({ queryKey: ['sup-budgets'] }); qc.invalidateQueries({ queryKey: ['sup-order'] }); onClose() },
    onError: (e) => setErr(errorText(e, 'Could not save it')),
  })
  return (
    <Modal title={`Budget: ${row.department}, ${month}`} titleId="sup-budget-title" onClose={onClose} testid="sup-budget-modal">
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }} className="space-y-3 text-sm">
        <Field id="sup-budget-amount" label={`Amount (${entity.currency})`} hint="empty: no budget"><input id="sup-budget-amount" type="number" min={0} step="any" className="input min-h-11 sm:min-h-0" value={value} onChange={(e) => setValue(e.target.value)} data-testid="sup-budget-amount" /></Field>
        {left > 0 && (
          <Field id="sup-budget-more" label="Also for"><select id="sup-budget-more" className="input min-h-11 sm:min-h-0" value={more} onChange={(e) => setMore(Number(e.target.value))} data-testid="sup-budget-more">
            <option value={0}>This month only</option>{Array.from({ length: left }, (_, i) => <option key={i + 1} value={i + 1}>The next {i + 1} month(s) too</option>)}</select></Field>
        )}
        {cell?.committed != null && <p className="text-slate-600">Committed this month: {amount(cell.committed, entity.currency)}</p>}
        {err && <p className="field-error" role="alert">{err}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="sup-budget-save">{save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

function BudgetsTab({ me }) {
  const companies = me.companies.filter((c) => me.buyer_of.includes(c.id) || me.hr)
  const [company, setCompany] = useState(companies[0]?.id || '')
  const [year, setYear] = useState(new Date().getFullYear())
  const [editing, setEditing] = useState(null)
  const q = useQuery({ queryKey: ['sup-budgets', company, year], enabled: !!company, queryFn: () => api.get('/api/supplies/budgets', { params: { entity_id: company, year } }).then((r) => r.data) })
  const entity = companies.find((c) => c.id === Number(company))
  if (!companies.length) return <div className="card"><EmptyState icon={Wallet} title="No company to budget for" compact /></div>
  const months = Array.from({ length: 12 }, (_, i) => `${year}-${String(i + 1).padStart(2, '0')}`)
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        {companies.length > 1 && <div><label htmlFor="sup-b-company" className="label">Company</label><select id="sup-b-company" className="input min-h-11 sm:min-h-0" value={company} onChange={(e) => setCompany(Number(e.target.value))}>{companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>}
        <div><label htmlFor="sup-b-year" className="label">Year</label><select id="sup-b-year" className="input min-h-11 sm:min-h-0" value={year} onChange={(e) => setYear(Number(e.target.value))} data-testid="sup-b-year">
          {[year - 1, year, year + 1].map((y) => <option key={y} value={y}>{y}</option>)}</select></div>
        <p className="text-xs text-slate-600 flex-1 min-w-[14rem]">Each cell: the month's budget, and below it what approved orders committed. An order is approved only within its department's budget for the month it is approved in.</p>
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : q.isLoading || !q.data ? <LoadingSpinner /> : (
        <div className="card overflow-x-auto scroll-thin">
          <table className="w-full min-w-[56rem] text-sm" data-testid="sup-budgets">
            <thead className="table-head"><tr><th className="p-2 text-start">Department</th>{months.map((m) => <th key={m} className="p-2 text-end">{new Date(`${m}-01T00:00:00`).toLocaleString('en', { month: 'short' })}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.rows.map((r) => (
                <tr key={r.department_id}>
                  <td className="p-2 font-medium">{r.department}</td>
                  {r.months.map((c) => (
                    <td key={c.month} className="p-1 text-end">
                      <button type="button" disabled={!q.data.can_edit} onClick={() => setEditing({ row: r, month: c.month })} className="w-full rounded px-1 py-1 text-end hover:bg-slate-50 disabled:hover:bg-transparent min-h-11 sm:min-h-0"
                        aria-label={`Budget of ${r.department} for ${c.month}`} data-testid={`sup-b-${r.department_id}-${c.month}`}>
                        <span className={c.budget == null ? 'text-slate-400' : 'font-medium'}>{c.budget == null ? '-' : qty(c.budget)}</span>
                        {c.committed != null && <span className={`block text-xs ${c.budget != null && c.committed > c.budget ? 'text-red-700' : 'text-slate-600'}`}>{qty(c.committed)}</span>}
                      </button>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && entity && <BudgetModal entity={entity} year={year} row={editing.row} month={editing.month} onClose={() => setEditing(null)} />}
    </div>
  )
}

/* ─────────────────────────────── catalogue */

function CatalogueTab({ me }) {
  const qc = useQueryClient()
  const companies = me.companies.filter((c) => me.buyer_of.includes(c.id) || me.hr)
  const [company, setCompany] = useState(companies[0]?.id || '')
  const [part, setPart] = useState('items')
  const [form, setForm] = useState(null)          // {kind, row}
  const [copying, setCopying] = useState(false)
  const [from, setFrom] = useState('')
  const canWrite = me.buyer_of.includes(Number(company)) || me.hr_change
  const items = useQuery({ queryKey: ['sup-items', company, 'all'], enabled: !!company && part === 'items', queryFn: () => api.get('/api/supplies/items', { params: { entity_id: company } }).then((r) => r.data) })
  const sups = useQuery({ queryKey: ['sup-suppliers', company], enabled: !!company, queryFn: () => api.get('/api/supplies/suppliers', { params: { entity_id: company } }).then((r) => r.data) })
  const cats = useQuery({ queryKey: ['sup-categories'], queryFn: () => api.get('/api/supplies/categories').then((r) => r.data) })
  const defaults = useMutation({ mutationFn: () => api.post('/api/supplies/setup/categories/defaults').then((r) => r.data), onSuccess: () => { toast.success('Default categories added'); qc.invalidateQueries({ queryKey: ['sup-categories'] }) }, onError: (e) => toast.error(errorText(e, 'Could not add them')) })
  const copy = useMutation({ mutationFn: () => api.post('/api/supplies/items/copy', { from_entity_id: Number(from), to_entity_id: Number(company) }).then((r) => r.data), onSuccess: (d) => { toast.success(`${d.added} item(s) copied: set their prices and suppliers`); setCopying(false); qc.invalidateQueries({ queryKey: ['sup-items'] }) }, onError: (e) => toast.error(errorText(e, 'Could not copy')) })
  if (!companies.length) return <div className="card"><EmptyState icon={BookOpen} title="No company" compact /></div>
  const opt = (rows) => (rows || []).map((x) => [String(x.id), x.name])
  const FORMS = {
    items: { path: '/api/supplies/items', title: 'Item', key: ['sup-items'], blank: { code: '', name: '', category_id: '', unit: 'piece', pack_size: 1, price: 0, supplier_id: '', lead_time_days: '', max_per_request: '', requestable: true, is_active: true },
      fields: [['code', 'Code', 'text', null, { required: true, max: 30 }], ['name', 'Name', 'text', null, { required: true, max: 120 }],
        ['category_id', 'Category', 'select-id', opt(cats.data)], ['unit', 'Unit', 'select', UNITS.map((u) => [u, u])],
        ['pack_size', 'Pack Size (orders are rounded up to it)', 'number', null, { required: true, minNum: 0.001 }], ['price', 'Price per Unit', 'number', null, { required: true, minNum: 0 }],
        ['supplier_id', 'Usual Supplier', 'select-id', opt((sups.data || []).filter((s) => s.is_active))], ['lead_time_days', 'Lead Time (days; empty: the supplier\'s)', 'number', null, { minNum: 0, maxNum: 365 }],
        ['max_per_request', 'Most in One Request', 'number', null, { minNum: 0.001 }], ['requestable', 'Employees may request it', 'bool'], ['is_active', 'Active', 'bool']] },
    suppliers: { path: '/api/supplies/suppliers', title: 'Supplier', key: ['sup-suppliers'], blank: { name: '', contact: '', email: '', phone: '', lead_time_days: 7, is_active: true },
      fields: [['name', 'Name', 'text', null, { required: true, max: 120 }], ['contact', 'Contact Person', 'text', null, { max: 120 }], ['email', 'Email', 'text', null, { max: 200 }],
        ['phone', 'Phone', 'text', null, { max: 40 }], ['lead_time_days', 'Lead Time (days)', 'number', null, { required: true, minNum: 0, maxNum: 365 }], ['is_active', 'Active', 'bool']] },
    categories: { path: '/api/supplies/categories', title: 'Category', key: ['sup-categories'], blank: { name: '', sort: 0, is_active: true },
      fields: [['name', 'Name', 'text', null, { required: true, max: 60 }], ['sort', 'Order in Lists', 'number', null, { minNum: 0 }], ['is_active', 'Active', 'bool']] },
  }
  const cur = companies.find((c) => c.id === Number(company))?.currency
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        {companies.length > 1 && <div><label htmlFor="sup-cat-company" className="label">Company</label><select id="sup-cat-company" className="input min-h-11 sm:min-h-0" value={company} onChange={(e) => setCompany(Number(e.target.value))}>{companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>}
        <div className="flex gap-2" role="group" aria-label="Catalogue">
          {[['items', 'Items'], ['suppliers', 'Suppliers'], ['categories', 'Categories']].map(([k, l]) => <button key={k} type="button" aria-pressed={part === k} onClick={() => setPart(k)} className={`chip min-h-11 sm:min-h-0 ${part === k ? 'bg-brand-600 text-white' : ''}`} data-testid={`sup-cat-${k}`}>{l}</button>)}
        </div>
        <div className="ms-auto flex flex-wrap gap-2">
          {part === 'items' && canWrite && companies.length > 1 && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setCopying(true)}><Copy size={14} aria-hidden="true" /> Copy from Another Company</button>}
          {part === 'categories' && me.hr_change && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={defaults.isPending} onClick={() => defaults.mutate()} data-testid="sup-cat-defaults">Add Default Categories</button>}
          {canWrite && <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setForm({ kind: part, row: null })} data-testid="sup-cat-add"><Plus size={15} aria-hidden="true" /> Add {FORMS[part].title}</button>}
        </div>
      </div>
      {part === 'items' && (items.isLoading ? <LoadingSpinner /> : !(items.data || []).length ? <div className="card"><EmptyState icon={BookOpen} title="No items yet" text="Add the stationery, pantry and other supplies the stores keep." compact testid="sup-items-empty" /></div> : (
        <Table testid="sup-items" minWidth="56rem" head={['Item', 'Category', 'Unit', ['Pack', true], ['Price', true], 'Supplier', 'Requestable', '']}>
          {items.data.map((i) => (
            <tr key={i.id} className={i.is_active ? '' : 'is-off'} data-testid={`sup-item-${i.id}`}>
              <td className="p-2"><span className="font-medium [overflow-wrap:anywhere]">{i.name}</span><p className="text-xs text-slate-600">{i.code}</p></td>
              <td className="p-2">{i.category || '-'}</td><td className="p-2">{i.unit}</td><td className="p-2 text-end">{qty(i.pack_size)}</td><td className="p-2 text-end">{amount(i.price, cur)}</td>
              <td className="p-2">{i.supplier || '-'}</td><td className="p-2">{i.requestable ? 'Yes' : 'No'}</td>
              <td className="p-2 text-end">{canWrite && <button type="button" className="btn-icon" onClick={() => setForm({ kind: 'items', row: { ...i, category_id: i.category_id ? String(i.category_id) : '', supplier_id: i.supplier_id ? String(i.supplier_id) : '' } })} aria-label={`Edit ${i.name}`} title="Edit" data-testid={`sup-item-edit-${i.id}`}><Pencil size={15} aria-hidden="true" /></button>}</td>
            </tr>
          ))}
        </Table>
      ))}
      {part === 'suppliers' && (sups.isLoading ? <LoadingSpinner /> : !(sups.data || []).length ? <div className="card"><EmptyState icon={BookOpen} title="No suppliers yet" compact testid="sup-suppliers-empty" /></div> : (
        <Table testid="sup-suppliers" head={['Supplier', 'Contact', ['Lead Time', true], '']}>
          {sups.data.map((s) => (
            <tr key={s.id} className={s.is_active ? '' : 'is-off'}>
              <td className="p-2 font-medium">{s.name}</td><td className="p-2 text-xs [overflow-wrap:anywhere]">{[s.contact, s.email, s.phone].filter(Boolean).join(' · ') || '-'}</td>
              <td className="p-2 text-end">{s.lead_time_days} days</td>
              <td className="p-2 text-end">{canWrite && <button type="button" className="btn-icon" onClick={() => setForm({ kind: 'suppliers', row: s })} aria-label={`Edit ${s.name}`} title="Edit"><Pencil size={15} aria-hidden="true" /></button>}</td>
            </tr>
          ))}
        </Table>
      ))}
      {part === 'categories' && (cats.isLoading ? <LoadingSpinner /> : !(cats.data || []).length ? <div className="card"><EmptyState icon={BookOpen} title="No categories yet" compact testid="sup-categories-empty" /></div> : (
        <Table testid="sup-categories" head={['Category', ['Order', true], '']}>
          {cats.data.map((c) => (
            <tr key={c.id} className={c.is_active ? '' : 'is-off'}>
              <td className="p-2 font-medium">{c.name}</td><td className="p-2 text-end">{c.sort}</td>
              <td className="p-2 text-end">{(me.buyer_of.length > 0 || me.hr_change) && <button type="button" className="btn-icon" onClick={() => setForm({ kind: 'categories', row: c })} aria-label={`Edit ${c.name}`} title="Edit"><Pencil size={15} aria-hidden="true" /></button>}</td>
            </tr>
          ))}
        </Table>
      ))}
      {form && (
        <FormModal testid={`sup-${form.kind}-form`} title={`${form.row ? 'Edit' : 'Add'} ${FORMS[form.kind].title}`} path={FORMS[form.kind].path} row={form.row}
          fields={FORMS[form.kind].fields} blank={FORMS[form.kind].blank} queryKey={FORMS[form.kind].key}
          extra={form.kind === 'categories' || form.row ? undefined : { entity_id: Number(company) }} onClose={() => setForm(null)} />
      )}
      {copying && (
        <Modal title="Copy Items from Another Company" titleId="sup-copy-title" onClose={() => setCopying(false)} testid="sup-copy">
          <div className="space-y-3 text-sm">
            <p className="text-slate-700">Codes, names, units, pack sizes and categories are copied; prices and suppliers are left for you to set. Codes this company has already are skipped.</p>
            <Field id="sup-copy-from" label="From" required><select id="sup-copy-from" className="input min-h-11 sm:min-h-0" value={from} onChange={(e) => setFrom(e.target.value)}>
              <option value="">Choose…</option>{me.companies.filter((c) => c.id !== Number(company)).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
            <div className="flex justify-end gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setCopying(false)}>Cancel</button>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={!from || copy.isPending} onClick={() => copy.mutate()}>Copy Items</button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}

export default function SuppliesBuying({ tab, me }) {
  if (tab === 'orders') return <OrdersTab me={me} />
  if (tab === 'budgets') return <BudgetsTab me={me} />
  return <CatalogueTab me={me} />
}
