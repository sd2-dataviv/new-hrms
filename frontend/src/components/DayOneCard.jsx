/* Phase 11 D: Day 1 on a joiner's page (HR).
 *
 * Ready: the day they become an employee (by itself at 00:05 site time), what Hire
 * now would do (the code, anything still missing), Hire now (confirmed first) and
 * Postpone (a new day and a reason; the journey moves with it).
 * Hired: the employee, the login sheet (once) and the follow-ups that need a hand.
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CalendarClock, CheckCircle2, Download, Loader2, UserCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { fmtDay, FieldError, errProps } from './journeyCommon'
import { focusFirstError, isoDaysFromToday } from '../services/validate'
import { splitErrors, FormError } from './expenseCommon'

const todayIso = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

async function downloadSheet(batchId) {
  try {
    const r = await api.get(`/api/imports/batches/${batchId}/credentials.xlsx`, { responseType: 'blob' })
    const url = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = url
    a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || 'login-sheet.xlsx'
    a.click()
    URL.revokeObjectURL(url)
    return null
  } catch (e) {
    if (e?.response?.status === 410) return 'The login sheet was already downloaded once. Reset the password on Employees if it is lost.'
    return errorText(e, 'Could not download the login sheet')
  }
}

function Postpone({ c, onDone }) {
  const qc = useQueryClient()
  const [day, setDay] = useState('')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/postpone`, { joining_date: day, reason: reason.trim() }).then((r) => r.data),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
      qc.invalidateQueries({ queryKey: ['candidates'] })
      qc.invalidateQueries({ queryKey: ['hire-check', c.id] })
      toast.success(`Joining day moved to ${fmtDay(d.joining_date)}`)
      onDone()
    },
    onError: (e) => {
      const r = splitErrors(e, ['joining_date', 'reason'], 'Could not move the day')
      setErrors({ ...r.fields, form: r.text || undefined })
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!day) errs.joining_date = 'Choose the new joining day.'
    else if (day < todayIso()) errs.joining_date = 'Choose today or a later day.'
    else if (day > isoDaysFromToday(366)) errs.joining_date = 'Choose a day within the next year.'
    else if (day === c.joining_date) errs.joining_date = 'That is already the joining day.'
    if (!reason.trim()) errs.reason = 'Say why the day moves.'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  return (
    <form onSubmit={submit} noValidate className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" data-testid="d1-postpone-form">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="d1-day" className="label label-req">New joining day</label>
          <input id="d1-day" type="date" className="input min-h-11 sm:min-h-0" min={todayIso()} max={isoDaysFromToday(366)} value={day}
            onChange={(e) => { setDay(e.target.value); setErrors((x) => ({ ...x, joining_date: undefined, form: undefined })) }}
            {...errProps('d1-day', errors.joining_date)} />
          <FieldError id="d1-day-error" text={errors.joining_date} />
        </div>
        <div>
          <label htmlFor="d1-reason" className="label label-req">Why?</label>
          <input id="d1-reason" className="input min-h-11 sm:min-h-0" maxLength={300} value={reason} placeholder="e.g. Notice period at the old job"
            onChange={(e) => { setReason(e.target.value); setErrors((x) => ({ ...x, reason: undefined, form: undefined })) }}
            {...errProps('d1-reason', errors.reason)} />
          <FieldError id="d1-reason-error" text={errors.reason} />
        </div>
      </div>
      <p className="text-xs text-slate-500">The onboarding steps move with the day. Tell {c.name.split(' ')[0]} the new day yourself.</p>
      <FormError text={errors.form} />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onDone}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="d1-postpone-save">
          {save.isPending ? <><Loader2 size={15} className="animate-spin" aria-hidden="true" /> Saving…</> : 'Move the Day'}
        </button>
      </div>
    </form>
  )
}

function Hired({ c, result }) {
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [taken, setTaken] = useState(false)
  const get = async () => {
    setBusy(true)
    const problem = await downloadSheet(result.batch_id)
    setBusy(false)
    if (problem) { setErr(problem); toast.error(problem) } else { setErr(''); setTaken(true) }
  }
  return (
    <div className="space-y-3" data-testid="d1-hired">
      <p className="text-sm text-emerald-800 flex flex-wrap items-center gap-1.5">
        <CheckCircle2 size={16} aria-hidden="true" />
        {result?.name || c.name} is an employee{result?.employee_code ? <> (<span className="font-mono" dir="ltr">{result.employee_code}</span>)</> : ''}.
        <Link to={`/employees/${result?.employee_id || c.employee_id}`} className="inline-flex items-center min-h-11 sm:min-h-0 font-medium text-brand-700 hover:underline"
          data-testid="d1-open-employee">Open Their Page</Link>
      </p>
      {result?.batch_id && !taken && (
        <div className="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-sm text-amber-900 space-y-2">
          <p>Their temporary password is on a login sheet you can download <b>once</b>. Give it to them on Day 1; they change it at the first sign-in.</p>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={get} disabled={busy} data-testid="d1-sheet">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Download the Login Sheet
          </button>
        </div>
      )}
      {!result?.batch_id && (
        <p className="text-xs text-slate-500">The login sheet is under Employees → Bulk import → History (it can be downloaded once).</p>
      )}
      {err && <p className="text-sm text-red-700" role="alert">{err}</p>}
      {!!result?.followups?.length && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2" data-testid="d1-followups">
          <p className="text-sm font-medium text-red-800 flex items-center gap-1.5"><AlertTriangle size={15} aria-hidden="true" /> Needs a hand</p>
          <ul className="mt-1 space-y-1 text-sm text-red-900 list-disc ps-5">
            {result.followups.map((f, i) => <li key={f.task_id || i}><b>{f.title}</b>{f.help ? `: ${f.help}` : ''}</li>)}
          </ul>
          {result.journey_id && <Link to={`/journeys/${result.journey_id}`} className="text-sm font-medium text-brand-700 hover:underline">Open the Journey</Link>}
        </div>
      )}
    </div>
  )
}

export default function DayOneCard({ c }) {
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState(false)
  const [moving, setMoving] = useState(false)
  const [result, setResult] = useState(null)
  const [err, setErr] = useState('')
  const open = ['accepted', 'preboarding', 'ready'].includes(c.status)
  const check = useQuery({
    queryKey: ['hire-check', c.id],
    queryFn: () => api.get(`/api/candidates/${c.id}/hire-check`).then((r) => r.data),
    enabled: open,
  })
  const hire = useMutation({
    mutationFn: () => api.post(`/api/candidates/${c.id}/hire`).then((r) => r.data),
    onSuccess: (d) => {
      setResult(d)
      setConfirm(false)
      setErr('')
      qc.invalidateQueries({ queryKey: ['candidate', String(c.id)] })
      qc.invalidateQueries({ queryKey: ['candidates'] })
      toast.success(`${d.name} is hired (${d.employee_code})`)
    },
    onError: (e) => { setErr(errorText(e, 'Could not hire')); setConfirm(false) },
  })
  if (!open && c.status !== 'hired' && !result) return null
  const first = String(c.name || '').split(' ')[0] || 'them'
  const k = check.data
  const isToday = c.joining_date === todayIso()
  const early = c.joining_date && c.joining_date > todayIso()

  return (
    <section className="card p-4 space-y-3" aria-labelledby="d1-title" data-testid="d1-card">
      <h2 id="d1-title" className="section-title mb-0 flex items-center gap-2"><UserCheck size={16} className="text-brand-600" aria-hidden="true" /> Day 1</h2>
      {c.status === 'hired' || result ? <Hired c={c} result={result} /> : (
        <>
          <p className="text-sm text-slate-700 flex flex-wrap items-center gap-1.5">
            <CalendarClock size={15} className="text-slate-400" aria-hidden="true" />
            Joins <b>{c.joining_date ? fmtDay(c.joining_date) : '—'}</b>
            {c.status === 'ready'
              ? <span className="text-slate-500">· becomes an employee by itself at 00:05 site time that day</span>
              : <span className="text-slate-500">· hired on that day once pre-boarding is complete</span>}
          </p>
          {check.isLoading && <p className="text-sm text-slate-500 flex items-center gap-1.5"><Loader2 size={14} className="animate-spin" aria-hidden="true" /> Checking…</p>}
          {check.isError && <p className="text-sm text-red-700" role="alert">{errorText(check.error, 'Could not check the hire')}</p>}
          {k && (
            <div className="text-sm space-y-1.5" data-testid="d1-check">
              {k.code && <p className="text-slate-600">Employee code: <span className="font-mono text-slate-900" dir="ltr">{k.code}</span></p>}
              {!!k.todo?.length && (
                <div>
                  <p className="text-slate-600">Still to do before Day 1:</p>
                  <ul className="list-disc ps-5 text-slate-700">{k.todo.map((t) => <li key={t}>{t}</li>)}</ul>
                </div>
              )}
              {!!k.problems?.length && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-red-900" role="alert" data-testid="d1-problems">
                  <p className="font-medium">The hire would be refused:</p>
                  <ul className="list-disc ps-5">{k.problems.map((t) => <li key={t}>{t}</li>)}</ul>
                  {(k.code_series_link || k.problems.some((t) => /code series/i.test(t))) && (
                    <Link to={k.code_series_link || '/organisation?tab=entities'} className="mt-1 inline-flex min-h-11 sm:min-h-0 items-center font-medium text-brand-700 hover:underline"
                      data-testid="d1-setup-codes">Set Up the Employee Codes</Link>
                  )}
                </div>
              )}
              {!!k.fill_in_later?.length && (
                <p className="text-slate-600">Filled in after the hire (a task for HR): {k.fill_in_later.join(', ')}</p>
              )}
            </div>
          )}
          {err && <p className="text-sm text-red-700" role="alert" data-testid="d1-error">{err}</p>}
          {moving ? <Postpone c={c} onDone={() => setMoving(false)} /> : confirm ? (
            <div className="rounded-lg border border-brand-200 bg-brand-50 p-3 space-y-2" data-testid="d1-confirm">
              <p className="text-sm text-brand-900">
                Make {first} an employee now{early ? <>, joining <b>today</b> instead of {fmtDay(c.joining_date)}</> : ''}? Their login, code and
                onboarding steps start at once, and payroll counts from {early || isToday ? 'today' : fmtDay(c.joining_date)}.
              </p>
              <div className="flex flex-col-reverse sm:flex-row gap-2">
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setConfirm(false)}>Not Yet</button>
                <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={hire.isPending}
                  onClick={() => hire.mutate()} data-testid="d1-hire-confirm">
                  {hire.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Yes, Hire {first}
                </button>
              </div>
            </div>
          ) : (
            <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2">
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={!k?.can_hire}
                onClick={() => { setErr(''); setConfirm(true) }} data-testid="d1-hire" aria-describedby={!k?.can_hire ? 'd1-hire-why' : undefined}>
                <UserCheck size={15} aria-hidden="true" /> Hire Now
              </button>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setMoving(true)} data-testid="d1-postpone">
                <CalendarClock size={15} aria-hidden="true" /> Postpone
              </button>
              {k && !k.can_hire && (
                <p id="d1-hire-why" className="text-xs text-slate-500 self-center">
                  {c.status !== 'ready' ? 'Hire Now opens once everything above is done.' : 'Fix the problems above first.'}
                </p>
              )}
            </div>
          )}
        </>
      )}
    </section>
  )
}
