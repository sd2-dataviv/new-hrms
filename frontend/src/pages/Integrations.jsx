import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Plug, BookOpenCheck, KeyRound, Webhook, Save, Plus, Loader2, Download, Copy, Send, Trash2, History,
  CheckCircle2, AlertTriangle, X, Activity, Bot, MessageSquare, Pencil, ShieldCheck, Landmark, LogIn, Unplug, RotateCcw,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import SystemHealth from '../components/SystemHealth'
import { AiAppsAdmin } from '../components/aiApps'   // AI-3
import { money } from '../services/money'
import { errorText } from '../services/errors'
import { FieldError, errProps } from '../components/journeyCommon'
import { ConfirmDialog } from '../components/hiringCommon'
import { FormError, splitErrors } from '../components/expenseCommon'
import { checkForm, focusFirstError } from '../services/validate'
import EmptyState from '../components/EmptyState'
import LoadError from '../components/LoadError'
import Tabs from '../components/Tabs'
import { plural } from '../services/plural'

// The address checks the server makes first (services/webhooks.py check_url); private networks are its call
function urlProblem(v) {
  const s = (v || '').trim()
  if (!s) return 'Paste the address'
  let u
  try { u = new URL(s) } catch { return 'Give the full address, starting with https://' }
  if (!/^https?:$/.test(u.protocol) || !u.hostname) return 'Give the full address, starting with https://'
  if (u.username || u.password) return "Don't put a user name or password in the address"
  return ''
}

async function saveBlob(path) {
  try {
    const r = await api.get(path, { responseType: 'blob' })
    const url = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = url
    a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || 'file'
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) { toast.error(errorText(e, 'Could not download the file')) }
}

// The server sends UTC times without a zone (as on the Messaging log)
const when = (s) => {
  if (!s) return '—'
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString()
}
const lastMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }

async function copyText(text) {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text)
    else {
      // Plain http (no secure context): the old way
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

/* A secret shown once, with a Copy button */
function OneTimeSecret({ testId, label, value, onDone, children }) {
  return (
    <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 space-y-2" data-testid={testId}>
      <p className="text-sm font-semibold text-amber-900 flex items-center gap-1"><AlertTriangle size={15} className="shrink-0" /> Copy it now: it won't be shown again.</p>
      <div className="flex flex-wrap items-center gap-2">
        <code className="flex-1 min-w-0 break-all rounded bg-white px-3 py-2 font-mono text-sm text-slate-900 border border-amber-200" dir="ltr" aria-label={label}>{value}</code>
        <button type="button" className="btn-secondary text-xs" onClick={() => copyText(value)}><Copy size={13} /> Copy</button>
        <button type="button" className="btn-secondary text-xs" onClick={onDone}><X size={13} /> Done</button>
      </div>
      {children}
    </div>
  )
}

/* ─────────────────────────────────────── Accounting: ledger names, the payroll journal, Tally XML and GL CSV */
function LedgerForm() {
  const qc = useQueryClient()
  const { data, isLoading } = useQuery({ queryKey: ['int-accounting'], queryFn: () => api.get('/api/integrations/accounting').then((r) => r.data) })
  const [ledgers, setLedgers] = useState(null)
  const [opts, setOpts] = useState({ tally_cost_centres: false, cost_category: 'Primary Cost Category' })
  useEffect(() => {
    if (data) {
      setLedgers({ ...data.ledgers })
      setOpts({ tally_cost_centres: !!data.tally_cost_centres, cost_category: data.cost_category || 'Primary Cost Category' })
    }
  }, [data])
  const save = useMutation({
    mutationFn: (b) => api.put('/api/integrations/accounting', b).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['int-accounting'], d); qc.invalidateQueries({ queryKey: ['int-journal'] }); toast.success('Ledger names saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save the ledger names')),
  })
  if (isLoading || !ledgers) return <LoadingSpinner />
  const keys = Object.keys({ ...(data.defaults || {}), ...(data.ledgers || {}) })
  // An empty box goes back to the standard name
  const body = () => ({ ledgers: Object.fromEntries(keys.map((k) => [k, (ledgers[k] || '').trim() || data.defaults?.[k] || ''])),
    tally_cost_centres: opts.tally_cost_centres, cost_category: (opts.cost_category || '').trim() || 'Primary Cost Category' })
  return (
    <form className="card p-4 space-y-3" noValidate data-testid="ledger-form" onSubmit={(e) => { e.preventDefault(); save.mutate(body()) }}>
      <div>
        <h3 className="font-semibold text-slate-800">Ledger Names</h3>
        <p className="text-xs text-slate-500">Type each name exactly as it is in Tally or your accounting system. Leave one empty to use the standard name shown in grey.</p>
      </div>
      <div className="grid gap-3 grid-cols-1 md:grid-cols-2 xl:grid-cols-3">
        {keys.map((k) => (
          <div key={k}>
            <label className="label" htmlFor={`ledger-${k}`}>{data.labels?.[k] || k}</label>
            <input id={`ledger-${k}`} className="input" placeholder={data.defaults?.[k] || ''} value={ledgers[k] ?? ''} onChange={(e) => setLedgers({ ...ledgers, [k]: e.target.value })} />
          </div>
        ))}
      </div>
      <div className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid="tally-cost-centres">
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input id="tally-cc" type="checkbox" checked={opts.tally_cost_centres} onChange={(e) => setOpts({ ...opts, tally_cost_centres: e.target.checked })} />
          Split salaries and overtime by department as cost centres in the Tally file
        </label>
        {opts.tally_cost_centres && (
          <div className="grid gap-2 sm:grid-cols-2 items-end">
            <div><label className="label" htmlFor="tally-category">Cost category in Tally</label>
              <input id="tally-category" className="input" maxLength={100} value={opts.cost_category} onChange={(e) => setOpts({ ...opts, cost_category: e.target.value })} /></div>
            <p className="text-xs text-amber-700">Create this cost category and a cost centre for each department in Tally first, with the same names, or the import stops.</p>
          </div>
        )}
      </div>
      <div className="flex justify-end">
        <button className="btn-primary" disabled={save.isPending}>{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  )
}

