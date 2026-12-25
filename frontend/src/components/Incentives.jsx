import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Plus, Loader2, ArrowLeft, Calculator, Send, Check, Ban, RotateCcw, Download, Upload, FileCheck2, Lock, Pencil, Power, ChevronDown, Search,
  Target, FileSpreadsheet, AlertTriangle, CheckCircle2,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money, currencySymbol } from '../services/money'
import { errorText, errorCode } from '../services/errors'
import { checkForm, checkField, focusFirstError, confirmDiscard } from '../services/validate'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import EmptyState from './EmptyState'
import Tabs from './Tabs'
import { Modal } from './salaryCommon'
import { ConfirmDialog, Field } from './hiringCommon'
import { FieldError, errProps, fmtWhen } from './journeyCommon'
import { FormError, splitErrors } from './expenseCommon'
import { downloadFile, dateText } from './taxCommon'
import { useWide } from './ai/common'
import {
  TONE, CADENCE, MONTHS_OF, MONTH_NAMES, PLAN_KIND, RUN_KIND, RUN_STATUS, LINE_STATUS, FLAGS, Chip, FlagChip, InfoNote,
  addMonths, shiftIso, maxIso, monthText, periodEnd, periodText, currentStart, periodOptions, versionInEffect, fmtValue,
  emptyVersion, versionFromApi, versionToApi, checkVersion, clearErrs, EDITOR_FIELD, useEditorState, formulaSummary, eligibilityText,
  measuresText, VersionEditor,
} from './incentiveCommon'

/* Payroll → Incentives (Phase 7, §66): plans worked out per period, approved by another pay HR person, paid as pay inputs. */

const LONG = { timeout: 15 * 60_000 }
const th = 'px-3 py-2 text-start font-medium'
const td = 'px-3 py-2 align-top'
const num = 'px-3 py-2 align-top text-end tabular-nums whitespace-nowrap'
const TAP = 'min-h-11 sm:min-h-0'
const amountOf = (n, cur) => money(Number(n) || 0, cur)
const people = (n) => `${n} ${n === 1 ? 'person' : 'people'}`
const minIso = (a, b) => (a < b ? a : b)
const ACTIVE = { on: ['Active', 'green'], off: ['Switched Off', 'slate'] }
const OPEN_RUN = ['draft', 'submitted', 'returned']
const PLAN_FIELD = /^(name|code|entity_id|cadence|year_start_month|kind)$/
const companyText = (p) => p.entity || `Companies paying in ${p.currency}`
const cadenceText = (p) => (p.cadence === 'monthly' ? 'Monthly' : `${CADENCE[p.cadence] || p.cadence}, plan year from ${MONTH_NAMES[(p.year_start_month || 1) - 1]}`)

const useOptions = () => useQuery({ queryKey: ['incentive-options'], queryFn: () => api.get('/api/incentives/options').then((r) => r.data), staleTime: 300_000 })
const usePlans = () => useQuery({ queryKey: ['incentive-plans'], queryFn: () => api.get('/api/incentives/plans').then((r) => r.data) })
const usePlan = (id, enabled = true) => useQuery({
  queryKey: ['incentive-plan', id], queryFn: () => api.get(`/api/incentives/plans/${id}`).then((r) => r.data), enabled: !!id && enabled,
})
const useRuns = (planId, status, enabled = true) => useQuery({
  queryKey: ['incentive-runs', planId ? String(planId) : '', status || ''],
  queryFn: () => api.get('/api/incentives/runs', { params: { ...(planId ? { plan_id: Number(planId) } : {}), ...(status ? { status } : {}) } }).then((r) => r.data),
  enabled,
})

export default function Incentives() {
  const [params, setParams] = useSearchParams()
  const runId = Number(params.get('run')) || null
  const planId = Number(params.get('plan')) || null
  const view = params.get('view')
  const go = (p = {}) => setParams({ tab: 'incentives', ...p })
  const openRun = (id) => go({ run: String(id) })
  return (
    <div className="space-y-5" data-testid="incentives">
      {!runId && !planId && (
        <Tabs label="Incentives" value={view === 'plans' ? 'plans' : 'runs'} onChange={(k) => go(k === 'plans' ? { view: 'plans' } : {})}
          tabs={[['runs', 'Runs', 'inc-tab-runs'], ['plans', 'Plans', 'inc-tab-plans']].map(([id, label, testid]) => ({ id, label, testid }))} />
      )}
      {runId ? <RunPage key={runId} id={runId} onBack={() => go({})} onOpen={openRun} />
        : planId ? (
          <PlanPage key={planId} id={planId} view={view === 'measures' ? 'measures' : 'versions'} onBack={() => go({ view: 'plans' })}
            onView={(v) => go({ plan: String(planId), ...(v === 'measures' ? { view: v } : {}) })} />
        ) : view === 'plans' ? (
          <PlanList start={params.get('new') === '1'} onOpen={(id, v) => go({ plan: String(id), ...(v ? { view: v } : {}) })} onDone={() => go({ view: 'plans' })} />
        ) : <RunList onOpen={openRun} onNewPlan={() => go({ view: 'plans', new: '1' })} />}
    </div>
  )
}

function BackLink({ onClick, children }) {
  return (
    <button type="button" className={`inline-flex items-center gap-1 text-sm text-brand-700 hover:underline ${TAP}`} onClick={onClick}>
      <ArrowLeft size={14} className="rtl:rotate-180" aria-hidden="true" /> {children}
    </button>
  )
}

