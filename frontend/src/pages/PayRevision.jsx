import { Fragment, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, TrendingUp, Download, Play, Send, Undo2, CheckCircle2, Loader2, Pencil, Save, X, Gift, BadgePercent, AlertTriangle, ChevronDown, ChevronUp } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkField, focusFirstError, confirmDiscard } from '../services/validate'
import { FieldError, errProps, fmtDay, ProgressBar } from '../components/journeyCommon'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import { RevisionStatus, fmtPay, fmtPct, fmtCompa, monthLabel, thisMonth, useJobRefresh } from '../components/jobCommon'
import { PositionBadge, basisText } from '../components/benchmarkCommon'

/* Phase 15 D: one pay revision's worksheet. Managers propose for their direct reports while it is open;
 * HR sees everyone, edits the budget and the merit matrix, and moves it on: open → HR review → approved.
 * The budget bar updates with every proposal. The table scrolls inside its own box on a phone. */

const UNIT = { monthly: '/ month', daily: '/ day', hourly: '/ hour' }
const lid = (id, f) => `pl-${id}-${f}`

function Budget({ s, total, currency }) {
  return (
    <section className="card p-4 space-y-2" aria-labelledby="pr-budget-title" data-testid="pr-budget-card">
      <h2 id="pr-budget-title" className="text-sm font-semibold text-slate-900">Budget {total ? '' : '(Your Team’s Share)'}</h2>
      <ProgressBar value={s.used_pct || 0} label="Budget used" testid="pr-budget-bar" />
      <p className="text-sm text-slate-700" data-testid="pr-budget-text">
        <span className={`font-semibold ${s.over_budget ? 'text-red-700' : 'text-slate-900'}`}>{fmtPay(s.used, currency)}</span> of {fmtPay(s.budget, currency)} a month
        {s.over_budget ? <span className="ms-1 font-semibold text-red-700">· over by {fmtPay(-s.left, currency)}</span> : <span className="ms-1 text-slate-500">· {fmtPay(s.left, currency)} left</span>}
      </p>
      <p className="text-xs text-slate-500">
        {s.people} {s.people === 1 ? 'person' : 'people'} · {s.proposed} proposed · pay now {fmtPay(s.pay_now, currency)} a month
        {s.bonus_total ? ` · one-time bonuses ${fmtPay(s.bonus_total, currency)} (outside the budget)` : ''}
      </p>
    </section>
  )
}

