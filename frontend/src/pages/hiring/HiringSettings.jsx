import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ImageUp, Loader2, Save } from 'lucide-react'
import { errorText } from '../../services/errors'
import { checkForm, focusFirstError } from '../../services/validate'
import toast from 'react-hot-toast'
import api from '../../services/api'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { errProps } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Field } from '../../components/hiringCommon'

// [key, label, hint, min, max, step]
const NUMBERS = [
  ['pool_months', 'Keep talent-pool people for (months)', 'after their last activity, when they agreed to the pool', 1, 120, 1],
  ['application_months', 'Keep other applicants for (months)', 'a one-off application, no pool consent', 1, 120, 1],
  ['deletion_notice_hours', 'Deletion notice (hours before)', 'they get a keep / delete link', 1, 720, 1],
  ['referral_wait_days', 'Referral bonus due after (days)', 'from the joiner’s first day', 0, 730, 1],
  ['low_confidence', 'Low-confidence resume reading', '0 to 1: below this, the resume goes to HR', 0, 1, 0.05],
  ['chat_per_hour', 'Chat messages per hour', 'per web chat or phone, against abuse', 1, 10000, 1],
]
const KEYS = [...NUMBERS.map((n) => n[0]), 'assistant_name', 'consent_version', 'meera_knockout']
// routers/recruit.py SettingsIn: every field optional (empty keeps the saved value)
const RULES = {
  ...Object.fromEntries(NUMBERS.map(([k, , , min, max, step]) => [k, { number: true, integer: step === 1, minNum: min, maxNum: max }])),
  assistant_name: { max: 40 },
  consent_version: { max: 20 },
}

function Form({ data }) {
  const qc = useQueryClient()
  const [v, setV] = useState(() => Object.fromEntries(KEYS.map((k) => [k, typeof data[k] === 'boolean' ? data[k] : String(data[k] ?? '')])))
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (k) => (e) => { const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV((x) => ({ ...x, [k]: val })); setErrs((x) => ({ ...x, [k]: '' })); setFormErr('') }
  const save = useMutation({
    mutationFn: () => api.put('/api/recruit/settings', {
      ...Object.fromEntries(NUMBERS.map(([k]) => [k, v[k] === '' ? null : Number(v[k])])),
      assistant_name: v.assistant_name.trim() || null, consent_version: v.consent_version.trim() || null, meera_knockout: v.meera_knockout,
    }).then((r) => r.data),
    onSuccess: (out) => { qc.setQueryData(['hiring', 'settings'], out); toast.success('Hiring settings saved') },
    onError: (e) => { const x = splitErrors(e, KEYS, 'Could not save the settings'); setErrs(x.fields); setFormErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, RULES)
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4 max-w-3xl" data-testid="hiring-settings">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="hs-assistant_name" label="Candidate assistant's name" hint="what candidates see in the chat" error={errs.assistant_name}>
          <input id="hs-assistant_name" className="input" maxLength={40} value={v.assistant_name} onChange={set('assistant_name')} disabled={busy} {...errProps('hs-assistant_name', errs.assistant_name)} />
        </Field>
        <Field id="hs-consent_version" label="Consent text version" hint="change it when the consent wording changes" error={errs.consent_version}>
          <input id="hs-consent_version" className="input" maxLength={20} value={v.consent_version} onChange={set('consent_version')} disabled={busy} {...errProps('hs-consent_version', errs.consent_version)} />
        </Field>
        {NUMBERS.map(([k, label, hint, min, max, step]) => (
          <Field key={k} id={`hs-${k}`} label={label} hint={hint} error={errs[k]}>
            <input id={`hs-${k}`} type="number" min={min} max={max} step={step} inputMode={step === 1 ? 'numeric' : 'decimal'} className="input" value={v[k]} onChange={set(k)} disabled={busy} {...errProps(`hs-${k}`, errs[k])} />
          </Field>
        ))}
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5" checked={v.meera_knockout} onChange={set('meera_knockout')} disabled={busy} data-testid="hs-meera-knockout" />
        <span>The assistant may end screening on a knock-out answer <span className="text-slate-500">(politely; the person stays in the pool if they agreed). Off: a knock-out goes to HR instead.</span></span>
      </label>
      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
        <div className="me-auto min-w-0"><FormError text={formErr} /></div>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="hs-save">{busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {busy ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  )
}

export default function HiringSettings() {
  const q = useQuery({ queryKey: ['hiring', 'settings'], queryFn: () => api.get('/api/recruit/settings').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">How long applicants' data is kept, and how the candidate assistant behaves. Only full HR can change these.</p>
      <Form key={JSON.stringify(q.data)} data={q.data} />
      <Logos />
    </div>
  )
}

// the logo on each company's careers page
function Logos() {
  const ents = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const [stamp, setStamp] = useState(Date.now())
  const up = useMutation({
    mutationFn: ({ id, file }) => { const f = new FormData(); f.append('file', file); return api.post(`/api/recruit/branding/${id}/logo`, f) },
    onSuccess: () => { toast.success('Logo saved'); setStamp(Date.now()) },
    onError: (e) => toast.error(errorText(e, 'Could not save the logo')),
  })
  const list = Array.isArray(ents.data) ? ents.data : (ents.data?.entities || [])
  if (!list.length) return null
  return (
    <section className="card p-4 space-y-3" data-testid="hs-logos">
      <h2 className="font-semibold">Careers Page Logo</h2>
      <p className="text-sm text-slate-500">PNG, JPG or WebP, up to 2 MB. Shown on the company's careers page.</p>
      {list.map((e) => (
        <div key={e.id} className="flex flex-wrap items-center gap-3">
          <img src={`/api/public/careers/${e.id}/logo?t=${stamp}`} alt="" className="h-10 w-auto max-w-[160px] object-contain"
            onError={(ev) => { ev.currentTarget.style.display = 'none' }} onLoad={(ev) => { ev.currentTarget.style.display = '' }} />
          <span className="text-sm me-auto min-w-0 [overflow-wrap:anywhere]">{e.name}</span>
          <label className="btn-secondary text-sm cursor-pointer">
            {up.isPending && up.variables?.id === e.id ? <Loader2 size={14} className="animate-spin" /> : <ImageUp size={14} />} Upload Logo
            <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" data-testid={`hs-logo-${e.id}`}
              onChange={(ev) => {
                const file = ev.target.files?.[0]
                ev.target.value = ''
                if (file && file.size > 2 * 1024 * 1024) toast.error('A PNG, JPG or WebP image up to 2 MB, please')
                else if (file) up.mutate({ id: e.id, file })
              }} />
          </label>
        </div>
      ))}
    </section>
  )
}
