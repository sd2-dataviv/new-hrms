import { lazy, Suspense, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Warehouse, Pencil, Upload, Sparkles, ShieldAlert, ShoppingBasket, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { Field } from '../components/hiringCommon'
import { Chip, DownloadButton, LEDGER_KIND, STOCK_STATE, StorePicker, Table, amount, qty, useStoreParam, useSuppliesMe, when } from '../components/suppliesCommon'

const StoreWork = lazy(() => import('../components/SuppliesStoreWork'))
const Buying = lazy(() => import('../components/SuppliesBuying'))

/* §76: the Supplies Desk (English, like the HR screens). /supplies/desk
 *   storekeepers: stock, issue, receive, transfers, counts; buyers: orders, budgets, catalogue, adjustments to approve;
 *   everyone here: stock, forecast, reports, the ledger (their stores and companies; HR its scope). */

/* ─────────────────────────────── stock */

function LevelsModal({ store, row, onClose }) {
  const qc = useQueryClient()
  const [f, setF] = useState({ reorder_point: row.reorder_point ?? '', safety_stock: row.safety_stock ?? '', max_level: row.max_level ?? '' })
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.put(`/api/supplies/stock-levels/${store.id}/${row.item_id}`, Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v === '' ? null : Number(v)]))).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); qc.invalidateQueries({ queryKey: ['sup-stock'] }); qc.invalidateQueries({ queryKey: ['sup-orders'] }); onClose() },
    onError: (e) => setErr(errorText(e, 'Could not save it')),
  })
  const fields = [['reorder_point', 'Reorder Point', 'A suggested order is made below this'], ['safety_stock', 'Safety Stock', 'Empty: daily use x lead time'],
    ['max_level', 'Max Level', 'Above this is overstock']]
  return (
    <Modal title={`Stock Levels: ${row.name}`} titleId="sup-levels-title" onClose={onClose} testid="sup-levels-modal">
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }} noValidate className="space-y-3">
        <p className="text-sm text-slate-600">{store.name} · on hand {qty(row.on_hand)} {row.unit}</p>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {fields.map(([k, label, hint]) => (
            <Field key={k} id={`sup-levels-${k}`} label={label} hint={hint}>
              <input id={`sup-levels-${k}`} type="number" min={0} step="any" className="input min-h-11 sm:min-h-0" value={f[k]}
                onChange={(e) => setF((x) => ({ ...x, [k]: e.target.value }))} data-testid={`sup-levels-${k}`} />
            </Field>
          ))}
        </div>
        {err && <p className="field-error" role="alert">{err}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="sup-levels-save">{save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

function OpeningModal({ store, onClose }) {
  const qc = useQueryClient()
  const [file, setFile] = useState(null)
  const [checked, setChecked] = useState(null)
  const [err, setErr] = useState('')
  const form = () => { const fd = new FormData(); fd.append('store_id', String(store.id)); fd.append('file', file); return fd }
  const check = useMutation({
    mutationFn: () => api.post('/api/supplies/opening-stock/check', form()).then((r) => r.data),
    onSuccess: (d) => { setChecked(d); setErr('') }, onError: (e) => setErr(errorText(e, 'Could not read the sheet')),
  })
  const apply = useMutation({
    mutationFn: () => api.post('/api/supplies/opening-stock/apply', form()).then((r) => r.data),
    onSuccess: (d) => { toast.success(`Opening stock loaded: ${d.lines} lines`); qc.invalidateQueries({ queryKey: ['sup-stock'] }); onClose() },
    onError: (e) => setErr(errorText(e, 'Could not load it')),
  })
  return (
    <Modal title={`Opening Stock: ${store.name}`} titleId="sup-opening-title" onClose={onClose} testid="sup-opening-modal" wide>
      <div className="space-y-3 text-sm">
        <p className="text-slate-700">An Excel sheet with the headers <b>Code, Quantity, Unit Cost</b> (cost empty: the item's price). Only for items with no movement yet in this store; after that, count them.</p>
        <input type="file" accept=".xlsx" className="block text-sm" onChange={(e) => { setFile(e.target.files?.[0] || null); setChecked(null) }} aria-label="Opening stock sheet" data-testid="sup-opening-file" />
        {checked && (
          <div className="space-y-2" role="status">
            <p className="text-slate-700">{checked.rows.length} line(s) ready, {checked.errors.length} problem(s).</p>
            {checked.errors.length > 0 && (
              <ul className="rounded-lg bg-red-50 p-2 text-red-800 space-y-0.5" data-testid="sup-opening-errors">
                {checked.errors.map((e) => <li key={e.row}>Row {e.row} ({e.code || 'no code'}): {e.message}</li>)}
              </ul>
            )}
          </div>
        )}
        {err && <p className="field-error" role="alert">{err}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={!file || check.isPending} onClick={() => check.mutate()} data-testid="sup-opening-check">{check.isPending ? 'Checking…' : 'Check'}</button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={!checked?.ok || apply.isPending} onClick={() => apply.mutate()} data-testid="sup-opening-apply">{apply.isPending ? 'Loading…' : 'Load Opening Stock'}</button>
        </div>
      </div>
    </Modal>
  )
}

function StockTab({ me }) {
  const [store, choose, stores] = useStoreParam(me)
  const [editing, setEditing] = useState(null)
  const [opening, setOpening] = useState(false)
  const [only, setOnly] = useState('')
  const q = useQuery({ queryKey: ['sup-stock', store?.id], enabled: !!store, queryFn: () => api.get('/api/supplies/stock', { params: { store_id: store.id } }).then((r) => r.data) })
  if (!store) return <div className="card"><EmptyState icon={Warehouse} title="No store yet" text="HR adds stores under Supplies Setup." testid="sup-no-store" /></div>
  const keeper = me.storekeeper_of.includes(store.id)
  const mayLevels = keeper || me.buyer_of.includes(store.entity_id) || me.hr_change
  const rows = (q.data?.rows || []).filter((r) => !only || r.state === only)
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <StorePicker stores={stores} value={store.id} onChange={choose} />
        <div><label htmlFor="sup-stock-only" className="label">Show</label>
          <select id="sup-stock-only" className="input min-h-11 sm:min-h-0" value={only} onChange={(e) => setOnly(e.target.value)} data-testid="sup-stock-only">
            <option value="">Every item</option>{Object.entries(STOCK_STATE).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select></div>
        <div className="ms-auto flex flex-wrap gap-2">
          {(keeper || me.hr_change) && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpening(true)} data-testid="sup-opening"><Upload size={14} aria-hidden="true" /> Opening Stock</button>}
        </div>
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : q.isLoading ? <LoadingSpinner /> : (
        <>
          <p className="text-sm text-slate-700" role="status">Stock value: <b>{amount(q.data.total_value, q.data.store.currency)}</b></p>
          {!rows.length ? <div className="card"><EmptyState icon={Warehouse} title="No items" text="Buyers or HR add items under Catalogue." compact testid="sup-stock-empty" /></div> : (
            <Table testid="sup-stock" minWidth="58rem" head={['Item', ['On Hand', true], ['Value', true], ['Avg Cost', true], ['Reorder Point', true], ['On Order', true], ['Back-Ordered', true], 'State', '']}>
              {rows.map((r) => {
                const [label, tone] = STOCK_STATE[r.state]
                return (
                  <tr key={r.item_id} className={r.is_active ? '' : 'is-off'} data-testid={`sup-stock-${r.item_id}`}>
                    <td className="p-2"><span className="font-medium [overflow-wrap:anywhere]">{r.name}</span><p className="text-xs text-slate-600">{r.code} · {r.unit}</p></td>
                    <td className="p-2 text-end">{qty(r.on_hand)}</td><td className="p-2 text-end">{amount(r.value, q.data.store.currency)}</td>
                    <td className="p-2 text-end">{amount(r.avg_cost, q.data.store.currency)}</td><td className="p-2 text-end">{qty(r.reorder_point)}</td>
                    <td className="p-2 text-end">{qty(r.on_order)}</td><td className="p-2 text-end">{qty(r.back_ordered)}</td>
                    <td className="p-2"><Chip tone={tone} testid={`sup-stock-state-${r.item_id}`}>{label}</Chip></td>
                    <td className="p-2 text-end">{mayLevels && <button type="button" className="btn-icon" onClick={() => setEditing(r)} aria-label={`Stock levels of ${r.name}`} title="Stock Levels" data-testid={`sup-levels-${r.item_id}`}><Pencil size={15} aria-hidden="true" /></button>}</td>
                  </tr>
                )
              })}
            </Table>
          )}
        </>
      )}
      {editing && <LevelsModal store={store} row={editing} onClose={() => setEditing(null)} />}
      {opening && <OpeningModal store={store} onClose={() => setOpening(false)} />}
    </div>
  )
}

/* ─────────────────────────────── ledger */

function LedgerTab({ me }) {
  const [store, choose, stores] = useStoreParam(me)
  const [f, setF] = useState({ kind: '', from: '', to: '' })
  const params = { store_id: store?.id, kind: f.kind || undefined, day_from: f.from || undefined, day_to: f.to || undefined }
  const q = useQuery({ queryKey: ['sup-ledger', params], enabled: !!store, queryFn: () => api.get('/api/supplies/ledger', { params }).then((r) => r.data) })
  if (!store) return <div className="card"><EmptyState icon={Warehouse} title="No store yet" compact /></div>
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <StorePicker stores={stores} value={store.id} onChange={choose} id="sup-ledger-store" />
        <div><label htmlFor="sup-ledger-kind" className="label">Movement</label>
          <select id="sup-ledger-kind" className="input min-h-11 sm:min-h-0" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} data-testid="sup-ledger-kind">
            <option value="">All</option>{Object.entries(LEDGER_KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select></div>
        <div><label htmlFor="sup-ledger-from" className="label">From</label><input id="sup-ledger-from" type="date" className="input min-h-11 sm:min-h-0" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} /></div>
        <div><label htmlFor="sup-ledger-to" className="label">To</label><input id="sup-ledger-to" type="date" className="input min-h-11 sm:min-h-0" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} /></div>
        <div className="ms-auto"><DownloadButton url="/api/supplies/ledger.xlsx" params={params} name="supplies-ledger.xlsx" testid="sup-ledger-xlsx" /></div>
      </div>
      <p className="text-xs text-slate-600">The ledger is only ever added to: a mistake is put right by a new movement (a count or an adjustment), never by changing an old one.</p>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : q.isLoading ? <LoadingSpinner /> : !q.data.length
        ? <div className="card"><EmptyState icon={Warehouse} title="No movements" compact testid="sup-ledger-empty" /></div> : (
          <Table testid="sup-ledger" minWidth="60rem" head={['When', 'Item', 'Movement', ['Quantity', true], ['Value', true], 'For', 'By', 'Reason']}>
            {q.data.map((r) => (
              <tr key={r.id}>
                <td className="p-2 whitespace-nowrap">{when(r.at)}</td>
                <td className="p-2"><span className="[overflow-wrap:anywhere]">{r.item}</span><p className="text-xs text-slate-600">{r.code}</p></td>
                <td className="p-2">{LEDGER_KIND[r.kind]}</td><td className="p-2 text-end">{qty(r.qty)}</td><td className="p-2 text-end">{amount(r.value, r.currency)}</td>
                <td className="p-2 text-xs">{r.request_id ? `Request ${r.request_id}` : r.order ? r.order : r.transfer_no ? `Transfer ${r.transfer_no}` : ''}{r.issued_to ? ` · ${r.issued_to}` : ''}</td>
                <td className="p-2">{r.by}</td><td className="p-2 text-xs [overflow-wrap:anywhere]">{r.reason}</td>
              </tr>
            ))}
          </Table>
        )}
    </div>
  )
}

