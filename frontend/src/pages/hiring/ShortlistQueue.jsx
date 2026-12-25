/* §70 (REC-02/05/06): the hiring manager's (or their stand-in's) tasks: adverts to approve and screened applicants to
 * shortlist, due in working days. /hiring/shortlist (HR and managers) and /my-hiring (a stand-in with any role).
 *   GET /api/recruit/shortlist[?vacancy_id]   POST /api/recruit/shortlist/{id}/decide {decision, reason_code, note}
 *   GET /api/recruit/shortlist/{id}/files/{fid} (the resume, logged) */
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, ListChecks, Loader2, Megaphone, ThumbsDown, ThumbsUp, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { useAuth } from '../../context/AuthContext'
import { useWide } from '../../components/ai/common'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { Modal } from '../../components/salaryCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { fmtDay, fmtWhen } from '../../components/journeyCommon'
import { Badge, Empty, EMPLOYMENT, Field, FileList, PRESCREEN, ReasonField, ScreeningBadge, money } from '../../components/hiringCommon'
import { plural } from '../../services/plural'
import { rejectErrs, req } from './interviewCommon'
import { AdvertDecision, AdvertText } from './AdvertApproval'
import { useShortlist, decidesFor as mine } from './ShortlistBadge'

function Due({ r }) {
  return r.overdue
    ? <Badge tone="amber" testid="shortlist-overdue">Overdue · due {fmtDay(r.due_on)}</Badge>
    : <Badge tone="blue" testid="shortlist-due">Due {fmtDay(r.due_on)}</Badge>
}

const facts = (a) => [a.city, a.experience_years !== null && a.experience_years !== undefined ? `${a.experience_years} yr` : null,
  a.current_employer ? `at ${a.current_employer}` : null, a.notice_days !== null && a.notice_days !== undefined ? `notice ${a.notice_days} d` : null].filter(Boolean)
const answerText = (x) => (x === true || x === 'yes' ? 'Yes' : x === false || x === 'no' ? 'No' : x === null || x === undefined || x === '' ? '—' : String(x))

function NotSuitable({ r, codes, onClose }) {
  const qc = useQueryClient()
  const [code, setCode] = useState('')
  const [note, setNote] = useState('')
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const send = useMutation({
    mutationFn: () => api.post(`/api/recruit/shortlist/${r.id}/decide`, { decision: 'reject', reason_code: code, note: note.trim() || null }).then((x) => x.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${r.applicant.name}: not suitable`); onClose() },
    onError: (e) => {
      if (e?.response?.status === 409) { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.error(errorText(e, 'This applicant is no longer waiting for you')); onClose(); return }
      const x = splitErrors(e, ['reason_code', 'reason', 'note'], 'Could not save your decision')
      setErrs({ ...x.fields, ...(x.fields.reason ? { note: x.fields.reason } : {}) }); setErr(x.text); toast.error(x.toast); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const es = rejectErrs(code, note)
    if (es.reason) { es.note = es.reason; delete es.reason }
    if (note.trim().length > 500) es.note = 'Keep it to 500 characters'
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    send.mutate()
  }
  return (
    <Modal title={`Not Suitable: ${r.applicant.name}`} titleId="not-suitable-title" onClose={() => confirmDiscard(!!code || !!note.trim()) && onClose()} testid="shortlist-reject-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-600">{r.vacancy.title}. The candidate is not told now: HR sends a polite regret letter later, and it never gives the reason.</p>
        <ReasonField id="sl-code" value={code} codes={codes} error={errs.reason_code} testid="shortlist-reject-code"
          onChange={(c) => { setCode(c); setErrs({}); setErr('') }} />
        <Field id="sl-note" label={code === 'other' ? req('Why') : 'Note for HR'} hint={code === 'other' ? 'kept inside HR' : 'optional; kept inside HR'} error={errs.note}>
          <textarea id="sl-note" className="input" rows={2} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); setErrs((x) => ({ ...x, note: '' })) }}
            data-testid="shortlist-reject-note" {...invalidProps('sl-note', errs.note)} />
        </Field>
        <FormError text={err} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={() => confirmDiscard(!!code || !!note.trim()) && onClose()}>Cancel</button>
          <button type="submit" className="btn bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-500/30" disabled={send.isPending} data-testid="shortlist-reject-save">
            {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ThumbsDown size={15} aria-hidden="true" />} {send.isPending ? 'Saving…' : 'Not Suitable'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function Decide({ r, codes, can, hr, full = false }) {
  const qc = useQueryClient()
  const [rejecting, setRejecting] = useState(false)
  const yes = useMutation({
    mutationFn: () => api.post(`/api/recruit/shortlist/${r.id}/decide`, { decision: 'shortlist' }).then((x) => x.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${r.applicant.name} shortlisted: HR invites them to the interview`) },
    onError: (e) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.error(errorText(e, 'Could not shortlist them')) },
  })
  if (!can) {
    return (
      <p className="text-xs text-slate-600" data-testid="shortlist-waiting">Waiting for {r.manager_name || 'the hiring manager'}
        {hr && <> · <Link to={`/hiring/applicants/${r.applicant.id}?application=${r.application_id}`} className="text-brand-700 underline">Open</Link></>}</p>
    )
  }
  const w = full ? 'flex-1 sm:flex-none justify-center' : ''
  return (
    <div className="flex flex-wrap gap-2">
      <button type="button" className={`btn-primary min-h-11 lg:min-h-9 ${w}`} onClick={() => yes.mutate()} disabled={yes.isPending}
        aria-label={`Shortlist ${r.applicant.name}`} data-testid="shortlist-decide-yes">
        {yes.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ThumbsUp size={15} aria-hidden="true" />} Shortlist
      </button>
      <button type="button" className={`btn-secondary min-h-11 lg:min-h-9 ${w}`} onClick={() => setRejecting(true)} disabled={yes.isPending}
        aria-label={`${r.applicant.name} is not suitable`} data-testid="shortlist-decide-no">
        <ThumbsDown size={15} aria-hidden="true" /> Not Suitable
      </button>
      {rejecting && <NotSuitable r={r} codes={codes} onClose={() => setRejecting(false)} />}
    </div>
  )
}

