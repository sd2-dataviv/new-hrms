import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Save, Check, X, Ban, Wallet, AlertTriangle, Banknote } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money, currencySymbol } from '../services/money'
import { errorText } from '../services/errors'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { FieldError, errProps } from './journeyCommon'
import { FormError, splitErrors } from './expenseCommon'
import { dateText } from './taxCommon'
import { AdvanceChip, amountText, paidText } from './MySalaryAdvance'
import EmptyState from './EmptyState'
import { checkForm, focusFirstError } from '../services/validate'

/* Roadmap 28 I: Payroll → Advances: salary advance requests, what is still being recovered, the rules per company. */

const th = 'px-3 py-2 text-start font-medium'
const td = 'px-3 py-2 align-top'
const num = 'px-3 py-2 align-top text-end tabular-nums whitespace-nowrap'
const thisMonth = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }
const refreshAll = (qc) => { for (const k of [['advances'], ['advances-outstanding'], ['advances-not-computed']]) qc.invalidateQueries({ queryKey: k }) }

const VIEWS = [['requests', 'Requests'], ['outstanding', 'Outstanding'], ['settings', 'Settings']]
const STATUSES = [['requested', 'Requested'], ['approved', 'Approved'], ['paid', 'Paid'], ['rejected', 'Rejected'], ['', 'All']]