function Stat({ label, value, tone, testid }) {
  return (
    <div className="rounded-[10px] bg-slate-50 px-4 py-3" data-testid={testid}>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className={`mt-0.5 text-lg font-semibold tabular-nums [overflow-wrap:anywhere] ${tone === 'amber' ? 'text-amber-800' : 'text-slate-900'}`}>{value}</dd>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the runs */

function RunList({ onOpen, onNewPlan }) {
  const [planId, setPlanId] = useState('')
  const [status, setStatus] = useState('')
  const [adding, setAdding] = useState(false)
  const plans = usePlans()
  const list = useRuns(planId, status)
  const planList = plans.data || []
  const filtered = !!(planId || status)
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-full sm:w-64">
          <label className="label" htmlFor="ir-plan">Plan</label>
          <select id="ir-plan" className="input" value={planId} onChange={(e) => setPlanId(e.target.value)}>
            <option value="">All plans</option>
            {planList.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
          </select>
        </div>
        <div className="w-full sm:w-56">
          <label className="label" htmlFor="ir-status">Status</label>
          <select id="ir-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {Object.entries(RUN_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <span className="flex-1" />
        {!adding && planList.length > 0 && (
          <button type="button" className={`btn-primary ${TAP}`} onClick={() => setAdding(true)} data-testid="inc-run-new">
            <Plus size={15} aria-hidden="true" /> New Run
          </button>
        )}
      </div>
      {adding && <NewRunForm plans={planList} startPlan={planId} onCancel={() => setAdding(false)} onOpen={onOpen}
        onCreated={(id) => { setAdding(false); onOpen(id) }} />}

      <div className="card overflow-x-auto">
        {list.isLoading ? <LoadingSpinner /> : list.isError ? (
          <div className="p-4"><LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the incentive runs" /></div>
        ) : !list.data?.length ? (
          plans.isSuccess && !planList.length ? (
            <EmptyState icon={Target} title="No Incentive Plans Yet" testid="inc-runs-empty"
              text="Make a plan first: who is in it, the measures and the formula. Then work out a period here."
              action={<button type="button" className="btn-primary" onClick={onNewPlan}><Plus size={15} aria-hidden="true" /> New Plan</button>} />
          ) : (
            <EmptyState icon={Calculator} title={filtered ? 'No Runs Match These Filters' : 'No Incentive Runs Yet'} testid="inc-runs-empty"
              text={filtered ? 'Pick another plan or status above.' : 'Work out a plan for a period with New Run; another pay HR person approves it before it is paid.'} />
          )
        ) : (
          <table className="w-full min-w-[920px] text-sm" data-testid="inc-runs">
            <thead className="table-head"><tr>
              {['Run', 'Period', 'Kind', 'Status'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['People Paid', 'Total', 'Exceptions'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              <th className={th}>Made By</th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {list.data.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50" onClick={() => onOpen(r.id)} data-testid={`inc-run-${r.id}`}>
                  <td className={td}>
                    <button type="button" className="block max-w-[16rem] truncate text-start font-medium text-brand-700 hover:underline" title={r.plan.name}
                      onClick={(e) => { e.stopPropagation(); onOpen(r.id) }}>{r.plan.name}</button>
                    <span className="block text-xs text-slate-500"><span className="font-mono">{r.plan.code}</span> · #{r.id}</span>
                  </td>
                  <td className={`${td} whitespace-nowrap`}>{r.period}</td>
                  <td className={td}><Chip map={RUN_KIND} k={r.kind} /></td>
                  <td className={td}><Chip map={RUN_STATUS} k={r.status} /></td>
                  <td className={num}>{r.count}</td>
                  <td className={`${num} font-medium text-slate-900`}>
                    {amountOf(r.total, r.plan.currency)}
                    {r.over_budget && <span className="block text-xs font-medium text-amber-800">Over budget</span>}
                  </td>
                  <td className={`${num} ${r.exceptions ? 'font-medium text-amber-800' : ''}`}>{r.exceptions}</td>
                  <td className={`${td} text-xs text-slate-600`}>{r.created_by || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

// The periods a run can be made for, newest first: from the plan's first version, up to the current period
function runPeriods(plan) {
  if (!plan) return []
  const cur = currentStart(plan.cadence, plan.year_start_month)
  const first = plan.versions?.[0]?.effective_from || cur
  return periodOptions(plan.cadence, plan.year_start_month, maxIso(first, shiftIso(cur, -36)), maxIso(cur, first)).reverse()
}
// The last finished period when there is one, else the newest
function defaultRunPeriod(plan) {
  const list = runPeriods(plan)
  if (!list.length) return ''
  const last = shiftIso(currentStart(plan.cadence, plan.year_start_month), -(MONTHS_OF[plan.cadence] || 1))
  return (list.find((p) => p.value === last) || list[0]).value
}
// Paid in the month after the period, as the server does
function payDefault(iso, cadence) {
  if (!iso) return { year: String(new Date().getFullYear()), month: String(new Date().getMonth() + 1) }
  const [y, m] = addMonths(...periodEnd(iso, cadence), 1)
  return { year: String(y), month: String(m) }
}

function NewRunForm({ plans, startPlan, onCancel, onCreated, onOpen }) {
  const qc = useQueryClient()
  const active = plans.filter((p) => p.is_active)
  const [planId, setPlanId] = useState(() => String((active.find((p) => String(p.id) === String(startPlan)) || active[0])?.id || ''))
  const plan = active.find((p) => String(p.id) === planId)
  const periods = useMemo(() => runPeriods(plan), [plan])
  const [period, setPeriod] = useState(() => defaultRunPeriod(plan))
  const [pay, setPay] = useState(() => payDefault(defaultRunPeriod(plan), plan?.cadence))
  const [kind, setKind] = useState('regular')
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const runs = useRuns(planId, '', !!planId)
  const clear = (k) => setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' }))
  const pickPlan = (id) => {
    const p = active.find((x) => String(x.id) === id)
    const d = defaultRunPeriod(p)
    setPlanId(id); setPeriod(d); setPay(payDefault(d, p?.cadence)); setKind('regular'); setErrs({ fields: {}, text: '' })
  }
  const pickPeriod = (v) => { setPeriod(v); setPay(payDefault(v, plan?.cadence)); clear('period_start') }
  const same = (runs.data || []).filter((r) => r.period_start === period && r.status !== 'cancelled')
  const canCorrect = same.some((r) => r.kind === 'regular' && r.status === 'approved')
  const k = canCorrect ? kind : 'regular'
  const blocker = k === 'regular' ? same.find((r) => r.kind === 'regular') : same.find((r) => r.kind === 'correction' && OPEN_RUN.includes(r.status))
  const create = useMutation({
    mutationFn: () => api.post('/api/incentives/runs', { plan_id: Number(planId), period_start: period, pay_year: Number(pay.year), pay_month: Number(pay.month), kind: k }, LONG)
      .then((r) => r.data),
    onSuccess: (run) => {
      for (const key of [['incentive-runs'], ['incentive-plans']]) qc.invalidateQueries({ queryKey: key })
      qc.setQueryData(['incentive-run', run.id], run)
      toast.success(`Worked out ${run.plan.name}, ${run.period}: ${people(run.count)} paid`)
      onCreated(run.id)
    },
    onError: (e) => {
      const s = splitErrors(e, ['plan_id', 'period_start', 'pay_year', 'pay_month', 'kind'], 'Could not make the run')
      setErrs({ fields: s.fields, text: s.text })
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const f = {}
    if (!planId) f.plan_id = 'Pick a plan'
    if (!period) f.period_start = 'Pick a period'
    const yErr = checkField(pay.year, { required: true, label: 'Year', number: true, integer: true, minNum: 2000, maxNum: 2100 })
    if (yErr) f.pay_year = yErr
    else if (period && plan) {
      const [ey, em] = periodEnd(period, plan.cadence)
      if (Number(pay.year) * 12 + Number(pay.month) < ey * 12 + em) f.pay_month = `${monthText(ey, em)} or later (the period's last month)`
    }
    setErrs({ fields: f, text: '' })
    if (Object.keys(f).length) { focusFirstError(); return }
    create.mutate()
  }
  const fe = errs.fields
  const busy = create.isPending
  return (
    <form className="card space-y-4 p-5" onSubmit={submit} noValidate data-testid="inc-run-form" aria-label="New incentive run">
      <div>
        <h3 className="font-semibold text-slate-900">New Incentive Run</h3>
        <p className="text-xs text-slate-500">Works out everyone in the plan&apos;s company for the period, with the reason for anyone left out. Another pay HR person approves it.</p>
      </div>
      {!active.length ? <InfoNote>Every plan is switched off. Switch one on under Plans first.</InfoNote> : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr_0.7fr]">
            <Field id="ir-new-plan" label="Plan" required error={fe.plan_id}>
              <select id="ir-new-plan" className="input" value={planId} onChange={(e) => pickPlan(e.target.value)} disabled={busy} {...errProps('ir-new-plan', fe.plan_id)}>
                {active.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
              </select>
            </Field>
            <Field id="ir-new-period" label="Period" required error={fe.period_start}>
              <select id="ir-new-period" className="input" value={period} onChange={(e) => pickPeriod(e.target.value)} disabled={busy || !periods.length}
                {...errProps('ir-new-period', fe.period_start)} data-testid="inc-run-period">
                {!periods.length && <option value="">No period yet</option>}
                {periods.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
              </select>
            </Field>
            <Field id="ir-new-month" label="Paid With" required error={fe.pay_month}>
              <select id="ir-new-month" className="input" value={pay.month} disabled={busy} {...errProps('ir-new-month', fe.pay_month)}
                onChange={(e) => { setPay((x) => ({ ...x, month: e.target.value })); clear('pay_month') }}>
                {MONTH_NAMES.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
              </select>
            </Field>
            <Field id="ir-new-year" label="Year" required error={fe.pay_year}>
              <input id="ir-new-year" type="number" inputMode="numeric" min={2000} max={2100} step={1} className="input" value={pay.year} disabled={busy}
                {...errProps('ir-new-year', fe.pay_year)} onChange={(e) => { setPay((x) => ({ ...x, year: e.target.value })); clear('pay_year'); clear('pay_month') }} />
            </Field>
          </div>
          <p className="-mt-2 text-xs text-slate-500">Paid with that month&apos;s payroll, or the next month still open for the person.</p>
          <fieldset>
            <legend className="label">Kind</legend>
            <div className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
              <label className={`flex items-center gap-2 ${TAP}`} htmlFor="ir-kind-regular">
                <input id="ir-kind-regular" type="radio" name="ir-kind" checked={k === 'regular'} onChange={() => setKind('regular')} disabled={busy} /> Regular
              </label>
              <label className={`flex items-center gap-2 ${TAP} ${canCorrect ? '' : 'text-slate-500'}`} htmlFor="ir-kind-correction">
                <input id="ir-kind-correction" type="radio" name="ir-kind" checked={k === 'correction'} onChange={() => setKind('correction')} disabled={busy || !canCorrect} />
                Correction
              </label>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {canCorrect ? 'A correction works the period out again and pays only the difference from the approved run.' : 'A correction needs an approved regular run for the period.'}
            </p>
          </fieldset>
          {blocker && (
            <InfoNote tone="amber" testid="inc-run-exists">
              {k === 'regular' ? `This period already has run #${blocker.id} (${RUN_STATUS[blocker.status]?.[0] || blocker.status}).` : `Correction run #${blocker.id} for this period is still open.`}
              {k === 'regular' && blocker.status === 'approved' ? ' To change it, make a correction run. ' : ' '}
              <button type="button" className="font-medium text-brand-700 underline" onClick={() => onOpen(blocker.id)}>Open Run #{blocker.id}</button>
            </InfoNote>
          )}
        </>
      )}
      <FormError text={errs.text} testid="inc-run-form-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={onCancel} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy || !!blocker || !active.length} data-testid="inc-run-create">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Calculator size={15} aria-hidden="true" />} {busy ? 'Working Out…' : 'Create Run'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── one run */

const whoText = (r) => [
  r.created_by && `Made by ${r.created_by}`,
  r.calculated_by && `Worked out by ${r.calculated_by}${r.calculated_at ? ` on ${fmtWhen(r.calculated_at)}` : ''}`,
  r.submitted_by && `Sent by ${r.submitted_by}${r.submitted_at ? ` on ${fmtWhen(r.submitted_at)}` : ''}`,
  r.approved_by && `Approved by ${r.approved_by}${r.approved_at ? ` on ${fmtWhen(r.approved_at)}` : ''}`,
].filter(Boolean).join(' · ')

function RunPage({ id, onBack, onOpen }) {
  const qc = useQueryClient()
  const key = ['incentive-run', id]
  const q = useQuery({ queryKey: key, queryFn: () => api.get(`/api/incentives/runs/${id}`).then((r) => r.data) })
  const run = q.data
  const planQ = usePlan(run?.plan?.id, !!run)
  const ver = planQ.data?.versions?.find((v) => v.version === run?.version)
  const runsQ = useRuns(run?.plan?.id, '', run?.status === 'approved')
  const [dialog, setDialog] = useState(null)        // 'submit' | 'approve' | 'return' | 'cancel' | 'correction' | { line } | { approveLine }
  const [dialogErr, setDialogErr] = useState('')
  const [pageErr, setPageErr] = useState('')
  const [filter, setFilter] = useState('all')
  const cur = run?.plan?.currency || 'INR'

  const refresh = (v, paid = false) => {
    if (v) qc.setQueryData(key, v)
    const keys = [['incentive-runs'], ['inbox'], ['inbox-count']]
    if (paid) keys.push(['incentive-plans'], ['incentive-plan'], ['pay-inputs'], ['pay-inputs-person'], ['payroll'])
    for (const k of keys) qc.invalidateQueries({ queryKey: k })
  }
  const show = (d) => { setDialogErr(''); setDialog(d) }
  const close = () => setDialog(null)
  const calc = useMutation({
    mutationFn: () => api.post(`/api/incentives/runs/${id}/calculate`, null, LONG).then((r) => r.data),
    onSuccess: (v) => { setPageErr(''); refresh(v); toast.success(`Worked out again: ${people(v.count)} paid, ${amountOf(v.total, cur)}`) },
    onError: (e) => setPageErr(errorText(e, 'Could not work out the run')),
  })
  const submit = useMutation({
    mutationFn: (note) => api.post(`/api/incentives/runs/${id}/submit`, note === undefined ? {} : { note }).then((r) => r.data),
    onSuccess: (v) => { setPageErr(''); close(); refresh(v); toast.success('Sent for approval') },
    onError: (e) => {
      const text = errorText(e, 'Could not send the run')
      if (errorCode(e) === 'exceptions_need_note') { close(); setFilter('exceptions'); setPageErr(text); return }
      if (dialog === 'submit') setDialogErr(text)
      else setPageErr(text)
    },
  })
  const approve = useMutation({
    mutationFn: () => api.post(`/api/incentives/runs/${id}/approve`).then((r) => r.data),
    onSuccess: (v) => { close(); refresh(v, true); toast.success(`Approved: ${people(v.count)} paid, ${amountOf(v.total, cur)}`) },
    onError: (e) => setDialogErr(`${errorText(e, 'Could not approve the run')}${errorCode(e) === 'recalculate_first' ? ' Return it so the maker works it out again.' : ''}`),
  })
  const giveBack = useMutation({
    mutationFn: (note) => api.post(`/api/incentives/runs/${id}/return`, { note }).then((r) => r.data),
    onSuccess: (v) => { close(); refresh(v); toast.success('Returned to the maker with your note') },
    onError: (e) => setDialogErr(errorText(e, 'Could not return the run')),
  })
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/incentives/runs/${id}/cancel`).then((r) => r.data),
    onSuccess: (v) => { close(); refresh(v); toast.success('Run cancelled') },
    onError: (e) => setDialogErr(errorText(e, 'Could not cancel the run')),
  })
  const correction = useMutation({
    mutationFn: () => api.post('/api/incentives/runs', { plan_id: run.plan.id, period_start: run.period_start, kind: 'correction' }, LONG).then((r) => r.data),
    onSuccess: (v) => { close(); qc.setQueryData(['incentive-run', v.id], v); refresh(null); toast.success(`Correction run #${v.id} worked out`); onOpen(v.id) },
    onError: (e) => setDialogErr(errorText(e, 'Could not make the correction run')),
  })
  const approveLine = useMutation({
    mutationFn: (line) => api.post(`/api/incentives/lines/${line.id}/approve`).then((r) => r.data),
    onSuccess: (v, line) => { close(); refresh(v, true); toast.success(`Approved ${line.name}'s incentive`) },
    onError: (e) => setDialogErr(errorText(e, 'Could not approve the line')),
  })

  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    return (
      <div className="space-y-3">
        <BackLink onClick={onBack}>All Incentive Runs</BackLink>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the incentive run" />
      </div>
    )
  }
  const editable = ['draft', 'returned'].includes(run.status)
  const lines = run.lines || []
  const over = run.over_budget && run.budget != null ? Number(run.total) - Number(run.budget) : 0
  const held = lines.filter((l) => l.status === 'held_back').length
  const outside = lines.filter((l) => l.status === 'outside_payroll').length
  const openCorrection = (runsQ.data || []).find((r) => r.kind === 'correction' && r.period_start === run.period_start && OPEN_RUN.includes(r.status) && r.id !== run.id)
  const busy = calc.isPending || submit.isPending
  const sendClick = () => { setPageErr(''); if (run.over_budget) show('submit'); else submit.mutate(undefined) }

  return (
    <div className="space-y-5" data-testid="inc-run">
      <BackLink onClick={onBack}>All Incentive Runs</BackLink>
      <div className="card space-y-4 p-5">
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1 basis-64">
            <h2 className="break-words text-lg font-semibold text-slate-900" data-testid="inc-run-title">
              {run.plan.name} · {run.period} <span className="text-sm font-normal text-slate-500">#{run.id}</span>
            </h2>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-600">
              <span className="font-mono text-xs">{run.plan.code}</span>
              <Chip map={RUN_KIND} k={run.kind} />
              <Chip map={RUN_STATUS} k={run.status} testid="inc-run-status" />
              {run.version != null && <span>Version {run.version}</span>}
              <span className="text-slate-400" aria-hidden="true">·</span>
              <span>Paid with {monthText(run.pay_year, run.pay_month)} payroll</span>
              {run.corrects_run_id && (
                <>
                  <span className="text-slate-400" aria-hidden="true">·</span>
                  <button type="button" className="text-brand-700 hover:underline" onClick={() => onOpen(run.corrects_run_id)}>Corrects Run #{run.corrects_run_id}</button>
                </>
              )}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {editable && (
              <>
                <button type="button" className={`btn-secondary ${TAP}`} disabled={busy} onClick={() => { setPageErr(''); calc.mutate() }} data-testid="inc-calc">
                  {calc.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Calculator size={15} aria-hidden="true" />} {calc.isPending ? 'Working Out…' : 'Recalculate'}
                </button>
                <button type="button" className={`btn-primary ${TAP}`} disabled={busy} onClick={sendClick} data-testid="inc-submit">
                  {submit.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {submit.isPending ? 'Sending…' : 'Send for Approval'}
                </button>
                <button type="button" className={`btn-secondary text-red-700 ${TAP}`} disabled={busy} onClick={() => show('cancel')} data-testid="inc-cancel">
                  <Ban size={15} aria-hidden="true" /> Cancel Run
                </button>
              </>
            )}
            {run.status === 'submitted' && run.can_approve && (
              <>
                <button type="button" className={`btn-secondary ${TAP}`} onClick={() => show('return')} data-testid="inc-return">
                  <RotateCcw size={15} aria-hidden="true" /> Return
                </button>
                <button type="button" className={`btn-primary ${TAP}`} onClick={() => show('approve')} data-testid="inc-approve">
                  <Check size={15} aria-hidden="true" /> Approve
                </button>
              </>
            )}
            {run.status === 'approved' && (openCorrection ? (
              <button type="button" className={`btn-secondary ${TAP}`} onClick={() => onOpen(openCorrection.id)} data-testid="inc-correction-open">
                Open Correction Run #{openCorrection.id}
              </button>
            ) : (
              <button type="button" className={`btn-secondary ${TAP}`} onClick={() => show('correction')} data-testid="inc-correction">
                <Plus size={15} aria-hidden="true" /> New Correction Run
              </button>
            ))}
          </div>
        </div>
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="inc-run-totals">
          <Stat label="People Paid" value={run.count} testid="inc-run-count" />
          <Stat label="Total" value={amountOf(run.total, cur)} testid="inc-run-total" />
          <Stat label="Exceptions" value={run.exceptions} tone={run.exceptions ? 'amber' : ''} testid="inc-run-exceptions" />
          <Stat label="Budget" value={run.budget != null ? amountOf(run.budget, cur) : 'No Budget'} />
        </dl>
        {run.over_budget && (
          <InfoNote tone="amber" testid="inc-over-budget">
            Over the plan&apos;s budget by {amountOf(over, cur)}.{editable ? ' Sending it asks for a note for the approver.' : ''}
          </InfoNote>
        )}
        {whoText(run) && <p className="text-xs text-slate-500" data-testid="inc-run-who">{whoText(run)}</p>}
        {run.note && <InfoNote testid="inc-run-note"><span className="font-medium">Note for the approver:</span> {run.note}</InfoNote>}
        {run.status === 'returned' && run.return_note && (
          <InfoNote tone="amber" testid="inc-run-returned"><span className="font-medium">Returned:</span> {run.return_note}</InfoNote>
        )}
        {run.approve_note && <InfoNote testid="inc-approve-note">{run.approve_note}</InfoNote>}
        {run.status === 'submitted' && !run.can_approve && !run.approve_note && <InfoNote>Waiting for another pay HR person to approve it.</InfoNote>}
        {run.status === 'submitted' && run.can_approve && <InfoNote>Check the people and the exceptions below, then approve the run or return it with a note.</InfoNote>}
        {held > 0 && <InfoNote tone="amber" testid="inc-held-back">{held === 1 ? '1 line is' : `${held} lines are`} held back: the approver&apos;s own incentive waits for a third pay HR person.</InfoNote>}
        {outside > 0 && <InfoNote tone="amber" testid="inc-outside">{people(outside)} to pay outside payroll: no open payroll month for them.</InfoNote>}
        <FormError text={pageErr} testid="inc-run-error" />
      </div>

      <Lines run={run} ver={ver} cur={cur} filter={filter} onFilter={setFilter} editable={editable}
        onEdit={(l) => show({ line: l })} onApprove={(l) => show({ approveLine: l })} />

      {dialog === 'submit' && (
        <NoteModal idp="inc-submit" title="Send for Approval" initial={run.note || ''} busy={submit.isPending} error={dialogErr} onClose={close}
          label="Note for the Approver" sendLabel="Send for Approval" sendingLabel="Sending…" onSend={(note) => { setDialogErr(''); submit.mutate(note) }}
          intro={<InfoNote tone="amber">The run is {amountOf(over, cur)} over the plan&apos;s budget of {amountOf(run.budget, cur)}. Say why, for the approver.</InfoNote>} />
      )}
      {dialog === 'return' && (
        <NoteModal idp="inc-return" title="Return to the Maker" busy={giveBack.isPending} error={dialogErr} onClose={close}
          label="What to Change" sendLabel="Return" sendingLabel="Returning…" onSend={(note) => { setDialogErr(''); giveBack.mutate(note) }}
          intro={<p className="text-sm text-slate-700">{run.plan.name}, {run.period} goes back to the maker with your note; nothing is paid.</p>} />
      )}
      {dialog === 'approve' && (
        <ConfirmDialog title="Approve This Run?" confirmLabel={approve.isPending ? 'Approving…' : 'Approve'} busy={approve.isPending}
          testid="inc-approve-dialog" okTestid="inc-approve-yes" onClose={close} onConfirm={() => { setDialogErr(''); approve.mutate() }}>
          <p>Approve {run.plan.name}, {run.period}: {people(run.count)} paid, <strong>{amountOf(run.total, cur)}</strong> in all{run.exceptions ? `, with ${run.exceptions} exception${run.exceptions === 1 ? '' : 's'}` : ''}?</p>
          <p>Each amount goes into the person&apos;s {monthText(run.pay_year, run.pay_month)} payroll, or the next month still open. Your own line, if you have one, waits for another pay HR person.</p>
          {run.over_budget && <p className="text-amber-800">Over the budget by {amountOf(over, cur)}{run.note ? `: “${run.note}”` : ''}.</p>}
          <FormError text={dialogErr} testid="inc-approve-error" />
        </ConfirmDialog>
      )}
      {dialog === 'cancel' && (
        <ConfirmDialog title="Cancel This Run?" danger confirmLabel={cancel.isPending ? 'Cancelling…' : 'Cancel Run'} cancelLabel="Keep It" busy={cancel.isPending}
          testid="inc-cancel-dialog" okTestid="inc-cancel-yes" onClose={close} onConfirm={() => { setDialogErr(''); cancel.mutate() }}>
          <p>Cancel the run for {run.plan.name}, {run.period}? Nothing in it is paid, and a new run can be made for the period.</p>
          <FormError text={dialogErr} testid="inc-cancel-error" />
        </ConfirmDialog>
      )}
      {dialog === 'correction' && (
        <ConfirmDialog title="New Correction Run?" confirmLabel={correction.isPending ? 'Working Out…' : 'Work Out Correction'} busy={correction.isPending}
          testid="inc-correction-dialog" okTestid="inc-correction-yes" onClose={close} onConfirm={() => { setDialogErr(''); correction.mutate() }}>
          <p>Works out {run.plan.name} for {run.period} again with today&apos;s figures, and pays only the difference from what was approved; it can also take money back.</p>
          <p>It needs approval like any run.</p>
          <FormError text={dialogErr} testid="inc-correction-error" />
        </ConfirmDialog>
      )}
      {dialog?.approveLine && (
        <ConfirmDialog title={`Approve ${dialog.approveLine.name}'s Incentive?`} confirmLabel={approveLine.isPending ? 'Approving…' : 'Approve Line'}
          busy={approveLine.isPending} testid="inc-line-approve-dialog" okTestid="inc-line-approve-yes" onClose={close}
          onConfirm={() => { setDialogErr(''); approveLine.mutate(dialog.approveLine) }}>
          <p>{dialog.approveLine.name} approved this run, so their own incentive of <strong>{amountOf(dialog.approveLine.amount, cur)}</strong> was held back for a third pay HR person. Approve it into their payroll?</p>
          <FormError text={dialogErr} testid="inc-line-approve-error" />
        </ConfirmDialog>
      )}
      {dialog?.line && <LineModal line={dialog.line} run={run} cur={cur} onClose={close} onSaved={(v) => { close(); refresh(v) }} />}
    </div>
  )
}

// A note sent with an action (over budget, returning a run): 3 to 500 characters
function NoteModal({ idp, title, intro, label, initial = '', sendLabel, sendingLabel, busy, error, onSend, onClose }) {
  const [note, setNote] = useState(initial)
  const [fe, setFe] = useState('')
  const close = () => { if (!busy && confirmDiscard(note.trim() !== initial.trim())) onClose() }
  const send = (e) => {
    e.preventDefault()
    const m = checkField(note, { required: true, requiredText: 'Write a short note (at least 3 characters)', min: 3, max: 500 })
    setFe(m)
    if (m) { focusFirstError(); return }
    onSend(note.trim())
  }
  return (
    <Modal title={title} onClose={close} testid={`${idp}-dialog`}>
      <form className="space-y-3" onSubmit={send} noValidate>
        {intro}
        <div>
          <label className="label label-req" htmlFor={`${idp}-note`}>{label}</label>
          <textarea id={`${idp}-note`} className="input" rows={4} maxLength={500} value={note} disabled={busy} data-testid={`${idp}-note`}
            onChange={(e) => { setNote(e.target.value); setFe('') }} {...errProps(`${idp}-note`, fe)} />
          <FieldError id={`${idp}-note-error`} text={fe} />
        </div>
        <FormError text={error} testid={`${idp}-error`} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={busy} data-testid={`${idp}-yes`}>
            {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {busy ? sendingLabel : sendLabel}
          </button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────────────────────────────────────── the people of a run */

const FILTERS = [['all', 'All'], ['eligible', 'Eligible'], ['not', 'Not Eligible'], ['exceptions', 'Exceptions']]
const inFilter = (l, f) => (f === 'eligible' ? l.eligible : f === 'not' ? !l.eligible : f === 'exceptions' ? l.eligible && (l.flags || []).length > 0 : true)
const needsNote = (l) => l.eligible && (l.flags || []).length > 0 && !(l.note || '').trim()
const PAGE = 200

function Lines({ run, ver, cur, filter, onFilter, editable, onEdit, onApprove }) {
  const wide = useWide('(min-width: 640px)')
  const [search, setSearch] = useState('')
  const [limit, setLimit] = useState(PAGE)
  const [open, setOpen] = useState({})
  const lines = useMemo(() => run.lines || [], [run.lines])
  const measures = useMemo(() => {
    if (ver?.measures?.length) return ver.measures
    const keys = [...new Set(lines.flatMap((l) => Object.keys(l.measures || {}).filter((k) => k !== '_above')))]
    return keys.map((k) => ({ key: k, name: k, source: 'sheet', unit: '' }))
  }, [ver, lines])
  const needle = search.trim().toLowerCase()
  useEffect(() => setLimit(PAGE), [filter, needle])
  const counts = Object.fromEntries(FILTERS.map(([f]) => [f, lines.filter((l) => inFilter(l, f)).length]))
  const shown = lines.filter((l) => inFilter(l, filter) && (!needle || `${l.name || ''} ${l.code || ''}`.toLowerCase().includes(needle)))
  const flagsUsed = Object.keys(FLAGS).filter((f) => lines.some((l) => (l.flags || []).includes(f)))
  const missing = lines.filter(needsNote).length
  const approved = run.status === 'approved'
  const showActions = editable || (approved && lines.some((l) => l.status === 'held_back'))
  const cols = 5 + measures.length + (approved ? 1 : 0) + (showActions ? 1 : 0)
  const toggle = (lid) => setOpen((o) => ({ ...o, [lid]: !o[lid] }))
  const rowProps = (l) => ({ l, measures, cur, ver, correction: run.kind === 'correction', editable, approved, open: !!open[l.id], onToggle: () => toggle(l.id), onEdit, onApprove })
  return (
    <div className="card" data-testid="inc-lines">
      <div className="space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h3 className="font-semibold text-slate-900">People ({lines.length})</h3>
          <span className="flex-1" />
          <div className="relative w-full sm:w-64">
            <Search size={15} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-500" aria-hidden="true" />
            <input type="search" className="input ps-9" placeholder="Search name or code" aria-label="Search the people in this run" value={search}
              onChange={(e) => setSearch(e.target.value)} data-testid="inc-lines-search" />
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Show">
          {FILTERS.map(([f, label]) => (
            <button key={f} type="button" aria-pressed={filter === f} onClick={() => onFilter(f)} data-testid={`inc-filter-${f}`}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 min-h-11 sm:min-h-8 text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 ${filter === f ? 'border-brand-500 bg-brand-50 text-brand-700' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}>
              {label} <span className="text-xs tabular-nums">{counts[f]}</span>
            </button>
          ))}
        </div>
        {editable && missing > 0 && (
          <InfoNote tone="amber" testid="inc-needs-notes">
            {missing === 1 ? '1 exception needs' : `${missing} exceptions need`} a note before the run can be sent: open Note / Amount on each.
          </InfoNote>
        )}
        {flagsUsed.length > 0 && (
          <ul className="space-y-1 text-xs text-slate-600" data-testid="inc-flags-legend">
            {flagsUsed.map((f) => <li key={f} className="flex flex-wrap items-center gap-1.5"><FlagChip flag={f} /> {FLAGS[f][1]}</li>)}
          </ul>
        )}
      </div>
      {!lines.length ? (
        <EmptyState compact title="No One in This Run" testid="inc-lines-empty"
          text={run.kind === 'correction' ? 'Nothing to correct: everyone was worked out as approved.' : "No one in the plan's company was employed in this period."} />
      ) : !shown.length ? (
        <EmptyState compact icon={Search} title="No One Matches" text="Pick another filter or change the search." testid="inc-lines-none" />
      ) : wide ? (
        <div className="overflow-x-auto border-t border-slate-100">
          <table className="w-full text-sm" style={{ minWidth: `${780 + measures.length * 110 + (approved ? 130 : 0) + (showActions ? 150 : 0)}px` }} data-testid="inc-lines-table">
            <thead className="table-head"><tr>
              <th className={th}>Person</th>
              <th className={th}>In the Plan</th>
              {measures.map((m) => <th key={m.key} className={`${th} text-end`}>{m.name}{m.unit && m.unit !== 'money' ? <span className="block font-normal">{m.unit}</span> : null}</th>)}
              <th className={`${th} text-end`}>Amount</th>
              <th className={th}>Flags</th>
              <th className={th}>Note</th>
              {approved && <th className={th}>Status</th>}
              {showActions && <th className={th}><span className="sr-only">Actions</span></th>}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {shown.slice(0, limit).map((l) => <LineRow key={l.id} {...rowProps(l)} cols={cols} showActions={showActions} />)}
            </tbody>
          </table>
        </div>
      ) : (
        <ul className="divide-y divide-slate-100 border-t border-slate-100" data-testid="inc-lines-cards">
          {shown.slice(0, limit).map((l) => <LineCard key={l.id} {...rowProps(l)} />)}
        </ul>
      )}
      {shown.length > limit && (
        <p className="border-t border-slate-100 p-3 text-center text-sm text-slate-600">
          Showing {limit} of {shown.length}.{' '}
          <button type="button" className={`font-medium text-brand-700 hover:underline ${TAP}`} onClick={() => setLimit((n) => n + PAGE)}>Show More</button>
        </p>
      )}
    </div>
  )
}

function Eligibility({ l }) {
  return l.eligible
    ? <span className="font-medium text-emerald-700">Eligible</span>
    : <span className="text-slate-600">{l.why_not || 'Not in the plan'}</span>
}

function Amount({ l, cur, correction }) {
  if (!l.eligible) return <span className="text-slate-500">—</span>
  const capped = (l.flags || []).includes('above_cap')
  const struck = !correction && (capped || l.changed) && Number(l.raw_amount) !== Number(l.amount)
  const belowMin = !correction && !capped && !l.changed && Number(l.amount) === 0 && Number(l.raw_amount) > 0
  return (
    <>
      <span className="font-semibold text-slate-900" data-testid="inc-line-amount">{amountOf(l.amount, cur)}</span>
      {struck && <span className="block text-xs text-slate-500"><span className="sr-only">Worked out: </span><s>{amountOf(l.raw_amount, cur)}</s></span>}
      {belowMin && <span className="block text-xs text-slate-500">Below the minimum payout</span>}
      {correction && l.base?.before != null && (
        <span className="block text-xs text-slate-500">{amountOf(l.base.worked_out, cur)} − {amountOf(l.base.before, cur)} paid</span>
      )}
    </>
  )
}

function NoteCell({ l }) {
  if (l.note) return <span className="[overflow-wrap:anywhere]">{l.note}</span>
  if (needsNote(l)) return <span className="font-medium text-amber-800">Needs a note</span>
  return <span className="text-slate-500">—</span>
}

function LineStatus({ l, dash = false }) {
  if (l.status === 'ready') return dash ? <span className="text-slate-500">—</span> : null
  return (
    <span className="flex flex-col items-start gap-0.5">
      <Chip map={LINE_STATUS} k={l.status} testid="inc-line-status" />
      {l.paid_in && <span className="text-xs text-slate-500">Paid in {monthText(l.paid_in.year, l.paid_in.month)}</span>}
    </span>
  )
}

function LineActions({ l, editable, approved, onEdit, onApprove, block = false }) {
  const wide = block ? 'w-full justify-center' : ''
  if (editable) {
    if (l.own) return <span className="text-xs text-slate-500">Another pay HR person changes your own line</span>
    return (
      <button type="button" className={`btn-secondary text-xs ${TAP} ${wide}`} onClick={() => onEdit(l)} data-testid={`inc-line-edit-${l.employee_id}`}
        aria-label={`Note / Amount for ${l.name}`}><Pencil size={13} aria-hidden="true" /> Note / Amount</button>
    )
  }
  if (approved && l.status === 'held_back') {
    if (l.own) return <span className="text-xs text-slate-500">Another pay HR person approves your own line</span>
    return (
      <button type="button" className={`btn-secondary text-xs ${TAP} ${wide}`} onClick={() => onApprove(l)} data-testid={`inc-line-approve-${l.employee_id}`}
        aria-label={`Approve Line for ${l.name}`}><Check size={13} aria-hidden="true" /> Approve Line</button>
    )
  }
  return null
}

function HowToggle({ l, open, onToggle }) {
  return (
    <button type="button" className={`mt-1 inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline ${TAP}`}
      aria-expanded={open} aria-controls={`inc-how-${l.id}`} onClick={onToggle} data-testid={`inc-line-how-${l.employee_id}`}>
      <ChevronDown size={13} className={`transition-transform motion-reduce:transition-none ${open ? 'rotate-180' : ''}`} aria-hidden="true" /> How It Was Worked Out
    </button>
  )
}

function LineRow({ l, measures, cur, ver, correction, editable, approved, open, onToggle, onEdit, onApprove, cols, showActions }) {
  return (
    <>
      <tr data-testid={`inc-line-${l.employee_id}`} className={l.eligible ? '' : 'is-off'}>
        <td className={td}>
          <span className="block max-w-[14rem] truncate font-medium text-slate-900" title={l.name}><bdi>{l.name || `#${l.employee_id}`}</bdi></span>
          {l.code && <span className="block text-xs text-slate-500">{l.code}</span>}
          {l.eligible && <HowToggle l={l} open={open} onToggle={onToggle} />}
        </td>
        <td className={`${td} max-w-[14rem] text-xs [overflow-wrap:anywhere]`}><Eligibility l={l} /></td>
        {measures.map((m) => (
          <td key={m.key} className={num}>
            {fmtValue(l.measures?.[m.key], m.unit, cur)}
            {m.source === 'production' && l.measures?._above != null && <span className="block text-xs text-slate-500">{fmtValue(l.measures._above, '', cur)} pieces above target</span>}
          </td>
        ))}
        <td className={num}><Amount l={l} cur={cur} correction={correction} /></td>
        <td className={td}><span className="flex flex-wrap gap-1">{(l.flags || []).map((f) => <FlagChip key={f} flag={f} />)}</span></td>
        <td className={`${td} max-w-[16rem] text-xs text-slate-700`}><NoteCell l={l} /></td>
        {approved && <td className={td}><LineStatus l={l} dash /></td>}
        {showActions && <td className={`${td} text-end`}><LineActions l={l} editable={editable} approved={approved} onEdit={onEdit} onApprove={onApprove} /></td>}
      </tr>
      {open && l.eligible && (
        <tr>
          <td colSpan={cols} className="bg-slate-50 px-3 pb-3 pt-2"><HowWorkedOut l={l} ver={ver} cur={cur} measures={measures} correction={correction} /></td>
        </tr>
      )}
    </>
  )
}

function LineCard({ l, measures, cur, ver, correction, editable, approved, open, onToggle, onEdit, onApprove }) {
  return (
    <li className={`space-y-2 p-4 ${l.eligible ? '' : 'is-off'}`} data-testid={`inc-line-${l.employee_id}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium text-slate-900 [overflow-wrap:anywhere]"><bdi>{l.name || `#${l.employee_id}`}</bdi></p>
          {l.code && <p className="text-xs text-slate-500">{l.code}</p>}
        </div>
        <div className="shrink-0 text-end tabular-nums"><Amount l={l} cur={cur} correction={correction} /></div>
      </div>
      <p className="text-xs"><Eligibility l={l} /></p>
      {measures.length > 0 && (
        <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
          {measures.map((m) => (
            <div key={m.key} className="min-w-0">
              <dt className="text-slate-500 [overflow-wrap:anywhere]">{m.name}</dt>
              <dd className="font-medium tabular-nums text-slate-800">{fmtValue(l.measures?.[m.key], m.unit, cur)}</dd>
            </div>
          ))}
        </dl>
      )}
      {(l.flags || []).length > 0 && <div className="flex flex-wrap gap-1">{l.flags.map((f) => <FlagChip key={f} flag={f} />)}</div>}
      {(l.note || needsNote(l)) && <p className="text-xs text-slate-700"><span className="text-slate-500">Note: </span><NoteCell l={l} /></p>}
      {approved && <LineStatus l={l} />}
      {l.eligible && <HowToggle l={l} open={open} onToggle={onToggle} />}
      {open && l.eligible && <div className="rounded-[10px] bg-slate-50 p-3"><HowWorkedOut l={l} ver={ver} cur={cur} measures={measures} correction={correction} /></div>}
      <LineActions l={l} editable={editable} approved={approved} onEdit={onEdit} onApprove={onApprove} block />
    </li>
  )
}

// base.parts in words, with the formula's numbers when the version is known
function HowWorkedOut({ l, ver, cur, measures, correction }) {
  const b = l.base || {}
  const byKey = Object.fromEntries(measures.map((m) => [m.key, m]))
  const nm = (k) => byKey[k]?.name || k
  const val = (k, v) => (v == null ? 'no figure (counts as 0)' : fmtValue(v, byKey[k]?.unit, cur))
  const formula = ver?.version === b.version ? ver?.formula : null
  const fparts = formula?.parts || []
  let at = 0
  const items = (b.parts || []).map((p) => {
    if (p.kind === 'multiplier') return `Rating factor by ${nm(p.measure)}: ${p.value == null ? 'no rating (× 0)' : `rating ${p.value} → × ${p.factor}`}`
    const f = fparts[at++] || {}
    const pay = amountOf(p.amount, cur)
    if (p.kind === 'percent') return `${nm(p.measure)} ${val(p.measure, p.value)}${f.percent != null ? ` × ${f.percent}%` : ''} = ${pay}`
    if (p.kind === 'per_unit') {
      const above = f.threshold != null && Number(f.threshold) > 0 ? `, above ${fmtValue(f.threshold, '', cur)}` : ''
      return `${nm(p.measure)} ${val(p.measure, p.value)}${above}${f.rate != null ? ` × ${amountOf(f.rate, cur)} a unit` : ''} = ${pay}`
    }
    if (p.kind === 'slabs') return `${nm(p.measure)} ${val(p.measure, p.value)}${f.target != null ? ` against a target of ${fmtValue(f.target, '', cur)}` : ''}: ${p.achieved ?? 0}% achieved → pays ${p.pay_percent ?? 0}% of ${amountOf(p.base, cur)} = ${pay}`
    if (p.kind === 'rating') return `${nm(p.measure)}: ${p.value == null ? 'no rating' : `rating ${p.value}`} → pays ${p.pay_percent ?? 0}% of ${amountOf(p.base, cur)} = ${pay}`
    return `Production incentive (${nm(p.measure)}) = ${pay}`
  })
  const factor = Number(b.factor)
  const days = b.period_days == null ? null
    : b.days === b.period_days ? `Employed the whole period (${b.days} days).`
      : factor === 1 ? `Employed ${b.days} of ${b.period_days} days; the plan pays joiners and leavers the full amount.`
        : factor === 0 ? `Employed ${b.days} of ${b.period_days} days; the plan pays joiners and leavers nothing.`
          : `Employed ${b.days} of ${b.period_days} days → × ${factor.toLocaleString('en', { maximumFractionDigits: 4 })}.`
  const capped = (l.flags || []).includes('above_cap')
  return (
    <div id={`inc-how-${l.id}`} className="space-y-1.5 text-xs text-slate-700" data-testid={`inc-how-${l.employee_id}`}>
      <p className="font-semibold text-slate-900">How It Was Worked Out{b.version ? ` (Version ${b.version})` : ''}</p>
      {items.length > 0 && <ul className="list-disc space-y-0.5 ps-5">{items.map((t, i) => <li key={i}>{t}</li>)}</ul>}
      {days && <p>{days}</p>}
      <p>Worked out: <strong>{amountOf(l.raw_amount, cur)}</strong>
        {capped && `; above the cap, so ${formula?.cap != null ? amountOf(formula.cap, cur) : 'the cap'} is paid`}
        {!correction && !capped && !l.changed && Number(l.amount) === 0 && Number(l.raw_amount) > 0 && '; below the minimum payout, so nothing is paid'}.</p>
      {correction && b.before != null && <p>Correction: {amountOf(b.worked_out, cur)} worked out − {amountOf(b.before, cur)} already approved.</p>}
      {l.changed && <p>Changed by hand to {amountOf(l.amount, cur)}{l.note ? `: ${l.note}` : '.'}</p>}
      <p className="font-medium text-slate-900">Pays {amountOf(l.amount, cur)}.</p>
    </div>
  )
}

function LineModal({ line, run, cur, onClose, onSaved }) {
  const correction = run.kind === 'correction'
  const [amount, setAmount] = useState(line.amount ?? '0')
  const [note, setNote] = useState(line.note || '')
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const changedAmount = line.eligible && String(amount).trim() !== '' && Number(amount) !== Number(line.amount)
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/incentives/lines/${line.id}`, body).then((r) => r.data),
    onSuccess: (v) => { toast.success(`Saved ${line.name}'s line`); onSaved(v) },
    onError: (e) => { const s = splitErrors(e, ['note', 'amount'], 'Could not save the line'); setErrs({ fields: s.fields, text: s.text }); focusFirstError() },
  })
  const busy = save.isPending
  const dirty = note !== (line.note || '') || changedAmount
  const close = () => { if (!busy && confirmDiscard(dirty)) onClose() }
  const clear = (k) => setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' }))
  const submit = (e) => {
    e.preventDefault()
    const f = {}
    if (line.eligible) {
      const m = checkField(amount, { required: true, requiredText: 'The amount (0 for nothing)', label: 'Amount', minNum: correction ? -100000000 : 0, maxNum: 100000000 })
      if (m) f.amount = m
    }
    const n = checkField(note, { max: 300 })
    if (n) f.note = n
    else if (changedAmount && note.trim().length < 3) f.note = 'Say why the amount is changed (at least 3 characters)'
    setErrs({ fields: f, text: '' })
    if (Object.keys(f).length) { focusFirstError(); return }
    save.mutate({ note: note.trim(), ...(changedAmount ? { amount: Number(amount) } : {}) })
  }
  const fe = errs.fields
  const capped = (line.flags || []).includes('above_cap')
  const worked = correction && line.base?.before != null
    ? `The difference worked out: ${amountOf(Number(line.base.worked_out) - Number(line.base.before), cur)}.`
    : `Worked out: ${amountOf(line.raw_amount, cur)}${capped ? ' (above the cap)' : ''}.`
  return (
    <Modal title={`Note / Amount: ${line.name}`} subtitle={line.code || undefined} onClose={close} testid="inc-line-modal">
      <form className="space-y-3" onSubmit={submit} noValidate>
        {line.eligible ? (
          <div>
            <label className="label label-req" htmlFor="il-amount">Amount ({currencySymbol(cur)})</label>
            <input id="il-amount" type="number" inputMode="decimal" step="any" min={correction ? undefined : 0} className="input" value={amount} disabled={busy}
              onChange={(e) => { setAmount(e.target.value); clear('amount') }} data-testid="inc-line-amount-input"
              aria-invalid={fe.amount ? true : undefined} aria-describedby={fe.amount ? 'il-amount-error il-amount-help' : 'il-amount-help'} />
            <p id="il-amount-help" className="mt-1 text-xs text-slate-500">{worked} A different amount needs its reason in the note.</p>
            <FieldError id="il-amount-error" text={fe.amount} />
          </div>
        ) : (
          <InfoNote>{line.name} is not in the plan{line.why_not ? ` (${line.why_not})` : ''}: only a note can be added.</InfoNote>
        )}
        <div>
          <label className={changedAmount ? 'label label-req' : 'label'} htmlFor="il-note">Note</label>
          <textarea id="il-note" className="input" rows={3} maxLength={300} value={note} disabled={busy} data-testid="inc-line-note"
            onChange={(e) => { setNote(e.target.value); clear('note') }}
            aria-invalid={fe.note ? true : undefined} aria-describedby={fe.note ? 'il-note-error il-note-help' : 'il-note-help'} />
          <p id="il-note-help" className="mt-1 text-xs text-slate-500">
            {line.eligible && (line.flags || []).length ? 'This line is an exception: it needs a note before the run is sent. ' : ''}The approver sees it.
          </p>
          <FieldError id="il-note-error" text={fe.note} />
        </div>
        <FormError text={errs.text} testid="inc-line-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={busy} data-testid="inc-line-save">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────────────────────────────────────── the plans */

function PlanList({ start, onOpen, onDone }) {
  const [adding, setAdding] = useState(!!start)
  const plans = usePlans()
  const stop = () => { setAdding(false); if (start) onDone() }
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 text-sm text-slate-600">Who is in each plan, its measures and its formula, by version: a change starts from a period, so past runs keep the version they used.</p>
        {!adding && (
          <button type="button" className={`btn-primary ${TAP}`} onClick={() => setAdding(true)} data-testid="inc-plan-new">
            <Plus size={15} aria-hidden="true" /> New Plan
          </button>
        )}
      </div>
      {adding && <NewPlanForm onCancel={stop} onCreated={(p) => { setAdding(false); onOpen(p.id) }} />}
      <div className="card overflow-x-auto">
        {plans.isLoading ? <LoadingSpinner /> : plans.isError ? (
          <div className="p-4"><LoadError compact error={plans.error} onRetry={plans.refetch} retrying={plans.isFetching} fallback="Could not load the incentive plans" /></div>
        ) : !plans.data?.length ? (
          <EmptyState icon={Target} title="No Incentive Plans Yet" testid="inc-plans-empty"
            text="A plan says who is in it, its measures (a sheet, production or review ratings) and the formula."
            action={!adding && <button type="button" className="btn-primary" onClick={() => setAdding(true)}><Plus size={15} aria-hidden="true" /> New Plan</button>} />
        ) : (
          <table className="w-full min-w-[960px] text-sm" data-testid="inc-plans">
            <thead className="table-head"><tr>
              {['Plan', 'Company', 'How Often', 'Kind', 'Status', 'Version in Use'].map((h) => <th key={h} className={th}>{h}</th>)}
              <th className={`${th} text-end`}>Runs</th>
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {plans.data.map((p) => {
                const v = versionInEffect(p)
                const sheet = (p.versions || []).some((x) => (x.measures || []).some((m) => m.source === 'sheet'))
                return (
                  <tr key={p.id} className={`cursor-pointer hover:bg-slate-50 ${p.is_active ? '' : 'is-off'}`} onClick={() => onOpen(p.id)} data-testid={`inc-plan-${p.id}`}>
                    <td className={td}>
                      <button type="button" className="block max-w-[16rem] truncate text-start font-medium text-brand-700 hover:underline" title={p.name}
                        onClick={(e) => { e.stopPropagation(); onOpen(p.id) }}>{p.name}</button>
                      <span className="block font-mono text-xs text-slate-500">{p.code}</span>
                    </td>
                    <td className={`${td} max-w-[12rem] [overflow-wrap:anywhere]`}>{companyText(p)}</td>
                    <td className={td}>{CADENCE[p.cadence] || p.cadence}</td>
                    <td className={td}><Chip map={PLAN_KIND} k={p.kind} /></td>
                    <td className={td}><Chip map={ACTIVE} k={p.is_active ? 'on' : 'off'} /></td>
                    <td className={`${td} whitespace-nowrap text-xs text-slate-600`}>{v ? `Version ${v.version} · from ${periodText(v.effective_from, p.cadence)}` : '—'}</td>
                    <td className={num}>{p.runs}</td>
                    <td className={`${td} text-end`}>
                      {sheet && (
                        <button type="button" className="btn-secondary text-xs" onClick={(e) => { e.stopPropagation(); onOpen(p.id, 'measures') }}
                          data-testid={`inc-plan-measures-${p.id}`} aria-label={`Measures of ${p.name}`}>
                          <FileSpreadsheet size={13} aria-hidden="true" /> Measures
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

const KINDS = [
  ['standard', 'Standard', 'Worked out by a formula on sheet figures, production or review ratings.'],
  ['production', 'Production', "The shop floor's above-target incentive from Production, approved before it is paid."],
]
const codeOf = (s) => String(s || '').toUpperCase().replace(/[^A-Z0-9]+/g, '-').replace(/^-+/, '').slice(0, 30).replace(/-+$/, '')

function NewPlanForm({ onCancel, onCreated }) {
  const qc = useQueryClient()
  const opts = useOptions()
  const entities = opts.data?.entities || []
  const [form, setForm] = useState({ name: '', code: '', codeTouched: false, entity_id: '', cadence: 'monthly', ysm: '4', ysmTouched: false, kind: 'standard' })
  const ed = useEditorState(() => emptyVersion('standard', currentStart('monthly', 4)))
  const [vTouched, setVTouched] = useState(false)
  const [text, setText] = useState('')
  const currency = entities.find((x) => String(x.id) === form.entity_id)?.currency || 'INR'
  const periods = useMemo(() => {
    const cur = currentStart(form.cadence, form.ysm)
    return periodOptions(form.cadence, form.ysm, shiftIso(cur, -24), shiftIso(cur, 12))
  }, [form.cadence, form.ysm])
  const { setV } = ed
  useEffect(() => {
    setV((x) => (periods.some((p) => p.value === x.effective_from) ? x : { ...x, effective_from: currentStart(form.cadence, form.ysm) }))
  }, [periods, form.cadence, form.ysm, setV])
  const set = (patch, paths) => {
    setForm((f) => ({ ...f, ...patch }))
    ed.setDirty(true)
    if (paths) ed.setErrs((e) => clearErrs(e, [].concat(paths)))
  }
  const edit = (fn, paths) => { setVTouched(true); ed.edit(fn, paths) }
  const pickKind = (kind) => {
    set({ kind }, 'kind')
    if (!vTouched) setV((x) => emptyVersion(kind, x.effective_from))
  }
  const pickEntity = (id) => {
    const c = entities.find((x) => String(x.id) === id)?.currency || 'INR'
    set({ entity_id: id, ...(form.ysmTouched ? {} : { ysm: c === 'INR' ? '4' : '1' }) }, 'entity_id')
  }
  const save = useMutation({
    mutationFn: (body) => api.post('/api/incentives/plans', body).then((r) => r.data),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ['incentive-plans'] })
      qc.setQueryData(['incentive-plan', p.id], p)
      toast.success(`Saved ${p.name}`)
      onCreated(p)
    },
    onError: (e) => {
      const s = splitErrors(e, (k) => PLAN_FIELD.test(k) || EDITOR_FIELD.test(k), 'Could not save the plan')
      ed.setErrs({ ...s.fields })
      setText(s.text)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const code = form.code.trim().toUpperCase().replace(/ /g, '-')
    const f = { ...checkForm(form, { name: { required: true, label: 'Name', max: 120, plain: true } }), ...checkVersion(ed.v) }
    if (!/^[A-Z0-9][A-Z0-9_-]{0,29}$/.test(code)) f.code = 'A short code: letters, digits, - or _ (e.g. SALES-Q)'
    ed.setErrs(f)
    setText('')
    if (Object.keys(f).length) { focusFirstError(); return }
    save.mutate({ name: form.name.trim(), code, entity_id: form.entity_id ? Number(form.entity_id) : null, cadence: form.cadence,
      year_start_month: Number(form.ysm), kind: form.kind, ...versionToApi(ed.v) })
  }
  const fe = ed.errs
  const busy = save.isPending
  return (
    <form className="card space-y-5 p-5" onSubmit={submit} noValidate data-testid="inc-plan-form" aria-label="New incentive plan">
      <div>
        <h3 className="font-semibold text-slate-900">New Incentive Plan</h3>
        <p className="text-xs text-slate-500">Version 1 starts with the period you pick; later changes become new versions.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field id="ip-name" label="Name" required error={fe.name} className="lg:col-span-2">
          <input id="ip-name" className="input" maxLength={120} placeholder="e.g. Sales Incentive" value={form.name} disabled={busy} {...errProps('ip-name', fe.name)}
            onChange={(e) => { const name = e.target.value; set({ name, ...(form.codeTouched ? {} : { code: codeOf(name) }) }, ['name', 'code']) }} />
        </Field>
        <Field id="ip-code" label="Code" required error={fe.code}>
          <input id="ip-code" className="input font-mono" dir="ltr" maxLength={30} placeholder="SALES-Q" value={form.code} disabled={busy} autoCapitalize="characters"
            spellCheck={false} {...errProps('ip-code', fe.code)} onChange={(e) => set({ code: e.target.value.toUpperCase(), codeTouched: true }, 'code')} />
        </Field>
        <Field id="ip-entity" label="Company" error={fe.entity_id}>
          <select id="ip-entity" className="input" value={form.entity_id} disabled={busy} {...errProps('ip-entity', fe.entity_id)} onChange={(e) => pickEntity(e.target.value)}>
            <option value="">Companies paying in INR</option>
            {entities.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.currency})</option>)}
          </select>
        </Field>
        <Field id="ip-cadence" label="How Often" error={fe.cadence}>
          <select id="ip-cadence" className="input" value={form.cadence} disabled={busy} {...errProps('ip-cadence', fe.cadence)}
            onChange={(e) => set({ cadence: e.target.value }, ['cadence', 'effective_from'])}>
            {Object.entries(CADENCE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        {form.cadence !== 'monthly' && (
          <Field id="ip-ysm" label="Plan Year Starts In" error={fe.year_start_month}>
            <select id="ip-ysm" className="input" value={form.ysm} disabled={busy} {...errProps('ip-ysm', fe.year_start_month)}
              onChange={(e) => set({ ysm: e.target.value, ysmTouched: true }, ['year_start_month', 'effective_from'])}>
              {MONTH_NAMES.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
          </Field>
        )}
      </div>
      <fieldset disabled={busy}>
        <legend className="label label-req">Kind</legend>
        <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Kind">
          {KINDS.map(([k, l, help]) => (
            <label key={k} htmlFor={`ip-kind-${k}`} className={`flex cursor-pointer items-start gap-2 rounded-lg border p-3 text-sm ${form.kind === k ? 'border-brand-500 bg-brand-50/40' : 'border-slate-200'}`}>
              <input id={`ip-kind-${k}`} type="radio" name="ip-kind" value={k} className="mt-1" checked={form.kind === k} onChange={() => pickKind(k)} />
              <span><span className="font-medium text-slate-900">{l}</span><span className="block text-xs text-slate-500">{help}</span></span>
            </label>
          ))}
        </div>
      </fieldset>
      <VersionEditor value={ed.v} onChange={edit} errors={fe} options={opts.data} optionsQuery={opts} currency={currency} cadence={form.cadence}
        periods={periods} kind={form.kind} idp="ip-v" disabled={busy} startHelp="The first period the plan is worked out for." />
      <FormError text={text} testid="inc-plan-form-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={() => confirmDiscard(ed.dirty) && onCancel()} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="inc-plan-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save Plan'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── one plan */

function PlanPage({ id, view, onBack, onView }) {
  const qc = useQueryClient()
  const q = usePlan(id)
  const opts = useOptions()
  const [form, setForm] = useState(null)              // null | 'add' | a version id
  const [renaming, setRenaming] = useState(false)
  const saved = (p) => { qc.setQueryData(['incentive-plan', id], p); qc.invalidateQueries({ queryKey: ['incentive-plans'] }) }
  const toggle = useMutation({
    mutationFn: (on) => api.put(`/api/incentives/plans/${id}`, { is_active: on }).then((r) => r.data),
    onSuccess: (p) => { saved(p); toast.success(p.is_active ? `${p.name} is switched on` : `${p.name} is switched off: no new runs`) },
    onError: (e) => toast.error(errorText(e, 'Could not change the plan')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    return (
      <div className="space-y-3">
        <BackLink onClick={onBack}>All Plans</BackLink>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the incentive plan" />
      </div>
    )
  }
  const p = q.data
  const inUse = versionInEffect(p)
  const versions = [...(p.versions || [])].reverse().filter((v) => v.id !== form)
  return (
    <div className="space-y-5" data-testid="inc-plan">
      <BackLink onClick={onBack}>All Plans</BackLink>
      <div className="card space-y-3 p-5">
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1 basis-64">
            <h2 className="break-words text-lg font-semibold text-slate-900" data-testid="inc-plan-name">{p.name}</h2>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-600">
              <span className="font-mono text-xs">{p.code}</span>
              <Chip map={PLAN_KIND} k={p.kind} />
              <Chip map={ACTIVE} k={p.is_active ? 'on' : 'off'} testid="inc-plan-status" />
              <span className="[overflow-wrap:anywhere]">{companyText(p)}</span>
              <span className="text-slate-400" aria-hidden="true">·</span>
              <span>{cadenceText(p)}</span>
              <span className="text-slate-400" aria-hidden="true">·</span>
              <span>{p.runs} run{p.runs === 1 ? '' : 's'}</span>
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className={`btn-secondary ${TAP}`} onClick={() => setRenaming(true)} data-testid="inc-plan-rename">
              <Pencil size={15} aria-hidden="true" /> Edit Name
            </button>
            <button type="button" className={`btn-secondary ${TAP}`} disabled={toggle.isPending} onClick={() => toggle.mutate(!p.is_active)} data-testid="inc-plan-toggle">
              {toggle.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Power size={15} aria-hidden="true" />} {p.is_active ? 'Switch Off' : 'Switch On'}
            </button>
          </div>
        </div>
        {!p.is_active && <InfoNote>Switched off: no new runs can be made. Runs made before stay as they are.</InfoNote>}
      </div>
      <Tabs label="Plan" value={view} onChange={onView} tabs={[
        { id: 'versions', label: 'Versions', testid: 'inc-plan-tab-versions' },
        { id: 'measures', label: 'Measures', testid: 'inc-plan-tab-measures' },
      ]} />
      {view === 'measures' ? <MeasuresPanel plan={p} /> : (
        <div className="space-y-4">
          {form === null ? (
            <div className="flex flex-wrap items-center gap-3">
              <p className="min-w-0 flex-1 text-sm text-slate-600">A version is used from its period on. One used by an approved run is locked: add a new version to change the plan from a later period.</p>
              <button type="button" className={`btn-primary ${TAP}`} onClick={() => setForm('add')} data-testid="inc-version-add">
                <Plus size={15} aria-hidden="true" /> Add Version
              </button>
            </div>
          ) : (
            <VersionForm key={form} plan={p} versionId={form === 'add' ? null : form} options={opts} onCancel={() => setForm(null)}
              onSaved={(np) => { saved(np); setForm(null) }} />
          )}
          {versions.map((v) => <VersionCard key={v.id} plan={p} v={v} inUse={inUse?.id === v.id} options={opts.data} onEdit={form === null ? () => setForm(v.id) : null} />)}
        </div>
      )}
      {renaming && <RenameModal plan={p} onClose={() => setRenaming(false)} onSaved={(np) => { saved(np); setRenaming(false) }} />}
    </div>
  )
}

function VersionCard({ plan, v, inUse, options, onEdit }) {
  const s = useMemo(() => versionFromApi(v), [v])
  return (
    <div className="card space-y-3 p-4" data-testid={`inc-version-${v.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 flex-1 basis-64">
          <p className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-900">Version {v.version}</span>
            {inUse && <span className={`chip ${TONE.green}`}>In Use</span>}
            {v.locked && (
              <span className={`chip ${TONE.slate}`} title="Used by an approved run: add a new version to change it" data-testid={`inc-version-locked-${v.id}`}>
                <Lock size={11} aria-hidden="true" /> Locked
              </span>
            )}
          </p>
          <p className="text-xs text-slate-500">From {periodText(v.effective_from, plan.cadence)} ({dateText(v.effective_from)}){v.locked ? ': used by an approved run' : ''}</p>
        </div>
        {!v.locked && onEdit && (
          <button type="button" className={`btn-secondary text-xs ${TAP}`} onClick={onEdit} data-testid={`inc-version-edit-${v.id}`} aria-label={`Edit Version ${v.version}`}>
            <Pencil size={13} aria-hidden="true" /> Edit
          </button>
        )}
      </div>
      <dl className="grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-[8rem_1fr]">
        <dt className="text-xs font-medium text-slate-500 sm:pt-0.5">Formula</dt>
        <dd className="text-slate-800 [overflow-wrap:anywhere]">{formulaSummary(s, plan.currency, plan.cadence)}</dd>
        <dt className="text-xs font-medium text-slate-500 sm:pt-0.5">Who Is In</dt>
        <dd className="text-slate-800 [overflow-wrap:anywhere]">{eligibilityText(v.eligibility, options)}</dd>
        <dt className="text-xs font-medium text-slate-500 sm:pt-0.5">Measures</dt>
        <dd className="text-slate-800 [overflow-wrap:anywhere]">{measuresText(v.measures) || '—'}</dd>
      </dl>
    </div>
  )
}

function VersionForm({ plan, versionId, options, onCancel, onSaved }) {
  const editing = versionId != null
  const list = plan.versions || []
  const idx = editing ? list.findIndex((x) => x.id === versionId) : list.length - 1
  const base = list[idx]
  const cur = currentStart(plan.cadence, plan.year_start_month)
  const periods = useMemo(() => {
    const ysm = plan.year_start_month
    if (editing && base) {
      const prev = list[idx - 1]
      const next = list[idx + 1]
      const from = prev ? shiftIso(prev.effective_from, 1) : shiftIso(minIso(base.effective_from, cur), -24)
      const to = next ? shiftIso(next.effective_from, -1) : shiftIso(maxIso(base.effective_from, cur), 24)
      return periodOptions(plan.cadence, ysm, from, to)
    }
    const from = base ? shiftIso(base.effective_from, 1) : shiftIso(cur, -24)
    return periodOptions(plan.cadence, ysm, from, shiftIso(maxIso(base?.effective_from || cur, cur), 24))
  }, [plan, list, idx, base, editing, cur])
  const ed = useEditorState(() => ({
    ...(base ? versionFromApi(base) : emptyVersion(plan.kind)),
    effective_from: editing ? base.effective_from : (periods.find((x) => x.value >= cur) || periods[0])?.value || '',
  }))
  const [text, setText] = useState('')
  const save = useMutation({
    mutationFn: (body) => (editing ? api.put(`/api/incentives/versions/${versionId}`, body) : api.post(`/api/incentives/plans/${plan.id}/versions`, body)).then((r) => r.data),
    onSuccess: (p) => { toast.success(editing ? `Saved Version ${base.version}` : 'Added the new version'); onSaved(p) },
    onError: (e) => {
      const s = splitErrors(e, (k) => EDITOR_FIELD.test(k), 'Could not save the version')
      const fields = { ...s.fields }
      if (errorCode(e) === 'version_overlaps') { fields.effective_from = s.text || errorText(e); s.text = '' }
      ed.setErrs(fields)
      setText(s.text)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const f = checkVersion(ed.v)
    ed.setErrs(f)
    setText('')
    if (Object.keys(f).length) { focusFirstError(); return }
    save.mutate(versionToApi(ed.v))
  }
  const busy = save.isPending
  const nextNo = (list[list.length - 1]?.version || 0) + 1
  return (
    <form className="card space-y-5 p-5" onSubmit={submit} noValidate data-testid="inc-version-form" aria-label={editing ? `Edit version ${base?.version}` : 'Add a version'}>
      <div>
        <h3 className="font-semibold text-slate-900">{editing ? `Edit Version ${base?.version}` : `Add Version ${nextNo}`}</h3>
        <p className="text-xs text-slate-500">
          {editing ? 'No approved run used it yet, so it can still change. Runs not yet approved need Recalculate after a change.'
            : 'Starts as a copy of the latest version: change what is new. Past runs keep the version they used.'}
        </p>
      </div>
      <VersionEditor value={ed.v} onChange={ed.edit} errors={ed.errs} options={options.data} optionsQuery={options} currency={plan.currency} cadence={plan.cadence}
        periods={periods} kind={plan.kind} idp="iv" disabled={busy}
        startHelp={editing ? 'Between the versions before and after it.' : base ? `Starts after Version ${base.version} (${periodText(base.effective_from, plan.cadence)}).` : undefined} />
      <FormError text={text} testid="inc-version-form-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={() => confirmDiscard(ed.dirty) && onCancel()} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={busy || !periods.length} data-testid="inc-version-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {busy ? 'Saving…' : editing ? 'Save Version' : 'Add Version'}
        </button>
      </div>
    </form>
  )
}

function RenameModal({ plan, onClose, onSaved }) {
  const [form, setForm] = useState({ name: plan.name, code: plan.code })
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/incentives/plans/${plan.id}`, body).then((r) => r.data),
    onSuccess: (p) => { toast.success(`Saved ${p.name}`); onSaved(p) },
    onError: (e) => { const s = splitErrors(e, ['name', 'code'], 'Could not save the plan'); setErrs({ fields: s.fields, text: s.text }); focusFirstError() },
  })
  const busy = save.isPending
  const dirty = form.name !== plan.name || form.code !== plan.code
  const close = () => { if (!busy && confirmDiscard(dirty)) onClose() }
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const submit = (e) => {
    e.preventDefault()
    const code = form.code.trim().toUpperCase().replace(/ /g, '-')
    const f = checkForm(form, { name: { required: true, label: 'Name', max: 120, plain: true } })
    if (!/^[A-Z0-9][A-Z0-9_-]{0,29}$/.test(code)) f.code = 'A short code: letters, digits, - or _ (e.g. SALES-Q)'
    setErrs({ fields: f, text: '' })
    if (Object.keys(f).length) { focusFirstError(); return }
    save.mutate({ name: form.name.trim(), code })
  }
  const fe = errs.fields
  return (
    <Modal title="Edit Name and Code" size="md" onClose={close} testid="inc-rename-dialog">
      <form className="space-y-3" onSubmit={submit} noValidate>
        <Field id="ipr-name" label="Name" required error={fe.name}>
          <input id="ipr-name" className="input" maxLength={120} value={form.name} disabled={busy} {...errProps('ipr-name', fe.name)} onChange={(e) => set('name', e.target.value)} />
        </Field>
        <Field id="ipr-code" label="Code" required error={fe.code}>
          <input id="ipr-code" className="input font-mono" dir="ltr" maxLength={30} value={form.code} disabled={busy} spellCheck={false} {...errProps('ipr-code', fe.code)}
            onChange={(e) => set('code', e.target.value.toUpperCase())} />
        </Field>
        <p className="text-xs text-slate-500">The company, how often and the kind stay as they are once the plan has runs.</p>
        <FormError text={errs.text} testid="inc-rename-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={busy} data-testid="inc-rename-save">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────────────────────────────────────── the measures sheet of a plan */

function MeasuresPanel({ plan }) {
  const qc = useQueryClient()
  const cur = currentStart(plan.cadence, plan.year_start_month)
  const first = plan.versions?.[0]?.effective_from || cur
  const periods = useMemo(() => periodOptions(plan.cadence, plan.year_start_month, maxIso(first, shiftIso(cur, -36)), maxIso(cur, first)).reverse(),
    [plan.cadence, plan.year_start_month, first, cur])
  const [period, setPeriod] = useState(() => {
    const last = shiftIso(cur, -(MONTHS_OF[plan.cadence] || 1))
    return (periods.find((p) => p.value === last) || periods[0])?.value || ''
  })
  const q = useQuery({
    queryKey: ['incentive-measures', plan.id, period],
    queryFn: () => api.get(`/api/incentives/plans/${plan.id}/measures`, { params: { period_start: period } }).then((r) => r.data),
    enabled: !!period,
  })
  const [file, setFile] = useState(null)
  const [fileKey, setFileKey] = useState(0)
  const [check, setCheck] = useState(null)
  const [err, setErr] = useState('')
  const [downloading, setDownloading] = useState(false)
  const reset = () => { setFile(null); setFileKey((k) => k + 1); setCheck(null); setErr('') }
  const post = (step, f) => {
    const fd = new FormData()
    fd.append('file', f)
    return api.post(`/api/incentives/plans/${plan.id}/measures/${step}`, fd, { params: { period_start: period }, ...LONG }).then((r) => r.data)
  }
  const checkM = useMutation({
    mutationFn: (f) => post('check', f),
    onSuccess: (r) => { setCheck(r); setErr('') },
    onError: (e) => { setCheck(null); setErr(errorText(e, 'Could not read the file')) },
  })
  const applyM = useMutation({
    mutationFn: (f) => post('apply', f),
    onSuccess: (r) => {
      reset()
      qc.invalidateQueries({ queryKey: ['incentive-measures', plan.id] })
      toast.success(`Saved the figures of ${people(r.ok_rows)} for ${r.period}`)
    },
    onError: (e) => {
      const c = e?.response?.data?.detail?.check
      if (c) setCheck(c)
      setErr(errorText(e, 'Could not save the figures'))
    },
  })
  const download = async () => {
    setDownloading(true)
    setErr('')
    const m = await downloadFile(`/api/incentives/plans/${plan.id}/measures/template`, { period_start: period },
      `Incentive_${plan.code}_${period.slice(0, 7).replace('-', '_')}.xlsx`, 'Could not download the sheet')
    setDownloading(false)
    if (m) setErr(m)
  }
  const ms = q.data?.measures || []
  const busy = checkM.isPending || applyM.isPending
  const ver = [...(plan.versions || [])].reverse().find((v) => v.effective_from <= period)
  const reads = [...new Set((ver?.measures || []).map((m) => m.source).filter((x) => x !== 'sheet'))].map((x) => (x === 'production' ? 'Production' : 'review ratings'))
  const width = { minWidth: `${360 + ms.length * 120}px` }
  return (
    <div className="space-y-4" data-testid="inc-measures">
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-full sm:w-56">
          <label className="label" htmlFor="im-period">Period</label>
          <select id="im-period" className="input" value={period} onChange={(e) => { setPeriod(e.target.value); reset() }} data-testid="inc-measures-period">
            {!periods.length && <option value="">No period yet</option>}
            {periods.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          </select>
        </div>
        <span className="flex-1" />
        {ms.length > 0 && (
          <button type="button" className={`btn-secondary ${TAP}`} onClick={download} disabled={downloading} data-testid="inc-measures-download">
            {downloading ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Download Sheet
          </button>
        )}
      </div>
      {!period ? null : q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the figures" />
      ) : !ms.length ? (
        <InfoNote testid="inc-measures-none">
          The version used for {q.data?.period || periodText(period, plan.cadence)} takes no figures from a sheet{reads.length ? `: it reads ${reads.join(' and ')} by itself` : ''}, so there is nothing to upload.
        </InfoNote>
      ) : (
        <>
          <div className="card space-y-3 p-5" data-testid="inc-measures-upload-card">
            <h3 className="font-semibold text-slate-900">Upload Figures for {q.data.period}</h3>
            <ol className="list-decimal space-y-0.5 ps-5 text-sm text-slate-600">
              <li>Download the sheet: one row a person, with the figures entered so far.</li>
              <li>Fill in {ms.map((m) => m.name).join(', ')}; leave a cell blank for no figure.</li>
              <li>Check the file; nothing is saved until you apply it.</li>
            </ol>
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-0 max-w-full">
                <label className="label" htmlFor="im-file">The Sheet (Excel or CSV)</label>
                <input key={fileKey} id="im-file" type="file" accept=".xlsx,.csv" className="input py-1.5" disabled={busy} data-testid="inc-measures-file"
                  onChange={(e) => { setFile(e.target.files?.[0] || null); setCheck(null); setErr('') }} />
              </div>
              <button type="button" className={`btn-secondary ${TAP}`} disabled={!file || busy} onClick={() => { setErr(''); checkM.mutate(file) }} data-testid="inc-measures-upload">
                {checkM.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileCheck2 size={15} aria-hidden="true" />} {checkM.isPending ? 'Checking…' : 'Check File'}
              </button>
            </div>
            <FormError text={err} testid="inc-measures-error" />
            {check && <CheckResult check={check} ms={ms} cur={plan.currency} />}
            {check && (
              <div className="flex flex-wrap items-center justify-end gap-2">
                {check.error_rows > 0 && <p className="me-auto text-sm text-slate-600">Fix the rows with problems, then check the file again.</p>}
                <button type="button" className="btn-secondary" onClick={reset} disabled={busy}>Start Over</button>
                <button type="button" className="btn-primary" disabled={busy || check.error_rows > 0 || !check.ok_rows || !file} onClick={() => { setErr(''); applyM.mutate(file) }}
                  data-testid="inc-measures-apply">
                  {applyM.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />}{' '}
                  {applyM.isPending ? 'Saving…' : `Apply ${check.ok_rows} Row${check.ok_rows === 1 ? '' : 's'}`}
                </button>
              </div>
            )}
            <p className="text-xs text-slate-500">Changed figures after a run was worked out? Open the run and press Recalculate.</p>
          </div>
          <div className="card overflow-x-auto">
            <p className="px-4 pt-3 font-semibold text-slate-900">Figures for {q.data.period} ({q.data.rows.length})</p>
            {!q.data.rows.length ? (
              <EmptyState compact icon={FileSpreadsheet} title={`No Figures for ${q.data.period} Yet`} text="Download the sheet, fill it in and upload it." testid="inc-measures-empty" />
            ) : (
              <table className="mt-2 w-full text-sm" style={width} data-testid="inc-measures-table">
                <thead className="table-head"><tr>
                  <th className={th}>Person</th><th className={th}>Code</th>
                  {ms.map((m) => <th key={m.key} className={`${th} text-end`}>{m.name}{m.unit && m.unit !== 'money' ? <span className="block font-normal">{m.unit}</span> : null}</th>)}
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {q.data.rows.map((r) => (
                    <tr key={r.employee_id}>
                      <td className={`${td} [overflow-wrap:anywhere]`}><bdi>{r.name}</bdi></td>
                      <td className={`${td} text-xs text-slate-600`}>{r.code || '—'}</td>
                      {ms.map((m) => <td key={m.key} className={num}>{fmtValue(r.values?.[m.key], m.unit, plan.currency)}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function CheckResult({ check, ms, cur }) {
  const preview = (check.preview || []).slice(0, 50)
  return (
    <div className="space-y-3" data-testid="inc-measures-check">
      <p className="flex flex-wrap items-center gap-1.5 text-sm text-slate-700" role="status">
        {check.error_rows ? <AlertTriangle size={15} className="text-amber-700" aria-hidden="true" /> : <CheckCircle2 size={15} className="text-emerald-700" aria-hidden="true" />}
        <span className="min-w-0 [overflow-wrap:anywhere]">
          {check.file_name ? `${check.file_name}: ` : ''}{check.rows} row{check.rows === 1 ? '' : 's'} read, <strong>{check.ok_rows}</strong> ready
          {check.error_rows ? <>, <strong>{check.error_rows}</strong> with problems</> : null}.
        </span>
      </p>
      {check.errors?.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-red-200">
          <table className="w-full min-w-[480px] text-sm" data-testid="inc-measures-errors">
            <thead className="table-head"><tr>{['Row', 'Column', 'Problem'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {check.errors.slice(0, 300).map((x, i) => (
                <tr key={i}><td className={`${td} tabular-nums`}>{x.row}</td><td className={td}>{x.column}</td><td className={`${td} text-red-700`}>{x.message}</td></tr>
              ))}
            </tbody>
          </table>
          {check.errors.length > 300 && <p className="px-3 py-2 text-xs text-slate-500">And {check.errors.length - 300} more.</p>}
        </div>
      )}
      {preview.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <p className="px-3 pt-2 text-xs font-medium text-slate-600">Ready to Save{preview.length < check.ok_rows ? ` (the first ${preview.length})` : ''}</p>
          <table className="mt-1 w-full text-sm" style={{ minWidth: `${360 + ms.length * 120}px` }} data-testid="inc-measures-preview">
            <thead className="table-head"><tr>
              <th className={th}>Row</th><th className={th}>Person</th>
              {ms.map((m) => <th key={m.key} className={`${th} text-end`}>{m.name}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {preview.map((r) => (
                <tr key={r.row}>
                  <td className={`${td} tabular-nums`}>{r.row}</td>
                  <td className={`${td} [overflow-wrap:anywhere]`}><bdi>{r.name}</bdi>{r.code && <span className="block text-xs text-slate-500">{r.code}</span>}</td>
                  {ms.map((m) => <td key={m.key} className={num}>{fmtValue(r.values?.[m.key], m.unit, cur)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
