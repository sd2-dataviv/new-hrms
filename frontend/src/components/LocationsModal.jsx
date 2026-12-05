import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { X, Loader2, Plus, Star, Pencil, Check, MapPinned } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import GeofenceEditor from './GeofenceEditor'
import { fmtDistance } from '../services/geo'
import { errorText } from '../services/errors'

// India: minimum wage, Professional Tax and LWF follow the site's state (Phase 6 B)
const INDIAN_STATES = ['Andhra Pradesh', 'Assam', 'Bihar', 'Chhattisgarh', 'Delhi', 'Goa', 'Gujarat', 'Haryana',
  'Himachal Pradesh', 'Jharkhand', 'Karnataka', 'Kerala', 'Madhya Pradesh', 'Maharashtra', 'Odisha', 'Punjab',
  'Rajasthan', 'Tamil Nadu', 'Telangana', 'Uttar Pradesh', 'Uttarakhand', 'West Bengal']

const FENCE_TONE = { off: 'bg-slate-100 text-slate-500', lenient: 'bg-amber-100 text-amber-700', strict: 'bg-red-100 text-red-700' }
const fenceLabel = (loc) => {
  if (loc.latitude == null) return 'Not set'
  const size = loc.polygon?.length >= 3 ? 'area' : fmtDistance(loc.radius_m)
  return loc.geofence_mode === 'off' ? `Off · ${size}` : `${loc.geofence_mode[0].toUpperCase()}${loc.geofence_mode.slice(1)} · ${size}`
}

/* Office locations and the timezone each one's attendance is kept in (HR Head).
 * Employees without a location use the default one. */