function Journal() {
  const { data: entities = [] } = useQuery({ queryKey: ['org-entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const active = entities.filter((e) => e.is_active !== false)
  const [entityId, setEntityId] = useState('')
  const [month, setMonth] = useState(lastMonth)
  useEffect(() => { if (!entityId && active.length) setEntityId(String(active[0].id)) }, [active, entityId])
  const [year, mon] = (month || '').split('-').map(Number)
  const q = `entity_id=${entityId}&year=${year}&month=${mon}`
  const ready = !!entityId && !!year && !!mon
  const { data, isLoading, error } = useQuery({
    queryKey: ['int-journal', entityId, month], enabled: ready, retry: false, refetchOnWindowFocus: false,
    queryFn: () => api.get(`/api/integrations/journal?${q}`).then((r) => r.data),
  })
  return (
    <section className="space-y-3">
      <div>
        <h3 className="font-semibold text-slate-800">Payroll Journal</h3>
        <p className="text-xs text-slate-500">One entry per entity and month, from the final payroll, split by cost centre (department). Import the Tally XML in Tally (Gateway → Import → Vouchers) or give the GL CSV to your accounts team.</p>
      </div>
      <div className="card p-4 flex flex-wrap items-end gap-3">
        <div className="w-full sm:w-auto sm:min-w-[200px]"><label className="label" htmlFor="jr-entity">Entity</label>
          <select id="jr-entity" className="input" value={entityId} onChange={(e) => setEntityId(e.target.value)}>
            {!active.length && <option value="">No entities</option>}
            {active.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.currency})</option>)}
          </select></div>
        <div><label className="label" htmlFor="jr-month">Month</label>
          <input id="jr-month" type="month" className="input" value={month} onChange={(e) => setMonth(e.target.value)} /></div>
        <span className="hidden sm:block flex-1" />
        <button type="button" className="btn-secondary" disabled={!data} onClick={() => saveBlob(`/api/integrations/journal.xml?${q}`)}><Download size={15} /> Tally XML</button>
        <button type="button" className="btn-secondary" disabled={!data} onClick={() => saveBlob(`/api/integrations/journal.csv?${q}`)}><Download size={15} /> GL CSV</button>
      </div>
      {!ready ? <div className="card"><EmptyState compact icon={BookOpenCheck} title="Pick an Entity and a Month" text="The journal for that month shows here." /></div>
        : isLoading ? <LoadingSpinner />
          // UI-034: "no final payroll for this month" (400) is an empty month, not a failure
          : error?.response?.status === 400 ? <div className="card"><EmptyState compact icon={BookOpenCheck} title="Nothing to Post for This Month" testid="journal-empty" text={errorText(error, 'No final payroll for this month yet.')} /></div>
            : error ? <LoadError compact error={error} fallback="Could not build the journal" testId="journal-error" />
            : data && (<>
              <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">{data.entity} · dated {data.date} · {plural(data.records, 'payroll record')}</p>
              {data.drafts > 0 && (
                <p className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-800 flex gap-1"><AlertTriangle size={14} className="mt-0.5 shrink-0" />
                  {plural(data.drafts, 'payroll record')} for this month {data.drafts === 1 ? 'is still a draft and is' : 'are still drafts and are'} not in this journal. Finalise them on Payroll → Run payroll.</p>
              )}
              <div className="card overflow-x-auto">
                <table className="min-w-full w-full text-sm" data-testid="journal">
                  <thead className="table-head"><tr>
                    {['Ledger', 'Cost Centre'].map((h) => <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>)}
                    {['Debit', 'Credit'].map((h) => <th key={h} className="px-4 py-3 text-end font-medium">{h}</th>)}
                  </tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.lines.length === 0 && <tr><td colSpan={4} className="px-4 py-3 text-slate-400">No amounts this month.</td></tr>}
                    {data.lines.map((l, i) => (
                      <tr key={`${l.ledger_key}-${l.cost_centre}-${i}`}>
                        <td className="px-4 py-2 font-medium">{l.ledger}</td>
                        <td className="px-4 py-2 text-slate-600">{l.cost_centre || '—'}</td>
                        <td className="px-4 py-2 text-end tabular-nums">{l.debit ? money(l.debit, data.currency) : ''}</td>
                        <td className="px-4 py-2 text-end tabular-nums">{l.credit ? money(l.credit, data.currency) : ''}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot className="border-t-2 border-slate-200">
                    <tr data-testid="journal-totals">
                      <td className="px-4 py-3 font-semibold">Total</td>
                      <td className="px-4 py-3">{data.balanced
                        ? <span className="inline-flex items-center gap-1 font-medium text-green-700"><CheckCircle2 size={14} /> Balanced</span>
                        : <span className="inline-flex items-center gap-1 font-medium text-red-600"><AlertTriangle size={14} /> Not balanced</span>}</td>
                      <td className="px-4 py-3 text-end font-semibold tabular-nums">{money(data.total_debit, data.currency)}</td>
                      <td className="px-4 py-3 text-end font-semibold tabular-nums">{money(data.total_credit, data.currency)}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </>)}
    </section>
  )
}

function Accounting() {
  return (
    <div className="space-y-6">
      <LedgerForm />
      <Journal />
    </div>
  )
}

/* ─────────────────────────────────────── API keys for the ERP */
// Phase 8 D: the write scopes after the read ones
const SCOPES = [['employees', 'Employees'], ['attendance', 'Attendance'], ['payroll', 'Final payroll'], ['leaves', 'Leaves'],
  ['employees_write', 'Add / update employees (no pay or role)'], ['punches_write', 'Send punches'],
  ['leaves_write', 'Send leave requests (pending)'],
  // Phase 17 B: the SCIM token for Entra / Okta (Settings → Single sign-on shows the SCIM address)
  ['scim', 'SCIM provisioning (Entra / Okta add, update and block sign-in)']]
const scopeLabel = (s) => SCOPES.find(([k]) => k === s)?.[1] || s

function ApiKeys() {
  const qc = useQueryClient()
  const { data: keys = [], isLoading } = useQuery({ queryKey: ['int-api-keys'], queryFn: () => api.get('/api/integrations/api-keys').then((r) => r.data) })
  const [form, setForm] = useState({ name: '', scopes: [] })
  const [created, setCreated] = useState(null)
  const [confirming, setConfirming] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const add = useMutation({
    mutationFn: (b) => api.post('/api/integrations/api-keys', b).then((r) => r.data),
    onSuccess: (k) => { qc.invalidateQueries({ queryKey: ['int-api-keys'] }); setCreated(k); setForm({ name: '', scopes: [] }); toast.success(`Key ${k.name} created`) },
    onError: (e) => { const r = splitErrors(e, ['name', 'scopes'], 'Could not create the key'); setErrors(r.fields); setError(r.text); focusFirstError() },
  })
  const revoke = useMutation({
    mutationFn: (id) => api.delete(`/api/integrations/api-keys/${id}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['int-api-keys'] }); setConfirming(null); toast.success('Key revoked') },
    onError: (e) => toast.error(errorText(e, 'Could not revoke the key')),
  })
  const toggleScope = (s) => { setForm((f) => ({ ...f, scopes: f.scopes.includes(s) ? f.scopes.filter((x) => x !== s) : [...f.scopes, s] })); setErrors((x) => ({ ...x, scopes: '' })) }
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = checkForm(form, { name: { required: true, label: 'Key name', min: 2, max: 100, plain: true } })
    if (!form.scopes.length) errs.scopes = 'Tick at least one thing the key may read'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    add.mutate({ name: form.name.trim(), scopes: form.scopes })
  }
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">A key lets your ERP or another system read HRMS data. Each key reads only what you tick, nothing can be changed with it, and you can revoke it at any time.</p>
      <form className="card p-4 space-y-3" noValidate data-testid="api-key-form" onSubmit={submit}>
        <div className="grid gap-3 md:grid-cols-[2fr_3fr_auto] items-end">
          <div><label className="label label-req" htmlFor="ak-name">Key name</label>
            <input id="ak-name" className="input" maxLength={100} placeholder="e.g. SAP ERP" value={form.name}
              onChange={(e) => { setForm({ ...form, name: e.target.value }); setErrors((x) => ({ ...x, name: '' })) }} {...errProps('ak-name', errors.name)} />
            <FieldError id="ak-name-error" text={errors.name} /></div>
          <fieldset {...errProps('ak-scopes', errors.scopes)}>
            <legend className="label label-req">It may read</legend>
            <div className="flex flex-wrap gap-x-4 gap-y-1 pb-2">
              {SCOPES.map(([s, l]) => (
                <label key={s} htmlFor={`ak-scope-${s}`} className="flex items-center gap-1.5 text-sm">
                  <input id={`ak-scope-${s}`} type="checkbox" checked={form.scopes.includes(s)} onChange={() => toggleScope(s)} /> {l}
                </label>
              ))}
            </div>
            <FieldError id="ak-scopes-error" text={errors.scopes} />
          </fieldset>
          <button className="btn-primary" disabled={add.isPending}>{add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {add.isPending ? 'Creating…' : 'Create Key'}</button>
        </div>
        <FormError text={error} testid="api-key-error" />
      </form>
      {created?.key && (
        <OneTimeSecret testId="new-api-key" label={`New key for ${created.name}`} value={created.key} onDone={() => setCreated(null)} />
      )}
      {isLoading ? <LoadingSpinner /> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[760px]" data-testid="api-keys">
            <thead className="table-head"><tr>{['Name', 'Key', 'Reads', 'Created', 'Last Used', ''].map((h, i) => <th key={i} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {keys.length === 0 && <tr><td colSpan={6}><EmptyState compact icon={KeyRound} title="No API Keys Yet" text="Create a key above for your ERP; it shows here." /></td></tr>}
              {keys.map((k) => (
                <tr key={k.id} data-testid={`api-key-${k.id}`} className={k.revoked_at ? 'text-slate-400' : ''}>
                  <td className="px-4 py-3 font-medium max-w-[12rem] truncate" title={k.name}>{k.name}</td>
                  <td className="px-4 py-3 font-mono text-xs" dir="ltr">{k.prefix}…</td>
                  <td className="px-4 py-3">{k.scopes.map(scopeLabel).join(', ')}</td>
                  <td className="px-4 py-3 text-xs">{when(k.created_at)}{k.created_by ? <span className="block text-slate-400">by {k.created_by}</span> : null}</td>
                  <td className="px-4 py-3 text-xs">{k.last_used_at ? when(k.last_used_at) : 'Never'}</td>
                  <td className="px-4 py-3 text-end whitespace-nowrap">
                    {k.revoked_at ? <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-500" title={`Revoked ${when(k.revoked_at)}`}>Revoked</span>
                      : confirming === k.id ? (
                        <span className="inline-flex items-center gap-2">
                          <span className="text-xs text-slate-600">Revoke this key? The ERP stops working with it.</span>
                          <button type="button" className="btn-secondary text-xs text-red-600" disabled={revoke.isPending} onClick={() => revoke.mutate(k.id)}>
                            {revoke.isPending ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} Yes, Revoke</button>
                          <button type="button" className="btn-secondary text-xs" onClick={() => setConfirming(null)}>Cancel</button>
                        </span>
                      ) : (
                        <button type="button" className="btn-secondary text-xs" aria-label={`Revoke ${k.name}`} onClick={() => setConfirming(k.id)}><Trash2 size={13} /> Revoke</button>
                      )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="card p-4 space-y-2 text-sm" data-testid="api-howto">
        <h3 className="font-semibold text-slate-800">How the ERP Calls It</h3>
        <p className="text-slate-600">Send the key in the header <code className="rounded bg-slate-100 px-1 font-mono text-xs" dir="ltr">X-API-Key: &lt;key&gt;</code> with each request:</p>
        <ul className="space-y-1 font-mono text-xs text-slate-700" dir="ltr">
          <li>GET /api/v1/employees</li>
          <li>GET /api/v1/attendance?from=YYYY-MM-DD&amp;to=YYYY-MM-DD</li>
          <li>GET /api/v1/payroll?year=YYYY&amp;month=M</li>
          <li>GET /api/v1/leaves?from=YYYY-MM-DD&amp;to=YYYY-MM-DD</li>
        </ul>
        <p className="text-xs text-slate-500">Each list takes <code className="font-mono">limit</code> (up to 500) and <code className="font-mono">offset</code> to page through. A key reads only what was ticked when it was made.</p>
        <p className="text-slate-600 pt-1">With the write permissions:</p>
        <ul className="space-y-1 font-mono text-xs text-slate-700 [overflow-wrap:anywhere]" dir="ltr">
          <li>PUT  /api/v1/employees/&#123;code&#125;   {'{"name", "site", "department", "manager_code", "shift", ..., "is_active"}'}</li>
          <li>POST /api/v1/punches   {'{"employee_code", "time", "direction": "in"|"out", "device", "client_uuid"}'}</li>
          <li>POST /api/v1/leaves    {'{"employee_code", "leave_type", "start_date", "end_date", "reason"}'}</li>
        </ul>
        <p className="text-xs text-slate-500">Pay, pay basis, agency and role can't be changed this way. A new employee's temporary password goes on a login sheet under Employees → Bulk import → Recent imports, never to the ERP. Leave requests arrive pending, for the manager or HR to decide. At most 120 calls a minute per key.</p>
      </div>
    </div>
  )
}

/* ─────────────────────────────────────── Webhooks: HRMS tells another system when something happens */
// §66 phase 6: a delivery is kept until it arrives (tried again for about a day), then it is a dead letter
function DeliveryState({ d }) {
  if (d.state === 'delivered' || (d.ok && !d.state)) return <span className="font-medium text-green-700">Delivered</span>
  if (d.state === 'queued' || d.state === 'sending') {
    return <span className="font-medium text-amber-700">Retrying{d.next_try_at ? ` (next ${when(d.next_try_at)})` : ''}</span>
  }
  if (d.state === 'replayed') return <span className="font-medium text-slate-600">Failed, sent again</span>
  if (d.state === 'discarded') return <span className="font-medium text-slate-600">{d.discard_reason === 'test' ? 'Test failed' : 'Failed, discarded'}</span>
  return <span className="font-medium text-red-600">Failed{d.state === 'dead' ? ' (dead letter)' : ''}</span>
}

function DiscardDialog({ d, onClose }) {
  const qc = useQueryClient()
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const discard = useMutation({
    mutationFn: () => api.post(`/api/integrations/webhooks/deliveries/${d.id}/discard`, { reason: reason.trim() }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['int-dead-letters'] }); qc.invalidateQueries({ queryKey: ['int-webhooks'] }); toast.success('Discarded'); onClose() },
    onError: (e) => setErr(errorText(e, 'Could not discard it')),
  })
  const submit = (e) => {
    e?.preventDefault?.()
    if (reason.trim().length < 3) { setErr('Say why (3 characters at least)'); return }
    discard.mutate()
  }
  return (
    <ConfirmDialog title="Discard This Delivery" confirmLabel={discard.isPending ? 'Discarding…' : 'Discard'} danger busy={discard.isPending}
      onConfirm={submit} onClose={onClose} testid="dead-discard">
      <p>The {d.event} message to {d.webhook} is not sent again. The reason is kept in the audit log.</p>
      <form onSubmit={submit} noValidate>
        <label className="label label-req" htmlFor="dl-reason">Reason</label>
        <input id="dl-reason" className="input" maxLength={300} value={reason} autoFocus
          onChange={(e) => { setReason(e.target.value); setErr('') }} {...errProps('dl-reason', err)} />
        <FieldError id="dl-reason-error" text={err} />
      </form>
    </ConfirmDialog>
  )
}

function DeadLetters() {
  const qc = useQueryClient()
  const [discarding, setDiscarding] = useState(null)
  const [askAll, setAskAll] = useState(false)
  const q = useQuery({ queryKey: ['int-dead-letters'], queryFn: () => api.get('/api/integrations/webhooks/dead-letters').then((r) => r.data) })
  const done = () => { qc.invalidateQueries({ queryKey: ['int-dead-letters'] }); qc.invalidateQueries({ queryKey: ['int-webhooks'] }); qc.invalidateQueries({ queryKey: ['int-deliveries'] }) }
  const replay = useMutation({
    mutationFn: (id) => api.post(`/api/integrations/webhooks/deliveries/${id}/replay`).then((r) => r.data),
    onSuccess: (d) => { done(); d.state === 'delivered' ? toast.success('Delivered') : toast('Sent again: it is retried if it fails') },
    onError: (e) => toast.error(errorText(e, 'Could not send it again')),
  })
  const replayAll = useMutation({
    mutationFn: () => api.post('/api/integrations/webhooks/dead-letters/replay-all').then((r) => r.data),
    onSuccess: (r) => { done(); setAskAll(false); toast.success(`${plural(r.queued, 'delivery', 'deliveries')} queued: sent within a few minutes`) },
    onError: (e) => toast.error(errorText(e, 'Could not send them again')),
  })
  if (q.isLoading || q.isError || !q.data?.total) return null
  const rows = q.data.rows || []
  return (
    <div className="card p-4 space-y-3 border-red-200" data-testid="dead-letters">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="section-title flex items-center gap-2 me-auto"><AlertTriangle size={16} className="text-red-600" aria-hidden="true" /> Dead Letters
          <span className="chip bg-red-50 text-red-700" data-testid="dead-letters-count">{q.data.total}</span></h3>
        <button type="button" className="btn-secondary text-xs" onClick={() => setAskAll(true)} data-testid="dead-replay-all"><RotateCcw size={13} aria-hidden="true" /> Send All Again</button>
      </div>
      <p className="text-xs text-slate-600">These messages could not be delivered after a day of tries. Fix the receiving system, then send them again, or discard them with a reason.</p>
      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="w-full text-xs min-w-[720px]">
          <thead className="table-head"><tr>{['Failed', 'Webhook', 'Event', 'Tries', 'Last error', ''].map((h, i) => <th key={i} className="px-3 py-2 text-start font-medium">{h || <span className="sr-only">Actions</span>}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((d) => (
              <tr key={d.id} data-testid={`dead-${d.id}`}>
                <td className="px-3 py-2 whitespace-nowrap">{when(d.dead_at || d.created_at)}</td>
                <td className="px-3 py-2 [overflow-wrap:anywhere]">{d.webhook || '—'}</td>
                <td className="px-3 py-2 font-mono" dir="ltr">{d.event}</td>
                <td className="px-3 py-2">{d.attempts}</td>
                <td className="px-3 py-2 text-red-600 [overflow-wrap:anywhere]">{d.error || (d.status_code ? `HTTP ${d.status_code}` : '')}</td>
                <td className="px-3 py-2 text-end whitespace-nowrap">
                  <button type="button" className="btn-secondary text-xs me-1" disabled={replay.isPending} onClick={() => replay.mutate(d.id)}
                    aria-label={`Send ${d.event} to ${d.webhook} again`} data-testid={`dead-replay-${d.id}`}><Send size={13} aria-hidden="true" /> Send Again</button>
                  <button type="button" className="btn-secondary text-xs" onClick={() => setDiscarding(d)}
                    aria-label={`Discard ${d.event} to ${d.webhook}`} data-testid={`dead-discard-${d.id}`}><X size={13} aria-hidden="true" /> Discard</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {q.data.total > rows.length && <p className="text-xs text-slate-500">Showing the newest {rows.length} of {q.data.total}.</p>}
      {discarding && <DiscardDialog d={discarding} onClose={() => setDiscarding(null)} />}
      {askAll && (
        <ConfirmDialog title="Send All Again" confirmLabel="Send All Again" busy={replayAll.isPending} testid="dead-replay-all-dialog"
          onConfirm={() => replayAll.mutate()} onClose={() => setAskAll(false)}>
          <p>{plural(q.data.total, 'message is', 'messages are')} queued again (up to 500) and sent within a few minutes. Each is retried for a day if it fails.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}

function Deliveries({ hook }) {
  const { data: rows = [], isLoading } = useQuery({
    queryKey: ['int-deliveries', hook.id],
    queryFn: () => api.get(`/api/integrations/webhooks/${hook.id}/deliveries`).then((r) => r.data),
  })
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full text-xs min-w-[640px]" data-testid={`deliveries-${hook.id}`}>
        <thead className="table-head"><tr>{['When', 'Event', 'Result', 'HTTP', 'Attempts', 'Error'].map((h) => <th key={h} className="px-3 py-2 text-start font-medium">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {isLoading && <tr><td colSpan={6} className="px-3 py-2 text-slate-400">Loading…</td></tr>}
          {!isLoading && rows.length === 0 && <tr><td colSpan={6} className="px-3 py-2 text-slate-400">No deliveries yet.</td></tr>}
          {rows.map((d) => (
            <tr key={d.id}>
              <td className="px-3 py-2 whitespace-nowrap">{when(d.delivered_at || d.created_at)}</td>
              <td className="px-3 py-2 font-mono" dir="ltr">{d.event}</td>
              <td className="px-3 py-2"><DeliveryState d={d} /></td>
              <td className="px-3 py-2">{d.status_code ?? '—'}</td>
              <td className="px-3 py-2">{d.attempts}</td>
              <td className="px-3 py-2 text-red-600 [overflow-wrap:anywhere]">{d.error || ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function WebhookRow({ hook, eventLabel }) {
  const qc = useQueryClient()
  const [showDeliveries, setShowDeliveries] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const refresh = () => { qc.invalidateQueries({ queryKey: ['int-webhooks'] }); qc.invalidateQueries({ queryKey: ['int-deliveries', hook.id] }) }
  const toggle = useMutation({
    mutationFn: (is_active) => api.put(`/api/integrations/webhooks/${hook.id}`, { is_active }).then((r) => r.data),
    onSuccess: (h) => { refresh(); toast.success(`${h.name} ${h.is_active ? 'switched on' : 'switched off'}`) },
    onError: (e) => toast.error(errorText(e, 'Could not switch the webhook')),
  })
  const test = useMutation({
    mutationFn: () => api.post(`/api/integrations/webhooks/${hook.id}/test`).then((r) => r.data),
    onSuccess: (r) => {
      refresh()
      if (r.ok) toast.success(`Test delivered (HTTP ${r.status_code})`)
      else toast.error(`Test failed: ${r.error || `HTTP ${r.status_code}`}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not send the test')),
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/integrations/webhooks/${hook.id}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['int-webhooks'] }); toast.success(`Webhook ${hook.name} deleted`) },
    onError: (e) => toast.error(errorText(e, 'Could not delete the webhook')),
  })
  return (
    <div className="p-4 space-y-2 text-sm" data-testid={`webhook-${hook.id}`}>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex-1 min-w-0 sm:min-w-[220px]">
          <p className={`font-medium [overflow-wrap:anywhere] ${hook.is_active ? 'text-slate-900' : 'text-slate-400'}`}>{hook.name}</p>
          <p className="font-mono text-xs text-slate-500 [overflow-wrap:anywhere]" dir="ltr">{hook.url}</p>
        </div>
        <label className="flex items-center gap-1.5 text-sm">
          <input type="checkbox" aria-label={`Active ${hook.name}`} checked={hook.is_active} disabled={toggle.isPending} onChange={(e) => toggle.mutate(e.target.checked)} /> Active
        </label>
        <button type="button" className="btn-secondary text-xs" aria-label={`Send test to ${hook.name}`} disabled={test.isPending} onClick={() => test.mutate()}>
          {test.isPending ? <Loader2 size={13} className="animate-spin" /> : <Send size={13} />} Send Test</button>
        <button type="button" className="btn-secondary text-xs" aria-expanded={showDeliveries} onClick={() => setShowDeliveries((v) => !v)}><History size={13} /> Deliveries</button>
        {confirming ? (
          <span className="inline-flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-600">Delete this webhook?</span>
            <button type="button" className="btn-secondary text-xs text-red-600" disabled={del.isPending} onClick={() => del.mutate()}>
              {del.isPending ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} Yes, Delete</button>
            <button type="button" className="btn-secondary text-xs" onClick={() => setConfirming(false)}>Cancel</button>
          </span>
        ) : (
          <button type="button" className="btn-secondary text-xs" aria-label={`Delete ${hook.name}`} onClick={() => setConfirming(true)}><Trash2 size={13} /> Delete</button>
        )}
      </div>
      <p className="text-xs text-slate-500">
        Sends: {hook.events.map(eventLabel).join(', ') || '—'}
        {' · '}Last delivery: {hook.last_delivery_at ? `${when(hook.last_delivery_at)}${hook.last_status != null ? ` (${hook.last_status})` : ''}` : 'none yet'}
        {hook.failures > 0 && <span className="text-red-600"> · {hook.failures} failed in a row</span>}
        {hook.dead_letters > 0 && <span className="text-red-600" data-testid={`webhook-dead-${hook.id}`}> · {plural(hook.dead_letters, 'dead letter', 'dead letters')}</span>}
      </p>
      {showDeliveries && <Deliveries hook={hook} />}
    </div>
  )
}

