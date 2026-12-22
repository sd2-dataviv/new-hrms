import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Building2, Plus, Pencil, Loader2, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { ifMatch } from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { errorText, fieldErrors } from '../services/errors'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'
import { FormError } from './expenseCommon'
import { useConfirm } from './hiringCommon'

const RULES = {
  name: { label: 'Name', required: true, max: 100, plain: true },
  code: { label: 'Code', max: 20, plain: true },
  description: { label: 'Description', max: 500 },
}
const EMPTY = { name: '', code: '', parent_id: '', description: '' }

// 37: people join existing departments only, so HR adds and keeps them here
function DepartmentForm({ dept, all, onDone }) {
  const qc = useQueryClient()
  const start = dept ? { name: dept.name, code: dept.code || '', parent_id: dept.parent_id ? String(dept.parent_id) : '', description: dept.description || '' } : EMPTY
  const [f, setF] = useState(start)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const dirty = JSON.stringify(f) !== JSON.stringify(start)
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setErrs({ ...errs, [k]: '' }) }
  const save = useMutation({
    mutationFn: (body) => (dept ? api.put(`/api/departments/${dept.id}`, body, ifMatch(dept.version)) : api.post('/api/departments', body)),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['departments'] })
      qc.invalidateQueries({ queryKey: ['departments-admin'] })
      toast.success(dept ? `Department saved: ${r.data.name}` : `Department added: ${r.data.name}`)
      onDone()
    },
    onError: (e) => {
      if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['departments-admin'] })
      const fe = fieldErrors(e)
      const text = errorText(e, 'Could not save the department')
      if (/already exists/i.test(text)) fe.name = 'A department with this name already exists'
      if (/parent|cycle/i.test(text)) fe.parent_id = text
      setErrs(fe)
      setFormErr(Object.keys(fe).length ? '' : text)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const found = checkForm(f, RULES)
    setErrs(found)
    setFormErr('')
    if (Object.keys(found).length) { focusFirstError(); return }
    save.mutate({ name: f.name.trim(), code: f.code.trim() || null, description: f.description.trim() || null,
      parent_id: f.parent_id ? Number(f.parent_id) : null })
  }
  const close = () => { if (confirmDiscard(dirty)) onDone() }
  const parents = all.filter((d) => d.is_active && d.id !== dept?.id)
  const err = (k) => errs[k] ? <p id={`dept-${k}-error`} className="field-error">{errs[k]}</p> : null
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" data-testid="dept-form"
      onKeyDown={(e) => { if (e.key === 'Escape') close() }}>
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold text-slate-800">{dept ? 'Edit Department' : 'Add Department'}</h3>
        <button type="button" onClick={close} aria-label="Close" className="p-1 text-slate-400 hover:text-slate-600"><X size={18} /></button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="dept-name" className="label label-req">Name</label>
          <input id="dept-name" className="input" maxLength={100} value={f.name} onChange={set('name')} data-testid="dept-name" {...invalidProps('dept-name', errs.name)} />
          {err('name')}
        </div>
        <div>
          <label htmlFor="dept-code" className="label">Code</label>
          <input id="dept-code" className="input" maxLength={20} value={f.code} onChange={set('code')} data-testid="dept-code" {...invalidProps('dept-code', errs.code)} />
          {err('code')}
        </div>
        <div>
          <label htmlFor="dept-parent_id" className="label">Part Of</label>
          <select id="dept-parent_id" className="input" value={f.parent_id} onChange={set('parent_id')} data-testid="dept-parent" {...invalidProps('dept-parent_id', errs.parent_id)}>
            <option value="">None (top level)</option>
            {parents.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
          {err('parent_id')}
        </div>
        <div>
          <label htmlFor="dept-description" className="label">Description</label>
          <input id="dept-description" className="input" maxLength={500} value={f.description} onChange={set('description')} data-testid="dept-description" {...invalidProps('dept-description', errs.description)} />
          {err('description')}
        </div>
      </div>
      <FormError text={formErr} testid="dept-form-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={close} data-testid="dept-cancel">Cancel</button>
        <button type="submit" className="btn-primary flex items-center gap-1.5" disabled={save.isPending} data-testid="dept-save">
          {save.isPending && <Loader2 size={14} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

export default function DepartmentsAdmin() {
  const qc = useQueryClient()
  const [showOff, setShowOff] = useState(false)
  const [editing, setEditing] = useState(null)   // null: none, 'new', or a department
  const q = useQuery({ queryKey: ['departments-admin', showOff],
    queryFn: () => api.get('/api/departments', { params: { include_inactive: showOff } }).then((r) => r.data.departments) })
  const toggle = useMutation({
    mutationFn: (d) => (d.is_active ? api.delete(`/api/departments/${d.id}`) : api.put(`/api/departments/${d.id}`, { is_active: true })),
    onSuccess: (_, d) => {
      qc.invalidateQueries({ queryKey: ['departments'] })
      qc.invalidateQueries({ queryKey: ['departments-admin'] })
      toast.success(d.is_active ? `Switched off: ${d.name}` : `Switched on: ${d.name}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not change the department')),
  })
  const all = q.data || []
  const [ask, askDialog] = useConfirm()
  const off = async (d) => {
    if (await ask({ title: 'Switch Off Department?', text: `Switch off ${d.name}? It stays in past records; it can be switched on again.`, confirmLabel: 'Switch Off', danger: true })) toggle.mutate(d)
  }
  return (
    <div className="space-y-4" data-testid="departments-admin">
      {askDialog}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-slate-800">Departments</h2>
          <p className="text-sm text-slate-500">People can join only a department listed here.</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={showOff} onChange={(e) => setShowOff(e.target.checked)} data-testid="dept-show-off" /> Show Switched Off
          </label>
          <button type="button" className="btn-primary flex items-center gap-1.5" onClick={() => setEditing('new')} disabled={editing === 'new'} data-testid="dept-add">
            <Plus size={15} /> Add Department
          </button>
        </div>
      </div>
      {editing && <DepartmentForm key={editing === 'new' ? 'new' : editing.id} dept={editing === 'new' ? null : editing} all={all} onDone={() => setEditing(null)} />}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the departments" testId="dept-load-error" />
      ) : !all.length ? (
        <EmptyState icon={Building2} title="No Departments Yet" text="Add the first one, then add people to it."
          action={<button type="button" className="btn-primary" onClick={() => setEditing('new')}>Add Department</button>} testid="dept-empty" />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm" data-testid="dept-table">
            <thead className="bg-slate-50 text-start text-slate-600">
              <tr>
                <th className="px-3 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Code</th>
                <th className="px-3 py-2 font-medium">Part Of</th>
                <th className="px-3 py-2 font-medium text-end">People</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {all.map((d) => (
                <tr key={d.id} data-testid={`dept-row-${d.id}`} className={d.is_active ? '' : 'text-slate-400'}>
                  <td className="px-3 py-2 font-medium [overflow-wrap:anywhere]">{d.name}</td>
                  <td className="px-3 py-2">{d.code || '—'}</td>
                  <td className="px-3 py-2">{d.parent_name || '—'}</td>
                  <td className="px-3 py-2 text-end">{d.headcount}</td>
                  <td className="px-3 py-2">{d.is_active ? 'Active' : 'Switched Off'}</td>
                  <td className="px-3 py-2">
                    <div className="flex justify-end gap-2 whitespace-nowrap">
                      {d.is_active && (
                        <button type="button" className="btn-secondary flex items-center gap-1 px-2 py-1 text-xs" onClick={() => setEditing(d)}
                          aria-label={`Edit ${d.name}`} data-testid={`dept-edit-${d.id}`}><Pencil size={13} /> Edit</button>
                      )}
                      <button type="button" className="btn-secondary px-2 py-1 text-xs" disabled={toggle.isPending}
                        onClick={() => (d.is_active ? off(d) : toggle.mutate(d))}
                        aria-label={`${d.is_active ? 'Switch off' : 'Switch on'} ${d.name}`} data-testid={`dept-${d.is_active ? 'off' : 'on'}-${d.id}`}>
                        {d.is_active ? 'Switch Off' : 'Switch On'}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
