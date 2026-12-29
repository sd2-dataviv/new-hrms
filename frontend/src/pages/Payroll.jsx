import { lazy, Suspense, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import PayrollRun from '../components/PayrollRun'
import MyPayslips from '../components/MyPayslips'
import MonthlyInputs, { signed } from '../components/MonthlyInputs'
import PersonInputs from '../components/PersonInputs'
import SalaryHolds from '../components/SalaryHolds'
import PayrollChecks from '../components/PayrollChecks'
import OffCycle from '../components/OffCycle'
import Payouts from '../components/Payouts'
import Payees from '../components/Payees'
import SalaryAdvances from '../components/SalaryAdvances'
import Benefits from '../components/Benefits'
import MySalaryAdvance from '../components/MySalaryAdvance'
import { LanguagePicker, useI18n } from '../i18n'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { IndianRupee, Wallet, Calculator, Loader2, Info, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import Tabs from '../components/Tabs'
import { useAuth } from '../context/AuthContext'

import { money } from '../services/money'
import { hijri, useHijri } from '../services/hijri'
import EmployeePick from '../components/EmployeePick'
import { errorText } from '../services/errors'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { useAiMonth } from '../components/ai/AiProvider'   // plan G
import { plural } from '../services/plural'

const Incentives = lazy(() => import('../components/Incentives'))   // Phase 7: pay HR only, kept out of the payslip page

// The server keeps bonus and deductions as the month's inputs: 0 to 1 crore (services/monthly_inputs.py)
const RULES = {
  employee_id: { required: true, requiredText: 'Select an employee' },
  year: { required: true, label: 'Year', number: true, integer: true },
  bonus: { label: 'Bonus', minNum: 0, maxNum: 10000000 },
  deductions: { label: 'Other deductions', minNum: 0, maxNum: 10000000 },
}

export default function Payroll() {
  const { user, can } = useAuth()
  const canCompute = can('payroll.compute')
  const now = new Date()
  const [form, setForm] = useState({
    employee_id: user?.role === 'admin' ? '' : String(user?.id),
    month: String(now.getMonth() + 1),
    year: String(now.getFullYear()),
    bonus: '0',
    deductions: '0',
  })
  const [result, setResult] = useState(null)
  const [errors, setErrors] = useState({})
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const [params, setParams] = useSearchParams()
  // HR opens on Run Payroll; ?tab=one is the one-person form
  const tab = !canCompute ? 'one' : ['one', 'inputs', 'holds', 'new-hires', 'advances', 'benefits', 'offcycle', 'incentives', 'payouts', 'payees'].includes(params.get('tab')) ? params.get('tab') : 'run'
  const qc = useQueryClient()
  const { t } = useI18n()
  const fmt = (n) => money(n, result?.currency)          // the employee's entity's currency
  const showHijri = useHijri()
  const gulf = !!result && (result.allowances_total != null || result.social_employee != null)
  const jm = gulf && result.allowances_total == null      // §79: Jamaica has statutory lines but no Gulf allowances
  // plan G: a question asked from this tab is about the month chosen here (Run Payroll names its own)
  useAiMonth(canCompute && tab === 'one' ? form.year : null, form.month)


  const mutation = useMutation({
    mutationFn: ({ employee_id, month, year, ...body }) =>
      api.post(`/api/payroll/compute/${employee_id}/${month}/${year}`, body).then((r) => r.data),
    onSuccess: (data) => {
      setResult(data)
      for (const k of [['pay-inputs-person'], ['pay-inputs'], ['deductions']]) qc.invalidateQueries({ queryKey: k })
      toast.success('Payroll computed!')
    },
    onError: (e) => toast.error(errorText(e, 'Could not compute the payroll')),
  })

  const handleCompute = (e) => {
    e.preventDefault()
    const errs = checkForm(form, RULES)
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    mutation.mutate({
      employee_id: form.employee_id,
      month: form.month,
      year: form.year,
      bonus: parseFloat(form.bonus) || 0,
      deductions: parseFloat(form.deductions) || 0,
    })
  }

  // From the Monthly inputs table: that person and month on the One employee tab
  const openPerson = (id, year, month) => {
    setForm((f) => ({ ...f, employee_id: String(id), year: String(year), month: String(month) }))
    setResult(null)
    setParams({ tab: 'one' })
  }


  return (
    <div className={`space-y-6 ${tab === 'one' && !canCompute ? 'max-w-3xl' : 'max-w-6xl'}`}>
      <div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="page-title">
            {canCompute ? 'Payroll' : t('payslip.title')}
          </h1>
          {!canCompute && <LanguagePicker compact />}
        </div>
        {!canCompute && (
          <p className="page-subtitle">
            {t('payslip.intro')}
          </p>
        )}
      </div>
      {/* Phase 7 C: an employee's own finalised payslips, in their language */}
      {!canCompute && <MyPayslips />}
      {!canCompute && <MySalaryAdvance />}
      {canCompute && (
        <Tabs label="Payroll" dense value={tab} onChange={(k) => setParams(k === 'run' ? {} : { tab: k })}
          tabs={[['run', 'Run Payroll'], ['one', 'One Employee'], ['inputs', 'Monthly Inputs'], ['holds', 'Holds'], ['new-hires', 'New Hires'], ['advances', 'Advances'], ['benefits', 'Benefits'], ['offcycle', 'Off-cycle'], ['incentives', 'Incentives'], ['payouts', 'Payouts'], ['payees', 'Contractors']]
            .map(([id, label]) => ({ id, label, testid: `payroll-tab-${id}` }))} />
      )}
      {tab === 'run' && <PayrollRun />}
      {tab === 'inputs' && <MonthlyInputs onOpenPerson={openPerson} />}
      {tab === 'holds' && <SalaryHolds />}
      {tab === 'new-hires' && <PayrollChecks />}
      {tab === 'advances' && <SalaryAdvances />}
      {tab === 'benefits' && <Benefits />}
      {tab === 'offcycle' && <OffCycle />}
      {tab === 'incentives' && <Suspense fallback={<LoadingSpinner />}><Incentives /></Suspense>}
      {tab === 'payouts' && <Payouts />}
      {tab === 'payees' && <Payees />}

      {/* UI-027: the one-person form stays narrow; the tab row above uses the page width */}
      {canCompute && tab === 'one' && (
      <div className="max-w-3xl space-y-6">
      {/* Same fix as Documents: the whole Compute panel is gated, not just the
          employee picker. An employee could previously fill in the form and
          press Compute Payroll, only to be refused by the server. */}
      {canCompute && tab === 'one' && (
      <div className="card p-6">
        <h2 className="text-base font-semibold text-slate-900 mb-5">Compute Salary</h2>
        <form onSubmit={handleCompute} noValidate className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            {(
              <div className="sm:col-span-3">
                <label className="label label-req" htmlFor="pay-employee">Employee</label>
                <EmployeePick
                  id="pay-employee"
                  value={form.employee_id}
                  onChange={(e) => set('employee_id', e.target.value)}
                  required
                  placeholder="Select employee…"
                  optionLabel={(e) => (e.department ? `${e.name} — ${e.department}` : e.name)}
                  {...invalidProps('pay-employee', errors.employee_id)}
                />
                {errors.employee_id && <p id="pay-employee-error" className="field-error" role="alert">{errors.employee_id}</p>}
              </div>
            )}
            <div>
              <label className="label label-req" htmlFor="pay-month">Month</label>
              <select
                id="pay-month"
                value={form.month}
                onChange={(e) => set('month', e.target.value)}
                className="input"
              >
                {Array.from({ length: 12 }, (_, i) => (
                  <option key={i + 1} value={i + 1}>
                    {new Date(0, i).toLocaleString('default', { month: 'long' })}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label label-req" htmlFor="pay-year">Year</label>
              <input
                id="pay-year"
                type="number"
                inputMode="numeric"
                step={1}
                value={form.year}
                onChange={(e) => set('year', e.target.value)}
                className="input"
                {...invalidProps('pay-year', errors.year)}
              />
              {errors.year && <p id="pay-year-error" className="field-error" role="alert">{errors.year}</p>}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {[['bonus', 'Bonus'], ['deductions', 'Other Deductions']].map(([key, label]) => (
              <div key={key}>
                <label className="label" htmlFor={`pay-${key}`}>{label}</label>
                <input
                  id={`pay-${key}`}
                  type="number"
                  step="0.01"
                  min="0"
                  max="10000000"
                  inputMode="decimal"
                  value={form[key]}
                  onChange={(e) => set(key, e.target.value)}
                  className="input"
                  aria-invalid={errors[key] ? true : undefined}
                  aria-describedby={errors[key] ? `pay-${key}-error pay-inputs-help` : 'pay-inputs-help'}
                />
                {errors[key] && <p id={`pay-${key}-error`} className="field-error" role="alert">{errors[key]}</p>}
              </div>
            ))}
            <p id="pay-inputs-help" className="sm:col-span-2 -mt-2 text-xs text-slate-500">Saved as this month's inputs (kept for Run payroll)</p>
          </div>

          <p className="flex items-start gap-1.5 text-xs text-slate-500">
            <Info size={12} className="mt-0.5 shrink-0" />
            HRA (40% of basic), overtime (the shift's rate; 2× in a factory), PF, ESI, TDS, Professional Tax and LWF are worked out automatically. Fines, canteen, uniform and loan instalments come from Compliance → Loans &amp; deductions. Gulf staff (UAE, Saudi Arabia, Qatar, Kuwait, Oman, Bahrain): allowances, the country's overtime and social insurance instead, no income tax. Jamaica: NIS, NHT, Education Tax, PAYE, HEART and the pension plan from the company's rules instead, no HRA.
          </p>

          <button
            type="submit"
            disabled={mutation.isPending}
            className="btn-primary px-6 py-2.5"
          >
            {mutation.isPending ? <Loader2 size={16} className="animate-spin" /> : <Calculator size={16} />}
            {mutation.isPending ? 'Computing…' : 'Compute Payroll'}
          </button>
        </form>
      </div>
      )}

      {canCompute && tab === 'one' && form.employee_id && (
        <PersonInputs key={`${form.employee_id}-${form.year}-${form.month}`} employeeId={form.employee_id} year={form.year} month={form.month}
          currency={result && String(result.employee_id) === String(form.employee_id) ? result.currency || 'INR' : null} />
      )}

      {result && tab === 'one' && (
        <div className="card p-6">
          <h2 className="text-base font-semibold text-slate-900 mb-1 flex flex-wrap items-center gap-2">
            {(result.currency || 'INR') === 'INR' ? <IndianRupee size={18} className="text-brand-600" /> : <Wallet size={18} className="text-brand-600" />}
            Salary Breakdown — {new Date(result.year, result.month - 1).toLocaleString('default', { month: 'long' })} {result.year}
            {(showHijri || result.hijri) && <span className="text-xs font-normal text-slate-500" data-testid="payroll-hijri">({hijri(`${result.year}-${String(result.month).padStart(2, '0')}-01`)} – {hijri(`${result.year}-${String(result.month).padStart(2, '0')}-${String(result.days_in_month || 28).padStart(2, '0')}`)})</span>}
          </h2>
          {result.employee_name && (
            <p className="text-sm text-slate-500 mb-5 ms-7 min-w-0 [overflow-wrap:anywhere]">
              {result.employee_name}
              {result.employee_email && <span className="text-slate-400"> · {result.employee_email}</span>}
              {result.status && <span data-testid="payroll-status" className={`ms-2 inline-block px-2 py-0.5 rounded-full text-xs font-medium ring-1 ring-inset ${result.status === 'final' ? 'bg-blue-50 text-blue-700 ring-blue-600/15' : 'bg-slate-100 text-slate-700 ring-slate-500/15'}`}>{result.status === 'final' ? 'Final' : 'Draft: finalise it on Run Payroll'}</span>}
            </p>
          )}
          {(result.is_contractor || (result.pay_basis && result.pay_basis !== 'monthly')) && (
            <div data-testid="payroll-contract" className="mb-4 rounded-[10px] border border-orange-200 bg-orange-50 px-3 py-2 text-sm text-orange-800">
              {result.is_contractor ? 'Contractor statement: no PF, ESI or TDS (the agency handles those). ' : ''}
              {result.pay_basis === 'daily' && `Paid by the day: ${fmt(result.pay_rate)} × ${plural(result.paid_days, 'day')} worked.`}
              {result.pay_basis === 'hourly' && `Paid by the hour: ${fmt(result.pay_rate)} × ${result.active_hours} h worked.`}
              {result.pay_basis === 'piece' && `Paid by the piece: ${(result.production_items || []).map((i) => `${i.good} × ${i.name}`).join(', ') || 'no production recorded'}.`}
            </div>
          )}
          {result.payment_status === 'held' && (
            <div data-testid="payroll-held" className="mb-4 flex items-start gap-2 rounded-[10px] border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
              <AlertTriangle size={16} className="mt-0.5 shrink-0" /> Payment on hold: left out of the bank file until released (Holds tab)
            </div>
          )}
          {result.payment_status === 'released' && (
            <p data-testid="payroll-released" className="mb-4 rounded-[10px] border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
              Paid by the released salaries file{result.released_at ? ` (released ${new Date(result.released_at).toLocaleDateString()})` : ''}
            </p>
          )}
          {result.paid_at && (
            <p data-testid="payroll-paid" className="mb-4 text-sm font-medium text-emerald-700">
              {t('payslip.paid_on', { date: new Date(result.paid_at).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }),
                ref: result.payment_ref && result.payment_ref !== 'outside' ? ` · UTR ${result.payment_ref}` : '' })}
            </p>
          )}
          {result.warnings?.map((w) => (
            <div key={w} data-testid="payroll-warning"
              className="mb-4 flex items-start gap-2 rounded-[10px] border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
              <AlertTriangle size={16} className="mt-0.5 shrink-0" /> {w}
            </div>
          ))}

          {/* Attendance stats */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-6" data-testid="payroll-days">
            {(result.paid_days != null ? [
              ['Paid days', `${+result.paid_days.toFixed(2)} / ${result.days_in_month}`],
              ['Unpaid days (LOP)', `${+(result.lop_days || 0).toFixed(2)}`],
              ['Late days', `${result.late_days || 0}${result.late_allowed != null ? ` (${result.late_allowed} allowed)` : ''}${result.late_deduction ? ` −${fmt(result.late_deduction)}` : ''}`],
              ['Hours worked', `${result.active_hours}h`],
            ] : [
              ['Hours worked', `${result.active_hours}h`],
              ['Expected Hours', `${result.expected_hours}h`],
            ]).map(([label, val]) => (
              <div key={label} className="rounded-[10px] bg-slate-50 px-4 py-3">
                <p className="text-xs text-slate-500">{label}</p>
                <p className="text-lg font-semibold text-slate-900 tabular-nums mt-0.5">{val}</p>
              </div>
            ))}
          </div>
          {(result.paid_days_note || result.paid_days_adjustment) && (
            <p className="-mt-4 mb-6 text-xs text-slate-500" data-testid="payroll-days-note">
              Paid days corrected{result.paid_days_adjustment ? ` ${signed(result.paid_days_adjustment)}` : ''}{result.paid_days_note ? `: ${result.paid_days_note}` : ''}
            </p>
          )}

          {/* Earnings */}
          <div className="mb-4">
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wide mb-2">Earnings</p>
            <div className="space-y-2 text-sm">
              {[
                [result.paid_days != null ? `Basic Salary (${+result.paid_days.toFixed(2)} of ${result.days_in_month} days)` : 'Basic Salary (attendance-prorated)', result.basic_salary],
                ...(jm ? [] : gulf ? (result.allowance_items || []).map((a) => [a.label, a.amount]) : [[result.structure_id ? 'HRA' : 'HRA (40% of Basic)', result.hra]]),
                ...(!gulf ? (result.earning_items || []).map((i) => [i.label, i.amount]) : []),
                ...(result.overtime_pay > 0 ? [[`Overtime Pay${result.overtime_hours ? ` (${result.overtime_hours} h)` : ''}`, result.overtime_pay]] : []),
                ...(result.production_pay > 0 ? [[result.pay_basis === 'piece' ? 'Piece-rate pay' : 'Production incentive', result.production_pay]] : []),
                ['Bonus', result.bonus],
                ...(result.arrears > 0 ? [['Salary arrears', result.arrears]] : []),
                ...(result.input_items || []).map((i) => [i.label, i.amount]),
              ].map(([label, val], idx) => (
                <div key={`${label}-${idx}`} className="flex justify-between gap-3 border-b border-slate-100 pb-2" data-testid="payroll-earning">
                  <span className="text-slate-600">{label}</span>
                  <span className="shrink-0 text-end font-medium text-emerald-700 tabular-nums">{fmt(val)}</span>
                </div>
              ))}
              <div className="flex justify-between gap-3 pb-2">
                <span className="font-semibold text-slate-700">Gross Salary</span>
                <span className="shrink-0 text-end font-semibold text-slate-900 tabular-nums">{fmt(result.gross_salary)}</span>
              </div>
            </div>
          </div>

          {/* Deductions */}
          <div className="mb-4">
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wide mb-2">Deductions</p>
            <div className="space-y-2 text-sm">
              {[
                ...(gulf ? (result.social_items || []).filter((i) => i.employee > 0).map((i) => [jm ? i.label : `${i.label} (employee)`, i.employee]) : [
                  ['Employee PF (12% of basic)', result.employee_pf],
                  ['ESI (0.75% — applicable ≤ ₹21,000 gross)', result.esi],
                  ['TDS / Income Tax (New Regime 2024-25)', result.tds],
                ]),
                ...(result.professional_tax > 0 ? [['Professional Tax (state)', result.professional_tax]] : []),
                ...(result.lwf_employee > 0 ? [['Labour Welfare Fund', result.lwf_employee]] : []),
                ...(result.leave_deduction > 0 ? [[`LOP Deduction (${result.lop_days} day(s))`, result.leave_deduction]] : []),
                ...(result.deduction_items?.length
                  ? result.deduction_items.map((i) => [i.label, i.amount])
                  : [['Other Deductions', result.deductions]]),
                ...(result.loan_recovery > 0 ? [['Loan / advance instalment', result.loan_recovery]] : []),
              ].map(([label, val], idx) => (
                <div key={`${label}-${idx}`} className="flex justify-between gap-3 border-b border-slate-100 pb-2" data-testid="payroll-deduction">
                  <span className="text-slate-600">{label}</span>
                  <span className={`shrink-0 text-end font-medium tabular-nums ${val > 0 ? 'text-red-600' : 'text-slate-400'}`}>
                    {val > 0 ? `- ${fmt(val)}` : fmt(0)}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Phase 14 A: approved expense claims paid back with the salary: not taxed, outside gross, in the net */}
          {result.reimbursement > 0 && (
            <div className="mb-4" data-testid="payroll-reimbursement">
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wide mb-2">Expense Claims Paid Back</p>
              <div className="space-y-2 text-sm">
                {(result.reimbursement_items?.length ? result.reimbursement_items : [{ label: 'Expense claims', amount: result.reimbursement }]).map((i, idx) => (
                  <div key={`${i.claim_id || i.label}-${idx}`} className="flex justify-between gap-3 border-b border-slate-100 pb-2">
                    <span className="text-slate-600 min-w-0 break-words">{i.label}</span>
                    <span className="font-medium text-emerald-700 tabular-nums shrink-0">+ {fmt(i.amount)}</span>
                  </div>
                ))}
                <p className="text-xs text-slate-500">Not taxed and not part of the gross; already included in the Net Take-Home below.</p>
              </div>
            </div>
          )}

          {/* Employer cost info */}
          {(!gulf || jm) && result.employer_items?.length > 0 ? (
            <div className="mb-5 text-sm bg-blue-50 rounded-[10px] px-4 py-3 space-y-1.5" data-testid="payroll-employer">
              <p className="text-xs font-semibold text-blue-700 uppercase tracking-wide">Paid by the Company (Not Deducted)</p>
              {result.employer_items.map((i, idx) => (
                <div key={`${i.code || i.label}-${idx}`} className="flex justify-between gap-3">
                  <span className="text-slate-600 min-w-0 break-words">{i.label}</span>
                  <span className="font-medium text-blue-700 tabular-nums shrink-0">{fmt(i.amount)}</span>
                </div>
              ))}
              <div className="flex justify-between gap-3 border-t border-blue-100 pt-1.5" data-testid="payroll-ctc-month">
                <span className="font-semibold text-slate-700">CTC This Month</span>
                <span className="font-semibold text-slate-900 tabular-nums shrink-0">{fmt((Number(result.gross_salary) || 0) + result.employer_items.reduce((s, i) => s + (Number(i.amount) || 0), 0))}</span>
              </div>
              {result.min_wage != null && (
                <p className="text-xs text-slate-500">{jm ? 'Minimum wage' : 'State minimum wage'}: <strong className={result.below_min_wage ? 'text-red-600' : 'text-blue-600'}>{fmt(result.min_wage)}</strong>{result.below_min_wage ? ' (paid below it)' : ''}</p>
              )}
            </div>
          ) : (
          <div className="mb-5 text-xs text-slate-500 bg-blue-50 rounded-[10px] px-4 py-3 flex items-start gap-2">
            <Info size={13} className="mt-0.5 text-blue-400 shrink-0" />
            <span>{jm ? <>Employer contributions: <strong className="text-blue-600">{fmt(result.social_employer || 0)}</strong></> : gulf ? <>No income tax. Employer social insurance: <strong className="text-blue-600">{fmt(result.social_employer || 0)}</strong>{result.air_ticket_accrual ? <> · Air ticket accrued this month: <strong className="text-blue-600">{fmt(result.air_ticket_accrual)}</strong></> : null}</>
              : <>Employer PF contribution: <strong className="text-blue-600">{fmt(result.employer_pf)}</strong> (12% of basic — paid by company, not deducted from salary)</>}
              {!gulf && result.employer_esi > 0 && <> · Employer ESI: <strong className="text-blue-600">{fmt(result.employer_esi)}</strong></>}
              {result.lwf_employer > 0 && <> · Employer LWF: <strong className="text-blue-600">{fmt(result.lwf_employer)}</strong></>}
              {result.min_wage != null && <> · {jm ? 'Minimum wage' : 'State minimum wage'}: <strong className={result.below_min_wage ? 'text-red-600' : 'text-blue-600'}>{fmt(result.min_wage)}</strong>{result.below_min_wage ? ' (paid below it)' : ''}</>}</span>
          </div>
          )}

          {/* Net */}
          <div className="flex justify-between items-center gap-3 pt-3 border-t border-slate-200">
            <span className="font-semibold text-slate-900 text-base">Net Take-Home</span>
            <span className="text-2xl font-semibold text-brand-600 tabular-nums">{fmt(result.net_salary)}</span>
          </div>
        </div>
      )}
      </div>
      )}
    </div>
  )
}
