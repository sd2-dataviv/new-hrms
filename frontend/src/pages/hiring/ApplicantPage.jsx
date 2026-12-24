import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ChevronDown, ChevronRight, Loader2, Trash2, RefreshCw, ArrowRightLeft, Plus, ShieldAlert, MessageSquare, Briefcase } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { confirmDiscard } from '../../services/validate'
import EmptyState from '../../components/EmptyState'
import { useAuth } from '../../context/AuthContext'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { fmtDay, fmtWhen } from '../../components/journeyCommon'
import { Badge, StatusBadge, ScreeningBadge, ConfirmDialog, HR_REASON, CHANNELS, money, useVacancyList, useScrollTo } from '../../components/hiringCommon'
import { MoveDialog } from './PipelineBoard'
import ApplicantFiles from './ApplicantFiles'
import ApplicantFields from './ApplicantFields'
import ApplicationInterviews from './InterviewPanel'
import { ALL_LANGS } from '../../i18n/langs'

const PAY = { ok: ['Within target', 'green'], discuss: ['Above target: discuss', 'amber'], above: ['Above the maximum', 'red'] }
const answerText = (x) => (x === true ? 'Yes' : x === false ? 'No' : x === null || x === undefined ? '—' : String(x))

function ApplicationDetail({ appId, applicantName, hr }) {
  const qc = useQueryClient()
  const [moving, setMoving] = useState(false)
  const q = useQuery({ queryKey: ['hiring', 'application', appId], queryFn: () => api.get(`/api/recruit/applications/${appId}`).then((r) => r.data) })
  const rescore = useMutation({
    mutationFn: () => api.post(`/api/recruit/applications/${appId}/evaluate`).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`Score ${d.score ?? '—'}`) },
    onError: (e) => toast.error(errorText(e, 'Could not score the application')),
  })
  if (q.isLoading) return <p className="p-3 text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p>
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} compact />
  const d = q.data
  const sd = d.score_detail || {}
  const [pl, pt] = PAY[d.pay_decision] || []
  return (
    <div className="p-3 space-y-3 bg-slate-50/60 border-t border-slate-100" data-testid={`application-detail-${appId}`}>
      <div className="flex flex-wrap gap-2 items-center text-sm">
        {pl && <Badge tone={pt}>Pay: {pl}</Badge>}
        {(d.expected_pay || d.applicant?.expected_pay) && <span className="text-slate-600">Expects {money(d.expected_pay, d.vacancy.currency)}</span>}
        {d.knockout_failed && <Badge tone="red">Knock-out: {d.answers.find((x) => x.id === d.knockout_failed)?.question || d.knockout_failed}</Badge>}
        {d.owner_name && <span className="text-slate-600">Owner: {d.owner_name}</span>}
        {d.meera_active && <Badge tone="blue">Meera is talking</Badge>}
        {d.outcome_reason && <span className="text-slate-600">Reason: {d.outcome_reason}</span>}
        <span className="me-auto" />
        {hr && <button type="button" className="btn-secondary text-xs py-1" onClick={() => rescore.mutate()} disabled={rescore.isPending}>{rescore.isPending ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} Score Again</button>}
        {hr && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setMoving(true)} data-testid="application-move"><ArrowRightLeft size={13} /> Move…</button>}
      </div>
      {d.summary && <p className="text-sm text-slate-700">{d.summary}</p>}
      {(sd.skills || []).length > 0 && (
        <div>
          <p className="text-xs font-semibold text-slate-500 mb-1">Skills Matched</p>
          <ul className="flex flex-wrap gap-1">
            {sd.skills.map((s) => <li key={s.skill}><Badge tone={s.hit ? 'green' : 'slate'}>{s.hit ? '✓' : '✗'} {s.skill} ({s.weight})</Badge></li>)}
            {sd.experience_ok !== null && sd.experience_ok !== undefined && <li><Badge tone={sd.experience_ok ? 'green' : 'slate'}>{sd.experience_ok ? '✓' : '✗'} experience</Badge></li>}
          </ul>
        </div>
      )}
      <div>
        <p className="text-xs font-semibold text-slate-500 mb-1">Answers</p>
        {d.answers.length === 0 ? <p className="text-sm text-slate-500">None yet{(sd.missing || []).length ? ` (${sd.missing.length} required still to ask)` : ''}.</p> : (
          <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[1fr_auto]">
            {d.answers.map((x) => (
              <div key={x.id} className="contents">
                <dt className="text-slate-600">{x.question || x.id}{x.knockout && <span className="ms-1 text-xs text-amber-700">(knock-out)</span>}</dt>
                <dd className={`font-medium ${d.knockout_failed === x.id ? 'text-red-700' : 'text-slate-900'}`}>{answerText(x.answer)}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
      <ApplicationInterviews app={d} applicantName={applicantName} hr={hr} />
      {d.messages.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-slate-500 mb-1 flex items-center gap-1"><MessageSquare size={12} aria-hidden="true" /> Conversation (latest {d.messages.length})</p>
          <ol className="relative space-y-1 max-h-64 overflow-y-auto scroll-thin text-sm" tabIndex={0} aria-label="Conversation">
            {d.messages.map((m) => (
              <li key={m.id} className={`rounded-md px-2.5 py-1.5 ${m.author === 'candidate' ? 'bg-white border border-slate-200' : m.channel === 'note' ? 'bg-amber-50' : 'bg-brand-50'}`}>
                <span className="text-xs text-slate-500">{m.author}{m.channel ? ` · ${m.channel}` : ''} · {fmtWhen(m.created_at)}</span>
                {['failed', 'no_contact'].includes(m.delivery) && <span className="text-xs text-red-700" data-testid="message-not-sent"> · {m.delivery === 'no_contact' ? 'not sent: no phone or e-mail' : 'not sent'}</span>}
                <p className="whitespace-pre-wrap break-words">{m.body}</p>
              </li>
            ))}
          </ol>
        </div>
      )}
      {moving && <MoveDialog app={{ id: d.id, name: applicantName, stage: d.stage }} onClose={() => setMoving(false)} />}
    </div>
  )
}

function AddToVacancy({ applicant, onMade }) {
  const qc = useQueryClient()
  const [vid, setVid] = useState('')
  const list = useVacancyList({})
  const taken = new Set((applicant.applications || []).map((x) => x.vacancy_id))
  const open = (list.data || []).filter((x) => !['closed', 'filled'].includes(x.status) && !taken.has(x.id))
  const make = useMutation({
    mutationFn: () => api.post('/api/recruit/applications', { applicant_id: applicant.id, vacancy_id: Number(vid) }).then((r) => r.data),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(d.made ? 'Added to the vacancy' : 'Already applied there'); setVid(''); onMade(d.id) },
    onError: (e) => toast.error(errorText(e, 'Could not add to the vacancy')),
  })
  return (
    <form className="flex flex-wrap items-end gap-2" noValidate onSubmit={(e) => { e.preventDefault(); if (vid) make.mutate() }}>
      <div className="flex-1 min-w-[14rem]">
        <label className="label" htmlFor="ap-add-vac">Add to a vacancy</label>
        <select id="ap-add-vac" className="input" value={vid} onChange={(e) => setVid(e.target.value)} data-testid="applicant-add-vacancy">
          <option value="">Choose…</option>
          {open.map((x) => <option key={x.id} value={x.id}>{x.code} · {x.title}{x.location ? ` · ${x.location}` : ''}</option>)}
        </select>
      </div>
      <button type="submit" className="btn-secondary" disabled={!vid || make.isPending}>{make.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {make.isPending ? 'Adding…' : 'Add'}</button>
    </form>
  )
}

function Notes({ applicant }) {
  const qc = useQueryClient()
  const [text, setText] = useState(applicant.notes || '')
  const save = useMutation({
    mutationFn: () => api.put(`/api/recruit/applicants/${applicant.id}`, { notes: text.trim() || null }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('Notes saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save the notes')),
  })
  return (
    <section className="card p-4 space-y-2" aria-labelledby="ap-notes-h">
      <h3 id="ap-notes-h" className="text-sm font-semibold text-slate-900">HR Notes <span className="font-normal text-slate-400">(never shown to the candidate or managers)</span></h3>
      <label className="sr-only" htmlFor="ap-notes">Notes</label>
      <textarea id="ap-notes" className="input" rows={3} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} disabled={applicant.erased} data-testid="applicant-notes" />
      {!applicant.erased && (
        <div className="flex justify-end">
          <button type="button" className="btn-secondary text-sm" onClick={() => save.mutate()} disabled={save.isPending || text === (applicant.notes || '')}>
            {save.isPending && <Loader2 size={14} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save Notes'}
          </button>
        </div>
      )}
    </section>
  )
}

export default function ApplicantPage() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const qc = useQueryClient()
  const focus = Number(params.get('application')) || null
  const [open, setOpen] = useState(() => new Set(focus ? [focus] : []))
  const [erasing, setErasing] = useState(false)
  const [why, setWhy] = useState('')
  const q = useQuery({
    queryKey: ['hiring', 'applicant', Number(id)], queryFn: () => api.get(`/api/recruit/applicants/${id}`).then((r) => r.data),
    refetchInterval: (query) => (query.state.data?.parsed?.ocr_wait ? 10000 : false),
  })
  useScrollTo(focus ? `app-${focus}` : null, !!q.data)
  const erase = useMutation({
    mutationFn: () => api.post(`/api/recruit/applicants/${id}/erase`, { reason: why.trim() || null }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('Their data was deleted'); setErasing(false) },
    onError: (e) => { toast.error(errorText(e, 'Could not delete their data')); setErasing(false) },
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const a = q.data
  const toggle = (appId) => setOpen((s) => { const n = new Set(s); if (n.has(appId)) n.delete(appId); else n.add(appId); return n })
  const showApp = (appId) => { setOpen((s) => new Set([...s, appId])); const p = new URLSearchParams(params); p.set('application', appId); setParams(p, { replace: true }) }
  return (
    <div className="space-y-4" data-testid="applicant-page">
      <div className="card p-4 flex flex-wrap items-start gap-3">
        <Link to="/hiring/vacancies" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10 inline-flex items-center justify-center" aria-label="Back to vacancies"><ArrowLeft size={18} /></Link>
        <div className="flex-1 min-w-0">
          <h2 className="text-lg font-semibold text-slate-900 [overflow-wrap:anywhere]">{a.name}</h2>
          <p className="text-sm text-slate-500 [overflow-wrap:anywhere]" dir="auto">{[a.phone, a.email, a.city].filter(Boolean).join(' · ') || '—'}</p>
          <div className="flex flex-wrap gap-1.5 mt-1.5">
            {a.pool_consent ? <Badge tone="green" testid="applicant-consent">Talent pool: agreed</Badge> : <Badge testid="applicant-consent">Talent pool: not agreed</Badge>}
            {a.former_employee_id && <Badge tone="amber">Worked here before</Badge>}
            {a.source && <Badge>{CHANNELS[a.source] || a.source}</Badge>}
            {a.language && a.language !== 'en' && <Badge>{ALL_LANGS.find((l) => l.code === a.language)?.english || a.language}</Badge>}
            {a.phone_verified_at && <Badge tone="green">Phone verified</Badge>}
            {(a.tags || []).map((t) => <Badge key={t} tone="brand">{t}</Badge>)}
          </div>
          {hr && (a.delete_after || a.consent_at) && (
            <p className="text-xs text-slate-500 mt-1.5">
              {a.consent_at && `Consent ${fmtDay(a.consent_at)}${a.consent_version ? ` (v${a.consent_version})` : ''}. `}
              {a.delete_after && `Data deleted after ${fmtDay(a.delete_after)} unless they apply again or keep it.`}
            </p>
          )}
        </div>
        {hr && !a.erased && (
          <button type="button" className="btn-secondary text-sm text-red-700 border-red-200 hover:bg-red-50" onClick={() => setErasing(true)} data-testid="applicant-erase">
            <Trash2 size={15} /> Delete Their Data
          </button>
        )}
      </div>
      {a.erased && (
        <div className="card p-4 border-red-200 bg-red-50/60 text-sm text-red-800 flex items-start gap-2" role="status" data-testid="applicant-erased">
          <ShieldAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> This person's data was deleted on {fmtDay(a.erased_at)}. Only the record that they applied is kept.
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-2 items-start">
        <ApplicantFiles applicant={a} hr={hr} />
        <ApplicantFields key={`${a.updated_at}-${a.parse_status}`} applicant={a} hr={hr} />
      </div>
      <section className="card overflow-hidden" aria-labelledby="ap-apps-h" data-testid="applicant-applications">
        <h3 id="ap-apps-h" className="px-4 pt-4 pb-2 text-sm font-semibold text-slate-900">Applications ({a.applications.length})</h3>
        {a.applications.length === 0 ? (
          <EmptyState compact icon={Briefcase} title="No Applications Yet" text={hr && !a.erased ? 'Add them to a vacancy below.' : 'Not applied to any vacancy yet.'} />
        ) : (
          <ul className="divide-y divide-slate-100 border-t border-slate-100">
            {a.applications.map((x) => {
              const isOpen = open.has(x.id)
              return (
                <li key={x.id} id={`app-${x.id}`} className={focus === x.id ? 'ring-2 ring-brand-300 ring-inset' : ''} data-testid="applicant-application">
                  <div className="flex flex-wrap items-center gap-2 px-4 py-2.5">
                    <button type="button" className="p-1 rounded text-slate-500 hover:bg-slate-100 min-h-9 min-w-9 inline-flex items-center justify-center" aria-expanded={isOpen}
                      aria-controls={`app-${x.id}-detail`} aria-label={`${isOpen ? 'Hide' : 'Show'} the application for ${x.vacancy_title}`} onClick={() => toggle(x.id)}>
                      {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                    </button>
                    <Link to={`/hiring/vacancies/${x.vacancy_id}`} className="font-medium text-slate-900 hover:text-brand-700 me-auto min-w-0 [overflow-wrap:anywhere]">
                      {x.vacancy_title} <span className="font-mono text-xs text-slate-500" dir="ltr">{x.vacancy_code}</span>
                    </Link>
                    <StatusBadge status={x.stage} />
                    <span className="text-xs tabular-nums text-slate-600" title="Match score">{x.score ?? '—'}</span>
                    <ScreeningBadge screening={x.screening} />
                    {x.hr_reason && <Badge tone="amber">{HR_REASON[x.hr_reason] || x.hr_reason}</Badge>}
                    <span className="text-xs text-slate-500">{fmtDay(x.applied_at)}</span>
                  </div>
                  {isOpen && <div id={`app-${x.id}-detail`}><ApplicationDetail appId={x.id} applicantName={a.name} hr={hr} /></div>}
                </li>
              )
            })}
          </ul>
        )}
        {hr && !a.erased && <div className="p-4 border-t border-slate-100"><AddToVacancy applicant={a} onMade={showApp} /></div>}
      </section>
      {hr && <Notes key={a.updated_at} applicant={a} />}
      {erasing && (
        <ConfirmDialog title={`Delete ${a.name}'s data?`} confirmLabel={erase.isPending ? 'Deleting…' : 'Delete for Good'} danger busy={erase.isPending}
          onConfirm={() => erase.mutate()} onClose={() => { if (confirmDiscard(!!why.trim())) { setErasing(false); setWhy('') } }} testid="applicant-erase-confirm">
          <p>Their name, phone, e-mail, resume and files, parsed details, answers and messages are deleted. <b>This can't be undone.</b></p>
          <p>Their open applications are withdrawn. Only a bare record stays (that someone applied, and when), for the hiring reports and the audit log.</p>
          <div>
            <label className="label" htmlFor="ap-erase-why">Why <span className="font-normal text-slate-400">(for the audit log)</span></label>
            <input id="ap-erase-why" className="input" maxLength={300} value={why} onChange={(e) => setWhy(e.target.value)} placeholder="They asked us to delete it" />
          </div>
        </ConfirmDialog>
      )}
    </div>
  )
}
