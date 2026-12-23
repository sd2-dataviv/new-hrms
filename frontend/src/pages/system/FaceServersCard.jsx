import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Check, CheckCircle2, Copy, KeyRound, Loader2, Pencil, Plus, RefreshCw, ScanFace, Server, Star, Trash2 } from 'lucide-react'
import sys from '../../services/systemApi'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { FormError } from '../../components/expenseCommon'
import { ConfirmDialog } from '../../components/hiringCommon'
import { Chip } from '../../components/SystemHealth'
import { Field, IconBtn, SysModal, TabTrap, msg, split, useFactories, when } from '../../components/system/sysCommon'
import { SecretInput, SettingsCard, ownPassword, settingsKey, useSetting } from './SettingsParts'

/* 57 (moved from HR's Devices → Face Models): the face-attendance models for the whole install, one of them the
 * default. Its address, key, sites and webhook secret are set here; HR sees their state and picks the live view camera. */
const PATH = '/api/system/settings/face-servers'
const KEY = settingsKey('face')
const EMPTY = { name: '', url: '', api_key: '', location_ids: [], aie_project_id: '', is_default: false }
// the server keeps UTC without a zone
const utc = (iso) => (iso && !/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? `${iso}Z` : iso)
const sameUrl = (a, b) => (a || '').trim().replace(/\/+$/, '').toLowerCase() === (b || '').trim().replace(/\/+$/, '').toLowerCase()

// The sites ticked by name, grouped by company (none ticked = every site)
function SitePicker({ sites, value, onChange }) {
  const groups = sites.filter((x) => x.is_active || value.includes(x.id)).reduce((g, x) => {
    const k = x.company || 'No company'
    return { ...g, [k]: [...(g[k] || []), x] }
  }, {})
  const toggle = (id) => onChange(value.includes(id) ? value.filter((x) => x !== id) : [...value, id])
  if (!sites.length) return <p className="text-xs text-slate-500">No sites yet: the model serves every site.</p>
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3" data-testid="srv-sites">
      <legend className="px-1 text-xs font-semibold text-slate-600">Sites <span className="font-normal text-slate-500">(none ticked = every site without a model of its own)</span></legend>
      <div className="space-y-2">
        {Object.entries(groups).map(([company, list]) => (
          <div key={company} role="group" aria-label={company}>
            <p className="text-xs font-medium text-slate-500"><bdi>{company}</bdi></p>
            <div className="flex flex-wrap gap-x-4">
              {list.map((x) => (
                <label key={x.id} className="flex min-h-11 items-center gap-2 text-sm text-slate-700 sm:min-h-8">
                  <input type="checkbox" className="h-4 w-4" checked={value.includes(x.id)} onChange={() => toggle(x.id)} data-testid={`srv-site-${x.id}`} /> <bdi>{x.name}</bdi>
                </label>
              ))}
            </div>
          </div>
        ))}
      </div>
    </fieldset>
  )
}

