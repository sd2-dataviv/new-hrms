import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BadgeCheck, Check, CheckCheck, Send, Undo2, UserCheck, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { usePeopleByIds } from './EmployeePick'
import { payText } from '../services/money'
import { errorText, fieldErrors } from '../services/errors'
import { confirmDiscard } from '../services/validate'
import { plural } from '../services/plural'
import LoadError from './LoadError'
import RevealField from './RevealField'
import LoadingSpinner from './LoadingSpinner'
import EmptyState from './EmptyState'
import { FormError } from './expenseCommon'
import { FieldError } from './journeyCommon'
import { Badge, ConfirmDialog } from './hiringCommon'
import { dateText } from './taxCommon'

/* Payroll → New Hires (Phase 5, ONB-06): a new employee's pay, bank and IDs, approved by a pay HR person who did
 * not enter or check them; their pay is computed but held until then. Return sends it back to HR, who fixes the
 * details and sends it again (from here or the employee's page: ResubmitCheck). */

const STATUSES = [['pending', 'Pending'], ['returned', 'Returned'], ['approved', 'Approved']]
const STATUS_TONE = { pending: 'amber', returned: 'red', approved: 'green' }
const EMPTY = {
  pending: [UserCheck, 'No New Hires Waiting', 'When someone joins a company where the check is on, their pay, bank and IDs wait here for a pay HR person to approve.'],
  returned: [Undo2, 'Nothing Returned', 'New hires Payroll sends back to HR show here until HR fixes the details and sends them again.'],
  approved: [BadgeCheck, 'Nothing Approved Yet', 'New hires Payroll approves show here.'],
}
const WHY_NOT = {
  maker: 'You entered or checked these details: another pay HR person approves.',
  own: 'Another pay HR person decides your own record.',
  right: 'A pay HR person with the approve right decides this.',
}
const KEYS = [['payroll-checks'], ['payroll-check-of'], ['inbox'], ['inbox-count']]
const settingsQuery = { queryKey: ['payroll-check-settings'], queryFn: () => api.get('/api/payroll/new-hires/settings').then((r) => r.data) }
const first = (name) => String(name || '').split(' ')[0] || 'They'

function useChecksRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of KEYS) qc.invalidateQueries({ queryKey: key }) }
}

/* ─────────────────────────────────────────────────────────────── dialogs */

function ApproveDialog({ r, onClose }) {
  const refresh = useChecksRefresh()
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const name = r.employee?.name || 'this person'
  const approve = useMutation({
    mutationFn: () => api.post(`/api/payroll/new-hires/${r.id}/approve`, { note: note.trim() || null }).then((x) => x.data),
    onSuccess: () => { toast.success(`${name} approved: held pay goes in the next bank files`); refresh(); onClose() },
    onError: (e) => { setErr(errorText(e, 'Could not approve')); if (e?.response?.status === 409) refresh() },
  })
  return (
    <ConfirmDialog title={`Approve ${name}?`} confirmLabel={approve.isPending ? 'Approving…' : 'Approve'} busy={approve.isPending}
      onConfirm={() => { setErr(''); approve.mutate() }} onClose={() => { if (!approve.isPending && confirmDiscard(!!note.trim())) onClose() }} testid="nh-approve-dialog">
      <p>Their pay, bank and IDs are approved as shown, and their held pay goes in the next bank files.</p>
      <div>
        <label htmlFor="nh-approve-note" className="label">Note <span className="font-normal text-slate-400">(optional)</span></label>
        <textarea id="nh-approve-note" className="input" rows={2} maxLength={500} value={note} disabled={approve.isPending}
          onChange={(e) => setNote(e.target.value)} data-testid="nh-approve-note" />
      </div>
      <FormError text={err} testid="nh-approve-error" />
    </ConfirmDialog>
  )
}

