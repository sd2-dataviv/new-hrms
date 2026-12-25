import { useState } from 'react'
import { Plus, X } from 'lucide-react'

/* §66 phase 6: the rows of an HR scope: a company, narrowed by a site, a department and / or a division. All of a
 * row applies together; rows add up. `narrowOnly`: a row must name a site or a department (Organisation → HR Access
 * ticks whole companies and divisions above it). `rows`: [{entity_id, location_id, department_id, division_id}]. */
export default function ScopeRows({ rows, setRows, entities, sites, departments, narrowOnly = false, idPrefix = 'narrow',
  title = 'Only a Site or a Department', help = 'Each row shows only the people who match all of it (e.g. one site\'s Production team). Rows add up.' }) {
  const blank = { entity_id: '', location_id: '', department_id: '', division_id: '' }
  const [row, setRow] = useState(blank)
  const [err, setErr] = useState('')
  const ent = entities.find((e) => String(e.id) === row.entity_id)
  const entSites = sites.filter((l) => l.is_active !== false && ent && (l.entity_id === ent.id || (l.entity_id == null && ent.is_default)))
  const name = (list, id) => list.find((x) => x.id === id)?.name
  const label = (r) => {
    const e = entities.find((x) => x.id === r.entity_id)
    return [e?.name || `Company ${r.entity_id}`, r.division_id && name(e?.divisions || [], r.division_id),
      r.location_id && name(sites, r.location_id), r.department_id && name(departments, r.department_id)].filter(Boolean).join(' · ')
  }
  const add = () => {
    if (!row.entity_id) { setErr('Choose the company'); return }
    if (narrowOnly && !row.location_id && !row.department_id) { setErr('Choose a site or a department (for a whole company, tick it above)'); return }
    const r = Object.fromEntries(Object.entries(row).map(([k, v]) => [k, v ? Number(v) : null]))
    if (!rows.some((x) => JSON.stringify(x) === JSON.stringify(r))) setRows([...rows, r])
    setRow(blank)
    setErr('')
  }
  const sel = (k, text, options, extra = {}) => (
    <div className="min-w-0">
      <label className="label" htmlFor={`${idPrefix}-${k}`}>{text}</label>
      <select id={`${idPrefix}-${k}`} className="input" value={row[k]} disabled={extra.disabled}
        onChange={(e) => { setRow({ ...row, [k]: e.target.value, ...(k === 'entity_id' ? { location_id: '', division_id: '' } : {}) }); setErr('') }}>
        <option value="">{extra.any || 'Any'}</option>
        {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select>
    </div>
  )
  return (
    <div className={narrowOnly ? 'border-t border-slate-200 pt-3 space-y-2' : 'space-y-2'} data-testid={`${idPrefix}-rows`}>
      <p className="text-sm font-medium text-slate-800">{title}</p>
      <p className="text-xs text-slate-500">{help}</p>
      {rows.length > 0 && (
        <ul className="space-y-1">
          {rows.map((r, i) => (
            <li key={i} className="flex items-center gap-2 text-sm" data-testid={`${idPrefix}-row-${i}`}>
              <span className="flex-1 min-w-0 [overflow-wrap:anywhere]">{label(r)}</span>
              <button type="button" className="btn-icon text-slate-500 hover:bg-slate-100" aria-label={`Remove ${label(r)}`} title="Remove"
                onClick={() => setRows(rows.filter((_, j) => j !== i))}><X size={14} aria-hidden="true" /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="grid gap-2 sm:grid-cols-2">
        {sel('entity_id', 'Company', entities.filter((e) => e.is_active), { any: 'Choose…' })}
        {sel('location_id', 'Site', entSites, { disabled: !ent })}
        {sel('department_id', 'Department', departments)}
        {sel('division_id', 'Division', ent?.divisions || [], { disabled: !ent || !(ent.divisions || []).length })}
      </div>
      {err && <p className="field-error" role="alert">{err}</p>}
      <button type="button" className="btn-secondary text-xs" onClick={add} data-testid={`${idPrefix}-add`}><Plus size={13} aria-hidden="true" /> Add Row</button>
    </div>
  )
}
