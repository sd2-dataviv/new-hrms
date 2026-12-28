import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Download, FileText, Gavel, Loader2, Paperclip, Plus, Settings2, ShieldAlert } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import EmployeePick from '../components/EmployeePick'
import { Modal } from '../components/salaryCommon'
import { downloadFile } from '../components/taxCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { CaseAccessCard, RestrictedChip } from '../components/CaseAccess'

/* Roadmap 43 B: disciplinary cases. HR (Employment Relations) keeps the register and runs each case: the
 * show-cause notice, the reply, an inquiry when the penalty is major, the penalty and the appeal. A manager
 * raises a case about their team and sees only where it is; an inquiry officer or appeal authority does
 * their part from the same page. Everything here is confidential and every case opened is audited. */

const STAGE_TONE = {
  review: 'bg-slate-100 text-slate-700', show_cause: 'bg-amber-50 text-amber-800', decision: 'bg-amber-50 text-amber-800',
  inquiry: 'bg-violet-50 text-violet-800', penalty: 'bg-red-50 text-red-700', appeal: 'bg-blue-50 text-blue-800',
  closed: 'bg-emerald-50 text-emerald-800',
}
const LETTER_LANGS = [['', "The person's language"], ['en', 'English'], ['hi', 'Hindi'], ['ar', 'Arabic']]
const ROLE_NAMES = { handler: 'HR', officer: 'Inquiry Officer', authority: 'Appeal Authority', raiser: 'Raised by You' }
const ACCEPT = '.pdf,.jpg,.jpeg,.png,.webp'

const day = (v) => (v ? new Date(v.length <= 10 ? `${v}T00:00:00` : v).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '–')
const when = (v) => (v ? new Date(v).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '–')
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
const personText = (e) => (e ? `${e.name}${e.employee_code ? ` (${e.employee_code})` : ''}` : '–')

