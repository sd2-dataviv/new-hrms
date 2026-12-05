import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Trash2, Pencil, Loader2, Info, Lock } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { splitErrors, FormError } from './expenseCommon'
import { SourceChip, signed } from './MonthlyInputs'

/* Roadmap 26 G: one person's one-time pay inputs for a month (the One employee tab). */

const KINDS = [
  ['e:bonus', 'Bonus'], ['e:incentive', 'Incentive'], ['e:other', 'Other earning'],
  ['d:fine', 'Fine'], ['d:damage', 'Damage'], ['d:uniform', 'Uniform'], ['d:canteen', 'Canteen'], ['d:other', 'Other deduction'],
]
const AGAIN = 'Compute again to see it on the payslip'
const EMPTY = { kind: 'e:bonus', amount: '', label: '', note: '' }

export default function PersonInputs({ employeeId, year, month, currency }) {
  const qc = useQueryClient()
  const key = ['pay-inputs-person', String(employeeId), Number(year), Number(month)]
  const q = useQuery({
    queryKey: key, enabled: !!employeeId && Number(year) >= 2000 && Number(month) >= 1,
    queryFn: () => api.get(`/api/payroll/inputs/employee/${employeeId}`, { params: { year, month } }).then((r) => r.data),
  })
  const [add, setAdd] = useState(EMPTY)
  const [addErr, setAddErr] = useState({ fields: {}, text: '' })
  const [days, setDays] = useState({ days: '', reason: '' })
  const [daysErr, setDaysErr] = useState({ fields: {}, text: '' })
  const [edit, setEdit] = useState(null)
  const [editErr, setEditErr] = useState({ fields: {}, text: '' })
  const [changed, setChanged] = useState(false)
  const fmt = (n) => (currency ? money(Number(n) || 0, currency) : (Number(n) || 0).toLocaleString(undefined, { maximumFractionDigits: 3 }))

  const done = (msg) => {
    for (const k of [['pay-inputs-person'], ['pay-inputs'], ['deductions']]) qc.invalidateQueries({ queryKey: k })
    setChanged(true)
    toast.success(`${msg}. ${AGAIN}`)
  }
  const failed = (set, shown, fallback) => (e) => { const s = splitErrors(e, shown, fallback); set(s); toast.error(s.toast) }

  const addM = useMutation({
    mutationFn: ({ kind, amount, label, note }) => {
      const [side, k] = kind.split(':')
      return side === 'e'
        ? api.post(`/api/payroll/inputs/employee/${employeeId}`, { year: Number(year), month: Number(month), kind: k, amount: Number(amount), label: label || null, note: note || null })
        : api.post('/api/compliance/deductions', { employee_id: Number(employeeId), year: Number(year), month: Number(month), kind: k, amount: Number(amount), note: note || null })
    },
    onSuccess: () => { setAdd({ ...EMPTY, kind: add.kind }); setAddErr({ fields: {}, text: '' }); done('Added') },
    onError: failed(setAddErr, ['amount', 'label', 'note'], 'Could not add the input'),
  })
  const editM = useMutation({
    mutationFn: ({ id, amount, label, note }) => api.put(`/api/payroll/inputs/item/${id}`, { amount: Number(amount), label: label || null, note: note || null }),
    onSuccess: () => { setEdit(null); setEditErr({ fields: {}, text: '' }); done('Saved') },
    onError: failed(setEditErr, ['amount', 'label', 'note'], 'Could not save the change'),
  })
  const removeM = useMutation({
    mutationFn: ({ id, deduction }) => api.delete(deduction ? `/api/compliance/deductions/${id}` : `/api/payroll/inputs/item/${id}`),
    onSuccess: () => done('Removed'),
    onError: failed(() => {}, [], 'Could not remove it'),
  })
  const daysM = useMutation({
    mutationFn: (b) => api.put(`/api/payroll/inputs/employee/${employeeId}/days`, { year: Number(year), month: Number(month), ...b }),
    onSuccess: (r) => { qc.setQueryData(key, r); setDays({ days: '', reason: '' }); setDaysErr({ fields: {}, text: '' }); done('Paid days saved') },
    onError: failed(setDaysErr, ['days', 'reason'], 'Could not save the paid days'),
  })

  if (!employeeId) return null
  if (q.isLoading) return <div className="card p-5"><LoadingSpinner /></div>
  if (q.isError) return <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load this month's inputs" testId="person-inputs-load-error" />
  const v = q.data
  const final = v.status === 'final'
  const busy = addM.isPending || editM.isPending || removeM.isPending || daysM.isPending
  const kindSide = add.kind.split(':')[0]
  const isOtherEarning = add.kind === 'e:other'
  const needsNote = add.kind === 'd:fine' || add.kind === 'd:damage'
  const fe = addErr.fields

  return (
    <div className="card p-5 space-y-4" data-testid="person-inputs">
      <div>
        <h2 className="text-base font-semibold text-slate-800">This month's inputs</h2>
        <p className="text-xs text-slate-500">{v.name}{v.code ? ` · ${v.code}` : ''}: one-time pay for {new Date(v.year, v.month - 1, 15).toLocaleString('en', { month: 'long' })} {v.year}, kept for every compute and Run payroll.</p>
      </div>
      {final && (
        <p className="flex items-start gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-800" data-testid="person-inputs-final">
          <Lock size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> This month's payslip is final: reopen it on Run payroll to change its inputs.
        </p>
      )}

      <fieldset disabled={final || busy} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wide mb-1">Earnings</p>
            {v.earnings.length === 0 && <p className="text-sm text-slate-400">None.</p>}
            <ul className="divide-y divide-slate-50 text-sm" data-testid="person-inputs-earnings">
              {v.earnings.map((x) => (edit?.id === x.id ? (
                <li key={x.id} className="py-2">
                  <form className="grid gap-2 sm:grid-cols-[1fr_1fr_auto] items-end" onSubmit={(e) => { e.preventDefault(); editM.mutate(edit) }}>
                    <div><label className="label" htmlFor={`ed-amount-${x.id}`}>Amount</label>
                      <input id={`ed-amount-${x.id}`} type="number" step="0.01" min="0" required className="input" value={edit.amount} onChange={(e) => setEdit({ ...edit, amount: e.target.value })} />
                      {editErr.fields.amount && <p className="text-xs text-red-600 mt-1">{editErr.fields.amount}</p>}</div>
                    <div><label className="label" htmlFor={`ed-label-${x.id}`}>{x.kind === 'other' ? 'What for (on the payslip)' : 'Label'}</label>
                      <input id={`ed-label-${x.id}`} className="input" maxLength={80} required={x.kind === 'other'} value={edit.label} onChange={(e) => setEdit({ ...edit, label: e.target.value })} />
                      {editErr.fields.label && <p className="text-xs text-red-600 mt-1">{editErr.fields.label}</p>}</div>
                    <div className="flex gap-1">
                      <button type="submit" className="btn-primary text-xs">Save</button>
                      <button type="button" className="btn-secondary text-xs" onClick={() => { setEdit(null); setEditErr({ fields: {}, text: '' }) }}>Cancel</button>
                    </div>
                    <div className="sm:col-span-3"><label className="label" htmlFor={`ed-note-${x.id}`}>Note</label>
                      <input id={`ed-note-${x.id}`} className="input" maxLength={300} value={edit.note} onChange={(e) => setEdit({ ...edit, note: e.target.value })} /></div>
                    <div className="sm:col-span-3"><FormError text={editErr.text} /></div>
                  </form>
                </li>
              ) : (
                <li key={x.id} className="flex flex-wrap items-center gap-2 py-1.5" data-testid={`person-input-${x.id}`}>
                  <span className="flex-1 min-w-0 break-words text-slate-700">{x.label}{x.note ? <span className="text-xs text-slate-500"> · {x.note}</span> : null}</span>
                  <SourceChip source={x.source} />
                  <span className="font-medium text-green-700" dir="ltr">{fmt(x.amount)}</span>
                  <button type="button" className="text-xs text-slate-500 hover:text-brand-700 inline-flex items-center gap-1" aria-label={`Edit ${x.label}`}
                    onClick={() => { setEdit({ id: x.id, amount: String(x.amount), label: x.label || '', note: x.note || '' }); setEditErr({ fields: {}, text: '' }) }}>
                    <Pencil size={12} aria-hidden="true" /> Edit</button>
                  <button type="button" className="text-xs text-slate-500 hover:text-red-600 inline-flex items-center gap-1" aria-label={`Remove ${x.label}`}
                    onClick={() => removeM.mutate({ id: x.id })}><Trash2 size={12} aria-hidden="true" /> Remove</button>
                </li>
              )))}
            </ul>
          </div>
          <div>
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wide mb-1">Deductions</p>
            {v.deductions.length === 0 && <p className="text-sm text-slate-400">None.</p>}
            <ul className="divide-y divide-slate-50 text-sm" data-testid="person-inputs-deductions">
              {v.deductions.map((x) => (
                <li key={x.id} className="flex flex-wrap items-center gap-2 py-1.5" data-testid={`person-deduction-${x.id}`}>
                  <span className="flex-1 min-w-0 break-words text-slate-700">{x.label}{x.note ? <span className="text-xs text-slate-500"> · {x.note}</span> : null}</span>
                  <SourceChip source={x.source} />
                  <span className="font-medium text-red-600" dir="ltr">− {fmt(x.amount)}</span>
                  <button type="button" className="text-xs text-slate-500 hover:text-red-600 inline-flex items-center gap-1" aria-label={`Remove ${x.label}`}
                    onClick={() => removeM.mutate({ id: x.id, deduction: true })}><Trash2 size={12} aria-hidden="true" /> Remove</button>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="border-t border-slate-100 pt-3" data-testid="person-inputs-days">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wide mb-1">Paid days ±</p>
          {v.days_refused ? (
            <p className="text-sm text-slate-500 flex items-start gap-1.5"><Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {v.days_refused}</p>
          ) : (
            <>
              {v.days ? (
                <p className="text-sm text-slate-700 flex flex-wrap items-center gap-2 mb-2">
                  <span><strong dir="ltr">{signed(v.days.days)}</strong> day(s): {v.days.reason}</span>
                  <SourceChip source={v.days.source} />
                  <button type="button" className="text-xs text-slate-500 hover:text-red-600 inline-flex items-center gap-1"
                    onClick={() => daysM.mutate({ days: null, reason: null })}><Trash2 size={12} aria-hidden="true" /> Clear</button>
                </p>
              ) : <p className="text-sm text-slate-400 mb-2">No correction.</p>}
              <form className="grid gap-2 sm:grid-cols-[8rem_1fr_auto] items-end"
                onSubmit={(e) => { e.preventDefault(); daysM.mutate({ days: days.days === '' ? null : Number(days.days), reason: days.reason || null }) }}>
                <div><label className="label" htmlFor="pi-days">Paid days ±</label>
                  <input id="pi-days" type="number" step="0.5" className="input" required value={days.days} onChange={(e) => setDays({ ...days, days: e.target.value })} />
                  {daysErr.fields.days && <p className="text-xs text-red-600 mt-1">{daysErr.fields.days}</p>}</div>
                <div><label className="label" htmlFor="pi-days-reason">Reason (shown on the payslip)</label>
                  <input id="pi-days-reason" className="input" maxLength={200} placeholder="e.g. Camera missed 14 Oct" value={days.reason} onChange={(e) => setDays({ ...days, reason: e.target.value })} />
                  {daysErr.fields.reason && <p className="text-xs text-red-600 mt-1">{daysErr.fields.reason}</p>}</div>
                <button type="submit" className="btn-secondary">{v.days ? 'Change' : 'Set'}</button>
                <p className="sm:col-span-3 text-xs text-slate-400">Half days allowed (e.g. +1.5 or −0.5). Changes pay only, never attendance. 0 removes it.</p>
                <div className="sm:col-span-3"><FormError text={daysErr.text} /></div>
              </form>
            </>
          )}
        </div>

        <form className="border-t border-slate-100 pt-3 grid gap-2 sm:grid-cols-[1fr_8rem_1.5fr_auto] items-end" data-testid="person-inputs-add"
          onSubmit={(e) => { e.preventDefault(); addM.mutate(add) }}>
          <div><label className="label" htmlFor="pi-kind">Type</label>
            <select id="pi-kind" className="input" value={add.kind} onChange={(e) => { setAdd({ ...add, kind: e.target.value }); setAddErr({ fields: {}, text: '' }) }}>
              <optgroup label="Earnings">{KINDS.filter(([k]) => k.startsWith('e:')).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</optgroup>
              <optgroup label="Deductions">{KINDS.filter(([k]) => k.startsWith('d:')).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</optgroup>
            </select></div>
          <div><label className="label" htmlFor="pi-amount">Amount</label>
            <input id="pi-amount" type="number" step="0.01" min="0" required className="input" value={add.amount} onChange={(e) => setAdd({ ...add, amount: e.target.value })} />
            {fe.amount && <p className="text-xs text-red-600 mt-1">{fe.amount}</p>}</div>
          {isOtherEarning ? (
            <div><label className="label" htmlFor="pi-label">What for (on the payslip)</label>
              <input id="pi-label" className="input" maxLength={80} required value={add.label} onChange={(e) => setAdd({ ...add, label: e.target.value })} />
              {fe.label && <p className="text-xs text-red-600 mt-1">{fe.label}</p>}</div>
          ) : (
            <div><label className="label" htmlFor="pi-note">{kindSide === 'd' ? `What for${needsNote ? ' (required)' : ''}` : 'Note'}</label>
              <input id="pi-note" className="input" maxLength={300} required={needsNote} value={add.note} onChange={(e) => setAdd({ ...add, note: e.target.value })} />
              {fe.note && <p className="text-xs text-red-600 mt-1">{fe.note}</p>}</div>
          )}
          <button type="submit" className="btn-primary">{addM.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} aria-hidden="true" />} Add</button>
          <div className="sm:col-span-4"><FormError text={addErr.text} testid="person-inputs-error" /></div>
        </form>
      </fieldset>

      {changed && !final && (
        <p className="flex items-center gap-1.5 text-sm text-amber-800" role="status" data-testid="person-inputs-again">
          <Info size={14} aria-hidden="true" /> {AGAIN}.
        </p>
      )}
    </div>
  )
}
