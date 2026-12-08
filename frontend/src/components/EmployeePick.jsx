import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import api from '../services/api'

/* 34 S: people for a dropdown from GET /api/employees/pick (20 at a time, search as you type),
 * not the whole /api/employees list. HR: everyone in their scope; a manager: their team. */

export function useDebounced(value, ms = 250) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

const params = ({ q, includeInactive, roles, withPhone, limit }) => ({
  q: q || undefined, include_inactive: includeInactive || undefined, roles: roles || undefined,
  with_phone: withPhone || undefined, limit: limit || undefined,
})

// The first matches for `q` (nothing typed: the newest people)
export function usePick({ q = '', includeInactive, roles, withPhone, limit, enabled = true } = {}) {
  const p = params({ q: q.trim(), includeInactive, roles, withPhone, limit })
  return useQuery({
    queryKey: ['employees', 'pick', p],
    queryFn: ({ signal }) => api.get('/api/employees/pick', { params: p, signal }).then((r) => r.data),
    enabled, staleTime: 30_000, placeholderData: (prev) => prev,
  })
}

// These people (a chosen value, the people of a list), whatever the search shows
export function usePeopleByIds(ids, { withPhone } = {}) {
  const list = [...new Set((ids || []).filter((x) => x !== '' && x != null).map(String))].sort()
  return useQuery({
    queryKey: ['employees', 'pick', 'ids', list.join(','), !!withPhone],
    queryFn: () => api.get('/api/employees/pick', { params: { ids: list.join(','), with_phone: withPhone || undefined } }).then((r) => r.data),
    enabled: list.length > 0, staleTime: 60_000,
  })
}

const defaultLabel = (p) => `${p.name}${p.employee_code ? ` (${p.employee_code})` : ''}`

/* A <select> of people with a search box after it (the select keeps its id, label and test id).
 * onChange gets the select's change event and the person picked (or null). */
export default function EmployeePick({
  value, onChange, placeholder = 'Select employee…', optionLabel = defaultLabel, filter, exclude,
  includeInactive, roles, withPhone, limit, searchLabel = 'Search people', searchPlaceholder = 'Type a name or code to search',
  searchClassName = 'input mt-1 text-sm', testid, enabled = true, className = 'input', ...rest
}) {
  const [q, setQ] = useState('')
  const debounced = useDebounced(q)
  const found = usePick({ q: debounced, includeInactive, roles, withPhone, limit, enabled })
  const chosen = usePeopleByIds(value ? [value] : [], { withPhone })
  const options = useMemo(() => {
    const out = []
    const seen = new Set()
    for (const p of [...(chosen.data || []), ...(found.data || [])]) {
      if (seen.has(p.id) || (exclude != null && String(p.id) === String(exclude))) continue
      if (filter && String(p.id) !== String(value) && !filter(p)) continue
      seen.add(p.id)
      out.push(p)
    }
    return out
  }, [chosen.data, found.data, exclude, filter, value])
  const byId = useMemo(() => Object.fromEntries(options.map((p) => [String(p.id), p])), [options])
  return (
    <>
      <select value={value ?? ''} className={className} data-testid={testid}
        onChange={(e) => onChange?.(e, byId[e.target.value] || null)} {...rest}>
        {placeholder !== null && <option value="">{placeholder}</option>}
        {options.map((p) => <option key={p.id} value={p.id}>{optionLabel(p)}</option>)}
      </select>
      <input type="search" value={q} onChange={(e) => setQ(e.target.value)} aria-label={searchLabel} maxLength={100}
        placeholder={searchPlaceholder} className={searchClassName} disabled={rest.disabled}
        data-testid={testid ? `${testid}-search` : undefined} />
    </>
  )
}
