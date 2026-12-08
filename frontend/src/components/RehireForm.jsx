/* Roadmap 21: bring back someone who left (Exits → a completed exit, and Employees → an exited person).
 * The same record comes back with a new joining day: payroll, attendance and leave start from it; the
 * old last working day is cleared; a "set your password" link goes to their email (or a temporary
 * password is shown for someone without one); HR is reminded to enrol their face again. */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, UserPlus, Copy, AlertTriangle, CheckCircle2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorCode, errorText } from '../services/errors'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../services/validate'
import { FieldError } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'

const localToday = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const REFRESH = [['employees'], ['exits'], ['exit'], ['inbox'], ['inbox-count']]
// As the server (routers/exits.py RehireIn): only lengths; a blank day means today
const RULES = { designation: { max: 100 }, employee_code: { max: 30 } }
const SHOWN = ['join_date', 'location_id', 'designation', 'employee_code']

export default function RehireForm({ employee, onDone }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const start = () => ({
    join_date: localToday(), location_id: employee.location_id ? String(employee.location_id) : '',
    designation: employee.designation || '', probation: true, employee_code: employee.employee_code || '',
  })
  const [f, setF] = useState(start)
  const [errors, setErrors] = useState({})
  const [confirmText, setConfirmText] = useState('')     // after absconding / termination
  const [done, setDone] = useState(null)
  const { data: locations = [] } = useQuery({
    queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data), enabled: open,
  })
  const save = useMutation({
    mutationFn: (confirm) => api.post(`/api/exits/rehire/${employee.id}`, {
      join_date: f.join_date || null,
      location_id: f.location_id ? Number(f.location_id) : null,
      designation: f.designation.trim() || null,
      probation: f.probation,
      employee_code: f.employee_code.trim() || null,
      confirm: !!confirm,
    }).then((r) => r.data),
    onSuccess: (out) => {
      REFRESH.forEach((k) => qc.invalidateQueries({ queryKey: k }))
      setDone(out); setConfirmText(''); setErrors({})
      toast.success(`${employee.name} is back`)
    },
    onError: (e) => {
      if (errorCode(e) === 'rehire_confirm') { setConfirmText(errorText(e, 'Confirm to rehire')); return }
      const r = splitErrors(e, SHOWN, 'Could not rehire')
      setErrors({ ...r.fields, form: r.text || undefined })
      focusFirstError()
    },
  })
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }); setErrors((x) => ({ ...x, [k]: undefined, form: undefined })) }
  const cancel = () => { if (confirmDiscard(JSON.stringify(f) !== JSON.stringify(start()))) { setOpen(false); setErrors({}); setConfirmText('') } }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, RULES)
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate(false)
  }

  if (done) {
    const inv = done.invite
    const copy = async (text) => {
      try { await navigator.clipboard.writeText(text); toast.success('Copied') } catch { toast.error('Copy failed: select it') }
    }
    return (
      <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 space-y-2 text-sm" data-testid="rehire-done">
        <p className="flex items-center gap-2 font-medium text-emerald-800"><CheckCircle2 size={16} aria-hidden="true" />
          {employee.name} is back from {done.join_date} ({done.employment_status === 'probation' ? 'on probation' : 'confirmed'}).</p>
        {done.warning && <p className="text-amber-800">{done.warning}</p>}
        {inv?.emailed && <p className="text-slate-700">We emailed them a link to set a new password (2 days).</p>}
        {inv && !inv.emailed && inv.url && (
          <>
            <p className="text-amber-800">Email is not set up: share this link privately (once, 2 days).</p>
            <div className="rounded border border-slate-200 bg-white p-2 font-mono text-xs break-all select-all">{inv.url}</div>
            <button type="button" className="btn-secondary" onClick={() => copy(inv.url)}><Copy size={14} /> Copy Link</button>
          </>
        )}
        {done.temp_password && (
          <>
            <p className="text-slate-700">No email: give them this temporary password (shown once). They change it at sign-in.</p>
            <div className="rounded border border-slate-200 bg-white p-2 font-mono text-sm select-all">{done.temp_password}</div>
          </>
        )}
        <p className="text-slate-600">Their face was removed when they left: enrol it again on Face Attendance.</p>
        {onDone && <button type="button" className="btn-primary" onClick={onDone}>Done</button>}
      </div>
    )
  }

  if (!open) {
    return (
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(true)} data-testid="rehire-open">
        <UserPlus size={15} aria-hidden="true" /> Rehire…
      </button>
    )
  }

  return (
    <form className="rounded-lg border border-slate-300 bg-slate-50 p-3 space-y-3" data-testid="rehire-form" noValidate
      onSubmit={submit}>
      <p className="text-sm font-medium text-slate-900">Rehire {employee.name}</p>
      <p className="text-xs text-slate-500">The same record comes back. Payroll, attendance and leave start from the new joining day; the old exit and payslips stay in the history.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="rh-joined">New joining day</label>
          <input id="rh-joined" type="date" className="input" value={f.join_date} onChange={set('join_date')} aria-describedby="rh-joined-hint" {...invalidProps('rh-joined', errors.join_date)} />
          <p id="rh-joined-hint" className="text-xs text-slate-500 mt-1">Blank: today.</p>
          <FieldError id="rh-joined-error" text={errors.join_date} />
        </div>
        <div>
          <label className="label" htmlFor="rh-site">Site</label>
          <select id="rh-site" className="input" value={f.location_id} onChange={set('location_id')} {...invalidProps('rh-site', errors.location_id)}>
            <option value="">The site they had</option>
            {locations.filter((l) => l.is_active).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
          <FieldError id="rh-site-error" text={errors.location_id} />
        </div>
        <div>
          <label className="label" htmlFor="rh-desig">Designation</label>
          <input id="rh-desig" className="input" maxLength={100} value={f.designation} onChange={set('designation')} {...invalidProps('rh-desig', errors.designation)} />
          <FieldError id="rh-desig-error" text={errors.designation} />
        </div>
        <div>
          <label className="label" htmlFor="rh-code">Employee code</label>
          <input id="rh-code" className="input font-mono" maxLength={30} value={f.employee_code} onChange={set('employee_code')} {...invalidProps('rh-code', errors.employee_code)} />
          <FieldError id="rh-code-error" text={errors.employee_code} />
        </div>
      </div>
      <label className="flex min-h-11 items-start gap-2.5 text-sm">
        <input type="checkbox" className="mt-0.5 h-5 w-5" checked={f.probation} onChange={set('probation')} />
        <span>Probation again<span className="block text-xs text-slate-500">From the new joining day, as the company's probation policy says.</span></span>
      </label>
      <p className="text-xs text-slate-500">Pay stays as it was; change it after with a pay revision. Leave starts fresh for this year.</p>
      {confirmText && (
        <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" role="alert">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          <div className="space-y-2"><p>{confirmText}</p>
            <button type="button" className="btn-primary" disabled={save.isPending} onClick={() => save.mutate(true)} data-testid="rehire-confirm">
              Rehire Anyway</button></div>
        </div>
      )}
      <FormError text={errors.form} />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={cancel}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="rehire-save">
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Rehiring…' : 'Rehire'}</button>
      </div>
    </form>
  )
}