// answers, summary, pre-screen notes and HR's note: on the card, or in a table row's details
function Details({ r }) {
  const p = r.prescreen
  return (
    <div className="space-y-2 text-sm text-slate-700 [overflow-wrap:anywhere]">
      {r.summary && <p>{r.summary}</p>}
      {(r.applicant.skills || []).length > 0 && <ul className="flex flex-wrap gap-1" aria-label="Skills">{r.applicant.skills.map((s) => <li key={s}><Badge>{s}</Badge></li>)}</ul>}
      {p?.notes && <p><span className="text-slate-500">Pre-screen notes ({p.by_name || 'HR'}):</span> <span className="whitespace-pre-wrap">{p.notes}</span></p>}
      {r.note && <p><span className="text-slate-500">Note from {r.sent_by_name || 'HR'}:</span> {r.note}</p>}
      {(r.answers || []).length > 0 && (
        <details>
          <summary className="cursor-pointer text-brand-700 min-h-11 sm:min-h-0 flex items-center">Screening Answers ({r.answers.length})</summary>
          <dl className="mt-1 grid gap-x-4 gap-y-1 sm:grid-cols-[1fr_auto]">
            {r.answers.map((x, i) => <div key={i} className="contents"><dt className="text-slate-600">{x.question}</dt><dd className="font-medium text-slate-900">{answerText(x.answer)}</dd></div>)}
          </dl>
        </details>
      )}
    </div>
  )
}

function Fit({ r }) {
  const p = r.prescreen
  return (
    <div className="flex flex-wrap gap-1">
      {r.score !== null && r.score !== undefined && <Badge tone={r.score >= 70 ? 'green' : r.score >= 40 ? 'amber' : 'slate'} title="Match score (0–100)">Score {Math.round(r.score)}</Badge>}
      {r.screening === 'passed' ? <Badge tone="green">Screened</Badge> : <ScreeningBadge screening={r.screening} />}
      {p && <Badge tone={PRESCREEN[p.outcome]?.[1]} testid="shortlist-prescreen">Phone: {PRESCREEN[p.outcome]?.[0] || p.outcome}</Badge>}
    </div>
  )
}