function ModelForm({ model, sites, first, onClose, onSaved }) {
  const ref = useRef(null)
  const [initial] = useState(() => (model
    ? { ...EMPTY, name: model.name, url: model.url, location_ids: model.location_ids || [], aie_project_id: model.aie_project_id || '' }
    : { ...EMPTY, is_default: first }))
  const [form, setForm] = useState(initial)
  const [clearing, setClearing] = useState(false)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const save = useMutation({
    mutationFn: (b) => (model ? sys.put(`${PATH}/${model.id}`, b) : sys.post(PATH, b)).then((r) => r.data),
    onSuccess: (s) => {
      toast[s.online === false ? 'error' : 'success'](s.online === false ? `${s.name} saved, but it did not answer` : `${s.name} saved`)
      onSaved(s)
    },
    onError: (e) => {
      const x = split(e, ['name', 'url', 'api_key', 'aie_project_id'], 'Could not save the face model')
      const own = ownPassword(e, { "model's API key": 'api_key' })
      setErrors(own || x.fields); setError(own ? '' : x.text); focusFirstError(ref.current)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, {
      name: { required: true, label: 'Name', min: 2, max: 100 },
      url: { required: true, label: 'Address', min: 8, max: 300 },
      api_key: { max: 200 }, aie_project_id: { max: 100 },
    })
    if (!errs.url && !/^https?:\/\//i.test(form.url.trim())) errs.url = 'The address starts with http:// or https://'
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(ref.current); return }
    const body = { name: form.name.trim(), url: form.url.trim(), location_ids: form.location_ids, aie_project_id: form.aie_project_id.trim() }
    if (form.api_key) body.api_key = form.api_key
    else if (clearing) body.api_key = ''
    if (!model) body.is_default = form.is_default
    save.mutate(body)
  }
  const newAddress = model && !sameUrl(form.url, model.url)
  const dirty = clearing || JSON.stringify(form) !== JSON.stringify(initial)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <SysModal title={model ? `Edit ${model.name}` : 'Add Face Model'} onClose={close} testid="set-face-dialog">
      <form ref={ref} className="space-y-3" noValidate onSubmit={submit} data-testid="model-form">
        <Field id="srv-name" label="Name" req err={errors.name}>
          <input id="srv-name" className="input" maxLength={100} placeholder="e.g. Central model" value={form.name} onChange={(e) => set('name', e.target.value)} {...invalidProps('srv-name', errors.name)} />
        </Field>
        <Field id="srv-url" label="Address" req err={errors.url} hint="Plants may run the model on their own network: a private address is fine.">
          <input id="srv-url" className="input font-mono text-xs" dir="ltr" maxLength={300} inputMode="url" placeholder="https://face.example.com" value={form.url} onChange={(e) => set('url', e.target.value)} {...invalidProps('srv-url', errors.url)} />
        </Field>
        <SecretInput id="srv-key" label="API Key (API_KEY in the model's .env)" saved={!!model?.has_api_key && !newAddress} hint={model?.api_key_hint} value={form.api_key}
          onChange={(v) => set('api_key', v)} err={errors.api_key} maxLength={200} testid="srv-key" clearing={clearing} onClear={() => { setClearing(!clearing); set('api_key', '') }} />
        {newAddress && model?.has_api_key && !form.api_key && <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">A new address clears the saved key: type the key again if that model needs one.</p>}
        <Field id="srv-aie" label="AI Ecosystem Project" err={errors.aie_project_id} hint="Optional: the watchdog restarts this project when the model stops.">
          <input id="srv-aie" className="input" maxLength={100} placeholder="e.g. 420" value={form.aie_project_id} onChange={(e) => set('aie_project_id', e.target.value)} {...invalidProps('srv-aie', errors.aie_project_id)} />
        </Field>
        <SitePicker sites={sites} value={form.location_ids} onChange={(v) => set('location_ids', v)} />
        {!model && !first && (
          <label className="flex min-h-11 items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" className="h-4 w-4" checked={form.is_default} onChange={(e) => set('is_default', e.target.checked)} data-testid="srv-default" /> Make it the default model
          </label>
        )}
        <FormError text={error} testid="model-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="srv-save">
            {save.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save & Test'}
          </button>
        </div>
      </form>
    </SysModal>
  )
}

// A new webhook secret, shown this once
function SecretShown({ s, onClose }) {
  const copy = async () => {
    try { await navigator.clipboard.writeText(s.webhook_secret); toast.success('Secret copied') } catch { toast.error('Copy failed: select the secret') }
  }
  return (
    <SysModal title="Webhook Secret" onClose={onClose} testid="set-face-secret">
      <div className="space-y-3">
        <p className="flex items-start gap-2 text-sm text-slate-700"><CheckCircle2 size={18} className="shrink-0 text-emerald-700" aria-hidden="true" />
          <span>The new secret of <b className="font-medium"><bdi>{s.name}</bdi></b>:</span></p>
        <code className="block select-all break-all rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs" dir="ltr" data-testid="set-face-secret-value">{s.webhook_secret}</code>
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">Put this in that model's ATTENDANCE_WEBHOOK_SECRET. It is not shown again.</p>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={copy} data-testid="set-face-secret-copy"><Copy size={15} aria-hidden="true" /> Copy</button>
          <button type="button" className="btn-primary" onClick={onClose}>Done</button>
        </div>
      </div>
    </SysModal>
  )
}

function ModelRow({ s, siteName, onEdit, onDefault, onCheck, onSecret, onRemove, checking }) {
  const sites = (s.location_ids || []).map(siteName).filter(Boolean)
  return (
    <li className={`flex flex-col gap-3 p-4 sm:flex-row sm:items-start ${s.is_active ? '' : 'is-off'}`} data-testid={`set-face-${s.id}`}>
      <Server size={18} className="hidden shrink-0 text-brand-600 sm:mt-0.5 sm:block" aria-hidden="true" />
      <div className="min-w-0 flex-1 space-y-0.5 [overflow-wrap:anywhere]">
        <p className="flex flex-wrap items-center gap-2 font-medium text-slate-900"><bdi>{s.name}</bdi>
          {s.is_default && <span className="chip bg-brand-50 text-brand-700" data-testid="model-default">Default</span>}
          {s.online === false ? <Chip status="down" label="Not Answering" /> : s.online ? <Chip status="ok" label="Online" /> : <Chip status="unknown" label="Not Checked" />}
          {!s.is_active && <span className="chip bg-slate-100 text-slate-600">Turned Off</span>}
        </p>
        <p className="font-mono text-xs text-slate-600" dir="ltr">{s.url}</p>
        <p className="text-xs text-slate-500">API key: <span data-testid={`set-face-${s.id}-key`}>{s.has_api_key ? `Saved (${s.api_key_hint})` : 'Not set'}</span>
          {s.aie_project_id ? ` · AI Ecosystem project ${s.aie_project_id}` : ''} · Sites: {sites.length ? sites.join(', ') : 'every site without a model of its own'}</p>
        <p className="text-xs text-slate-500">Last checked {when(utc(s.last_check_at))}</p>
        {s.last_error && <p className="text-xs text-red-700">{s.last_error}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-1">
        <button type="button" className="btn-secondary min-h-11 text-xs sm:min-h-9" aria-label={`Edit ${s.name}`} onClick={onEdit}><Pencil size={13} aria-hidden="true" /> Edit</button>
        {!s.is_default && <button type="button" className="btn-secondary min-h-11 text-xs sm:min-h-9" aria-label={`Make ${s.name} the default`} onClick={onDefault}><Star size={13} aria-hidden="true" /> Make Default</button>}
        <button type="button" className="btn-secondary min-h-11 text-xs sm:min-h-9" aria-label={`Check ${s.name}`} onClick={onCheck} disabled={checking}>
          <RefreshCw size={13} className={checking ? 'animate-spin motion-reduce:animate-none' : ''} aria-hidden="true" /> Check</button>
        <button type="button" className="btn-secondary min-h-11 text-xs sm:min-h-9" aria-label={`New secret for ${s.name}`} onClick={onSecret}><KeyRound size={13} aria-hidden="true" /> New Secret</button>
        <IconBtn label={`Remove ${s.name}`} title="Remove" onClick={onRemove} testid={`set-face-remove-${s.id}`} tone="text-slate-500 hover:text-red-700"><Trash2 size={15} aria-hidden="true" /></IconBtn>
      </div>
    </li>
  )
}

export default function FaceServersCard() {
  const qc = useQueryClient()
  const q = useSetting('face', 'face-servers')
  const { data: sites = [] } = useFactories()
  const [editing, setEditing] = useState(null)     // 'new' | a model
  const [secret, setSecret] = useState(null)
  const [asking, setAsking] = useState(null)       // { kind: 'remove' | 'secret', s }
  const [askErr, setAskErr] = useState('')
  const refresh = () => qc.invalidateQueries({ queryKey: KEY })
  const replace = (s) => qc.setQueryData(KEY, (list) => (list || []).map((x) => (x.id === s.id ? s : x)))
  const makeDefault = useMutation({
    mutationFn: (s) => sys.put(`${PATH}/${s.id}`, { is_default: true }).then((r) => r.data),
    onSuccess: (s) => { refresh(); toast.success(`${s.name} is the default model`) },
    onError: (e) => toast.error(msg(e, 'Could not change the default model')),
  })
  const check = useMutation({
    mutationFn: (s) => sys.post(`${PATH}/${s.id}/check`).then((r) => r.data),
    onSuccess: (s) => { replace(s); toast[s.online ? 'success' : 'error'](s.online ? `${s.name} answers` : `${s.name} did not answer${s.last_error ? `: ${s.last_error}` : ''}`) },
    onError: (e) => toast.error(msg(e, 'Could not check the model')),
  })
  const close = () => { setAsking(null); setAskErr('') }
  const act = useMutation({
    mutationFn: ({ kind, s }) => (kind === 'remove' ? sys.delete(`${PATH}/${s.id}`) : sys.post(`${PATH}/${s.id}/secret`)).then((r) => r.data),
    onSuccess: (r, { kind, s }) => {
      close()
      // the secret is kept only in its dialog, not in the list
      if (kind === 'remove') { refresh(); toast.success(`Removed: ${s.name}`) } else { replace({ ...r, webhook_secret: undefined }); setSecret(r) }
    },
    onError: (e, { kind }) => setAskErr(msg(e, kind === 'remove' ? 'Could not remove the face model' : 'Could not make a new secret')),
  })
  const siteName = (id) => {
    const x = sites.find((y) => y.id === id)
    return x ? `${x.name}${x.company ? ` (${x.company})` : ''}` : null
  }
  const list = q.data || []
  const add = <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setEditing('new')} data-testid="set-face-add"><Plus size={15} aria-hidden="true" /> Add Face Model</button>
  return (
    <SettingsCard id="face" icon={ScanFace} title="Face Models" q={q} fallback="Could not load the face models"
      text="The face-attendance models every company's cameras use: one central model, or one per plant. The default one serves every site without a model of its own."
      status={list.length > 0 && (list.some((s) => s.online === false) ? <Chip status="degraded" label="One Not Answering" /> : <Chip status="ok" label={`${list.length} Model${list.length === 1 ? '' : 's'}`} />)}>
      {(models) => (
        <div className="space-y-3">
          {models.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-300 p-4 text-center">
              <p className="font-medium text-slate-900">No Face Model Yet</p>
              <p className="mb-3 text-sm text-slate-500">Add the face-attendance model's address and API key. The first one is the default.</p>
              {add}
            </div>
          ) : (
            <>
              <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200" data-testid="set-face-list">
                {models.map((s) => (
                  <ModelRow key={s.id} s={s} siteName={siteName} checking={check.isPending && check.variables?.id === s.id}
                    onEdit={() => setEditing(s)} onDefault={() => makeDefault.mutate(s)} onCheck={() => check.mutate(s)}
                    onSecret={() => setAsking({ kind: 'secret', s })} onRemove={() => setAsking({ kind: 'remove', s })} />
                ))}
              </ul>
              <div className="flex justify-end">{add}</div>
            </>
          )}
          {editing && (
            <ModelForm key={editing === 'new' ? 'new' : editing.id} model={editing === 'new' ? null : editing} sites={sites} first={models.length === 0}
              onClose={() => setEditing(null)}
              onSaved={(s) => { setEditing(null); refresh(); if (s.webhook_secret) setSecret(s) }} />
          )}
          {secret && <SecretShown s={secret} onClose={() => setSecret(null)} />}
          {asking && (
            <TabTrap>
              <ConfirmDialog danger busy={act.isPending} testid="set-face-confirm" onClose={close} onConfirm={() => act.mutate(asking)}
                title={asking.kind === 'remove' ? `Remove ${asking.s.name}?` : `New Secret for ${asking.s.name}?`}
                confirmLabel={act.isPending ? (asking.kind === 'remove' ? 'Removing…' : 'Making…') : asking.kind === 'remove' ? 'Remove' : 'Make New Secret'}>
                {asking.kind === 'remove'
                  ? <p>The face model <b className="font-medium"><bdi>{asking.s.name}</bdi></b> leaves every company. Its cameras must be moved or removed first.</p>
                  : <p>The old webhook secret of <b className="font-medium"><bdi>{asking.s.name}</bdi></b> stops at once. The new one is shown once, to put in the model's .env.</p>}
                <FormError text={askErr} testid="set-face-confirm-error" />
              </ConfirmDialog>
            </TabTrap>
          )}
        </div>
      )}
    </SettingsCard>
  )
}
