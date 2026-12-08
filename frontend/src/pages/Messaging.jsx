import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { MessageCircle, Loader2, Send, Save } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { errorText } from '../services/errors'
import { checkField, focusFirstError, invalidProps } from '../services/validate'
import { splitErrors, FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import WaSelfService from '../components/WaSelfService'
import EmployeePick from '../components/EmployeePick'
import { ALL_LANGS, dirOf } from '../i18n/langs'

const SMS_VIA = [['provider', 'The provider above (Twilio)'], ['android', 'An Android phone (SMS Gateway for Android)'], ['india', 'An Indian SMS provider with DLT (MSG91 / other)'], ['off', 'No SMS']]
const LANG_NAME = Object.fromEntries(ALL_LANGS.map((l) => [l.code, l.english]))
const PROVIDERS = [['test', 'Test mode (record only, nothing is sent)'], ['meta', 'WhatsApp Cloud API (Meta)'], ['twilio', 'Twilio (SMS or WhatsApp)'], ['off', 'Off']]
const TABS = [['notify', 'Messages to Staff'], ['selfservice', 'Self-service']]
const MSG_FIELDS = ['meta.phone_number_id', 'meta.api_version', 'meta_token', 'twilio.account_sid', 'twilio_token', 'twilio.from_sms', 'twilio.from_whatsapp',
  'android.url', 'android.username', 'android.limit_minute', 'android.limit_day', 'android_password', 'india_key', 'india.header', 'india.pe_id',
  'india.generic.url', 'india.generic.body', 'india.generic.success_text']
const httpUrl = (v) => !v || /^https?:\/\//i.test(v.trim())

// The message under a field, if it has one
function Err({ id, text }) {
  return text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null
}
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
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [testErr, setTestErr] = useState('')
  useEffect(() => { if (cfg && !form) setForm({ ...cfg, meta_token: '', twilio_token: '', android_password: '', india_key: '' }) }, [cfg, form])
  const save = useMutation({
    mutationFn: (b) => api.put('/api/messaging/settings', b).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['messaging'], d); setForm({ ...d, meta_token: '', twilio_token: '', android_password: '', india_key: '' }); toast.success('Messaging settings saved') },
    onError: (e) => { const r = splitErrors(e, MSG_FIELDS, 'Could not save the messaging settings'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  const test = useMutation({
    mutationFn: ({ id, channel }) => api.post('/api/messaging/test', { employee_id: Number(id), ...(channel ? { channel } : {}) }).then((r) => r.data),
    onSuccess: (m) => { qc.invalidateQueries({ queryKey: ['messaging-log'] }); toast.success(`Test message: ${m.status}${m.error ? ` (${m.error})` : ''}`) },
    onError: (e) => toast.error(errorText(e, 'Could not send the test message')),
  })
  if (isLoading || !form) return <LoadingSpinner />
  const set = (k, v) => {
    setForm({ ...form, [k]: v })
    setErrors((er) => Object.fromEntries(Object.entries(er).filter(([f]) => f !== k && !f.startsWith(`${k}.`))))
  }
  const ip = (id, k) => invalidProps(id, errors[k])
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const a = form.android || {}
    const errs = {}
    if (form.sms_via === 'android') {
      if (!httpUrl(a.url)) errs['android.url'] = "The phone's address starts with http:// (e.g. http://192.168.1.50:8080)"
      const lm = checkField(a.limit_minute, { number: true, integer: true, minNum: 1, maxNum: 120 })
      const ld = checkField(a.limit_day, { number: true, integer: true, minNum: 1, maxNum: 5000 })
      if (lm) errs['android.limit_minute'] = lm
      if (ld) errs['android.limit_day'] = ld
    }
    if (form.sms_via === 'india' && form.india?.mode === 'generic' && !httpUrl(form.india?.generic?.url)) errs['india.generic.url'] = 'The address starts with https://'
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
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
      <form onSubmit={submit} noValidate className="card p-5 space-y-4" data-testid="messaging-form">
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
            <div><label className="label" htmlFor="msg-pnid">Phone number ID</label><input id="msg-pnid" className="input font-mono" maxLength={40} value={form.meta.phone_number_id || ''} onChange={(e) => set('meta', { ...form.meta, phone_number_id: e.target.value })} {...ip('msg-pnid', 'meta.phone_number_id')} />
              <Err id="msg-pnid" text={errors['meta.phone_number_id']} /></div>
            <div><label className="label" htmlFor="msg-ver">API version</label><input id="msg-ver" className="input font-mono" maxLength={10} value={form.meta.api_version || ''} onChange={(e) => set('meta', { ...form.meta, api_version: e.target.value })} {...ip('msg-ver', 'meta.api_version')} />
              <Err id="msg-ver" text={errors['meta.api_version']} /></div>
            <div><label className="label" htmlFor="msg-mtoken">Access token {cfg.has_meta_token && <span className="font-normal text-slate-400">(saved; enter a new one to change)</span>}</label>
              <input id="msg-mtoken" type="password" autoComplete="new-password" className="input" maxLength={600} value={form.meta_token} onChange={(e) => set('meta_token', e.target.value)} {...ip('msg-mtoken', 'meta_token')} />
              <Err id="msg-mtoken" text={errors.meta_token} /></div>
          </div>
        )}
        {form.provider === 'twilio' && (
          <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4">
            <div><label className="label" htmlFor="msg-sid">Account SID</label><input id="msg-sid" className="input font-mono" maxLength={40} value={form.twilio.account_sid || ''} onChange={(e) => set('twilio', { ...form.twilio, account_sid: e.target.value })} {...ip('msg-sid', 'twilio.account_sid')} />
              <Err id="msg-sid" text={errors['twilio.account_sid']} /></div>
            <div><label className="label" htmlFor="msg-ttoken">Auth token {cfg.has_twilio_token && <span className="font-normal text-slate-400">(saved)</span>}</label><input id="msg-ttoken" type="password" autoComplete="new-password" className="input" maxLength={100} value={form.twilio_token} onChange={(e) => set('twilio_token', e.target.value)} {...ip('msg-ttoken', 'twilio_token')} />
              <Err id="msg-ttoken" text={errors.twilio_token} /></div>
            <div><label className="label" htmlFor="msg-fsms">SMS from</label><input id="msg-fsms" className="input font-mono" maxLength={20} inputMode="tel" placeholder="+1..." value={form.twilio.from_sms || ''} onChange={(e) => set('twilio', { ...form.twilio, from_sms: e.target.value })} {...ip('msg-fsms', 'twilio.from_sms')} />
              <Err id="msg-fsms" text={errors['twilio.from_sms']} /></div>
            <div><label className="label" htmlFor="msg-fwa">WhatsApp from</label><input id="msg-fwa" className="input font-mono" maxLength={30} placeholder="+1..." value={form.twilio.from_whatsapp || ''} onChange={(e) => set('twilio', { ...form.twilio, from_whatsapp: e.target.value })} {...ip('msg-fwa', 'twilio.from_whatsapp')} />
              <Err id="msg-fwa" text={errors['twilio.from_whatsapp']} /></div>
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
              <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
                <div className="min-w-0"><label className="label" htmlFor="msg-aurl">Phone address</label><input id="msg-aurl" className="input font-mono" type="url" inputMode="url" maxLength={200} placeholder="http://192.168.1.50:8080" value={form.android?.url || ''} onChange={(e) => set('android', { ...form.android, url: e.target.value })} {...ip('msg-aurl', 'android.url')} />
                  <Err id="msg-aurl" text={errors['android.url']} /></div>
                <div><label className="label" htmlFor="msg-auser">Username</label><input id="msg-auser" className="input font-mono" maxLength={80} value={form.android?.username || ''} onChange={(e) => set('android', { ...form.android, username: e.target.value })} {...ip('msg-auser', 'android.username')} />
                  <Err id="msg-auser" text={errors['android.username']} /></div>
                <div><label className="label" htmlFor="msg-apass">Password {cfg.has_android_password && <span className="font-normal text-slate-400">(saved)</span>}</label><input id="msg-apass" type="password" autoComplete="new-password" className="input" maxLength={200} value={form.android_password} onChange={(e) => set('android_password', e.target.value)} {...ip('msg-apass', 'android_password')} />
                  <Err id="msg-apass" text={errors.android_password} /></div>
                <div><label className="label" htmlFor="msg-amin">Limit a minute</label><input id="msg-amin" type="number" inputMode="numeric" min="1" max="120" step="1" className="input" value={form.android?.limit_minute ?? 20} onChange={(e) => set('android', { ...form.android, limit_minute: e.target.value })} {...ip('msg-amin', 'android.limit_minute')} />
                  <Err id="msg-amin" text={errors['android.limit_minute']} /></div>
                <div><label className="label" htmlFor="msg-aday">Limit a day</label><input id="msg-aday" type="number" inputMode="numeric" min="1" max="5000" step="1" className="input" value={form.android?.limit_day ?? 300} onChange={(e) => set('android', { ...form.android, limit_day: e.target.value })} {...ip('msg-aday', 'android.limit_day')} />
                  <Err id="msg-aday" text={errors['android.limit_day']} /></div>
              </div>
              <p className="text-xs text-slate-500">The limits protect the SIM: operators may block a personal SIM that sends in bulk. A large launch in India needs DLT and an SMS provider.</p>
            </>
          )}
          {form.sms_via === 'india' && <IndiaSms form={form} set={set} cfg={cfg} errors={errors} />}
        </fieldset>
        <div>
          <p className="label">Events</p>
          <div className="card divide-y divide-slate-100">
            {Object.entries(cfg.event_labels).map(([ev, label]) => (
              <div key={ev} className="flex flex-wrap items-center gap-3 px-3 py-2 text-sm">
                <label className="flex items-center gap-2 flex-1 min-w-[12rem]"><input type="checkbox" aria-label={label} checked={!!form.events[ev]} onChange={(e) => set('events', { ...form.events, [ev]: e.target.checked })} /> {label}</label>
                {form.channel === 'whatsapp' && <input aria-label={`Template for ${label}`} className="input py-1 w-full sm:w-56 font-mono text-xs" value={form.templates[ev] || ''} onChange={(e) => set('templates', { ...form.templates, [ev]: e.target.value })} />}
                <span className="text-xs text-slate-400 w-full sm:w-48 [overflow-wrap:anywhere]">{cfg.event_params[ev].map((p, i) => `{{${i + 1}}} ${p}`).join(', ')}</span>
              </div>
            ))}
          </div>
          {form.channel === 'whatsapp' && <p className="text-xs text-slate-400 mt-1">WhatsApp needs an approved template per event in each language (en, hi, ar) in the client's WhatsApp Business account, with the parameters in the order shown.</p>}
        </div>
        <FormError text={error} testid="messaging-error" />
        <div className="flex justify-end"><button className="btn-primary" disabled={save.isPending}>{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save'}</button></div>
      </form>

      <form className="card p-4 flex flex-wrap items-end gap-3" noValidate data-testid="messaging-test"
        onSubmit={(e) => { e.preventDefault(); if (!testTo) { setTestErr('Pick an employee'); focusFirstError(); return } test.mutate({ id: testTo }) }}>
        <div className="flex-1 min-w-0 sm:min-w-[240px]"><label className="label label-req" htmlFor="msg-test">Send a test message to</label>
          <EmployeePick id="msg-test" required value={testTo} onChange={(e) => { setTestTo(e.target.value); setTestErr('') }} withPhone
            placeholder="Employee…" optionLabel={(p) => `${p.name} (${p.phone})`} {...invalidProps('msg-test', testErr)} />
          <Err id="msg-test" text={testErr} /></div>
        <button className="btn-secondary" disabled={test.isPending}>{test.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />} Send Test</button>
        <button type="button" className="btn-secondary" disabled={test.isPending || !testTo || !cfg.channels_ready?.whatsapp} onClick={() => test.mutate({ id: testTo, channel: 'whatsapp' })}><Send size={15} /> Test WhatsApp</button>
        <button type="button" className="btn-secondary" disabled={test.isPending || !testTo || !cfg.channels_ready?.sms} onClick={() => test.mutate({ id: testTo, channel: 'sms' })} data-testid="msg-test-sms"><Send size={15} /> Test SMS</button>
      </form>

      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[760px]" data-testid="messaging-log">
          <thead className="table-head"><tr>{['When', 'Employee', 'To', 'Event', 'Message', 'Status'].map((h) => <th key={h} className={`px-3 py-2 text-left font-medium ${h === 'Message' ? 'w-[40%]' : ''}`}>{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {log.length === 0 && <tr><td colSpan={6}><EmptyState compact icon={MessageCircle} title="No Messages Yet" text="Messages sent to staff, and test messages, show here." /></td></tr>}
            {log.map((m) => (
              <tr key={m.id} className="align-top">
                <td className="px-3 py-2 whitespace-nowrap text-xs text-slate-500">{new Date(`${m.created_at}Z`).toLocaleString()}</td>
                <td className="px-3 py-2 max-w-[10rem] truncate" title={m.employee_name || ''}>{m.employee_name || '—'}</td>
                <td className="px-3 py-2 font-mono text-xs max-w-[10rem] truncate" dir="ltr" title={m.to}>{m.to}</td>
                <td className="px-3 py-2 text-xs [overflow-wrap:anywhere]">{cfg.event_labels[m.event] || m.event} · {m.channel} · {m.language}</td>
                <td className="px-3 py-2 text-xs text-slate-700 min-w-[14rem] whitespace-pre-wrap [overflow-wrap:anywhere]">{m.body}</td>
                <td className="px-3 py-2"><span className={`px-2 py-0.5 rounded-full text-xs font-medium ${TONE[m.status] || 'bg-slate-100'}`}>{m.status}</span>
                  {m.error && <span className="block text-xs text-red-600 [overflow-wrap:anywhere]">{m.error}</span>}</td>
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
function IndiaSms({ form, set, cfg, errors }) {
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
    } catch (e) { toast.error(errorText(e, 'Could not download the DLT templates')) }
  }
  return (
    <div className="space-y-3" data-testid="msg-india">
      <p className="text-xs text-slate-600">In India a business SMS needs its company (PE ID), sender header and each text registered on <b>DLT</b>, or the operator drops it. Only the one-time codes go by SMS this way; other messages go by WhatsApp.</p>
      <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4">
        <div><label className="label" htmlFor="msg-imode">Aggregator</label>
          <select id="msg-imode" className="input" value={ind.mode || 'msg91'} onChange={(e) => setInd('mode', e.target.value)}>
            <option value="msg91">MSG91</option><option value="generic">Other (generic HTTP)</option></select></div>
        <div><label className="label" htmlFor="msg-ikey">{(ind.mode || 'msg91') === 'msg91' ? 'MSG91 auth key' : 'API key'} {cfg.has_india_key && <span className="font-normal text-slate-400">(saved)</span>}</label>
          <input id="msg-ikey" type="password" autoComplete="new-password" className="input" maxLength={300} value={form.india_key} onChange={(e) => set('india_key', e.target.value)} {...invalidProps('msg-ikey', errors.india_key)} />
          <Err id="msg-ikey" text={errors.india_key} /></div>
        <div><label className="label" htmlFor="msg-ihead">DLT header</label>
          <input id="msg-ihead" className="input font-mono uppercase" maxLength={11} placeholder="ACMEHR" value={ind.header || ''} onChange={(e) => setInd('header', e.target.value)} {...invalidProps('msg-ihead', errors['india.header'])} />
          <Err id="msg-ihead" text={errors['india.header']} /></div>
        <div><label className="label" htmlFor="msg-ipe">DLT PE ID</label>
          <input id="msg-ipe" className="input font-mono" maxLength={40} value={ind.pe_id || ''} onChange={(e) => setInd('pe_id', e.target.value)} {...invalidProps('msg-ipe', errors['india.pe_id'])} />
          <Err id="msg-ipe" text={errors['india.pe_id']} /></div>
      </div>
      {(ind.mode || 'msg91') === 'msg91' && <p className="text-xs text-slate-500">MSG91: map your PE ID and header in its panel, create each template there with its DLT template ID, then type <b>MSG91's template ID</b> below. The code goes as VAR1.</p>}
      {ind.mode === 'generic' && (
        <div className="grid gap-3 grid-cols-1 md:grid-cols-4">
          <div><label className="label" htmlFor="msg-gm">Method</label>
            <select id="msg-gm" className="input" value={g.method || 'POST'} onChange={(e) => setInd('generic', { ...g, method: e.target.value })}><option>POST</option><option>GET</option></select></div>
          <div className="md:col-span-3"><label className="label" htmlFor="msg-gu">Address</label>
            <input id="msg-gu" className="input font-mono text-xs" type="url" inputMode="url" maxLength={500} placeholder="https://api.example.in/send?to={to}&text={text}&dlt={template_id}" value={g.url || ''} onChange={(e) => setInd('generic', { ...g, url: e.target.value })} {...invalidProps('msg-gu', errors['india.generic.url'])} />
            <Err id="msg-gu" text={errors['india.generic.url']} /></div>
          {(g.method || 'POST') === 'POST' && (<>
            <div><label className="label" htmlFor="msg-gc">Body type</label>
              <select id="msg-gc" className="input" value={g.content_type || 'json'} onChange={(e) => setInd('generic', { ...g, content_type: e.target.value })}><option value="json">JSON</option><option value="form">Form</option></select></div>
            <div className="md:col-span-3"><label className="label" htmlFor="msg-gb">Body</label>
              <textarea id="msg-gb" rows={3} maxLength={2000} {...invalidProps('msg-gb', errors['india.generic.body'])} className="input font-mono text-xs" placeholder='{"to": "{to}", "message": "{text}", "template_id": "{template_id}", "sender": "{header}", "pe_id": "{pe_id}", "apikey": "{key}"}' value={g.body || ''} onChange={(e) => setInd('generic', { ...g, body: e.target.value })} /></div>
          </>)}
          <div className="md:col-span-2"><label className="label" htmlFor="msg-gs">Success when the answer contains</label>
            <input id="msg-gs" className="input font-mono text-xs" maxLength={100} placeholder="(empty: any 2xx answer)" value={g.success_text || ''} onChange={(e) => setInd('generic', { ...g, success_text: e.target.value })} /></div>
          <p className="md:col-span-2 text-xs text-slate-500 self-end [overflow-wrap:anywhere]">Placeholders: {'{to}'} (91…), {'{to_plus}'}, {'{text}'}, {'{template_id}'}, {'{header}'}, {'{pe_id}'}, {'{key}'}, {'{unicode}'}</p>
        </div>
      )}
      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="min-w-full w-full text-xs min-w-[640px]">
          <thead className="bg-slate-50 text-left text-slate-500"><tr><th className="px-2 py-1.5">Message</th><th className="px-2 py-1.5">Language</th><th className="px-2 py-1.5">Text to register on DLT (exactly)</th><th className="px-2 py-1.5 w-56">Template ID</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {(cfg.dlt_rows || []).map((r) => {
              const key = `${r.event}:${r.language}`
              return (
                <tr key={key}>
                  <td className="px-2 py-1.5">{r.label}</td>
                  <td className="px-2 py-1.5">{LANG_NAME[r.language]}{r.unicode ? ' (Unicode)' : ''}</td>
                  <td className="px-2 py-1.5 font-mono select-all [overflow-wrap:anywhere]" dir={dirOf(r.language)}>{r.text}</td>
                  <td className="px-2 py-1.5"><input aria-label={`Template ID for ${r.label} (${LANG_NAME[r.language]})`} className="input py-1 font-mono text-xs" value={(ind.templates || {})[key] || ''} onChange={(e) => setTpl(key, e.target.value)} /></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" className="btn-secondary" onClick={download}>Download as Excel</button>
        {cfg.report_url && <p className="text-xs text-slate-500 min-w-0 [overflow-wrap:anywhere]">Delivery reports: set the aggregator's webhook to <span className="font-mono select-all">{cfg.report_url}</span> (it must reach this server).</p>}
      </div>
      <p className="text-xs text-slate-500">A code with no template ID for its language is not sent by SMS (the operator would drop it); it is logged, and still goes by WhatsApp / email.</p>
    </div>
  )
}