function ReturnDialog({ r, onClose }) {
  const refresh = useChecksRefresh()
  const [reason, setReason] = useState('')
  const [reasonErr, setReasonErr] = useState('')
  const [err, setErr] = useState('')
  const name = r.employee?.name || 'this person'
  const id = 'nh-return-reason'
  const back = useMutation({
    mutationFn: (text) => api.post(`/api/payroll/new-hires/${r.id}/return`, { reason: text }).then((x) => x.data),
    onSuccess: () => { toast.success(`${name} returned to HR`); refresh(); onClose() },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.reason) { setReasonErr(fe.reason); document.getElementById(id)?.focus(); return }
      setErr(errorText(e, 'Could not return it'))
      if (e?.response?.status === 409) refresh()
    },
  })
  const confirm = () => {
    const text = reason.trim()
    if (text.length < 3) { setReasonErr(text ? 'At least 3 characters' : 'Say what HR should fix.'); document.getElementById(id)?.focus(); return }
    setReasonErr('')
    setErr('')
    back.mutate(text)
  }
  return (
    <ConfirmDialog title={`Return ${name} to HR?`} confirmLabel={back.isPending ? 'Returning…' : 'Return to HR'} busy={back.isPending}
      onConfirm={confirm} onClose={() => { if (!back.isPending && confirmDiscard(!!reason.trim())) onClose() }} testid="nh-return-dialog">
      <div>
        <label htmlFor={id} className="label label-req">What should HR fix?</label>
        <textarea id={id} className="input min-h-[4rem]" rows={3} maxLength={500} value={reason} disabled={back.isPending}
          placeholder="e.g. The IFSC does not match the cancelled cheque"
          onChange={(e) => { setReason(e.target.value); if (reasonErr) setReasonErr('') }}
          aria-describedby={`${id}-hint${reasonErr ? ` ${id}-error` : ''}`} aria-invalid={reasonErr ? true : undefined} data-testid="nh-return-reason" />
        <p id={`${id}-hint`} className="text-xs text-slate-500 mt-1">
          The HR people who entered or checked the details see this. {first(r.employee?.name)} is asked to check their bank and ID details in My Profile. Their pay stays held.
        </p>
        <FieldError id={`${id}-error`} text={reasonErr} />
      </div>
      <FormError text={err} testid="nh-return-error" />
    </ConfirmDialog>
  )
}

function ResubmitDialog({ check, name, onClose }) {
  const refresh = useChecksRefresh()
  const [err, setErr] = useState('')
  const send = useMutation({
    mutationFn: () => api.post(`/api/payroll/new-hires/${check.id}/resubmit`).then((x) => x.data),
    onSuccess: () => { toast.success(`${name} sent to Payroll again`); refresh(); onClose() },
    onError: (e) => { setErr(errorText(e, 'Could not send it')); if (e?.response?.status === 409) refresh() },
  })
  return (
    <ConfirmDialog title={`Send ${name} to Payroll Again?`} confirmLabel={send.isPending ? 'Sending…' : 'Send to Payroll Again'} busy={send.isPending}
      onConfirm={() => { setErr(''); send.mutate() }} onClose={() => { if (!send.isPending) onClose() }} testid="nh-resubmit-dialog">
      <p>Do this once the pay, bank or ID details are fixed. As you checked them, another pay HR person approves.</p>
      {check.note && <p className="text-slate-600">Payroll asked: “{check.note}”</p>}
      <FormError text={err} testid="nh-resubmit-error" />
    </ConfirmDialog>
  )
}

// "Send to Payroll Again" for a returned check (also on the employee's page, for HR without payroll access)
export function ResubmitCheck({ check, name, testid = 'nh-resubmit', className = '' }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className={`btn-secondary text-xs min-h-11 sm:min-h-0 justify-center ${className}`} onClick={() => setOpen(true)}
        data-testid={testid} aria-label={`Send ${name} to Payroll again`}>
        <Send size={14} aria-hidden="true" /> Send to Payroll Again
      </button>
      {open && <ResubmitDialog check={check} name={name} onClose={() => setOpen(false)} />}
    </>
  )
}

