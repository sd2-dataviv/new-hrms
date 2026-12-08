/* Phase 11 D: a company's employee code series (Organisation → Entities).
 * The Day-1 hire takes the next code, e.g. PN-2026-0001. Existing codes never change. */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Hash, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { focusFirstError } from '../services/validate'

export function useCodeSeries(enabled = true) {
  return useQuery({ queryKey: ['code-series'], queryFn: () => api.get('/api/hiring/code-series').then((r) => r.data), enabled })
}

const preview = (f) => {
  const p = (f.prefix || '').trim().toUpperCase() || 'XX'
  const n = String(Math.max(1, Number(f.next_seq) || 1)).padStart(Number(f.digits) || 4, '0')
  return f.with_year ? `${p}-${new Date().getFullYear()}-${n}` : `${p}-${n}`
}

export default function CodeSeries({ entity, canEdit }) {
  const qc = useQueryClient()
  const list = useCodeSeries()
  const row = (list.data || []).find((r) => r.entity_id === entity.id)
  const [form, setForm] = useState(null)
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/hiring/code-series/${entity.id}`, body).then((r) => r.data),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ['code-series'] })
      toast.success(`Next code for ${entity.name}: ${d.next_code || 'off'}`)
      setForm(null)
      setErrors({})
    },
    onError: (e) => {
      const f = fieldErrors(e)
      setErrors(Object.keys(f).length ? f : { form: errorText(e, 'Could not save the code series') })
      focusFirstError()
    },
  })
  const start = () => {
    setErrors({})
    setForm(row?.set ? { prefix: row.prefix, with_year: row.with_year, digits: row.digits, next_seq: '', is_active: row.is_active }
      : { prefix: '', with_year: true, digits: 4, next_seq: '', is_active: true })
  }
  const submit = (e) => {
    e.preventDefault()
    const prefix = form.prefix.trim().toUpperCase()
    const errs = {}
    if (!/^[A-Z0-9]{1,12}$/.test(prefix)) errs.prefix = 'Letters and digits only (up to 12), e.g. PN'
    if (form.next_seq !== '' && !(Number.isInteger(Number(form.next_seq)) && Number(form.next_seq) >= 1)) errs.next_seq = 'A whole number from 1'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate({ prefix, with_year: form.with_year, digits: Number(form.digits), is_active: form.is_active,
      ...(form.next_seq !== '' ? { next_seq: Number(form.next_seq) } : {}) })
  }
  const id = `cs-${entity.id}`

  return (
    <div className="text-sm" data-testid={`code-series-${entity.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-slate-500 flex items-center gap-1"><Hash size={12} aria-hidden="true" /> Employee codes:</span>
        {list.isLoading ? <Loader2 size={12} className="animate-spin text-slate-400" /> : row?.set ? (
          <span className="text-xs text-slate-700">next <span className="font-mono" dir="ltr">{row.next_code || '— (off)'}</span></span>
        ) : <span className="text-xs text-amber-700">not set: Day-1 hires here wait until it is</span>}
        {canEdit && !form && <button type="button" className="text-xs text-brand-700 hover:underline" onClick={start} data-testid={`${id}-edit`}>{row?.set ? 'Change' : 'Set Up'}</button>}
      </div>
      {form && (
        <form onSubmit={submit} noValidate className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2 max-w-xl" data-testid={`${id}-form`}>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div className="col-span-2 sm:col-span-1">
              <label htmlFor={`${id}-prefix`} className="label">Prefix</label>
              <input id={`${id}-prefix`} className="input uppercase" maxLength={12} value={form.prefix} placeholder="PN"
                onChange={(e) => { setForm({ ...form, prefix: e.target.value }); setErrors((x) => ({ ...x, prefix: undefined })) }}
                aria-invalid={errors.prefix ? true : undefined} aria-describedby={errors.prefix ? `${id}-prefix-error` : undefined} />
              {errors.prefix && <p id={`${id}-prefix-error`} className="field-error" role="alert">{errors.prefix}</p>}
            </div>
            <div>
              <label htmlFor={`${id}-digits`} className="label">Digits</label>
              <select id={`${id}-digits`} className="input" value={form.digits} onChange={(e) => setForm({ ...form, digits: e.target.value })}>
                {[3, 4, 5, 6].map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor={`${id}-next`} className="label">Start at <span className="font-normal text-slate-400">(optional)</span></label>
              <input id={`${id}-next`} type="number" inputMode="numeric" min={1} step={1} className="input" value={form.next_seq} placeholder={row?.set ? String(row.next_seq) : '1'}
                onChange={(e) => { setForm({ ...form, next_seq: e.target.value }); setErrors((x) => ({ ...x, next_seq: undefined })) }}
                aria-invalid={errors.next_seq ? true : undefined} aria-describedby={errors.next_seq ? `${id}-next-error` : undefined} />
              {errors.next_seq && <p id={`${id}-next-error`} className="field-error" role="alert">{errors.next_seq}</p>}
            </div>
            <label className="flex items-center gap-2 text-xs self-end pb-2" htmlFor={`${id}-year`}>
              <input id={`${id}-year`} type="checkbox" checked={form.with_year} onChange={(e) => setForm({ ...form, with_year: e.target.checked })} />
              Year in the code
            </label>
          </div>
          <label className="flex items-center gap-2 text-xs" htmlFor={`${id}-on`}>
            <input id={`${id}-on`} type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
            On (Day-1 hires take the next code)
          </label>
          {!form.is_active && (
            <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded px-2 py-1" role="note" data-testid={`${id}-off`}>
              Off: Day-1 hires at {entity.name} wait until it is on. Tick “On” to use it.
            </p>
          )}
          <p className="text-xs text-slate-500">Next code: <span className="font-mono" dir="ltr">{preview(form)}</span>
            {form.with_year ? ' · the count starts again each year' : ''}. Codes already given are never changed; one someone typed by hand is skipped.</p>
          {errors.form && <p className="text-sm text-red-700" role="alert">{errors.form}</p>}
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary text-xs" onClick={() => setForm(null)}>Cancel</button>
            <button type="submit" className="btn-primary text-xs" disabled={save.isPending} data-testid={`${id}-save`}>
              {save.isPending && <Loader2 size={13} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
            </button>
          </div>
        </form>
      )}
    </div>
  )
}
