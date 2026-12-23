import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Download, Loader2, MessageCircle, Save, Send } from 'lucide-react'
import sys from '../../services/systemApi'
import { checkField, focusFirstError, invalidProps } from '../../services/validate'
import { FormError, blobError } from '../../components/expenseCommon'
import { FieldError } from '../../components/journeyCommon'
import { Chip } from '../../components/SystemHealth'
import { msg, split } from '../../components/system/sysCommon'
import { ALL_LANGS, dirOf } from '../../i18n/langs'
import { PROVIDERS, PROVIDER_SHORT, SMS_VIA, readyText } from '../../services/messagingWords'
import { SecretInput, SettingsCard, TestResult, ownPassword, settingsKey, useSetting } from './SettingsParts'
import WaLinkSection from './WaLinkSection'

/* 57 (moved from HR's Messaging): the WhatsApp / SMS provider, its keys, the WhatsApp template names, the SMS way
 * (roadmap 23 Android phone, 24 Indian DLT) for the whole install. HR keeps its channel, events, a test to staff and the log. */
const PATH = '/api/system/settings/messaging'
const LANG_NAME = Object.fromEntries(ALL_LANGS.map((l) => [l.code, l.english]))
const MSG_FIELDS = ['meta.phone_number_id', 'meta.api_version', 'meta_token', 'twilio.account_sid', 'twilio_token', 'twilio.from_sms', 'twilio.from_whatsapp',
  'android.url', 'android.username', 'android.limit_minute', 'android.limit_day', 'android_password', 'india_key', 'india.header', 'india.pe_id',
  'india.generic.url', 'india.generic.body', 'india.generic.success_text', 'templates']
const SECRETS = { 'Meta access token': 'meta_token', 'Twilio auth token': 'twilio_token', 'SMS gateway password': 'android_password', 'SMS provider key': 'india_key' }
const NO_SECRETS = { meta_token: '', twilio_token: '', android_password: '', india_key: '' }
const httpUrl = (v) => !v || /^https?:\/\//i.test(v.trim())

/* Roadmap 24: an Indian SMS aggregator with DLT. Only the one-time codes go by SMS this way; each text
 * must be registered on DLT word for word, then its approved template ID typed here. */
