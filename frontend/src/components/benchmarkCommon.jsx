import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowDown, ArrowUp, ChevronsDown, ChevronsUp } from 'lucide-react'
import api from '../services/api'
import { money } from '../services/money'

/* Roadmap 28 Q: what the salary benchmark page, the offer form, the CTC calculator and the pay revision share. */

export const POSITIONS = {
  below_p25: ['Below the market P25', 'bg-red-50 text-red-700 border-red-200', ChevronsDown],
  p25_p50: ['Between P25 and the median', 'bg-amber-50 text-amber-800 border-amber-200', ArrowDown],
  p50_p75: ['Between the median and P75', 'bg-emerald-50 text-emerald-700 border-emerald-200', ArrowUp],
  above_p75: ['Above the market P75', 'bg-sky-50 text-sky-700 border-sky-200', ChevronsUp],
}

export const basisText = (b) => (b === 'ctc_year' ? 'CTC a year' : 'a month')
export const fmtMoney = (n, cur) => (n == null || n === '' ? '—' : cur ? money(Number(n) || 0, cur) : Number(n).toLocaleString(undefined, { maximumFractionDigits: 2 }))

// Icon and text, never colour alone
export function PositionBadge({ position, text, testid }) {
  if (!position) return <span className="text-xs text-slate-400" data-testid={testid}>No market data</span>
  const [label, tone, Icon] = POSITIONS[position] || [text || position, 'bg-slate-100 text-slate-600 border-slate-200', ArrowUp]
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>
      <Icon size={12} aria-hidden="true" /> {text || label}
    </span>
  )
}

function useDebounced(value, ms) {
  const [v, setV] = useState(value)
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h) }, [value, ms])
  return v
}

// After one 403 this session stops asking
let denied = false

export function useOfferCheck({ designation, location_id, grade_id, monthly, ctc_year }) {
  const d = String(designation || '').trim()
  const m = Number(monthly) > 0 ? Number(monthly) : null
  const c = Number(ctc_year) > 0 ? Number(ctc_year) : null
  const body = JSON.stringify({ designation: d || null, location_id: location_id ? Number(location_id) : null,
    grade_id: grade_id ? Number(grade_id) : null, monthly: m, ctc_year: c })
  const asked = useDebounced(body, 500)
  const ready = d.length >= 2 && (m != null || c != null)
  return useQuery({
    queryKey: ['offer-check', asked],
    queryFn: () => api.post('/api/benchmarks/offer-check', JSON.parse(asked), { __noRetry: true }).then((r) => r.data)
      .catch((e) => { if (e?.response?.status === 403) denied = true; throw e }),
    enabled: ready && asked === body && !denied, retry: false, staleTime: 60_000,
  })
}

// The warning and the market P25-P75 next to the pay; nothing on errors
export function OfferMarket({ check, className = '', testid }) {
  const d = check?.isError ? null : check?.data
  const mk = d?.market
  return (
    <div className={className} aria-live="polite" data-testid={testid}>
      {d && (mk || d.warning) ? (
        <div className={`rounded-lg px-3 py-2 text-sm space-y-0.5 ${d.warning ? 'bg-amber-50 text-amber-900' : 'bg-slate-50 text-slate-700'}`}>
          {d.warning && (
            <p className="flex items-start gap-1.5 font-medium" data-testid={testid ? `${testid}-warning` : undefined}>
              <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{d.warning}</span>
            </p>
          )}
          {mk && (
            <p className="text-xs" data-testid={testid ? `${testid}-range` : undefined}>
              Market P25–P75 <b dir="ltr">{fmtMoney(mk.p25, mk.currency)} – {fmtMoney(mk.p75, mk.currency)}</b> {basisText(mk.basis)}
              {' '}(median <span dir="ltr">{fmtMoney(mk.p50, mk.currency)}</span>; {mk.source}{mk.aged_pct ? `, aged by ${mk.aged_pct} %` : ''})
              {!d.warning && d.position_text ? ` · ${d.position_text}` : ''}
            </p>
          )}
        </div>
      ) : null}
    </div>
  )
}
