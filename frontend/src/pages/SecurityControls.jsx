import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { CheckCircle2, Download, Link2, PackagePlus, RefreshCw, ShieldAlert, ShieldCheck } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorText } from '../services/errors'
import { blobError, splitErrors } from '../components/expenseCommon'
import { FieldError, errProps } from '../components/journeyCommon'
import EmptyState from '../components/EmptyState'
import { checkField } from '../services/validate'
import { cssColor } from '../services/themeColors'

/* Roadmap 35 B1: /security/controls. Live ISO 27001 / SOC 2 checks, the tamper checks of the audit log and the
 * daily record, checks confirmed by hand, 90 days of history. Group HR edits; the auditor HR role reads. */

export const STATUS = {
  fail: { label: 'Fails', chip: 'bg-red-50 text-red-700 ring-red-200', color: '#ec4647' },
  warn: { label: 'Needs a look', chip: 'bg-amber-50 text-amber-800 ring-amber-200', color: '#f2a600', ink: '#b45309' },
  manual: { label: 'Confirm by hand', chip: 'bg-sky-50 text-sky-800 ring-sky-200', color: '#257de0' },
  pass: { label: 'Passes', chip: 'bg-emerald-50 text-emerald-700 ring-emerald-200', color: '#008a17' },
  na: { label: 'Not used', chip: 'bg-slate-100 text-slate-600 ring-slate-200', color: '#9ca3af', ink: '#6b7280' },
}
const ORDER = ['fail', 'warn', 'manual', 'pass', 'na']

export async function saveBlob(url, fallbackName, params) {
  try {
    const res = await api.get(url, { responseType: 'blob', params })
    const cd = String(res.headers?.['content-disposition'] || '')
    const name = cd.match(/filename="?([^";]+)"?/)?.[1] || fallbackName
    const href = URL.createObjectURL(new Blob([res.data]))
    const a = document.createElement('a')
    a.href = href; a.download = name
    document.body.appendChild(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(href), 1000)
  } catch (e) { toast.error(await blobError(e, 'Could not download the file')) }
}

