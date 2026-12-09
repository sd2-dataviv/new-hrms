import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Pencil, Loader2, X, ArrowUp, ArrowDown, ListPlus } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { ifMatch } from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { errorText, fieldErrors } from '../services/errors'
import { FIELD_TYPES, useCustomFields } from './CustomFields'
import EmptyState from './EmptyState'
import { confirmDiscard, focusFirstError } from '../services/validate'

/* Phase 10 B: Organisation > Custom fields. HR adds extra details to every employee
 * record (blood group, uniform size, ...). Key and type are fixed once added. */

const TYPE_LABEL = Object.fromEntries(FIELD_TYPES)
const EMPTY = { label: '', type: 'text', options: '', required: false, help: '', show_in_list: false, employee_editable: false }
const lines = (text) => text.split('\n').map((s) => s.trim()).filter(Boolean)
const optionsError = (errs) => Object.entries(errs).find(([k]) => k === 'options' || k.startsWith('options.'))?.[1]
// the server's limits: a name of 2 to 80 characters, 1 to 100 different choices
function checkCustom(form, type) {
  const errs = {}
  const label = form.label.trim()
  if (!label) errs.label = 'Name the field, e.g. Blood group'
  else if (label.length < 2) errs.label = 'At least 2 characters'
  if (type === 'select') {
    const opts = [...new Set(lines(form.options))]
    if (!opts.length) errs.options = 'Add at least one choice, one per line.'
    else if (opts.length > 100) errs.options = 'At most 100 choices'
  }
  return errs
}

function FieldError({ id, text }) {
  if (!text) return null
  return <p id={id} className="field-error">{text}</p>
}

function Flags({ form, setForm, prefix }) {
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-2">
      <label className="flex items-center gap-2 text-sm" htmlFor={`${prefix}-required`}>
        <input id={`${prefix}-required`} type="checkbox" checked={form.required} onChange={(e) => setForm({ ...form, required: e.target.checked })} />
        Required
      </label>
      <label className="flex items-center gap-2 text-sm" htmlFor={`${prefix}-list`}>
        <input id={`${prefix}-list`} type="checkbox" checked={form.show_in_list} onChange={(e) => setForm({ ...form, show_in_list: e.target.checked })} />
        Show in the employee list
      </label>
      <label className="flex items-center gap-2 text-sm" htmlFor={`${prefix}-self`}>
        <input id={`${prefix}-self`} type="checkbox" checked={form.employee_editable} onChange={(e) => setForm({ ...form, employee_editable: e.target.checked })} />
        The employee may fill this in themselves
      </label>
    </div>
  )
}

