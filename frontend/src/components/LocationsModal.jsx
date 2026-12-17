import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { X, Loader2, Plus, Star, Pencil, Check, MapPinned } from 'lucide-react'
import toast from 'react-hot-toast'
import api, { ifMatch } from '../services/api'
import GeofenceEditor from './GeofenceEditor'
import { fmtDistance } from '../services/geo'
import { errorText } from '../services/errors'
import LoadingSpinner from './LoadingSpinner'
import { FormError, splitErrors } from './expenseCommon'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../services/validate'

// routers/locations.py LocationIn: a name of 1-100, a timezone, a state up to 40
const RULES = {
  name: { required: true, label: 'Name', max: 100 },
  timezone: { required: true, label: 'Timezone', requiredText: 'Choose a timezone, e.g. Asia/Kolkata' },
  state: { max: 40 },
}
const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)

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
  const [errors, setErrors] = useState({})
  const [editErrors, setEditErrors] = useState({})
  const [formError, setFormError] = useState('')
  const dirty = !!(draft.name.trim() || draft.state.trim() || editing || fenceFor)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') close() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })
  const set = (k) => (e) => { setDraft({ ...draft, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }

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
    onSuccess: () => { refresh(); setDraft({ name: '', timezone: '', entity_id: '', state: '', is_factory: false }); setErrors({}); setFormError(''); toast.success('Location added') },
    onError: (e) => {
      const r = splitErrors(e, ['name', 'timezone', 'entity_id', 'state'], 'Could not add the location')
      setErrors(r.fields); setFormError(r.text); toast.error(r.toast); focusFirstError()
    },
  })
  const update = useMutation({
    mutationFn: ({ id, version, ...data }) => api.put(`/api/locations/${id}`, data, ifMatch(version)),
    onSuccess: () => { refresh(); setEditing(null); setEditErrors({}); toast.success('Location updated') },
    onError: (e) => { if (e?.response?.status === 412) refresh(); toast.error(errorText(e, 'Could not update the location')) },
  })
  const saveFence = useMutation({
    mutationFn: ({ id, version, ...data }) => api.put(`/api/locations/${id}`, data, ifMatch(version)),
    onSuccess: () => { refresh(); qc.invalidateQueries({ queryKey: ['punch-state'] }); setFenceFor(null); toast.success('Geofence saved') },
    onError: (e) => { if (e?.response?.status === 412) refresh(); toast.error(errorText(e, 'Could not save the geofence')) },
  })

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[90dvh] flex flex-col" role="dialog" aria-modal="true" aria-labelledby="loc-title">
        <div className="flex items-start justify-between gap-4 px-4 sm:px-6 pt-5 pb-4 border-b border-slate-100">
          <div className="min-w-0">
            <h2 id="loc-title" className="text-base font-semibold text-slate-900">Office Locations</h2>
            <p className="text-sm text-slate-500 mt-0.5">
              Each office's attendance is recorded and judged by each person's shift (Shifts page) in that
              office's own local time. Employees without a location use the default.
            </p>
          </div>
          <button type="button" onClick={close} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <datalist id="timezone-options">
          {timezones.map((tz) => <option key={tz} value={tz} />)}
        </datalist>

        <div className="overflow-y-auto px-4 sm:px-6 py-4 space-y-4">
          {isLoading ? <LoadingSpinner size="sm" /> : (
            <div className="overflow-x-auto">
            <table className="w-full min-w-full sm:min-w-[40rem] text-sm">
              <thead className="table-head">
                <tr>
                  {['Location', 'Timezone', 'Entity', 'Geofence', 'People', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {shown.map((loc) => editing?.id === loc.id ? (
                  <tr key={loc.id}>
                    <td className="px-3 py-2 align-top">
                      <input id="loc-edit-name" aria-label="Name" maxLength={100} value={editing.name} className="input min-w-[8rem]"
                        onChange={(e) => { setEditing({ ...editing, name: e.target.value }); setEditErrors((er) => ({ ...er, name: undefined })) }} {...invalidProps('loc-edit-name', editErrors.name)} />
                      <Msg id="loc-edit-name" text={editErrors.name} />
                    </td>
                    <td className="px-3 py-2 align-top">
                      <input id="loc-edit-tz" aria-label="Timezone" list="timezone-options" value={editing.timezone} className="input min-w-[8rem]"
                        onChange={(e) => { setEditing({ ...editing, timezone: e.target.value }); setEditErrors((er) => ({ ...er, timezone: undefined })) }} {...invalidProps('loc-edit-tz', editErrors.timezone)} />
                      <Msg id="loc-edit-tz" text={editErrors.timezone} />
                    </td>
                    <td className="px-3 py-2 align-top">
                      <input list="state-options" aria-label="State" placeholder="State" maxLength={40} value={editing.state}
                        onChange={(e) => setEditing({ ...editing, state: e.target.value })} className="input min-w-[7rem]" />
                      <label className="mt-1 flex items-center gap-1.5 text-xs text-slate-600">
                        <input type="checkbox" checked={editing.is_factory} onChange={(e) => setEditing({ ...editing, is_factory: e.target.checked })} />
                        Factory (Factories Act)</label>
                    </td>
                    <td className="px-3 py-2" />
                    <td className="px-3 py-2 text-slate-500">{loc.employee_count}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <button type="button" onClick={() => {
                        const errs = checkForm({ ...editing, name: editing.name.trim(), timezone: editing.timezone.trim() }, RULES)
                        if (Object.keys(errs).length) { setEditErrors(errs); focusFirstError(); return }
                        update.mutate({ id: loc.id, version: editing.version, name: editing.name.trim(), timezone: editing.timezone.trim(), state: editing.state || null, is_factory: editing.is_factory })
                      }}
                        disabled={update.isPending} className="p-1.5 rounded-md text-green-700 hover:bg-green-50" title="Save" aria-label="Save">
                        {update.isPending ? <Loader2 size={16} className="animate-spin" /> : <Check size={16} />}
                      </button>
                      <button type="button" onClick={() => { setEditing(null); setEditErrors({}) }} className="p-1.5 rounded-md text-slate-400 hover:bg-slate-100" title="Cancel" aria-label="Cancel">
                        <X size={16} />
                      </button>
                    </td>
                  </tr>
                ) : (
                  <tr key={loc.id} className={loc.is_active ? '' : 'is-off'}>
                    <td className="px-3 py-2 max-w-[14rem] [overflow-wrap:anywhere]">
                      <span className="font-medium text-slate-900">{loc.name}</span>
                      {loc.is_default && <span className="ml-2 px-2 py-0.5 rounded-full text-xs bg-brand-50 text-brand-700">Default</span>}
                      {!loc.is_active && <span className="ml-2 px-2 py-0.5 rounded-full text-xs bg-slate-100 text-slate-500">Inactive</span>}
                    </td>
                    <td className="px-3 py-2 text-slate-700">{loc.timezone}</td>
                    <td className="px-3 py-2 text-slate-700" data-testid={`loc-entity-${loc.id}`}>{loc.entity || '—'}
                      {loc.state && <span className="block text-xs text-slate-400">{loc.state}</span>}
                      {loc.is_factory && <span className="block text-xs text-slate-400" data-testid={`loc-factory-${loc.id}`}>Factory</span>}
                      {loc.punch_method && loc.punch_method !== 'face' && <span className="block text-xs text-slate-400" data-testid={`loc-punch-${loc.id}`}>{loc.punch_method === 'button' ? 'Punch: Button' : 'Punch: Button or Face'}</span>}</td>
                    <td className="px-3 py-2">
                      <span className={`px-2 py-0.5 rounded-full text-xs whitespace-nowrap ${FENCE_TONE[loc.geofence_mode] || FENCE_TONE.off}`}
                        data-testid={`fence-${loc.name}`}>{fenceLabel(loc)}</span>
                    </td>
                    <td className="px-3 py-2 text-slate-500">{loc.employee_count}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <button type="button" aria-label={`Edit ${loc.name}`} onClick={() => { setEditErrors({}); setEditing({ id: loc.id, version: loc.version, name: loc.name, timezone: loc.timezone, state: loc.state || '', is_factory: Boolean(loc.is_factory) }) }}
                        className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Edit">
                        <Pencil size={15} />
                      </button>
                      <button type="button" onClick={() => setFenceFor(loc)} aria-label={`Geofence for ${loc.name}`}
                        className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Geofence">
                        <MapPinned size={15} />
                      </button>
                      {loc.is_active && !loc.is_default && (
                        <button type="button" onClick={() => update.mutate({ id: loc.id, is_default: true })} disabled={update.isPending}
                          className="p-1.5 rounded-md text-slate-500 hover:bg-slate-100" title="Make default" aria-label={`Make ${loc.name} the default`}>
                          <Star size={15} />
                        </button>
                      )}
                      {!loc.is_default && (
                        <button type="button" onClick={() => update.mutate({ id: loc.id, is_active: !loc.is_active })} disabled={update.isPending}
                          className="ml-1 text-xs font-medium text-slate-500 hover:text-slate-800">
                          {loc.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          )}
          {inactiveCount > 0 && (
            <button type="button" className="text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={() => setShowInactive((v) => !v)}
              aria-expanded={showInactive} data-testid="loc-show-inactive">
              {showInactive ? 'Hide Inactive Sites' : `Show Inactive Sites (${inactiveCount})`}
            </button>
          )}

          {fenceFor && (
            <GeofenceEditor key={fenceFor.id} location={fenceFor} saving={saveFence.isPending}
              onSave={(data) => saveFence.mutate({ id: fenceFor.id, version: fenceFor.version, ...data })} onCancel={() => setFenceFor(null)} />
          )}

          <datalist id="state-options">{INDIAN_STATES.map((st) => <option key={st} value={st} />)}</datalist>
          <form noValidate onSubmit={(e) => {
            e.preventDefault()
            const errs = checkForm({ ...draft, name: draft.name.trim(), timezone: draft.timezone.trim() }, RULES)
            setFormError('')
            if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
            create.mutate({ ...draft, name: draft.name.trim(), timezone: draft.timezone.trim(), entity_id: draft.entity_id ? Number(draft.entity_id) : null, state: draft.state || null })
          }}
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_1fr_1fr_auto] gap-2 items-start border-t border-slate-100 pt-4">
            <div className="min-w-0">
              <label className="label label-req" htmlFor="loc-name">New location</label>
              <input id="loc-name" maxLength={100} value={draft.name} onChange={set('name')}
                className="input" placeholder="e.g. Dubai Office" {...invalidProps('loc-name', errors.name)} />
              <Msg id="loc-name" text={errors.name} />
            </div>
            <div className="min-w-0">
              <label className="label label-req" htmlFor="loc-tz">Timezone</label>
              <input id="loc-tz" list="timezone-options" value={draft.timezone} onChange={set('timezone')}
                className="input" placeholder="e.g. Asia/Dubai" {...invalidProps('loc-tz', errors.timezone)} />
              <Msg id="loc-tz" text={errors.timezone} />
            </div>
            <div className="min-w-0">
              <label className="label" htmlFor="loc-entity">Entity</label>
              <select id="loc-entity" value={draft.entity_id} className="input"
                onChange={(e) => {
                  const ent = entities.find((x) => String(x.id) === e.target.value)
                  setDraft({ ...draft, entity_id: e.target.value, timezone: draft.timezone || ent?.timezone || '' })
                  setErrors((er) => ({ ...er, entity_id: undefined, timezone: undefined }))
                }} {...invalidProps('loc-entity', errors.entity_id)}>
                <option value="">{entities.length === 1 ? entities[0].name : 'The default entity'}</option>
                {entities.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.country})</option>)}
              </select>
              <Msg id="loc-entity" text={errors.entity_id} />
            </div>
            <div className="min-w-0">
              <label className="label" htmlFor="loc-state">State</label>
              <input id="loc-state" list="state-options" maxLength={40} value={draft.state} className="input" placeholder="e.g. Maharashtra"
                onChange={set('state')} {...invalidProps('loc-state', errors.state)} />
              <Msg id="loc-state" text={errors.state} />
            </div>
            <label className="flex items-center gap-1.5 text-sm text-slate-700 lg:mt-7 min-h-11 sm:min-h-0">
              <input type="checkbox" checked={draft.is_factory} onChange={(e) => setDraft({ ...draft, is_factory: e.target.checked })} />
              Factory</label>
            <button type="submit" disabled={create.isPending} className="btn-primary lg:mt-6 justify-center">
              {create.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {create.isPending ? 'Saving…' : 'Add'}
            </button>
            {formError && <div className="sm:col-span-2 lg:col-span-6"><FormError text={formError} /></div>}
          </form>
        </div>
      </div>
    </div>
  )
}
