import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Briefcase, CheckCircle2, XCircle, Loader2, Plus, X, Ban, FileText, Send } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay, todayIso } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { checkField, confirmDiscard, isoDaysFromToday } from '../services/validate'
import EmptyState from '../components/EmptyState'
import {
  KIND_LABELS, KIND_ORDER, KIND_FIELDS, FIELD_LABELS, BASIS_UNIT, payField, KindChip, ChangeStatus, ChangeLines, Warnings,
  fmtPay, fmtCompa, useJobOptions, useJobRefresh, focusFirst,
} from '../components/jobCommon'

/* Phase 15 D: job changes. HR and managers propose (a manager for their direct reports); HR approves.
 * A change dated today or earlier applies at once, a later one on its day. A promotion or a pay change
 * gets its letter on approval. Out-of-band pay is a warning, never a block. */

const fid = (f) => `jc-${f}`
const num = (v) => (v === '' || v == null ? null : Number(v))
// The server's checks on a changed value (services/job_changes.clean_after)
const AFTER_RULES = {
  designation: { required: true, requiredText: 'The new designation', min: 2, max: 100 },
  department: { required: true, requiredText: 'The new department', min: 2, max: 100 },
  monthly_salary: { required: true, requiredText: 'The monthly salary (0 if none)', number: true, minNum: 0, maxNum: 100_000_000 },
  pay_rate: { number: true, minNum: 0, maxNum: 100_000_000 },
}

function shownFields(kind, basis) {
  const out = []
  for (const f of KIND_FIELDS[kind] || []) {
    if (f === 'pay') out.push('pay_basis', payField(basis))
    else out.push(f)
  }
  return out
}