function Webhooks() {
  const qc = useQueryClient()
  const { data: events = [] } = useQuery({ queryKey: ['int-webhook-events'], queryFn: () => api.get('/api/integrations/webhook-events').then((r) => r.data) })
  const { data: hooks = [], isLoading } = useQuery({ queryKey: ['int-webhooks'], queryFn: () => api.get('/api/integrations/webhooks').then((r) => r.data) })
  const [form, setForm] = useState({ name: '', url: '', events: [] })
  const [created, setCreated] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const eventLabel = (ev) => events.find((x) => x.event === ev)?.label || ev
  const add = useMutation({
    mutationFn: (b) => api.post('/api/integrations/webhooks', b).then((r) => r.data),
    onSuccess: (h) => { qc.invalidateQueries({ queryKey: ['int-webhooks'] }); setCreated(h); setForm({ name: '', url: '', events: [] }); toast.success(`Webhook ${h.name} added`) },
    // A private-network or unknown address: the server's reason goes under the URL field
    onError: (e) => { const r = splitErrors(e, ['name', 'url', 'events'], 'Could not add the webhook'); setErrors(r.fields); setError(r.text); focusFirstError() },
  })
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((x) => ({ ...x, [k]: '' })) }
  const toggleEvent = (ev) => set('events', form.events.includes(ev) ? form.events.filter((x) => x !== ev) : [...form.events, ev])
  const submit = (e) => {
    e.preventDefault()
    setError('')
    const errs = checkForm(form, { name: { required: true, label: 'Name', min: 2, max: 100, plain: true }, url: { max: 500 } })
    const u = urlProblem(form.url)
    if (u && !errs.url) errs.url = u
    if (!form.events.length) errs.events = 'Tick at least one event'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    add.mutate({ name: form.name.trim(), url: form.url.trim(), events: form.events })
  }
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">A webhook posts a short JSON message to another system's address the moment something happens in HRMS, so it does not have to keep asking. Failed deliveries are retried for about a day; then they wait under Dead Letters.</p>
      <DeadLetters />
      <form className="card p-4 space-y-3" noValidate data-testid="webhook-form" onSubmit={submit}>
        <div className="grid gap-3 md:grid-cols-[1fr_2fr]">
          <div><label className="label label-req" htmlFor="wh-name">Name</label>
            <input id="wh-name" className="input" maxLength={100} placeholder="e.g. ERP payroll sync" value={form.name} onChange={(e) => set('name', e.target.value)} {...errProps('wh-name', errors.name)} />
            <FieldError id="wh-name-error" text={errors.name} /></div>
          <div className="min-w-0"><label className="label label-req" htmlFor="wh-url">Address (URL)</label>
            <input id="wh-url" type="url" inputMode="url" className="input font-mono" dir="ltr" maxLength={500} placeholder="https://erp.example.com/hrms-hook" value={form.url} onChange={(e) => set('url', e.target.value)} {...errProps('wh-url', errors.url)} />
            <FieldError id="wh-url-error" text={errors.url} />
            {!errors.url && <p className="text-xs text-slate-400 mt-1">A public address. This machine and private network addresses are refused.</p>}</div>
        </div>
        <fieldset {...errProps('wh-events', errors.events)}>
          <legend className="label label-req">Send when</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {events.length === 0 && <span className="text-sm text-slate-400">Loading events…</span>}
            {events.map((ev) => (
              <label key={ev.event} htmlFor={`wh-event-${ev.event}`} className="flex items-center gap-1.5 text-sm">
                <input id={`wh-event-${ev.event}`} type="checkbox" checked={form.events.includes(ev.event)} onChange={() => toggleEvent(ev.event)} /> {ev.label}
              </label>
            ))}
          </div>
          <FieldError id="wh-events-error" text={errors.events} />
        </fieldset>
        <FormError text={error} testid="webhook-error" />
        <div className="flex justify-end">
          <button className="btn-primary" disabled={add.isPending}>{add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {add.isPending ? 'Adding…' : 'Add Webhook'}</button>
        </div>
      </form>
      {created?.secret && (
        <OneTimeSecret testId="new-webhook-secret" label={`Signing secret for ${created.name}`} value={created.secret} onDone={() => setCreated(null)}>
          <p className="text-xs text-amber-900">Each delivery has the header <code className="font-mono" dir="ltr">X-HRMS-Signature: sha256=…</code>: the HMAC-SHA256 of the body with this secret. The receiving system checks it to know the message really came from HRMS.</p>
        </OneTimeSecret>
      )}
      {isLoading ? <LoadingSpinner /> : (
        <div className="card divide-y divide-slate-100" data-testid="webhooks">
          {hooks.length === 0 && <EmptyState compact icon={Webhook} title="No Webhooks Yet" text="Add one above to tell another system when something happens." />}
          {hooks.map((h) => <WebhookRow key={h.id} hook={h} eventLabel={eventLabel} />)}
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────── Roadmap 28 P: Slack and Teams channels get a short message */
const CHAT_KINDS = [['slack', 'Slack'], ['teams', 'Microsoft Teams']]
const CHAT_HELP = {
  slack: 'Create an Incoming Webhook for the channel (Slack app → Incoming Webhooks) and paste its address.',
  teams: "In the Teams channel, add the Workflows app → 'Post to a channel when a webhook request is received', and paste its address.",
}
const chatKindLabel = (k) => CHAT_KINDS.find(([x]) => x === k)?.[1] || k

function ChannelForm({ channel, events, onDone }) {
  const qc = useQueryClient()
  const editing = !!channel
  const p = editing ? `ch-${channel.id}` : 'ch-new'
  const blank = { kind: 'slack', name: '', url: '', events: [], is_active: true }
  const [form, setForm] = useState(() => (editing ? { kind: channel.kind, name: channel.name, url: '', events: [...channel.events], is_active: channel.is_active } : blank))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((x) => ({ ...x, [k]: '' })) }
  const save = useMutation({
    mutationFn: (b) => (editing ? api.put(`/api/integrations/chat-channels/${channel.id}`, b) : api.post('/api/integrations/chat-channels', b)).then((r) => r.data),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ['int-chat-channels'] })
      toast.success(editing ? `${c.name} saved` : `Channel ${c.name} added`)
      if (!editing) setForm(blank)
      onDone?.()
    },
    onError: (e) => {
      const r = splitErrors(e, ['kind', 'name', 'url', 'events'], 'Could not save the channel')
      setErrors(r.fields)
      setError(r.text)
      focusFirstError()
    },
  })
  const toggleEvent = (ev) => set('events', form.events.includes(ev) ? form.events.filter((x) => x !== ev) : [...form.events, ev])
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (form.name.trim().length < 2) errs.name = 'A name, e.g. #hr-alerts'
    if (!editing && !form.url.trim()) errs.url = 'Paste the channel address'
    else if (form.url.trim() && !/^https:\/\//i.test(form.url.trim())) errs.url = "The channel's address starts with https://"
    if (!form.events.length) errs.events = 'Tick at least one event'
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const b = { name: form.name.trim(), events: form.events }
    if (editing) b.is_active = form.is_active
    else b.kind = form.kind
    if (form.url.trim()) b.url = form.url.trim()
    save.mutate(b)
  }
  const busy = save.isPending
  return (
    <form className={editing ? 'rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3' : 'card p-4 space-y-3'} noValidate onSubmit={submit}
      data-testid={editing ? `chat-edit-${channel.id}` : 'chat-form'} aria-label={editing ? `Edit ${channel.name}` : 'Add a Slack or Teams channel'}>
      <div className="grid gap-3 md:grid-cols-[1fr_1fr_2fr]">
        <div><label className="label" htmlFor={`${p}-kind`}>App</label>
          {editing ? <p id={`${p}-kind`} className="py-2 text-sm">{chatKindLabel(form.kind)}</p> : (
            <select id={`${p}-kind`} className="input" value={form.kind} disabled={busy} onChange={(e) => set('kind', e.target.value)} {...errProps(`${p}-kind`, errors.kind)}>
              {CHAT_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          )}
          <FieldError id={`${p}-kind-error`} text={errors.kind} /></div>
        <div><label className="label label-req" htmlFor={`${p}-name`}>Name</label>
          <input id={`${p}-name`} className="input" maxLength={100} placeholder="e.g. #hr-alerts" value={form.name} disabled={busy}
            onChange={(e) => set('name', e.target.value)} {...errProps(`${p}-name`, errors.name)} />
          <FieldError id={`${p}-name-error`} text={errors.name} /></div>
        <div className="min-w-0"><label className={`label ${editing ? '' : 'label-req'}`} htmlFor={`${p}-url`}>{editing ? 'New address (leave empty to keep it)' : 'Address'}</label>
          <input id={`${p}-url`} type="url" inputMode="url" className="input font-mono" dir="ltr" maxLength={600} disabled={busy} value={form.url}
            placeholder={form.kind === 'slack' ? 'https://hooks.slack.com/services/…' : 'https://…'}
            onChange={(e) => set('url', e.target.value)} {...errProps(`${p}-url`, errors.url)} />
          <FieldError id={`${p}-url-error`} text={errors.url} /></div>
      </div>
      <p className="text-xs text-slate-500" data-testid={`${p}-help`}>{CHAT_HELP[form.kind]}</p>
      <fieldset {...errProps(`${p}-events`, errors.events)}>
        <legend className="label label-req">Post when</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {events.length === 0 && <span className="text-sm text-slate-400">Loading events…</span>}
          {events.map((ev) => (
            <label key={ev.event} htmlFor={`${p}-event-${ev.event}`} className="flex items-center gap-1.5 text-sm">
              <input id={`${p}-event-${ev.event}`} type="checkbox" disabled={busy} checked={form.events.includes(ev.event)} onChange={() => toggleEvent(ev.event)} /> {ev.label}
            </label>
          ))}
        </div>
        <FieldError id={`${p}-events-error`} text={errors.events} />
      </fieldset>
      {editing && (
        <label className="flex items-center gap-1.5 text-sm">
          <input type="checkbox" checked={form.is_active} disabled={busy} onChange={(e) => set('is_active', e.target.checked)} /> Active
        </label>
      )}
      <FormError text={error} testid={`${p}-error`} />
      <div className="flex justify-end gap-2">
        {editing && <button type="button" className="btn-secondary" disabled={busy} onClick={onDone}><X size={15} /> Cancel</button>}
        <button className="btn-primary" disabled={busy}>
          {busy ? <Loader2 size={15} className="animate-spin" /> : editing ? <Save size={15} /> : <Plus size={15} />} {busy ? 'Saving…' : editing ? 'Save' : 'Add Channel'}
        </button>
      </div>
    </form>
  )
}

