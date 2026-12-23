import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { MessageCircle, Loader2, Send, Save, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { errorText } from '../services/errors'
import { focusFirstError, invalidProps } from '../services/validate'
import { splitErrors, FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import WaSelfService from '../components/WaSelfService'
import EmployeePick from '../components/EmployeePick'
import Tabs from '../components/Tabs'
import { useI18n } from '../i18n'
import { PROVIDER_SHORT, readyText } from '../services/messagingWords'

const TABS = [['notify', 'Messages to Staff'], ['selfservice', 'Self-service']]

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
      <Tabs label="Messaging" idBase="msg" value={tab} onChange={go}
        tabs={TABS.map(([k, label]) => ({ id: k, label, testid: `msg-tab-${k}` }))} />
      <div id={`msg-panel-${tab}`} role="tabpanel" aria-labelledby={`msg-tab-${tab}`}>
        {tab === 'notify' ? <Notifications /> : <WaSelfService />}
      </div>
    </div>
  )
}

/* WhatsApp / SMS to employees (Phase 7 B): the provider's state (set by the system admin, roadmap 57), the channel,
 * which events, a test message and the log. */
function Notifications() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const { data: cfg, isLoading } = useQuery({ queryKey: ['messaging'], queryFn: () => api.get('/api/messaging/settings').then((r) => r.data) })
  const { data: log = [] } = useQuery({ queryKey: ['messaging-log'], queryFn: () => api.get('/api/messaging/log').then((r) => r.data), refetchInterval: 10000 })
  const [form, setForm] = useState(null)
  const [testTo, setTestTo] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [testErr, setTestErr] = useState('')
  useEffect(() => { if (cfg && !form) setForm({ channel: cfg.channel, events: cfg.events }) }, [cfg, form])
  const save = useMutation({
    mutationFn: (b) => api.put('/api/messaging/settings', b).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['messaging'], d); setForm({ channel: d.channel, events: d.events }); toast.success('Messaging settings saved') },
    onError: (e) => { const r = splitErrors(e, ['channel', 'events'], 'Could not save the messaging settings'); setErrors(r.fields); setError(r.text); toast.error(r.toast); focusFirstError() },
  })
  const test = useMutation({
    mutationFn: ({ id, channel }) => api.post('/api/messaging/test', { employee_id: Number(id), ...(channel ? { channel } : {}) }).then((r) => r.data),
    onSuccess: (m) => { qc.invalidateQueries({ queryKey: ['messaging-log'] }); toast.success(`Test message: ${m.status}${m.error ? ` (${m.error})` : ''}`) },
    onError: (e) => toast.error(errorText(e, 'Could not send the test message')),
  })
  if (isLoading || !form) return <LoadingSpinner />
  const set = (k, v) => { setForm({ ...form, [k]: v }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const submit = (e) => { e.preventDefault(); setError(''); save.mutate({ channel: form.channel, events: form.events }) }
  return (
    <div className="space-y-5">
      <section className="card p-5 space-y-3" aria-labelledby="msg-status-h" data-testid="msg-status">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="msg-status-h" className="flex-1 font-semibold text-slate-900">Provider</h2>
          <span className={`chip ${cfg.provider === 'off' ? 'bg-slate-100 text-slate-700' : 'bg-brand-50 text-brand-700'}`} data-testid="msg-provider-state">{PROVIDER_SHORT[cfg.provider] || cfg.provider}</span>
        </div>
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          <div><dt className="text-xs text-slate-500">WhatsApp</dt><dd className="text-slate-900" data-testid="msg-ready-whatsapp">{cfg.channels_ready?.whatsapp ? <>Ready <span className="text-slate-500">({readyText(cfg.channels_ready, 'whatsapp')})</span></> : 'Not Set Up'}</dd></div>
          <div><dt className="text-xs text-slate-500">SMS</dt><dd className="text-slate-900" data-testid="msg-ready-sms">{cfg.channels_ready?.sms ? <>Ready <span className="text-slate-500">({readyText(cfg.channels_ready, 'sms')})</span></> : 'Not Set Up'}</dd></div>
        </dl>
        {cfg.provider === 'test' && <p className="rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-800">Test mode: messages are written to the log below and nothing leaves the server. Switch to a provider once the client's WhatsApp Business / Twilio account is ready.</p>}
        {cfg.provider === 'off' && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">Messaging is off: no WhatsApp or SMS goes to staff until a provider is chosen.</p>}
        <p className="flex items-start gap-2 text-xs text-slate-500" data-testid="msg-managed"><Info size={14} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" /> <span className="min-w-0">{t('common.set_by_root')}</span></p>
      </section>

      <form onSubmit={submit} noValidate className="card p-5 space-y-4" data-testid="messaging-form">
        <div className="grid gap-3 md:grid-cols-2">
          <div><label className="label" htmlFor="msg-channel">Channel</label>
            <select id="msg-channel" className="input" value={form.channel} onChange={(e) => set('channel', e.target.value)} {...invalidProps('msg-channel', errors.channel)}>
              <option value="whatsapp">WhatsApp</option><option value="sms">SMS</option></select>
            <Err id="msg-channel" text={errors.channel} /></div>
        </div>
        <fieldset>
          <legend className="label">Events</legend>
          <div className="card divide-y divide-slate-100">
            {Object.entries(cfg.event_labels).map(([ev, label]) => (
              <label key={ev} className="flex min-h-11 items-center gap-2 px-3 py-2 text-sm">
                <input type="checkbox" className="h-4 w-4" checked={!!form.events[ev]} onChange={(e) => set('events', { ...form.events, [ev]: e.target.checked })} data-testid={`msg-event-${ev}`} /> {label}
              </label>
            ))}
          </div>
          <Err id="msg-events" text={errors.events} />
        </fieldset>
        <FormError text={error} testid="messaging-error" />
        <div className="flex justify-end"><button className="btn-primary" disabled={save.isPending} data-testid="msg-save">{save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}</button></div>
      </form>

      <form className="card p-4 flex flex-wrap items-end gap-3" noValidate data-testid="messaging-test"
        onSubmit={(e) => { e.preventDefault(); if (!testTo) { setTestErr('Pick an employee'); focusFirstError(); return } test.mutate({ id: testTo }) }}>
        <div className="flex-1 min-w-0 sm:min-w-[240px]"><label className="label label-req" htmlFor="msg-test">Send a test message to</label>
          <EmployeePick id="msg-test" required value={testTo} onChange={(e) => { setTestTo(e.target.value); setTestErr('') }} withPhone
            placeholder="Employee…" optionLabel={(p) => `${p.name} (${p.phone})`} {...invalidProps('msg-test', testErr)} />
          <Err id="msg-test" text={testErr} /></div>
        <button className="btn-secondary" disabled={test.isPending}>{test.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Send Test</button>
        <button type="button" className="btn-secondary" disabled={test.isPending || !testTo || !cfg.channels_ready?.whatsapp} onClick={() => test.mutate({ id: testTo, channel: 'whatsapp' })}><Send size={15} aria-hidden="true" /> Test WhatsApp</button>
        <button type="button" className="btn-secondary" disabled={test.isPending || !testTo || !cfg.channels_ready?.sms} onClick={() => test.mutate({ id: testTo, channel: 'sms' })} data-testid="msg-test-sms"><Send size={15} aria-hidden="true" /> Test SMS</button>
      </form>

      <div className="card overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Message Log">
        <table className="w-full text-sm min-w-[760px]" data-testid="messaging-log">
          <thead className="table-head"><tr>{['When', 'Employee', 'To', 'Event', 'Message', 'Status'].map((h) => <th key={h} className={`px-3 py-2 text-start font-medium ${h === 'Message' ? 'w-[40%]' : ''}`}>{h}</th>)}</tr></thead>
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
