import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { PackageOpen, Plus, Pencil, Trash2, PowerOff } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { focusFirstError, invalidProps } from '../services/validate'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { ConfirmDialog, Field } from '../components/hiringCommon'
import { usePick, useDebounced } from '../components/EmployeePick'
import { FormModal } from '../components/FormModal'
import { Table, amount, day } from '../components/suppliesCommon'

/* §76: HR's Supplies setup (English, HR). /supplies/setup
 *   stores at sites (the department their orders are charged to), the roles: a storekeeper per store and a buyer
 *   (Procurement / Finance) per company, never both in one company; each company's settings. The catalogue, budgets
 *   and orders are on the Supplies Desk. */

const TABS = [['stores', 'Stores'], ['staff', 'Roles'], ['settings', 'Settings']]
const KEY = ['sup-setup']

function StaffModal({ d, onClose }) {
  const qc = useQueryClient()
  const [q, setQ] = useState('')
  const [person, setPerson] = useState(null)
  const [role, setRole] = useState('storekeeper')
  const [where, setWhere] = useState('')
  const [errors, setErrors] = useState({})
  const found = usePick({ q: useDebounced(q), enabled: q.trim().length >= 2 })
  const save = useMutation({
    mutationFn: () => api.post('/api/supplies/setup/staff', { employee_id: person.id, role, store_id: role === 'storekeeper' ? Number(where) : null,
      entity_id: role === 'buyer' ? Number(where) : null }).then((r) => r.data),
    onSuccess: () => { toast.success('Role given'); qc.invalidateQueries({ queryKey: KEY }); onClose() },
    onError: (e) => setErrors({ form: errorText(e, 'Could not give the role') }),
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!person) errs.person = 'Choose a person'
    if (!where) errs.where = role === 'storekeeper' ? 'Choose a store' : 'Choose a company'
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate()
  }
  const options = role === 'storekeeper' ? d.stores.filter((s) => s.is_active).map((s) => [s.id, `${s.name} (${s.site})`]) : d.companies.map((c) => [c.id, c.name])
  return (
    <Modal title="Give a Supplies Role" titleId="sup-staff-title" onClose={onClose} testid="sup-staff-modal">
      <form onSubmit={submit} noValidate className="space-y-3">
        <Field id="sup-staff-q" label="Person" required error={errors.person}>
          {person ? (
            <p className="flex items-center gap-2 text-sm"><span className="font-medium">{person.name}</span>
              <button type="button" className="text-brand-700 underline text-xs min-h-11 sm:min-h-0" onClick={() => setPerson(null)}>Change</button></p>
          ) : (
            <>
              <input id="sup-staff-q" type="search" className="input min-h-11 sm:min-h-0" placeholder="Type a name or code" value={q} onChange={(e) => setQ(e.target.value)} {...invalidProps('sup-staff-q', errors.person)} data-testid="sup-staff-q" />
              {(found.data || []).length > 0 && q.trim().length >= 2 && (
                <ul className="mt-1 max-h-48 overflow-auto rounded border border-slate-200 divide-y divide-slate-100">
                  {found.data.map((p) => (
                    <li key={p.id}><button type="button" className="w-full text-start px-2 py-1.5 text-sm hover:bg-slate-50 min-h-11 sm:min-h-0" onClick={() => { setPerson(p); setQ('') }} data-testid={`sup-staff-pick-${p.id}`}>
                      {p.name}{p.employee_code ? ` (${p.employee_code})` : ''}{p.department ? ` · ${p.department}` : ''}</button></li>
                  ))}
                </ul>
              )}
            </>
          )}
        </Field>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field id="sup-staff-role" label="Role" required>
            <select id="sup-staff-role" className="input min-h-11 sm:min-h-0" value={role} onChange={(e) => { setRole(e.target.value); setWhere('') }} data-testid="sup-staff-role">
              <option value="storekeeper">Storekeeper (one store)</option><option value="buyer">Buyer: Procurement / Finance (one company)</option>
            </select></Field>
          <Field id="sup-staff-where" label={role === 'storekeeper' ? 'Store' : 'Company'} required error={errors.where}>
            <select id="sup-staff-where" className="input min-h-11 sm:min-h-0" value={where} onChange={(e) => setWhere(e.target.value)} {...invalidProps('sup-staff-where', errors.where)} data-testid="sup-staff-where">
              <option value="">Choose…</option>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select></Field>
        </div>
        <p className="text-xs text-slate-600">One person is never both a storekeeper and a buyer in the same company: the store moves stock, the buyer approves orders and adjustments.</p>
        {errors.form && <p className="field-error" role="alert">{errors.form}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="sup-staff-save">{save.isPending ? 'Saving…' : 'Give Role'}</button>
        </div>
      </form>
    </Modal>
  )
}

function SettingsCard({ c }) {
  const qc = useQueryClient()
  const [f, setF] = useState({ ...c.settings })
  const save = useMutation({
    mutationFn: () => api.put(`/api/supplies/setup/settings/${c.id}`, { adjust_limit: Number(f.adjust_limit), overstock_months: Number(f.overstock_months), default_lead_days: Number(f.default_lead_days) }).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); qc.invalidateQueries({ queryKey: KEY }) },
    onError: (e) => toast.error(errorText(e, 'Could not save it')),
  })
  return (
    <section className="card p-4 space-y-3" aria-labelledby={`sup-set-${c.id}`} data-testid={`sup-settings-${c.id}`}>
      <h2 id={`sup-set-${c.id}`} className="section-title">{c.name}</h2>
      {!c.module_on && (
        <p className="flex items-start gap-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-900"><PowerOff size={16} className="shrink-0 mt-0.5" aria-hidden="true" />
          Supplies is off for this company. The system admin switches it on: System Console, the company's setup, People Features, Supplies.</p>
      )}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <Field id={`sup-lim-${c.id}`} label={`Adjustment Limit (${c.currency})`} hint="above it a buyer approves">
          <input id={`sup-lim-${c.id}`} type="number" min={0} step="any" className="input min-h-11 sm:min-h-0" value={f.adjust_limit} onChange={(e) => setF({ ...f, adjust_limit: e.target.value })} data-testid={`sup-lim-${c.id}`} /></Field>
        <Field id={`sup-over-${c.id}`} label="Overstock After (months of use)">
          <input id={`sup-over-${c.id}`} type="number" min={1} max={24} className="input min-h-11 sm:min-h-0" value={f.overstock_months} onChange={(e) => setF({ ...f, overstock_months: e.target.value })} /></Field>
        <Field id={`sup-lead-${c.id}`} label="Usual Lead Time (days)">
          <input id={`sup-lead-${c.id}`} type="number" min={0} max={365} className="input min-h-11 sm:min-h-0" value={f.default_lead_days} onChange={(e) => setF({ ...f, default_lead_days: e.target.value })} /></Field>
      </div>
      <p className="text-xs text-slate-600">Current limit: {amount(c.settings.adjust_limit, c.currency)} for one item's adjustments in a day, taken together.</p>
      <div className="flex justify-end"><button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} onClick={() => save.mutate()} data-testid={`sup-settings-save-${c.id}`}>{save.isPending ? 'Saving…' : 'Save'}</button></div>
    </section>
  )
}

