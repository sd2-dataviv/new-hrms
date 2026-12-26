import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Download, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { downloadFile } from './taxCommon'

/* §76: small pieces the Supplies Desk tabs share (English, like the HR screens). */

export const useSuppliesMe = () => useQuery({ queryKey: ['supplies-me'], queryFn: () => api.get('/api/supplies/me').then((r) => r.data) })

export function Chip({ tone, children, testid, title }) {
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${tone}`} data-testid={testid} title={title}>{children}</span>
}

export const qty = (v) => (v == null || v === '' ? '-' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: 3 }))
export const amount = (v, currency) => (v == null ? '-' : money(Number(v), currency || 'INR'))
export const day = (iso) => (iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '')
export const when = (iso) => (iso ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '')

export const STOCK_STATE = { out: ['Out of Stock', 'bg-red-50 text-red-800'], below: ['Below Reorder Point', 'bg-amber-50 text-amber-900'],
  over: ['Overstock', 'bg-slate-100 text-slate-700'], ok: ['In Stock', 'bg-emerald-50 text-emerald-800'] }
export const ORDER_STATUS = { suggested: ['Waiting for Approval', 'bg-amber-50 text-amber-900'], approved: ['Approved', 'bg-brand-50 text-brand-800'],
  part_received: ['Received in Part', 'bg-amber-50 text-amber-900'], received: ['Received', 'bg-emerald-50 text-emerald-800'],
  closed: ['Closed Short', 'bg-slate-100 text-slate-700'], rejected: ['Rejected', 'bg-red-50 text-red-800'], cancelled: ['Cancelled', 'bg-slate-100 text-slate-700'] }
export const REQUEST_STATUS = { submitted: 'Waiting for Manager', approved: 'Approved', rejected: 'Rejected', partly_issued: 'Partly Issued', issued: 'Issued', cancelled: 'Cancelled' }
export const ADJUST_KIND = { count: 'Count', damaged: 'Damaged', expired: 'Expired', lost: 'Lost', found: 'Found', other: 'Other' }
export const LEDGER_KIND = { opening: 'Opening', receipt: 'Receipt', issue: 'Issue', return: 'Return', transfer_out: 'Transfer Out', transfer_in: 'Transfer In', adjustment: 'Adjustment' }

// The store in the address (?store=), else the person's own first, else the first one they may read
export function useStoreParam(me, own = false) {
  const [params, setParams] = useSearchParams()
  const stores = (me?.stores || []).filter((s) => !own || s.mine)
  const asked = Number(params.get('store'))
  const store = stores.find((s) => s.id === asked) || stores.find((s) => s.mine) || stores[0] || null
  const choose = (id) => { const p = new URLSearchParams(params); p.set('store', String(id)); setParams(p, { replace: true }) }
  return [store, choose, stores]
}

export function StorePicker({ stores, value, onChange, id = 'sup-store', label = 'Store', testid = 'sup-store' }) {
  if (!stores.length) return null
  return (
    <div className="min-w-0 max-w-full"><label htmlFor={id} className="label">{label}</label>
      <select id={id} className="input min-h-11 sm:min-h-0 max-w-full" value={value || ''} onChange={(e) => onChange(Number(e.target.value))} data-testid={testid}>
        {stores.map((s) => <option key={s.id} value={s.id}>{s.name}{s.mine ? ' (yours)' : ''}</option>)}
      </select>
    </div>
  )
}

export function DownloadButton({ url, params, name, label = 'Excel', testid }) {
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    const err = await downloadFile(url, params, name)
    setBusy(false)
    if (err) toast.error(err)
  }
  return (
    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={go} disabled={busy} data-testid={testid}>
      {busy ? <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Download size={14} aria-hidden="true" />} {label}
    </button>
  )
}

export function Table({ head, children, testid, minWidth = '40rem', empty }) {
  return (
    <div className="card overflow-x-auto scroll-thin">
      <table className="w-full text-sm" style={{ minWidth }} data-testid={testid}>
        <thead className="table-head"><tr>{head.map((h, i) => {
          const [label, end] = Array.isArray(h) ? h : [h, false]                 // [label, true]: a number column
          return <th key={`${label}-${i}`} className={`p-2 font-medium ${end ? 'text-end' : 'text-start'}`}>{label}</th>
        })}</tr></thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
      {empty}
    </div>
  )
}
