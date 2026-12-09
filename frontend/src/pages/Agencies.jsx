import { useEffect, useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Building2, Plus, Pencil, Download, Loader2, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { ifMatch } from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { errorText } from '../services/errors'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'
import { splitErrors, FormError } from '../components/expenseCommon'

const inr = (n) => `₹${(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`  // agencies: INR for now
const BASIS = { monthly: 'Monthly', daily: 'Daily', hourly: 'Hourly' }

const AG_RULES = {
  name: { required: true, label: 'Name', min: 2, max: 120 },
  contact_person: { max: 100 },
  email: { max: 120, pattern: 'email' },
  phone: { max: 30, pattern: 'phone' },
  gstin: { pattern: 'gstin' },
  licence_no: { max: 60 },
  service_charge_pct: { minNum: 0, maxNum: 50 },
  notes: { max: 2000 },
}
const AG_FIELDS = ['name', 'contact_person', 'email', 'phone', 'gstin', 'default_shift_id', 'licence_no', 'licence_expiry', 'service_charge_pct', 'notes']

function AgencyModal({ agency, shifts, onClose }) {
  const qc = useQueryClient()
  const [start] = useState(() => ({
    name: agency?.name || '', contact_person: agency?.contact_person || '', email: agency?.email || '',
    phone: agency?.phone || '', gstin: agency?.gstin || '', default_shift_id: agency?.default_shift_id ? String(agency.default_shift_id) : '',
    notes: agency?.notes || '', is_active: agency?.is_active ?? true,
    licence_no: agency?.licence_no || '', licence_expiry: agency?.licence_expiry || '',
    service_charge_pct: agency?.service_charge_pct ?? '',
  }))
  const [form, setForm] = useState(start)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(start)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const closeRef = useRef(close)
  closeRef.current = close
  useEffect(() => {
    const before = document.activeElement
    document.getElementById('ag-name')?.focus()
    const onKey = (e) => { if (e.key === 'Escape') closeRef.current() }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); before?.focus?.() }
  }, [])
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const save = useMutation({
    mutationFn: (body) => (agency ? api.put(`/api/agencies/${agency.id}`, body, ifMatch(agency.version)) : api.post('/api/agencies', body)).then((r) => r.data),
    onSuccess: (a) => { qc.invalidateQueries({ queryKey: ['agencies'] }); toast.success(`${a.name} saved`); onClose() },
    onError: (e) => { if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['agencies'] }); const r = splitErrors(e, AG_FIELDS, 'Could not save the agency'); setErrors(r.fields); setError(r.text); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, AG_RULES)
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    if (agency?.is_active && !form.is_active && (agency.staff > 0 || agency.open_orders > 0)
      && !window.confirm(`${agency.name} has ${agency.staff} active staff and ${agency.open_orders || 0} open work order(s). `
        + 'Deactivate it anyway? Its staff stay linked to it; close its work orders on the Contract Labour page.')) return
    save.mutate({
      ...form, default_shift_id: form.default_shift_id ? Number(form.default_shift_id) : null,
      email: form.email.trim() || null, gstin: form.gstin.trim().toUpperCase() || null, phone: form.phone || null,
      contact_person: form.contact_person || null, notes: form.notes || null,
      licence_no: form.licence_no || null, licence_expiry: form.licence_expiry || null,
      service_charge_pct: form.service_charge_pct === '' ? null : Number(form.service_charge_pct),
      ...(agency ? {} : { is_active: undefined }),
    })
  }
  const err = (id, k) => (errors[k] ? <p id={`${id}-error`} className="field-error" role="alert">{errors[k]}</p> : null)
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div role="dialog" aria-modal="true" aria-labelledby="agency-modal-title" className="w-full max-w-lg">
      <form onSubmit={submit} noValidate className="bg-white rounded-2xl shadow-pop w-full max-w-lg max-h-[90dvh] overflow-y-auto p-6 space-y-3" data-testid="agency-modal">
        <div className="flex items-center justify-between gap-3">
          <h2 id="agency-modal-title" className="text-base font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]">{agency ? `Edit ${agency.name}` : 'New Agency'}</h2>
          <button type="button" onClick={close} aria-label="Close" className="p-1 rounded-md text-slate-400 hover:bg-slate-100"><X size={18} /></button>
        </div>
        <div><label className="label label-req" htmlFor="ag-name">Name</label>
          <input id="ag-name" className="input" maxLength={120} value={form.name} onChange={set('name')} {...invalidProps('ag-name', errors.name)} />{err('ag-name', 'name')}</div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div><label className="label" htmlFor="ag-contact">Contact person</label>
            <input id="ag-contact" className="input" maxLength={100} value={form.contact_person} onChange={set('contact_person')} {...invalidProps('ag-contact', errors.contact_person)} />{err('ag-contact', 'contact_person')}</div>
          <div><label className="label" htmlFor="ag-phone">Phone</label>
            <input id="ag-phone" className="input" type="tel" inputMode="tel" maxLength={30} value={form.phone} onChange={set('phone')} {...invalidProps('ag-phone', errors.phone)} />{err('ag-phone', 'phone')}</div>
          <div><label className="label" htmlFor="ag-email">E-mail</label>
            <input id="ag-email" className="input" type="email" inputMode="email" maxLength={120} value={form.email} onChange={set('email')} {...invalidProps('ag-email', errors.email)} />{err('ag-email', 'email')}</div>
          <div><label className="label" htmlFor="ag-gstin">GSTIN</label>
            <input id="ag-gstin" className="input uppercase" maxLength={15} placeholder="27AAPFU0939F1ZV" value={form.gstin} onChange={set('gstin')} {...invalidProps('ag-gstin', errors.gstin)} />{err('ag-gstin', 'gstin')}</div>
        </div>
        <div><label className="label" htmlFor="ag-shift">Default shift <span className="font-normal text-slate-400">(when the roster has nothing for its staff)</span></label>
          <select id="ag-shift" className="input" value={form.default_shift_id} onChange={set('default_shift_id')} {...invalidProps('ag-shift', errors.default_shift_id)}>
            <option value="">The company's default shift</option>
            {shifts.filter((s) => s.is_active).map((s) => <option key={s.id} value={s.id}>{s.name} ({s.start}–{s.end})</option>)}
          </select>{err('ag-shift', 'default_shift_id')}</div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div><label className="label" htmlFor="ag-licence">Contract labour licence no.</label>
            <input id="ag-licence" className="input" maxLength={60} value={form.licence_no} onChange={set('licence_no')} {...invalidProps('ag-licence', errors.licence_no)} />{err('ag-licence', 'licence_no')}</div>
          <div><label className="label" htmlFor="ag-licence-exp">Licence valid until</label>
            <input id="ag-licence-exp" type="date" className="input" value={form.licence_expiry} onChange={set('licence_expiry')} {...invalidProps('ag-licence-exp', errors.licence_expiry)} />{err('ag-licence-exp', 'licence_expiry')}</div>
        </div>
        <div><label className="label" htmlFor="ag-fee">Service charge % <span className="font-normal text-slate-400">(its fee on the wages: the bill check adds it, with employer PF and ESI)</span></label>
          <input id="ag-fee" type="number" inputMode="decimal" min="0" max="50" step="0.01" className="input max-w-[10rem]" value={form.service_charge_pct} onChange={set('service_charge_pct')} {...invalidProps('ag-fee', errors.service_charge_pct)} />{err('ag-fee', 'service_charge_pct')}</div>
        <div><label className="label" htmlFor="ag-notes">Notes</label>
          <textarea id="ag-notes" className="input" rows={2} maxLength={2000} value={form.notes} onChange={set('notes')} {...invalidProps('ag-notes', errors.notes)} />{err('ag-notes', 'notes')}</div>
        {agency && (
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_active}
            onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /> Active</label>
        )}
        <FormError text={error} testid="agency-error" />
        <div className="flex flex-wrap justify-end gap-2 pt-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending}>
            {save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
      </div>
    </div>
  )
}

