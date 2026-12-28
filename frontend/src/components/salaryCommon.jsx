import { useEffect, useId, useRef } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, X } from 'lucide-react'
import api from '../services/api'
import { keepTabInside } from './ai/focus'
import { money } from '../services/money'

/* 26 D: what the salary structure page, the calculator and the employee's salary card share. */

export const CALC_LABELS = {
  fixed: 'Fixed amount', pct_ctc: '% of CTC', pct_basic: '% of Basic', pct_wages: '% of wages (Basic + DA)',
  balance: 'Balance (what is left of the gross)', statutory: 'Worked out from the rules',
}
export const STATUTORY_CODES = ['employer_pf', 'employer_esi', 'lwf_employer']
export const TODAYS_RULE = "Today's rule (Basic + 40 % HRA)"

export function useStructures(includeInactive = false, enabled = true) {
  return useQuery({
    queryKey: ['salary-structures', includeInactive],
    queryFn: () => api.get('/api/salary/structures', { params: includeInactive ? { include_inactive: true } : {} }).then((r) => r.data),
    staleTime: 60_000, enabled,
  })
}

export function useIndianEntities() {
  const q = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  return { ...q, india: (q.data || []).filter((e) => e.payroll_pack === 'india') }
}

export function useSalaryRefresh() {
  const qc = useQueryClient()
  return () => {
    for (const key of [['salary-structures'], ['salary-employee'], ['employee'], ['payroll'], ['job-timeline'], ['job-changes'], ['inbox'], ['inbox-count']]) {
      qc.invalidateQueries({ queryKey: key })
    }
  }
}

// A one-line summary of a structure's lines: "Basic 50 % of CTC · HRA 40 % of Basic · Special (balance)"
export function linesSummary(components) {
  return (components || []).map((c) => {
    const name = c.label?.replace(/\s*\(.*\)$/, '') || c.code
    if (c.calc === 'balance') return `${name} (balance)`
    if (c.calc === 'statutory') return name
    if (c.calc === 'fixed') return `${name} ${Number(c.value || 0).toLocaleString('en-IN')}`
    return `${name} ${Number(c.value || 0)} ${CALC_LABELS[c.calc]?.replace(/ \(.*\)$/, '') || c.calc}`
  }).join(' · ')
}

// Open dialogs, newest last: only the top one takes Escape and Tab
const openModals = []

// A dialog: Escape closes, Tab stays inside, focus goes in and comes back to where it was
const SIZES = { sm: 'max-w-sm', md: 'max-w-md', lg: 'max-w-lg', xl: 'max-w-xl', '2xl': 'max-w-2xl', '3xl': 'max-w-3xl', '5xl': 'max-w-5xl' }

