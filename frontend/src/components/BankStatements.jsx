import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Upload, Loader2, RefreshCw, Link2, Unlink, Ban, Undo2, Search, Landmark, Columns3, Check, RotateCcw } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { errorCode, errorText } from '../services/errors'
import { checkField, focusFirstError, invalidProps } from '../services/validate'
import { plural } from '../services/plural'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import EmptyState from './EmptyState'
import { Modal } from './salaryCommon'
import { FormError, splitErrors } from './expenseCommon'
import { fmtWhen } from './journeyCommon'
import { dateText } from './taxCommon'
import { Field } from './hiringCommon'
import { useDebounced } from './EmployeePick'

/* §78 B: Payroll → Payouts → Bank Statements. The paying account's statement is read (bank CSV / Excel, MT940,
 * camt.053); each debit is matched to a payment line or a whole batch, credits that look like a returned salary are
 * flagged; pay HR matches by hand, unmatches or sets an entry aside with a note. */

const th = 'px-3 py-2 text-start font-medium'
const td = 'px-3 py-2 align-top'
const num = 'px-3 py-2 align-top text-end tabular-nums whitespace-nowrap'
const STATES = [['unmatched', 'Unmatched'], ['matched', 'Matched'], ['returns', 'Possible Returns'], ['ignored', 'Not Payroll'], ['all', 'All']]
const KIND = {
  none: ['Unmatched', 'bg-amber-50 text-amber-800'], line: ['Payment Line', 'bg-emerald-50 text-emerald-700'],
  batch: ['Whole Batch', 'bg-emerald-50 text-emerald-700'], return: ['Possible Return', 'bg-red-50 text-red-700'],
  ignored: ['Not Payroll', 'bg-slate-100 text-slate-600'],
}
const FORMAT = { csv: 'CSV', xlsx: 'Excel', mt940: 'MT940', camt053: 'camt.053' }
const CHANGED = { sent: 'Batch marked sent', paid: 'Line marked paid', returned: 'Return confirmed: paid again in a new batch' }
const FIELDS = [
  ['date', 'Date', true], ['value_date', 'Value Date'], ['narration', 'Narration'], ['reference', 'Reference / UTR'],
  ['debit', 'Debit (Withdrawal)'], ['credit', 'Credit (Deposit)'], ['amount', 'Amount (One Column)'],
  ['dr_cr', 'Debit / Credit Marker'], ['balance', 'Balance'],
]
const short = (sha) => (sha ? `${sha.slice(0, 12)}…` : '')
const KEYS = [['bank-statements'], ['bank-entries'], ['payout-batches'], ['payout-batch'], ['payout-recon']]

function Chip({ kind, testid }) {
  const [label, tone] = KIND[kind] || [kind, 'bg-slate-100 text-slate-600']
  return <span className={`chip ${tone}`} data-testid={testid}>{label}</span>
}

