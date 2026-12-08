import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { X, Loader2, Plus, KeyRound, Ban, Trash2, Tablet, ExternalLink } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import EmptyState from './EmptyState'
import LoadingSpinner from './LoadingSpinner'
import { FormError, splitErrors } from './expenseCommon'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../services/validate'

// routers/kiosks.py KioskIn: a name of 2-60, a site
const RULES = { name: { required: true, label: 'Name', min: 2, max: 60 }, location_id: { required: true, label: 'Site', requiredText: 'Choose the site' } }
const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)

const STATUS = {
  paired:       ['Paired',            'bg-green-100 text-green-700'],
  waiting:      ['Waiting for tablet', 'bg-brand-50 text-brand-700'],
  code_expired: ['Code expired',      'bg-amber-100 text-amber-700'],
  revoked:      ['Unpaired',          'bg-slate-100 text-slate-500'],
}

const ago = (iso) => {
  if (!iso) return 'never'
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000)
  if (s < 90) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return new Date(iso).toLocaleDateString()
}

function useCountdown(iso) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t) }, [])
  if (!iso) return null
  const s = Math.max(0, Math.round((new Date(iso).getTime() - now) / 1000))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

function PairCode({ code, expiresAt, kiosk, onDone }) {
  const left = useCountdown(expiresAt)
  return (
    <div className="rounded-xl border border-brand-200 bg-brand-50 p-4 text-center space-y-2" data-testid="pair-code-box">
      <p className="text-sm text-brand-800 [overflow-wrap:anywhere]">On the tablet, open <span className="font-mono font-medium">{window.location.origin}/kiosk</span> and enter:</p>
      <p className="text-4xl font-bold tracking-[0.3em] tabular-nums text-slate-900" data-testid="pair-code">{code}</p>
      <p className="text-xs text-slate-500">For <span className="font-medium">{kiosk}</span>. Works once, {left === '0:00' ? 'expired' : `for ${left} more`}.</p>
      <button type="button" className="btn-secondary text-xs mx-auto" onClick={onDone}>Done</button>
    </div>
  )
}

/* Shared tablets that recognise whoever stands in front of them (HR Head).
 * Each is paired to one site; its own GPS is checked against that site. */