function ProposeForm({ options, initialEmployee, onDone }) {
  const refresh = useJobRefresh()
  const people = options.people || []
  const [employeeId, setEmployeeId] = useState(initialEmployee ? String(initialEmployee) : '')
  const [kind, setKind] = useState('promotion')
  const [eff, setEff] = useState(todayIso())
  const [reason, setReason] = useState('')
  const [vals, setVals] = useState({})
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const person = people.find((p) => String(p.id) === employeeId)
  useEffect(() => {
    if (!person) { setVals({}); return }
    const v = {}
    for (const f of Object.keys(FIELD_LABELS)) v[f] = person[f] == null ? '' : String(person[f])
    setVals(v)
  }, [person?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const basis = vals.pay_basis || 'monthly'
  // pay hidden from this viewer (a line manager): pay HR sets it when approving
  const payHidden = typeof person?.monthly_salary === 'string' && person.monthly_salary.startsWith('••••')
  const fields = shownFields(kind, basis).filter((f) => !(payHidden && ['pay_basis', 'monthly_salary', 'pay_rate'].includes(f)))
  const grade = (options.grades || []).find((g) => String(g.id) === String(vals.grade_id))
  const pay = num(vals[payField(basis)])
  const monthly = pay == null ? null : basis === 'daily' ? pay * 26 : basis === 'hourly' ? pay * 208 : pay
  const compa = grade && monthly != null && grade.mid_pay ? monthly / grade.mid_pay : null
  const outside = grade && monthly != null && (monthly < grade.min_pay - 0.005 || monthly > grade.max_pay + 0.005)
  const set = (f) => (e) => { setVals((v) => ({ ...v, [f]: e.target.value })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }

  const after = () => {
    const out = {}
    for (const f of fields) {
      const now = person?.[f] == null ? '' : String(person[f])
      const v = vals[f] ?? ''
      if (['monthly_salary', 'pay_rate'].includes(f) ? num(v) !== num(now) : v !== now) {
        out[f] = ['location_id', 'division_id', 'reporting_manager_id', 'grade_id'].includes(f) || ['monthly_salary', 'pay_rate'].includes(f) ? num(v) : v
      }
    }
    if (out.pay_basis && !(payField(out.pay_basis) in out)) out[payField(out.pay_basis)] = num(vals[payField(out.pay_basis)])
    return out
  }
  const save = useMutation({
    mutationFn: () => api.post('/api/job-changes', {
      employee_id: Number(employeeId), kind, effective_date: eff, after: after(), reason: reason.trim() || null,
    }).then((r) => r.data),
    onSuccess: (r) => { toast.success(`${KIND_LABELS[r.kind]} for ${r.employee?.name || 'them'} sent to HR`); refresh(); onDone(r) },
    onError: (e) => {
      const shown = ['employee_id', 'kind', 'effective_date', 'reason', ...fields]
      const x = splitErrors(e, shown, 'Could not propose it')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirst(Object.fromEntries(Object.entries(x.fields).filter(([k]) => shown.includes(k))), fid)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = {}
    if (!employeeId) local.employee_id = 'Choose the person'
    if (!eff) local.effective_date = 'From which day?'
    else if (eff < isoDaysFromToday(-366) || eff > isoDaysFromToday(366)) local.effective_date = 'Within a year of today'
    for (const f of Object.keys(after())) {
      const m = AFTER_RULES[f] ? checkField(vals[f], AFTER_RULES[f]) : ''
      if (m) local[f] = m
    }
    if (Object.keys(local).length) { setErrs(local); focusFirst(local, fid); return }
    if (!Object.keys(after()).length) { setFormErr('Nothing changes yet: change at least one of the fields below.'); return }
    save.mutate()
  }
  const busy = save.isPending
  const input = (f, extra = {}) => ({
    id: fid(f), value: vals[f] ?? '', onChange: set(f), disabled: busy, className: 'input min-h-11 sm:min-h-0', ...errProps(fid(f), errs[f]), ...extra,
  })
  const dirty = !!employeeId && (!!reason.trim() || Object.keys(after()).length > 0)
  const close = () => { if (confirmDiscard(dirty)) onDone(null) }
  const label = (f) => (f === 'monthly_salary' ? 'New monthly salary' : f === 'pay_rate' ? `New rate (${BASIS_UNIT[basis] || ''})` : `New ${FIELD_LABELS[f].toLowerCase()}`)

  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="jc-form" aria-labelledby="jc-form-title">
      <div className="flex items-center gap-2">
        <h2 id="jc-form-title" className="font-semibold text-slate-900 me-auto">Propose a Change</h2>
        <button type="button" onClick={close} className="p-2 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center" aria-label="Close the form">
          <X size={18} />
        </button>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="sm:col-span-2">
          <label htmlFor={fid('employee_id')} className="label label-req">Who</label>
          <select id={fid('employee_id')} className="input min-h-11 sm:min-h-0" value={employeeId} disabled={busy} data-testid="jc-person"
            onChange={(e) => { setEmployeeId(e.target.value); setErrs({}); setFormErr('') }} {...errProps(fid('employee_id'), errs.employee_id)}>
            <option value="">Choose…</option>
            {people.map((p) => <option key={p.id} value={p.id}>{p.name}{p.employee_code ? ` (#${p.employee_code})` : ''}{p.designation ? ` · ${p.designation}` : ''}</option>)}
          </select>
          <FieldError id={`${fid('employee_id')}-error`} text={errs.employee_id} />
        </div>
        <div>
          <label htmlFor={fid('effective_date')} className="label label-req">From</label>
          <input id={fid('effective_date')} type="date" className="input min-h-11 sm:min-h-0" value={eff} min={isoDaysFromToday(-366)} max={isoDaysFromToday(366)} disabled={busy} data-testid="jc-date"
            onChange={(e) => { setEff(e.target.value); setErrs((x) => ({ ...x, effective_date: '' })) }} {...errProps(fid('effective_date'), errs.effective_date)} />
          <FieldError id={`${fid('effective_date')}-error`} text={errs.effective_date} />
        </div>
      </div>
      <fieldset>
        <legend className="label">What changes</legend>
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Kind of change">
          {KIND_ORDER.map((k) => (
            <button key={k} type="button" role="radio" aria-checked={kind === k} disabled={busy} data-testid={`jc-kind-${k}`}
              onClick={() => { setKind(k); setErrs({}); setFormErr('') }}
              className={`px-3 min-h-11 sm:min-h-9 rounded-full border text-sm ${kind === k ? 'border-brand-600 bg-brand-50 text-brand-700 font-medium' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>
              {options.kinds?.[k] || KIND_LABELS[k]}
            </button>
          ))}
        </div>
        <FieldError id={`${fid('kind')}-error`} text={errs.kind} />
      </fieldset>
      {person && payHidden && (KIND_FIELDS[kind] || []).includes('pay') && (
        <p className="text-sm text-slate-600" data-testid="jc-pay-by-hr">Pay HR sets the new pay when they approve.</p>
      )}
      {person ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {fields.map((f) => (
            <div key={f}>
              <label htmlFor={fid(f)} className={`label ${['monthly_salary'].includes(f) ? 'label-req' : ''}`}>{label(f)}</label>
              {f === 'designation' || f === 'department' ? (
                <>
                  <input {...input(f, { maxLength: 100, list: f === 'department' ? 'jc-departments' : undefined })} data-testid={`jc-${f}`} />
                  {f === 'department' && <datalist id="jc-departments">{(options.departments || []).map((d) => <option key={d} value={d} />)}</datalist>}
                </>
              ) : f === 'pay_basis' ? (
                <select {...input(f)} data-testid="jc-pay_basis">
                  {['monthly', 'daily', 'hourly'].map((b) => <option key={b} value={b}>{b[0].toUpperCase() + b.slice(1)}</option>)}
                </select>
              ) : f === 'monthly_salary' || f === 'pay_rate' ? (
                <input {...input(f, { type: 'number', inputMode: 'decimal', min: 0, max: 100000000, step: '0.01', dir: 'ltr' })} data-testid={`jc-${f}`} />
              ) : (
                <select {...input(f)} data-testid={`jc-${f}`}>
                  <option value="">{f === 'reporting_manager_id' ? 'No manager' : f === 'grade_id' ? 'No grade' : '—'}</option>
                  {((f === 'location_id' ? options.locations : f === 'division_id' ? options.divisions : f === 'grade_id' ? options.grades : (options.managers || []).filter((m) => m.id !== person.id)) || [])
                    .map((o) => <option key={o.id} value={o.id}>{o.name}{f === 'grade_id' ? ` (${fmtPay(o.min_pay, o.currency)} – ${fmtPay(o.max_pay, o.currency)})` : ''}</option>)}
                </select>
              )}
              {['monthly_salary', 'pay_rate'].includes(f) && person[f] != null && (
                <p className="text-xs text-slate-500 mt-1">Now {fmtPay(person[f], grade?.currency)}</p>
              )}
              <FieldError id={`${fid(f)}-error`} text={errs[f]} />
            </div>
          ))}
        </div>
      ) : (
        <p className="text-sm text-slate-500">Choose the person: their details now fill the form.</p>
      )}
      {grade && monthly != null && fields.some((f) => ['grade_id', 'monthly_salary', 'pay_rate'].includes(f)) && (
        <p className={`text-xs ${outside ? 'text-amber-800' : 'text-slate-600'}`} data-testid="jc-band">
          {grade.name}: {fmtPay(grade.min_pay, grade.currency)} – {fmtPay(grade.max_pay, grade.currency)} a month · compa-ratio {fmtCompa(compa)}
          {outside && ' · outside the band (allowed, HR sees a warning)'}
        </p>
      )}
      <div>
        <label htmlFor={fid('reason')} className="label">Why <span className="font-normal text-slate-400">(optional; HR sees it)</span></label>
        <textarea id={fid('reason')} rows={2} maxLength={500} className="input" value={reason} disabled={busy} data-testid="jc-reason"
          onChange={(e) => { setReason(e.target.value); setErrs((x) => ({ ...x, reason: '' })) }} placeholder="e.g. Leads line 2 since June" {...errProps(fid('reason'), errs.reason)} />
        <FieldError id={`${fid('reason')}-error`} text={errs.reason} />
      </div>
      <FormError text={formErr || errs.after} testid="jc-form-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}>Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="jc-send">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {busy ? 'Sending…' : 'Send to HR'}
        </button>
      </div>
    </form>
  )
}

function Reject({ c, onDone }) {
  const refresh = useJobRefresh()
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const id = `jc-reason-${c.id}`
  const save = useMutation({
    mutationFn: () => api.post(`/api/job-changes/${c.id}/reject`, { reason: reason.trim() }).then((x) => x.data),
    onSuccess: () => { toast.success('Not approved. The proposer sees your reason.'); refresh(); onDone() },
    onError: (e) => {
      const x = splitErrors(e, ['reason'], 'Could not reject it')
      setErr(x.fields.reason || x.text)
      toast.error(x.toast)
      setTimeout(() => document.getElementById(id)?.focus(), 0)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (reason.trim().length < 3) { setErr('Say why, so it can be proposed again correctly'); document.getElementById(id)?.focus(); return }
    save.mutate()
  }
  return (
    <form onSubmit={submit} noValidate className="space-y-2" data-testid={`jc-reject-form-${c.id}`}>
      <label htmlFor={id} className="label label-req">Why not?</label>
      <input id={id} className="input min-h-11 sm:min-h-0" value={reason} maxLength={300} disabled={save.isPending} autoFocus
        onChange={(e) => { setReason(e.target.value); setErr('') }} placeholder="e.g. Not in this year's budget" {...errProps(id, err)} />
      <FieldError id={`${id}-error`} text={err} />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone} disabled={save.isPending}>Back</button>
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid={`jc-reject-yes-${c.id}`}>
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Reject
        </button>
      </div>
    </form>
  )
}

export function ChangeCard({ c }) {
  const refresh = useJobRefresh()
  const [rejecting, setRejecting] = useState(false)
  const e = c.employee || {}
  const act = useMutation({
    mutationFn: (what) => api.post(`/api/job-changes/${c.id}/${what}`).then((x) => x.data),
    onSuccess: (r, what) => {
      toast.success(what === 'cancel' ? 'Cancelled' : r.status === 'applied' ? `In effect for ${e.name || 'them'}` : `Approved: in effect from ${fmtDay(r.effective_date)}`)
      refresh()
    },
    onError: (err) => toast.error(splitErrors(err, [], 'Could not do that').toast),
  })
  return (
    <li className="card p-4 space-y-3" data-testid={`jc-row-${c.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 flex flex-wrap items-center gap-2">
            <KindChip kind={c.kind} label={c.kind_label} />
            {e.id ? <Link to={`/employees/${e.id}`} className="text-brand-700 hover:underline break-words">{e.name}</Link> : null}
            {e.employee_code && <span className="font-mono text-xs text-slate-500" dir="ltr">#{e.employee_code}</span>}
          </p>
          <p className="text-xs text-slate-500 mt-0.5">
            from <span className="font-medium text-slate-700">{fmtDay(c.effective_date)}</span>
            {c.proposed_by?.name ? ` · proposed by ${c.proposed_by.name}` : ''}{c.decided_by?.name && c.status !== 'pending' ? ` · decided by ${c.decided_by.name}` : ''}
          </p>
        </div>
        <ChangeStatus status={c.status} testid={`jc-status-${c.id}`} />
      </div>
      <ChangeLines changes={c.changes} testid={`jc-changes-${c.id}`} />
      <Warnings items={c.warnings} testid={`jc-warn-${c.id}`} />
      {c.reason && <p className="text-xs text-slate-600 break-words">Why: {c.reason}</p>}
      {c.reject_reason && <p className="text-xs text-red-700 break-words">Not approved: {c.reject_reason}</p>}
      {c.arrears_total > 0 && (
        <p className="text-xs text-slate-700" data-testid={`jc-arrears-${c.id}`}>
          Salary arrears {fmtPay(c.arrears_total, c.currency)} for months already paid
          {c.arrears_paid ? ` · in the ${c.arrears_paid} payroll` : ' · with the next payroll'}
        </p>
      )}
      {c.letter_document_id && (
        <p className="text-xs text-slate-600 flex items-center gap-1.5"><FileText size={13} aria-hidden="true" /> Letter signed and in their documents</p>
      )}
      {rejecting ? <Reject c={c} onDone={() => setRejecting(false)} /> : (c.can_approve || c.can_cancel) && (
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          {c.can_cancel && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => act.mutate('cancel')} disabled={act.isPending}
              data-testid={`jc-cancel-${c.id}`}>
              <Ban size={15} aria-hidden="true" /> Cancel
            </button>
          )}
          {c.can_approve && (
            <>
              <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 justify-center" onClick={() => setRejecting(true)}
                disabled={act.isPending} data-testid={`jc-reject-${c.id}`} aria-label={`Reject the ${c.kind_label?.toLowerCase()} of ${e.name || ''}`}>
                <XCircle size={15} aria-hidden="true" /> Reject
              </button>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => act.mutate('approve')} disabled={act.isPending}
                data-testid={`jc-approve-${c.id}`} aria-label={`Approve the ${c.kind_label?.toLowerCase()} of ${e.name || ''}`}>
                {act.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} Approve
              </button>
            </>
          )}
        </div>
      )}
    </li>
  )
}

const TABS = [['pending', 'To Approve'], ['approved', 'Coming Up'], ['done', 'Done']]

export default function JobChanges() {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'pending'
  const forEmployee = params.get('employee')
  const [proposing, setProposing] = useState(!!forEmployee)
  const options = useJobOptions()
  const q = useQuery({
    queryKey: ['job-changes', tab],
    queryFn: () => api.get('/api/job-changes', { params: { status: tab === 'done' ? 'all' : tab } }).then((r) => r.data),
  })
  const rows = useMemo(() => (q.data || []).filter((c) => (tab === 'done' ? ['applied', 'rejected', 'cancelled'].includes(c.status) : c.status === tab)), [q.data, tab])
  return (
    <div className="space-y-4 max-w-4xl" data-testid="jobchanges-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex items-center gap-2"><Briefcase size={22} className="text-brand-600" aria-hidden="true" /> Job Changes</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {hr ? 'Promotions, transfers and pay changes from a date. Approving applies it on its day; payroll pays the new pay from then.'
              : 'Propose a promotion, transfer or pay change for your team. HR approves it.'}
          </p>
        </div>
        {!proposing && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setProposing(true)} data-testid="jc-new">
            <Plus size={16} aria-hidden="true" /> Propose a Change
          </button>
        )}
      </div>
      {proposing && (options.isLoading ? <LoadingSpinner /> : options.isError ? (
        <LoadError error={options.error} onRetry={options.refetch} retrying={options.isFetching} fallback="Could not load the form" testId="jc-options-error" />
      ) : (
        <ProposeForm options={options.data} initialEmployee={forEmployee}
          onDone={(r) => {
            setProposing(false)
            if (forEmployee || (r && tab !== 'pending')) setParams({}, { replace: true })
          }} />
      ))}
      <div className="flex border-b border-slate-200 overflow-x-auto whitespace-nowrap" role="tablist" aria-label="Job changes">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`jc-tab-${key}`}
            onClick={() => setParams(key === 'pending' ? {} : { tab: key }, { replace: true })}
            className={`px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            {label}
          </button>
        ))}
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the job changes" testId="jc-load-error" />
      ) : !rows.length ? (
        <div className="card">
          <EmptyState icon={CheckCircle2} testid="jc-empty"
            title={tab === 'pending' ? 'Nothing Waiting' : tab === 'approved' ? 'Nothing Dated Later' : 'Nothing Yet'}
            text={`${tab === 'pending' ? 'Proposed changes wait here for HR. ' : ''}Each person's history is on their employee page.`}
            action={!proposing && tab === 'pending' ? <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setProposing(true)}><Plus size={15} aria-hidden="true" /> Propose a Change</button> : null} />
        </div>
      ) : (
        <ul className="space-y-3" data-testid="jc-list">{rows.map((c) => <ChangeCard key={c.id} c={c} />)}</ul>
      )}
    </div>
  )
}
