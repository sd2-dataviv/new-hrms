import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { MessageCircle, Loader2, Send, Save } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { errorText } from '../services/errors'
import WaSelfService from '../components/WaSelfService'
import EmployeePick from '../components/EmployeePick'
import { ALL_LANGS, dirOf } from '../i18n/langs'

const SMS_VIA = [['provider', 'The provider above (Twilio)'], ['android', 'An Android phone (SMS Gateway for Android)'], ['india', 'An Indian SMS provider with DLT (MSG91 / other)'], ['off', 'No SMS']]
const LANG_NAME = Object.fromEntries(ALL_LANGS.map((l) => [l.code, l.english]))
const PROVIDERS = [['test', 'Test mode (record only, nothing is sent)'], ['meta', 'WhatsApp Cloud API (Meta)'], ['twilio', 'Twilio (SMS or WhatsApp)'], ['off', 'Off']]
const TABS = [['notify', 'Messages to staff'], ['selfservice', 'Self-service']]
const TONE = { delivered: 'bg-emerald-100 text-emerald-800', sent: 'bg-green-100 text-green-700', test: 'bg-blue-100 text-blue-700', failed: 'bg-red-100 text-red-700', queued: 'bg-amber-100 text-amber-800' }

// Roadmap 28 L: the messages HR sends, and the self-service workers start
export default function Messaging() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'notify'
  const go = (k) => setParams(k === 'notify' ? {} : { tab: k }, { replace: true })
  return (
    <div className="space-y-5 max-w-5xl">
      <div>
        <h1 className="page-title flex items-center gap-2"><MessageCircle size={22} className="text-brand-600" aria-hidden="true" /> Messaging</h1>
        <p className="text-sm text-slate-500 mt-0.5">{tab === 'notify'
          ? 'WhatsApp or SMS to employees when their payslip is final, leave or overtime is decided, a correction is decided, or their shift changes. Only staff with a phone number who said yes get them, in their own language.'
          : 'Workers message the company\'s WhatsApp number and get their payslip, leave balance and more, in their own language.'}</p>
      </div>
      <div className="flex gap-1 overflow-x-auto -mx-1 px-1" role="tablist" aria-label="Messaging">
        {TABS.map(([k, label]) => (
          <button key={k} id={`msg-tab-${k}`} type="button" role="tab" aria-selected={tab === k} aria-controls={`msg-panel-${k}`} tabIndex={tab === k ? 0 : -1}
            className={`shrink-0 rounded-full px-3 min-h-11 sm:min-h-0 sm:py-1.5 text-sm font-medium ${tab === k ? 'bg-brand-600 text-white' : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-50'}`}
            onClick={() => go(k)}
            onKeyDown={(e) => {
              const i = TABS.findIndex(([x]) => x === k)
              const n = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : null
              if (n == null) return
              const next = TABS[(n + TABS.length) % TABS.length][0]
              go(next)
              setTimeout(() => document.getElementById(`msg-tab-${next}`)?.focus(), 0)
            }}
            data-testid={`msg-tab-${k}`}>
            {label}
          </button>
        ))}
      </div>
      <div id={`msg-panel-${tab}`} role="tabpanel" aria-labelledby={`msg-tab-${tab}`}>
        {tab === 'notify' ? <Notifications /> : <WaSelfService />}
      </div>
    </div>
  )
}

/* WhatsApp / SMS to employees (Phase 7 B): the provider, which events, the
 * WhatsApp template names, a test message and the log. */