export function Chip({ status }) {
  const s = STATUS[status] || STATUS.na
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${s.chip}`}>{s.label}</span>
}

function ChainBox({ name, chain, testid }) {
  const ok = chain?.intact
  return (
    <div className={`card p-3.5 flex items-start gap-3 ${ok ? '' : 'ring-2 ring-red-300'}`} data-testid={testid}>
      {ok ? <ShieldCheck className="w-5 h-5 text-emerald-600 shrink-0" aria-hidden="true" /> : <ShieldAlert className="w-5 h-5 text-red-600 shrink-0" aria-hidden="true" />}
      <div className="min-w-0">
        <p className="font-medium text-slate-900">{name}: {ok ? 'not changed' : 'changed'}</p>
        <p className="text-xs text-slate-500">
          {ok ? `${chain.days} day${chain.days === 1 ? '' : 's'} sealed${chain.first ? `, ${chain.first} to ${chain.last}` : ''}`
            : `From ${chain.broken_day}: ${chain.reason}`}
        </p>
      </div>
    </div>
  )
}

const at = (v) => (v ? new Date(v).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '–')

// §78 H: each audit row stores the previous row's hash and its own; Verify Now checks the rows since the last check
function RowChain() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['audit-row-chain'], queryFn: () => api.get('/api/security-controls/audit-chain').then((r) => r.data) })
  const verify = useMutation({
    mutationFn: (full) => api.get('/api/security-controls/audit-chain/verify', { params: full ? { full: true } : {} }).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(['audit-row-chain'], d)
      const c = d.last_check
      if (c?.ok) toast.success(`Chain intact: ${c.checked} row${c.checked === 1 ? '' : 's'} checked`)
      else toast.error(c?.bad ? `Row ${c.bad.id}: ${c.bad.text}` : 'The chain is not intact')
    },
    onError: (e) => toast.error(errorText(e, 'Could not verify the chain')),
  })
  if (q.isLoading) return <div className="card p-3.5 h-24 animate-pulse motion-reduce:animate-none" aria-hidden="true" />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} compact fallback="Could not load the audit row chain" />
  const d = q.data
  const c = d.last_check
  const ok = !c || c.ok
  return (
    <section className={`card p-3.5 space-y-2 ${ok ? '' : 'ring-2 ring-red-300'}`} aria-labelledby="row-chain-title" data-testid="chain-rows">
      <div className="flex flex-wrap items-start gap-3">
        {ok ? <ShieldCheck className="w-5 h-5 text-emerald-600 shrink-0" aria-hidden="true" /> : <ShieldAlert className="w-5 h-5 text-red-600 shrink-0" aria-hidden="true" />}
        <div className="min-w-0 flex-1">
          <h2 id="row-chain-title" className="font-medium text-slate-900">Audit Row Chain: {!c ? 'Not Checked Yet' : c.ok ? 'Intact' : 'Not Intact'}</h2>
          <p className="text-xs text-slate-500" data-testid="chain-rows-status">
            {!c ? 'Each new audit row is chained to the one before it. The nightly job checks it; or check it now.'
              : c.ok ? `Last checked ${at(c.checked_at)}: ${c.checked} row${c.checked === 1 ? '' : 's'}${c.full ? ' (every row)' : ' since the check before'}.`
                : `Row ${c.bad?.id} (${c.bad?.action}, ${at(c.bad?.at)}): ${c.bad?.text}. Found ${at(c.checked_at)}.`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary inline-flex items-center gap-1.5" disabled={verify.isPending} onClick={() => verify.mutate(false)} data-testid="chain-rows-verify">
            <RefreshCw className={`w-4 h-4 ${verify.isPending && !verify.variables ? 'animate-spin motion-reduce:animate-none' : ''}`} aria-hidden="true" />Verify Now</button>
          <button type="button" className="btn-secondary" disabled={verify.isPending} onClick={() => verify.mutate(true)} data-testid="chain-rows-verify-all">
            {verify.isPending && verify.variables ? 'Checking Every Row…' : 'Verify Every Row'}</button>
        </div>
      </div>
      <dl className="grid gap-x-4 gap-y-1 text-xs sm:grid-cols-[auto_1fr]">
        <dt className="text-slate-500">Newest row</dt>
        <dd className="min-w-0 text-slate-700" data-testid="chain-rows-head">
          {d.head ? <>#{d.head.id}, {at(d.head.at)} · <code className="font-mono break-all" title={d.head.hash}>{d.head.hash.slice(0, 16)}…</code></> : 'No chained row yet'}
        </dd>
        <dt className="text-slate-500">Chain began</dt>
        <dd className="text-slate-700">{d.started ? `#${d.started.id}, ${at(d.started.at)}` : d.trim_count ? 'Its first rows were trimmed after 7 years' : '–'}</dd>
        {d.trim_count > 0 && <>
          <dt className="text-slate-500">Trims</dt>
          <dd className="text-slate-700">{d.trim_count} recorded; latest: {d.trims[0].rows} rows before {at(d.trims[0].before)}</dd>
        </>}
        {c?.unchained?.length > 0 && <>
          <dt className="text-slate-500">Not chained</dt>
          <dd className="text-amber-800" data-testid="chain-rows-unchained">Row{c.unchained.length === 1 ? '' : 's'} {c.unchained.map((i) => `#${i}`).join(', ')}: written while the chain was busy (reported)</dd>
        </>}
      </dl>
    </section>
  )
}

