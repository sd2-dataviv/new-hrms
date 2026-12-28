import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, KeyRound, Loader2, Video } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { focusFirstError, invalidProps } from '../services/validate'
import { FormError, splitErrors } from './expenseCommon'
import { useConfirm } from './hiringCommon'
import { useLiveMode } from './LivePlayer'

/* §78 L (ADR 0020): how live camera video reaches the browser (Group HR), and each face model's video gateway */
const LIVE_MODES = [
  ['relay', 'Through the HRMS',
    "Today's way: the face model's live view and the camera pictures pass through this HRMS. Simple, but every viewer adds load on the HRMS server."],
  ['gateway', 'From the Site Gateway',
    'The browser gets the video straight from a video gateway at the site (for example MediaMTX next to the face model). '
    + 'The HRMS only checks who may watch and records the view. Each face model needs its gateway below and each camera '
    + 'its stream name; viewers must reach the gateway (site network or VPN).'],
  ['off', 'Off', 'No live video. One picture can still be taken, for example to register a face from a camera.'],
]
const LABEL = Object.fromEntries(LIVE_MODES.map(([v, l]) => [v, l]))
const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)
const ADDRESS = /^https?:\/\/[^\s/?#]+(\/[^\s?#]*)?$/i
const STREAM = /^[A-Za-z0-9_.~-]+(\/[A-Za-z0-9_.~-]+)*$/

/* A camera's stream name on the gateway, as the server checks it (face_live.clean_path): '' when fine */
export const streamProblem = (value) => {
  const v = String(value || '').trim().replace(/^\/+|\/+$/g, '')
  if (!v) return ''
  return v.length > 120 || !STREAM.test(v) || v.split('/').some((p) => p === '.' || p === '..')
    ? 'Letters, digits and _ . ~ - / only, as the stream is named on the gateway (e.g. gate-1)' : ''
}

export default function LiveVideoSettings({ models = [] }) {
  const qc = useQueryClient()
  const { data } = useLiveMode()
  const [picked, setPicked] = useState(null)        // the choice shows at once; back to the saved one on an error
  const save = useMutation({
    mutationFn: (mode) => api.put('/api/face/live', { mode }).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['face-live'], d); toast.success(`Live video: ${LABEL[d.mode]}`) },
    onError: (e) => toast.error(errorText(e, 'Could not save the live video setting')),
  })
  if (!data) return null
  const mode = picked || data.mode
  const noGateway = !models.some((m) => m.is_active && m.gateway_url)
  return (
    <section className="card p-4 space-y-3" data-testid="live-video">
      <div>
        <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2"><Video size={16} className="text-brand-600" aria-hidden="true" /> Live Video</h2>
        <p className="text-sm text-slate-500 mt-0.5">How HR watches the cameras live (Devices → Cameras, Face Attendance). Attendance from the cameras works the same in every mode.</p>
      </div>
      <div className="grid gap-2 md:grid-cols-3" role="radiogroup" aria-label="How live video reaches the browser">
        {LIVE_MODES.map(([value, label, text]) => (
          <label key={value} className={`rounded-lg border px-3 py-2 text-sm cursor-pointer ${mode === value ? 'border-brand-400 bg-brand-50' : 'border-slate-200 hover:bg-slate-50'}`}>
            <span className="flex items-center gap-2 font-medium text-slate-900">
              <input type="radio" name="live-mode" value={value} checked={mode === value} disabled={save.isPending}
                onChange={() => { setPicked(value); save.mutate(value, { onSettled: () => setPicked(null) }) }} data-testid={`live-mode-${value}`} /> {label}
            </span>
            <span className="block text-xs text-slate-500 mt-0.5">{text}</span>
          </label>
        ))}
      </div>
      {mode === 'gateway' && noGateway && (
        <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" role="status" data-testid="live-no-gateway">
          No face model has a video gateway yet: add its address below, or live video can't start.
        </p>
      )}
    </section>
  )
}

