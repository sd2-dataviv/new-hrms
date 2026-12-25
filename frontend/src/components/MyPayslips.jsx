import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, Download, FileText } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { money } from '../services/money'
import { hijri, useHijri } from '../services/hijri'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import SavedCopyNote from './SavedCopyNote'
import { isLang } from '../i18n/langs'
import { withSavedCopy } from '../services/savedCopy'
import { errorText } from '../services/errors'
import EmptyState from './EmptyState'

/* The employee's own payslips (finalised by HR), in their language (Phase 7 C). */
// Phase 9: the payslip as a PDF in the employee's language (Hindi / Arabic shaped properly)
async function downloadPdf(id, lang) {
  const r = await api.get(`/api/payroll/record/${id}/payslip.pdf?lang=${lang}`, { responseType: 'blob' })
  const name = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || 'payslip.pdf'
  const url = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

export default function MyPayslips() {
  const { user } = useAuth()
  const { t, locale, lang } = useI18n()
  const showHijri = useHijri()
  const [open, setOpen] = useState(null)
  const id = user?.employee_id ?? user?.id
  // 34 E1: the latest payslip is kept for offline viewing
  const { data: got, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['my-payslips', id], enabled: !!id,
    queryFn: () => withSavedCopy('payslip', id, () => api.get(`/api/payroll/${id}`).then((r) => r.data), (rows) => rows.slice(0, 1)),
  })
  const rows = got?.data || []
  if (isLoading) return <LoadingSpinner />
  if (isError) return <LoadError compact error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load your payslips" testId="my-payslips-load-error" />
  if (!rows.length) return <div className="card"><EmptyState icon={FileText} compact title={t('payslip.none')} testid="my-payslips-empty" /></div>
  const lineLabel = (i) => { const k = `payslip.line.${i.code}`; const x = t(k); return x === k ? i.label : x }
  const month = (r) => new Date(r.year, r.month - 1, 15).toLocaleDateString(locale, { month: 'long', year: 'numeric' })
  const payDate = (r) => (r.pay_date ? new Date(`${r.pay_date}T00:00:00`).toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
  return (
    <div className="space-y-3" data-testid="my-payslips">
      <SavedCopyNote at={got?.savedAt} testId="my-payslips-saved-copy" />
      {rows.map((r) => {
        const cur = r.currency || 'INR'
        const fmt = (n) => money(n || 0, cur)
        const off = r.run_kind === 'off_cycle'
        const earn = [
          ...(off && !r.basic_salary ? [] : [[t('payslip.basic'), r.basic_salary]]),
          ...(r.allowance_items?.length ? r.allowance_items.map((a) => [t(`payslip.allowance.${a.kind}`), a.amount]) : (r.hra ? [[t('payslip.hra'), r.hra]] : [])),
          ...(r.earning_items || []).map((i) => [lineLabel(i), i.amount]),
          ...(r.overtime_pay ? [[t('payslip.overtime', { hours: r.overtime_hours ?? '' }), r.overtime_pay]] : []),
          ...(r.production_pay ? [[t(r.pay_basis === 'piece' ? 'payslip.piece' : 'payslip.incentive'), r.production_pay]] : []),
          ...(r.bonus ? [[t('payslip.bonus'), r.bonus]] : []),
          ...(r.arrears ? [[t('payslip.arrears'), r.arrears]] : []),
          ...(r.input_items || []).map((i) => [i.source === 'incentive' ? i.label : i.kind === 'incentive' ? t('payslip.incentive_once') : i.label, i.amount]),
        ]
        const ded = [
          ...(r.employee_pf ? [[t('payslip.pf'), r.employee_pf]] : []),
          ...(r.esi ? [[t('payslip.esi'), r.esi]] : []),
          ...(r.tds ? [[t('payslip.tds'), r.tds]] : []),
          ...(r.professional_tax ? [[t('payslip.pt'), r.professional_tax]] : []),
          ...(r.lwf_employee ? [[t('payslip.lwf'), r.lwf_employee]] : []),
          ...(r.social_items || []).filter((i) => i.employee > 0).map((i) => [i.label, i.employee]),
          ...(r.deduction_items?.length ? r.deduction_items.map((i) => [i.label, i.amount]) : (r.deductions ? [[t('payslip.other'), r.deductions]] : [])),
          ...(r.loan_recovery ? [[t('payslip.loan'), r.loan_recovery]] : []),
        ]
        const employer = (r.employer_items || []).map((i) => [lineLabel(i), i.amount])
        const ctc = (Number(r.gross_salary) || 0) + (r.employer_items || []).reduce((x, i) => x + (Number(i.amount) || 0), 0)
        const isOpen = open === r.id
        const adj = Number(r.paid_days_adjustment) || 0
        return (
          <div key={r.id} className="card" data-testid={off ? `payslip-offcycle-${r.id}` : `payslip-${r.year}-${r.month}`}>
            <button type="button" className="w-full flex items-center gap-3 p-4 text-start" onClick={() => setOpen(isOpen ? null : r.id)} aria-expanded={isOpen}>
              <div className="flex-1 min-w-0">
                {off ? (
                  <>
                    <p className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{[r.label, payDate(r)].filter(Boolean).join(' · ') || month(r)}</p>
                    <p className="text-xs text-slate-500">
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-violet-50 text-violet-700">{t('payslip.off_cycle')}</span>
                      <span className="ms-2">{month(r)}</span>
                    </p>
                  </>
                ) : (
                  <>
                    <p className="font-semibold text-slate-900">{month(r)}</p>
                    <p className="text-xs text-slate-500">
                      {t('payslip.days')}: {t('payslip.days_of', { paid: +(r.paid_days ?? 0).toFixed(2), total: r.days_in_month ?? '' })}
                      {showHijri && <span className="ms-2">{hijri(`${r.year}-${String(r.month).padStart(2, '0')}-01`)}</span>}
                    </p>
                  </>
                )}
                {r.payment_status === 'held' && <p className="text-xs font-medium text-amber-700" data-testid={`payslip-on-hold-${r.id}`}>{t('payslip.on_hold')}</p>}
                {r.paid_at && (
                  <p className="text-xs font-medium text-green-700" data-testid={`payslip-paid-${r.id}`}>
                    {t('payslip.paid_on', { date: new Date(r.paid_at).toLocaleDateString(locale, { day: '2-digit', month: 'short', year: 'numeric' }),
                      ref: r.payment_ref && r.payment_ref !== 'outside' ? ` · UTR ${r.payment_ref}` : '' })}
                  </p>
                )}
              </div>
              <div className="text-end shrink-0">
                <p className="text-xs text-slate-500">{t('payslip.net')}</p>
                <p className="text-lg font-bold text-brand-700" dir="ltr">{fmt(r.net_salary)}</p>
              </div>
              <ChevronDown size={16} className={`shrink-0 text-slate-400 ${isOpen ? 'rotate-180' : ''}`} aria-hidden="true" />
            </button>
            {isOpen && (
              <div className="border-t border-slate-100 p-4 grid gap-4 sm:grid-cols-2 text-sm">
                {[[t('payslip.earnings'), earn, 'text-green-700'], [t('payslip.deductions'), ded, 'text-red-600']].map(([title, lines, tone]) => (
                  <div key={title}>
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1">{title}</p>
                    {lines.length === 0 && <p className="text-slate-400">—</p>}
                    {lines.map(([label, amount], i) => (
                      <div key={`${label}-${i}`} className="flex justify-between gap-3 border-b border-slate-50 py-1">
                        <span className="text-slate-600 min-w-0 break-words">{label}</span><span className={`font-medium shrink-0 ${tone}`} dir="ltr">{fmt(amount)}</span>
                      </div>
                    ))}
                  </div>
                ))}
                {(r.input_items || []).some((i) => i.source === 'incentive') && <IncentiveHow id={r.id} t={t} locale={locale} />}
                {/* Phase 14 A: approved expense claims paid back with the salary (not taxed, outside gross, in net pay) */}
                {r.reimbursement > 0 && (
                  <div className="sm:col-span-2" data-testid={`payslip-reimbursement-${r.id}`}>
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1">{t('payslip.reimbursement')}</p>
                    {(r.reimbursement_items?.length ? r.reimbursement_items.map((i) => [i.label, i.amount, i.claim_id]) : [[t('payslip.reimbursement'), r.reimbursement]]).map(([label, amount, cid], i) => (
                      <div key={`${cid || label}-${i}`} className="flex justify-between gap-3 border-b border-slate-50 py-1">
                        <span className="text-slate-600 min-w-0 break-words">{label}</span><span className="font-medium text-green-700 shrink-0" dir="ltr">{fmt(amount)}</span>
                      </div>
                    ))}
                    <p className="text-xs text-slate-500 mt-1">{t('payslip.reimbursement_note')}</p>
                  </div>
                )}
                {employer.length > 0 && (
                  <div className="sm:col-span-2" data-testid={`payslip-employer-${r.id}`}>
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-400 mb-1">{t('payslip.employer')}</p>
                    {employer.map(([label, amount], i) => (
                      <div key={`${label}-${i}`} className="flex justify-between gap-3 border-b border-slate-50 py-1">
                        <span className="text-slate-600 min-w-0 break-words">{label}</span><span className="font-medium text-slate-800 shrink-0" dir="ltr">{fmt(amount)}</span>
                      </div>
                    ))}
                    <div className="flex justify-between gap-3 py-1">
                      <span className="font-semibold text-slate-700">{t('payslip.ctc')}</span><span className="font-semibold text-slate-900 shrink-0" dir="ltr">{fmt(ctc)}</span>
                    </div>
                  </div>
                )}
                <div className="sm:col-span-2 flex flex-wrap justify-between gap-2 text-xs text-slate-500">
                  <span>{t('payslip.gross')}: <b dir="ltr">{fmt(r.gross_salary)}</b></span>
                  {r.late_days ? <span>{t('payslip.late', { count: r.late_days })}</span> : null}
                  {r.lop_days ? <span>{t('payslip.unpaid', { count: r.lop_days })}</span> : null}
                  {adj ? <span data-testid={`payslip-days-adjusted-${r.id}`}>{t('payslip.days_adjusted', { days: adj > 0 ? `+${+adj.toFixed(2)}` : `${+adj.toFixed(2)}` })}{r.paid_days_note ? ` (${r.paid_days_note})` : ''}</span> : null}
                </div>
                <div className="sm:col-span-2 flex justify-end">
                  <button type="button" className="btn-secondary text-xs" data-testid={`payslip-pdf-${r.id}`}
                    onClick={() => downloadPdf(r.id, isLang(lang) ? lang : 'en').catch((e) => toast.error(errorText(e, 'Could not download the payslip')))}>
                    <Download size={14} aria-hidden="true" /> {t('payslip.pdf')}</button>
                </div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}


/* Phase 7: how each incentive on the payslip was worked out (the plan, the person's figures, each part) */
function IncentiveHow({ id, t, locale }) {
  const [open, setOpen] = useState(false)
  const q = useQuery({ queryKey: ['payslip-incentives', id], enabled: open,
    queryFn: () => api.get(`/api/payroll/record/${id}/incentives`).then((r) => r.data.incentives) })
  const num = (v) => (v == null || v === '' ? '—' : Number(v).toLocaleString(locale, { maximumFractionDigits: 3 }))
  return (
    <div className="sm:col-span-2" data-testid={`payslip-incentive-${id}`}>
      <button type="button" className="text-sm text-brand-700 hover:underline" aria-expanded={open} onClick={() => setOpen(!open)}
        data-testid={`payslip-incentive-how-${id}`}>{open ? t('payslip.inc_hide') : t('payslip.inc_how')}</button>
      {open && (q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the details" />
      ) : (
        <div className="mt-2 space-y-3">
          {!q.data?.length && <p className="text-slate-500">{t('payslip.inc_none')}</p>}
          {(q.data || []).map((x) => <IncentiveCard key={x.input_id} x={x} t={t} num={num} />)}
        </div>
      ))}
    </div>
  )
}

function IncentiveCard({ x, t, num }) {
  const cash = (v) => money(Number(v) || 0, x.currency)
  const names = Object.fromEntries((x.measures || []).map((m) => [m.key, m.name]))
  const fparts = x.formula?.parts || []
  const lines = (x.parts || []).map((p, i) => {
    const f = (p.kind === 'multiplier' ? x.formula?.multiplier : fparts[i]) || {}
    const v = { measure: names[p.measure] || p.measure, value: num(p.value), amount: p.amount != null ? cash(p.amount) : '' }
    if (p.kind === 'per_unit') return t('payslip.inc_per_unit', { ...v, threshold: num(f.threshold), rate: num(f.rate) })
    if (p.kind === 'percent') return t('payslip.inc_percent', { ...v, percent: num(f.percent) })
    if (p.kind === 'slabs') return t('payslip.inc_slabs', { ...v, achieved: num(p.achieved), pay: num(p.pay_percent), base: cash(p.base) })
    if (p.kind === 'rating') return t('payslip.inc_rating', { ...v, pay: num(p.pay_percent), base: cash(p.base) })
    if (p.kind === 'production') return t('payslip.inc_production', v)
    if (p.kind === 'multiplier') return t('payslip.inc_multiplier', { value: num(p.value), factor: num(p.factor) })
    return ''
  }).filter(Boolean)
  const partial = x.period_days && Number(x.factor) !== 1
  return (
    <div className="rounded-lg border border-slate-200 p-3 text-sm space-y-1.5">
      <p className="font-medium text-slate-900 flex justify-between gap-3"><span className="min-w-0 break-words">{x.plan} · {x.period}</span><span className="shrink-0" dir="ltr">{cash(x.amount)}</span></p>
      {(x.measures || []).length > 0 && (
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">{t('payslip.inc_figures')}</p>
          <ul className="text-slate-700">
            {x.measures.map((m) => <li key={m.key}>{m.name}: <span dir="ltr">{m.source === 'production' ? cash(m.value) : num(m.value)}{m.unit && m.source === 'sheet' ? ` ${m.unit}` : ''}</span></li>)}
          </ul>
        </div>
      )}
      <ul className="text-slate-600 list-disc ps-5 space-y-0.5">
        {lines.map((l, i) => <li key={i}>{l}</li>)}
        {partial && <li>{t('payslip.inc_prorate', { days: x.days, total: x.period_days })}</li>}
        {x.capped && <li>{t('payslip.inc_capped')}</li>}
        {x.kind === 'correction' && x.before != null && <li>{t('payslip.inc_correction', { before: cash(x.before), now: cash(x.worked_out) })}</li>}
        {x.changed && <li>{t('payslip.inc_changed')}</li>}
      </ul>
    </div>
  )
}