function AttestForm({ check, text, onDone }) {
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const id = `at-${check.key}`
  const save = useMutation({
    mutationFn: () => api.post(`/api/security-controls/attest/${check.attest}`, { note }).then((r) => r.data),
    onSuccess: () => { toast.success('Confirmed'); setNote(''); onDone() },
    onError: (e) => {
      const x = splitErrors(e, ['note'], 'Could not confirm the check')
      setErr(x.fields.note || x.text)
      toast.error(x.toast)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const m = checkField(note, { required: true, requiredText: 'Say how you checked', min: 5, max: 500 })
    if (m) { setErr(m); document.getElementById(id)?.focus(); return }
    setErr('')
    save.mutate()
  }
  return (
    <form className="mt-2 flex flex-wrap items-start gap-2" onSubmit={submit} noValidate>
      <div className="flex-1 min-w-[min(16rem,100%)]">
        <label className="label label-req" htmlFor={id}>I confirm: {text}. How did you check?</label>
        <input id={id} className="input" value={note} maxLength={500} onChange={(e) => { setNote(e.target.value); setErr('') }}
          placeholder="e.g. Saw last night's copy on the Mumbai NAS, restored one file" {...errProps(id, err)} />
        <FieldError id={`${id}-error`} text={err} />
      </div>
      <button className="btn-primary sm:mt-6" disabled={save.isPending} data-testid={`attest-${check.key}`}>{save.isPending ? 'Saving…' : 'Confirm'}</button>
    </form>
  )
}

function CheckRow({ c, canEdit, attestText, onDone }) {
  const [open, setOpen] = useState(false)
  return (
    <li className="py-3" data-testid={`check-${c.key}`} data-status={c.status}>
      <div className="flex flex-wrap items-start gap-3">
        <div className="w-28 shrink-0"><Chip status={c.status} /></div>
        <div className="min-w-0 flex-1">
          <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{c.title}</p>
          <p className="text-sm text-slate-700 [overflow-wrap:anywhere]">{c.value}</p>
          {c.evidence && <p className="text-xs text-slate-500 mt-0.5 [overflow-wrap:anywhere]">{c.evidence}</p>}
          <p className="text-xs text-slate-400 mt-0.5">ISO 27001 {c.iso} · SOC 2 {c.soc2}</p>
        </div>
        <div className="flex flex-wrap gap-2 shrink-0">
          {c.attest && canEdit && <button type="button" className="btn-secondary text-xs" onClick={() => setOpen((v) => !v)}>{open ? 'Close' : 'Confirm'}</button>}
          {c.link && <Link to={c.link} className="btn-secondary text-xs inline-flex items-center gap-1"><Link2 className="w-3.5 h-3.5" aria-hidden="true" />Open</Link>}
        </div>
      </div>
      {open && <AttestForm check={c} text={attestText} onDone={() => { setOpen(false); onDone() }} />}
    </li>
  )
}

function History({ rows }) {
  if (!rows?.length) return <p className="text-sm text-slate-500">The first daily record is made tonight (or press Record Now).</p>
  const axis = { fontSize: 11, fill: cssColor('--slate-500') }
  return (
    <div style={{ height: 220 }} data-testid="controls-history">
      <ResponsiveContainer>
        <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={cssColor('--slate-200')} />
          <XAxis dataKey="day" tick={axis} tickFormatter={(d) => d.slice(5)} minTickGap={16} />
          <YAxis tick={axis} allowDecimals={false} />
          <Tooltip />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {['fail', 'warn', 'manual', 'pass'].map((k) => (
            <Bar key={k} dataKey={k} stackId="s" name={STATUS[k].label} fill={STATUS[k].color} isAnimationActive={false} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

function StarterPack({ canEdit, onDone }) {
  const st = useQuery({ queryKey: ['security-pack'], queryFn: () => api.get('/api/security-controls/starter-pack').then((r) => r.data) })
  const add = useMutation({
    mutationFn: () => api.post('/api/security-controls/starter-pack').then((r) => r.data),
    onSuccess: (d) => { toast.success(`Added ${d.policies} policies${d.course ? ', the course' : ''}${d.risks ? `, ${d.risks} risks` : ''}`); st.refetch(); onDone() },
    onError: (e) => toast.error(errorText(e, 'Could not add the starter pack')),
  })
  const s = st.data
  if (!s || (s.policies >= s.policies_total && s.course && s.risks)) return null
  return (
    <div className="card p-4 flex flex-wrap items-center gap-3" data-testid="starter-pack">
      <PackagePlus className="w-5 h-5 text-sky-700" aria-hidden="true" />
      <div className="flex-1 min-w-[14rem]">
        <p className="font-medium text-slate-900">Starter Pack</p>
        <p className="text-sm text-slate-600">The 12 security policies as drafts (HR access only, signed again every year), the yearly security
          awareness course for people with HR access, and a starter risk register. Edit the policies' &lt;placeholders&gt; before you publish them.</p>
      </div>
      {canEdit && <button type="button" className="btn-primary" disabled={add.isPending} onClick={() => add.mutate()} data-testid="starter-pack-add">{add.isPending ? 'Adding…' : 'Add the Starter Pack'}</button>}
    </div>
  )
}

export default function SecurityControls() {
  const qc = useQueryClient()
  const [show, setShow] = useState('open')
  const q = useQuery({ queryKey: ['security-controls'], queryFn: () => api.get('/api/security-controls').then((r) => r.data) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['security-controls'] })
  const snap = useMutation({
    mutationFn: () => api.post('/api/security-controls/snapshot').then((r) => r.data),
    onSuccess: (d) => { toast.success(`Recorded ${d.day}`); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not make the record')),
  })
  const groups = useMemo(() => {
    const d = q.data
    if (!d) return []
    const rows = d.checks.filter((c) => show === 'all' || (show === 'open' ? !['pass', 'na'].includes(c.status) : c.status === show))
    return Object.entries(d.areas).map(([k, label]) => ({
      key: k, label,
      rows: rows.filter((c) => c.area === k).sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status)),
    })).filter((g) => g.rows.length)
  }, [q.data, show])

  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const d = q.data
  const n = d.counts
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex-1 min-w-[16rem]">
          <h1 className="text-2xl font-semibold text-slate-900">Security Controls</h1>
          <p className="text-sm text-slate-500">Checked live against ISO 27001 and SOC 2. A record is sealed every night; auditors read it from here
            or the evidence pack. The certificate itself comes from an accredited auditor.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/security/registers" className="btn-secondary">Registers</Link>
          <button type="button" className="btn-secondary inline-flex items-center gap-1.5" onClick={() => saveBlob('/api/security-controls/record.csv', 'controls.csv')} data-testid="controls-csv">
            <Download className="w-4 h-4" aria-hidden="true" />Daily Record</button>
          {d.can_edit && <button type="button" className="btn-secondary inline-flex items-center gap-1.5" disabled={snap.isPending} onClick={() => snap.mutate()} data-testid="controls-snapshot">
            <RefreshCw className={`w-4 h-4 ${snap.isPending ? 'animate-spin' : ''}`} aria-hidden="true" />Record Now</button>}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="controls-counts">
        {['fail', 'warn', 'manual', 'pass'].map((k) => (
          <button key={k} type="button" onClick={() => setShow(show === k ? 'open' : k)}
            className={`card p-3.5 text-start ${show === k ? 'ring-2 ring-sky-400' : ''}`} aria-pressed={show === k}>
            <p className="text-2xl font-semibold" style={{ color: STATUS[k].ink || STATUS[k].color }}>{n[k]}</p>
            <p className="text-sm text-slate-600">{STATUS[k].label}</p>
          </button>
        ))}
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <ChainBox name="Audit log" chain={d.audit_chain} testid="chain-audit" />
        <ChainBox name="Daily controls record" chain={d.snapshot_chain} testid="chain-snapshots" />
      </div>

      <RowChain />

      <StarterPack canEdit={d.can_edit} onDone={refresh} />

      <div className="card p-4">
        <div className="flex flex-wrap items-center gap-2 mb-1">
          <h2 className="font-semibold text-slate-900 flex-1">Checks</h2>
          <label className="sr-only" htmlFor="ctl-show">Show</label>
          <select id="ctl-show" className="input w-auto" value={show} onChange={(e) => setShow(e.target.value)}>
            <option value="open">To do (not passing)</option>
            <option value="all">All</option>
            {ORDER.map((k) => <option key={k} value={k}>{STATUS[k].label}</option>)}
          </select>
        </div>
        {!groups.length && <EmptyState icon={CheckCircle2} title="Nothing to Do" text={show === 'open' ? 'Every check passes or is not used.' : 'No checks match this filter.'} compact testid="controls-empty" />}
        {groups.map((g) => (
          <section key={g.key} className="mt-3" aria-labelledby={`area-${g.key}`}>
            <h3 id={`area-${g.key}`} className="text-xs font-semibold uppercase tracking-wide text-slate-500">{g.label}</h3>
            <ul className="divide-y divide-slate-100">
              {g.rows.map((c) => <CheckRow key={c.key} c={c} canEdit={d.can_edit} attestText={d.attest[c.attest]} onDone={refresh} />)}
            </ul>
          </section>
        ))}
      </div>

      <div className="card p-4">
        <h2 className="font-semibold text-slate-900 mb-2">Last 90 Days</h2>
        <History rows={d.history} />
      </div>
    </div>
  )
}