/* One face model's video gateway: its address and the HRMS's sign-in there (kept encrypted, never shown again) */
export function GatewayForm({ model }) {
  const qc = useQueryClient()
  const [url, setUrl] = useState(model.gateway_url || '')
  const [secret, setSecret] = useState('')
  const [errors, setErrors] = useState({})
  const [ask, dialog] = useConfirm()
  const id = `gw-${model.id}`
  const save = useMutation({
    mutationFn: (b) => api.put(`/api/devices/servers/${model.id}`, b).then((r) => r.data),
    onSuccess: (s, b) => {
      qc.invalidateQueries({ queryKey: ['face-servers'] })
      setUrl(s.gateway_url || ''); setSecret(''); setErrors({})
      toast.success(b.gateway_secret_clear ? `Gateway sign-in of ${s.name} removed` : `Video gateway of ${s.name} saved`)
    },
    onError: (e) => {
      const r = splitErrors(e, ['gateway_url', 'gateway_secret'], 'Could not save the video gateway')
      setErrors({ ...r.fields, form: r.text }); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const address = url.trim()
    const errs = {}
    if (address && !ADDRESS.test(address)) errs.gateway_url = 'The address starts with http:// or https://, e.g. http://192.168.1.10:8889'
    if (/[\r\n]/.test(secret)) errs.gateway_secret = 'The sign-in is one line: user:password, or a token'
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    const body = { gateway_url: address }
    if (secret.trim()) body.gateway_secret = secret.trim()
    save.mutate(body)
  }
  const remove = async () => {
    if (await ask({ title: 'Remove the Gateway Sign-in?', confirmLabel: 'Remove', danger: true,
      text: `The HRMS stops signing in to ${model.name}'s video gateway. A gateway that asks for a sign-in then refuses the live video.` })) {
      save.mutate({ gateway_secret_clear: true })
    }
  }
  const changed = url.trim() !== (model.gateway_url || '') || secret.trim() !== ''
  const moved = !!model.gateway_url && url.trim() !== model.gateway_url && model.gateway_secret_set && !secret.trim()
  return (
    <form className="rounded-lg border border-slate-200 p-3 space-y-3" noValidate onSubmit={submit} data-testid={`gateway-${model.id}`}>
      <p className="text-sm font-medium text-slate-900">Video Gateway <span className="font-normal text-slate-500">(for Live Video from the site gateway)</span></p>
      <div className="grid gap-3 md:grid-cols-2">
        <div className="min-w-0">
          <label className="label" htmlFor={`${id}-url`}>Gateway Address</label>
          <input id={`${id}-url`} className="input font-mono text-xs" maxLength={300} placeholder="http://192.168.1.10:8889" value={url}
            onChange={(e) => { setUrl(e.target.value); setErrors((x) => ({ ...x, gateway_url: undefined, form: '' })) }} {...invalidProps(`${id}-url`, errors.gateway_url)} />
          <Msg id={`${id}-url`} text={errors.gateway_url} />
          <p className="text-xs text-slate-500 mt-1">Its WebRTC (WHEP) address, as the HRMS server reaches it. Empty: no gateway.</p>
        </div>
        <div className="min-w-0">
          <label className="label" htmlFor={`${id}-secret`}>Gateway Sign-in</label>
          <input id={`${id}-secret`} type="password" autoComplete="new-password" className="input" maxLength={300} value={secret}
            placeholder={model.gateway_secret_set ? 'Saved: leave empty to keep it' : 'user:password, or a token'}
            onChange={(e) => { setSecret(e.target.value); setErrors((x) => ({ ...x, gateway_secret: undefined, form: '' })) }} {...invalidProps(`${id}-secret`, errors.gateway_secret)} />
          <Msg id={`${id}-secret`} text={errors.gateway_secret} />
          <p className="text-xs text-slate-500 mt-1">The HRMS's own user on the gateway, allowed to read the streams. Kept encrypted; never shown again.</p>
        </div>
      </div>
      {moved && <p className="text-xs text-amber-800" role="status">A new address drops the saved sign-in: type it again if the gateway needs one.</p>}
      <FormError text={errors.form} testid={`gateway-error-${model.id}`} />
      <div className="flex flex-wrap items-center gap-2">
        {model.gateway_secret_set && (
          <span className="chip bg-emerald-50 text-emerald-700 ring-emerald-600/15" data-testid={`gateway-secret-set-${model.id}`}>
            <KeyRound size={12} aria-hidden="true" /> Sign-in saved</span>
        )}
        <span className="flex-1" />
        {model.gateway_secret_set && (
          <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" disabled={save.isPending} onClick={remove}
            aria-label={`Remove Sign-in (${model.name})`}>Remove Sign-in</button>
        )}
        <button className="btn-secondary min-h-11 sm:min-h-0" disabled={!changed || save.isPending} aria-label={`Save the video gateway of ${model.name}`}>
          {save.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Save</button>
      </div>
      {dialog}
    </form>
  )
}