function AddField({ nextSort }) {
  const qc = useQueryClient()
  const [form, setForm] = useState(EMPTY)
  const [errors, setErrors] = useState({})
  const add = useMutation({
    mutationFn: (body) => api.post('/api/custom-fields', body).then((r) => r.data),
    onSuccess: (f) => {
      qc.invalidateQueries({ queryKey: ['custom-fields'] })
      toast.success(`Field ${f?.label || form.label} added`)
      setForm(EMPTY)
      setErrors({})
    },
    onError: (e) => {
      if (e?.response?.status === 409) {     // the name makes a key another field already has: say it on the name
        setErrors({ label: `There is already a field called “${form.label.trim()}” (it may be switched off). Use another name.` })
        document.getElementById('cf-label')?.focus()
        return
      }
      setErrors(fieldErrors(e))
      toast.error(errorText(e, 'Could not add the field'))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const body = {
      label: form.label.trim(), type: form.type, required: form.required, help: form.help.trim() || null,
      show_in_list: form.show_in_list, employee_editable: form.employee_editable, sort: Math.min(1000, nextSort),
    }
    const errs = checkCustom(form, form.type)
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    if (form.type === 'select') body.options = lines(form.options)
    add.mutate(body)
  }
  const optErr = optionsError(errors)
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" data-testid="custom-field-form">
      <p className="text-sm font-semibold text-slate-900 flex items-center gap-2"><ListPlus size={16} className="text-brand-600" aria-hidden="true" /> Add a Field</p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="label label-req" htmlFor="cf-label">Name of the field</label>
          <input id="cf-label" className="input" required minLength={2} maxLength={80} placeholder="e.g. Blood group"
            aria-invalid={errors.label || errors.key ? true : undefined} aria-describedby={errors.label || errors.key ? 'cf-label-error' : undefined}
            value={form.label} onChange={(e) => { setForm({ ...form, label: e.target.value }); setErrors((x) => ({ ...x, label: undefined, key: undefined })) }} />
          <FieldError id="cf-label-error" text={errors.label || errors.key} />
        </div>
        <div>
          <label className="label" htmlFor="cf-type">Kind of answer</label>
          <select id="cf-type" className="input" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
            {FIELD_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <p className="text-xs text-slate-400 mt-1">Can't be changed after the field is added.</p>
        </div>
        {form.type === 'select' && (
          <div className="sm:col-span-2">
            <label className="label label-req" htmlFor="cf-options">Choices <span className="font-normal text-slate-400">(one per line)</span></label>
            <textarea id="cf-options" className="input" rows={4} placeholder={'A+\nA-\nB+\nO+'}
              aria-invalid={optErr ? true : undefined} aria-describedby={optErr ? 'cf-options-error' : undefined}
              value={form.options} onChange={(e) => { setForm({ ...form, options: e.target.value }); setErrors((x) => ({ ...x, options: undefined })) }} />
            <FieldError id="cf-options-error" text={optErr} />
          </div>
        )}
        <div className="sm:col-span-2">
          <label className="label" htmlFor="cf-help">Help text <span className="font-normal text-slate-400">(optional, shown under the field)</span></label>
          <input id="cf-help" className="input" maxLength={200} placeholder="e.g. As on the medical certificate"
            aria-invalid={errors.help ? true : undefined} aria-describedby={errors.help ? 'cf-help-error' : undefined}
            value={form.help} onChange={(e) => setForm({ ...form, help: e.target.value })} />
          <FieldError id="cf-help-error" text={errors.help} />
        </div>
      </div>
      <Flags form={form} setForm={setForm} prefix="cf" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="submit" className="btn-primary" disabled={add.isPending}>
          {add.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />} {add.isPending ? 'Adding…' : 'Add Field'}
        </button>
      </div>
    </form>
  )
}

function EditField({ field, onClose }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({
    label: field.label, options: (field.options || []).join('\n'), help: field.help || '',
    required: !!field.required, show_in_list: !!field.show_in_list, employee_editable: !!field.employee_editable,
  })
  const [errors, setErrors] = useState({})
  const dirty = form.label !== field.label || form.options !== (field.options || []).join('\n') || form.help !== (field.help || '')
    || form.required !== !!field.required || form.show_in_list !== !!field.show_in_list || form.employee_editable !== !!field.employee_editable
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/custom-fields/${field.id}`, body, ifMatch(field.version)).then((r) => r.data),
    onSuccess: (f) => { qc.invalidateQueries({ queryKey: ['custom-fields'] }); toast.success(`Field ${f?.label || form.label} saved`); onClose() },
    onError: (e) => { if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['custom-fields'] }); setErrors(fieldErrors(e)); toast.error(errorText(e, 'Could not save the field')) },
  })
  const submit = (e) => {
    e.preventDefault()
    const body = { label: form.label.trim(), help: form.help.trim() || null, required: form.required,
      show_in_list: form.show_in_list, employee_editable: form.employee_editable }
    const errs = checkCustom(form, field.type)
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    if (field.type === 'select') body.options = lines(form.options)
    save.mutate(body)
  }
  const optErr = optionsError(errors)
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}
      onKeyDown={(e) => e.key === 'Escape' && close()}>
      <form onSubmit={submit} noValidate role="dialog" aria-modal="true" aria-labelledby="cf-edit-title"
        className="bg-white rounded-2xl shadow-pop w-full max-w-md p-6 space-y-3 max-h-[92vh] overflow-y-auto" data-testid="custom-field-edit">
        <div className="flex justify-between items-center gap-2">
          <h2 id="cf-edit-title" className="text-base font-semibold min-w-0 [overflow-wrap:anywhere]">Edit {field.label}</h2>
          <button type="button" onClick={close} aria-label="Close" className="p-1 text-slate-400 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center"><X size={18} aria-hidden="true" /></button>
        </div>
        <p className="text-xs text-slate-500">Kind: {TYPE_LABEL[field.type] || field.type} · key <span className="font-mono" dir="ltr">{field.key}</span> (these stay the same)</p>
        <div>
          <label className="label label-req" htmlFor="cf-edit-label">Name of the field</label>
          <input id="cf-edit-label" className="input" required minLength={2} maxLength={80} autoFocus
            aria-invalid={errors.label ? true : undefined} aria-describedby={errors.label ? 'cf-edit-label-error' : undefined}
            value={form.label} onChange={(e) => { setForm({ ...form, label: e.target.value }); setErrors((x) => ({ ...x, label: undefined })) }} />
          <FieldError id="cf-edit-label-error" text={errors.label} />
        </div>
        {field.type === 'select' && (
          <div>
            <label className="label label-req" htmlFor="cf-edit-options">Choices <span className="font-normal text-slate-400">(one per line)</span></label>
            <textarea id="cf-edit-options" className="input" rows={5} value={form.options}
              aria-invalid={optErr ? true : undefined} aria-describedby={optErr ? 'cf-edit-options-error' : undefined}
              onChange={(e) => { setForm({ ...form, options: e.target.value }); setErrors((x) => ({ ...x, options: undefined })) }} />
            <p className="text-xs text-slate-400 mt-1">Removing a choice keeps it on the people who already have it.</p>
            <FieldError id="cf-edit-options-error" text={optErr} />
          </div>
        )}
        <div>
          <label className="label" htmlFor="cf-edit-help">Help text</label>
          <input id="cf-edit-help" className="input" maxLength={200} value={form.help} onChange={(e) => setForm({ ...form, help: e.target.value })} />
          <FieldError id="cf-edit-help-error" text={errors.help} />
        </div>
        <Flags form={form} setForm={setForm} prefix="cf-edit" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </div>
  )
}

export default function CustomFieldsAdmin() {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)
  const { data: fields = [], isLoading, isError, error, refetch, isFetching } = useCustomFields({ includeInactive: true })
  const update = useMutation({
    mutationFn: ({ id, body }) => api.put(`/api/custom-fields/${id}`, body).then((r) => r.data),
    onSettled: () => qc.invalidateQueries({ queryKey: ['custom-fields'] }),
  })
  const toggle = (f, on) => update.mutate({ id: f.id, body: { is_active: on } }, {
    onSuccess: () => toast.success(on ? `${f.label} is shown again` : `${f.label} is hidden (values are kept)`),
    onError: (e) => toast.error(errorText(e, 'Could not change the field')),
  })
  // Swap with the neighbour, then number them 10, 20, 30 ... so equal sorts can't get stuck
  const move = async (index, by) => {
    const order = [...fields]
    const j = index + by
    if (j < 0 || j >= order.length) return
    ;[order[index], order[j]] = [order[j], order[index]]
    try {
      for (let i = 0; i < order.length; i += 1) {
        const sort = Math.min(1000, (i + 1) * 10)
        if (order[i].sort !== sort) await api.put(`/api/custom-fields/${order[i].id}`, { sort })
      }
    } catch (e) {
      toast.error(errorText(e, 'Could not change the order'))
    }
    qc.invalidateQueries({ queryKey: ['custom-fields'] })
  }
  const nextSort = fields.length ? Math.max(...fields.map((f) => f.sort || 0)) + 10 : 10

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">Extra details kept on every employee, such as blood group or uniform size. They appear under "More details" when adding or editing a person. Turning a field off hides it; the values already filled in are kept.</p>
      {isLoading ? <LoadingSpinner /> : isError ? (
        <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the custom fields" testId="custom-fields-load-error" />
      ) : (
        <div className="card divide-y divide-slate-100" data-testid="custom-fields">
          {fields.length === 0 && <EmptyState icon={ListPlus} title="No custom fields yet" text="Add the first one below." testid="custom-fields-empty" compact />}
          {fields.map((f, i) => (
            <div key={f.id} className={`flex flex-wrap items-center gap-3 p-4 ${f.is_active ? '' : 'is-off'}`} data-testid={`custom-field-${f.key}`}>
              <div className="flex flex-col">
                <button type="button" className="p-0.5 text-slate-400 hover:text-brand-600 disabled:opacity-30" disabled={i === 0}
                  aria-label={`Move ${f.label} up`} onClick={() => move(i, -1)}><ArrowUp size={14} /></button>
                <button type="button" className="p-0.5 text-slate-400 hover:text-brand-600 disabled:opacity-30" disabled={i === fields.length - 1}
                  aria-label={`Move ${f.label} down`} onClick={() => move(i, 1)}><ArrowDown size={14} /></button>
              </div>
              <div className="min-w-0 flex-1">
                <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">
                  {f.label}
                  <span className="ms-2 font-mono text-xs font-normal text-slate-400" dir="ltr">{f.key}</span>
                </p>
                <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
                  {TYPE_LABEL[f.type] || f.type}
                  {f.type === 'select' && f.options?.length > 0 && <>: {f.options.slice(0, 8).join(', ')}{f.options.length > 8 ? ` +${f.options.length - 8} more` : ''}</>}
                  {f.help && <> · {f.help}</>}
                </p>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {f.required && <span className="px-2 py-0.5 rounded-full text-[11px] bg-red-50 text-red-700">Required</span>}
                  {f.show_in_list && <span className="px-2 py-0.5 rounded-full text-[11px] bg-slate-100 text-slate-600">In the list</span>}
                  {f.employee_editable && <span className="px-2 py-0.5 rounded-full text-[11px] bg-emerald-50 text-emerald-700">Employee may edit</span>}
                  {!f.is_active && <span className="px-2 py-0.5 rounded-full text-[11px] bg-slate-100 text-slate-500">Off</span>}
                </div>
              </div>
              <label className="flex items-center gap-2 text-sm text-slate-600" htmlFor={`cf-active-${f.id}`}>
                <input id={`cf-active-${f.id}`} type="checkbox" checked={!!f.is_active} aria-label={`Active ${f.label}`}
                  onChange={(e) => toggle(f, e.target.checked)} />
                Active
              </label>
              <button type="button" className="p-1.5 text-slate-400 hover:text-brand-600" aria-label={`Edit ${f.label}`} onClick={() => setEditing(f)}>
                <Pencil size={15} />
              </button>
            </div>
          ))}
        </div>
      )}
      <AddField nextSort={nextSort} />
      {editing && <EditField field={editing} onClose={() => setEditing(null)} />}
    </div>
  )
}