function ChannelRow({ channel, events, eventLabel }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState('')
  const refresh = () => qc.invalidateQueries({ queryKey: ['int-chat-channels'] })
  const toggle = useMutation({
    mutationFn: (is_active) => api.put(`/api/integrations/chat-channels/${channel.id}`, { is_active }).then((r) => r.data),
    onSuccess: (c) => { setError(''); refresh(); toast.success(`${c.name} ${c.is_active ? 'switched on' : 'switched off'}`) },
    onError: (e) => setError(errorText(e, 'Could not switch the channel')),
  })
  const test = useMutation({
    mutationFn: () => api.post(`/api/integrations/chat-channels/${channel.id}/test`).then((r) => r.data),
    onSuccess: (r) => {
      refresh()
      if (r.ok) toast.success(`Test sent (${r.status})`)
      else toast.error(`Test failed: ${r.status}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not send the test')),
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/integrations/chat-channels/${channel.id}`),
    onSuccess: () => { refresh(); toast.success(`Channel ${channel.name} deleted`) },
    onError: (e) => { setConfirming(false); setError(errorText(e, 'Could not delete the channel')) },
  })
  return (
    <div className="p-4 space-y-2 text-sm" data-testid={`chat-${channel.id}`}>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex-1 min-w-0 sm:min-w-[220px]">
          <p className={`font-medium flex items-center gap-1.5 [overflow-wrap:anywhere] ${channel.is_active ? 'text-slate-900' : 'text-slate-400'}`}>
            <MessageSquare size={14} className="shrink-0 text-brand-600" aria-hidden="true" />
            <span className="px-1.5 py-0.5 rounded text-xs font-medium bg-slate-100 text-slate-600">{chatKindLabel(channel.kind)}</span>
            {channel.name}
          </p>
          <p className="font-mono text-xs text-slate-500 [overflow-wrap:anywhere]" dir="ltr">{channel.url}</p>
        </div>
        <label className="flex items-center gap-1.5 text-sm">
          <input type="checkbox" aria-label={`Active ${channel.name}`} checked={channel.is_active} disabled={toggle.isPending} onChange={(e) => toggle.mutate(e.target.checked)} /> Active
        </label>
        <button type="button" className="btn-secondary text-xs" aria-label={`Send a test to ${channel.name}`} disabled={test.isPending} onClick={() => test.mutate()}>
          {test.isPending ? <Loader2 size={13} className="animate-spin" /> : <Send size={13} />} Send a Test</button>
        <button type="button" className="btn-secondary text-xs" aria-expanded={editing} aria-label={`Edit ${channel.name}`} onClick={() => setEditing((v) => !v)}>
          <Pencil size={13} /> Edit</button>
        {confirming ? (
          <span className="inline-flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-600">Delete this channel?</span>
            <button type="button" className="btn-secondary text-xs text-red-600" disabled={del.isPending} onClick={() => del.mutate()}>
              {del.isPending ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} Yes, Delete</button>
            <button type="button" className="btn-secondary text-xs" onClick={() => setConfirming(false)}>Cancel</button>
          </span>
        ) : (
          <button type="button" className="btn-secondary text-xs" aria-label={`Delete ${channel.name}`} onClick={() => setConfirming(true)}><Trash2 size={13} /> Delete</button>
        )}
      </div>
      <p className="text-xs text-slate-500">
        Posts {channel.events.length} event{channel.events.length === 1 ? '' : 's'}: {channel.events.map(eventLabel).join(', ') || '—'}
        {' · '}Last sent: {channel.last_sent_at ? `${when(channel.last_sent_at)}${channel.last_status ? ` (${channel.last_status})` : ''}` : 'none yet'}
        {channel.failures > 0 && <span className="text-red-600"> · {channel.failures} failed in a row</span>}
      </p>
      <FormError text={error} testid={`chat-error-${channel.id}`} />
      {editing && <ChannelForm channel={channel} events={events} onDone={() => setEditing(false)} />}
    </div>
  )
}

function ChatChannels() {
  const { data: events = [] } = useQuery({ queryKey: ['int-webhook-events'], queryFn: () => api.get('/api/integrations/webhook-events').then((r) => r.data) })
  const { data: channels = [], isLoading, error } = useQuery({ queryKey: ['int-chat-channels'], queryFn: () => api.get('/api/integrations/chat-channels').then((r) => r.data) })
  const eventLabel = (ev) => events.find((x) => x.event === ev)?.label || ev
  return (
    <div className="space-y-4" data-testid="chat-channels">
      <p className="text-sm text-slate-500">Post a short message to a Slack or Microsoft Teams channel when something happens in HRMS.</p>
      <p className="flex items-start gap-1.5 text-sm text-slate-600"><ShieldCheck size={15} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
        Messages carry names, dates and counts only — never reasons, pay or personal details.</p>
      <ChannelForm events={events} />
      {isLoading ? <LoadingSpinner /> : error ? <FormError text={errorText(error, 'Could not load the channels')} testid="chat-load-error" /> : (
        <div className="card divide-y divide-slate-100" data-testid="chat-list">
          {channels.length === 0 && <EmptyState compact icon={MessageSquare} title="No Channels Yet" text="Add a Slack or Teams channel above; it shows here." />}
          {channels.map((c) => <ChannelRow key={c.id} channel={c} events={events} eventLabel={eventLabel} />)}
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────── Roadmap 28 P: post the payroll journal straight into Zoho Books, QuickBooks or Tally */
const APP_KINDS = [['zoho_books', 'Zoho Books'], ['quickbooks', 'QuickBooks Online'], ['xero', 'Xero'], ['tally', 'Tally Prime']]
const DATA_CENTRES = [['in', 'India (zoho.in)'], ['com', 'United States (zoho.com)'], ['eu', 'Europe (zoho.eu)'], ['ae', 'UAE (zoho.ae)'],
  ['sa', 'Saudi Arabia (zoho.sa)'], ['com.au', 'Australia (zoho.com.au)'], ['uk', 'United Kingdom (zoho.uk)'], ['jp', 'Japan (zoho.jp)'], ['ca', 'Canada (zohocloud.ca)']]
const APP_HELP = {
  zoho_books: "Register a Server-based app at api-console.zoho.com (or your data centre's console). Its redirect address must be the one shown after saving.",
  quickbooks: 'Create an app at developer.intuit.com with the Accounting scope; add the redirect address shown after saving.',
  xero: 'Create a Web app at developer.xero.com (My Apps) and add the redirect address shown after saving. The sign-in asks for: offline_access, accounting.settings.read, accounting.contacts, accounting.invoices, accounting.manualjournals.',
  tally: 'Tally must be open with its port on (F1 Help → Settings → Connectivity: TallyPrime acts as Server, port 9000), on a computer this server can reach (the same office network or a tunnel). Otherwise download the Tally XML from the Accounting tab.',
}
const APP_FIELDS = ['kind', 'name', 'entity_id', 'client_id', 'client_secret', 'data_centre', 'organization_id', 'sandbox', 'tally_url', 'tally_company', 'tenant_id']
const appKindLabel = (k) => APP_KINDS.find(([x]) => x === k)?.[1] || k
const signsIn = (k) => k !== 'tally'
const signInLabel = (k) => (k === 'zoho_books' ? 'Sign in to Zoho' : k === 'xero' ? 'Sign in to Xero' : 'Sign in to QuickBooks')
const RUN_TONE = { posted: 'bg-green-100 text-green-700', replaced: 'bg-slate-100 text-slate-600', error: 'bg-red-100 text-red-700' }
const RUN_LABEL = { posted: 'Posted', replaced: 'Replaced', error: 'Failed' }
const useEntities = () => useQuery({ queryKey: ['org-entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
const monthOf = (r) => `${String(r.month).padStart(2, '0')}/${r.year}`

/* The address to register in the app, from /connect */
function RedirectNote({ app }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['int-app-redirect', app.id], retry: false, refetchOnWindowFocus: false, staleTime: 5 * 60_000,
    queryFn: () => api.post(`/api/integrations/apps/${app.id}/connect`).then((r) => r.data),
  })
  if (isLoading) return <p className="text-xs text-slate-400">Loading the redirect address…</p>
  if (error) return <FormError text={errorText(error, 'Could not get the redirect address')} testid={`app-redirect-error-${app.id}`} />
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600" data-testid={`app-redirect-${app.id}`}>
      <span>Redirect address to register in {appKindLabel(app.kind)}:</span>
      <code className="rounded bg-white px-2 py-1 font-mono border border-slate-200 min-w-0 [overflow-wrap:anywhere]" dir="ltr">{data.redirect_uri}</code>
      <button type="button" className="btn-secondary text-xs" onClick={() => copyText(data.redirect_uri)}><Copy size={13} /> Copy</button>
    </div>
  )
}

function AppForm({ app, entities, onDone, onAdded }) {
  const qc = useQueryClient()
  const editing = !!app
  const p = editing ? `app-${app.id}` : 'app-new'
  const blank = { kind: 'zoho_books', name: '', entity_id: '', client_id: '', client_secret: '', data_centre: 'in', organization_id: '', sandbox: false, tally_url: '', tally_company: '' }
  const [form, setForm] = useState(() => (editing ? {
    kind: app.kind, name: app.name || '', entity_id: app.entity_id ? String(app.entity_id) : '', client_id: app.client_id || '', client_secret: '',
    data_centre: app.settings?.data_centre || 'in', organization_id: app.settings?.organization_id || '', sandbox: !!app.settings?.sandbox,
    tally_url: app.settings?.tally_url || '', tally_company: app.settings?.tally_company || '', tenant_id: app.settings?.tenant_id || '',
  } : blank))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((x) => ({ ...x, [k]: '' })) }
  const save = useMutation({
    mutationFn: (b) => (editing ? api.put(`/api/integrations/apps/${app.id}`, b) : api.post('/api/integrations/apps', b)).then((r) => r.data),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['int-apps'] })
      toast.success(editing ? `${a.name} saved` : `${a.name} added`)
      if (!editing) { setForm(blank); onAdded?.(a) }
      onDone?.()
    },
    onError: (e) => {
      const r = splitErrors(e, APP_FIELDS, 'Could not save the app')
      setErrors(r.fields)
      setError(r.text)
      focusFirstError()
    },
  })
  const k = form.kind
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (k === 'tally') {
      if (!/^https?:\/\/[A-Za-z0-9.-]+(:\d{1,5})?\/?$/.test(form.tally_url.trim())) errs.tally_url = "Tally's address and port, e.g. http://192.168.1.20:9000"
      if (form.tally_company.trim().length < 2) errs.tally_company = 'The company name exactly as in Tally'
    } else {
      if (!form.client_id.trim()) errs.client_id = 'The client id of the app you registered'
      if (!editing && !form.client_secret.trim()) errs.client_secret = 'The client secret of the app you registered'
    }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const b = { name: form.name.trim() || undefined, entity_id: form.entity_id ? Number(form.entity_id) : null }
    if (!editing) b.kind = k
    if (k === 'tally') Object.assign(b, { tally_url: form.tally_url.trim(), tally_company: form.tally_company.trim() })
    else {
      b.client_id = form.client_id.trim()
      if (form.client_secret.trim()) b.client_secret = form.client_secret.trim()
      if (k === 'zoho_books') Object.assign(b, { data_centre: form.data_centre, organization_id: form.organization_id.trim() })
      else if (k === 'quickbooks') b.sandbox = form.sandbox
      else if (k === 'xero' && form.tenant_id && form.tenant_id !== app?.settings?.tenant_id) b.tenant_id = form.tenant_id
    }
    save.mutate(b)
  }
  const busy = save.isPending
  const field = (key, label, props = {}) => (
    <div><label className="label" htmlFor={`${p}-${key}`}>{label}</label>
      <input id={`${p}-${key}`} className="input" disabled={busy} value={form[key]} onChange={(e) => set(key, e.target.value)} {...props} {...errProps(`${p}-${key}`, errors[key])} />
      <FieldError id={`${p}-${key}-error`} text={errors[key]} /></div>
  )
  return (
    <form className={editing ? 'rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3' : 'card p-4 space-y-3'} noValidate onSubmit={submit}
      data-testid={editing ? `app-edit-${app.id}` : 'app-form'} aria-label={editing ? `Edit ${app.name}` : 'Add an accounting app'}>
      {!editing && <h3 className="font-semibold text-slate-800">Add an App</h3>}
      <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 md:grid-cols-3">
        <div><label className="label" htmlFor={`${p}-kind`}>App</label>
          {editing ? <p id={`${p}-kind`} className="py-2 text-sm">{appKindLabel(k)}</p> : (
            <select id={`${p}-kind`} className="input" value={k} disabled={busy} onChange={(e) => set('kind', e.target.value)} {...errProps(`${p}-kind`, errors.kind)}>
              {APP_KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          )}
          <FieldError id={`${p}-kind-error`} text={errors.kind} /></div>
        {field('name', 'Name (optional)', { maxLength: 100, placeholder: appKindLabel(k) })}
        <div><label className="label" htmlFor={`${p}-entity_id`}>Company</label>
          <select id={`${p}-entity_id`} className="input" value={form.entity_id} disabled={busy} onChange={(e) => set('entity_id', e.target.value)} {...errProps(`${p}-entity_id`, errors.entity_id)}>
            <option value="">Any company</option>
            {entities.map((en) => <option key={en.id} value={en.id}>{en.name}</option>)}
          </select>
          <FieldError id={`${p}-entity_id-error`} text={errors.entity_id} /></div>
        {k === 'zoho_books' && (<>
          <div><label className="label" htmlFor={`${p}-data_centre`}>Data centre</label>
            <select id={`${p}-data_centre`} className="input" value={form.data_centre} disabled={busy} onChange={(e) => set('data_centre', e.target.value)} {...errProps(`${p}-data_centre`, errors.data_centre)}>
              {DATA_CENTRES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <FieldError id={`${p}-data_centre-error`} text={errors.data_centre} /></div>
          {field('organization_id', 'Organization ID', { inputMode: 'numeric', maxLength: 30, dir: 'ltr', placeholder: 'Zoho Books → Settings → Organization profile' })}
        </>)}
        {k !== 'tally' && (<>
          {field('client_id', 'Client ID', { maxLength: 200, dir: 'ltr', autoComplete: 'off', className: 'input font-mono' })}
          {field('client_secret', editing && app.has_secret ? 'New client secret (leave empty to keep it)' : 'Client secret',
            { type: 'password', maxLength: 300, dir: 'ltr', autoComplete: 'new-password', className: 'input font-mono' })}
        </>)}
        {k === 'quickbooks' && (
          <label className="flex items-center gap-1.5 text-sm self-end pb-2" htmlFor={`${p}-sandbox`}>
            <input id={`${p}-sandbox`} type="checkbox" checked={form.sandbox} disabled={busy} onChange={(e) => set('sandbox', e.target.checked)} /> Sandbox company (for a trial)
          </label>
        )}
        {k === 'xero' && editing && (app.settings?.tenants || []).length > 1 && (
          <div><label className="label" htmlFor={`${p}-tenant_id`}>Xero organisation</label>
            <select id={`${p}-tenant_id`} className="input" value={form.tenant_id} disabled={busy} onChange={(e) => set('tenant_id', e.target.value)} {...errProps(`${p}-tenant_id`, errors.tenant_id)}>
              {app.settings.tenants.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
            <FieldError id={`${p}-tenant_id-error`} text={errors.tenant_id} /></div>
        )}
        {k === 'tally' && (<>
          {field('tally_url', "Tally's address and port", { type: 'url', maxLength: 200, dir: 'ltr', placeholder: 'http://192.168.1.20:9000', className: 'input font-mono' })}
          {field('tally_company', 'Company name exactly as in Tally', { maxLength: 120 })}
        </>)}
      </div>
      <p className="text-xs text-slate-500" data-testid={`${p}-help`}>{APP_HELP[k]}</p>
      {editing && signsIn(k) && <RedirectNote app={app} />}
      <FormError text={error} testid={`${p}-error`} />
      <div className="flex justify-end gap-2">
        {editing && <button type="button" className="btn-secondary" disabled={busy} onClick={onDone}><X size={15} /> Cancel</button>}
        <button className="btn-primary" disabled={busy}>
          {busy ? <Loader2 size={15} className="animate-spin" /> : editing ? <Save size={15} /> : <Plus size={15} />} {busy ? 'Saving…' : editing ? 'Save' : 'Add App'}
        </button>
      </div>
    </form>
  )
}

function MapPanel({ app }) {
  const qc = useQueryClient()
  const { data, isLoading, error } = useQuery({ queryKey: ['int-app-map', app.id], queryFn: () => api.get(`/api/integrations/apps/${app.id}/map`).then((r) => r.data) })
  const accountsQ = useQuery({ queryKey: ['int-app-accounts', app.id], retry: false, refetchOnWindowFocus: false,
    queryFn: () => api.get(`/api/integrations/apps/${app.id}/accounts`).then((r) => r.data) })
  const accounts = accountsQ.data || []
  const [sel, setSel] = useState(null)
  const [find, setFind] = useState('')
  const [saveError, setSaveError] = useState('')
  useEffect(() => { if (data) setSel(Object.fromEntries(Object.keys(data.ledgers || {}).map((k) => [k, data.map?.[k]?.id ? String(data.map[k].id) : '']))) }, [data])
  const save = useMutation({
    mutationFn: (b) => api.put(`/api/integrations/apps/${app.id}/map`, b).then((r) => r.data),
    onSuccess: (r) => { setSaveError(''); qc.setQueryData(['int-app-map', app.id], (d) => ({ ...d, map: r.map })); toast.success('Accounts saved') },
    onError: (e) => setSaveError(errorText(e, 'Could not save the accounts')),
  })
  if (isLoading || (data && !sel)) return <LoadingSpinner />
  if (error) return <FormError text={errorText(error, 'Could not load the ledgers')} testid={`app-map-error-${app.id}`} />
  const keys = Object.keys(data.ledgers || {})
  const byId = Object.fromEntries(accounts.map((a) => [String(a.id), a]))
  const q = find.trim().toLowerCase()
  const shown = q ? accounts.filter((a) => `${a.name} ${a.code || ''} ${a.type || ''}`.toLowerCase().includes(q)) : accounts
  const accText = (a) => `${a.name}${a.code ? ` (${a.code})` : ''}${a.type ? ` · ${a.type}` : ''}`
  const unmapped = keys.filter((k) => !sel[k]).length
  const submit = (e) => {
    e.preventDefault()
    // A saved account their list no longer has keeps its saved name
    save.mutate({ map: Object.fromEntries(keys.map((k) => {
      const id = sel[k]
      if (!id) return [k, null]
      return [k, { id, name: byId[id]?.name || data.map?.[k]?.name || id }]
    })) })
  }
  return (
    <form className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid={`app-map-${app.id}`} onSubmit={submit}>
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[220px]">
          <h4 className="font-medium text-slate-800">Map Accounts</h4>
          <p className="text-xs text-slate-500">Pick the account in {appKindLabel(app.kind)} for each of our ledgers. {unmapped > 0 ? `${unmapped} not mapped yet.` : 'All mapped.'}</p>
        </div>
        <div><label className="label" htmlFor={`app-${app.id}-find`}>Find an account</label>
          <input id={`app-${app.id}-find`} type="search" className="input" placeholder="Name, code or type" value={find} onChange={(e) => setFind(e.target.value)} /></div>
      </div>
      {accountsQ.isLoading ? <p className="text-sm text-slate-400">Loading your accounts…</p>
        : accountsQ.error ? <FormError text={errorText(accountsQ.error, 'Could not load your accounts')} testid={`app-accounts-error-${app.id}`} /> : null}
      <div className="overflow-x-auto">
        <table className="w-full text-sm min-w-[560px]">
          <thead className="table-head"><tr>{['Our ledger', `Account in ${appKindLabel(app.kind)}`].map((h) => <th key={h} className="px-3 py-2 text-start font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {keys.map((k) => {
              const cur = sel[k]
              const opts = cur && !shown.some((a) => String(a.id) === cur) ? [byId[cur] || { id: cur, name: data.map?.[k]?.name || cur }, ...shown] : shown
              return (
                <tr key={k}>
                  <td className="px-3 py-2"><label htmlFor={`app-${app.id}-map-${k}`} className="font-medium text-slate-800">{data.ledgers[k]}</label>
                    {data.labels?.[k] && <span className="block text-xs text-slate-500">{data.labels[k]}</span>}</td>
                  <td className="px-3 py-2">
                    <select id={`app-${app.id}-map-${k}`} className="input" value={cur} disabled={save.isPending} onChange={(e) => setSel({ ...sel, [k]: e.target.value })}>
                      <option value="">Not mapped</option>
                      {opts.map((a) => <option key={a.id} value={String(a.id)}>{accText(a)}</option>)}
                    </select>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <FormError text={saveError} testid={`app-map-save-error-${app.id}`} />
      <div className="flex justify-end">
        <button className="btn-primary" disabled={save.isPending}>{save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {save.isPending ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  )
}

function PostPanel({ app, entities }) {
  const qc = useQueryClient()
  const companies = app.entity_id ? entities.filter((en) => en.id === app.entity_id) : entities.filter((en) => en.is_active !== false)
  const [entityId, setEntityId] = useState('')
  const [month, setMonth] = useState(lastMonth)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [canAgain, setCanAgain] = useState(false)
  useEffect(() => { if (!entityId && companies.length) setEntityId(String(companies[0].id)) }, [companies, entityId])
  const { data: runs = [], isLoading } = useQuery({ queryKey: ['int-app-runs', app.id], queryFn: () => api.get(`/api/integrations/apps/${app.id}/runs`).then((r) => r.data) })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['int-app-runs', app.id] }); qc.invalidateQueries({ queryKey: ['int-apps'] }) }
  const post = useMutation({
    mutationFn: (again) => {
      const [year, mon] = month.split('-').map(Number)
      return api.post(`/api/integrations/apps/${app.id}/post`, { entity_id: Number(entityId), year, month: mon, again }, { timeout: 120_000 }).then((r) => r.data)
    },
    onSuccess: (r) => { setResult(r); setError(''); setCanAgain(false); refresh() },
    onError: (e) => {
      const text = errorText(e, 'Could not post the journal')
      setResult(null)
      setError(text)
      setCanAgain(e?.response?.status === 409 && /already/i.test(text))
      refresh()
    },
  })
  const currencyOf = (id) => entities.find((en) => en.id === id)?.currency
  const companyName = (id) => entities.find((en) => en.id === id)?.name || '—'
  const ready = !!entityId && /^\d{4}-\d{2}$/.test(month || '')
  const busy = post.isPending
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid={`app-post-${app.id}`}>
      <div>
        <h4 className="font-medium text-slate-800">Post a Month</h4>
        <p className="text-xs text-slate-500">Sends the month's payroll journal (from the final payroll) to {appKindLabel(app.kind)}. Posting a month again replaces the earlier entry{app.kind === 'tally' ? ' once you have deleted it in Tally' : ''}.</p>
      </div>
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); if (ready) post.mutate(false) }}>
        <div className="w-full sm:w-auto sm:min-w-[200px]"><label className="label" htmlFor={`app-${app.id}-entity`}>Company</label>
          <select id={`app-${app.id}-entity`} className="input" value={entityId} disabled={busy} onChange={(e) => { setEntityId(e.target.value); setError(''); setCanAgain(false) }}>
            {!companies.length && <option value="">No companies</option>}
            {companies.map((en) => <option key={en.id} value={en.id}>{en.name}{en.currency ? ` (${en.currency})` : ''}</option>)}
          </select></div>
        <div><label className="label" htmlFor={`app-${app.id}-month`}>Month</label>
          <input id={`app-${app.id}-month`} type="month" className="input" value={month} disabled={busy} onChange={(e) => { setMonth(e.target.value); setError(''); setCanAgain(false) }} /></div>
        <button className="btn-primary" disabled={busy || !ready}>{busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />} {busy ? 'Posting…' : 'Post the Journal'}</button>
      </form>
      {app.kind === 'xero' && <ClaimBills app={app} entityId={entityId} month={month} ready={ready} currency={currencyOf(Number(entityId))} onDone={refresh} />}
      {result && (
        <p className="rounded-lg border border-green-200 bg-green-50 p-3 text-sm text-green-800 flex items-start gap-1.5" role="status" data-testid={`app-post-result-${app.id}`}>
          <CheckCircle2 size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>Posted {monthOf(result)}{result.their_ref ? <> as <span className="font-mono" dir="ltr">{result.their_ref}</span></> : null}: debit {money(result.totals?.debit || 0, currencyOf(result.entity_id))} = credit {money(result.totals?.credit || 0, currencyOf(result.entity_id))} ({result.totals?.lines ?? 0} lines).</span>
        </p>
      )}
      {error && (
        <div className="space-y-2">
          <FormError text={error} testid={`app-post-error-${app.id}`} />
          {canAgain && (
            <button type="button" className="btn-secondary text-xs" disabled={busy} onClick={() => post.mutate(true)}>
              {busy ? <Loader2 size={13} className="animate-spin" /> : <RotateCcw size={13} />} Post Again</button>
          )}
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-xs min-w-[720px]" data-testid={`app-runs-${app.id}`}>
          <thead className="table-head"><tr>
            {['Month', 'Company', 'Result', 'Reference'].map((h) => <th key={h} className="px-3 py-2 text-start font-medium">{h}</th>)}
            {['Debit', 'Credit'].map((h) => <th key={h} className="px-3 py-2 text-end font-medium">{h}</th>)}
            {['Error', 'When'].map((h) => <th key={h} className="px-3 py-2 text-start font-medium">{h}</th>)}
          </tr></thead>
          <tbody className="divide-y divide-slate-100">
            {isLoading && <tr><td colSpan={8} className="px-3 py-2 text-slate-400">Loading…</td></tr>}
            {!isLoading && runs.length === 0 && <tr><td colSpan={8} className="px-3 py-2 text-slate-400">Nothing posted yet.</td></tr>}
            {runs.map((r) => (
              <tr key={r.id}>
                <td className="px-3 py-2 whitespace-nowrap">{monthOf(r)}</td>
                <td className="px-3 py-2">{companyName(r.entity_id)}</td>
                <td className="px-3 py-2"><span className={`px-2 py-0.5 rounded-full font-medium ${RUN_TONE[r.status] || 'bg-slate-100 text-slate-600'}`}>{RUN_LABEL[r.status] || r.status}</span></td>
                <td className="px-3 py-2 font-mono" dir="ltr">{r.their_ref || '—'}</td>
                <td className="px-3 py-2 text-end tabular-nums">{r.totals ? money(r.totals.debit || 0, currencyOf(r.entity_id)) : ''}</td>
                <td className="px-3 py-2 text-end tabular-nums">{r.totals ? money(r.totals.credit || 0, currencyOf(r.entity_id)) : ''}</td>
                <td className="px-3 py-2 text-red-600 [overflow-wrap:anywhere]">{r.error || ''}</td>
                <td className="px-3 py-2 whitespace-nowrap">{when(r.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* 34 H: approved claims paid at once go to Xero as bills; the month's journal then leaves them out */
function ClaimBills({ app, entityId, month, ready, currency, onDone }) {
  const [year, mon] = (month || '').split('-').map(Number)
  const params = { entity_id: Number(entityId), year, month: mon }
  const list = useQuery({ queryKey: ['int-app-claims', app.id, entityId, month], enabled: ready, retry: false,
    queryFn: () => api.get(`/api/integrations/apps/${app.id}/claims`, { params }).then((r) => r.data) })
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const send = useMutation({
    mutationFn: () => api.post(`/api/integrations/apps/${app.id}/claims`, params, { timeout: 120_000 }).then((r) => r.data),
    onSuccess: (r) => { setError(''); setMsg(`Sent ${r.their_ref}: ${money(r.totals?.debit || 0, currency)}`); list.refetch(); onDone() },
    onError: (e) => { setMsg(''); setError(errorText(e, 'Could not send the claims')); list.refetch(); onDone() },
  })
  const claims = list.data || []
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" data-testid={`app-claims-${app.id}`}>
      <p className="text-xs text-slate-600">Approved claims paid at once (not with the salary) in this month: {list.isLoading ? '…' : claims.length} to send as bills (Xero purchase bills, one per claim, on the reimbursements account). Send them before posting the journal: the journal then leaves them out.</p>
      {claims.length > 0 && (
        <ul className="text-xs text-slate-600 list-disc ps-5">
          {claims.slice(0, 10).map((c) => <li key={c.id}>{c.employee}: {c.title} ({money(c.amount || 0, currency)})</li>)}
        </ul>
      )}
      {msg && <p className="text-xs text-green-700" role="status">{msg}</p>}
      <FormError text={error} testid={`app-claims-error-${app.id}`} />
      <button type="button" className="btn-secondary text-xs" disabled={!ready || send.isPending || !claims.length} onClick={() => send.mutate()}>
        {send.isPending ? <Loader2 size={13} className="animate-spin" /> : <Send size={13} />} Send Claims as Bills</button>
    </div>
  )
}

function AppRow({ app, entities }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [panel, setPanel] = useState(null)
  const [error, setError] = useState('')
  const refresh = () => qc.invalidateQueries({ queryKey: ['int-apps'] })
  const connect = useMutation({
    mutationFn: () => api.post(`/api/integrations/apps/${app.id}/connect`).then((r) => r.data),
    onSuccess: (r) => { setError(''); window.location.assign(r.url) },
    onError: (e) => setError(errorText(e, 'Could not start the sign-in')),
  })
  const disconnect = useMutation({
    mutationFn: () => api.post(`/api/integrations/apps/${app.id}/disconnect`).then((r) => r.data),
    onSuccess: (a) => { setError(''); setPanel(null); refresh(); toast.success(`${a.name} disconnected`) },
    onError: (e) => setError(errorText(e, 'Could not disconnect the app')),
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/integrations/apps/${app.id}`),
    onSuccess: () => { refresh(); toast.success(`${app.name} deleted`) },
    onError: (e) => { setConfirming(false); setError(errorText(e, 'Could not delete the app')) },
  })
  const company = app.entity_id ? entities.find((en) => en.id === app.entity_id)?.name || `Company ${app.entity_id}` : 'Any company'
  const oauth = signsIn(app.kind)
  const toggle = (name) => setPanel((x) => (x === name ? null : name))
  return (
    <div className="p-4 space-y-2 text-sm" data-testid={`app-${app.id}`}>
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex-1 min-w-0 sm:min-w-[220px]">
          <p className="font-medium flex flex-wrap items-center gap-1.5 text-slate-900 [overflow-wrap:anywhere]">
            <Landmark size={14} className="shrink-0 text-brand-600" aria-hidden="true" />
            <span className="px-1.5 py-0.5 rounded text-xs font-medium bg-slate-100 text-slate-600">{app.kind_label || appKindLabel(app.kind)}</span>
            {app.name}
            {app.connected
              ? <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-green-100 text-green-700" data-testid={`app-state-${app.id}`}>Connected</span>
              : <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800" data-testid={`app-state-${app.id}`}>Not connected</span>}
          </p>
          <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
            {company}
            {app.kind === 'tally' && app.settings?.tally_url ? <> · <span className="font-mono" dir="ltr">{app.settings.tally_url}</span> · {app.settings.tally_company}</> : null}
            {app.kind === 'xero' && app.settings?.tenant_name ? <> · <span data-testid={`app-tenant-${app.id}`}>{app.settings.tenant_name}</span></> : null}
            {' · '}Last posted: {app.last_sync_at ? when(app.last_sync_at) : 'never'}
          </p>
        </div>
        {oauth && (app.connected ? (
          <button type="button" className="btn-secondary text-xs" disabled={disconnect.isPending} onClick={() => disconnect.mutate()} aria-label={`Disconnect ${app.name}`}>
            {disconnect.isPending ? <Loader2 size={13} className="animate-spin" /> : <Unplug size={13} />} Disconnect</button>
        ) : (
          <button type="button" className="btn-primary text-xs" disabled={connect.isPending} onClick={() => connect.mutate()}>
            {connect.isPending ? <Loader2 size={13} className="animate-spin" /> : <LogIn size={13} />} {signInLabel(app.kind)}</button>
        ))}
        {oauth && app.connected && (
          <button type="button" className="btn-secondary text-xs" aria-expanded={panel === 'map'} onClick={() => toggle('map')}><BookOpenCheck size={13} /> Map Accounts</button>
        )}
        {app.connected && (
          <button type="button" className="btn-secondary text-xs" aria-expanded={panel === 'post'} onClick={() => toggle('post')}><Send size={13} /> Post a Month</button>
        )}
        <button type="button" className="btn-secondary text-xs" aria-expanded={editing} aria-label={`Edit ${app.name}`} onClick={() => setEditing((v) => !v)}><Pencil size={13} /> Edit</button>
        {confirming ? (
          <span className="inline-flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-600">Delete this app? Its account map and history go too.</span>
            <button type="button" className="btn-secondary text-xs text-red-600" disabled={del.isPending} onClick={() => del.mutate()}>
              {del.isPending ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} Yes, Delete</button>
            <button type="button" className="btn-secondary text-xs" onClick={() => setConfirming(false)}>Cancel</button>
          </span>
        ) : (
          <button type="button" className="btn-secondary text-xs" aria-label={`Delete ${app.name}`} onClick={() => setConfirming(true)}><Trash2 size={13} /> Delete</button>
        )}
      </div>
      {app.last_error && <p className="text-xs text-red-600 [overflow-wrap:anywhere]" data-testid={`app-last-error-${app.id}`}>{app.last_error}</p>}
      {app.kind === 'tally' && <p className="text-xs text-slate-500">Tally needs no account map: it uses the ledger names on the Accounting tab, so create those ledgers in Tally with the same names.</p>}
      <FormError text={error} testid={`app-error-${app.id}`} />
      {editing && <AppForm app={app} entities={entities} onDone={() => setEditing(false)} />}
      {panel === 'map' && <MapPanel app={app} />}
      {panel === 'post' && <PostPanel app={app} entities={entities} />}
    </div>
  )
}

function AccountingApps() {
  const [params, setParams] = useSearchParams()
  const { data: entities = [] } = useEntities()
  const { data: apps = [], isLoading, error } = useQuery({ queryKey: ['int-apps'], queryFn: () => api.get('/api/integrations/apps').then((r) => r.data) })
  const [signInError, setSignInError] = useState('')
  const [added, setAdded] = useState(null)
  // Back from the app's sign-in: say how it went, then tidy the address
  useEffect(() => {
    const got = params.get('connected')
    if (got == null) return
    if (got !== '0') toast.success('Connected', { id: 'app-connected' })
    else setSignInError(params.get('why') || 'The sign-in was not completed. Try again.')
    setParams({ tab: 'apps' }, { replace: true })
  }, [params, setParams])
  return (
    <div className="space-y-4" data-testid="accounting-apps">
      <p className="text-sm text-slate-500">Post each month's payroll journal straight into Zoho Books, QuickBooks Online, Xero or Tally Prime, instead of downloading the file and importing it by hand.</p>
      {signInError && (
        <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3" data-testid="app-signin-error">
          <div className="flex-1"><FormError text={`The sign-in did not finish: ${signInError}`} /></div>
          <button type="button" className="text-slate-500" aria-label="Dismiss" onClick={() => setSignInError('')}><X size={15} /></button>
        </div>
      )}
      <AppForm entities={entities} onAdded={(a) => setAdded(signsIn(a.kind) ? a : null)} />
      {added && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 p-4 space-y-2" data-testid="app-added">
          <p className="text-sm font-medium text-blue-900">{added.name} is saved. Add this redirect address to the app you registered, then sign in.</p>
          <RedirectNote app={added} />
          <div className="flex flex-wrap gap-2">
            <SignInButton app={added} />
            <button type="button" className="btn-secondary text-xs" onClick={() => setAdded(null)}><X size={13} /> Later</button>
          </div>
        </div>
      )}
      {isLoading ? <LoadingSpinner /> : error ? <FormError text={errorText(error, 'Could not load the apps')} testid="apps-load-error" /> : (
        <div className="card divide-y divide-slate-100" data-testid="apps-list">
          {apps.length === 0 && <EmptyState compact icon={Landmark} title="No Apps Yet" text="Add Zoho Books, QuickBooks, Xero or Tally above to post the journal straight in." />}
          {apps.map((a) => <AppRow key={a.id} app={a} entities={entities} />)}
        </div>
      )}
    </div>
  )
}

function SignInButton({ app }) {
  const [error, setError] = useState('')
  const connect = useMutation({
    mutationFn: () => api.post(`/api/integrations/apps/${app.id}/connect`).then((r) => r.data),
    onSuccess: (r) => window.location.assign(r.url),
    onError: (e) => setError(errorText(e, 'Could not start the sign-in')),
  })
  return (
    <span className="inline-flex flex-col gap-1">
      <button type="button" className="btn-primary text-xs" disabled={connect.isPending} onClick={() => connect.mutate()}>
        {connect.isPending ? <Loader2 size={13} className="animate-spin" /> : <LogIn size={13} />} {signInLabel(app.kind)}</button>
      <FormError text={error} />
    </span>
  )
}

/* Integrations (Phase 8 B): accounting export, read-only API keys for an ERP, and webhooks. HR only. */
export default function Integrations() {
  const [params, setParams] = useSearchParams()
  // webhooks and chat channels carry every entity's events: Group HR only
  const { data: scope } = useQuery({ queryKey: ['org-scope'], queryFn: () => api.get('/api/org/scope').then((r) => r.data) })
  const group = scope?.group_hr !== false
  const tabs = [['accounting', 'Accounting', BookOpenCheck], ['apps', 'Accounting Apps', Landmark], ['api-keys', 'API Keys', KeyRound],
    ...(group ? [['webhooks', 'Webhooks', Webhook], ['chat', 'Slack and Teams', MessageSquare]] : []),
    ['ai-apps', 'AI Apps', Bot], ['health', 'System Health', Activity]]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'accounting'
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><Plug size={22} className="text-brand-600" /> Integrations</h1>
        <p className="text-sm text-slate-500 mt-0.5">Send the payroll journal to Tally or your accounts system, let an ERP read HRMS data with a key, and tell other systems when something happens.</p>
      </div>
      <Tabs label="Integrations" value={tab} onChange={(key) => setParams({ tab: key })}
        tabs={tabs.map(([id, label, icon]) => ({ id, label, icon }))} />
      {tab === 'accounting' && <Accounting />}
      {tab === 'apps' && <AccountingApps />}
      {tab === 'api-keys' && <ApiKeys />}
      {tab === 'webhooks' && <Webhooks />}
      {tab === 'chat' && <ChatChannels />}
      {tab === 'ai-apps' && <AiAppsAdmin />}
      {tab === 'health' && <SystemHealth />}
    </div>
  )
}
