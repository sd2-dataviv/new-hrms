import { useQuery } from '@tanstack/react-query'
import api from '../services/api'

/* Phase 10 B: extra fields HR adds to the employee record (Organisation > Custom fields).
 *
 *   useCustomFields({ includeInactive })   the definitions, sorted
 *   <CustomFieldInputs fields values onChange errors />   one input per field (id cf-input-<key>)
 *   customPayload(fields, values, initial)   the `custom` object to send (only changed keys; empty -> null)
 *   customValueText(field, value, fmtDate)   "Yes" / "12 Mar 2025" / "O+"
 */

export const FIELD_TYPES = [
  ['text', 'Text'], ['number', 'Number'], ['date', 'Date'], ['select', 'Pick from a list'], ['boolean', 'Yes / No'],
]

export function useCustomFields({ includeInactive = false, enabled = true } = {}) {
  return useQuery({
    queryKey: ['custom-fields', 'employee', includeInactive],
    queryFn: () => api.get(`/api/custom-fields?entity=employee&include_inactive=${includeInactive}`).then((r) => r.data),
    select: (rows) => [...(rows || [])].sort((a, b) => (a.sort ?? 0) - (b.sort ?? 0) || a.id - b.id),
    staleTime: 60_000,
    enabled,
  })
}

// What a value looks like in the form (strings for inputs, booleans for checkboxes)
export function formValue(field, value) {
  if (field.type === 'boolean') return value === true || value === 'true'
  if (value === null || value === undefined) return ''
  return String(value)
}

// What is sent to the server; null = empty / remove
function sendValue(field, raw) {
  if (field.type === 'boolean') return raw === true || raw === 'true'
  if (raw === null || raw === undefined) return null
  const s = String(raw).trim()
  if (s === '') return null
  if (field.type === 'number') return Number.isFinite(Number(s)) ? Number(s) : s    // a bad number: the server says why
  return s
}

export function initialCustom(fields, custom) {
  return Object.fromEntries((fields || []).map((f) => [f.key, formValue(f, custom?.[f.key])]))
}

/* Create (no `initial`): every filled value (a checkbox only when ticked). Edit: only the keys that changed. */
export function customPayload(fields, values, initial) {
  const out = {}
  for (const f of fields || []) {
    const now = sendValue(f, values?.[f.key])
    if (initial) {
      const before = sendValue(f, initial[f.key])
      if (now !== before) out[f.key] = now
    } else if (now !== null && now !== false) {
      out[f.key] = now
    }
  }
  return out
}

export function customValueText(field, value, fmtDate) {
  if (value === null || value === undefined || value === '') return null
  if (field?.type === 'boolean') return value === true || value === 'true' ? 'Yes' : 'No'
  if (field?.type === 'date') {
    const s = String(value)
    const d = new Date(s.length === 10 ? `${s}T12:00:00` : s)
    if (Number.isNaN(d.getTime())) return s
    return fmtDate ? fmtDate(d, { day: 'numeric', month: 'short', year: 'numeric' })
      : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
  }
  return String(value)
}

// idPrefix: when one page shows several of these (Phase 11 A journey form tasks), each gets its own ids
export function CustomFieldInputs({ fields, values, onChange, errors = {}, disabled = false, idPrefix = 'cf-input' }) {
  const set = (key, v) => onChange({ ...values, [key]: v })
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
      {fields.map((f) => {
        const id = `${idPrefix}-${f.key}`
        const err = errors[`custom.${f.key}`]
        const described = [f.help && `${id}-help`, err && `${id}-error`].filter(Boolean).join(' ') || undefined
        const common = { id, disabled, 'aria-invalid': err ? true : undefined, 'aria-describedby': described }
        const v = values?.[f.key]
        return (
          <div key={f.key} className={f.type === 'boolean' ? 'sm:pt-6' : ''}>
            {f.type === 'boolean' ? (
              <label htmlFor={id} className="flex items-center gap-2 text-sm text-slate-700">
                <input type="checkbox" {...common} checked={v === true} onChange={(e) => set(f.key, e.target.checked)} />
                {f.label}{f.required && <span className="text-red-600" aria-hidden="true"> *</span>}
              </label>
            ) : (
              <>
                <label className="label" htmlFor={id}>
                  {f.label}{f.required && <span className="text-red-600" aria-hidden="true"> *</span>}
                  {f.required && <span className="sr-only"> (required)</span>}
                </label>
                {f.type === 'select' ? (
                  <select {...common} className="input" required={f.required} value={v ?? ''} onChange={(e) => set(f.key, e.target.value)}>
                    <option value="">— Not set —</option>
                    {(f.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
                    {v && !(f.options || []).includes(v) && <option value={v}>{v}</option>}
                  </select>
                ) : (
                  <input {...common} className="input" required={f.required}
                    type={f.type === 'number' ? 'number' : f.type === 'date' ? 'date' : 'text'}
                    step={f.type === 'number' ? 'any' : undefined} maxLength={f.type === 'text' ? 500 : undefined}
                    value={v ?? ''} onChange={(e) => set(f.key, e.target.value)} />
                )}
              </>
            )}
            {f.help && <p id={`${id}-help`} className="text-xs text-slate-400 mt-1">{f.help}</p>}
            {err && <p id={`${id}-error`} className="text-xs text-red-600 mt-1" data-testid={idPrefix === 'cf-input' ? `cf-error-${f.key}` : `${idPrefix}-error-${f.key}`}>{err}</p>}
          </div>
        )
      })}
    </div>
  )
}