function Notifications() {
  const qc = useQueryClient()
  const { data: cfg, isLoading } = useQuery({ queryKey: ['messaging'], queryFn: () => api.get('/api/messaging/settings').then((r) => r.data) })
  const { data: log = [] } = useQuery({ queryKey: ['messaging-log'], queryFn: () => api.get('/api/messaging/log').then((r) => r.data), refetchInterval: 10000 })
  const [form, setForm] = useState(null)
  const [testTo, setTestTo] = useState('')
  useEffect(() => { if (cfg && !form) setForm({ ...cfg, meta_token: '', twilio_token: '', android_password: '', india_key: '' }) }, [cfg, form])
  const save = useMutation({
    mutationFn: (b) => api.put('/api/messaging/settings', b).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['messaging'], d); setForm({ ...d, meta_token: '', twilio_token: '', android_password: '', india_key: '' }); toast.success('Messaging settings saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const test = useMutation({
    mutationFn: ({ id, channel }) => api.post('/api/messaging/test', { employee_id: Number(id), ...(channel ? { channel } : {}) }).then((r) => r.data),
    onSuccess: (m) => { qc.invalidateQueries({ queryKey: ['messaging-log'] }); toast.success(`Test message: ${m.status}${m.error ? ` (${m.error})` : ''}`) },
    onError: (e) => toast.error(errorText(e, 'Could not send')),
  })
  if (isLoading || !form) return <LoadingSpinner />
  const set = (k, v) => setForm({ ...form, [k]: v })
  const submit = (e) => {
    e.preventDefault()
    const a = form.android || {}
    const body = { provider: form.provider, channel: form.channel, events: form.events, templates: form.templates, meta: form.meta, twilio: form.twilio,
      sms_via: form.sms_via || 'provider',
      android: { url: (a.url || '').trim(), username: (a.username || '').trim(), limit_minute: Number(a.limit_minute) || 20, limit_day: Number(a.limit_day) || 300 } }
    if (form.meta_token) body.meta_token = form.meta_token
    if (form.twilio_token) body.twilio_token = form.twilio_token
    if (form.android_password) body.android_password = form.android_password
    const ind = form.india || {}
    body.india = { mode: ind.mode || 'msg91', pe_id: (ind.pe_id || '').trim(), header: (ind.header || '').trim().toUpperCase(),
      templates: ind.templates || {}, generic: ind.generic || {} }
    if (form.india_key) body.india_key = form.india_key
    save.mutate(body)
  }
  return (
    <div className="space-y-5">
      <form onSubmit={submit} className="card p-5 space-y-4" data-testid="messaging-form">
        <div className="grid gap-3 md:grid-cols-2">
          <div><label className="label" htmlFor="msg-provider">Provider</label>
            <select id="msg-provider" className="input" value={form.provider} onChange={(e) => set('provider', e.target.value)}>
              {PROVIDERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
          <div><label className="label" htmlFor="msg-channel">Channel</label>
            <select id="msg-channel" className="input" value={form.channel} onChange={(e) => set('channel', e.target.value)}>
              <option value="whatsapp">WhatsApp</option><option value="sms">SMS</option></select></div>
        </div>
        {form.provider === 'test' && <p className="rounded-lg bg-blue-50 px-3 py-2 text-sm text-blue-800">Test mode: messages are written to the log below and nothing leaves the server. Switch to a provider once the client's WhatsApp Business / Twilio account is ready.</p>}
        {form.provider === 'meta' && (
          <div className="grid gap-3 md:grid-cols-3">
            <div><label className="label" htmlFor="msg-pnid">Phone number ID</label><input id="msg-pnid" className="input font-mono" value={form.meta.phone_number_id || ''} onChange={(e) => set('meta', { ...form.meta, phone_number_id: e.target.value })} /></div>
            <div><label className="label" htmlFor="msg-ver">API version</label><input id="msg-ver" className="input font-mono" value={form.meta.api_version || ''} onChange={(e) => set('meta', { ...form.meta, api_version: e.target.value })} /></div>
            <div><label className="label" htmlFor="msg-mtoken">Access token {cfg.has_meta_token && <span className="font-normal text-slate-400">(saved; enter a new one to change)</span>}</label>
              <input id="msg-mtoken" type="password" autoComplete="new-password" className="input" value={form.meta_token} onChange={(e) => set('meta_token', e.target.value)} /></div>
          </div>
        )}
        {form.provider === 'twilio' && (
          <div className="grid gap-3 md:grid-cols-4">
            <div><label className="label" htmlFor="msg-sid">Account SID</label><input id="msg-sid" className="input font-mono" value={form.twilio.account_sid || ''} onChange={(e) => set('twilio', { ...form.twilio, account_sid: e.target.value })} /></div>
            <div><label className="label" htmlFor="msg-ttoken">Auth token {cfg.has_twilio_token && <span className="font-normal text-slate-400">(saved)</span>}</label><input id="msg-ttoken" type="password" autoComplete="new-password" className="input" value={form.twilio_token} onChange={(e) => set('twilio_token', e.target.value)} /></div>
            <div><label className="label" htmlFor="msg-fsms">SMS from</label><input id="msg-fsms" className="input font-mono" placeholder="+1..." value={form.twilio.from_sms || ''} onChange={(e) => set('twilio', { ...form.twilio, from_sms: e.target.value })} /></div>
            <div><label className="label" htmlFor="msg-fwa">WhatsApp from</label><input id="msg-fwa" className="input font-mono" placeholder="+1..." value={form.twilio.from_whatsapp || ''} onChange={(e) => set('twilio', { ...form.twilio, from_whatsapp: e.target.value })} /></div>
          </div>
        )}
        {/* Roadmap 23: SMS can come from an Android phone with its own SIM */}
        <fieldset className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid="msg-sms">
          <legend className="px-1 text-sm font-semibold text-slate-800">SMS</legend>
          <div className="grid gap-3 md:grid-cols-2">
            <div><label className="label" htmlFor="msg-smsvia">Send SMS through</label>
              <select id="msg-smsvia" className="input" value={form.sms_via || 'provider'} onChange={(e) => set('sms_via', e.target.value)}>
                {SMS_VIA.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
            <p className="text-xs text-slate-500 self-end">Now: WhatsApp {cfg.channels_ready?.whatsapp ? `through ${cfg.channels_ready.whatsapp}` : 'not set up'} · SMS {cfg.channels_ready?.sms ? `through ${cfg.channels_ready.sms}` : 'not set up'}{form.provider === 'test' ? ' (Test mode: nothing leaves the server)' : ''}</p>
          </div>
          {(form.sms_via === 'android') && (
            <>
              <p className="text-xs text-slate-600">Install the open source app <b>SMS Gateway for Android</b> on a phone with a SIM, turn on its <b>Local server</b>, and copy the address, username and password it shows. The phone must stay on, on the same network as this server, with battery optimisation off for the app.</p>
              <div className="grid gap-3 md:grid-cols-3">
                <div><label className="label" htmlFor="msg-aurl">Phone address</label><input id="msg-aurl" className="input font-mono" placeholder="http://192.168.1.50:8080" value={form.android?.url || ''} onChange={(e) => set('android', { ...form.android, url: e.target.value })} /></div>
                <div><label className="label" htmlFor="msg-auser">Username</label><input id="msg-auser" className="input font-mono" value={form.android?.username || ''} onChange={(e) => set('android', { ...form.android, username: e.target.value })} /></div>
                <div><label className="label" htmlFor="msg-apass">Password {cfg.has_android_password && <span className="font-normal text-slate-400">(saved)</span>}</label><input id="msg-apass" type="password" autoComplete="new-password" className="input" value={form.android_password} onChange={(e) => set('android_password', e.target.value)} /></div>
                <div><label className="label" htmlFor="msg-amin">Limit a minute</label><input id="msg-amin" type="number" min="1" max="120" className="input" value={form.android?.limit_minute ?? 20} onChange={(e) => set('android', { ...form.android, limit_minute: e.target.value })} /></div>
                <div><label className="label" htmlFor="msg-aday">Limit a day</label><input id="msg-aday" type="number" min="1" max="5000" className="input" value={form.android?.limit_day ?? 300} onChange={(e) => set('android', { ...form.android, limit_day: e.target.value })} /></div>
              </div>
              <p className="text-xs text-slate-500">The limits protect the SIM: operators may block a personal SIM that sends in bulk. A large launch in India needs DLT and an SMS provider.</p>
            </>
          )}
          {form.sms_via === 'india' && <IndiaSms form={form} set={set} cfg={cfg} />}
        </fieldset>
        <div>
          <p className="label">Events</p>
          <div className="card divide-y divide-slate-100">
            {Object.entries(cfg.event_labels).map(([ev, label]) => (
              <div key={ev} className="flex flex-wrap items-center gap-3 px-3 py-2 text-sm">
                <label className="flex items-center gap-2 flex-1"><input type="checkbox" aria-label={label} checked={!!form.events[ev]} onChange={(e) => set('events', { ...form.events, [ev]: e.target.checked })} /> {label}</label>
                {form.channel === 'whatsapp' && <input aria-label={`Template for ${label}`} className="input py-1 w-56 font-mono text-xs" value={form.templates[ev] || ''} onChange={(e) => set('templates', { ...form.templates, [ev]: e.target.value })} />}
                <span className="text-xs text-slate-400 w-48">{cfg.event_params[ev].map((p, i) => `{{${i + 1}}} ${p}`).join(', ')}</span>
              </div>
            ))}
          </div>
          {form.channel === 'whatsapp' && <p className="text-xs text-slate-400 mt-1">WhatsApp needs an approved template per event in each language (en, hi, ar) in the client's WhatsApp Business account, with the parameters in the order shown.</p>}
        </div>
        <div className="flex justify-end"><button className="btn-primary" disabled={save.isPending}>{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} Save</button></div>
      </form>

      <form className="card p-4 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); test.mutate({ id: testTo }) }} data-testid="messaging-test">
        <div className="flex-1 min-w-[240px]"><label className="label" htmlFor="msg-test">Send a test message to</label>
          <EmployeePick id="msg-test" required value={testTo} onChange={(e) => setTestTo(e.target.value)} withPhone
            placeholder="Employee…" optionLabel={(p) => `${p.name} (${p.phone})`} /></div>
        <button className="btn-secondary" disabled={test.isPending}>{test.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />} Send test</button>
        <button type="button" className="btn-secondary" disabled={test.isPending || !testTo || !cfg.channels_ready?.whatsapp} onClick={() => test.mutate({ id: testTo, channel: 'whatsapp' })}><Send size={15} /> Test WhatsApp</button>
        <button type="button" className="btn-secondary" disabled={test.isPending || !testTo || !cfg.channels_ready?.sms} onClick={() => test.mutate({ id: testTo, channel: 'sms' })} data-testid="msg-test-sms"><Send size={15} /> Test SMS</button>
      </form>

      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[760px]" data-testid="messaging-log">
          <thead className="table-head"><tr>{['When', 'Employee', 'To', 'Event', 'Message', 'Status'].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {log.length === 0 && <tr><td colSpan={6} className="px-3 py-3 text-slate-400">No messages yet.</td></tr>}
            {log.map((m) => (
              <tr key={m.id}>
                <td className="px-3 py-2 whitespace-nowrap text-xs text-slate-500">{new Date(`${m.created_at}Z`).toLocaleString()}</td>
                <td className="px-3 py-2">{m.employee_name || '—'}</td>
                <td className="px-3 py-2 font-mono text-xs" dir="ltr">{m.to}</td>
                <td className="px-3 py-2 text-xs">{cfg.event_labels[m.event] || m.event} · {m.channel} · {m.language}</td>
                <td className="px-3 py-2 text-xs text-slate-700 max-w-sm">{m.body}</td>
                <td className="px-3 py-2"><span className={`px-2 py-0.5 rounded-full text-xs font-medium ${TONE[m.status] || 'bg-slate-100'}`}>{m.status}</span>
                  {m.error && <span className="block text-xs text-red-600">{m.error}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* Roadmap 24: an Indian SMS aggregator with DLT. Only the one-time codes go by SMS this way; each text
 * must be registered on DLT word for word, then its approved template ID typed here. */
function IndiaSms({ form, set, cfg }) {
  const ind = form.india || {}
  const g = ind.generic || {}
  const setInd = (k, v) => set('india', { ...ind, [k]: v })
  const setTpl = (key, v) => setInd('templates', { ...(ind.templates || {}), [key]: v })
  const download = async () => {
    try {
      const r = await api.get('/api/messaging/dlt-templates.xlsx', { responseType: 'blob' })
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a'); a.href = url; a.download = 'dlt-templates.xlsx'; a.click()
      URL.revokeObjectURL(url)
    } catch (e) { toast.error(errorText(e, 'Could not download')) }
  }
  return (
    <div className="space-y-3" data-testid="msg-india">
      <p className="text-xs text-slate-600">In India a business SMS needs its company (PE ID), sender header and each text registered on <b>DLT</b>, or the operator drops it. Only the one-time codes go by SMS this way; other messages go by WhatsApp.</p>
      <div className="grid gap-3 md:grid-cols-4">
        <div><label className="label" htmlFor="msg-imode">Aggregator</label>
          <select id="msg-imode" className="input" value={ind.mode || 'msg91'} onChange={(e) => setInd('mode', e.target.value)}>
            <option value="msg91">MSG91</option><option value="generic">Other (generic HTTP)</option></select></div>
        <div><label className="label" htmlFor="msg-ikey">{(ind.mode || 'msg91') === 'msg91' ? 'MSG91 auth key' : 'API key'} {cfg.has_india_key && <span className="font-normal text-slate-400">(saved)</span>}</label>
          <input id="msg-ikey" type="password" autoComplete="new-password" className="input" value={form.india_key} onChange={(e) => set('india_key', e.target.value)} /></div>
        <div><label className="label" htmlFor="msg-ihead">DLT header</label>
          <input id="msg-ihead" className="input font-mono uppercase" maxLength={11} placeholder="ACMEHR" value={ind.header || ''} onChange={(e) => setInd('header', e.target.value)} /></div>
        <div><label className="label" htmlFor="msg-ipe">DLT PE ID</label>
          <input id="msg-ipe" className="input font-mono" maxLength={40} value={ind.pe_id || ''} onChange={(e) => setInd('pe_id', e.target.value)} /></div>
      </div>
      {(ind.mode || 'msg91') === 'msg91' && <p className="text-xs text-slate-500">MSG91: map your PE ID and header in its panel, create each template there with its DLT template ID, then type <b>MSG91's template ID</b> below. The code goes as VAR1.</p>}
      {ind.mode === 'generic' && (
        <div className="grid gap-3 md:grid-cols-4">
          <div><label className="label" htmlFor="msg-gm">Method</label>
            <select id="msg-gm" className="input" value={g.method || 'POST'} onChange={(e) => setInd('generic', { ...g, method: e.target.value })}><option>POST</option><option>GET</option></select></div>
          <div className="md:col-span-3"><label className="label" htmlFor="msg-gu">Address</label>
            <input id="msg-gu" className="input font-mono text-xs" placeholder="https://api.example.in/send?to={to}&text={text}&dlt={template_id}" value={g.url || ''} onChange={(e) => setInd('generic', { ...g, url: e.target.value })} /></div>
          {(g.method || 'POST') === 'POST' && (<>
            <div><label className="label" htmlFor="msg-gc">Body type</label>
              <select id="msg-gc" className="input" value={g.content_type || 'json'} onChange={(e) => setInd('generic', { ...g, content_type: e.target.value })}><option value="json">JSON</option><option value="form">Form</option></select></div>
            <div className="md:col-span-3"><label className="label" htmlFor="msg-gb">Body</label>
              <textarea id="msg-gb" rows={3} className="input font-mono text-xs" placeholder='{"to": "{to}", "message": "{text}", "template_id": "{template_id}", "sender": "{header}", "pe_id": "{pe_id}", "apikey": "{key}"}' value={g.body || ''} onChange={(e) => setInd('generic', { ...g, body: e.target.value })} /></div>
          </>)}
          <div className="md:col-span-2"><label className="label" htmlFor="msg-gs">Success when the answer contains</label>
            <input id="msg-gs" className="input font-mono text-xs" placeholder="(empty: any 2xx answer)" value={g.success_text || ''} onChange={(e) => setInd('generic', { ...g, success_text: e.target.value })} /></div>
          <p className="md:col-span-2 text-xs text-slate-500 self-end">Placeholders: {'{to}'} (91…), {'{to_plus}'}, {'{text}'}, {'{template_id}'}, {'{header}'}, {'{pe_id}'}, {'{key}'}, {'{unicode}'}</p>
        </div>
      )}
      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="w-full text-xs min-w-[640px]">
          <thead className="bg-slate-50 text-left text-slate-500"><tr><th className="px-2 py-1.5">Message</th><th className="px-2 py-1.5">Language</th><th className="px-2 py-1.5">Text to register on DLT (exactly)</th><th className="px-2 py-1.5 w-56">Template ID</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {(cfg.dlt_rows || []).map((r) => {
              const key = `${r.event}:${r.language}`
              return (
                <tr key={key}>
                  <td className="px-2 py-1.5">{r.label}</td>
                  <td className="px-2 py-1.5">{LANG_NAME[r.language]}{r.unicode ? ' (Unicode)' : ''}</td>
                  <td className="px-2 py-1.5 font-mono select-all" dir={dirOf(r.language)}>{r.text}</td>
                  <td className="px-2 py-1.5"><input aria-label={`Template ID for ${r.label} (${LANG_NAME[r.language]})`} className="input py-1 font-mono text-xs" value={(ind.templates || {})[key] || ''} onChange={(e) => setTpl(key, e.target.value)} /></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" className="btn-secondary" onClick={download}>Download as Excel</button>
        {cfg.report_url && <p className="text-xs text-slate-500 break-all">Delivery reports: set the aggregator's webhook to <span className="font-mono select-all">{cfg.report_url}</span> (it must reach this server).</p>}
      </div>
      <p className="text-xs text-slate-500">A code with no template ID for its language is not sent by SMS (the operator would drop it); it is logged, and still goes by WhatsApp / email.</p>
    </div>
  )
}
