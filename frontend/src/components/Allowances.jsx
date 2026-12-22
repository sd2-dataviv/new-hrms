import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Coins, Loader2, Plus, Trash2, Plane } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { money } from '../services/money'
import { errorText } from '../services/errors'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'

// routers/gulf.py AllowanceIn: an amount over 0 and a start date
const RULES = { amount: { required: true, label: 'Amount', number: true, minNum: 0.01 }, effective_from: { required: true, label: 'From' } }

const KINDS = [['housing', 'Housing'], ['transport', 'Transport'], ['food', 'Food'], ['other', 'Other allowance'], ['air_ticket', 'Annual air ticket']]
const today = () => new Date().toLocaleDateString('en-CA')

/* Contract allowances (Phase 6 C, Gulf): monthly, paid by day like the basic;
 * the annual air ticket accrues 1/12 a month until HR records it given. */
export default function Allowances({ employeeId }) {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const qc = useQueryClient()
  const [form, setForm] = useState({ kind: 'housing', amount: '', effective_from: today() })
  const [errors, setErrors] = useState({})
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const { data } = useQuery({ queryKey: ['allowances', employeeId], queryFn: () => api.get(`/api/gulf/employees/${employeeId}/allowances`).then((r) => r.data) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['allowances', employeeId] })
  const add = useMutation({
    mutationFn: (b) => api.post(`/api/gulf/employees/${employeeId}/allowances`, b).then((r) => r.data),
    onSuccess: (a) => { refresh(); toast.success(`${a.label} saved`); setForm({ ...form, amount: '' }) },
    onError: (e) => toast.error(errorText(e, 'Could not save the allowance')),
  })
  const del = useMutation({ mutationFn: (id) => api.delete(`/api/gulf/allowances/${id}`), onSuccess: refresh, onError: (e) => toast.error(errorText(e, 'Could not delete the allowance')) })
  const ticket = useMutation({
    mutationFn: () => api.post(`/api/gulf/employees/${employeeId}/air-ticket`, { date: today() }).then((r) => r.data),
    onSuccess: (t) => { refresh(); toast.success(`Air ticket recorded (${money(t.amount, data?.currency)})`) },
    onError: (e) => toast.error(errorText(e, 'Could not record the air ticket')),
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, RULES)
    if (errs.amount === '0.01 or more') errs.amount = 'More than 0'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    add.mutate({ kind: form.kind, amount: Number(form.amount), effective_from: form.effective_from })
  }
  if (!data || (!data.gulf && !data.rows.length)) return null        // India staff: HRA, not allowances
  const cur = data.currency
  return (
    <div className="card p-5 space-y-3" data-testid="allowances">
      <h2 className="text-base font-semibold text-slate-800 flex items-center gap-2"><Coins size={17} className="text-brand-600" aria-hidden="true" /> Allowances</h2>
      {data.rows.length === 0 ? <p className="text-sm text-slate-400">No allowances yet.</p> : (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.rows.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-3 py-2">
              <span className="flex-1 min-w-0 [overflow-wrap:anywhere]"><span className="font-medium">{a.label}</span> <span className="text-xs text-slate-400">from {a.effective_from}{a.effective_to ? ` to ${a.effective_to}` : ''}</span></span>
              <span className="font-medium">{money(a.amount, cur)}{a.kind === 'air_ticket' ? ' a year' : ' a month'}</span>
              {isHR && <button className="p-1 text-slate-400 hover:text-red-600" aria-label={`Delete ${a.label}`} onClick={() => del.mutate(a.id)}><Trash2 size={14} /></button>}
            </li>
          ))}
        </ul>
      )}
      {data.air_ticket.detail && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-800" data-testid="air-ticket">
          <Plane size={15} /> Air ticket accrued: <strong>{money(data.air_ticket.accrued, cur)}</strong>
          <span className="text-xs">({data.air_ticket.detail})</span>
          {isHR && <button className="btn-secondary text-xs ms-auto" onClick={() => ticket.mutate()} disabled={ticket.isPending}>{ticket.isPending ? 'Saving…' : 'Ticket Given Today'}</button>}
        </div>
      )}
      {isHR && (
        <form className="grid gap-2 sm:grid-cols-[1.4fr_1fr_1fr_auto] items-end" data-testid="allowance-form" noValidate onSubmit={submit}>
          <div><label className="label label-req" htmlFor="al-kind">Allowance</label>
            <select id="al-kind" className="input" value={form.kind} onChange={(e) => set('kind', e.target.value)}>
              {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
          <div><label className="label label-req" htmlFor="al-amount">{form.kind === 'air_ticket' ? 'A year' : 'A month'} ({cur})</label>
            <input id="al-amount" type="number" min="0.01" step="0.01" inputMode="decimal" className="input" required value={form.amount}
              onChange={(e) => set('amount', e.target.value)} {...invalidProps('al-amount', errors.amount)} />
            {errors.amount && <p id="al-amount-error" className="field-error" role="alert">{errors.amount}</p>}</div>
          <div><label className="label label-req" htmlFor="al-from">From</label>
            <input id="al-from" type="date" className="input" required value={form.effective_from}
              onChange={(e) => set('effective_from', e.target.value)} {...invalidProps('al-from', errors.effective_from)} />
            {errors.effective_from && <p id="al-from-error" className="field-error" role="alert">{errors.effective_from}</p>}</div>
          <button className="btn-primary" disabled={add.isPending}>{add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {add.isPending ? 'Saving…' : 'Add'}</button>
          <p className="sm:col-span-4 text-xs text-slate-400">A new amount from a later date replaces the old one from then. Allowances are paid by day like the basic.</p>
        </form>
      )}
    </div>
  )
}