export function StageChip({ stage, label, testid }) {
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${STAGE_TONE[stage] || STAGE_TONE.review}`} data-testid={testid}>{label}</span>
}

function useSetup() {
  return useQuery({ queryKey: ['discipline-setup'], queryFn: () => api.get('/api/discipline/setup').then((r) => r.data) })
}

function useRefresh() {
  const qc = useQueryClient()
  return () => ['discipline-cases', 'discipline-case', 'discipline-raised', 'discipline-setup', 'inbox', 'inbox-count']
    .forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
}

export default function EmploymentRelations() {
  const [params, setParams] = useSearchParams()
  const caseId = params.get('case')
  const [raising, setRaising] = useState(false)
  const [settings, setSettings] = useState(false)
  const setup = useSetup()
  const open = (id) => setParams((p) => { const n = new URLSearchParams(p); if (id) n.set('case', id); else n.delete('case'); return n })

  if (setup.isLoading) return <LoadingSpinner />
  if (setup.isError) return <LoadError error={setup.error} onRetry={setup.refetch} fallback="Could not load Employment Relations" />
  const s = setup.data
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold text-slate-900">Employment Relations</h1>
          <p className="mt-1 text-sm text-slate-500">
            {s.is_hr ? 'Disciplinary cases: the notice, the reply, the inquiry, the penalty and the appeal. Confidential, and every case opened is recorded.'
              : 'Raise a case about someone in your team and follow where it is. HR handles it; the details stay with HR.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {s.is_hr && (
            <button type="button" className="btn-secondary" onClick={() => setSettings(true)} data-testid="er-settings">
              <Settings2 size={16} aria-hidden="true" /> Rules
            </button>
          )}
          {s.can_raise && (
            <button type="button" className="btn-primary" onClick={() => setRaising(true)} data-testid="er-new">
              <Plus size={16} aria-hidden="true" /> Raise a Case
            </button>
          )}
        </div>
      </div>
      <Register setup={s} onOpen={open} />
      {!s.is_hr && <Raised onOpen={open} />}
      {raising && <NewCase setup={s} onClose={() => setRaising(false)} onDone={(c) => { setRaising(false); open(c.id) }} />}
      {settings && <RulesDialog setup={s} onClose={() => setSettings(false)} />}
      {caseId && <CaseDialog id={caseId} setup={s} onClose={() => open(null)} />}
    </div>
  )
}

// ─────────────────────────────────────────────────────────────── the register

function Register({ setup, onOpen }) {
  const [f, setF] = useState({ stage: 'open', category: '', q: '' })
  const params = { stage: ['', 'open'].includes(f.stage) ? undefined : f.stage, open_only: f.stage === 'open' || undefined,
    category: f.category || undefined, q: f.q.trim() || undefined }
  const list = useQuery({ queryKey: ['discipline-cases', params], queryFn: () => api.get('/api/discipline/cases', { params }).then((r) => r.data),
    placeholderData: (prev) => prev })
  const [busy, setBusy] = useState(false)
  const excel = async () => {
    setBusy(true)
    const err = await downloadFile('/api/discipline/cases.xlsx', { ...params, q: undefined }, 'disciplinary_cases.xlsx', 'Could not download the register')
    setBusy(false)
    if (err) toast.error(err)
  }
  const rows = list.data || []
  if (!setup.is_hr && !list.isLoading && !rows.length && !f.q && f.stage === 'open' && !f.category) return null   // a manager with no case to work on
  return (
    <section className="card p-4 space-y-3" data-testid="er-register" aria-labelledby="er-register-title">
      <div className="flex flex-wrap items-end gap-3">
        <h2 id="er-register-title" className="text-base font-semibold text-slate-900 me-auto">{setup.is_hr ? 'Case Register' : 'Cases for You'}</h2>
        <label className="text-sm">
          <span className="block text-xs text-slate-500">Stage</span>
          <select className="input mt-0.5" value={f.stage} onChange={(e) => setF({ ...f, stage: e.target.value })} data-testid="er-filter-stage">
            <option value="open">Open Cases</option>
            <option value="">All Cases</option>
            {setup.stages.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
          </select>
        </label>
        <label className="text-sm">
          <span className="block text-xs text-slate-500">Category</span>
          <select className="input mt-0.5" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} data-testid="er-filter-category">
            <option value="">Every Category</option>
            {setup.categories.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
          </select>
        </label>
        <label className="text-sm">
          <span className="block text-xs text-slate-500">Search</span>
          <input type="search" className="input mt-0.5" value={f.q} maxLength={80} placeholder="Name, code or case number"
            onChange={(e) => setF({ ...f, q: e.target.value })} data-testid="er-filter-q" />
        </label>
        {setup.is_hr && (
          <button type="button" className="btn-secondary" onClick={excel} disabled={busy || !rows.length} data-testid="er-excel">
            {busy ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Download size={16} aria-hidden="true" />} Excel
          </button>
        )}
      </div>
      {list.isLoading ? <LoadingSpinner /> : list.isError ? <LoadError error={list.error} onRetry={list.refetch} compact />
        : !rows.length ? <EmptyState icon={Gavel} compact title="No Cases" testid="er-empty"
          text={f.q || f.category || f.stage !== 'open' ? 'Nothing matches these filters.' : 'No open case. A manager or HR raises one with Raise a Case.'} />
          : (
            <>
              <ul className="sm:hidden divide-y divide-slate-100" data-testid="er-cards">
                {rows.map((r) => (
                  <li key={r.id}>
                    <button type="button" className="w-full text-start py-3 space-y-1" onClick={() => onOpen(r.id)} data-testid={`er-card-${r.id}`}>
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-slate-900">{r.number}</span>
                        <span className="inline-flex items-center gap-1.5">{r.restricted && <RestrictedChip testid={`er-restricted-${r.id}`} />}<StageChip stage={r.stage} label={r.stage_label} /></span>
                      </div>
                      <p className="text-sm text-slate-700" dir="auto">{personText(r.employee)}</p>
                      <p className="text-xs text-slate-500">{r.category_label}{r.next_label ? ` · ${r.next_label} ${day(r.next_date)}` : ''}{r.suspended ? ' · Suspended' : ''}</p>
                    </button>
                  </li>
                ))}
              </ul>
              <div className="hidden sm:block overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead>
                    <tr className="text-start text-xs text-slate-500 border-b border-slate-100">
                      <th className="py-2 pe-3 text-start font-medium">Case</th>
                      <th className="py-2 pe-3 text-start font-medium">Person</th>
                      <th className="py-2 pe-3 text-start font-medium">Category</th>
                      <th className="py-2 pe-3 text-start font-medium">Stage</th>
                      <th className="py-2 pe-3 text-start font-medium">Next</th>
                      <th className="py-2 pe-3 text-end font-medium">Age</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.id} className="border-b border-slate-50 hover:bg-slate-50 cursor-pointer" onClick={() => onOpen(r.id)} data-testid={`er-row-${r.id}`}>
                        <td className="py-2 pe-3">
                          <button type="button" className="font-medium text-brand-700 hover:underline" onClick={(e) => { e.stopPropagation(); onOpen(r.id) }}>{r.number}</button>
                          {r.restricted && <span className="block mt-0.5"><RestrictedChip testid={`er-restricted-${r.id}`} /></span>}
                        </td>
                        <td className="py-2 pe-3" dir="auto">{personText(r.employee)}<span className="block text-xs text-slate-500">{r.employee?.department || ''}</span></td>
                        <td className="py-2 pe-3">{r.category_label}</td>
                        <td className="py-2 pe-3">
                          <StageChip stage={r.stage} label={r.stage_label} />
                          {r.outcome_label && <span className="block text-xs text-slate-500 mt-0.5">{r.outcome_label}</span>}
                          {r.suspended && <span className="block text-xs text-red-700 mt-0.5">Suspended</span>}
                        </td>
                        <td className="py-2 pe-3">{r.next_label ? <>{r.next_label}<span className="block text-xs text-slate-500">{day(r.next_date)}</span></> : '–'}</td>
                        <td className="py-2 pe-3 text-end tabular-nums">{r.age_days} d</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
    </section>
  )
}

function Raised({ onOpen }) {
  const list = useQuery({ queryKey: ['discipline-raised'], queryFn: () => api.get('/api/discipline/raised').then((r) => r.data) })
  const rows = list.data || []
  return (
    <section className="card p-4 space-y-3" data-testid="er-raised" aria-labelledby="er-raised-title">
      <h2 id="er-raised-title" className="text-base font-semibold text-slate-900">Cases You Raised</h2>
      {list.isLoading ? <LoadingSpinner /> : list.isError ? <LoadError error={list.error} onRetry={list.refetch} compact />
        : !rows.length ? <EmptyState icon={Gavel} compact title="None Yet" text="A case you raise shows here with its stage. HR keeps the details." />
          : (
            <ul className="divide-y divide-slate-100">
              {rows.map((r) => (
                <li key={r.id}>
                  <button type="button" className="w-full text-start py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1" onClick={() => onOpen(r.id)} data-testid={`er-raised-${r.id}`}>
                    <span className="font-medium text-slate-900">{r.number}</span>
                    <span className="text-sm text-slate-700" dir="auto">{personText(r.employee)}</span>
                    <span className="text-xs text-slate-500">{r.category_label} · {day(r.opened)}</span>
                    <span className="ms-auto"><StageChip stage={r.closed ? 'closed' : 'review'} label={r.outcome_label || r.stage_label} /></span>
                  </button>
                </li>
              ))}
            </ul>
          )}
    </section>
  )
}

// ─────────────────────────────────────────────────────────────── raising a case

function FilesInput({ files, setFiles, testid, label = 'Files (PDF or photos, up to 5)' }) {
  return (
    <label className="block text-sm">
      <span className="text-slate-700">{label}</span>
      <input type="file" multiple accept={ACCEPT} className="mt-1 block w-full text-sm" data-testid={testid}
        onChange={(e) => setFiles([...e.target.files].slice(0, 5))} />
      {files.length > 0 && <span className="mt-1 block text-xs text-slate-500">{files.map((x) => x.name).join(', ')}</span>}
    </label>
  )
}

function Err({ text, id }) {
  return text ? <span id={id} className="mt-1 block text-xs text-red-700">{text}</span> : null
}

function NewCase({ setup, onClose, onDone }) {
  const refresh = useRefresh()
  const [v, setV] = useState({ employee_id: '', category: '', incident_date: today(), place: '', description: '', witnesses: '', policy_id: '', clause: '' })
  const [q, setQ] = useState('')
  const [files, setFiles] = useState([])
  const [err, setErr] = useState({ fields: {}, text: '' })
  const people = useMemo(() => setup.people.filter((p) => !q.trim() || `${p.name} ${p.employee_code || ''}`.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 200), [setup.people, q])
  const set = (k) => (e) => setV({ ...v, [k]: e.target.value })
  const save = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('data', JSON.stringify({ ...v, employee_id: Number(v.employee_id) || null, policy_id: Number(v.policy_id) || null,
        witnesses: v.witnesses.split(',').map((x) => x.trim()).filter(Boolean) }))
      files.forEach((x) => fd.append('files', x))
      return api.post('/api/discipline/cases', fd).then((r) => r.data)
    },
    onSuccess: (c) => { toast.success(`Case ${c.number} raised`); refresh(); onDone(c) },
    onError: (e) => { const s = splitErrors(e, ['employee_id', 'category', 'incident_date', 'description', 'place', 'clause'], 'Could not raise the case'); setErr(s); if (s.text) toast.error(s.text) },
  })
  const fe = err.fields
  return (
    <Modal title="Raise a Case" titleId="er-new-title" onClose={onClose} testid="er-new-dialog">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate() }} noValidate>
        <p className="text-xs text-slate-500">{setup.is_hr ? 'The person is not told until you send a notice.' : 'HR reviews it first. The person is not told until HR sends a notice. You will see only its stage.'}</p>
        <div className="text-sm">
          <label htmlFor="er-person" className="text-slate-700">Person</label>
          <select id="er-person" className="input mt-1" value={v.employee_id} onChange={set('employee_id')} data-testid="er-new-person"
            aria-invalid={!!fe.employee_id} aria-describedby={fe.employee_id ? 'er-person-err' : undefined}>
            <option value="">Pick the person…</option>
            {people.map((p) => <option key={p.id} value={p.id}>{personText(p)}{p.department ? ` · ${p.department}` : ''}</option>)}
          </select>
          {setup.people.length > 15 && <input type="search" className="input mt-1 text-sm" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type a name or code to search" aria-label="Search people" maxLength={80} />}
          <Err text={fe.employee_id} id="er-person-err" />
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm">
            <span className="text-slate-700">Category</span>
            <select className="input mt-1" value={v.category} onChange={set('category')} data-testid="er-new-category" aria-invalid={!!fe.category}>
              <option value="">Pick one…</option>
              {setup.categories.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
            </select>
            <Err text={fe.category} />
          </label>
          <label className="block text-sm">
            <span className="text-slate-700">Date of the Incident</span>
            <input type="date" className="input mt-1" value={v.incident_date} max={today()} onChange={set('incident_date')} data-testid="er-new-date" aria-invalid={!!fe.incident_date} />
            <Err text={fe.incident_date} />
          </label>
        </div>
        <label className="block text-sm">
          <span className="text-slate-700">Where</span>
          <input className="input mt-1" value={v.place} maxLength={200} onChange={set('place')} placeholder="e.g. Line 2, the canteen" data-testid="er-new-place" />
        </label>
        <label className="block text-sm">
          <span className="text-slate-700">What Happened</span>
          <textarea className="input mt-1 min-h-[96px]" value={v.description} maxLength={5000} onChange={set('description')} data-testid="er-new-description"
            placeholder="The facts: what, when, who saw it (at least 10 characters)" aria-invalid={!!fe.description} />
          <Err text={fe.description} />
        </label>
        <label className="block text-sm">
          <span className="text-slate-700">Witnesses</span>
          <input className="input mt-1" value={v.witnesses} maxLength={600} onChange={set('witnesses')} placeholder="Names, separated by commas" data-testid="er-new-witnesses" />
        </label>
        {setup.is_hr && setup.policies?.length > 0 && (
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-sm">
              <span className="text-slate-700">Policy Breached</span>
              <select className="input mt-1" value={v.policy_id} onChange={set('policy_id')} data-testid="er-new-policy">
                <option value="">None picked</option>
                {setup.policies.map((p) => <option key={p.id} value={p.id}>{p.name}{p.version ? ` (v${p.version})` : ''}</option>)}
              </select>
            </label>
            <label className="block text-sm">
              <span className="text-slate-700">Clause</span>
              <input className="input mt-1" value={v.clause} maxLength={2000} onChange={set('clause')} placeholder="e.g. 4.2 Leaving the line" />
            </label>
          </div>
        )}
        <FilesInput files={files} setFiles={setFiles} testid="er-new-files" label="Evidence (PDF or photos, up to 5)" />
        <FormError text={err.text} testid="er-new-error" />
        <div className="flex justify-end gap-2 pt-1">
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="er-new-save">
            {save.isPending && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} Raise the Case
          </button>
        </div>
      </form>
    </Modal>
  )
}

// ─────────────────────────────────────────────────────────────── one case

const PROVED = [['proved', 'Proved'], ['partly', 'Partly Proved'], ['not_proved', 'Not Proved']]
const RESULTS = [['upheld', 'Keep the Penalty'], ['modified', 'Change the Penalty'], ['set_aside', 'Set the Penalty Aside']]

// What a handler (or the officer / the appeal authority) can do next; `can` comes from the server
function actionsFor(c) {
  const k = c.can || {}
  const sent = c.events.some((e) => e.kind === 'show_cause')
  const viaDecide = c.stage !== 'inquiry'
  return [
    k.review && { key: 'counsel', label: 'Counselled', step: 'review', fixed: { action: 'counsel' },
      help: 'Talked it through: the case closes. No letter unless you ask for one.',
      fields: [['text', 'What was said', 'textarea', true], ['letter', 'Send the person a letter too', 'checkbox'], ['lang', 'Letter language', 'lang']] },
    k.review && { key: 'no_case', label: 'No Case', step: 'review', fixed: { action: 'no_case' }, help: 'Nothing to answer: the case closes and the person is not told.',
      fields: [['text', 'Why (optional)', 'textarea']] },
    k.show_cause && { key: 'show_cause', label: sent ? 'Another Show-Cause' : 'Show-Cause Notice', step: 'show-cause', primary: !sent,
      help: 'The written charges. The person gets the letter in their language and replies under My Cases.',
      fields: [['charges', 'The charges', 'textarea', true], ['reply_days', 'Days to reply', 'number'], ['shared', 'Evidence the person sees', 'evidence'], ['lang', 'Letter language', 'lang']] },
    k.statement && { key: 'statement', label: 'Record Their Statement', step: 'statement', help: 'Taken in person, or that they refused to give one.',
      fields: [['text', 'Their statement', 'textarea', true]] },
    k.decide && { key: 'accept', label: 'Accept the Reply', step: 'decide', fixed: { action: 'accept' }, help: 'The case closes; the person gets a letter.',
      fields: [['text', 'Note', 'textarea'], ['lang', 'Letter language', 'lang']] },
    k.decide && { key: 'inquiry', label: 'Order an Inquiry', step: 'decide', fixed: { action: 'inquiry' }, primary: sent,
      help: 'Needed before a major penalty (suspension, stopping an increment or promotion, termination).',
      fields: [['officer_id', 'Inquiry officer', 'person', true], ['hearing_at', 'First hearing', 'datetime', true], ['where', 'Where', 'text'],
        ['co_worker', 'Co-worker helping the person', 'text'], ['lang', 'Letter language', 'lang']] },
    (k.penalty || k.decide) && { key: 'penalty', label: 'Give a Penalty', step: viaDecide ? 'decide' : 'penalty', fixed: viaDecide ? { action: 'penalty' } : {}, penalty: true,
      help: k.major ? 'After the findings: any penalty on the list.' : 'Without an inquiry: a warning (or a fine where the law allows it).',
      fields: [['reason', 'Why (the record of the investigation)', 'textarea', true], ['appeal_authority_id', 'Who hears an appeal', 'person'], ['lang', 'Letter language', 'lang']] },
    k.hearing && { key: 'hearing', label: 'Add a Hearing', step: 'hearing', fields: [['hearing_at', 'When', 'datetime', true], ['where', 'Where', 'text'], ['text', 'Note', 'textarea']] },
    k.findings && { key: 'minutes', label: 'Minutes', files: 'minutes', fields: [['text', 'Minutes of the hearing', 'textarea'], ['files', 'Files', 'files']] },
    k.findings && { key: 'findings', label: 'Findings', files: 'findings', help: 'The inquiry officer\'s report. A major penalty needs it.',
      fields: [['proved', 'The charges are', 'select', true, PROVED], ['text', 'Findings', 'textarea'], ['files', 'Files', 'files']] },
    k.suspend && { key: 'suspend', label: 'Suspend Pending Inquiry', step: 'suspend', danger: true,
      help: 'Punches and gate passes stop. In India the subsistence allowance starts once another HR Head approves.',
      fields: [['start', 'From', 'date', true], ['text', 'Why', 'textarea'], ['lang', 'Letter language', 'lang']] },
    k.approve_suspension && { key: 'approve_suspension', label: 'Approve the Allowance', step: 'suspension-approve',
      help: 'The subsistence allowance (50% of pay for each absent day for the first 90 days, then 75%) goes to payroll.', fields: [] },
    k.end_suspension && { key: 'end_suspension', label: 'End the Suspension', step: 'suspension-end', fields: [['end', 'Last day suspended', 'date', true], ['lang', 'Letter language', 'lang']] },
    k.end_suspension && { key: 'delay', label: 'Delay by the Person', step: 'delay', help: 'Days the inquiry was held up by the person: the allowance stays at the lower rate for them.',
      fields: [['days', 'Days', 'number', true], ['text', 'What caused it', 'textarea', true]] },
    k.appeal_decide && { key: 'appeal', label: 'Decide the Appeal', step: 'appeal-decision', primary: true, appeal: true,
      fields: [['result', 'Decision', 'select', true, RESULTS], ['text', 'Why', 'textarea', true], ['lang', 'Letter language', 'lang']] },
    k.note && { key: 'note', label: 'Add a Note', files: 'note', fields: [['text', 'Note (staff only)', 'textarea'], ['files', 'Files', 'files']] },
    k.settings && c.stage !== 'closed' && { key: 'evidence', label: 'Add Evidence', evidence: true, fields: [['files', 'Files', 'files', true]] },
    k.close && { key: 'close', label: 'Close the Case', step: 'close', danger: true,
      fields: [['outcome', 'Outcome', 'select', true, [['withdrawn', 'Withdrawn'], ['no_case', 'Not Proved / No Case']]], ['text', 'Why', 'textarea', true], ['lang', 'Letter language', 'lang']] },
  ].filter(Boolean)
}

function CaseDialog({ id, setup, onClose }) {
  const q = useQuery({ queryKey: ['discipline-case', String(id)], queryFn: () => api.get(`/api/discipline/cases/${id}`).then((r) => r.data), retry: false })
  const [act, setAct] = useState(null)
  const refresh = useRefresh()
  const c = q.data
  return (
    <Modal title={c ? `Case ${c.number}` : 'Case'} titleId="er-case-title" onClose={onClose} wide testid="er-case">
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} fallback="Could not open the case" />
        : c.role === 'raiser' ? <RaiserView c={c} /> : (
          <div className="space-y-5">
            <CaseHead c={c} />
            <Actions c={c} onPick={setAct} />
            <div className="grid gap-5 lg:grid-cols-5">
              <div className="space-y-5 lg:col-span-3">
                <Details c={c} />
                <Timeline c={c} />
              </div>
              <div className="space-y-5 lg:col-span-2">
                {c.role === 'handler' && <CaseAccessCard kind="discipline" caseId={c.id} onChanged={refresh} className="rounded-lg border border-slate-200 p-3" />}
                <Penalties c={c} />
                <History c={c} />
              </div>
            </div>
          </div>
        )}
      {act && <ActionDialog c={c} a={act} setup={setup} onClose={() => setAct(null)} />}
    </Modal>
  )
}

function RaiserView({ c }) {
  return (
    <div className="space-y-3 text-sm" data-testid="er-case-status">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-900" dir="auto">{personText(c.employee)}</span>
        <StageChip stage={c.closed ? 'closed' : 'review'} label={c.stage_label} />
        {c.outcome_label && <span className="text-slate-600">{c.outcome_label}</span>}
      </div>
      <p className="text-slate-600">{c.category_label} · raised {day(c.opened)}{c.closed ? ` · closed ${day(c.closed)}` : ''}</p>
      <p className="text-xs text-slate-500">HR handles the case. Its details, the person's reply and any penalty stay with HR.</p>
    </div>
  )
}

function CaseHead({ c }) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-base font-semibold text-slate-900" dir="auto">{personText(c.employee)}</span>
        <StageChip stage={c.stage} label={c.stage_label} testid="er-case-stage" />
        {c.restricted && <RestrictedChip testid="er-case-restricted" />}
        {c.outcome_label && <span className="text-sm text-slate-600" data-testid="er-case-outcome">{c.outcome_label}</span>}
        <span className="ms-auto text-xs text-slate-500">You: {ROLE_NAMES[c.role] || c.role}</span>
      </div>
      <p className="text-sm text-slate-600">{[c.employee?.designation, c.employee?.department, c.category_label, c.country].filter(Boolean).join(' · ')}</p>
      {c.next_label && <p className="text-sm text-slate-700"><span className="font-medium">{c.next_label}:</span> {c.next_date?.length > 10 ? when(c.next_date) : day(c.next_date)}</p>}
      {c.suspended && (
        <p className="flex items-start gap-1.5 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="er-case-suspended">
          <ShieldAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>Suspended from {day(c.suspended_from)}.{c.country === 'IN' && (c.suspension_approved ? ' Subsistence allowance approved.'
            : c.can?.approve_suspension ? ' The subsistence allowance waits for an HR Head: you may approve it.'
              : ' The subsistence allowance waits for another HR Head.')}
            {c.worker_delay_days ? ` ${c.worker_delay_days} days of delay by the person.` : ''}</span>
        </p>
      )}
    </div>
  )
}

function Actions({ c, onPick }) {
  const list = actionsFor(c)
  if (!list.length) return null
  return (
    <div className="flex flex-wrap gap-2" data-testid="er-actions">
      {list.map((a) => (
        <button key={a.key} type="button" onClick={() => onPick(a)} data-testid={`er-action-${a.key}`}
          className={a.primary ? 'btn-primary' : a.danger ? 'btn-secondary text-red-700' : 'btn-secondary'}>{a.label}</button>
      ))}
    </div>
  )
}

async function fetchFile(url, name) {
  const err = await downloadFile(url, undefined, name, 'Could not open the file')
  if (err) toast.error(err)
}

function FileLinks({ files, base, testid }) {
  if (!files?.length) return null
  return (
    <ul className="mt-1 flex flex-wrap gap-2" data-testid={testid}>
      {files.map((f, i) => (
        <li key={i}>
          <button type="button" className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50 min-h-8"
            onClick={() => fetchFile(`${base}/${i}`, f.name)}>
            <Paperclip size={12} aria-hidden="true" /> <span dir="auto">{f.name}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function Details({ c }) {
  return (
    <section aria-labelledby="er-details" className="space-y-2">
      <h3 id="er-details" className="text-sm font-semibold text-slate-900">What Happened</h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
        <dt className="text-slate-500">Incident</dt><dd>{day(c.incident_date)}{c.place ? ` · ${c.place}` : ''}</dd>
        <dt className="text-slate-500">Raised by</dt><dd dir="auto">{c.raised_by || '–'} ({c.raised_as === 'hr' ? 'HR' : c.raised_as === 'committee' ? 'Grievance Committee' : 'Manager'}), {day(c.opened)}</dd>
        {c.witnesses.length > 0 && <><dt className="text-slate-500">Witnesses</dt><dd dir="auto">{c.witnesses.map((w) => w.name).join(', ')}</dd></>}
        {c.policy && <><dt className="text-slate-500">Policy</dt><dd>{c.policy.name}{c.policy.version ? ` (v${c.policy.version})` : ''}{c.clause ? ` · ${c.clause}` : ''}</dd></>}
        {c.inquiry_officer && <><dt className="text-slate-500">Inquiry officer</dt><dd dir="auto">{c.inquiry_officer}{c.co_worker ? ` · co-worker ${c.co_worker}` : ''}</dd></>}
        {c.appeal_authority && <><dt className="text-slate-500">Appeal authority</dt><dd dir="auto">{c.appeal_authority}{c.appeal_due ? ` · until ${day(c.appeal_due)}` : ''}</dd></>}
      </dl>
      <p className="whitespace-pre-wrap rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-800" dir="auto" data-testid="er-case-description">{c.description}</p>
      <FileLinks files={c.files} base={`/api/discipline/cases/${c.id}/files/case`} testid="er-case-files" />
    </section>
  )
}

function Timeline({ c }) {
  return (
    <section aria-labelledby="er-timeline" className="space-y-2">
      <h3 id="er-timeline" className="text-sm font-semibold text-slate-900">Timeline</h3>
      <ol className="space-y-3 border-s border-slate-200 ps-4" data-testid="er-timeline">
        {[...c.events].reverse().map((e) => (
          <li key={e.id} className="relative" data-testid={`er-event-${e.kind}`}>
            <span className="absolute -start-[21px] top-1.5 h-2.5 w-2.5 rounded-full bg-slate-300 ring-2 ring-white" aria-hidden="true" />
            <p className="text-sm"><span className="font-medium text-slate-900">{e.label}</span>
              <span className="text-xs text-slate-500"> · {when(e.at)}{e.by ? ` · ${e.by}` : ''}</span></p>
            {e.hearing_at && <p className="text-sm text-slate-700">On {when(e.hearing_at)}{e.data?.where ? `, ${e.data.where}` : ''}</p>}
            {e.data?.proved && <p className="text-sm text-slate-700">Charges: {(PROVED.find(([k]) => k === e.data.proved) || [])[1]}</p>}
            {e.data?.result && <p className="text-sm text-slate-700">{(RESULTS.find(([k]) => k === e.data.result) || [])[1]}</p>}
            {e.data?.days != null && e.kind === 'delay' && <p className="text-sm text-slate-700">{e.data.days} days</p>}
            {e.text && <p className="whitespace-pre-wrap text-sm text-slate-700" dir="auto">{e.text}</p>}
            {e.document && (
              <button type="button" className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline min-h-8"
                onClick={() => fetchFile(`/api/documents/download/${e.document}`, e.document)} data-testid={`er-letter-${e.id}`}>
                <FileText size={13} aria-hidden="true" /> Letter{e.lang ? ` (${e.lang.toUpperCase()})` : ''}
              </button>
            )}
            {e.acknowledged_at && <p className="text-xs text-emerald-700">Received by the person {when(e.acknowledged_at)}</p>}
            <FileLinks files={e.files} base={`/api/discipline/cases/${c.id}/files/${e.id}`} />
          </li>
        ))}
      </ol>
    </section>
  )
}

const P_STATUS = { given: 'Given', proposed: 'Waiting for an HR Head', approved: 'Approved for Payroll', cancelled: 'Cancelled' }

function Penalties({ c }) {
  const refresh = useRefresh()
  const [refusing, setRefusing] = useState(null)
  const [why, setWhy] = useState('')
  const decide = useMutation({
    mutationFn: ({ id, ok }) => api.post(`/api/discipline/penalties/${id}/${ok ? 'approve' : 'refuse'}`, ok ? {} : { text: why }),
    onSuccess: (_, v) => { toast.success(v.ok ? 'Approved: it goes to payroll' : 'Refused'); setRefusing(null); setWhy(''); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not save').toast),
  })
  const list = c.penalties.filter((p) => p.kind !== 'subsistence')
  const sa = c.penalties.filter((p) => p.kind === 'subsistence')
  if (!list.length && !sa.length) return null
  return (
    <section aria-labelledby="er-penalties" className="space-y-2" data-testid="er-penalties">
      <h3 id="er-penalties" className="text-sm font-semibold text-slate-900">Penalties</h3>
      <ul className="space-y-2">
        {list.map((p) => (
          <li key={p.id} className="rounded-lg border border-slate-200 px-3 py-2 text-sm" data-testid={`er-penalty-${p.id}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-slate-900">{p.label}</span>
              <span className={`text-xs ${p.status === 'cancelled' ? 'text-slate-500 line-through' : p.status === 'proposed' ? 'text-amber-800' : 'text-slate-600'}`}>{P_STATUS[p.status] || p.status}</span>
            </div>
            <p className="text-xs text-slate-600">
              {[p.amount != null && `Amount ${Number(p.amount).toLocaleString(undefined, { maximumFractionDigits: 2 })}`, p.days != null && `${p.days} days`,
                p.starts_on && `from ${day(p.starts_on)}`, p.ends_on && `to ${day(p.ends_on)}`, p.month && `payroll ${p.month}/${p.year}`,
                p.expires_on && (p.expired ? `expired ${day(p.expires_on)}` : `counts until ${day(p.expires_on)}`)].filter(Boolean).join(' · ')}
            </p>
            {p.status === 'proposed' && c.role === 'handler' && !p.can_approve && (
              <p className="mt-1 text-xs text-slate-500" data-testid="er-penalty-other-head">Another HR Head approves this: you proposed it.</p>
            )}
            {p.status === 'proposed' && p.can_approve && (
              refusing === p.id ? (
                <div className="mt-2 space-y-2">
                  <label className="block text-xs text-slate-700">Why it is refused
                    <input className="input mt-1 text-sm" value={why} onChange={(e) => setWhy(e.target.value)} maxLength={1000} data-testid="er-penalty-why" />
                  </label>
                  <div className="flex gap-2">
                    <button type="button" className="btn-secondary text-sm" onClick={() => setRefusing(null)}>Cancel</button>
                    <button type="button" className="btn-secondary text-sm text-red-700" disabled={decide.isPending || why.trim().length < 3}
                      onClick={() => decide.mutate({ id: p.id, ok: false })} data-testid="er-penalty-refuse-save">Refuse</button>
                  </div>
                </div>
              ) : (
                <div className="mt-2 flex gap-2">
                  <button type="button" className="btn-primary text-sm" disabled={decide.isPending} onClick={() => decide.mutate({ id: p.id, ok: true })} data-testid="er-penalty-approve">Approve</button>
                  <button type="button" className="btn-secondary text-sm" onClick={() => setRefusing(p.id)} data-testid="er-penalty-refuse">Refuse</button>
                </div>
              )
            )}
          </li>
        ))}
      </ul>
      {sa.length > 0 && (
        <p className="text-xs text-slate-600" data-testid="er-subsistence">
          Subsistence allowance to payroll: {sa.map((p) => `${p.days} days in ${p.month}/${p.year}`).join(', ')}
        </p>
      )}
    </section>
  )
}

