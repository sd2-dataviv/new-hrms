/* Roadmap 21: bring back someone who left (Exits → a completed exit, and Employees → an exited person).
 * The same record comes back with a new joining day: payroll, attendance and leave start from it; the
 * old last working day is cleared; a "set your password" link goes to their email (or a temporary
 * password is shown for someone without one); HR is reminded to enrol their face again. */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, UserPlus, Copy, AlertTriangle, CheckCircle2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorCode, errorText, fieldErrors } from '../services/errors'

const localToday = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const REFRESH = [['employees'], ['exits'], ['exit'], ['inbox'], ['inbox-count']]

export default function RehireForm({ employee, onDone }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [f, setF] = useState(() => ({
    join_date: localToday(), location_id: employee.location_id ? String(employee.location_id) : '',
    designation: employee.designation || '', probation: true, employee_code: employee.employee_code || '',
  }))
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
      const fe = fieldErrors(e)
      setErrors(Object.keys(fe).length ? fe : { form: errorText(e, 'Could not rehire') })
    },
  })
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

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
            <button type="button" className="btn-secondary" onClick={() => copy(inv.url)}><Copy size={14} /> Copy link</button>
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
      onSubmit={(e) => { e.preventDefault(); save.mutate(false) }}>
      <p className="text-sm font-medium text-slate-900">Rehire {employee.name}</p>
      <p className="text-xs text-slate-500">The same record comes back. Payroll, attendance and leave start from the new joining day; the old exit and payslips stay in the history.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="rh-joined">New joining day *</label>
          <input id="rh-joined" type="date" className="input" required value={f.join_date} onChange={set('join_date')} />
          {errors.join_date && <p className="text-xs text-red-600 mt-1" role="alert">{errors.join_date}</p>}
        </div>
        <div>
          <label className="label" htmlFor="rh-site">Site</label>
          <select id="rh-site" className="input" value={f.location_id} onChange={set('location_id')}>
            <option value="">The site they had</option>
            {locations.filter((l) => l.is_active).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
          {errors.location_id && <p className="text-xs text-red-600 mt-1" role="alert">{errors.location_id}</p>}
        </div>
        <div>
          <label className="label" htmlFor="rh-desig">Designation</label>
          <input id="rh-desig" className="input" maxLength={100} value={f.designation} onChange={set('designation')} />
        </div>
        <div>
          <label className="label" htmlFor="rh-code">Employee code</label>
          <input id="rh-code" className="input font-mono" maxLength={30} value={f.employee_code} onChange={set('employee_code')} />
          {errors.employee_code && <p className="text-xs text-red-600 mt-1" role="alert">{errors.employee_code}</p>}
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
              Rehire anyway</button></div>
        </div>
      )}
      {errors.form && <p className="text-sm text-red-600" role="alert">{errors.form}</p>}
      <div className="flex justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={() => setOpen(false)}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={save.isPending || !f.join_date} data-testid="rehire-save">
          {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Rehire</button>
      </div>
    </form>
  )
}
