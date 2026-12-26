import { useState } from 'react'
import { Download, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { blobError } from './expenseCommon'
import { isoDay } from './journeyCommon'

/* §74: shared bits of the workforce reports and succession screens. */

// A period by name, as [from, to] (to never after today)
export function periodOf(name, today = new Date()) {
  const y = today.getFullYear()
  const m = today.getMonth()
  const q0 = Math.floor(m / 3) * 3
  const span = {
    this_month: [new Date(y, m, 1), today],
    last_month: [new Date(y, m - 1, 1), new Date(y, m, 0)],
    this_quarter: [new Date(y, q0, 1), today],
    last_quarter: [new Date(y, q0 - 3, 1), new Date(y, q0, 0)],
    this_year: [new Date(y, 0, 1), today],
    last_year: [new Date(y - 1, 0, 1), new Date(y - 1, 11, 31)],
  }[name]
  return span ? span.map(isoDay) : null
}

export const PERIODS = [['this_month', 'This Month'], ['last_month', 'Last Month'], ['this_quarter', 'This Quarter'],
  ['last_quarter', 'Last Quarter'], ['this_year', 'This Year'], ['last_year', 'Last Year'], ['custom', 'Choose Dates']]

// A file from an authorised route, saved with the server's name
export function FileButton({ url, params, name, label = 'Download', testid }) {
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try {
      const r = await api.get(url, { params, responseType: 'blob' })
      const file = String(r.headers?.['content-disposition'] || '').match(/filename="?([^";]+)"?/)?.[1] || name
      const href = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = href
      a.download = file
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(href), 1000)
    } catch (e) {
      toast.error(await blobError(e, 'Could not download the file'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={go} disabled={busy} data-testid={testid}>
      {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />}
      {busy ? 'Preparing…' : label}
    </button>
  )
}