function History({ c }) {
  if (!c.history.length) return null
  return (
    <section aria-labelledby="er-history" className="space-y-2" data-testid="er-history">
      <h3 id="er-history" className="text-sm font-semibold text-slate-900">Earlier Cases</h3>
      <ul className="space-y-2 text-sm">
        {c.history.map((h) => (
          <li key={h.id} className="rounded-lg bg-slate-50 px-3 py-2">
            <p><span className="font-medium">{h.number}</span> · {h.category_label} · {day(h.opened)}</p>
            <p className="text-xs text-slate-600">{h.outcome_label || h.stage_label}{h.penalties.length ? ` · ${h.penalties.map((p) => `${p.label}${p.expired ? ' (expired)' : ''}`).join(', ')}` : ''}</p>
          </li>
        ))}
      </ul>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────── a step's form

const PENALTY_FIELDS = {
  fine: [['amount', 'Amount', 'number', true]],
  suspension: [['days', 'Days without pay', 'number', true], ['start', 'From', 'date', true]],
  stop_increment: [['months', 'For how many months', 'number', true]],
  stop_promotion: [['months', 'For how many months', 'number', true]],
  termination: [['last_day', 'Last working day', 'date', true]],
}

function ActionDialog({ c, a, onClose }) {
  const refresh = useRefresh()
  const [v, setV] = useState({ reply_days: '', shared: [], kind: '' })
  const [files, setFiles] = useState([])
  const [err, setErr] = useState({ fields: {}, text: '' })
  const kinds = (c.penalty_kinds || []).filter((p) => a.appeal || c.can?.major || p.minor)
  const showPenalty = a.penalty || (a.appeal && v.result === 'modified')
  const fields = [
    ...(showPenalty ? [['kind', 'Penalty', 'select', true, kinds.map((p) => [p.key, p.label])], ...(PENALTY_FIELDS[v.kind] || [])] : []),
    ...a.fields,
  ]
  const save = useMutation({
    mutationFn: () => {
      const data = { ...(a.fixed || {}) }
      for (const [name, , type] of fields) {
        if (type === 'files') continue
        const x = v[name]
        data[name] = type === 'number' ? (x === '' || x == null ? null : Number(x)) : type === 'person' ? (Number(x) || null) : x
      }
      if (a.evidence || a.files) {
        const fd = new FormData()
        if (a.files) fd.append('data', JSON.stringify(data))
        files.forEach((f) => fd.append('files', f))
        return api.post(a.evidence ? `/api/discipline/cases/${c.id}/evidence` : `/api/discipline/cases/${c.id}/${a.files}/files`, fd)
      }
      return api.post(`/api/discipline/cases/${c.id}/${a.step}`, data)
    },
    onSuccess: () => { toast.success('Saved'); refresh(); onClose() },
    onError: (e) => { const s = splitErrors(e, fields.map(([n]) => n), 'Could not save'); setErr(s); if (s.text) toast.error(s.text) },
  })
  const fe = err.fields
  const set = (name, x) => setV((o) => ({ ...o, [name]: x }))
  return (
    <Modal title={a.label} titleId="er-act-title" onClose={onClose} testid="er-act">
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        {a.help && <p className="text-xs text-slate-500">{a.help}</p>}
        {showPenalty && c.limits?.fine_cap != null && v.kind === 'fine' && <p className="text-xs text-slate-600">At most {c.limits.fine_cap.toLocaleString()} (5 days' pay)</p>}
        {showPenalty && v.kind === 'termination' && (
          <p className="flex items-start gap-1.5 rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800">
            <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> This also opens the person's exit (termination) for the full and final settlement.
          </p>
        )}
        {fields.map(([name, label, type, required, options]) => (
          <FieldInput key={name} c={c} name={name} label={label} type={type} required={required} options={options}
            value={v[name]} onChange={(x) => set(name, x)} files={files} setFiles={setFiles} error={fe[name]} />
        ))}
        {!fields.length && <p className="text-sm text-slate-700">Confirm to go ahead.</p>}
        <FormError text={err.text} testid="er-act-error" />
        <div className="flex justify-end gap-2 pt-1">
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className={a.danger ? 'btn-primary bg-red-700 hover:bg-red-800' : 'btn-primary'} disabled={save.isPending} data-testid="er-act-save">
            {save.isPending && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} {a.label}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function FieldInput({ c, name, label, type, required, options, value, onChange, files, setFiles, error }) {
  const id = `er-f-${name}`
  const common = { id, 'data-testid': id, 'aria-invalid': !!error, 'aria-describedby': error ? `${id}-err` : undefined }
  const lab = <span className="text-slate-700">{label}{required && <span className="text-red-700" aria-hidden="true"> *</span>}</span>
  if (type === 'checkbox') {
    return (
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} {...common} /> {label}
      </label>
    )
  }
  if (type === 'files') return <FilesInput files={files} setFiles={setFiles} testid={id} label={label} />
  if (type === 'evidence') {
    if (!c.files.length) return null
    const chosen = value || []
    return (
      <fieldset className="text-sm">
        <legend className="text-slate-700">{label}</legend>
        {c.files.map((f, i) => (
          <label key={i} className="mt-1 flex items-center gap-2">
            <input type="checkbox" checked={chosen.includes(i)} data-testid={`${id}-${i}`}
              onChange={(e) => onChange(e.target.checked ? [...chosen, i] : chosen.filter((x) => x !== i))} />
            <span dir="auto">{f.name}</span>
          </label>
        ))}
      </fieldset>
    )
  }
  let input
  if (type === 'textarea') input = <textarea className="input mt-1 min-h-[88px]" maxLength={5000} value={value || ''} onChange={(e) => onChange(e.target.value)} {...common} />
  else if (type === 'select' || type === 'lang') {
    const opts = type === 'lang' ? LETTER_LANGS : options
    input = (
      <select className="input mt-1" value={value || ''} onChange={(e) => onChange(e.target.value)} {...common}>
        {type === 'select' && <option value="">Pick one…</option>}
        {opts.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
    )
  } else if (type === 'person') {
    return (
      <div className="text-sm">
        <label htmlFor={id}>{lab}</label>
        <EmployeePick value={value || ''} onChange={(e) => onChange(e.target.value)} exclude={c.employee?.id} id={id} testid={id}
          placeholder="Pick a person…" aria-invalid={!!error} className="input mt-1" />
        <Err text={error} id={`${id}-err`} />
      </div>
    )
  } else {
    const t = type === 'datetime' ? 'datetime-local' : type
    input = <input type={t} className="input mt-1" value={value ?? ''} onChange={(e) => onChange(e.target.value)} min={t === 'number' ? 0 : undefined} {...common} />
  }
  return (
    <label className="block text-sm" htmlFor={id}>
      {lab}
      {input}
      <Err text={error} id={`${id}-err`} />
    </label>
  )
}

// ─────────────────────────────────────────────────────────────── the rules

const RULES = [
  ['reply_days', 'Days to reply to a show-cause notice'], ['appeal_days', 'Days to appeal a penalty'],
  ['warning_months', 'Months a warning counts'], ['fine_days', "Fine cap (days' pay, UAE)"],
  ['sa_first_days', 'Subsistence allowance: first days at the lower rate'], ['sa_first_pct', 'Lower rate (% of pay)'],
  ['sa_after_pct', 'Rate after that (% of pay)'], ['suspension_alert_days', 'Alert HR after this many days suspended'],
]

function RulesDialog({ setup, onClose }) {
  const qc = useQueryClient()
  const cur = setup.settings || {}
  const [v, setV] = useState({ ...cur, IN: cur.suspension_days?.IN ?? '', AE: cur.suspension_days?.AE ?? '' })
  const [err, setErr] = useState({ fields: {}, text: '' })
  const save = useMutation({
    mutationFn: () => {
      const body = Object.fromEntries(RULES.map(([k]) => [k, v[k] === '' ? null : Number(v[k])]))
      body.suspension_days = { IN: Number(v.IN), AE: Number(v.AE) }
      return api.put('/api/discipline/settings', body)
    },
    onSuccess: () => { toast.success('Rules saved'); qc.invalidateQueries({ queryKey: ['discipline-setup'] }); onClose() },
    onError: (e) => setErr(splitErrors(e, [...RULES.map(([k]) => k), 'suspension_days'], 'Could not save the rules')),
  })
  return (
    <Modal title="Disciplinary Rules" titleId="er-rules-title" onClose={onClose} testid="er-rules">
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <p className="text-xs text-slate-500">India's standing orders and the UAE labour law set the outer limits; these are the company's own.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          {RULES.map(([k, label]) => (
            <label key={k} className="block text-sm">
              <span className="text-slate-700">{label}</span>
              <input type="number" min={0} className="input mt-1" value={v[k] ?? ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} data-testid={`er-rule-${k}`} aria-invalid={!!err.fields[k]} />
              <Err text={err.fields[k]} />
            </label>
          ))}
          <label className="block text-sm">
            <span className="text-slate-700">Most suspension days as a penalty: India</span>
            <input type="number" min={1} className="input mt-1" value={v.IN} onChange={(e) => setV({ ...v, IN: e.target.value })} />
          </label>
          <label className="block text-sm">
            <span className="text-slate-700">Most suspension days as a penalty: UAE</span>
            <input type="number" min={1} className="input mt-1" value={v.AE} onChange={(e) => setV({ ...v, AE: e.target.value })} />
            <Err text={err.fields.suspension_days} />
          </label>
        </div>
        <FormError text={err.text} />
        <div className="flex justify-end gap-2 pt-1">
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="er-rules-save">
            {save.isPending && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} Save Rules
          </button>
        </div>
      </form>
    </Modal>
  )
}