const pay = (a) => (a.expected_pay ? `Expects ${money(a.expected_pay, a.currency || 'INR')}` : null)
const filePath = (r) => (f) => `/api/recruit/shortlist/${r.id}/files/${f.id}`

function Card({ r, codes, can, hr }) {
  const a = r.applicant
  return (
    <li className="card p-3 space-y-2" data-testid="shortlist-item">
      <div className="flex items-start gap-2">
        <div className="flex-1 min-w-0">
          <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{a.name}</p>
          <p className="text-xs text-slate-600">{[...facts(a), pay(a)].filter(Boolean).join(' · ') || '—'}</p>
        </div>
        <Due r={r} />
      </div>
      <Fit r={r} />
      <FileList files={r.files} pathOf={filePath(r)} testid="shortlist-files" />
      <Details r={r} />
      <Decide r={r} codes={codes} can={can} hr={hr} full />
    </li>
  )
}

function Table({ rows, codes, user, hr }) {
  const [open, setOpen] = useState(() => new Set())
  const toggle = (id) => setOpen((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  return (
    <div className="card overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="table-head"><tr>
          <th scope="col" className="ps-3 py-2.5 w-10"><span className="sr-only">Details</span></th>
          {['Applicant', 'Fit', 'Resume', 'Due', ''].map((h, i) => <th key={i} scope="col" className="px-3 py-2.5 text-start font-medium">{h}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r) => {
            const a = r.applicant
            const isOpen = open.has(r.id)
            return [
              <tr key={r.id} className="align-top" data-testid="shortlist-item">
                <td className="ps-3 py-2">
                  <button type="button" className="p-1 rounded text-slate-500 hover:bg-slate-100 min-h-9 min-w-9 inline-flex items-center justify-center" aria-expanded={isOpen}
                    aria-controls={`sl-${r.id}-more`} aria-label={`${isOpen ? 'Hide' : 'Show'} answers and notes for ${a.name}`} onClick={() => toggle(r.id)}>
                    {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} className="rtl:rotate-180" />}
                  </button>
                </td>
                <td className="px-3 py-2 max-w-[18rem]">
                  <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{a.name}</p>
                  <p className="text-xs text-slate-600">{[...facts(a), pay(a)].filter(Boolean).join(' · ') || '—'}</p>
                </td>
                <td className="px-3 py-2 max-w-[14rem]"><Fit r={r} /></td>
                <td className="px-3 py-2 max-w-[16rem]"><FileList files={r.files} pathOf={filePath(r)} testid="shortlist-files" /></td>
                <td className="px-3 py-2 whitespace-nowrap"><Due r={r} /></td>
                <td className="px-3 py-2"><div className="flex justify-end"><Decide r={r} codes={codes} can={mine(r, user)} hr={hr} /></div></td>
              </tr>,
              isOpen && (
                <tr key={`${r.id}-more`} id={`sl-${r.id}-more`} className="bg-slate-50/60">
                  <td />
                  <td colSpan={5} className="px-3 py-3"><Details r={r} /></td>
                </tr>
              ),
            ]
          })}
        </tbody>
      </table>
    </div>
  )
}

function Advert({ a }) {
  return (
    <li className="card p-4 space-y-3 border-amber-200" data-testid="shortlist-advert">
      <div className="flex flex-wrap items-start gap-2">
        <div className="flex-1 min-w-0">
          <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{a.title} <span className="font-mono text-xs text-slate-500" dir="ltr">{a.code}</span></p>
          {a.asked_at && <p className="text-xs text-slate-500">Asked {fmtWhen(a.asked_at)}</p>}
        </div>
        <Badge tone="amber">Waiting for You</Badge>
      </div>
      <details open>
        <summary className="cursor-pointer text-sm font-medium text-brand-700 min-h-11 sm:min-h-0 flex items-center">Read the Advert</summary>
        <div className="mt-2">
          <AdvertText description={a.description} pay={a.pay} questions={a.questions || []}
            facts={[a.site, EMPLOYMENT[a.employment_type] || a.employment_type, a.openings ? plural(a.openings, 'opening') : null,
              a.experience_min !== null && a.experience_min !== undefined ? `${a.experience_min}+ years` : null, a.education, a.closes_on ? `closes ${fmtDay(a.closes_on)}` : null]} />
        </div>
      </details>
      <AdvertDecision vacancyId={a.id} title={a.title} />
    </li>
  )
}