function IndiaSms({ form, set, cfg, errors }) {
  const ind = form.india || {}
  const g = ind.generic || {}
  const setInd = (k, v) => set('india', { ...ind, [k]: v })
  const setTpl = (key, v) => setInd('templates', { ...(ind.templates || {}), [key]: v })
  const download = async () => {
    try {
      const r = await sys.get(`${PATH}/dlt-templates.xlsx`, { responseType: 'blob' })
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a'); a.href = url; a.download = 'dlt-templates.xlsx'; a.click()
      URL.revokeObjectURL(url)
    } catch (e) { await blobError(e); toast.error(msg(e, 'Could not download the DLT templates')) }
  }
  return (
    <div className="space-y-3" data-testid="msg-india">
      <p className="text-xs text-slate-600">In India a business SMS needs its company (PE ID), sender header and each text registered on <b>DLT</b>, or the operator drops it. Only the one-time codes go by SMS this way; other messages go by WhatsApp.</p>
      <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4">
        <div><label className="label" htmlFor="msg-imode">Aggregator</label>
          <select id="msg-imode" className="input" value={ind.mode || 'msg91'} onChange={(e) => setInd('mode', e.target.value)}>
            <option value="msg91">MSG91</option><option value="generic">Other (generic HTTP)</option></select></div>
        <SecretInput id="msg-ikey" label={(ind.mode || 'msg91') === 'msg91' ? 'MSG91 Auth Key' : 'API Key'} saved={cfg.has_india_key} value={form.india_key}
          onChange={(v) => set('india_key', v)} err={errors.india_key} testid="msg-ikey" />
        <div><label className="label" htmlFor="msg-ihead">DLT Header</label>
          <input id="msg-ihead" className="input font-mono uppercase" maxLength={11} placeholder="ACMEHR" value={ind.header || ''} onChange={(e) => setInd('header', e.target.value)} {...invalidProps('msg-ihead', errors['india.header'])} />
          <FieldError id="msg-ihead-error" text={errors['india.header']} /></div>
        <div><label className="label" htmlFor="msg-ipe">DLT PE ID</label>
          <input id="msg-ipe" className="input font-mono" maxLength={40} value={ind.pe_id || ''} onChange={(e) => setInd('pe_id', e.target.value)} {...invalidProps('msg-ipe', errors['india.pe_id'])} />
          <FieldError id="msg-ipe-error" text={errors['india.pe_id']} /></div>
      </div>
      {(ind.mode || 'msg91') === 'msg91' && <p className="text-xs text-slate-500">MSG91: map your PE ID and header in its panel, create each template there with its DLT template ID, then type <b>MSG91's template ID</b> below. The code goes as VAR1.</p>}
      {ind.mode === 'generic' && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <div><label className="label" htmlFor="msg-gm">Method</label>
            <select id="msg-gm" className="input" value={g.method || 'POST'} onChange={(e) => setInd('generic', { ...g, method: e.target.value })}><option>POST</option><option>GET</option></select></div>
          <div className="md:col-span-3"><label className="label" htmlFor="msg-gu">Address</label>
            <input id="msg-gu" className="input font-mono text-xs" dir="ltr" type="url" inputMode="url" maxLength={500} placeholder="https://api.example.in/send?to={to}&text={text}&dlt={template_id}" value={g.url || ''} onChange={(e) => setInd('generic', { ...g, url: e.target.value })} {...invalidProps('msg-gu', errors['india.generic.url'])} />
            <FieldError id="msg-gu-error" text={errors['india.generic.url']} /></div>
          {(g.method || 'POST') === 'POST' && (<>
            <div><label className="label" htmlFor="msg-gc">Body Type</label>
              <select id="msg-gc" className="input" value={g.content_type || 'json'} onChange={(e) => setInd('generic', { ...g, content_type: e.target.value })}><option value="json">JSON</option><option value="form">Form</option></select></div>
            <div className="md:col-span-3"><label className="label" htmlFor="msg-gb">Body</label>
              <textarea id="msg-gb" rows={3} maxLength={2000} dir="ltr" {...invalidProps('msg-gb', errors['india.generic.body'])} className="input font-mono text-xs" placeholder='{"to": "{to}", "message": "{text}", "template_id": "{template_id}", "sender": "{header}", "pe_id": "{pe_id}", "apikey": "{key}"}' value={g.body || ''} onChange={(e) => setInd('generic', { ...g, body: e.target.value })} />
              <FieldError id="msg-gb-error" text={errors['india.generic.body']} /></div>
          </>)}
          <div className="md:col-span-2"><label className="label" htmlFor="msg-gs">Success When the Answer Contains</label>
            <input id="msg-gs" className="input font-mono text-xs" maxLength={100} placeholder="(empty: any 2xx answer)" value={g.success_text || ''} onChange={(e) => setInd('generic', { ...g, success_text: e.target.value })} /></div>
          <p className="self-end text-xs text-slate-500 [overflow-wrap:anywhere] md:col-span-2">Placeholders: {'{to}'} (91…), {'{to_plus}'}, {'{text}'}, {'{template_id}'}, {'{header}'}, {'{pe_id}'}, {'{key}'}, {'{unicode}'}</p>
        </div>
      )}
      <div className="overflow-x-auto rounded-lg border border-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Message Templates">
        <table className="w-full min-w-[640px] text-xs">
          <thead className="bg-slate-50 text-start text-slate-500"><tr><th className="px-2 py-1.5 text-start">Message</th><th className="px-2 py-1.5 text-start">Language</th><th className="px-2 py-1.5 text-start">Text to Register on DLT (Exactly)</th><th className="w-56 px-2 py-1.5 text-start">Template ID</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {(cfg.dlt_rows || []).map((r) => {
              const key = `${r.event}:${r.language}`
              return (
                <tr key={key}>
                  <td className="px-2 py-1.5">{r.label}</td>
                  <td className="px-2 py-1.5">{LANG_NAME[r.language]}{r.unicode ? ' (Unicode)' : ''}</td>
                  <td className="select-all px-2 py-1.5 font-mono [overflow-wrap:anywhere]" dir={dirOf(r.language)} lang={r.language}>{r.text}</td>
                  <td className="px-2 py-1.5"><input aria-label={`Template ID for ${r.label} (${LANG_NAME[r.language]})`} className="input py-1 font-mono text-xs" value={(ind.templates || {})[key] || ''} onChange={(e) => setTpl(key, e.target.value)} /></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={download} data-testid="msg-dlt-download"><Download size={15} aria-hidden="true" /> Download as Excel</button>
        {cfg.report_url && <p className="min-w-0 text-xs text-slate-500 [overflow-wrap:anywhere]">Delivery reports: set the aggregator's webhook to <span className="select-all font-mono" dir="ltr">{cfg.report_url}</span> (it must reach this server).</p>}
      </div>
      <p className="text-xs text-slate-500">A code with no template ID for its language is not sent by SMS (the operator would drop it); it is logged, and still goes by WhatsApp / email.</p>
    </div>
  )
}

function ProviderForm({ cfg, onSaved }) {
  const ref = useRef(null)
  const [form, setForm] = useState(() => ({ ...cfg, ...NO_SECRETS }))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const save = useMutation({
    mutationFn: (b) => sys.put(PATH, b).then((r) => r.data),
    onSuccess: (d) => { onSaved(d); setForm({ ...d, ...NO_SECRETS }); setErrors({}); toast.success('WhatsApp and SMS saved') },
    onError: (e) => {
      const own = ownPassword(e, SECRETS)
      const x = split(e, MSG_FIELDS, 'Could not save WhatsApp and SMS')
      setErrors(own || x.fields); setError(own ? '' : x.text); toast.error(msg(e, 'Could not save WhatsApp and SMS')); focusFirstError(ref.current)
    },
  })
  const set = (k, v) => {
    setForm((f) => ({ ...f, [k]: v }))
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
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(ref.current); return }
    const body = { provider: form.provider, templates: form.templates, meta: form.meta, twilio: form.twilio, sms_via: form.sms_via || 'provider',
      android: { url: (a.url || '').trim(), username: (a.username || '').trim(), limit_minute: Number(a.limit_minute) || 20, limit_day: Number(a.limit_day) || 300 } }
    for (const k of Object.keys(NO_SECRETS)) if (form[k]) body[k] = form[k]
    const ind = form.india || {}
    body.india = { mode: ind.mode || 'msg91', pe_id: (ind.pe_id || '').trim(), header: (ind.header || '').trim().toUpperCase(),
      templates: ind.templates || {}, generic: ind.generic || {} }
    save.mutate(body)
  }
  return (
    <form ref={ref} onSubmit={submit} noValidate className="space-y-4" data-testid="messaging-form">
      <div className="grid gap-3 md:grid-cols-2">
        <div><label className="label" htmlFor="msg-provider">Provider</label>
          <select id="msg-provider" className="input" value={form.provider} onChange={(e) => set('provider', e.target.value)}>
            {PROVIDERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
        <p className="self-end text-xs text-slate-500" data-testid="msg-ready">Now: WhatsApp {readyText(cfg.channels_ready, 'whatsapp')} · SMS {readyText(cfg.channels_ready, 'sms')}{cfg.provider === 'test' ? ' (Test mode: nothing leaves the server)' : ''}</p>
      </div>
      {form.provider === 'test' && <p className="rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-800">Test mode: each company's messages are written to its message log and nothing leaves the server. Switch to a provider once the client's WhatsApp Business / Twilio account is ready.</p>}
      {form.provider === 'meta' && (
        <div className="grid gap-3 md:grid-cols-3">
          <div><label className="label" htmlFor="msg-pnid">Phone Number ID</label><input id="msg-pnid" className="input font-mono" maxLength={40} value={form.meta?.phone_number_id || ''} onChange={(e) => set('meta', { ...form.meta, phone_number_id: e.target.value })} {...ip('msg-pnid', 'meta.phone_number_id')} />
            <FieldError id="msg-pnid-error" text={errors['meta.phone_number_id']} /></div>
          <div><label className="label" htmlFor="msg-ver">API Version</label><input id="msg-ver" className="input font-mono" maxLength={10} value={form.meta?.api_version || ''} onChange={(e) => set('meta', { ...form.meta, api_version: e.target.value })} {...ip('msg-ver', 'meta.api_version')} />
            <FieldError id="msg-ver-error" text={errors['meta.api_version']} /></div>
          <SecretInput id="msg-mtoken" label="Access Token" saved={cfg.has_meta_token} value={form.meta_token} onChange={(v) => set('meta_token', v)} err={errors.meta_token} maxLength={600} testid="msg-mtoken" />
        </div>
      )}
      {form.provider === 'twilio' && (
        <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-4">
          <div><label className="label" htmlFor="msg-sid">Account SID</label><input id="msg-sid" className="input font-mono" maxLength={40} value={form.twilio?.account_sid || ''} onChange={(e) => set('twilio', { ...form.twilio, account_sid: e.target.value })} {...ip('msg-sid', 'twilio.account_sid')} />
            <FieldError id="msg-sid-error" text={errors['twilio.account_sid']} /></div>
          <SecretInput id="msg-ttoken" label="Auth Token" saved={cfg.has_twilio_token} value={form.twilio_token} onChange={(v) => set('twilio_token', v)} err={errors.twilio_token} maxLength={100} testid="msg-ttoken" />
          <div><label className="label" htmlFor="msg-fsms">SMS From</label><input id="msg-fsms" className="input font-mono" dir="ltr" maxLength={20} inputMode="tel" placeholder="+1..." value={form.twilio?.from_sms || ''} onChange={(e) => set('twilio', { ...form.twilio, from_sms: e.target.value })} {...ip('msg-fsms', 'twilio.from_sms')} />
            <FieldError id="msg-fsms-error" text={errors['twilio.from_sms']} /></div>
          <div><label className="label" htmlFor="msg-fwa">WhatsApp From</label><input id="msg-fwa" className="input font-mono" dir="ltr" maxLength={30} placeholder="+1..." value={form.twilio?.from_whatsapp || ''} onChange={(e) => set('twilio', { ...form.twilio, from_whatsapp: e.target.value })} {...ip('msg-fwa', 'twilio.from_whatsapp')} />
            <FieldError id="msg-fwa-error" text={errors['twilio.from_whatsapp']} /></div>
        </div>
      )}
      {/* Roadmap 23: SMS can come from an Android phone with its own SIM */}
      <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3" data-testid="msg-sms">
        <legend className="px-1 text-sm font-semibold text-slate-800">SMS</legend>
        <div className="grid gap-3 md:grid-cols-2">
          <div><label className="label" htmlFor="msg-smsvia">Send SMS Through</label>
            <select id="msg-smsvia" className="input" value={form.sms_via || 'provider'} onChange={(e) => set('sms_via', e.target.value)}>
              {SMS_VIA.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
        </div>
        {form.sms_via === 'android' && (
          <>
            <p className="text-xs text-slate-600">Install the open source app <b>SMS Gateway for Android</b> on a phone with a SIM, turn on its <b>Local server</b>, and copy the address, username and password it shows. The phone must stay on, on the same network as this server, with battery optimisation off for the app.</p>
            <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
              <div className="min-w-0"><label className="label" htmlFor="msg-aurl">Phone Address</label><input id="msg-aurl" className="input font-mono" dir="ltr" type="url" inputMode="url" maxLength={200} placeholder="http://192.168.1.50:8080" value={form.android?.url || ''} onChange={(e) => set('android', { ...form.android, url: e.target.value })} {...ip('msg-aurl', 'android.url')} />
                <FieldError id="msg-aurl-error" text={errors['android.url']} /></div>
              <div><label className="label" htmlFor="msg-auser">Username</label><input id="msg-auser" className="input font-mono" maxLength={80} value={form.android?.username || ''} onChange={(e) => set('android', { ...form.android, username: e.target.value })} {...ip('msg-auser', 'android.username')} />
                <FieldError id="msg-auser-error" text={errors['android.username']} /></div>
              <SecretInput id="msg-apass" label="Password" saved={cfg.has_android_password} value={form.android_password} onChange={(v) => set('android_password', v)} err={errors.android_password} maxLength={200} testid="msg-apass" />
              <div><label className="label" htmlFor="msg-amin">Limit a Minute</label><input id="msg-amin" type="number" inputMode="numeric" min="1" max="120" step="1" className="input" value={form.android?.limit_minute ?? 20} onChange={(e) => set('android', { ...form.android, limit_minute: e.target.value })} {...ip('msg-amin', 'android.limit_minute')} />
                <FieldError id="msg-amin-error" text={errors['android.limit_minute']} /></div>
              <div><label className="label" htmlFor="msg-aday">Limit a Day</label><input id="msg-aday" type="number" inputMode="numeric" min="1" max="5000" step="1" className="input" value={form.android?.limit_day ?? 300} onChange={(e) => set('android', { ...form.android, limit_day: e.target.value })} {...ip('msg-aday', 'android.limit_day')} />
                <FieldError id="msg-aday-error" text={errors['android.limit_day']} /></div>
            </div>
            <p className="text-xs text-slate-500">The limits protect the SIM: operators may block a personal SIM that sends in bulk. A large launch in India needs DLT and an SMS provider.</p>
          </>
        )}
        {form.sms_via === 'india' && <IndiaSms form={form} set={set} cfg={cfg} errors={errors} />}
      </fieldset>
      {form.provider !== 'off' && (
        <details className="rounded-lg border border-slate-200 p-3" data-testid="msg-templates">
          <summary className="min-h-11 cursor-pointer text-sm font-semibold text-slate-800 sm:min-h-0">WhatsApp Template Names</summary>
          <p className="mt-2 text-xs text-slate-500">WhatsApp needs an approved template per event in each language (en, hi, ar) in the client's WhatsApp Business account, with the parameters in the order shown. HR chooses which events are sent.</p>
          <ul className="mt-2 divide-y divide-slate-100">
            {Object.entries(cfg.event_labels || {}).map(([ev, label]) => (
              <li key={ev} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
                <label htmlFor={`msg-tpl-${ev}`} className="min-w-[10rem] flex-1 text-slate-700">{label}</label>
                <input id={`msg-tpl-${ev}`} className="input w-full py-1 font-mono text-xs sm:w-56" dir="ltr" maxLength={100} value={form.templates?.[ev] || ''}
                  onChange={(e) => set('templates', { ...form.templates, [ev]: e.target.value })} aria-describedby={`msg-tpl-${ev}-p`} />
                <span id={`msg-tpl-${ev}-p`} className="w-full text-xs text-slate-500 [overflow-wrap:anywhere] sm:w-48">{(cfg.event_params?.[ev] || []).map((p, i) => `{{${i + 1}}} ${p}`).join(', ')}</span>
              </li>
            ))}
          </ul>
          <FieldError id="msg-templates-error" text={errors.templates} />
        </details>
      )}
      <FormError text={error} testid="messaging-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="msg-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

// A test message to a number the root types (no employee data)
function PhoneTest({ cfg }) {
  const [phone, setPhone] = useState('')
  const [err, setErr] = useState('')
  const [result, setResult] = useState(null)
  const send = useMutation({
    mutationFn: (channel) => sys.post(`${PATH}/test`, { phone: phone.trim(), ...(channel ? { channel } : {}) }).then((r) => r.data),
    onSuccess: (r) => setResult({ ok: r.ok, text: r.ok ? `Sent: ${r.status} by ${r.channel === 'sms' ? 'SMS' : 'WhatsApp'}${r.provider ? ` (${r.provider})` : ''}` : `Not sent: ${r.error || r.status}` }),
    onError: (e) => {
      const x = split(e, ['phone'], 'Could not send the test message')
      if (x.fields.phone) { setErr(x.fields.phone); setResult(null); focusFirstError(document.getElementById('set-msg-test')) } else setResult({ ok: false, text: x.text })
    },
  })
  const go = (channel) => {
    const p = phone.trim().replace(/\s/g, '')
    if (!/^\+\d{7,15}$/.test(p)) { setErr('Type the number with its country code, like +919876543210'); setResult(null); focusFirstError(document.getElementById('set-msg-test')); return }
    setErr(''); send.mutate(channel)
  }
  return (
    <form id="set-msg-test" className="space-y-2 border-t border-slate-100 pt-3" noValidate data-testid="set-msg-test" onSubmit={(e) => { e.preventDefault(); go(null) }}>
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-0 flex-1 basis-56">
          <label className="label label-req" htmlFor="set-msg-phone">Send a Test Message To</label>
          <input id="set-msg-phone" className="input min-h-11 font-mono sm:min-h-0" dir="ltr" type="tel" inputMode="tel" autoComplete="off" maxLength={20} placeholder="+919876543210"
            value={phone} onChange={(e) => { setPhone(e.target.value); setErr('') }} data-testid="set-msg-phone" {...invalidProps('set-msg-phone', err)} />
        </div>
        <button type="submit" className="btn-secondary min-h-11 sm:min-h-0" disabled={send.isPending} data-testid="set-msg-send">
          {send.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Send Test</button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={send.isPending || !cfg.channels_ready?.whatsapp} onClick={() => go('whatsapp')}><Send size={15} aria-hidden="true" /> Test WhatsApp</button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={send.isPending || !cfg.channels_ready?.sms} onClick={() => go('sms')} data-testid="set-msg-send-sms"><Send size={15} aria-hidden="true" /> Test SMS</button>
      </div>
      <FieldError id="set-msg-phone-error" text={err} />
      <p className="text-xs text-slate-500">Goes only to this number; no employee data is sent. Save first: the test uses the saved settings.</p>
      <TestResult r={result} testid="set-msg-result" />
    </form>
  )
}

export default function MessagingCard() {
  const qc = useQueryClient()
  const q = useSetting('messaging')
  const d = q.data
  return (
    <SettingsCard id="messaging" icon={MessageCircle} title="WhatsApp & SMS" q={q} fallback="Could not load WhatsApp and SMS"
      text="The provider and its keys for every company. Each company's HR chooses WhatsApp or SMS, the events, and sees its own message log."
      status={d && <Chip status={d.provider === 'off' ? 'off' : d.provider === 'test' ? 'unknown' : 'ok'} label={PROVIDER_SHORT[d.provider] || d.provider} />}>
      {(cfg) => (
        <div className="space-y-4">
          <ProviderForm cfg={cfg} onSaved={(v) => qc.setQueryData(settingsKey('messaging'), v)} />
          <PhoneTest cfg={cfg} />
          <WaLinkSection />
        </div>
      )}
    </SettingsCard>
  )
}
