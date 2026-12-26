import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { Modal } from './salaryCommon'
import { Field } from './hiringCommon'

/* A simple add / edit dialog built from a field list (first made for CCTV Setup, roadmap 68; shared since §76).
 *   fields: [key, label, kind, options?, rules?]; kind: text, number, textarea, select, select-id, list, bool,
 *   hours, readonly. POST to `path` (new) or PUT `${path}/${row.id}`; `queryKey` is refreshed after a save. */

export function useSave(path, onDone, queryKey) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }) => (id ? api.put(`${path}/${id}`, body) : api.post(path, body)).then((r) => r.data),
    onSuccess: (data) => { if (queryKey) qc.invalidateQueries({ queryKey }); onDone(data) },
  })
}

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export function FormModal({ title, path, row, fields, blank, onClose, onSaved, testid, queryKey, extra }) {
  const [f, setF] = useState(() => ({ ...blank, ...(row || {}) }))
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const save = useSave(path, (data) => { toast.success('Saved'); onSaved?.(data); onClose() }, queryKey)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const rules = Object.fromEntries(fields.filter(([, , , , r]) => r).map(([k, label, , , r]) => [k, { label, ...r }]))
    const errs = checkForm(f, rules)
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    const body = { ...(extra || {}) }
    for (const [k, , kind] of fields) {
      if (kind === 'readonly') continue
      const v = f[k]
      body[k] = kind === 'number' ? (v === '' || v == null ? null : Number(v)) : kind === 'select-id' ? (v ? Number(v) : null)
        : kind === 'list' ? String(v || '').split(',').map((x) => x.trim()).filter(Boolean) : v
    }
    save.mutate({ id: row?.id, body }, {
      onError: (err) => { const fe = fieldErrors(err); setErrors(fe); setFormErr(Object.keys(fe).length ? '' : errorText(err, 'Could not save it')); focusFirstError() },
    })
  }
  return (
    <Modal title={title} titleId={`${testid}-title`} onClose={onClose} testid={testid}>
      <form onSubmit={submit} noValidate className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {fields.map(([k, label, kind, options, r]) => {
            const id = `${testid}-${k}`
            const common = { id, ...invalidProps(id, errors[k]), 'data-testid': id }
            if (kind === 'readonly') return null
            if (kind === 'bool') {
              return <label key={k} className="flex items-center gap-2 text-sm sm:col-span-2 min-h-11 sm:min-h-0"><input type="checkbox" checked={!!f[k]} onChange={(e) => set(k, e.target.checked)} data-testid={id} /> {label}</label>
            }
            if (kind === 'hours') {
              const h = f[k] || {}
              const on = !!h.start
              return (
                <fieldset key={k} className="sm:col-span-2 rounded-lg border border-slate-200 p-3 space-y-2">
                  <legend className="text-sm font-medium text-slate-800 px-1">{label}</legend>
                  <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={on} onChange={(e) => set(k, e.target.checked ? { start: '09:00', end: '18:00', days: [0, 1, 2, 3, 4, 5] } : null)} data-testid={`${id}-on`} /> Set opening hours</label>
                  {on && (
                    <div className="flex flex-wrap items-end gap-3">
                      <div><label htmlFor={`${id}-start`} className="label">Opens</label><input id={`${id}-start`} type="time" className="input" value={h.start} onChange={(e) => set(k, { ...h, start: e.target.value })} /></div>
                      <div><label htmlFor={`${id}-end`} className="label">Closes</label><input id={`${id}-end`} type="time" className="input" value={h.end} onChange={(e) => set(k, { ...h, end: e.target.value })} /></div>
                      <div className="flex flex-wrap gap-2" role="group" aria-label="Days">
                        {DAYS.map((d, i) => (
                          <label key={d} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={(h.days || []).includes(i)}
                            onChange={(e) => set(k, { ...h, days: e.target.checked ? [...(h.days || []), i].sort() : (h.days || []).filter((x) => x !== i) })} /> {d}</label>
                        ))}
                      </div>
                    </div>
                  )}
                  {errors[k] && <p className="field-error" role="alert">{errors[k]}</p>}
                </fieldset>
              )
            }
            return (
              <div key={k} className={kind === 'textarea' ? 'sm:col-span-2' : ''}>
                <Field id={id} label={label} required={r?.required} error={errors[k]}>
                  {kind === 'textarea' ? <textarea className="input" rows={2} maxLength={300} value={f[k] || ''} onChange={(e) => set(k, e.target.value)} {...common} />
                    : kind === 'select' || kind === 'select-id' ? (
                      <select className="input min-h-11 sm:min-h-0" value={f[k] ?? ''} onChange={(e) => set(k, e.target.value)} {...common}>
                        <option value="">Choose…</option>
                        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                      </select>
                    ) : <input className="input min-h-11 sm:min-h-0" type={kind === 'number' ? 'number' : 'text'} step={kind === 'number' ? 'any' : undefined}
                      value={kind === 'list' && Array.isArray(f[k]) ? f[k].join(', ') : f[k] ?? ''} onChange={(e) => set(k, e.target.value)} {...common} />}
                </Field>
              </div>
            )
          })}
        </div>
        {formErr && <p className="field-error" role="alert">{formErr}</p>}
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid={`${testid}-save`}>
            {save.isPending ? <><Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> Saving…</> : 'Save'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