/* ─────────────────────────────── forecast */

function ForecastTab({ me }) {
  const qc = useQueryClient()
  const [store, choose, stores] = useStoreParam(me)
  const [picked, setPicked] = useState([])
  const q = useQuery({ queryKey: ['sup-forecast', store?.id], enabled: !!store, queryFn: () => api.get('/api/supplies/forecast', { params: { store_id: store.id } }).then((r) => r.data) })
  const suggest = useMutation({
    mutationFn: () => api.post('/api/supplies/forecast/suggest', { store_id: store.id, item_ids: picked.length ? picked : null }).then((r) => r.data),
    onSuccess: (d) => { toast.success(d.lines ? `${d.lines} line(s) added to suggested orders` : 'Nothing to add: open suggestions already cover these'); setPicked([]); qc.invalidateQueries({ queryKey: ['sup-orders'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not make the suggestions')),
  })
  if (!store) return <div className="card"><EmptyState icon={Warehouse} title="No store yet" compact /></div>
  const mayOrder = me.storekeeper_of.includes(store.id) || me.buyer_of.includes(store.entity_id)
  const d = q.data
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]))
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <StorePicker stores={stores} value={store.id} onChange={choose} id="sup-fc-store" />
        <div className="ms-auto flex flex-wrap gap-2">
          <DownloadButton url="/api/supplies/forecast.xlsx" params={{ store_id: store.id }} name="supplies-forecast.xlsx" testid="sup-fc-xlsx" />
          {mayOrder && <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={suggest.isPending} onClick={() => suggest.mutate()} data-testid="sup-fc-suggest">
            {suggest.isPending ? <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Sparkles size={14} aria-hidden="true" />} {picked.length ? `Suggest Orders (${picked.length})` : 'Suggest Orders'}</button>}
        </div>
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : q.isLoading ? <LoadingSpinner /> : (
        <>
          <section className="card p-3 text-sm text-slate-700" aria-label="People at the site" data-testid="sup-fc-people">
            People at the site: <b>{d.people.today}</b> today, <b>{qty(d.people.expected)}</b> expected next month
            {d.people.basis === 'plan' ? ` (headcount plan: ${d.people.plan_this} this month, ${d.people.plan_next} next)` : ' (joiners and leavers; no plan lines for this site)'}.
            Next month = average use over the last 6 full months x people next month / people then (kept between 0.5 and 2). Nothing is ordered until a buyer approves.
          </section>
          {!d.rows.length ? <div className="card"><EmptyState icon={Warehouse} title="No items" compact /></div> : (
            <Table testid="sup-forecast" minWidth="64rem" head={['', 'Item', ['Avg Use', true], ['People', true], ['Forecast', true], ['Safety', true], ['Position', true], ['Suggested', true], 'How']}>
              {d.rows.map((r) => (
                <tr key={r.item_id} data-testid={`sup-fc-${r.item_id}`}>
                  <td className="p-2">{mayOrder && r.suggested > 0 && <input type="checkbox" checked={picked.includes(r.item_id)} onChange={() => toggle(r.item_id)} aria-label={`Pick ${r.name}`} data-testid={`sup-fc-pick-${r.item_id}`} />}</td>
                  <td className="p-2"><span className="font-medium [overflow-wrap:anywhere]">{r.name}</span><p className="text-xs text-slate-600">{r.code} · {r.history_months ? `${r.history_months} month(s) of history` : 'no history'}</p></td>
                  <td className="p-2 text-end">{qty(r.avg_use)}</td><td className="p-2 text-end">{r.factor ?? '-'}</td>
                  <td className="p-2 text-end font-medium">{qty(r.forecast)}</td><td className="p-2 text-end">{qty(r.safety_stock)}</td>
                  <td className="p-2 text-end">{qty(r.position)}</td><td className="p-2 text-end font-medium">{qty(r.suggested)}</td>
                  <td className="p-2 text-xs text-slate-600 max-w-[22rem] [overflow-wrap:anywhere]">{r.basis}</td>
                </tr>
              ))}
            </Table>
          )}
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────── reports */

const REPORTS = [['stockouts', 'Stock-Outs'], ['overstock', 'Overstock'], ['fulfilment', 'Fulfilment Time'], ['spend', 'Spend by Department'], ['valuation', 'Stock Value']]

function ReportsTab({ me }) {
  const [kind, setKind] = useState('stockouts')
  const [company, setCompany] = useState(me.companies[0]?.id || '')
  const [range, setRange] = useState({ from: '', to: '' })
  const params = { entity_id: company || undefined, day_from: range.from || undefined, day_to: range.to || undefined }
  const q = useQuery({ queryKey: ['sup-report', kind, params], queryFn: () => api.get(`/api/supplies/reports/${kind}`, { params }).then((r) => r.data) })
  const cur = me.companies.find((c) => c.id === Number(company))?.currency
  const cols = {
    stockouts: [['Store', 'Item', ['Times Out', true], ['Days Out', true], ['Back-Ordered Lines', true], 'Out Now'],
      (r) => [r.store, `${r.name} (${r.code})`, r.times_out, r.days_out, r.back_ordered_lines, r.out_now ? 'Yes' : 'No']],
    overstock: [['Store', 'Item', ['On Hand', true], ['Limit', true], 'Limit From', ['Above', true], ['Value Above', true]],
      (r) => [r.store, `${r.name} (${r.code})`, qty(r.on_hand), qty(r.limit), r.limit_from, qty(r.excess), amount(r.excess_value, r.currency)]],
    fulfilment: [['Store', 'Month', ['Requests', true], ['Median Hours', true], ['90th Percentile Hours', true]],
      (r) => [r.store, r.month, r.requests, r.median_hours, r.p90_hours]],
    spend: [['Department', 'Month', ['Issued', true], ['Budget', true], ['Ordered', true], ['Received', true], ['Budget Left', true]],
      (r) => [r.department, r.month, amount(r.issued, cur), amount(r.budget, cur), amount(r.ordered, cur), amount(r.received, cur), amount(r.left, cur)]],
    valuation: [['Store', ['Items In Stock', true], ['Value', true]], (r) => [r.store, r.items, amount(r.value, r.currency)]],
  }[kind]
  return (
    <div className="space-y-3">
      <div className="flex gap-2 overflow-x-auto scroll-thin pb-1" role="group" aria-label="Report">
        {REPORTS.map(([k, l]) => <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)} className={`chip whitespace-nowrap min-h-11 sm:min-h-0 ${kind === k ? 'bg-brand-600 text-white' : ''}`} data-testid={`sup-report-${k}`}>{l}</button>)}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        {me.companies.length > 1 && (
          <div><label htmlFor="sup-rep-company" className="label">Company</label>
            <select id="sup-rep-company" className="input min-h-11 sm:min-h-0" value={company} onChange={(e) => setCompany(e.target.value)}>
              {me.companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select></div>
        )}
        {['stockouts', 'fulfilment', 'spend'].includes(kind) && (
          <>
            <div><label htmlFor="sup-rep-from" className="label">From</label><input id="sup-rep-from" type="date" className="input min-h-11 sm:min-h-0" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} /></div>
            <div><label htmlFor="sup-rep-to" className="label">To</label><input id="sup-rep-to" type="date" className="input min-h-11 sm:min-h-0" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} /></div>
          </>
        )}
        <div className="ms-auto"><DownloadButton url={`/api/supplies/reports/${kind}.xlsx`} params={params} name={`supplies-${kind}.xlsx`} testid="sup-report-xlsx" /></div>
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : q.isLoading ? <LoadingSpinner /> : (
        <>
          {kind === 'fulfilment' && <p className="text-sm text-slate-700" data-testid="sup-report-open">Open requests: {Object.entries(q.data.open_by_age).map(([k, v]) => `${k}: ${v}`).join(' · ')}</p>}
          {!q.data.rows.length ? <div className="card"><EmptyState icon={Warehouse} title="Nothing to show" text="No rows for these choices." compact testid="sup-report-empty" /></div> : (
            <Table testid="sup-report" head={cols[0]}>
              {q.data.rows.map((r, i) => <tr key={i}>{cols[1](r).map((v, j) => <td key={j} className={`p-2 ${Array.isArray(cols[0][j]) ? 'text-end' : ''} [overflow-wrap:anywhere]`}>{v ?? '-'}</td>)}</tr>)}
            </Table>
          )}
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────── the page */

export default function SuppliesDesk() {
  const [params, setParams] = useSearchParams()
  const me = useSuppliesMe()
  if (me.isError) return <LoadError error={me.error} onRetry={me.refetch} retrying={me.isFetching} testId="sup-desk-error" />
  if (me.isLoading) return <LoadingSpinner />
  const m = me.data
  const keeper = m.storekeeper_of.length > 0
  const buyer = m.buyer_of.length > 0
  if (!keeper && !buyer && !m.hr) {
    return <div className="card"><EmptyState icon={ShieldAlert} title="No supplies role" text="Ask HR to make you a storekeeper of your store, or a buyer for your company." testid="sup-no-role" /></div>
  }
  const TABS = [['stock', 'Stock', true], ['issue', 'Issue', keeper], ['receive', 'Receive', keeper], ['transfers', 'Transfers', keeper],
    ['counts', buyer && !keeper ? 'Adjustments' : 'Counts', keeper || buyer || m.hr], ['orders', 'Orders', true], ['forecast', 'Forecast', true],
    ['budgets', 'Budgets', buyer || m.hr], ['reports', 'Reports', true], ['catalogue', 'Catalogue', buyer || m.hr], ['ledger', 'Ledger', true]]
  const shown = TABS.filter(([, , on]) => on)
  const tab = shown.some(([k]) => k === params.get('tab')) ? params.get('tab') : (keeper ? 'issue' : buyer ? 'orders' : 'stock')
  const body = { stock: <StockTab me={m} />, ledger: <LedgerTab me={m} />, forecast: <ForecastTab me={m} />, reports: <ReportsTab me={m} /> }
  return (
    <div className="space-y-4 max-w-7xl" data-testid="sup-desk">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[16rem]">
          <h1 className="page-title flex items-center gap-2"><Warehouse size={22} className="text-brand-600" aria-hidden="true" /> Supplies Desk</h1>
          <p className="page-subtitle">{keeper ? 'Issue approved requests, receive orders, move and count stock. ' : ''}{buyer ? 'Approve orders within each department\'s budget and stock adjustments above the limit. ' : ''}Every movement goes into the stock ledger.</p>
        </div>
        <Link to="/supplies" className="btn-secondary min-h-11 sm:min-h-0"><ShoppingBasket size={15} aria-hidden="true" /> Request Supplies</Link>
      </div>
      <Tabs label="Supplies Desk" value={tab} onChange={(k) => { const p = new URLSearchParams(params); p.set('tab', k); ['order', 'request', 'adjustment'].forEach((x) => p.delete(x)); setParams(p) }}
        tabs={shown.map(([k, l]) => ({ id: k, label: l, testid: `sup-tab-${k}` }))} />
      {body[tab] || (
        <Suspense fallback={<LoadingSpinner />}>
          {['issue', 'receive', 'transfers', 'counts'].includes(tab) ? <StoreWork tab={tab} me={m} /> : <Buying tab={tab} me={m} />}
        </Suspense>
      )}
    </div>
  )
}