export function Modal({ title, titleId, subtitle, footer, onClose, children, wide = false, size, testid, initialFocus, closeLabel = 'Close' }) {
  const boxRef = useRef(null)
  const closeRef = useRef(null)
  const closeFn = useRef(onClose)
  closeFn.current = onClose
  const autoId = useId()
  const headId = titleId || `modal-${autoId.replace(/:/g, '')}`
  useEffect(() => {
    const me = {}
    openModals.push(me)
    const before = document.activeElement
    const box = boxRef.current
    const first = (initialFocus && box?.querySelector(initialFocus))
      || box?.querySelector('input:not([disabled]), select:not([disabled]), textarea:not([disabled])')
    ;(first || closeRef.current)?.focus()
    const onKey = (e) => {
      if (openModals[openModals.length - 1] !== me) return
      if (e.key === 'Escape') { e.stopPropagation(); closeFn.current() } else keepTabInside(e, boxRef.current)
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      openModals.splice(openModals.indexOf(me), 1)
      if (before && document.contains(before)) before.focus?.()
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={boxRef} className={`bg-white rounded-2xl shadow-pop w-full ${SIZES[size] || (wide ? 'max-w-5xl' : 'max-w-lg')} max-h-[90dvh] flex flex-col`}
        role="dialog" aria-modal="true" aria-labelledby={headId} data-testid={testid}>
        <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-slate-100">
          <div className="min-w-0">
            <h2 id={headId} className="text-base font-semibold text-slate-900 break-words">{title}</h2>
            {subtitle && <p className="text-sm text-slate-500 mt-0.5 [overflow-wrap:anywhere]">{subtitle}</p>}
          </div>
          <button ref={closeRef} type="button" onClick={onClose} aria-label={closeLabel}
            className="p-2 -me-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center shrink-0">
            <X size={18} />
          </button>
        </div>
        <div className="p-4 flex-1 min-h-0 overflow-auto">{children}</div>
        {footer && <div className="px-4 py-3 border-t border-slate-100 bg-slate-50/60 rounded-b-2xl">{footer}</div>}
      </div>
    </div>
  )
}

export function WarnBox({ items, testid }) {
  const list = (items || []).filter(Boolean)
  if (!list.length) return null
  return (
    <ul className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 space-y-1 text-sm text-amber-800" data-testid={testid}>
      {list.map((w) => (
        <li key={w} className="flex items-start gap-1.5"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{w}</span></li>
      ))}
    </ul>
  )
}

const Row = ({ label, m, a, cur, strong, tone = '', testid }) => (
  <tr className={strong ? 'font-semibold text-slate-900 border-t border-slate-200' : 'text-slate-700'} data-testid={testid}>
    <th scope="row" className={`py-1.5 pe-3 text-start font-[inherit] ${tone}`}>{label}</th>
    <td className="py-1.5 px-2 text-end tabular-nums" dir="ltr">{money(m, cur)}</td>
    <td className="py-1.5 ps-2 text-end tabular-nums" dir="ltr">{a == null ? '' : money(a, cur)}</td>
  </tr>
)

// Earning lines, Gross, the company's lines, CTC
export function BreakupTable({ b, currency, testid = 'salary-breakup' }) {
  if (!b) return null
  const cur = currency || b.currency || 'INR'
  const earn = (b.lines || []).filter((l) => l.kind !== 'employer')
  const emp = (b.lines || []).filter((l) => l.kind === 'employer')
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-full text-sm sm:min-w-[22rem]" data-testid={testid}>
        <thead>
          <tr className="text-xs text-slate-500 border-b border-slate-200">
            <th scope="col" className="pb-1.5 text-start font-medium">Line</th>
            <th scope="col" className="pb-1.5 text-end font-medium">A Month</th>
            <th scope="col" className="pb-1.5 text-end font-medium">A Year</th>
          </tr>
        </thead>
        <tbody>
          {earn.map((l) => <Row key={l.code} label={<>{l.label}{l.override ? <span className="ms-1 text-xs font-normal text-slate-500">(set by hand)</span> : null}</>} m={l.monthly} a={l.annual} cur={cur} testid={`line-${l.code}`} />)}
          <Row label="Gross" m={b.gross} a={b.gross * 12} cur={cur} strong testid="breakup-gross" />
          {emp.map((l) => <Row key={l.code} label={<>{l.label} <span className="text-xs font-normal text-slate-500">(paid by the company)</span></>} m={l.monthly} a={l.annual} cur={cur} testid={`line-${l.code}`} />)}
          <Row label="CTC" m={b.ctc_monthly} a={b.ctc_annual} cur={cur} strong tone="text-brand-700" testid="breakup-ctc" />
        </tbody>
      </table>
    </div>
  )
}

// Employee PF, ESI, PT, TDS and the take-home
export function TakeHome({ th, currency, testid = 'salary-takehome' }) {
  if (!th) return null
  const cur = currency || 'INR'
  const rows = [['Employee PF', th.employee_pf], ['Employee ESI', th.employee_esi], ['Professional tax', th.pt], ['TDS (estimate)', th.tds]]
  return (
    <div className="space-y-1.5" data-testid={testid}>
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Deductions (a month)</p>
      <dl className="text-sm divide-y divide-slate-100">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-3 py-1">
            <dt className="text-slate-600">{k}</dt><dd className="tabular-nums text-red-600" dir="ltr">{v > 0 ? `- ${money(v, cur)}` : money(0, cur)}</dd>
          </div>
        ))}
        <div className="flex justify-between gap-3 py-1.5 font-semibold text-slate-900">
          <dt>Take-home a month</dt><dd className="tabular-nums text-brand-700" dir="ltr" data-testid="takehome-month">{money(th.take_home, cur)}</dd>
        </div>
        <div className="flex justify-between gap-3 py-1 text-slate-700">
          <dt>Take-home a year</dt><dd className="tabular-nums" dir="ltr">{money(th.annual_take_home, cur)}</dd>
        </div>
      </dl>
      <p className="text-xs text-slate-500">
        {th.regime === 'old' ? 'Old' : 'New'} tax regime{th.fy ? `, tax year ${th.fy}` : ''}. An estimate: their declarations change the TDS.
        {th.to_confirm ? ` ${typeof th.to_confirm === 'string' ? th.to_confirm : "This year's tax rules are not confirmed yet (Income tax → Rules)."}` : ''}
      </p>
    </div>
  )
}