export default function KiosksModal({ onClose }) {
  const qc = useQueryClient()
  const [draft, setDraft] = useState({ name: '', location_id: '' })
  const [code, setCode] = useState(null)       // { code, expiresAt, kiosk }
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const dirty = !!(draft.name.trim() || draft.location_id)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') close() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })

  const { data: kiosks = [], isLoading } = useQuery({
    queryKey: ['kiosks'],
    queryFn: () => api.get('/api/kiosks').then((r) => r.data),
    refetchInterval: 15_000,
  })
  const { data: locations = [] } = useQuery({
    queryKey: ['locations'],
    queryFn: () => api.get('/api/locations').then((r) => r.data),
  })
  const sites = locations.filter((l) => l.is_active)

  const refresh = () => qc.invalidateQueries({ queryKey: ['kiosks'] })
  const showCode = (k) => setCode({ code: k.pair_code, expiresAt: k.pair_expires_at, kiosk: k.name })

  const add = useMutation({
    mutationFn: (body) => api.post('/api/kiosks', body).then((r) => r.data),
    onSuccess: (k) => { refresh(); showCode(k); setDraft({ name: '', location_id: '' }); setErrors({}); setFormError('') },
    onError: (e) => {
      const r = splitErrors(e, ['name', 'location_id'], 'Could not add the kiosk')
      setErrors(r.fields); setFormError(r.text); toast.error(r.toast); focusFirstError()
    },
  })
  const newCode = useMutation({
    mutationFn: (id) => api.post(`/api/kiosks/${id}/code`).then((r) => r.data),
    onSuccess: (k) => { refresh(); showCode(k) },
    onError: (e) => toast.error(errorText(e, 'Could not make a code')),
  })
  const move = useMutation({
    mutationFn: ({ id, location_id }) => api.put(`/api/kiosks/${id}`, { location_id }).then((r) => r.data),
    onSuccess: (k) => { refresh(); toast.success(`${k.name} moved to ${k.location}`) },
    onError: (e) => toast.error(errorText(e, 'Could not move the kiosk')),
  })
  const revoke = useMutation({
    mutationFn: (id) => api.post(`/api/kiosks/${id}/revoke`).then((r) => r.data),
    onSuccess: (k) => { refresh(); toast.success(`${k.name} unpaired`) },
    onError: (e) => toast.error(errorText(e, 'Could not unpair')),
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/kiosks/${id}`),
    onSuccess: () => { refresh(); toast.success('Kiosk deleted') },
    onError: (e) => toast.error(errorText(e, 'Could not delete')),
  })

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-3xl max-h-[90dvh] flex flex-col" data-testid="kiosks-modal" role="dialog" aria-modal="true" aria-labelledby="kiosks-title">
        <div className="flex items-start justify-between gap-4 px-4 sm:px-6 pt-5 pb-4 border-b border-slate-100">
          <div className="min-w-0">
            <h2 id="kiosks-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><Tablet size={18} /> Kiosks</h2>
            <p className="text-sm text-slate-500 mt-0.5">
              Shared tablets at a site. Staff look into the camera and tap Punch in / out; no sign-in needed.
              The tablet's own location is checked against the site's geofence.
            </p>
          </div>
          <button type="button" onClick={close} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="overflow-y-auto px-4 sm:px-6 py-4 space-y-4">
          {code && <PairCode {...code} onDone={() => setCode(null)} />}

          <form className="grid grid-cols-1 sm:grid-cols-[1fr_14rem_auto] gap-2 items-start" noValidate
            onSubmit={(e) => {
              e.preventDefault()
              const errs = checkForm({ ...draft, name: draft.name.trim() }, RULES)
              setFormError('')
              if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
              add.mutate({ name: draft.name.trim(), location_id: Number(draft.location_id) })
            }}>
            <div className="min-w-0">
              <label className="label label-req" htmlFor="kiosk-name">New kiosk</label>
              <input id="kiosk-name" className="input" placeholder="e.g. Main gate tablet" value={draft.name} maxLength={60}
                onChange={(e) => { setDraft({ ...draft, name: e.target.value }); setErrors((er) => ({ ...er, name: undefined })) }} {...invalidProps('kiosk-name', errors.name)} />
              <Msg id="kiosk-name" text={errors.name} />
            </div>
            <div className="min-w-0">
              <label className="label label-req" htmlFor="kiosk-site">Site</label>
              <select id="kiosk-site" className="input" value={draft.location_id}
                onChange={(e) => { setDraft({ ...draft, location_id: e.target.value }); setErrors((er) => ({ ...er, location_id: undefined })) }} {...invalidProps('kiosk-site', errors.location_id)}>
                <option value="">Choose…</option>
                {sites.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select>
              <Msg id="kiosk-site" text={errors.location_id} />
            </div>
            <button type="submit" className="btn-primary sm:mt-6 justify-center" disabled={add.isPending}>
              {add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {add.isPending ? 'Saving…' : 'Add and Get a Code'}
            </button>
            {formError && <div className="sm:col-span-3"><FormError text={formError} /></div>}
          </form>

          {isLoading ? <LoadingSpinner size="sm" /> : kiosks.length === 0 ? (
            <EmptyState icon={Tablet} title="No Kiosks Yet" text="Add one above to get a pairing code for the tablet." compact />
          ) : (
            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="w-full min-w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500">
                  <tr><th className="px-3 py-2">Kiosk</th><th className="px-3 py-2">Site</th><th className="px-3 py-2">Status</th>
                    <th className="px-3 py-2">Last seen</th><th className="px-3 py-2 text-right">Actions</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {kiosks.map((k) => {
                    const [label, tone] = STATUS[k.status] || [k.status, 'bg-slate-100 text-slate-500']
                    return (
                      <tr key={k.id} data-testid={`kiosk-${k.id}`}>
                        <td className="px-3 py-2 font-medium text-slate-900 max-w-[12rem] truncate" title={k.name}>{k.name}</td>
                        <td className="px-3 py-2">
                          <select aria-label={`Site of ${k.name}`} className="input py-1 text-sm" value={k.location_id}
                            onChange={(e) => move.mutate({ id: k.id, location_id: Number(e.target.value) })}>
                            {locations.filter((l) => l.is_active || l.id === k.location_id).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
                          </select>
                        </td>
                        <td className="px-3 py-2"><span className={`px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ${tone}`}>{label}</span></td>
                        <td className="px-3 py-2 text-slate-500 whitespace-nowrap">{k.status === 'paired' ? ago(k.last_seen_at) : '—'}</td>
                        <td className="px-3 py-2">
                          <div className="flex flex-wrap justify-end gap-1">
                            <button type="button" className="btn-secondary text-xs whitespace-nowrap" disabled={newCode.isPending} onClick={() => {
                              if (k.status !== 'paired' || window.confirm(`A new code unpairs the tablet now used as ${k.name}. Continue?`)) newCode.mutate(k.id)
                            }} title="New pairing code"><KeyRound size={14} /> {k.status === 'paired' ? 'Pair Again' : 'New Code'}</button>
                            {k.status !== 'revoked' && (
                              <button type="button" className="btn-secondary text-xs" disabled={revoke.isPending} onClick={() => window.confirm(`Unpair ${k.name}? It stops working at once.`) && revoke.mutate(k.id)}
                                title="Unpair"><Ban size={14} /> Unpair</button>
                            )}
                            <button type="button" disabled={remove.isPending} className="p-1.5 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50" aria-label={`Delete ${k.name}`}
                              onClick={() => window.confirm(`Delete ${k.name}? Its past punches are kept.`) && remove.mutate(k.id)}><Trash2 size={15} /></button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          <a href="/kiosk" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-brand-600 hover:underline">
            Open the kiosk screen on this device <ExternalLink size={12} />
          </a>
        </div>
      </div>
    </div>
  )
}