function ApproveManyDialog({ rows, onClose, onDone }) {
  const refresh = useChecksRefresh()
  const [err, setErr] = useState('')
  const many = useMutation({
    mutationFn: () => api.post('/api/payroll/new-hires/approve-many', { ids: rows.map((r) => r.id) }).then((x) => x.data),
    onSuccess: (d) => {
      if (d.approved?.length) toast.success(`${plural(d.approved.length, 'new hire')} approved`)
      refresh()
      onDone(d)
    },
    onError: (e) => setErr(errorText(e, 'Could not approve them')),
  })
  const shown = rows.slice(0, 8)
  return (
    <ConfirmDialog title={`Approve ${plural(rows.length, 'New Hire')}?`} confirmLabel={many.isPending ? 'Approving…' : 'Approve All'} busy={many.isPending}
      onConfirm={() => { setErr(''); many.mutate() }} onClose={() => { if (!many.isPending) onClose() }} testid="nh-many-dialog">
      <p>Their pay, bank and IDs are approved as shown, and their held pay goes in the next bank files.</p>
      <ul className="list-disc ps-5 text-slate-600">
        {shown.map((r) => <li key={r.id}>{r.employee?.name}</li>)}
        {rows.length > shown.length && <li>and {rows.length - shown.length} more</li>}
      </ul>
      <FormError text={err} testid="nh-many-error" />
    </ConfirmDialog>
  )
}

/* ─────────────────────────────────────────────────────────────── one new hire */

function Fact({ label, children }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="text-slate-900 break-words">{children}</dd>
    </div>
  )
}

const missing = (text) => <span className="text-amber-800">{text}</span>

function CheckRow({ r, currency, me, picked, onPick, onAct }) {
  const e = r.employee || {}
  const name = e.name || `Employee ${e.id}`
  const bank = r.bank || {}
  // the ID and account numbers come masked; Show asks for one in full (logged), to check it against the papers
  const reveal = (field) => api.post(`/api/payroll/new-hires/${r.id}/reveal`, { fields: [field] }).then((res) => res.data[field])
  const bankField = bank.account ? 'bank_account' : 'iban'
  const pay = payText({ pay_basis: r.pay?.basis, monthly_salary: r.pay?.monthly_salary, pay_rate: r.pay?.pay_rate, currency })
  const makers = (r.makers || []).map((m) => m.name || `#${m.id}`)
  const why = r.status !== 'pending' || r.can_approve ? null
    : (r.makers || []).some((m) => m.id === me) ? WHY_NOT.maker : e.id === me ? WHY_NOT.own : WHY_NOT.right
  const decided = r.decided_at ? `${r.decided_by ? ` by ${r.decided_by}` : ''} on ${dateText(r.decided_at)}` : ''
  return (
    <li className="card p-4 space-y-3" data-testid={`nh-row-${r.id}`}>
      <div className="flex flex-wrap items-start gap-3">
        {r.status === 'pending' && r.can_approve && (
          <label className="-m-3 sm:m-0 sm:mt-1 inline-flex min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 items-center justify-center shrink-0 cursor-pointer">
            <input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={picked} onChange={(x) => onPick(r.id, x.target.checked)}
              aria-label={`Select ${name}`} data-testid={`nh-pick-${r.id}`} />
          </label>
        )}
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 break-words">
            <Link to={`/employees/${e.id}`} className="text-brand-700 hover:underline" data-testid={`nh-person-${r.id}`}><bdi>{name}</bdi></Link>
            {e.employee_code && <span className="ms-1.5 font-mono text-xs font-normal text-slate-500" dir="ltr">#{e.employee_code}</span>}
          </p>
          <p className="text-xs text-slate-600 break-words">{[e.designation, r.company].filter(Boolean).join(' · ') || '—'}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Badge tone={STATUS_TONE[r.status]} testid={`nh-status-${r.id}`}>{STATUSES.find(([k]) => k === r.status)?.[1] || r.status}</Badge>
          {r.source_label && <Badge tone="slate" testid={`nh-source-${r.id}`}>{r.source_label}</Badge>}
        </div>
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-x-6 gap-y-3 text-sm" data-testid={`nh-facts-${r.id}`}>
        <Fact label="Joined">{e.joined ? dateText(e.joined) : missing('No joining day')}</Fact>
        <Fact label="Pay"><span dir="ltr" className="tabular-nums">{pay || missing('Not set')}</span></Fact>
        <Fact label="Bank">
          {bank.mode === 'cash' ? 'Paid in cash' : bank.account || bank.iban || bank.name ? (
            <>
              {bank.name && <span className="block">{bank.name}</span>}
              {(bank.account || bank.iban) && (
                <RevealField className="text-xs" value={bank.account || bank.iban} label={`${bank.account ? 'account number' : 'IBAN'} of ${name}`}
                  canReveal={!!r.can_reveal?.includes(bankField)} onReveal={() => reveal(bankField)} testid={`nh-bank-${r.id}`} />
              )}
              {bank.ifsc && <span className="block text-xs text-slate-600" dir="ltr">IFSC {bank.ifsc}</span>}
            </>
          ) : missing('Not entered')}
        </Fact>
        <Fact label="PAN / UAN">
          {r.ids?.pan || r.ids?.uan ? (
            <>
              {r.ids.pan && (
                <span className="flex items-center gap-1 text-xs"><span className="shrink-0">PAN</span>
                  <RevealField value={r.ids.pan} label={`PAN of ${name}`} canReveal={!!r.can_reveal?.includes('pan')}
                    onReveal={() => reveal('pan')} testid={`nh-pan-${r.id}`} /></span>
              )}
              {r.ids.uan && (
                <span className="flex items-center gap-1 text-xs"><span className="shrink-0">UAN</span>
                  <RevealField value={r.ids.uan} label={`UAN of ${name}`} canReveal={!!r.can_reveal?.includes('uan')}
                    onReveal={() => reveal('uan')} testid={`nh-uan-${r.id}`} /></span>
              )}
            </>
          ) : <span className="text-slate-500">None entered</span>}
        </Fact>
      </dl>
      <p className="text-xs text-slate-500 break-words" data-testid={`nh-makers-${r.id}`}>
        {[makers.length ? `Entered or checked by ${makers.join(', ')}` : '', r.created_at ? `Added ${dateText(r.created_at)}` : ''].filter(Boolean).join(' · ')}
      </p>
      {r.status === 'returned' && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800 break-words" data-testid={`nh-note-${r.id}`}>
          Returned{decided}{r.note ? `: “${r.note}”` : ''}
        </p>
      )}
      {r.status === 'approved' && (
        <p className="text-sm text-emerald-800 break-words" data-testid={`nh-note-${r.id}`}>Approved{decided}{r.note ? `: “${r.note}”` : ''}</p>
      )}
      {r.status === 'pending' && r.note && (
        <p className="text-xs text-slate-600 break-words" data-testid={`nh-note-${r.id}`}>Returned before: “{r.note}”</p>
      )}
      {why && <p className="text-xs text-slate-600" data-testid={`nh-why-${r.id}`}>{why}</p>}
      {(r.can_return || r.can_approve || r.can_resubmit) && (
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          {r.status === 'pending' && r.can_return && (
            <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0 justify-center" onClick={() => onAct('return', r)}
              data-testid={`nh-return-${r.id}`} aria-label={`Return ${name} to HR`}>
              <Undo2 size={15} aria-hidden="true" /> Return
            </button>
          )}
          {r.status === 'pending' && r.can_approve && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => onAct('approve', r)}
              data-testid={`nh-approve-${r.id}`} aria-label={`Approve ${name}`}>
              <Check size={15} aria-hidden="true" /> Approve
            </button>
          )}
          {r.status === 'returned' && r.can_resubmit && <ResubmitCheck check={r} name={name} testid={`nh-resubmit-${r.id}`} className="col-span-2 sm:col-span-1" />}
        </div>
      )}
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── the companies where it is on */