function Summary({ agency }) {
  const now = new Date()
  const [ym, setYm] = useState(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`)
  const [year, month] = ym.split('-').map(Number)
  const maxYm = `${now.getFullYear() + 1}-12`
  const okMonth = /^\d{4}-\d{2}$/.test(ym) && ym >= '2020-01' && ym <= maxYm
  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['agency-summary', agency.id, ym], enabled: okMonth,
    queryFn: () => api.get(`/api/agencies/${agency.id}/summary?year=${year}&month=${month}`).then((r) => r.data),
  })
  const download = useMutation({
    mutationFn: async () => {
      const r = await api.get(`/api/agencies/${agency.id}/summary.xlsx?year=${year}&month=${month}`, { responseType: 'blob' })
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = url
      a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || `agency_${ym}.xlsx`
      a.click()
      URL.revokeObjectURL(url)
    },
    onError: (e) => toast.error(errorText(e, 'Could not download the summary')),
  })
  return (
    <div className="card p-4 space-y-3" data-testid="agency-summary">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-0">
          <h3 className="text-sm font-semibold text-slate-800 [overflow-wrap:anywhere]">{agency.name}: Month Summary</h3>
          <p className="text-xs text-slate-500">Days, hours, overtime and amount per person, to check the agency's invoice.</p>
        </div>
        <div><label className="label" htmlFor="ag-month">Month</label>
          <input id="ag-month" type="month" className="input" min="2020-01" max={maxYm} value={ym} onChange={(e) => setYm(e.target.value)}
            {...invalidProps('ag-month', okMonth ? '' : 'Pick a month from Jan 2020')} data-testid="agency-month" />
          {!okMonth && <p id="ag-month-error" className="field-error" role="alert">Pick a month from Jan 2020 to Dec {now.getFullYear() + 1}</p>}</div>
        <button className="btn-secondary" onClick={() => download.mutate()} disabled={download.isPending || !okMonth}>
          {download.isPending ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} Excel
        </button>
      </div>
      {!okMonth ? null : isLoading ? <LoadingSpinner /> : isError ? (
        <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the month summary" testId="agency-summary-error" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-full text-sm sm:min-w-[720px]">
            <thead className="table-head"><tr>
              {['Name', 'Paid', 'Rate', 'Days', 'Hours', 'OT Hours', 'Late', 'Amount', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.rows.map((r) => (
                <tr key={r.employee_id} data-testid={`agency-row-${r.employee_id}`}>
                  <td className="px-3 py-2 font-medium text-slate-900">{r.name}</td>
                  <td className="px-3 py-2">{BASIS[r.pay_basis]}</td>
                  <td className="px-3 py-2 tabular-nums">{r.pay_basis === 'monthly' ? `${inr(r.rate)}/mo` : `${inr(r.rate)}/${r.pay_basis === 'daily' ? 'day' : 'h'}`}</td>
                  <td className="px-3 py-2 tabular-nums">{r.days}</td>
                  <td className="px-3 py-2 tabular-nums">{r.hours}</td>
                  <td className="px-3 py-2 tabular-nums">{r.overtime_hours}</td>
                  <td className="px-3 py-2 tabular-nums">{r.late_days}{r.late_deduction ? ` (−${inr(r.late_deduction)})` : ''}</td>
                  <td className="px-3 py-2 tabular-nums font-semibold">{inr(r.amount)}</td>
                  <td className="px-3 py-2 text-xs text-slate-500 max-w-[14rem] truncate" title={r.note || ''}>{r.note}</td>
                </tr>
              ))}
              {data.rows.length === 0 && <tr><td colSpan={9}><EmptyState icon={Building2} compact title="No Staff Linked Yet" text="No staff linked to this agency yet (set the agency on the Employees page)." /></td></tr>}
            </tbody>
            <tfoot><tr className="border-t border-slate-200">
              <td className="px-3 py-2 font-semibold" colSpan={7}>Total, {data.period}</td>
              <td className="px-3 py-2 font-bold tabular-nums" data-testid="agency-total">{inr(data.total)}</td><td />
            </tr></tfoot>
          </table>
        </div>
      )}
    </div>
  )
}

/* Contractor agencies (HR Head): who supplies staff, and their month. */
export default function Agencies() {
  const [editing, setEditing] = useState(null)       // null | {} (new) | agency
  const [open, setOpen] = useState(null)             // agency whose summary is shown
  const { data: agencies = [], isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['agencies'], queryFn: () => api.get('/api/agencies').then((r) => r.data),
  })
  const { data: shifts = [] } = useQuery({ queryKey: ['shifts'], queryFn: () => api.get('/api/shifts').then((r) => r.data) })
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="page-title flex items-center gap-2"><Building2 size={22} className="text-brand-600" /> Agencies</h1>
          <p className="text-sm text-slate-500 mt-0.5">Contractor agencies and the staff they supply. Link a person to an agency, and set how they are paid, on the Employees page.</p>
        </div>
        <button className="btn-primary" onClick={() => setEditing({})}><Plus size={16} /> New Agency</button>
      </div>
      {isLoading ? <LoadingSpinner /> : isError ? (
        <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the agencies" testId="agencies-error" />
      ) : agencies.length === 0 ? (
        <div className="card"><EmptyState icon={Building2} title="No Agencies Yet" text="Add the contractor agencies that supply staff with New Agency; their month summary shows here." /></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm sm:min-w-[720px]">
            <thead className="table-head"><tr>
              {['Agency', 'Contact', 'GSTIN', 'Default Shift', 'Staff', ''].map((h) => <th key={h} className="px-4 py-3 text-left font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {agencies.map((a) => (
                <tr key={a.id} className={a.is_active ? '' : 'is-off'} data-testid={`agency-${a.id}`}>
                  <td className="px-4 py-3 font-medium text-slate-900">{a.name}{!a.is_active && <span className="ml-2 text-xs text-slate-400">inactive</span>}</td>
                  <td className="px-4 py-3 text-slate-600 max-w-[16rem] truncate" title={[a.contact_person, a.phone, a.email].filter(Boolean).join(' · ')}>{[a.contact_person, a.phone, a.email].filter(Boolean).join(' · ') || '—'}</td>
                  <td className="px-4 py-3 font-mono text-xs">{a.gstin || '—'}</td>
                  <td className="px-4 py-3">{a.default_shift || 'Company default'}</td>
                  <td className="px-4 py-3 tabular-nums">{a.staff}</td>
                  <td className="px-4 py-3">
                    <div className="flex justify-end gap-2">
                      <button className="btn-secondary text-xs" onClick={() => setOpen(open?.id === a.id ? null : a)}>Month Summary</button>
                      <button className="p-1.5 rounded-md text-slate-400 hover:text-brand-600 hover:bg-slate-100" aria-label={`Edit ${a.name}`} onClick={() => setEditing(a)}><Pencil size={15} /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && <Summary agency={open} />}
      {editing && <AgencyModal agency={editing.id ? editing : null} shifts={shifts} onClose={() => setEditing(null)} />}
    </div>
  )
}
