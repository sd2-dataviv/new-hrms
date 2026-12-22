import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Copy, Pencil, Plus, Trash2, ShieldCheck } from 'lucide-react'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorText } from '../services/errors'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'
import { splitErrors, FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { useConfirm } from '../components/hiringCommon'
import { navItems } from '../components/Sidebar'

/* Roadmap 28 K: /settings/roles. Full Group HR builds HR roles from the areas (None / View / Change) and the
 * switches, or copies a built-in HR access or another role. Who has a role is set on the employee. */

const LEVELS = [['none', 'None'], ['view', 'View'], ['change', 'Change']]

function LevelPicker({ area, value, onChange, disabled }) {
  return (
    <div role="radiogroup" aria-label={area.label} className="inline-flex rounded-lg ring-1 ring-slate-200 overflow-hidden">
      {LEVELS.map(([k, label]) => {
        const on = (value || 'none') === k
        return (
          <button key={k} type="button" role="radio" aria-checked={on} disabled={disabled}
            onClick={() => onChange(k)} data-testid={`lvl-${area.key}-${k}`}
            className={`px-3 py-1 text-xs font-medium ${on ? (k === 'change' ? 'bg-brand-600 text-white' : k === 'view' ? 'bg-sky-600 text-white' : 'bg-slate-600 text-white') : 'bg-white text-slate-600 hover:bg-slate-50'} disabled:opacity-60`}>
            {label}
          </button>
        )
      })}
    </div>
  )
}

function MenuPreview({ areas }) {
  const pages = navItems.filter((i) => i.area && areas[i.area])
  return (
    <div className="rounded-lg bg-slate-50 p-3 text-sm" data-testid="role-preview">
      <p className="font-medium text-slate-700">HR Pages in Their Menu</p>
      {pages.length ? (
        <p className="mt-1 text-slate-600 [overflow-wrap:anywhere]">{pages.map((p) => p.label).join(', ')}</p>
      ) : <p className="mt-1 text-slate-500">None</p>}
      <p className="mt-1 text-xs text-slate-500">Plus everyone's own pages (attendance, leave, payslips, documents...).</p>
    </div>
  )
}

function Editor({ cat, start, onClose, canEdit }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => ({
    name: start?.name || '', description: start?.description || '',
    areas: { ...(start?.areas || {}) }, switches: { ...(start?.switches || {}) },
  }))
  const [first] = useState(f)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(f) !== JSON.stringify(first)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const editing = !!start?.id
  const { data: full } = useQuery({
    queryKey: ['hr-role', start?.id],
    queryFn: () => api.get(`/api/hr-access-roles/${start.id}`).then((r) => r.data),
    enabled: editing,
  })
  const setArea = (k, v) => {
    setF((x) => {
      const areas = { ...x.areas }
      if (v === 'none') delete areas[k]; else areas[k] = v
      return { ...x, areas }
    })
    setErrors((er) => ({ ...er, areas: undefined, switches: undefined }))
  }
  const setSwitch = (k, v) => { setF((x) => ({ ...x, switches: { ...x.switches, [k]: v } })); setErrors((er) => ({ ...er, switches: undefined })) }
  const setText = (k, v) => { setF({ ...f, [k]: v }); setErrors((er) => ({ ...er, [k]: undefined })) }
  // The server's checks (services/hr_access_roles.py _check)
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = checkForm(f, {
      name: { required: true, requiredText: 'Give the role a name', max: 80, plain: true },
      description: { max: 300 },
    })
    if (!Object.keys(f.areas).length) errs.areas = 'Give the role at least one area'
    if (f.switches.approve && !['payroll', 'expenses', 'compliance'].some((k) => f.areas[k] === 'change')) {
      errs.switches = 'Approve and pay needs Change on Payroll, Expenses or Compliance'
    }
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => (editing ? api.put(`/api/hr-access-roles/${start.id}`, f) : api.post('/api/hr-access-roles', f)),
    onSuccess: (r) => {
      toast.success(editing ? `Saved. ${r.data.people_count} ${r.data.people_count === 1 ? 'person has' : 'people have'} this role.` : 'Role created')
      qc.invalidateQueries({ queryKey: ['hr-roles'] })
      qc.invalidateQueries({ queryKey: ['hr-role-options'] })
      onClose()
    },
    onError: (e) => { const r = splitErrors(e, ['name', 'description', 'areas', 'switches'], 'Could not save the role'); setErrors(r.fields); setError(r.text); focusFirstError() },
  })
  const people = full?.people || []
  return (
    <form className="card p-5 space-y-4" data-testid="role-editor" noValidate onSubmit={submit}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h2 className="text-lg font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]">{editing ? `Edit ${start.name}` : 'New Role'}</h2>
        <button type="button" className="btn-secondary" onClick={close}>Close</button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="label label-req" htmlFor="role-name">Name</label>
          <input id="role-name" className="input" value={f.name} maxLength={80} disabled={!canEdit}
            onChange={(e) => setText('name', e.target.value)} data-testid="role-name" {...invalidProps('role-name', errors.name)} />
          {errors.name && <p id="role-name-error" className="field-error" role="alert">{errors.name}</p>}
        </div>
        <div>
          <label className="label" htmlFor="role-desc">What it is for</label>
          <input id="role-desc" className="input" value={f.description} maxLength={300} disabled={!canEdit}
            onChange={(e) => setText('description', e.target.value)} {...invalidProps('role-desc', errors.description)} />
          {errors.description && <p id="role-desc-error" className="field-error" role="alert">{errors.description}</p>}
        </div>
      </div>

      {errors.areas && <p id="role-areas-error" className="field-error" role="alert" tabIndex={-1} aria-invalid="true">{errors.areas}</p>}
      <div className="overflow-x-auto">
        <table className="min-w-full w-full text-sm">
          <thead>
            <tr className="text-start text-xs uppercase text-slate-500">
              <th className="py-2 pe-3">Area</th><th className="py-2 pe-3">Covers</th><th className="py-2">Access</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {cat.areas.map((a) => (
              <tr key={a.key}>
                <td className="py-2 pe-3 font-medium text-slate-800 whitespace-nowrap">{a.label}</td>
                <td className="py-2 pe-3 text-xs text-slate-500 min-w-[12rem]">{a.covers}</td>
                <td className="py-2"><LevelPicker area={a} value={f.areas[a.key]} onChange={(v) => setArea(a.key, v)} disabled={!canEdit} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-slate-800">Switches</legend>
        {cat.switches.map((s) => (
          <label key={s.key} className="flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={!!f.switches[s.key]} disabled={!canEdit}
              onChange={(e) => setSwitch(s.key, e.target.checked)} data-testid={`sw-${s.key}`} />
            {s.label}
          </label>
        ))}
        {errors.switches && <p className="field-error" role="alert" tabIndex={-1} aria-invalid="true">{errors.switches}</p>}
        <p className="text-xs text-slate-500">Giving HR access is never part of a role: only full Group HR does that.
          Which entities someone sees stays on the person (HR scope).</p>
      </fieldset>

      <MenuPreview areas={f.areas} />

      {editing && (
        <div className="text-sm" data-testid="role-people">
          <p className="font-medium text-slate-800">People With This Role ({people.length})</p>
          {people.length ? <p className="text-slate-600 [overflow-wrap:anywhere]">{people.map((p) => p.name).join(', ')}</p>
            : <p className="text-slate-500">Nobody yet. Give it on the employee's page (HR access).</p>}
          {people.length > 0 && <p className="text-xs text-amber-700 mt-1">A change applies to them on their next click.</p>}
        </div>
      )}

      <FormError text={error} testid="role-error" />
      {canEdit && (
        <div className="flex justify-end">
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="role-save">
            {save.isPending ? 'Saving…' : editing ? 'Save' : 'Create Role'}
          </button>
        </div>
      )}
    </form>
  )
}

export default function HRAccessRoles() {
  const { can } = useAuth()
  const canEdit = typeof can === 'function' && can('hr.full')
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)
  const cat = useQuery({ queryKey: ['hr-role-catalogue'], queryFn: () => api.get('/api/hr-access-roles/catalogue').then((r) => r.data) })
  const roles = useQuery({ queryKey: ['hr-roles'], queryFn: () => api.get('/api/hr-access-roles').then((r) => r.data) })
  const del = useMutation({
    mutationFn: (id) => api.delete(`/api/hr-access-roles/${id}`),
    onSuccess: () => { toast.success('Role deleted'); qc.invalidateQueries({ queryKey: ['hr-roles'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not delete the role')),
  })
  const [ask, dialog] = useConfirm()
  const copies = useMemo(() => [
    ...(cat.data?.templates || []).map((t) => ({ key: `t:${t.key}`, label: `${t.label} (built-in)`, areas: t.areas, switches: t.switches, name: `${t.label} copy` })),
    ...(roles.data || []).map((r) => ({ key: `r:${r.id}`, label: r.name, areas: r.areas, switches: r.switches, name: `${r.name} copy`, description: r.description })),
  ], [cat.data, roles.data])

  if (cat.isLoading || roles.isLoading) return <LoadingSpinner />
  if (cat.error || roles.error) return <LoadError error={cat.error || roles.error} />

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Roles and Access</h1>
        <p className="text-sm text-slate-600 mt-1">Build HR roles from the areas below, or copy one. Then give a role on the
          employee's page, under HR access. The four built-in HR accesses stay as they are.</p>
      </div>

      {canEdit && !editing && (
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-primary" onClick={() => setEditing({})} data-testid="role-new"><Plus className="h-4 w-4" /> New Role</button>
          <label className="sr-only" htmlFor="role-copy">Copy a role</label>
          <select id="role-copy" className="input w-full sm:w-auto" value="" data-testid="role-copy"
            onChange={(e) => { const c = copies.find((x) => x.key === e.target.value); if (c) setEditing({ name: c.name, description: c.description, areas: c.areas, switches: c.switches }) }}>
            <option value="">Copy from...</option>
            {copies.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
          </select>
        </div>
      )}

      {editing && <Editor key={editing.id || editing.name || 'new'} cat={cat.data} start={editing} canEdit={canEdit} onClose={() => setEditing(null)} />}

      <div className="card overflow-x-auto">
        <table className="min-w-full w-full text-sm" data-testid="roles-table">
          <thead className="bg-slate-50 text-start text-xs uppercase text-slate-500">
            <tr><th className="px-4 py-2">Role</th><th className="px-4 py-2">Areas</th><th className="px-4 py-2">People</th><th className="px-4 py-2"><span className="sr-only">Actions</span></th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {roles.data.length === 0 && (
              <tr><td colSpan={4}><EmptyState icon={ShieldCheck} title="No Roles Yet"
                text={canEdit ? 'Build one with New Role, or copy a built-in HR access.' : 'Full Group HR builds the roles; they show here.'} /></td></tr>
            )}
            {roles.data.map((r) => (
              <tr key={r.id}>
                <td className="px-4 py-2 min-w-[10rem]">
                  <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{r.name}</p>
                  {r.description && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{r.description}</p>}
                </td>
                <td className="px-4 py-2 text-xs text-slate-600 min-w-[12rem]">
                  {cat.data.areas.filter((a) => r.areas[a.key]).map((a) => `${a.label} (${r.areas[a.key] === 'change' ? 'change' : 'view'})`).join(', ')}
                </td>
                <td className="px-4 py-2">{r.people_count}</td>
                <td className="px-4 py-2 text-end whitespace-nowrap">
                  <button className="btn-secondary me-2" onClick={() => setEditing(r)} aria-label={`${canEdit ? 'Edit' : 'Open'} ${r.name}`}>
                    <Pencil className="h-4 w-4" /> {canEdit ? 'Edit' : 'Open'}
                  </button>
                  {canEdit && (
                    <>
                      <button className="btn-secondary me-2" aria-label={`Copy ${r.name}`}
                        onClick={() => setEditing({ name: `${r.name} copy`, description: r.description, areas: r.areas, switches: r.switches })}>
                        <Copy className="h-4 w-4" />
                      </button>
                      <button className="btn-secondary text-red-700" aria-label={`Delete ${r.name}`} disabled={r.people_count > 0 || del.isPending}
                        title={r.people_count > 0 ? 'Give these people another role first' : undefined}
                        onClick={async () => { if (await ask({ title: 'Delete Role?', text: `Delete the role ${r.name}?`, confirmLabel: 'Delete', danger: true })) del.mutate(r.id) }}>
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {dialog}
    </div>
  )
}