export default function LocationsModal({ onClose }) {
  const qc = useQueryClient()
  const [draft, setDraft] = useState({ name: '', timezone: '', entity_id: '', state: '', is_factory: false })
  const { data: entities = [] } = useQuery({
    queryKey: ['entities'],
    queryFn: () => api.get('/api/org/entities').then((r) => r.data),
  })
  const [editing, setEditing] = useState(null)   // { id, name, timezone }
  const [fenceFor, setFenceFor] = useState(null)  // the location whose geofence is open
  const [showInactive, setShowInactive] = useState(false)   // old sites stay out of the way until asked for

  const { data: locations = [], isLoading } = useQuery({
    queryKey: ['locations'],
    queryFn: () => api.get('/api/locations').then((r) => r.data),
  })
  const { data: timezones = [] } = useQuery({
    queryKey: ['timezones'],
    queryFn: () => api.get('/api/locations/timezones').then((r) => r.data),
    staleTime: Infinity,
  })

  const inactiveCount = locations.filter((l) => !l.is_active).length
  const shown = showInactive ? locations : locations.filter((l) => l.is_active)

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['locations'] })
    qc.invalidateQueries({ queryKey: ['daily-punches'] })
  }

  const create = useMutation({
    mutationFn: (data) => api.post('/api/locations', data),
    onSuccess: () => { refresh(); setDraft({ name: '', timezone: '', entity_id: '', state: '', is_factory: false }); toast.success('Location added') },
    onError: (e) => toast.error(errorText(e, 'Could not add the location')),
  })
  const update = useMutation({
    mutationFn: ({ id, ...data }) => api.put(`/api/locations/${id}`, data),
    onSuccess: () => { refresh(); setEditing(null); toast.success('Location updated') },
    onError: (e) => toast.error(errorText(e, 'Could not update the location')),
  })
  const saveFence = useMutation({
    mutationFn: ({ id, ...data }) => api.put(`/api/locations/${id}`, data),
    onSuccess: () => { refresh(); qc.invalidateQueries({ queryKey: ['punch-state'] }); setFenceFor(null); toast.success('Geofence saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save the geofence')),
  })

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[92vh] flex flex-col">
        <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Office locations</h2>
            <p className="text-sm text-slate-500 mt-0.5">
              Each office's attendance is recorded and judged by each person's shift (Shifts page) in that
              office's own local time. Employees without a location use the default.
            </p>
          </div>
          <button onClick={onClose} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <datalist id="timezone-options">
          {timezones.map((tz) => <option key={tz} value={tz} />)}
        </datalist>

        <div className="overflow-y-auto px-6 py-4 space-y-4">
          {isLoading ? <p className="text-sm text-slate-400">Loading…</p> : (
            <table className="w-full text-sm">
              <thead className="table-head">
                <tr>
                  {['Location', 'Timezone', 'Entity', 'Geofence', 'People', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {shown.map((loc) => editing?.id === loc.id ? (
                  <tr key={loc.id}>
                    <td className="px-3 py-2">
                      <input value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} className="input" />
                    </td>
                    <td className="px-3 py-2">
                      <input list="timezone-options" value={editing.timezone}
                        onChange={(e) => setEditing({ ...editing, timezone: e.target.value })} className="input" />
                    </td>
                    <td className="px-3 py-2">
                      <input list="state-options" aria-label="State" placeholder="State" value={editing.state}
                        onChange={(e) => setEditing({ ...editing, state: e.target.value })} className="input" />
                      <label className="mt-1 flex items-center gap-1.5 text-xs text-slate-600">
                        <input type="checkbox" checked={editing.is_factory} onChange={(e) => setEditing({ ...editing, is_factory: e.target.checked })} />
                        Factory (Factories Act)</label>
                    </td>
                    <td className="px-3 py-2" />
                    <td className="px-3 py-2 text-slate-500">{loc.employee_count}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <button onClick={() => update.mutate({ id: loc.id, name: editing.name, timezone: editing.timezone, state: editing.state || null, is_factory: editing.is_factory })}
                        disabled={update.isPending} className="p-1.5 rounded-md text-green-700 hover:bg-green-50" title="Save">
                        <Check size={16} />
                      </button>
                      <button onClick={() => setEditing(null)} className="p-1.5 rounded-md text-slate-400 hover:bg-slate-100" title="Cancel">
                        <X size={16} />
                      </button>
                    </td>
                  </tr>
                ) : (
                  <tr key={loc.id} className={loc.is_active ? '' : 'opacity-50'}>
                    <td className="px-3 py-2">
                      <span className="font-medium text-slate-900">{loc.name}</span>
                      {loc.is_default && <span className="ml-2 px-2 py-0.5 rounded-full text-xs bg-brand-50 text-brand-700">Default</span>}
                      {!loc.is_active && <span className="ml-2 px-2 py-0.5 rounded-full text-xs bg-slate-100 text-slate-500">Inactive</span>}
                    </td>
                    <td className="px-3 py-2 text-slate-700">{loc.timezone}</td>
                    <td className="px-3 py-2 text-slate-700" data-testid={`loc-entity-${loc.id}`}>{loc.entity || '—'}
                      {loc.state && <span className="block text-xs text-slate-400">{loc.state}</span>}
                      {loc.is_factory && <span className="block text-xs text-slate-400" data-testid={`loc-factory-${loc.id}`}>Factory</span>}</td>
                    <td className="px-3 py-2">
                      <span className={`px-2 py-0.5 rounded-full text-xs whitespace-nowrap ${FENCE_TONE[loc.geofence_mode] || FENCE_TONE.off}`}
                        data-testid={`fence-${loc.name}`}>{fenceLabel(loc)}</span>
                    </td>
                    <td className="px-3 py-2 text-slate-500">{loc.employee_count}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <button onClick={() => setEditing({ id: loc.id, name: loc.name, timezone: loc.timezone, state: loc.state || '', is_factory: Boolean(loc.is_factory) })}
                        className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Edit">
                        <Pencil size={15} />
                      </button>
                      <button onClick={() => setFenceFor(loc)} aria-label={`Geofence for ${loc.name}`}
                        className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Geofence">
                        <MapPinned size={15} />
                      </button>
                      {loc.is_active && !loc.is_default && (
                        <button onClick={() => update.mutate({ id: loc.id, is_default: true })}
                          className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Make default">
                          <Star size={15} />
                        </button>
                      )}
                      {!loc.is_default && (
                        <button onClick={() => update.mutate({ id: loc.id, is_active: !loc.is_active })}
                          className="ml-1 text-xs font-medium text-slate-500 hover:text-slate-800">
                          {loc.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {inactiveCount > 0 && (
            <button type="button" className="text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={() => setShowInactive((v) => !v)}
              aria-expanded={showInactive} data-testid="loc-show-inactive">
              {showInactive ? 'Hide inactive sites' : `Show inactive sites (${inactiveCount})`}
            </button>
          )}

          {fenceFor && (
            <GeofenceEditor key={fenceFor.id} location={fenceFor} saving={saveFence.isPending}
              onSave={(data) => saveFence.mutate({ id: fenceFor.id, ...data })} onCancel={() => setFenceFor(null)} />
          )}

          <datalist id="state-options">{INDIAN_STATES.map((st) => <option key={st} value={st} />)}</datalist>
          <form onSubmit={(e) => { e.preventDefault(); create.mutate({ ...draft, entity_id: draft.entity_id ? Number(draft.entity_id) : null, state: draft.state || null }) }}
            className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_1fr_1fr_auto] gap-2 items-end border-t border-slate-100 pt-4">
            <div>
              <label className="label">New location</label>
              <input required value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                className="input" placeholder="e.g. Dubai Office" />
            </div>
            <div>
              <label className="label">Timezone</label>
              <input required list="timezone-options" value={draft.timezone}
                onChange={(e) => setDraft({ ...draft, timezone: e.target.value })}
                className="input" placeholder="e.g. Asia/Dubai" />
            </div>
            <div>
              <label className="label" htmlFor="loc-entity">Entity</label>
              <select id="loc-entity" value={draft.entity_id} className="input"
                onChange={(e) => {
                  const ent = entities.find((x) => String(x.id) === e.target.value)
                  setDraft({ ...draft, entity_id: e.target.value, timezone: draft.timezone || ent?.timezone || '' })
                }}>
                <option value="">{entities.length === 1 ? entities[0].name : 'The default entity'}</option>
                {entities.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.country})</option>)}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="loc-state">State</label>
              <input id="loc-state" list="state-options" value={draft.state} className="input" placeholder="e.g. Maharashtra"
                onChange={(e) => setDraft({ ...draft, state: e.target.value })} />
            </div>
            <label className="flex items-center gap-1.5 text-sm text-slate-700 self-end pb-2">
              <input type="checkbox" checked={draft.is_factory} onChange={(e) => setDraft({ ...draft, is_factory: e.target.checked })} />
              Factory</label>
            <button type="submit" disabled={create.isPending} className="btn-primary">
              {create.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}