function Settings({ rev, onSaved }) {
  const [open, setOpen] = useState(false)
  const [m, setM] = useState(() => JSON.parse(JSON.stringify(rev.matrix)))
  const [kind, setKind] = useState(rev.budget_kind)
  const [value, setValue] = useState(String(rev.budget_value))
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.put(`/api/pay-revisions/${rev.id}`, { matrix: m, budget_kind: kind, budget_value: Number(value || 0) }).then((r) => r.data),
    onSuccess: (r) => { toast.success('Saved: the guidelines are worked out again'); onSaved(r) },
    onError: (e) => {
      const x = splitErrors(e, (k) => k.startsWith('matrix.') || k === 'budget_value', 'Could not save')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const submitSettings = (e) => {
    e.preventDefault()
    const local = {}
    for (const r of ['1', '2', '3', '4', '5']) {
      for (const k of ['below_mid', 'at_or_above_mid']) {
        const msg = checkField(m[r]?.[k], { required: true, requiredText: 'A percentage, e.g. 6', number: true, minNum: 0, maxNum: 100 })
        if (msg) local[`matrix.${r}.${k}`] = msg
      }
    }
    const bv = checkField(value, { number: true, minNum: 0, maxNum: kind === 'percent' ? 100 : 1e10 })
    if (bv) local.budget_value = bv
    setErrs(local)
    setFormErr('')
    if (Object.keys(local).length) { focusFirstError(); return }
    save.mutate()
  }
  const editable = ['draft', 'open', 'review'].includes(rev.status)
  return (
    <section className="card" data-testid="pr-settings">
      <button type="button" className="w-full flex items-center gap-2 p-4 text-start min-h-11" aria-expanded={open}
        onClick={() => {
          const dirty = JSON.stringify([m, kind, value]) !== JSON.stringify([rev.matrix, rev.budget_kind, String(rev.budget_value)])
          if (!open || confirmDiscard(dirty)) setOpen(!open)
        }}>
        <BadgePercent size={16} className="text-brand-600" aria-hidden="true" />
        <span className="font-semibold text-slate-900 me-auto">Merit Matrix and Budget</span>
        {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
      </button>
      {open && (
        <form className="px-4 pb-4 space-y-3" noValidate onSubmit={submitSettings}>
          <p className="text-xs text-slate-500">The guideline % for each final rating: higher for people below their band's mid-point (compa-ratio under 1).</p>
          <div className="overflow-x-auto">
            <table className="text-sm min-w-[18rem]">
              <thead><tr className="text-xs text-slate-500"><th className="text-start font-medium pe-3 py-1">Rating</th><th className="font-medium px-2">Below Mid %</th><th className="font-medium px-2">At / Above Mid %</th></tr></thead>
              <tbody>
                {['1', '2', '3', '4', '5'].map((r) => (
                  <tr key={r}>
                    <td className="pe-3 py-1 font-medium">{r}</td>
                    {['below_mid', 'at_or_above_mid'].map((k) => {
                      const id = `pm-matrix-${r}-${k}`
                      const err = errs[`matrix.${r}.${k}`]
                      return (
                        <td key={k} className="px-2 py-1">
                          <input id={id} type="number" min={0} max={100} step="0.5" inputMode="decimal" dir="ltr" disabled={!editable || save.isPending}
                            className="input w-24 min-h-11 sm:min-h-0" value={m[r]?.[k] ?? ''} aria-label={`Rating ${r}, ${k === 'below_mid' ? 'below' : 'at or above'} the mid-point, %`}
                            onChange={(e) => { setM((x) => ({ ...x, [r]: { ...x[r], [k]: e.target.value } })); setErrs((x) => ({ ...x, [`matrix.${r}.${k}`]: '' })) }} {...errProps(id, err)} />
                          <FieldError id={`${id}-error`} text={err} />
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="pm-budget_kind" className="label">Budget</label>
              <select id="pm-budget_kind" className="input min-h-11 sm:min-h-0" value={kind} onChange={(e) => setKind(e.target.value)} disabled={!editable || save.isPending}>
                <option value="percent">A % of their pay now</option>
                <option value="amount">An amount a month</option>
              </select>
            </div>
            <div>
              <label htmlFor="pm-budget_value" className="label">{kind === 'percent' ? 'Budget %' : `Budget a month (${rev.currency})`}</label>
              <input id="pm-budget_value" type="number" min={0} max={kind === 'percent' ? 100 : undefined} step="0.1" inputMode="decimal" dir="ltr" className="input min-h-11 sm:min-h-0" value={value}
                onChange={(e) => { setValue(e.target.value); setErrs((x) => ({ ...x, budget_value: '' })) }} disabled={!editable || save.isPending} {...errProps('pm-budget_value', errs.budget_value)} />
              <FieldError id="pm-budget_value-error" text={errs.budget_value} />
            </div>
          </div>
          <FormError text={formErr} />
          {editable && (
            <div className="flex justify-end">
              <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="pr-settings-save">
                {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
              </button>
            </div>
          )}
        </form>
      )}
    </section>
  )
}

function LineEditor({ rev, ln, grades, onSaved, onClose }) {
  const [mode, setMode] = useState(ln.proposed_pct == null && ln.new_pay != null ? 'amount' : 'pct')
  const [v, setV] = useState({
    proposed_pct: ln.proposed_pct ?? (ln.suggested_pct ?? ''), new_pay: ln.new_pay ?? '', new_grade_id: ln.new_grade_id ? String(ln.new_grade_id) : '',
    new_designation: ln.new_designation || '', bonus: ln.bonus ?? '', bonus_month: ln.bonus_month || thisMonth(), comment: ln.comment || '',
  })
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const set = (f) => (e) => { setDirty(true); setV((x) => ({ ...x, [f]: e.target.value })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }
  const save = useMutation({
    mutationFn: () => {
      const body = { new_grade_id: v.new_grade_id ? Number(v.new_grade_id) : null, new_designation: v.new_designation.trim() || null,
        comment: v.comment.trim() || null, bonus: v.bonus === '' ? null : Number(v.bonus), bonus_month: v.bonus === '' ? null : v.bonus_month }
      if (mode === 'pct') body.proposed_pct = v.proposed_pct === '' ? null : Number(v.proposed_pct)
      else body.new_pay = v.new_pay === '' ? null : Number(v.new_pay)
      return api.put(`/api/pay-revisions/${rev.id}/lines/${ln.id}`, body).then((r) => r.data)
    },
    onSuccess: (r) => { toast.success(`Saved for ${ln.employee?.name || 'them'}`); onSaved(r); onClose() },
    onError: (e) => {
      const shown = ['proposed_pct', 'new_pay', 'new_grade_id', 'new_designation', 'bonus', 'bonus_month', 'comment']
      const x = splitErrors(e, shown, 'Could not save it')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  // the same limits as the server (pay_revision.set_line)
  const submit = (e) => {
    e.preventDefault()
    const local = {}
    const add = (f, rule) => { const msg = checkField(v[f], rule); if (msg) local[f] = msg }
    if (mode === 'pct') add('proposed_pct', { number: true, minNum: -50, maxNum: 200 })
    else {
      add('new_pay', { number: true, maxNum: 100_000_000 })
      if (!local.new_pay && v.new_pay !== '' && !(Number(v.new_pay) > 0)) local.new_pay = 'More than 0'
    }
    add('new_designation', { min: 2, max: 100 })
    add('bonus', { number: true, minNum: 0, maxNum: 100_000_000 })
    if (v.bonus !== '' && Number(v.bonus) !== 0) add('bonus_month', { required: true, requiredText: 'The payroll month that pays it', minDate: thisMonth(), minDateText: 'This month or later' })
    add('comment', { max: 300 })
    setErrs(local)
    setFormErr('')
    if (Object.keys(local).length) { focusFirstError(); return }
    save.mutate()
  }
  const cur = Number(ln.current_pay || 0)
  const preview = mode === 'pct' ? (v.proposed_pct === '' ? null : cur * (1 + Number(v.proposed_pct) / 100)) : (v.new_pay === '' ? null : Number(v.new_pay))
  const busy = save.isPending
  const field = (f, label, extra = {}) => (
    <div>
      <label htmlFor={lid(ln.id, f)} className="label">{label}</label>
      <input id={lid(ln.id, f)} className="input min-h-11 sm:min-h-0" value={v[f]} onChange={set(f)} disabled={busy} {...extra} {...errProps(lid(ln.id, f), errs[f])} />
      <FieldError id={`${lid(ln.id, f)}-error`} text={errs[f]} />
    </div>
  )
  return (
    <form noValidate onSubmit={submit} className="space-y-3 p-3 bg-slate-50 rounded-lg" data-testid={`pl-form-${ln.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm font-semibold text-slate-900 me-auto min-w-0 [overflow-wrap:anywhere]">{ln.employee?.name}: pay now {fmtPay(cur, rev.currency)} {UNIT[ln.pay_basis] || ''}</p>
        <div className="inline-flex rounded-lg border border-slate-200 bg-white" role="radiogroup" aria-label="Propose as">
          {[['pct', 'A %'], ['amount', 'A New Amount']].map(([k, label]) => (
            <button key={k} type="button" role="radio" aria-checked={mode === k} onClick={() => { setMode(k); setErrs({}) }} disabled={busy}
              className={`px-3 min-h-11 sm:min-h-8 text-sm ${mode === k ? 'bg-brand-50 text-brand-700 font-medium' : 'text-slate-600'}`}>{label}</button>
          ))}
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {mode === 'pct'
          ? field('proposed_pct', `Increase %${ln.suggested_pct != null ? ` (guideline ${ln.suggested_pct} %)` : ''}`, { type: 'number', step: '0.1', min: -50, max: 200, inputMode: 'decimal', dir: 'ltr', 'data-testid': `pl-pct-${ln.id}` })
          : field('new_pay', `New Pay ${UNIT[ln.pay_basis] || ''}`, { type: 'number', step: '0.01', min: 0, max: 100_000_000, inputMode: 'decimal', dir: 'ltr', 'data-testid': `pl-pay-${ln.id}` })}
        <div>
          <label htmlFor={lid(ln.id, 'new_grade_id')} className="label">Promote to grade <span className="font-normal text-slate-400">(optional)</span></label>
          <select id={lid(ln.id, 'new_grade_id')} className="input min-h-11 sm:min-h-0" value={v.new_grade_id} onChange={set('new_grade_id')} disabled={busy} {...errProps(lid(ln.id, 'new_grade_id'), errs.new_grade_id)}>
            <option value="">No change</option>
            {grades.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </select>
          <FieldError id={`${lid(ln.id, 'new_grade_id')}-error`} text={errs.new_grade_id} />
        </div>
        {field('new_designation', 'New designation (optional)', { maxLength: 100 })}
        {field('bonus', 'One-time bonus (optional)', { type: 'number', step: '0.01', min: 0, max: 100_000_000, inputMode: 'decimal', dir: 'ltr' })}
        {field('bonus_month', 'Paid with the salary of', { type: 'month', min: thisMonth(), dir: 'ltr' })}
        {field('comment', 'Comment (optional)', { maxLength: 300 })}
      </div>
      {preview != null && Number.isFinite(preview) && (
        <p className="text-xs text-slate-600">New pay {fmtPay(preview, rev.currency)} {UNIT[ln.pay_basis] || ''} · increase {fmtPay(preview - cur, rev.currency)}</p>
      )}
      <FormError text={formErr} testid={`pl-error-${ln.id}`} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}><X size={15} aria-hidden="true" /> Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid={`pl-save-${ln.id}`}>
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function Steps({ rev, onDone }) {
  const [confirming, setConfirming] = useState(false)
  const step = useMutation({
    mutationFn: (s) => api.post(`/api/pay-revisions/${rev.id}/${s}`).then((r) => r.data),
    onSuccess: (r, s) => {
      toast.success({ open: 'Open: managers can propose now', review: 'With HR for review', back: 'Back with the managers',
        approve: r.status === 'applied' ? 'Approved: the new pay is in effect' : `Approved: in effect from ${fmtDay(r.effective_date)}` }[s])
      setConfirming(false)
      onDone(r)
    },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not do that').toast),
  })
  const busy = step.isPending
  const btn = (s, Icon, label, primary = false) => (
    <button type="button" className={`${primary ? 'btn-primary' : 'btn-secondary'} min-h-11 sm:min-h-0 justify-center`} disabled={busy}
      onClick={() => (s === 'approve' ? setConfirming(true) : step.mutate(s))} data-testid={`pr-step-${s}`}>
      {busy && step.variables === s ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Icon size={15} aria-hidden="true" />} {label}
    </button>
  )
  if (confirming) {
    return (
      <div className="card p-4 space-y-2 border-amber-200" role="alertdialog" aria-labelledby="pr-confirm-title" data-testid="pr-confirm">
        <p id="pr-confirm-title" className="font-semibold text-slate-900">Approve {rev.name}?</p>
        <p className="text-sm text-slate-600">Each changed line becomes an approved job change from {fmtDay(rev.effective_date)}, with its letter. Months already paid get arrears with the next payroll.</p>
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setConfirming(false)} disabled={busy}>Back</button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => step.mutate('approve')} disabled={busy} data-testid="pr-approve-yes">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} Approve
          </button>
        </div>
      </div>
    )
  }
  return (
    <div className="flex flex-wrap gap-2">
      {rev.status === 'draft' && btn('open', Play, 'Open for Managers', true)}
      {rev.status === 'open' && btn('review', Send, 'Send to HR Review', true)}
      {rev.status === 'review' && btn('back', Undo2, 'Back to Managers')}
      {rev.status === 'review' && btn('approve', CheckCircle2, 'Approve', true)}
    </div>
  )
}

export default function PayRevision() {
  const { id } = useParams()
  const qc = useQueryClient()
  const refresh = useJobRefresh()
  const [editing, setEditing] = useState(null)
  const [exporting, setExporting] = useState(false)
  const q = useQuery({ queryKey: ['pay-revision', id], queryFn: () => api.get(`/api/pay-revisions/${id}`).then((r) => r.data) })
  const put = (r) => { qc.setQueryData(['pay-revision', id], r); refresh() }
  const download = async () => {
    setExporting(true)
    try {
      const { data } = await api.get(`/api/pay-revisions/${id}/export`, { responseType: 'blob' })
      const url = URL.createObjectURL(data)
      const a = document.createElement('a')
      a.href = url
      a.download = `${(q.data?.name || 'pay_revision').replace(/[^A-Za-z0-9]+/g, '_')}.xlsx`
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 30_000)
    } catch (e) {
      toast.error(await blobError(e, 'Could not download the worksheet'))
    } finally {
      setExporting(false)
    }
  }
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the pay revision" testId="pr-detail-error" />
  const rev = q.data
  const grades = rev.grades || []
  const gname = (gid) => grades.find((g) => g.id === gid)?.name
  const hasMarket = rev.lines.some((ln) => ln.market)
  const heads = ['Person', 'Grade · Compa', 'Rating', 'Guideline', 'Pay Now', ...(hasMarket ? ['Market'] : []), 'Proposed', 'New Pay', 'Notes', '']
  return (
    <div className="space-y-4 max-w-6xl" data-testid="payrevision-page">
      <Link to="/pay-revisions" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11 sm:min-h-0">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> Pay Revisions
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex flex-wrap items-center gap-2 [overflow-wrap:anywhere]"><TrendingUp size={22} className="text-brand-600" aria-hidden="true" /> {rev.name}
            <RevisionStatus status={rev.status} testid="pr-status" /></h1>
          <p className="text-sm text-slate-500 mt-0.5">New pay from {fmtDay(rev.effective_date)} · {rev.currency}{rev.review_cycle_id ? ' · guideline % from the review ratings' : ''}</p>
        </div>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={download} disabled={exporting} data-testid="pr-export">
          {exporting ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Excel
        </button>
      </div>
      {rev.is_hr && <Steps rev={rev} onDone={put} />}
      <Budget s={rev.summary} total={rev.is_hr} currency={rev.currency} />
      {rev.is_hr && <Settings key={`${rev.status}-${rev.budget_value}`} rev={rev} onSaved={put} />}
      {!rev.lines.length ? (
        <div className="card"><EmptyState icon={TrendingUp} testid="pr-no-lines" title="Nobody in This Revision Yet" text="Nobody is in this revision yet. Widen who is in it, or check the pay grades." /></div>
      ) : (
        <div className="card overflow-x-auto" data-testid="pr-sheet">
          <table className={`w-full min-w-full text-sm ${hasMarket ? 'min-w-[58rem]' : 'min-w-[52rem]'}`}>
            <thead className="bg-slate-50 text-xs text-slate-500">
              <tr>
                {heads.map((h, i) => (
                  <th key={i} scope="col" className="text-start font-medium px-3 py-2 whitespace-nowrap">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rev.lines.map((ln) => (
                <Fragment key={ln.id}>
                  <tr className="border-t border-slate-100 align-top" data-testid={`pl-row-${ln.id}`}>
                    <td className="px-3 py-2">
                      <p className="font-medium text-slate-900 truncate max-w-[14rem]" title={ln.employee?.name}>{ln.employee?.name}</p>
                      <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{[ln.employee?.designation, ln.employee?.department].filter(Boolean).join(' · ')}</p>
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">{ln.grade?.name || '—'} · {fmtCompa(ln.compa_ratio)}</td>
                    <td className="px-3 py-2">{ln.rating ?? '—'}</td>
                    <td className="px-3 py-2 whitespace-nowrap">{ln.suggested_pct == null ? '—' : `${ln.suggested_pct} %`}</td>
                    <td className="px-3 py-2 whitespace-nowrap" dir="ltr">{fmtPay(ln.current_pay, rev.currency)}</td>
                    {hasMarket && (
                      <td className="px-3 py-2" data-testid={`pl-market-${ln.id}`}>
                        {ln.market ? (
                          <>
                            <PositionBadge position={ln.market.position} text={ln.market.position_text} />
                            <span className="block text-xs text-slate-500 mt-0.5 whitespace-nowrap" title={ln.market.source || undefined}>
                              median <span dir="ltr">{fmtPay(ln.market.p50, rev.currency)}</span> {basisText(ln.market.basis)}
                            </span>
                          </>
                        ) : <span className="text-xs text-slate-400">—</span>}
                      </td>
                    )}
                    <td className="px-3 py-2 whitespace-nowrap" data-testid={`pl-pct-text-${ln.id}`}>{fmtPct(ln.proposed_pct)}</td>
                    <td className="px-3 py-2 whitespace-nowrap" dir="ltr" data-testid={`pl-new-${ln.id}`}>
                      {ln.new_pay == null ? '—' : fmtPay(ln.new_pay, rev.currency)}
                      {ln.new_compa_ratio != null && <span className="block text-xs text-slate-500">compa {fmtCompa(ln.new_compa_ratio)}</span>}
                    </td>
                    <td className="px-3 py-2 min-w-[12rem]">
                      {(ln.new_grade_id || ln.new_designation) && (
                        <p className="text-xs text-violet-700">Promotion: {[gname(ln.new_grade_id), ln.new_designation].filter(Boolean).join(' · ')}</p>
                      )}
                      {ln.bonus ? (
                        <p className="text-xs text-slate-700 flex items-center gap-1"><Gift size={12} aria-hidden="true" /> {fmtPay(ln.bonus, rev.currency)} with {monthLabel(ln.bonus_month)}{ln.bonus_paid ? ' (paid)' : ''}</p>
                      ) : null}
                      {ln.warnings.map((w) => (
                        <p key={w.code} className="text-xs text-amber-800 flex items-start gap-1" data-testid={`pl-warn-${ln.id}-${w.code}`}>
                          <AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> {w.text}
                        </p>
                      ))}
                      {ln.comment && <p className="text-xs text-slate-500 break-words">“{ln.comment}”</p>}
                    </td>
                    <td className="px-3 py-2 text-end">
                      {ln.can_edit && editing !== ln.id && (
                        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(ln.id)} data-testid={`pl-edit-${ln.id}`}
                          aria-label={`Propose for ${ln.employee?.name || ''}`}>
                          <Pencil size={14} aria-hidden="true" /> Propose
                        </button>
                      )}
                    </td>
                  </tr>
                  {editing === ln.id && (
                    <tr>
                      <td colSpan={heads.length} className="px-3 pb-3">
                        <LineEditor rev={rev} ln={ln} grades={grades} onSaved={put} onClose={() => setEditing(null)} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