export default function SalaryAdvances() {
  const [params, setParams] = useSearchParams()
  const v = params.get('view')
  const view = VIEWS.some(([k]) => k === v) ? v : 'requests'
  const go = (k) => setParams(k === 'requests' ? { tab: 'advances' } : { tab: 'advances', view: k })
  return (
    <div className="space-y-5" data-testid="advances">
      <div className="flex gap-1 overflow-x-auto whitespace-nowrap" role="tablist" aria-label="Salary advances">
        {VIEWS.map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={view === k} onClick={() => go(k)} data-testid={`advances-view-${k}`}
            className={`shrink-0 px-3 py-1.5 rounded-full text-sm border ${view === k ? 'bg-brand-600 text-white border-brand-600' : 'border-slate-200 text-slate-600'}`}>{l}</button>
        ))}
      </div>
      {view === 'requests' && <Requests onPay={() => setParams({ tab: 'payouts' })} />}
      {view === 'outstanding' && <Outstanding />}
      {view === 'settings' && <Settings />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── requests */

function Requests({ onPay }) {
  const [status, setStatus] = useState('requested')
  const [month, setMonth] = useState(thisMonth)
  const [y, m] = /^\d{4}-\d{2}$/.test(month) ? month.split('-').map(Number) : [null, null]
  const list = useQuery({
    queryKey: ['advances', status, y, m],
    queryFn: () => api.get('/api/advances', { params: { ...(status ? { status } : {}), ...(y ? { year: y, month: m } : {}) } }).then((r) => r.data),
  })
  const missing = useQuery({
    queryKey: ['advances-not-computed', y, m], enabled: !!y,
    queryFn: () => api.get('/api/advances/not-computed', { params: { year: y, month: m } }).then((r) => r.data),
  })
  const n = missing.data?.length || 0
  return (
    <div className="space-y-5" data-testid="advances-requests">
      {n > 0 && (
        <p className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800" role="status" data-testid="advances-not-computed">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{n} {n === 1 ? 'advance' : 'advances'} paid this month for people with no payslip computed yet — compute them in Run payroll so the advance is recovered.
            <span className="block text-xs">{missing.data.map((x) => x.name).filter(Boolean).join(', ')}</span></span>
        </p>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-wrap gap-1.5 pb-1" role="group" aria-label="Request status">
          {STATUSES.map(([k, l]) => (
            <button key={k || 'all'} type="button" aria-pressed={status === k} onClick={() => setStatus(k)} data-testid={`advances-status-${k || 'all'}`}
              className={`px-3 py-1 rounded-full text-xs font-medium border ${status === k ? 'bg-brand-50 border-brand-200 text-brand-700' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>{l}</button>
          ))}
        </div>
        <div>
          <label className="label" htmlFor="adv-month">Month</label>
          <input id="adv-month" type="month" className="input" value={month} onChange={(e) => setMonth(e.target.value)} />
        </div>
        <span className="flex-1" />
        <div className="text-end">
          <button type="button" className="btn-secondary" onClick={onPay} data-testid="advances-pay" aria-describedby="advances-pay-hint">
            <Wallet size={15} aria-hidden="true" /> Pay Approved Advances
          </button>
          <p id="advances-pay-hint" className="mt-1 text-xs text-slate-500 max-w-sm ms-auto">Approved advances are paid in a payment batch (bank file or RazorpayX), approved by a second person.</p>
        </div>
      </div>

      <div className="card overflow-x-auto">
        {list.isLoading ? <LoadingSpinner /> : list.isError ? (
          <div className="p-4"><LoadError compact error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the advances" /></div>
        ) : !list.data?.length ? (
          <EmptyState icon={Wallet} title={`No Advance Requests${status ? ' With This Status' : ''}${y ? ' This Month' : ''}`} testid="advances-empty"
            text="Workers ask for an advance from their own Payroll page once the advance rules (Settings) are on." />
        ) : (
          <table className="w-full text-sm min-w-[1000px]" data-testid="advances-table">
            <thead className="table-head"><tr>
              {['Person', 'Asked on'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['Amount', 'Limit then'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              {['Reason', 'Status'].map((h) => <th key={h} className={th}>{h}</th>)}
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {list.data.map((a) => <AdvanceRow key={a.id} a={a} />)}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

function AdvanceRow({ a }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(null)               // 'smaller' | 'reject' | 'outside'
  const [text, setText] = useState('')
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const cur = a.currency || 'INR'
  const w = a.working || {}
  const close = () => { setOpen(null); setText(''); setErrs({ fields: {}, text: '' }) }
  const toggle = (k) => { setText(''); setErrs({ fields: {}, text: '' }); setOpen(open === k ? null : k) }
  const approve = useMutation({
    mutationFn: (amount) => api.post(`/api/advances/${a.id}/approve`, amount ? { amount } : {}).then((r) => r.data),
    onSuccess: (x) => { close(); refreshAll(qc); toast.success(`${a.name}: ${amountText(x)} approved`) },
    onError: (e, amount) => {
      if (amount) { setErrs(splitErrors(e, ['amount'], 'Could not approve the advance')); focusFirstError() }
      else toast.error(errorText(e, 'Could not approve the advance'))
    },
  })
  const reject = useMutation({
    mutationFn: () => api.post(`/api/advances/${a.id}/reject`, { reason: text.trim() }).then((r) => r.data),
    onSuccess: () => { close(); refreshAll(qc); toast.success(`${a.name}: advance rejected`) },
    onError: (e) => { setErrs(splitErrors(e, ['reason'], 'Could not reject the advance')); focusFirstError() },
  })
  const outside = useMutation({
    mutationFn: () => api.post(`/api/advances/${a.id}/paid-outside`, { note: text.trim() }).then((r) => r.data),
    onSuccess: () => { close(); refreshAll(qc); toast.success(`${a.name}: marked paid in cash`) },
    onError: (e) => { setErrs(splitErrors(e, ['note'], 'Could not mark it paid in cash')); focusFirstError() },
  })
  const busy = approve.isPending || reject.isPending || outside.isPending
  const field = open === 'smaller' ? 'amount' : open === 'reject' ? 'reason' : 'note'
  const fid = `adv-${field}-${a.id}`
  const submit = (e) => {
    e.preventDefault()
    if (open === 'smaller') {
      const n = Number(text)
      // salary_advances.py approve: more than 0 and not more than was asked
      if (!(n > 0)) { setErrs({ fields: { amount: 'Enter an amount' }, text: '' }); focusFirstError(); return }
      if (n > Number(a.amount)) { setErrs({ fields: { amount: 'More than 0 and not more than was asked' }, text: '' }); focusFirstError(); return }
      setErrs({ fields: {}, text: '' })
      approve.mutate(n)
      return
    }
    if (text.trim().length < 3) { setErrs({ fields: { [field]: 'At least 3 characters' }, text: '' }); focusFirstError(); return }
    setErrs({ fields: {}, text: '' })
    if (open === 'reject') reject.mutate()
    else outside.mutate()
  }
  return (
    <>
      <tr data-testid={`advance-${a.id}`}>
        <td className={td}>
          <span className="block max-w-[14rem] truncate font-medium text-slate-900" title={a.name}>{a.name}</span>
          <span className="block text-xs text-slate-500">{[a.code && `#${a.code}`, a.department].filter(Boolean).join(' · ') || '—'}</span>
        </td>
        <td className={`${td} whitespace-nowrap`}>{dateText(a.created_at)}</td>
        <td className={`${num} font-medium text-slate-900`}>{amountText(a)}</td>
        <td className={num} title={w.net != null ? `Earned about ${money(Number(w.net) || 0, cur)} net; ${Number(w.share) || 0} %, cap ${money(Number(w.cap) || 0, cur)}, taken ${money(Number(w.taken) || 0, cur)}` : undefined}>
          {w.limit != null ? money(Number(w.limit) || 0, cur) : '—'}
        </td>
        <td className={`${td} text-xs text-slate-600 break-words max-w-[16rem]`}>{a.reason || '—'}</td>
        <td className={td}>
          <AdvanceChip status={a.status} testid={`advance-status-${a.id}`} />
          {a.decided_by && <span className="block text-xs text-slate-500">{a.decided_by}{a.decided_at ? ` · ${dateText(a.decided_at)}` : ''}</span>}
          {a.reject_reason && <span className="block text-xs text-red-700 break-words">{a.reject_reason}</span>}
          {a.paid_at && <span className="block text-xs text-slate-500">{paidText(a)}</span>}
          {a.note && <span className="block text-xs text-slate-500 break-words">{a.note}</span>}
        </td>
        <td className={`${td} text-end whitespace-nowrap`}>
          {a.status === 'requested' && (
            <>
              <button type="button" className="btn-primary text-xs me-1" disabled={busy} onClick={() => approve.mutate(undefined)} aria-label={`Approve the advance of ${a.name}`} data-testid={`advance-approve-${a.id}`}>
                {approve.isPending && !approve.variables ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Approve</button>
              <button type="button" className="btn-secondary text-xs me-1" disabled={busy} aria-expanded={open === 'smaller'} onClick={() => toggle('smaller')} aria-label={`Approve a smaller amount for ${a.name}`}>
                Smaller Amount</button>
              <button type="button" className="btn-secondary text-xs text-red-700" disabled={busy} aria-expanded={open === 'reject'} onClick={() => toggle('reject')} aria-label={`Reject the advance of ${a.name}`} data-testid={`advance-reject-${a.id}`}>
                <Ban size={13} /> Reject</button>
            </>
          )}
          {a.status === 'approved' && (
            <button type="button" className="btn-secondary text-xs" disabled={busy} aria-expanded={open === 'outside'} onClick={() => toggle('outside')} aria-label={`Paid in cash: ${a.name}`} data-testid={`advance-outside-${a.id}`}>
              <Banknote size={13} /> Paid in Cash</button>
          )}
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={7} className="px-3 pb-3">
            <form className={`rounded-lg border p-3 space-y-2 ${open === 'reject' ? 'border-red-200 bg-red-50/50' : 'border-slate-200 bg-slate-50'}`} noValidate onSubmit={submit}
              aria-label={open === 'smaller' ? `Approve a smaller amount for ${a.name}` : open === 'reject' ? `Reject the advance of ${a.name}` : `Paid in cash: ${a.name}`}>
              <label className="label label-req" htmlFor={fid}>
                {open === 'smaller' ? `Amount to give (${currencySymbol(cur)}), less than ${money(Number(a.amount) || 0, cur)}` : open === 'reject' ? `Why reject ${a.name}'s advance?` : 'How it was paid'}
              </label>
              <input id={fid} className="input max-w-md" value={text} disabled={busy} maxLength={300}
                {...(open === 'smaller' ? { type: 'number', min: '1', max: Number(a.amount) || undefined, step: '1', inputMode: 'decimal' } : { placeholder: open === 'outside' ? 'e.g. Cash on 12 Nov' : '' })}
                onChange={(e) => { setText(e.target.value); setErrs({ fields: {}, text: '' }) }} {...errProps(fid, errs.fields[field])} />
              <FieldError id={`${fid}-error`} text={errs.fields[field]} />
              <FormError text={errs.text} testid={`advance-form-error-${a.id}`} />
              <div className="flex flex-wrap gap-2 justify-end">
                <button type="button" className="btn-secondary text-xs" onClick={close} disabled={busy}><X size={13} /> Close</button>
                <button type="submit" className={`btn-primary text-xs ${open === 'reject' ? 'bg-red-600 hover:bg-red-700' : ''}`} disabled={busy} data-testid={`advance-${open}-yes-${a.id}`}>
                  {busy ? <Loader2 size={13} className="animate-spin" /> : open === 'reject' ? <Ban size={13} /> : <Check size={13} />}
                  {busy ? ' Saving…' : open === 'smaller' ? ' Approve This Amount' : open === 'reject' ? ' Reject' : ' Mark Paid in Cash'}
                </button>
              </div>
            </form>
          </td>
        </tr>
      )}
    </>
  )
}

/* ─────────────────────────────────────────────────────────────── outstanding */

function Outstanding() {
  const q = useQuery({ queryKey: ['advances-outstanding'], queryFn: () => api.get('/api/advances/outstanding').then((r) => r.data) })
  return (
    <div className="space-y-4" data-testid="advances-outstanding">
      <p className="text-xs text-slate-500">Paid advances still being recovered from the salary.</p>
      <div className="card overflow-x-auto">
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <div className="p-4"><LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the outstanding advances" /></div>
        ) : !q.data?.length ? <EmptyState icon={Banknote} title="Nothing Outstanding" testid="advances-outstanding-empty" text="Paid advances being recovered from the salary show here." /> : (
          <table className="w-full text-sm min-w-[640px]" data-testid="advances-outstanding-table">
            <thead className="table-head"><tr>
              {['Person', 'Paid on'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['Amount', 'Balance'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.map((a) => (
                <tr key={a.id}>
                  <td className={td}>
                    <span className="block max-w-[14rem] truncate font-medium text-slate-900" title={a.name}>{a.name}</span>
                    <span className="block text-xs text-slate-500">{[a.code && `#${a.code}`, a.department].filter(Boolean).join(' · ')}</span>
                  </td>
                  <td className={`${td} whitespace-nowrap`}>{dateText(a.paid_at)}{a.payment_ref === 'outside' && <span className="block text-xs text-slate-500">Paid in cash/other</span>}</td>
                  <td className={num}>{money(Number(a.approved_amount ?? a.amount) || 0, a.currency || 'INR')}</td>
                  <td className={`${num} font-medium text-slate-900`}>{money(Number(a.balance) || 0, a.currency || 'INR')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── settings */

function Settings() {
  const { data: entities = [], isLoading } = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const list = entities.filter((x) => x.is_active)
  const [picked, setPicked] = useState('')
  const entityId = picked || (list[0] ? String(list[0].id) : '')
  const q = useQuery({
    queryKey: ['advances-settings', entityId], enabled: !isLoading,
    queryFn: () => api.get('/api/advances/settings', { params: entityId ? { entity_id: Number(entityId) } : {} }).then((r) => r.data),
  })
  return (
    <div className="card p-5 space-y-4" data-testid="advances-settings">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-0">
          <h3 className="font-semibold text-slate-900">Salary Advance Rules</h3>
          <p className="text-xs text-slate-500">How much of the pay earned so far a worker can take before payday. Recovered from that month's salary.</p>
        </div>
        {list.length > 1 && (
          <div><label className="label" htmlFor="as-entity">Company</label>
            <select id="as-entity" className="input" value={entityId} onChange={(e) => setPicked(e.target.value)}>
              {list.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></div>
        )}
      </div>
      {q.isLoading || isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the settings" />
      ) : <SettingsForm key={entityId || 'default'} entityId={entityId} initial={q.data} />}
    </div>
  )
}

const NUMBERS = ['share', 'cap', 'minimum', 'per_month', 'open_from', 'open_to']
const SETTING_FIELDS = ['enabled', 'interns', ...NUMBERS]

function SettingsForm({ entityId, initial }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => ({
    enabled: !!initial.enabled, interns: !!initial.interns,
    ...Object.fromEntries(NUMBERS.map((k) => [k, initial[k] == null ? '' : String(initial[k])])),
  }))
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const cur = initial.currency || 'INR'
  const sym = currencySymbol(cur)
  const save = useMutation({
    mutationFn: () => {
      const body = { enabled: f.enabled, interns: f.interns }
      for (const k of NUMBERS) if (f[k] !== '') body[k] = Number(f[k])
      return api.put('/api/advances/settings', body, { params: entityId ? { entity_id: Number(entityId) } : {} }).then((r) => r.data)
    },
    onSuccess: (v) => { qc.setQueryData(['advances-settings', entityId], v); toast.success('Advance settings saved') },
    onError: (e) => { setErrs(splitErrors(e, SETTING_FIELDS, 'Could not save the settings')); focusFirstError() },
  })
  const fe = errs.fields
  const busy = save.isPending
  const input = (k, label, extra = {}) => (
    <div>
      <label className="label" htmlFor={`as-${k}`}>{label}</label>
      <input id={`as-${k}`} className="input" type="number" inputMode="decimal" value={f[k]} onChange={(e) => set(k, e.target.value)} disabled={busy} {...extra} {...errProps(`as-${k}`, fe[k])} />
      <FieldError id={`as-${k}-error`} text={fe[k]} />
    </div>
  )
  return (
    <form className="space-y-4" noValidate aria-label="Salary advance rules" onSubmit={(e) => {
      e.preventDefault()
      // salary_advances.py save_settings: the same ranges
      const r = (lo, hi, integer) => ({ number: true, integer, minNum: lo, maxNum: hi })
      const x = checkForm(f, { share: r(0, 100), cap: r(0, 10000000), minimum: r(0, 10000000), per_month: r(1, 10, true), open_from: r(1, 28, true), open_to: r(1, 31, true) })
      if (!x.open_to && f.open_from !== '' && f.open_to !== '' && Number(f.open_from) > Number(f.open_to)) x.open_to = 'On or after the opening day'
      if (!x.minimum && f.minimum !== '' && f.cap !== '' && Number(f.minimum) > Number(f.cap)) x.minimum = 'Not more than the monthly cap'
      setErrs({ fields: x, text: '' })
      if (Object.keys(x).length) { focusFirstError(); return }
      save.mutate()
    }}>
      <div>
        <label className="flex items-center gap-2 text-sm font-medium text-slate-900" htmlFor="as-enabled">
          <input id="as-enabled" type="checkbox" checked={f.enabled} onChange={(e) => set('enabled', e.target.checked)} disabled={busy} data-testid="advance-settings-enabled" /> Workers can ask for a salary advance
        </label>
        <p className="ms-6 text-xs text-slate-500">Off until you turn it on.</p>
        <FieldError id="as-enabled-error" text={fe.enabled} />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {input('share', 'Share of the net earned (%)', { min: 0, max: 100, step: '1' })}
        {input('cap', `Monthly cap (${sym})`, { min: 0, max: 10000000, step: '1' })}
        {input('minimum', `Smallest advance (${sym})`, { min: 0, max: 10000000, step: '1' })}
        {input('per_month', 'Requests a month', { min: 1, max: 10, step: '1' })}
        {input('open_from', 'Open from day', { min: 1, max: 28, step: '1' })}
        {input('open_to', 'Open to day', { min: 1, max: 31, step: '1' })}
      </div>
      <div>
        <label className="flex items-center gap-2 text-sm" htmlFor="as-interns">
          <input id="as-interns" type="checkbox" checked={f.interns} onChange={(e) => set('interns', e.target.checked)} disabled={busy} /> Interns can ask too
        </label>
        <FieldError id="as-interns-error" text={fe.interns} />
      </div>
      <FormError text={errs.text} testid="advance-settings-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary" disabled={busy} data-testid="advance-settings-save">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}