export default function SuppliesSetup() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'stores'
  const [form, setForm] = useState(null)
  const [staffing, setStaffing] = useState(false)
  const [removing, setRemoving] = useState(null)
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get('/api/supplies/setup').then((r) => r.data) })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/supplies/setup/staff/${id}`),
    onSuccess: () => { toast.success('Role removed'); setRemoving(null); qc.invalidateQueries({ queryKey: KEY }) },
    onError: (e) => toast.error(errorText(e, 'Could not remove it')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="sup-setup-error" />
  const d = q.data
  const storeForm = {
    path: '/api/supplies/setup/stores', blank: { location_id: '', name: '', code: '', department_id: '', is_default: false, is_active: true },
    fields: [['location_id', 'Site', 'select-id', d.sites.map((s) => [String(s.id), s.name]), { required: true }], ['name', 'Name', 'text', null, { required: true, max: 100 }],
      ['code', 'Code', 'text', null, { max: 20 }], ['department_id', 'Orders Charged To (department budget)', 'select-id', d.departments.map((x) => [String(x.id), x.name])],
      ['is_default', "The site's store for requests", 'bool'], ['is_active', 'Active', 'bool']],
  }
  const companyName = (id) => d.companies.find((c) => c.id === id)?.name
  const body = {
    stores: !d.stores.length ? <div className="card"><EmptyState icon={PackageOpen} title="No stores yet" text="Add a store at a site; employees there request from it." compact testid="sup-stores-empty" /></div> : (
      <Table testid="sup-stores" head={['Store', 'Site', 'Orders Charged To', 'For Requests', '']}>
        {d.stores.map((s) => (
          <tr key={s.id} className={s.is_active ? '' : 'is-off'} data-testid={`sup-store-${s.id}`}>
            <td className="p-2 font-medium">{s.name}{s.code && <span className="text-xs text-slate-600"> ({s.code})</span>}</td><td className="p-2">{s.site}</td>
            <td className="p-2">{s.department || '-'}</td><td className="p-2">{s.is_default ? "The site's store" : ''}</td>
            <td className="p-2 text-end"><button type="button" className="btn-icon" onClick={() => setForm({ ...s, location_id: String(s.location_id), department_id: s.department_id ? String(s.department_id) : '' })} aria-label={`Edit ${s.name}`} title="Edit" data-testid={`sup-store-edit-${s.id}`}><Pencil size={15} aria-hidden="true" /></button></td>
          </tr>
        ))}
      </Table>
    ),
    staff: !d.staff.length ? <div className="card"><EmptyState icon={PackageOpen} title="No roles yet" text="Give a storekeeper to each store and a buyer to each company." compact testid="sup-staff-empty" /></div> : (
      <Table testid="sup-staff" head={['Person', 'Role', 'Where', 'Since', '']}>
        {d.staff.map((s) => (
          <tr key={s.id} className={s.active ? '' : 'is-off'} data-testid={`sup-staff-${s.id}`}>
            <td className="p-2 font-medium">{s.name}{!s.active && <span className="text-xs font-normal text-slate-600"> (inactive)</span>}</td><td className="p-2">{s.role === 'buyer' ? 'Buyer (Procurement / Finance)' : 'Storekeeper'}</td>
            <td className="p-2">{s.role === 'buyer' ? companyName(s.entity_id) : s.store}</td><td className="p-2">{s.granted_at ? day(s.granted_at) : ''}</td>
            <td className="p-2 text-end"><button type="button" className="btn-icon text-red-700" onClick={() => setRemoving(s)} aria-label={`Remove ${s.name}'s role`} title="Remove" data-testid={`sup-staff-remove-${s.id}`}><Trash2 size={15} aria-hidden="true" /></button></td>
          </tr>
        ))}
      </Table>
    ),
    settings: <div className="space-y-3">{d.companies.map((c) => <SettingsCard key={c.id} c={c} />)}</div>,
  }
  return (
    <div className="space-y-4 max-w-6xl" data-testid="sup-setup">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[16rem]">
          <h1 className="page-title flex items-center gap-2"><PackageOpen size={22} className="text-brand-600" aria-hidden="true" /> Supplies Setup</h1>
          <p className="page-subtitle">Stores, who keeps them and who buys, and each company's settings. The catalogue, budgets and orders are on the <Link to="/supplies/desk" className="text-brand-700 underline">Supplies Desk</Link>.</p>
        </div>
        {tab === 'stores' && <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setForm({})} data-testid="sup-store-add"><Plus size={15} aria-hidden="true" /> Add Store</button>}
        {tab === 'staff' && <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setStaffing(true)} data-testid="sup-staff-add"><Plus size={15} aria-hidden="true" /> Give a Role</button>}
      </div>
      <Tabs label="Supplies Setup" value={tab} onChange={(k) => setParams(k === 'stores' ? {} : { tab: k })} tabs={TABS.map(([k, l]) => ({ id: k, label: l, testid: `sup-setup-tab-${k}` }))} />
      {body[tab]}
      {form && <FormModal testid="sup-store-form" title={form.id ? 'Edit Store' : 'Add Store'} path={storeForm.path} row={form.id ? form : null} fields={storeForm.fields}
        blank={storeForm.blank} queryKey={KEY} onClose={() => setForm(null)} />}
      {staffing && <StaffModal d={d} onClose={() => setStaffing(false)} />}
      {removing && (
        <ConfirmDialog title={`Remove ${removing.name}'s role?`} danger busy={remove.isPending} confirmLabel="Remove" testid="sup-staff-remove"
          onConfirm={() => remove.mutate(removing.id)} onClose={() => setRemoving(null)}>
          <p>{removing.role === 'buyer' ? 'They stop approving orders and adjustments.' : 'They stop working in this store.'} The history stays.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}
