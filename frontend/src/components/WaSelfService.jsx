import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, FileText, KeyRound, Loader2, Paperclip, RefreshCw, Save, Send, Trash2, MessageSquare } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { FieldError } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'
import { focusFirst } from './jobCommon'
import EmployeePick from './EmployeePick'
import EmptyState from './EmptyState'

// Roadmap 28 L: self-service on WhatsApp (settings, Meta / Twilio set-up, a test chat, the conversations)

const KEY = ['wa-selfservice']
const FEATURE_LABELS = {
  payslip: 'Payslip', balance: 'Leave balance', apply: 'Apply for leave', myleaves: 'My leave requests', attendance: 'Attendance',
  holidays: 'Holidays', claims: 'Claims and advances', help: 'Talk to HR (helpdesk ticket)', approvals: 'Managers approve leave',
  files: 'Receive photos and files (ID, bills, to HR)', training: 'My training (courses due, with links)',
}
const TONE = { delivered: 'bg-emerald-100 text-emerald-800', read: 'bg-emerald-100 text-emerald-800', sent: 'bg-green-100 text-green-700', test: 'bg-blue-100 text-blue-700', failed: 'bg-red-100 text-red-700', queued: 'bg-amber-100 text-amber-800', received: 'bg-slate-100 text-slate-700' }
const CODES = ['971', '966', '974', '965', '968', '973', '91', '44', '1']
const sid = (f) => `wa-set-${f}`

async function copyText(text) {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text)
    else {
      const t = document.createElement('textarea')
      t.value = text
      document.body.appendChild(t)
      t.select()
      document.execCommand('copy')
      t.remove()
    }
    toast.success('Copied')
  } catch { toast.error('Could not copy: select it and copy by hand') }
}

// "+919876543210" -> "+91••••3210"
export function maskPhone(p) {
  const d = String(p || '').replace(/\D/g, '')
  if (d.length < 5) return p || '—'
  const cc = CODES.find((c) => d.startsWith(c) && d.length > c.length + 6) || ''
  return `+${cc}••••${d.slice(-4)}`
}

