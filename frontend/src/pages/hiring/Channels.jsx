import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Inbox, Loader2, Mail, Plug, RefreshCw, Rss, Save, Upload, AlertTriangle, KeyRound } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { focusFirstError, invalidProps } from '../../services/validate'
import { FormError, splitErrors } from '../../components/expenseCommon'
import { FieldError, fmtWhen } from '../../components/journeyCommon'
import { Badge, CHANNELS, cap } from '../../components/hiringCommon'
import { FIELD_HINT, FIELD_LABEL, LinkBox, MAIL_STATUS, MASK, SECRET_KEYS, useEntities } from './channelsCommon'

/* Roadmap 29 F: job-portal accounts, the e-mail-in mailbox, the public feeds and the mails e-mail-in read.
 *   GET /api/recruit/channels/accounts?entity_id   PUT /accounts/{channel}   POST /accounts/{channel}/test
 *   GET /mail?status   POST /mail/upload (.eml)   POST /mail/poll */

const BASE = '/api/recruit/channels'
const ACC_STATUS = { ok: ['Working', 'green'], error: ['Error', 'red'], not_tested: ['Not tested', 'slate'] }

function AccountCard({ acc, entityId, onSaved }) {
  const email = acc.channel === 'email'
  const [enabled, setEnabled] = useState(acc.enabled)
  const [cfg, setCfg] = useState(() => ({ ...(email ? { ssl: true, folder: 'INBOX' } : {}), ...(acc.config || {}) }))
  const [err, setErr] = useState({ fields: {}, text: '' })
  const [test, setTest] = useState(null)
  const [hook, setHook] = useState(null)
  const id = (f) => `acc-${acc.channel}-${f}`
  const save = useMutation({
    mutationFn: () => api.put(`${BASE}/accounts/${acc.channel}`, { enabled, config: cfg }, { params: { entity_id: entityId } }).then((r) => r.data),
    onSuccess: (out) => {
      setErr({ fields: {}, text: '' })
      setCfg({ ...(out.config || {}) })
      if (out.webhook_url) setHook(out.webhook_url)
      setTest(null)
      toast.success(`${CHANNELS[acc.channel] || cap(acc.channel)} saved`)
      onSaved()
    },
    onError: (e) => { setErr(splitErrors(e, (k) => k === 'config' || k === 'enabled' || k.startsWith('config.'), 'Could not save the account')); focusFirstError() },
  })
  const check = useMutation({
    mutationFn: () => api.post(`${BASE}/accounts/${acc.channel}/test`, {}, { params: { entity_id: entityId } }).then((r) => r.data),
    onSuccess: (r) => { setTest(r); onSaved() },
    onError: (e) => setTest({ ok: false, message: errorText(e, 'Could not test the account') }),
  })
  const set = (k) => (e) => { setCfg({ ...cfg, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }); setErr((x) => ({ ...x, fields: { ...x.fields, [`config.${k}`]: '' } })) }
  // As the server reads the config (recruit_channels.save_account): port a number, a webhook secret of 16+
  const submit = (e) => {
    e.preventDefault()
    const fe = {}
    if (email && String(cfg.port ?? '').trim() && !/^[+-]?\d+$/.test(String(cfg.port).trim())) fe['config.port'] = 'The port is a number, e.g. 993'
    const ws = String(cfg.webhook_secret ?? '')
    if (email && ws && ws !== MASK && ws !== 'new' && ws.length < 16) fe['config.webhook_secret'] = 'At least 16 characters (or "new" to make one)'
    if (Object.keys(fe).length) { setErr({ fields: fe, text: '' }); focusFirstError(); return }
    save.mutate()
  }
  const [label, tone] = ACC_STATUS[acc.status] || [cap(acc.status), 'slate']
  const fields = acc.fields.filter((f) => !(email && f === 'webhook_secret'))
  return (
    <form className="card p-4 space-y-3" noValidate onSubmit={submit} data-testid={`channel-account-${acc.channel}`} aria-labelledby={id('title')}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={id('title')} className="font-semibold text-slate-900 flex items-center gap-2 flex-1 min-w-0">
          {email ? <Mail size={16} className="text-brand-600" aria-hidden="true" /> : <Plug size={16} className="text-brand-600" aria-hidden="true" />}
          {email ? 'E-mail-in' : CHANNELS[acc.channel] || cap(acc.channel)}
        </h3>
        {acc.connected ? <Badge tone="green"><CheckCircle2 size={11} aria-hidden="true" /> Connected</Badge> : <Badge>{email ? 'No mailbox' : 'Posts by hand'}</Badge>}
        <Badge tone={tone}>{label}</Badge>
      </div>
      {!email && !acc.connected && <p className="text-xs text-slate-500">Without an API account, posting gives you a kit (text, tracked link, QR) to post by hand. Their applicants can come in by e-mail-in.</p>}
      {email && <p className="text-xs text-slate-500">Portal alerts and forwarded CVs become applicants. Put the vacancy code (V-0003) in the subject or mail jobs+V-0003@… . Read every 10 minutes; nothing in the mailbox is changed.</p>}
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} data-testid={`${id('enabled')}`} /> Enabled</label>
      <div className="grid gap-3 sm:grid-cols-2">
        {fields.map((f) => {
          const secret = SECRET_KEYS.includes(f)
          if (f === 'ssl') {
            return <label key={f} className="flex items-center gap-2 text-sm self-end min-h-11"><input type="checkbox" checked={cfg.ssl !== false} onChange={set('ssl')} /> {FIELD_LABEL.ssl}</label>
          }
          return (
            <div key={f} className={f === 'base_url' || f === 'address' ? 'sm:col-span-2' : ''}>
              <label className="label" htmlFor={id(f)}>{FIELD_LABEL[f] || cap(f)}{FIELD_HINT[f] && <span className="font-normal text-slate-400"> ({FIELD_HINT[f]})</span>}</label>
              <input id={id(f)} className="input" type={secret ? 'password' : f === 'port' ? 'number' : 'text'} autoComplete={secret ? 'new-password' : 'off'}
                dir="ltr" maxLength={500} inputMode={f === 'port' ? 'numeric' : undefined} min={f === 'port' ? 1 : undefined} step={f === 'port' ? 1 : undefined}
                value={cfg[f] ?? ''} onChange={set(f)} onFocus={secret && cfg[f] === MASK ? (e) => e.target.select() : undefined}
                {...invalidProps(id(f), err.fields[`config.${f}`])} />
              {secret && cfg[f] === MASK && <p className="text-xs text-slate-400 mt-1">Saved. Leave *** to keep it, or type a new one.</p>}
              <FieldError id={`${id(f)}-error`} text={err.fields[`config.${f}`]} />
            </div>
          )
        })}
      </div>
      {email && (
        <div className="rounded-lg border border-slate-200 p-3 space-y-2 text-sm">
          <p className="font-medium text-slate-800 flex items-center gap-1.5"><KeyRound size={14} aria-hidden="true" /> Provider Webhook (SendGrid, Mailgun Inbound Parse)</p>
          <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">Instead of IMAP, a mail provider can post each mail to a secret address{acc.webhook_path ? <> (<span className="font-mono" dir="ltr">{acc.webhook_path}</span>)</> : ''}.</p>
          {cfg.webhook_secret === 'new' ? <p className="text-xs text-amber-800">A new address is made when you save; the old one stops working.</p>
            : acc.webhook_set ? <p className="text-xs text-emerald-700 flex items-center gap-1" data-testid="email-webhook-set"><CheckCircle2 size={12} aria-hidden="true" /> Webhook address is set (shown only once, when it was made).</p>
              : <p className="text-xs text-slate-500">An address is made when you save.</p>}
          {hook && <div data-testid="email-webhook-url"><p className="text-xs text-amber-800 mb-1">Copy it now: it is shown only this once.</p><LinkBox url={hook} label="Webhook address" /></div>}
          <button type="button" className="btn-secondary text-xs" onClick={() => setCfg({ ...cfg, webhook_secret: 'new' })} disabled={cfg.webhook_secret === 'new'} data-testid="email-webhook-new">
            {acc.webhook_set ? 'Make a New One' : 'Make a Webhook Address'}
          </button>
        </div>
      )}
      <FieldError id={id('config-error')} text={err.fields.config} />
      <FormError text={err.text} />
      {acc.last_error && !test && <p className="text-xs text-red-700 flex items-start gap-1"><AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> Last test: {acc.last_error}</p>}
      {test && (
        <p className={`text-sm flex items-start gap-1.5 ${test.ok ? 'text-emerald-700' : test.manual ? 'text-slate-600' : 'text-red-700'}`} role="status" data-testid={`${id('test-result')}`}>
          {test.ok ? <CheckCircle2 size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> : <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />}
          <span className="min-w-0 break-words">{test.message || (test.ok ? 'It works' : 'It did not work')}</span>
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary text-sm" disabled={save.isPending} data-testid={id('save')}>
          {save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : <><Save size={15} /> Save</>}
        </button>
        <button type="button" className="btn-secondary text-sm" onClick={() => check.mutate()} disabled={check.isPending} data-testid={id('test')}>
          {check.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plug size={15} />} Test
        </button>
      </div>
    </form>
  )
}

function MailLog({ entityId }) {
  const qc = useQueryClient()
  const [status, setStatus] = useState('')
  const file = useRef(null)
  const q = useQuery({
    queryKey: ['hiring', 'channels', 'mail', status],
    queryFn: () => api.get(`${BASE}/mail`, { params: status ? { status } : {} }).then((r) => r.data),
  })
  const upload = useMutation({
    mutationFn: (f) => {
      const fd = new FormData()
      fd.append('file', f)
      if (entityId) fd.append('entity_id', String(entityId))
      return api.post(`${BASE}/mail/upload`, fd).then((r) => r.data)
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['hiring', 'channels', 'mail'] })
      const [label] = MAIL_STATUS[r.status] || [cap(r.status)]
      toast[r.status === 'failed' ? 'error' : 'success'](r.error ? `${label}: ${r.error}` : label)
    },
    onError: (e) => toast.error(errorText(e, 'Could not read the file')),
    onSettled: () => { if (file.current) file.current.value = '' },
  })
  const poll = useMutation({
    mutationFn: () => api.post(`${BASE}/mail/poll`, {}, { params: entityId ? { entity_id: entityId } : {} }).then((r) => r.data),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['hiring', 'channels'] })
      toast.success(`Read ${r.read} new mail${r.read === 1 ? '' : 's'}: ${r.made} made applicants, ${r.skipped} skipped, ${r.failed} failed`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not read the mailbox')),
  })
  const rows = q.data || []
  return (
    <section className="space-y-3" aria-labelledby="mail-log-title">
      <div className="flex flex-wrap items-end gap-3">
        <h3 id="mail-log-title" className="font-semibold text-slate-900 flex items-center gap-2 flex-1 min-w-0"><Inbox size={16} className="text-brand-600" aria-hidden="true" /> Mails E-mail-in Read</h3>
        <div>
          <label className="label" htmlFor="mail-status">Status</label>
          <select id="mail-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="mail-status-filter">
            <option value="">All</option>
            {Object.entries(MAIL_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <input ref={file} type="file" accept=".eml,message/rfc822" className="sr-only" id="mail-upload" data-testid="mail-upload-input"
          onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} />
        <label htmlFor="mail-upload" className={`btn-secondary cursor-pointer ${upload.isPending ? 'opacity-60 pointer-events-none' : ''}`} data-testid="mail-upload">
          {upload.isPending ? <Loader2 size={16} className="animate-spin" /> : <Upload size={16} />} Upload an .eml
        </label>
        <button type="button" className="btn-secondary" onClick={() => poll.mutate()} disabled={poll.isPending} data-testid="mail-poll">
          {poll.isPending ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />} Read Mailbox Now
        </button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : rows.length === 0 ? (
        <div className="card"><EmptyState icon={Inbox} testid="mail-empty" title={status ? 'No Mails with This Status' : 'No Mails Read Yet'}
          text={status ? 'Pick another status to see more.' : 'Set up the mailbox above, then read it now or upload an .eml file.'} /></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[760px] text-sm" data-testid="mail-table">
            <thead className="table-head"><tr>
              {['Received', 'From', 'Subject', 'Channel', 'Status', 'What it made'].map((h) => <th key={h} scope="col" className="px-3 py-2.5 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((m) => {
                const [label, tone] = MAIL_STATUS[m.status] || [cap(m.status), 'slate']
                return (
                  <tr key={m.id} data-testid="mail-row">
                    <td className="px-3 py-2 whitespace-nowrap text-slate-600">{fmtWhen(m.received_at)}</td>
                    <td className="px-3 py-2 break-all max-w-[14rem]" dir="ltr">{m.sender || '—'}</td>
                    <td className="px-3 py-2 max-w-xs [overflow-wrap:anywhere]">{m.subject || '—'}</td>
                    <td className="px-3 py-2">{CHANNELS[m.channel] || cap(m.channel) || '—'}</td>
                    <td className="px-3 py-2"><Badge tone={tone}>{label}</Badge></td>
                    <td className="px-3 py-2 text-xs space-y-0.5">
                      {m.applicant_id && <Link className="text-brand-700 underline block" to={`/hiring/applicants/${m.applicant_id}`}>Applicant #{m.applicant_id}</Link>}
                      {m.vacancy_id && <Link className="text-brand-700 underline block" to={`/hiring/vacancies/${m.vacancy_id}`}>Vacancy #{m.vacancy_id}</Link>}
                      {m.error && <span className="text-red-700 block break-words">{m.error}</span>}
                      {!m.applicant_id && !m.vacancy_id && !m.error && <span className="text-slate-400">Nothing</span>}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export default function Channels() {
  const qc = useQueryClient()
  const entities = useEntities()
  const [entity, setEntity] = useState('')
  useEffect(() => { if (!entity && entities.data?.length) setEntity(String(entities.data[0].id)) }, [entities.data, entity])
  const entityId = entity ? Number(entity) : undefined
  const q = useQuery({
    queryKey: ['hiring', 'channels', 'accounts', entityId ?? null],
    queryFn: () => api.get(`${BASE}/accounts`, { params: entityId ? { entity_id: entityId } : {} }).then((r) => r.data),
    enabled: !entities.isLoading,
  })
  const refresh = () => qc.invalidateQueries({ queryKey: ['hiring', 'channels', 'accounts'] })
  const list = q.data?.accounts || []
  const portals = list.filter((a) => a.channel !== 'email')
  const mail = list.find((a) => a.channel === 'email')
  return (
    <div className="space-y-6" data-testid="channels-page">
      {(entities.data || []).length > 1 && (
        <div className="max-w-xs">
          <label className="label" htmlFor="ch-entity">Company</label>
          <select id="ch-entity" className="input" value={entity} onChange={(e) => setEntity(e.target.value)} data-testid="channels-entity">
            {entities.data.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </select>
        </div>
      )}
      {/* isPending: the query waits (disabled, no data) until the companies load */}
      {q.isPending ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : (
        <>
          <section className="space-y-3" aria-labelledby="ch-portals">
            <h3 id="ch-portals" className="font-semibold text-slate-900">Job Portals</h3>
            <p className="text-sm text-slate-500">A portal's API needs your account with them (Naukri's integration add-on, Indeed partner access, LinkedIn partner, a Bayt contract). Put the base URL and key they gave you here.</p>
            <div className="grid gap-4 lg:grid-cols-2">
              {portals.map((a) => <AccountCard key={`${q.data.entity_id}-${a.channel}`} acc={a} entityId={q.data.entity_id} onSaved={refresh} />)}
            </div>
          </section>
          {mail && <AccountCard key={`${q.data.entity_id}-email`} acc={mail} entityId={q.data.entity_id} onSaved={refresh} />}
          {q.data.feeds && (
            <section className="card p-4 space-y-3" aria-labelledby="ch-feeds" data-testid="channel-feeds">
              <h3 id="ch-feeds" className="font-semibold text-slate-900 flex items-center gap-2"><Rss size={16} className="text-brand-600" aria-hidden="true" /> Feeds (No Account Needed)</h3>
              <div className="space-y-2 text-sm">
                <div><p className="label">Indeed XML feed (give it to Indeed)</p><LinkBox url={q.data.feeds.indeed_xml} label="Indeed XML feed" /></div>
                <div><p className="label">Careers page (Google for Jobs reads it)</p><LinkBox url={q.data.feeds.careers} label="Careers page" /></div>
              </div>
            </section>
          )}
        </>
      )}
      <MailLog entityId={q.data?.entity_id ?? entityId} />
    </div>
  )
}