export default function BankStatements({ companies = [] }) {
  const qc = useQueryClient()
  const [picked, setPicked] = useState('')
  const entityId = picked || (companies[0] ? String(companies[0].id) : '')
  const params = entityId ? { entity_id: Number(entityId) } : {}
  const [state, setState] = useState('unmatched')
  const [direction, setDirection] = useState('')
  const [search, setSearch] = useState('')
  const q = useDebounced(search.trim())
  const [statementId, setStatementId] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [mapping, setMapping] = useState(null)              // the file's header cells, when the columns were not found
  const [matching, setMatching] = useState(null)
  const [noting, setNoting] = useState(null)                // {entry, action}
  const last = useRef(null)
  const refresh = () => KEYS.forEach((k) => qc.invalidateQueries({ queryKey: k }))

  const statements = useQuery({
    queryKey: ['bank-statements', entityId],
    queryFn: () => api.get('/api/payouts/statements', { params }).then((r) => r.data),
  })
  const entryParams = { ...(statementId ? { statement_id: statementId } : params), ...(state !== 'all' ? { state } : {}),
    ...(direction ? { direction } : {}), ...(q ? { q } : {}) }
  const entries = useQuery({
    queryKey: ['bank-entries', entityId, entryParams],
    queryFn: () => api.get('/api/payouts/statements/entries', { params: entryParams }).then((r) => r.data),
  })
  const upload = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file)
      if (entityId) fd.append('entity_id', entityId)
      return api.post('/api/payouts/statements', fd).then((r) => r.data)
    },
    onSuccess: (r) => {
      setResult(r)
      setMapping(null)
      refresh()
      toast.success(`Statement read: ${plural(r.statement.added, 'new entry', 'new entries')}, ${r.counts.lines + r.counts.batches} matched`)
    },
    onError: (e) => {
      if (errorCode(e) === 'statement_columns') {
        setMapping(e.response?.data?.detail?.headers || [])
        setError('')
      } else setError(errorText(e, 'Could not read the statement'))
    },
  })
  const rematch = useMutation({
    mutationFn: () => api.post('/api/payouts/statements/rematch', params).then((r) => r.data),
    onSuccess: (r) => { refresh(); toast.success(`${plural(r.checked, 'open entry', 'open entries')} checked: ${r.lines + r.batches} matched, ${r.returns} possible return${r.returns === 1 ? '' : 's'}`) },
    onError: (e) => setError(errorText(e, 'Could not match again')),
  })
  const pick = (file) => { last.current = file; setError(''); setResult(null); upload.mutate(file) }
  const busy = upload.isPending || rematch.isPending
  const shownStatement = (statements.data || []).find((s) => s.id === statementId)

  return (
    <div className="space-y-5" data-testid="bank-statements">
      <div className="card p-5 space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-0 basis-72">
            <h3 className="font-semibold text-slate-900 flex items-center gap-1.5"><Landmark size={16} aria-hidden="true" /> Bank Statements</h3>
            <p className="text-xs text-slate-500">The paying account's statement, as the bank exports it: CSV or Excel, MT940 or camt.053 (the format is found by itself). Each debit is matched to a payment line or a whole batch; the same file is read once.</p>
          </div>
          {companies.length > 1 && (
            <div><label className="label" htmlFor="bs-entity">Company</label>
              <select id="bs-entity" className="input" value={entityId} onChange={(e) => { setPicked(e.target.value); setStatementId(null); setResult(null); setMapping(null) }} disabled={busy}>
                {companies.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></div>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <label className={`btn-primary cursor-pointer focus-within:ring-2 focus-within:ring-brand-500/40 ${busy ? 'opacity-60 pointer-events-none' : ''}`} data-testid="bank-upload">
            {upload.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} {upload.isPending ? 'Reading…' : 'Upload Statement'}
            <input type="file" className="sr-only" accept=".csv,.xlsx,.xlsm,.sta,.mt940,.940,.txt,.xml" disabled={busy}
              onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) pick(f) }} />
          </label>
          <button type="button" className="btn-secondary" onClick={() => { setError(''); rematch.mutate() }} disabled={busy} data-testid="bank-rematch">
            {rematch.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <RefreshCw size={15} aria-hidden="true" />} Match Again
          </button>
          <button type="button" className="btn-secondary" onClick={() => setMapping((m) => (m ? null : []))} aria-expanded={!!mapping} disabled={busy} data-testid="bank-columns-open">
            <Columns3 size={15} aria-hidden="true" /> Column Map
          </button>
        </div>
        {result && (
          <p className="rounded-lg border border-slate-200 p-3 text-sm text-slate-800" role="status" data-testid="bank-upload-result">
            {FORMAT[result.statement.format] || result.statement.format}: {plural(result.statement.added, 'new entry', 'new entries')}
            {result.statement.duplicates ? `, ${result.statement.duplicates} already read before` : ''} · {result.counts.lines} matched to lines
            · {result.counts.batches} to whole batches · {result.counts.paid} paid · {result.counts.sent} batch{result.counts.sent === 1 ? '' : 'es'} marked sent
            · {plural(result.counts.returns, 'possible return')}
          </p>
        )}
        {mapping && (
          <ColumnMap key={entityId} entityId={entityId} headers={mapping} onCancel={() => setMapping(null)}
            onSaved={() => { setMapping(null); if (last.current) upload.mutate(last.current) }} />
        )}
        <FormError text={error} testid="bank-error" />
      </div>

      <div className="card overflow-x-auto">
        <p className="px-4 pt-3 font-semibold text-slate-900">Statements Read</p>
        {statements.isLoading ? <LoadingSpinner /> : statements.isError ? (
          <div className="p-4"><LoadError compact error={statements.error} onRetry={statements.refetch} retrying={statements.isFetching} fallback="Could not load the statements" /></div>
        ) : !statements.data.length ? (
          <EmptyState compact icon={Landmark} title="No Statements Read Yet" testid="bank-statements-empty"
            text="Upload the paying account's statement after the bank pays a batch: its debits are matched to the batch's lines." />
        ) : (
          <table className="w-full text-sm min-w-[880px] mt-2" data-testid="bank-statement-list">
            <thead className="table-head"><tr>
              {['Read', 'File', 'Account', 'Period'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['Entries', 'Matched', 'Open Debits'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              <th className={th}>SHA-256</th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {statements.data.map((s) => (
                <tr key={s.id} className={`cursor-pointer hover:bg-slate-50 ${s.id === statementId ? 'bg-brand-50/50' : ''}`} onClick={() => setStatementId(s.id === statementId ? null : s.id)} data-testid={`bank-statement-${s.id}`}>
                  <td className={`${td} whitespace-nowrap text-xs text-slate-600`}>{fmtWhen(s.uploaded_at)}{s.uploaded_by && <span className="block text-slate-400">{s.uploaded_by}</span>}</td>
                  <td className={td}>
                    <button type="button" className="block max-w-[14rem] truncate font-medium text-brand-700 hover:underline text-start" title={s.file_name || ''}
                      aria-pressed={s.id === statementId} onClick={(e) => { e.stopPropagation(); setStatementId(s.id === statementId ? null : s.id) }}>{s.file_name || `Statement #${s.id}`}</button>
                    <span className="block text-xs text-slate-500">{FORMAT[s.format] || s.format}</span>
                  </td>
                  <td className={`${td} font-mono text-xs`} dir="ltr">{s.account || '—'}</td>
                  <td className={`${td} whitespace-nowrap text-xs`}>{s.period_from ? `${dateText(s.period_from)} – ${dateText(s.period_to)}` : '—'}</td>
                  <td className={num}>{s.added}{s.duplicates ? <span className="block text-xs text-slate-500">{s.duplicates} seen before</span> : null}</td>
                  <td className={num}>{s.now.matched}</td>
                  <td className={`${num} ${s.now.open_debits ? 'text-amber-800 font-medium' : ''}`}>{s.now.open_debits}</td>
                  <td className={`${td} font-mono text-xs`} dir="ltr" title={s.sha256}>{short(s.sha256)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card overflow-x-auto" data-testid="bank-entries-card">
        <div className="px-4 pt-3 flex flex-wrap items-end gap-3">
          <p className="font-semibold text-slate-900 flex-1 min-w-0 basis-48">Entries</p>
          <div><label className="label" htmlFor="bs-state">Show</label>
            <select id="bs-state" className="input" value={state} onChange={(e) => setState(e.target.value)} data-testid="bank-state">
              {STATES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
          <div><label className="label" htmlFor="bs-direction">Money</label>
            <select id="bs-direction" className="input" value={direction} onChange={(e) => setDirection(e.target.value)} data-testid="bank-direction">
              <option value="">Debits and Credits</option><option value="debit">Debits</option><option value="credit">Credits</option></select></div>
          <div className="min-w-[12rem]"><label className="label" htmlFor="bs-search">Search</label>
            <div className="relative">
              <Search size={14} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
              <input id="bs-search" type="search" className="input ps-8" maxLength={60} value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Narration or reference" data-testid="bank-search" />
            </div></div>
        </div>
        {shownStatement && (
          <p className="px-4 pt-2 text-xs text-slate-600 flex flex-wrap items-center gap-2" data-testid="bank-statement-filter">
            Only {shownStatement.file_name || `statement #${shownStatement.id}`}
            <button type="button" className="text-brand-700 hover:underline" onClick={() => setStatementId(null)}>Show All Statements</button>
          </p>
        )}
        {entries.isLoading ? <LoadingSpinner /> : entries.isError ? (
          <div className="p-4"><LoadError compact error={entries.error} onRetry={entries.refetch} retrying={entries.isFetching} fallback="Could not load the entries" /></div>
        ) : !entries.data.length ? (
          <EmptyState compact icon={Check} testid="bank-entries-empty" title={state === 'unmatched' ? 'Nothing Left to Match' : 'No Entries Here'}
            text={state === 'unmatched' ? 'Every debit read so far is matched or set aside.' : 'Pick another filter above, or upload a statement.'} />
        ) : (
          <table className="w-full text-sm min-w-[1000px] mt-2" data-testid="bank-entries">
            <thead className="table-head"><tr>
              {['Date', 'Narration'].map((h) => <th key={h} className={th}>{h}</th>)}
              {['Debit', 'Credit'].map((h) => <th key={h} className={`${th} text-end`}>{h}</th>)}
              <th className={th}>Match</th>
              <th className={th}><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {entries.data.map((e) => <EntryRow key={e.id} e={e} busy={busy} onMatch={() => setMatching(e)} onNote={(action) => setNoting({ entry: e, action })} />)}
            </tbody>
          </table>
        )}
      </div>
      {matching && <MatchDialog entry={matching} onClose={() => setMatching(null)} onDone={() => { setMatching(null); refresh() }} />}
      {noting && <NoteDialog {...noting} onClose={() => setNoting(null)} onDone={() => { setNoting(null); refresh() }} />}
    </div>
  )
}

function Target({ e }) {
  const batch = e.batch && (
    <Link to={`/payroll?tab=payouts&batch=${e.batch.id}`} className="text-brand-700 hover:underline [overflow-wrap:anywhere]">#{e.batch.id} {e.batch.label}</Link>
  )
  return (
    <div className="text-xs text-slate-600 space-y-0.5 mt-1">
      {e.line && <p className="[overflow-wrap:anywhere]"><bdi className="font-medium text-slate-800">{e.line.name}</bdi> · {money(e.line.amount, e.currency)}{e.match_kind === 'return' && e.line.paid_at ? ` · paid ${dateText(e.line.paid_at)}` : ''}</p>}
      {batch && <p>{e.line ? 'In batch ' : ''}{batch}</p>}
      {e.match_kind !== 'none' && e.match_kind !== 'ignored' && (
        <p className="text-slate-500">{e.rule_label || 'Matched'} · {e.matched_by ? `by ${e.matched_by}` : 'automatic'}</p>
      )}
      {(e.changes || []).map((c) => <p key={c} className="text-emerald-700">{CHANGED[c] || c}</p>)}
      {e.note && <p className="text-slate-500 [overflow-wrap:anywhere]">Note: {e.note}</p>}
    </div>
  )
}

function EntryRow({ e, busy, onMatch, onNote }) {
  const confirmed = (e.changes || []).includes('returned')
  const btn = 'btn-secondary text-xs me-1 mb-1'
  return (
    <tr data-testid={`bank-entry-${e.id}`}>
      <td className={`${td} whitespace-nowrap`}>{dateText(e.value_date)}</td>
      <td className={td}>
        <p className="max-w-[22rem] text-slate-800 [overflow-wrap:anywhere]">{e.narration || '—'}</p>
        {e.reference && <p className="font-mono text-xs text-slate-500 [overflow-wrap:anywhere]" dir="ltr">{e.reference}</p>}
      </td>
      <td className={`${num} ${e.direction === 'debit' ? 'font-medium text-slate-900' : ''}`}>{e.direction === 'debit' ? money(e.amount, e.currency) : ''}</td>
      <td className={num}>{e.direction === 'credit' ? money(e.amount, e.currency) : ''}</td>
      <td className={`${td} min-w-[14rem]`}><Chip kind={e.match_kind} testid="bank-entry-kind" /><Target e={e} /></td>
      <td className={`${td} text-end`}>
        {['none', 'ignored'].includes(e.match_kind) && (
          <button type="button" className={btn} disabled={busy} onClick={onMatch} data-testid="bank-entry-match" aria-label={`Match the entry of ${dateText(e.value_date)}`}>
            <Link2 size={13} aria-hidden="true" /> Match</button>
        )}
        {e.match_kind === 'none' && (
          <button type="button" className={btn} disabled={busy} onClick={() => onNote('ignore')} data-testid="bank-entry-ignore">
            <Ban size={13} aria-hidden="true" /> Not Payroll</button>
        )}
        {['line', 'batch', 'ignored'].includes(e.match_kind) && (
          <button type="button" className={btn} disabled={busy} onClick={() => onNote('unmatch')} data-testid="bank-entry-unmatch">
            {e.match_kind === 'ignored' ? <Undo2 size={13} aria-hidden="true" /> : <Unlink size={13} aria-hidden="true" />} {e.match_kind === 'ignored' ? 'Undo' : 'Unmatch'}</button>
        )}
        {e.match_kind === 'return' && !confirmed && (
          <>
            <button type="button" className={btn} disabled={busy} onClick={() => onNote('return')} data-testid="bank-entry-return">
              <RotateCcw size={13} aria-hidden="true" /> Confirm Return</button>
            <button type="button" className={btn} disabled={busy} onClick={() => onNote('ignore')} data-testid="bank-entry-not-return">
              <Ban size={13} aria-hidden="true" /> Not a Return</button>
          </>
        )}
      </td>
    </tr>
  )
}

const NOTE = {
  ignore: ['Not Payroll', 'Set this entry aside: it is not a salary payment (bank charges, a vendor, a transfer).', 'Set Aside', 'e.g. Bank charges'],
  unmatch: ['Unmatch', 'The entry goes back to unmatched and the rules leave it alone; a line it marked paid waits again.', 'Unmatch', 'e.g. Not this person: a transfer'],
  return: ['Confirm the Return', "The bank sent this person's pay back: the line becomes reversed and their pay goes into a new batch.", 'Confirm Return', 'e.g. Account closed'],
}

function NoteDialog({ entry, action, onClose, onDone }) {
  const [title, text, submit, hint] = NOTE[action]
  const notReturn = action === 'ignore' && entry.match_kind === 'return'
  const [note, setNote] = useState('')
  const [err, setErr] = useState({ fields: {}, text: '' })
  const save = useMutation({
    mutationFn: () => api.post(`/api/payouts/statements/entries/${entry.id}/${action}`, { note: note.trim() }).then((r) => r.data),
    onSuccess: () => { toast.success(notReturn ? 'Set aside: not a return' : `${submit}: done`); onDone() },
    onError: (e) => { const s = splitErrors(e, ['note'], 'Could not save it'); setErr({ fields: s.fields, text: s.text }); focusFirstError() },
  })
  const go = (ev) => {
    ev.preventDefault()
    const m = checkField(note, { required: true, requiredText: 'A note (at least 3 characters)', min: 3, max: 300 })
    setErr({ fields: m ? { note: m } : {}, text: '' })
    if (m) { focusFirstError(); return }
    save.mutate()
  }
  return (
    <Modal title={notReturn ? 'Not a Return' : title} onClose={onClose} testid="bank-note-dialog"
      subtitle={`${dateText(entry.value_date)} · ${money(entry.amount, entry.currency)} ${entry.direction}`}>
      <form className="space-y-3" noValidate onSubmit={go}>
        <p className="text-sm text-slate-700">{notReturn ? 'The credit is not this salary coming back: it is set aside and the line stays paid.' : text}</p>
        <Field id="bs-note" label="Note" required error={err.fields.note}>
          <textarea id="bs-note" className="input" rows={2} maxLength={300} value={note} placeholder={hint} disabled={save.isPending}
            onChange={(e) => { setNote(e.target.value); setErr({ fields: {}, text: '' }) }} data-testid="bank-note" {...invalidProps('bs-note', err.fields.note)} />
        </Field>
        <FormError text={err.text} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={save.isPending}>Cancel</button>
          <button type="submit" className={action === 'return' ? 'btn bg-red-600 text-white hover:bg-red-700' : 'btn-primary'} disabled={save.isPending} data-testid="bank-note-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : notReturn ? 'Set Aside' : submit}</button>
        </div>
      </form>
    </Modal>
  )
}

function MatchDialog({ entry, onClose, onDone }) {
  const [search, setSearch] = useState('')
  const q = useDebounced(search.trim())
  const [pick, setPick] = useState('')
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const cands = useQuery({
    queryKey: ['bank-candidates', entry.id, q],
    queryFn: () => api.get(`/api/payouts/statements/entries/${entry.id}/candidates`, { params: q ? { q } : {} }).then((r) => r.data),
    placeholderData: (prev) => prev,
  })
  const credit = entry.direction === 'credit'
  const save = useMutation({
    mutationFn: () => {
      const [kind, id] = pick.split(':')
      return api.post(`/api/payouts/statements/entries/${entry.id}/match`, { [kind === 'line' ? 'line_id' : 'batch_id']: Number(id), note: note.trim() || null }).then((r) => r.data)
    },
    onSuccess: () => { toast.success(credit ? 'Flagged as a possible return' : 'Matched'); onDone() },
    onError: (e) => setErr(errorText(e, 'Could not match it')),
  })
  const option = (value, label, sub, same) => (
    <label key={value} className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-sm cursor-pointer ${pick === value ? 'border-brand-500 bg-brand-50/50' : 'border-slate-200'}`}>
      <input type="radio" name="bs-pick" value={value} checked={pick === value} onChange={() => { setPick(value); setErr('') }} className="mt-1" />
      <span className="min-w-0 flex-1 [overflow-wrap:anywhere]"><span className="font-medium text-slate-900">{label}</span>
        {same && <span className="chip bg-emerald-50 text-emerald-700 ms-1.5">Same Amount</span>}
        <span className="block text-xs text-slate-500">{sub}</span></span>
    </label>
  )
  const data = cands.data || { lines: [], batches: [] }
  return (
    <Modal title={credit ? 'Match as a Return' : 'Match by Hand'} onClose={onClose} testid="bank-match-dialog" wide
      subtitle={`${dateText(entry.value_date)} · ${money(entry.amount, entry.currency)} ${entry.direction} · ${entry.narration || entry.reference || ''}`}>
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); if (!pick) { setErr('Pick a payment line or a batch'); return } save.mutate() }}>
        <p className="text-sm text-slate-700">{credit ? 'Pick the paid line this money came back for: it is flagged for a check; nothing changes until you confirm the return.'
          : 'Pick the payment line this debit paid (it becomes paid on the statement date), or the whole batch the bank debited at once.'}</p>
        <div className="max-w-sm"><label className="label" htmlFor="bs-cand-search">Search</label>
          <input id="bs-cand-search" type="search" className="input" maxLength={60} value={search} onChange={(e) => setSearch(e.target.value)} placeholder="A name, or a batch" data-testid="bank-match-search" /></div>
        {cands.isLoading ? <LoadingSpinner /> : cands.isError ? <LoadError compact error={cands.error} onRetry={cands.refetch} retrying={cands.isFetching} /> : (
          <fieldset className="space-y-3">
            <legend className="sr-only">Match to</legend>
            {!data.lines.length && !data.batches.length && <p className="text-sm text-slate-500" data-testid="bank-match-none">Nothing open to match{q ? ' with this search' : ''}.</p>}
            {data.lines.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs font-medium text-slate-500">Payment Lines</p>
                <div className="grid gap-1.5 sm:grid-cols-2" data-testid="bank-match-lines">
                  {data.lines.map((l) => option(`line:${l.id}`, `${l.name} · ${money(l.amount, entry.currency)}`,
                    `#${l.batch_id} ${l.batch_label || ''} · ${l.status}${l.account ? ` · ${l.account}` : ''}`, l.same_amount))}
                </div>
              </div>
            )}
            {data.batches.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs font-medium text-slate-500">Whole Batches</p>
                <div className="grid gap-1.5 sm:grid-cols-2" data-testid="bank-match-batches">
                  {data.batches.map((b) => option(`batch:${b.id}`, `#${b.id} ${b.label || ''}`,
                    `File total ${b.file_total == null ? '—' : money(b.file_total, b.currency)} · ${b.status}${b.pay_date ? ` · pay date ${dateText(b.pay_date)}` : ''}`, b.same_amount))}
                </div>
              </div>
            )}
          </fieldset>
        )}
        <Field id="bs-match-note" label="Note" hint="optional">
          <input id="bs-match-note" className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. The bank merged two days" />
        </Field>
        <FormError text={err} testid="bank-match-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={save.isPending}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="bank-match-save">
            {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Link2 size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Match'}</button>
        </div>
      </form>
    </Modal>
  )
}

/* The company's column map: for a bank export whose headers the app does not know (field -> its header) */
function ColumnMap({ entityId, headers, onSaved, onCancel }) {
  const saved = useQuery({
    queryKey: ['bank-columns', entityId],
    queryFn: () => api.get('/api/payouts/statements/columns', { params: entityId ? { entity_id: Number(entityId) } : {} }).then((r) => r.data),
  })
  if (saved.isLoading) return <LoadingSpinner />
  if (saved.isError) return <LoadError compact error={saved.error} onRetry={saved.refetch} retrying={saved.isFetching} />
  return <ColumnForm entityId={entityId} headers={headers} initial={saved.data.columns || {}} onSaved={onSaved} onCancel={onCancel} />
}

function ColumnForm({ entityId, headers, initial, onSaved, onCancel }) {
  const qc = useQueryClient()
  const [v, setV] = useState(() => Object.fromEntries(FIELDS.map(([k]) => [k, initial[k] || ''])))
  const [one, setOne] = useState(!!initial.amount && !initial.debit)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const set = (k) => (e) => { setV((x) => ({ ...x, [k]: e.target.value })); setErrs((x) => ({ ...x, [k]: '' })); setErr('') }
  const shown = FIELDS.filter(([k]) => (one ? !['debit', 'credit'].includes(k) : !['amount', 'dr_cr'].includes(k)))
  const save = useMutation({
    mutationFn: (columns) => api.put('/api/payouts/statements/columns', { ...(entityId ? { entity_id: Number(entityId) } : {}), columns }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['bank-columns'] }); toast.success('Column map saved'); onSaved() },
    onError: (e) => setErr(errorText(e, 'Could not save the column map')),
  })
  const submit = (e) => {
    e.preventDefault()
    const need = ['date', ...(one ? ['amount'] : ['debit', 'credit'])]
    const es = Object.fromEntries(need.filter((k) => !v[k].trim()).map((k) => [k, 'Pick its column']))
    setErrs(es)
    if (Object.keys(es).length) { focusFirstError(); return }
    save.mutate(Object.fromEntries(shown.map(([k]) => [k, v[k].trim()]).filter(([, x]) => x)))
  }
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" aria-label="Column map" noValidate onSubmit={submit} data-testid="bank-columns">
      <p className="text-sm text-slate-700">{headers.length ? "This export's columns were not found by themselves: name them once for this company; the statement is then read again."
        : "Name the columns of your bank's export once for this company (the headers as they are in the file)."}</p>
      <div className="flex flex-wrap gap-4 text-sm" role="radiogroup" aria-label="Amounts in">
        {[[false, 'A debit and a credit column'], [true, 'One amount column (with a marker or a sign)']].map(([k, l]) => (
          <label key={String(k)} className="flex items-center gap-2 min-h-10"><input type="radio" name="bs-one" checked={one === k} onChange={() => setOne(k)} /> {l}</label>
        ))}
      </div>
      <datalist id="bs-headers">{headers.map((h) => <option key={h} value={h} />)}</datalist>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {shown.map(([k, label]) => (
          <Field key={k} id={`bs-col-${k}`} label={label} required={k === 'date' || (one ? k === 'amount' : ['debit', 'credit'].includes(k))} error={errs[k]}>
            <input id={`bs-col-${k}`} className="input" list="bs-headers" maxLength={80} value={v[k]} onChange={set(k)} data-testid={`bank-col-${k}`} {...invalidProps(`bs-col-${k}`, errs[k])} />
          </Field>
        ))}
      </div>
      <FormError text={err} />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary text-sm" onClick={onCancel} disabled={save.isPending}>Cancel</button>
        <button type="submit" className="btn-primary text-sm" disabled={save.isPending} data-testid="bank-columns-save">
          {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Check size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : headers.length ? 'Save and Read Again' : 'Save'}</button>
      </div>
    </form>
  )
}