const fmtSize = (n) => (n == null ? '' : n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(1)} MB`)
const fmtAt = (s) => { const d = new Date(s); return Number.isNaN(d.getTime()) ? '' : d.toLocaleString() }

/* ─────────────────────────────────────────────────────────────── settings */

function SettingsCard({ s }) {
  const qc = useQueryClient()
  const [v, setV] = useState({ enabled: !!s.enabled, features: { ...s.features }, keep_days: String(s.keep_days ?? 90) })
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const names = s.features_all?.length ? s.features_all : Object.keys(FEATURE_LABELS)
  const save = useMutation({
    mutationFn: () => api.put('/api/messaging/self-service', { enabled: v.enabled, features: v.features, keep_days: Number(v.keep_days) }).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(KEY, d)
      setV({ enabled: !!d.enabled, features: { ...d.features }, keep_days: String(d.keep_days) })
      toast.success('Self-service settings saved')
    },
    onError: (e) => {
      const x = splitErrors(e, ['enabled', 'features', 'keep_days'], 'Could not save the settings')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirst(x.fields, sid)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const n = Number(v.keep_days)
    if (v.keep_days === '' || !Number.isInteger(n) || n < 7 || n > 3650) { setErrs({ keep_days: '7 to 3,650 days' }); focusFirst({ keep_days: 1 }, sid); return }
    setErrs({}); setFormErr('')
    save.mutate()
  }
  const busy = save.isPending
  return (
    <form onSubmit={submit} noValidate className="card p-5 space-y-4" aria-labelledby="wa-set-title" data-testid="wa-settings">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h2 id="wa-set-title" className="font-semibold text-slate-900">Self-service on WhatsApp</h2>
          <p id="wa-set-enabled-hint" className="text-sm text-slate-600">Workers can message the company number for payslips, leave and more</p>
        </div>
        <button id={sid('enabled')} type="button" role="switch" aria-checked={v.enabled} aria-label="Self-service on WhatsApp" aria-describedby="wa-set-enabled-hint" disabled={busy}
          onClick={() => setV((x) => ({ ...x, enabled: !x.enabled }))} data-testid="wa-enabled"
          className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition ${v.enabled ? 'bg-brand-600' : 'bg-slate-300'} disabled:opacity-60`}>
          <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition ${v.enabled ? 'translate-x-6 rtl:-translate-x-6' : 'translate-x-1 rtl:-translate-x-1'}`} />
        </button>
      </div>
      <fieldset className="rounded-lg border border-slate-200 p-3">
        <legend className="px-1 text-sm font-semibold text-slate-800">What workers can do</legend>
        <div className="grid gap-x-4 gap-y-1 sm:grid-cols-2">
          {names.map((f) => (
            <label key={f} className="flex items-center gap-2 text-sm text-slate-800 min-h-11 sm:min-h-8">
              <input type="checkbox" checked={!!v.features[f]} disabled={busy} data-testid={`wa-feature-${f}`}
                onChange={(e) => setV((x) => ({ ...x, features: { ...x.features, [f]: e.target.checked } }))} />
              {FEATURE_LABELS[f] || f}
            </label>
          ))}
        </div>
        <p className="text-xs text-slate-500 mt-1">“Managers approve leave” shows only to a manager with leave waiting.</p>
      </fieldset>
      <div>
        <label htmlFor={sid('keep_days')} className="label">Keep what workers typed for</label>
        <div className="flex items-center gap-2">
          <input id={sid('keep_days')} type="number" min={7} max={3650} step="1" inputMode="numeric" dir="ltr" className="input w-28 min-h-11 sm:min-h-0" value={v.keep_days}
            onChange={(e) => { setV((x) => ({ ...x, keep_days: e.target.value })); setErrs((x) => ({ ...x, keep_days: '' })); setFormErr('') }} disabled={busy}
            aria-describedby={`${sid('keep_days')}-hint${errs.keep_days ? ` ${sid('keep_days')}-error` : ''}`} aria-invalid={errs.keep_days ? true : undefined} data-testid="wa-keep-days" />
          <span className="text-sm text-slate-700">days</span>
        </div>
        <p id={`${sid('keep_days')}-hint`} className="text-xs text-slate-500 mt-1">After that the text is blanked; the record that a message came stays.</p>
        <FieldError id={`${sid('keep_days')}-error`} text={errs.keep_days} />
      </div>
      <FormError text={formErr} testid="wa-set-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="wa-set-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── Meta / Twilio set-up */

function CopyRow({ id, label, value, hint, testid, children }) {
  return (
    <div>
      <label htmlFor={id} className="label">{label}</label>
      <div className="flex flex-wrap items-center gap-2">
        <input id={id} readOnly dir="ltr" className="input flex-1 min-w-[14rem] font-mono text-xs min-h-11 sm:min-h-0" value={value || ''} onFocus={(e) => e.target.select()}
          aria-describedby={hint ? `${id}-hint` : undefined} data-testid={testid} />
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => copyText(value || '')} disabled={!value} aria-label={`Copy the ${label.toLowerCase()}`} data-testid={`${testid}-copy`}>
          <Copy size={14} aria-hidden="true" /> Copy
        </button>
        {children}
      </div>
      {hint && <p id={`${id}-hint`} className="text-xs text-slate-500 mt-1">{hint}</p>}
    </div>
  )
}

function SetupCard({ s }) {
  const qc = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const [secret, setSecret] = useState('')
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const token = useMutation({
    mutationFn: () => api.put('/api/messaging/self-service', { new_verify_token: true }).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(KEY, d); setConfirming(false); toast.success('New token made: paste it in your Meta app') },
    onError: (e) => toast.error(errorText(e, 'Could not make a new token')),
  })
  const save = useMutation({
    mutationFn: () => api.put('/api/messaging/self-service', { app_secret: secret.trim() }).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(KEY, d); setSecret(''); toast.success('App secret saved') },
    onError: (e) => {
      const x = splitErrors(e, ['app_secret'], 'Could not save the app secret')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirst(x.fields, (f) => `wa-meta-${f}`)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (!secret.trim()) { setErrs({ app_secret: 'Paste the app secret' }); focusFirst({ app_secret: 1 }, (f) => `wa-meta-${f}`); return }
    setErrs({}); setFormErr('')
    save.mutate()
  }
  return (
    <section className="card p-5 space-y-4" aria-labelledby="wa-setup-title" data-testid="wa-setup">
      <div>
        <h2 id="wa-setup-title" className="font-semibold text-slate-900">Connect the WhatsApp Number</h2>
        <p className="text-sm text-slate-600">Replies are free messages within 24 hours of the worker's message, so no new templates are needed.</p>
      </div>
      {s.provider === 'test' && <p className="rounded-lg bg-blue-50 px-3 py-2 text-sm text-blue-800" data-testid="wa-test-mode">Test mode: while the provider is “test”, nothing is sent. Replies are only written to the conversations below.</p>}
      {s.provider === 'off' && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">Messaging is off: workers' messages get no reply. Choose a provider on the “Messages to Staff” tab.</p>}

      <fieldset className="rounded-lg border border-slate-200 p-3 space-y-3">
        <legend className="px-1 text-sm font-semibold text-slate-800">Meta (WhatsApp Cloud API)</legend>
        <p className="text-xs text-slate-600">In your Meta app → WhatsApp → Configuration: paste the address and token, then subscribe to 'messages'.</p>
        <CopyRow id="wa-meta-webhook" label="Webhook address" value={s.meta_webhook} testid="wa-meta-webhook" />
        <CopyRow id="wa-meta-token" label="Verify token" value={s.verify_token} testid="wa-verify-token">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setConfirming(true)} disabled={token.isPending} aria-expanded={confirming} data-testid="wa-new-token">
            <KeyRound size={14} aria-hidden="true" /> New Token
          </button>
        </CopyRow>
        {confirming && (
          <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 space-y-2" role="alertdialog" aria-labelledby="wa-token-confirm-title" data-testid="wa-token-confirm">
            <p id="wa-token-confirm-title" className="text-sm font-semibold text-slate-900">Make a new verify token?</p>
            <p className="text-xs text-slate-600">The old one stops working: paste the new one in your Meta app and verify again.</p>
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setConfirming(false)} disabled={token.isPending} autoFocus>Back</button>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => token.mutate()} disabled={token.isPending} data-testid="wa-new-token-yes">
                {token.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <KeyRound size={15} aria-hidden="true" />} Make a New Token
              </button>
            </div>
          </div>
        )}
        <form onSubmit={submit} noValidate className="space-y-2" data-testid="wa-secret-form">
          <label htmlFor="wa-meta-app_secret" className="label">App secret {s.has_app_secret && <span className="font-normal text-emerald-700" data-testid="wa-secret-saved">Saved</span>}</label>
          <div className="flex flex-wrap items-center gap-2">
            <input id="wa-meta-app_secret" type="password" autoComplete="new-password" className="input flex-1 min-w-[14rem] min-h-11 sm:min-h-0" value={secret}
              onChange={(e) => { setSecret(e.target.value); setErrs({}); setFormErr('') }} disabled={save.isPending}
              placeholder={s.has_app_secret ? 'Enter a new one to change it' : ''}
              aria-describedby={`wa-meta-app_secret-hint${errs.app_secret ? ' wa-meta-app_secret-error' : ''}`} aria-invalid={errs.app_secret ? true : undefined} data-testid="wa-secret" />
            <button type="submit" className="btn-secondary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="wa-secret-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Secret'}
            </button>
          </div>
          <p id="wa-meta-app_secret-hint" className="text-xs text-slate-500">Meta app → App settings → Basic. It checks that a message really came from Meta; it is never shown again.</p>
          <FieldError id="wa-meta-app_secret-error" text={errs.app_secret} />
          <FormError text={formErr} testid="wa-secret-error" />
        </form>
      </fieldset>

      <fieldset className="rounded-lg border border-slate-200 p-3 space-y-3">
        <legend className="px-1 text-sm font-semibold text-slate-800">Twilio</legend>
        <CopyRow id="wa-twilio-webhook" label="Twilio address" value={s.twilio_webhook} testid="wa-twilio-webhook"
          hint="Set it as 'A message comes in' for your WhatsApp sender. Twilio's auth token (on the “Messages to Staff” tab) checks the signature." />
      </fieldset>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── test chat */

function Bubble({ m, onPick, busy }) {
  if (m.from === 'me') {
    return (
      <li className="flex justify-end" data-testid="wa-bubble-me">
        <p className="max-w-[80%] rounded-2xl rounded-ee-sm bg-emerald-100 px-3 py-2 text-sm text-slate-900 whitespace-pre-wrap break-words">{m.text}</p>
      </li>
    )
  }
  if (m.from === 'none') return <li className="text-center text-xs text-slate-500" data-testid="wa-bubble-none">{m.text}</li>
  return (
    <li className="flex justify-start" data-testid="wa-bubble-bot">
      <div className="max-w-[85%] rounded-2xl rounded-ss-sm bg-white px-3 py-2 text-sm text-slate-900 shadow-sm space-y-2">
        {m.text && <p className="whitespace-pre-wrap break-words">{m.text}</p>}
        {m.kind === 'document' && (
          <p className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2 py-1.5" data-testid="wa-file">
            <FileText size={16} className="text-red-600 shrink-0" aria-hidden="true" />
            <span className="min-w-0 break-all font-medium">{m.filename || 'File'}</span>
            {m.size != null && <span className="shrink-0 text-xs text-slate-500">{fmtSize(m.size)}</span>}
          </p>
        )}
        {m.kind === 'options' && (m.options || []).length > 0 && (
          <ul className="space-y-1" aria-label={m.button || 'Options'}>
            {m.options.map((o) => (
              <li key={o.id}>
                <button type="button" className="w-full rounded-lg border border-brand-200 px-3 min-h-11 sm:min-h-8 text-sm font-medium text-brand-700 hover:bg-brand-50 disabled:opacity-60 text-start"
                  onClick={() => onPick(o)} disabled={busy} aria-describedby={o.description ? `wa-opt-${m.id}-${o.id}` : undefined} data-testid={`wa-opt-${o.id}`}>
                  {o.title}
                </button>
                {o.description && <span id={`wa-opt-${m.id}-${o.id}`} className="block px-1 text-xs text-slate-500">{o.description}</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </li>
  )
}

let seq = 0

function TestChat() {
  const qc = useQueryClient()
  const [who, setWho] = useState('')
  const [whom, setWhom] = useState(null)
  const [chats, setChats] = useState({})
  const [text, setText] = useState('')
  const logRef = useRef(null)
  const chat = chats[who] || []
  const add = (id, items) => setChats((c) => ({ ...c, [id]: [...(c[id] || []), ...items.map((x) => ({ ...x, id: ++seq }))] }))
  const send = useMutation({
    mutationFn: ({ id, body, file }) => {
      if (!file) return api.post('/api/messaging/self-service/test', { employee_id: Number(id), ...body }).then((r) => r.data)
      const fd = new FormData()
      fd.append('employee_id', id)
      fd.append('text', body.text || '')
      fd.append('file', file)
      return api.post('/api/messaging/self-service/test-file', fd).then((r) => r.data)
    },
    onMutate: ({ id, shown }) => add(id, [{ from: 'me', text: shown }]),
    onSettled: () => qc.invalidateQueries({ queryKey: ['wa-conversations'] }),
    onSuccess: (replies, { id }) => add(id, replies.length ? replies.map((r) => ({ from: 'bot', ...r })) : [{ from: 'none', text: 'No reply (a repeat, or too many messages this hour)' }]),
    onError: (e, { id }) => { add(id, [{ from: 'none', text: errorText(e, 'Could not send') }]); toast.error(errorText(e, 'Could not send')) },
  })
  useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight }, [chat.length])
  const submit = (e) => {
    e.preventDefault()
    const t = text.trim()
    if (!who || !t) return
    send.mutate({ id: who, body: { text: t }, shown: t })
    setText('')
  }
  const pick = (o) => send.mutate({ id: who, body: { text: o.title, option_id: o.id }, shown: o.title })
  const attach = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!who || !f) return
    const t = text.trim()
    send.mutate({ id: who, body: { text: t }, file: f, shown: `📎 ${f.name}${t ? `
${t}` : ''}` })
    setText('')
  }
  const name = whom?.name
  return (
    <section className="card p-5 space-y-3" aria-labelledby="wa-test-title" data-testid="wa-test">
      <div>
        <h2 id="wa-test-title" className="font-semibold text-slate-900">Try It as a Worker</h2>
        <p className="text-sm text-slate-600">Type as an employee and see the replies. Nothing leaves the server; it works while self-service is off, with the features saved above.</p>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex-1 min-w-[14rem]">
          <label htmlFor="wa-test-employee" className="label">Employee</label>
          <EmployeePick id="wa-test-employee" className="input min-h-11 sm:min-h-0" value={who} placeholder="Choose…"
            onChange={(e, p) => { setWho(e.target.value); setWhom(p) }} data-testid="wa-test-employee" />
        </div>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setChats((c) => ({ ...c, [who]: [] }))} disabled={!who || !chat.length} data-testid="wa-test-clear">
          <Trash2 size={14} aria-hidden="true" /> Clear
        </button>
      </div>
      <div className="rounded-xl bg-[#efeae2] p-3">
        <ol ref={logRef} className="relative h-80 overflow-y-auto space-y-2" role="log" aria-live="polite" aria-label={name ? `Chat as ${name}` : 'Chat'} data-testid="wa-chat-log">
          {!chat.length && <li className="text-center text-xs text-slate-600 pt-4">{who ? 'Say “hi” to see the menu.' : 'Choose an employee to start.'}</li>}
          {chat.map((m) => <Bubble key={m.id} m={m} onPick={pick} busy={send.isPending} />)}
          {send.isPending && <li className="text-xs text-slate-500" aria-hidden="true"><Loader2 size={14} className="inline animate-spin" /> …</li>}
        </ol>
      </div>
      <form onSubmit={submit} noValidate className="flex gap-2" data-testid="wa-test-form">
        <label className={`btn-secondary min-h-11 sm:min-h-0 cursor-pointer ${!who || send.isPending ? 'pointer-events-none opacity-60' : ''}`} title="Send a photo or file (the message box is its caption)">
          <Paperclip size={15} aria-hidden="true" /><span className="sr-only">Attach a photo or file</span>
          <input type="file" className="sr-only" accept=".pdf,.jpg,.jpeg,.png,.webp,.docx,image/*,application/pdf" onChange={attach} disabled={!who || send.isPending} data-testid="wa-test-attach" />
        </label>
        <label htmlFor="wa-test-text" className="sr-only">Message</label>
        <input id="wa-test-text" className="input flex-1 min-w-0 min-h-11 sm:min-h-0" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} disabled={!who}
          placeholder={who ? 'Type a message' : 'Choose an employee first'} autoComplete="off" data-testid="wa-test-text" />
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={!who || !text.trim() || send.isPending} data-testid="wa-test-send">
          {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Send
        </button>
      </form>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── conversations */

function Conversations() {
  const q = useQuery({ queryKey: ['wa-conversations'], queryFn: () => api.get('/api/messaging/self-service/conversations').then((r) => r.data) })
  const [open, setOpen] = useState(null)
  const list = q.data || []
  const cur = list.find((c) => c.phone === open)
  const label = (c) => {
    const test = String(c.phone).startsWith('test-')
    return `${c.employee || (test ? 'Test chat' : maskPhone(c.phone))}${test ? ' (test)' : ''}`
  }
  return (
    <section className="card p-5 space-y-3" aria-labelledby="wa-conv-title" data-testid="wa-conversations">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="wa-conv-title" className="font-semibold text-slate-900 me-auto">Conversations</h2>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => q.refetch()} disabled={q.isFetching} data-testid="wa-conv-refresh">
          <RefreshCw size={14} className={q.isFetching ? 'animate-spin' : ''} aria-hidden="true" /> Refresh
        </button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the conversations" testId="wa-conv-error" />
      ) : !list.length ? <EmptyState icon={MessageSquare} title="No Messages Yet" text="Messages from workers show up here." compact testid="wa-conv-empty" /> : (
        <div className="grid gap-3 md:grid-cols-[16rem_1fr]">
          <ul className="relative space-y-1 md:max-h-[28rem] md:overflow-y-auto" aria-label="Numbers">
            {list.map((c) => (
              <li key={c.phone}>
                <button type="button" onClick={() => setOpen(c.phone)} aria-pressed={open === c.phone} data-testid={`wa-conv-${c.phone}`}
                  className={`w-full rounded-lg px-3 min-h-11 py-1.5 text-start text-sm ${open === c.phone ? 'bg-brand-50 text-brand-800 font-medium' : 'hover:bg-slate-50 text-slate-800'}`}>
                  <span className="block break-words">{label(c)}</span>
                  <span className="block text-xs text-slate-500">{c.messages.length} message{c.messages.length === 1 ? '' : 's'}{c.messages.length ? ` · ${fmtAt(c.messages[c.messages.length - 1].at)}` : ''}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="min-w-0 rounded-xl bg-slate-50 p-3" data-testid="wa-conv-messages">
            {!cur ? <p className="text-sm text-slate-500">Open a number to see its messages.</p> : (
              <ol className="relative space-y-2 md:max-h-[28rem] md:overflow-y-auto" aria-label={`Messages with ${label(cur)}`}>
                {cur.messages.map((m) => (
                  <li key={m.id} className={`flex ${m.direction === 'in' ? 'justify-end' : 'justify-start'}`}>
                    <div className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm shadow-sm ${m.direction === 'in' ? 'bg-emerald-100 rounded-ee-sm' : 'bg-white rounded-ss-sm'}`}>
                      <p className="whitespace-pre-wrap break-words text-slate-900">{m.body || <span className="italic text-slate-500">(blanked)</span>}</p>
                      <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                        <span>{m.direction === 'in' ? 'Worker' : 'Reply'} · {fmtAt(m.at)}</span>
                        <span className={`px-1.5 py-0.5 rounded-full font-medium ${TONE[m.status] || 'bg-slate-100 text-slate-700'}`}>{m.status}</span>
                      </p>
                      {m.status === 'failed' && m.error && <p className="text-xs text-red-700 [overflow-wrap:anywhere]">{m.error}</p>}
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the tab */

export default function WaSelfService() {
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get('/api/messaging/self-service').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the self-service settings" testId="wa-error" />
  return (
    <div className="space-y-5" data-testid="wa-selfservice">
      <SettingsCard s={q.data} />
      <SetupCard s={q.data} />
      <TestChat />
      <Conversations />
      <p className="flex items-center gap-1.5 text-xs text-slate-500"><MessageSquare size={13} aria-hidden="true" /> A worker is known by their phone number, matched to one active employee. They can send STOP to turn messages off.</p>
    </div>
  )
}