// my: /my-hiring, outside the Hiring area (its own heading)
export default function ShortlistQueue({ my = false }) {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const wide = useWide()
  const [params, setParams] = useSearchParams()
  const vid = Number(params.get('vacancy_id')) || null
  const q = useShortlist(vid)
  const head = my ? (
    <div>
      <h1 className="page-title flex items-center gap-2"><ListChecks size={22} className="text-brand-600" aria-hidden="true" /> My Hiring Tasks</h1>
      <p className="page-subtitle">Adverts to approve and applicants to shortlist, for the jobs where you are the hiring manager or stand in for one.</p>
    </div>
  ) : <p className="text-sm text-slate-500">Screened applicants HR sent for your decision, and job adverts waiting for your approval. Decide by the due day: a reminder follows, then HR is told.</p>
  if (q.isLoading) return <div className="space-y-4">{head}<LoadingSpinner /></div>
  if (q.isError) return <div className="space-y-4">{head}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /></div>
  const { requests = [], adverts = [], reason_codes: codes = [] } = q.data
  const groups = []
  for (const r of requests) {
    const g = groups.find((x) => x.vacancy.id === r.vacancy.id)
    if (g) g.rows.push(r)
    else groups.push({ vacancy: r.vacancy, rows: [r] })
  }
  const clearFilter = () => { const p = new URLSearchParams(params); p.delete('vacancy_id'); setParams(p, { replace: true }) }
  return (
    <div className="space-y-4" data-testid="shortlist-page">
      {head}
      {vid && (
        <p className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
          Showing one job only.
          <button type="button" className="btn-secondary text-xs py-1 min-h-11 sm:min-h-0" onClick={clearFilter} data-testid="shortlist-show-all"><X size={13} aria-hidden="true" /> Show All</button>
        </p>
      )}
      {!requests.length && !adverts.length ? (
        <Empty icon={ListChecks} testid="shortlist-empty" title="Nothing to shortlist right now."
          text="When HR sends you screened applicants or a job advert to approve, they show here, and you get a notification." />
      ) : null}
      {adverts.length > 0 && (
        <section className="space-y-2" aria-labelledby="sl-adverts-h">
          <h2 id="sl-adverts-h" className="section-title !mb-0 flex items-center gap-2"><Megaphone size={16} className="text-brand-600" aria-hidden="true" /> Adverts to Approve ({adverts.length})</h2>
          <ul className="space-y-3">{adverts.map((a) => <Advert key={a.id} a={a} />)}</ul>
        </section>
      )}
      {groups.map((g) => {
        const due = g.rows.reduce((m, r) => (r.due_on < m ? r.due_on : m), g.rows[0].due_on)
        const late = g.rows.filter((r) => r.overdue).length
        return (
          <section key={g.vacancy.id} className="space-y-2" aria-labelledby={`sl-v-${g.vacancy.id}`} data-testid="shortlist-group">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <h2 id={`sl-v-${g.vacancy.id}`} className="text-base font-semibold text-slate-900 [overflow-wrap:anywhere]">
                {g.vacancy.title} <span className="font-mono text-xs font-normal text-slate-500" dir="ltr">{g.vacancy.code}</span>
              </h2>
              <span className="text-sm text-slate-600">{plural(g.rows.length, 'applicant')} · first due {fmtDay(due)}</span>
              {late > 0 && <Badge tone="amber">{late} overdue</Badge>}
              {hr && !my && <Link to={`/hiring/vacancies/${g.vacancy.id}`} className="text-sm text-brand-700 underline ms-auto">Open the Job</Link>}
            </div>
            {wide ? <Table rows={g.rows} codes={codes} user={user} hr={hr && !my} /> : (
              <ul className="space-y-3">{g.rows.map((r) => <Card key={r.id} r={r} codes={codes} can={mine(r, user)} hr={hr && !my} />)}</ul>
            )}
          </section>
        )
      })}
    </div>
  )
}