function CheckSettings() {
  const qc = useQueryClient()
  const q = useQuery(settingsQuery)
  const [asking, setAsking] = useState(null)          // the company being switched
  const [locked, setLocked] = useState(false)         // the server said: full HR only
  const [rowErr, setRowErr] = useState({})
  const entities = q.data?.entities || []
  const save = useMutation({
    mutationFn: (ids) => api.put('/api/payroll/new-hires/settings', { entity_ids: ids }).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(settingsQuery.queryKey, d)
      const now = (d.entities || []).find((e) => e.id === asking?.id)
      toast.success(now?.on ? `New hires of ${now.name} are checked from today` : `New hires of ${asking?.name} are no longer checked`)
      setAsking(null)
    },
    onError: (e) => {
      if (e?.response?.status === 403) setLocked(true)
      else setRowErr({ [asking?.id]: errorText(e, 'Could not change it') })
      setAsking(null)
    },
  })
  const confirm = () => {
    const on = entities.filter((e) => e.on).map((e) => e.id)
    setRowErr({})
    save.mutate(asking.on ? on.filter((id) => id !== asking.id) : [...on, asking.id])
  }
  return (
    <section className="card p-5 space-y-3" aria-labelledby="nh-settings-title" data-testid="nh-settings">
      <div>
        <h3 id="nh-settings-title" className="font-semibold text-slate-900">Check New Hires For</h3>
        <p className="text-xs text-slate-500">When on, a new employee's pay is computed but held until a pay HR person who did not enter or check their pay, bank and IDs approves them.</p>
      </div>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the setting" testId="nh-settings-error" />
      ) : !entities.length ? (
        <EmptyState compact title="No Companies Yet" text="Add your companies under Organisation, then turn the check on here." testid="nh-settings-empty" />
      ) : (
        <ul className="divide-y divide-slate-100">
          {entities.map((e) => {
            const short = !e.on && e.approvers < 2
            return (
              <li key={e.id} className="py-2.5 flex items-start gap-3" data-testid={`nh-company-${e.id}`}>
                <div className="min-w-0 flex-1">
                  <p id={`nh-company-name-${e.id}`} className="text-sm font-medium text-slate-900 break-words">{e.name}</p>
                  <p id={`nh-company-hint-${e.id}`} className="text-xs text-slate-500">
                    {e.on ? `On since ${dateText(e.on_since)}` : 'Off'} · {plural(e.approvers, 'pay HR person', 'pay HR people')} can approve
                    {short && <span className="block text-amber-800">Needs two who can approve: one enters or checks the details, another approves them.</span>}
                  </p>
                  {rowErr[e.id] && <p className="field-error" role="alert" data-testid={`nh-company-error-${e.id}`}>{rowErr[e.id]}</p>}
                </div>
                <button type="button" role="switch" aria-checked={!!e.on} aria-labelledby={`nh-company-name-${e.id}`} aria-describedby={`nh-company-hint-${e.id}`}
                  disabled={locked || save.isPending || short} onClick={() => { setRowErr({}); setAsking(e) }} data-testid={`nh-switch-${e.id}`}
                  className="group inline-flex h-11 w-14 shrink-0 items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 disabled:opacity-50 disabled:cursor-not-allowed">
                  <span className={`relative inline-flex h-7 w-12 items-center rounded-full transition motion-reduce:transition-none ${e.on ? 'bg-brand-600' : 'bg-slate-300'}`}>
                    <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition motion-reduce:transition-none ${e.on ? 'translate-x-6 rtl:-translate-x-6' : 'translate-x-1 rtl:-translate-x-1'}`} />
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {locked && <p className="text-xs text-slate-600" role="status" data-testid="nh-settings-locked">Read only: only full HR turns this on or off.</p>}
      {asking && (
        <ConfirmDialog title={asking.on ? `Stop Checking New Hires of ${asking.name}?` : `Check New Hires of ${asking.name}?`}
          confirmLabel={save.isPending ? 'Saving…' : asking.on ? 'Turn Off' : 'Turn On'} busy={save.isPending} danger={!!asking.on}
          onConfirm={confirm} onClose={() => { if (!save.isPending) setAsking(null) }} testid="nh-settings-dialog">
          {asking.on ? (
            <p>New employees of {asking.name} are paid without Payroll's check. New hires already waiting stay held until Payroll decides them.</p>
          ) : (
            <p>From today, each new employee of {asking.name} waits here: their pay is computed but held until a pay HR person who did not enter or check their pay, bank and IDs approves them.</p>
          )}
        </ConfirmDialog>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the tab */

export default function PayrollChecks() {
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const status = STATUSES.some(([k]) => k === params.get('status')) ? params.get('status') : 'pending'
  const [picked, setPicked] = useState(() => new Set())
  const [act, setAct] = useState(null)                // { kind: 'approve' | 'return' | 'many', r? }
  const [result, setResult] = useState(null)          // approve-many: { approved, refused }
  const settings = useQuery(settingsQuery)
  const anyOn = settings.data ? (settings.data.entities || []).some((e) => e.on) : null
  const q = useQuery({
    queryKey: ['payroll-checks', status],
    queryFn: () => api.get('/api/payroll/new-hires', { params: { status } }).then((r) => r.data),
  })
  const rows = q.data || []
  const people = usePeopleByIds(rows.map((r) => r.employee?.id))
  const currency = Object.fromEntries((people.data || []).map((e) => [e.id, e.currency || 'INR']))
  const selectable = status === 'pending' ? rows.filter((r) => r.can_approve) : []
  const chosen = selectable.filter((r) => picked.has(r.id))
  const allPicked = selectable.length > 0 && chosen.length === selectable.length
  const nameOf = Object.fromEntries(rows.map((r) => [r.id, r.employee?.name]))
  const setStatus = (k) => {
    const next = new URLSearchParams(params)
    if (k === 'pending') next.delete('status'); else next.set('status', k)
    setParams(next, { replace: true })
    setPicked(new Set())
    setResult(null)
  }
  const pick = (id, on) => setPicked((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n })
  const [Icon, emptyTitle, emptyText] = EMPTY[status]
  return (
    <div className="space-y-5" data-testid="payroll-checks">
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="font-semibold text-slate-900">New Hires</h3>
            <p className="text-xs text-slate-500">Check each new employee's pay, bank and IDs. You can't approve one whose details you entered or checked.</p>
          </div>
          <div className="flex gap-1 overflow-x-auto whitespace-nowrap -mx-1 px-1" role="group" aria-label="Status">
            {STATUSES.map(([k, label]) => (
              <button key={k} type="button" aria-pressed={status === k} onClick={() => status !== k && setStatus(k)} data-testid={`nh-filter-${k}`}
                className={`shrink-0 rounded-full px-3 min-h-11 sm:min-h-0 sm:py-1 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 ${status === k ? 'bg-brand-600 text-white' : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-50'}`}>
                {label}
              </button>
            ))}
          </div>
        </div>
        {result && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm space-y-1" role="status" data-testid="nh-many-result">
            <div className="flex items-start gap-2">
              <p className="flex-1 font-medium text-slate-900">{plural(result.approved?.length || 0, 'new hire')} approved.</p>
              <button type="button" className="btn-icon text-slate-500 hover:bg-slate-100" onClick={() => setResult(null)} aria-label="Dismiss" title="Dismiss"><X size={15} /></button>
            </div>
            {result.refused?.length > 0 && (
              <>
                <p className="text-amber-800">Not approved ({result.refused.length}):</p>
                <ul className="list-disc ps-5 text-slate-700 [overflow-wrap:anywhere]" data-testid="nh-many-refused">
                  {result.refused.map((x) => <li key={x.id}>{nameOf[x.id] || `#${x.id}`}: {x.why}</li>)}
                </ul>
              </>
            )}
          </div>
        )}
        {selectable.length > 0 && (
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0 cursor-pointer">
              <input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={allPicked}
                ref={(el) => { if (el) el.indeterminate = chosen.length > 0 && !allPicked }}
                onChange={(x) => setPicked(x.target.checked ? new Set(selectable.map((r) => r.id)) : new Set())} data-testid="nh-pick-all" />
              Select All ({selectable.length})
            </label>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" disabled={!chosen.length} onClick={() => setAct({ kind: 'many' })} data-testid="nh-approve-many">
              <CheckCheck size={15} aria-hidden="true" /> Approve Selected{chosen.length ? ` (${chosen.length})` : ''}
            </button>
          </div>
        )}
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the new hires" testId="nh-load-error" />
        ) : !rows.length ? (
          <EmptyState compact icon={Icon} title={emptyTitle} testid={`nh-empty-${status}`}
            text={status === 'pending' && anyOn === false ? 'The check is off for every company. Turn it on for a company below.' : emptyText} />
        ) : (
          <ul className="space-y-3" data-testid="nh-list">
            {rows.map((r) => (
              <CheckRow key={r.id} r={r} currency={currency[r.employee?.id]} me={user?.id} picked={picked.has(r.id)} onPick={pick}
                onAct={(kind, row) => setAct({ kind, r: row })} />
            ))}
          </ul>
        )}
      </div>

      <CheckSettings />

      {act?.kind === 'approve' && <ApproveDialog r={act.r} onClose={() => setAct(null)} />}
      {act?.kind === 'return' && <ReturnDialog r={act.r} onClose={() => setAct(null)} />}
      {act?.kind === 'many' && (
        <ApproveManyDialog rows={chosen} onClose={() => setAct(null)}
          onDone={(d) => { setAct(null); setPicked(new Set()); setResult(d) }} />
      )}
    </div>
  )
}
