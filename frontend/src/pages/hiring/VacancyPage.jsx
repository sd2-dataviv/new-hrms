import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Pencil, Play, Pause, XCircle, CheckCircle2, UserPlus, Loader2, MailCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorCode, errorText } from '../../services/errors'
import { confirmDiscard } from '../../services/validate'
import { useAuth } from '../../context/AuthContext'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { fmtDay } from '../../components/journeyCommon'
import { EMPLOYMENT, StatusBadge, ConfirmDialog, Badge } from '../../components/hiringCommon'
import { plural } from '../../services/plural'
import PipelineBoard from './PipelineBoard'
import AddApplicant from './AddApplicant'
import VacancyPosts from './VacancyPosts'
import { AdvertCard } from './AdvertApproval'
import CampaignChips from './CampaignChips'

// §70: opening refused until the hiring manager approves the advert (the server asks them)
const ADVERT_CODES = ['advert_not_approved', 'advert_changed', 'no_hiring_manager']

/* §70 (REC-10): one regret letter for each rejected applicant not told yet, sent within minutes */
function RegretLetters({ v }) {
  const qc = useQueryClient()
  const send = useMutation({
    mutationFn: () => api.post(`/api/recruit/vacancies/${v.id}/regrets`).then((r) => r.data),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['hiring'] })
      toast.success(`${plural(r.queued, 'letter')} queued; they go within minutes${r.not_reachable ? `. ${plural(r.not_reachable, 'applicant')} without a phone or e-mail: the letter is kept on their record` : ''}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not queue the regret letters')),
  })
  return (
    <section className="card p-4 flex flex-wrap items-center gap-3" aria-label="Regret letters" data-testid="regret-letters">
      <MailCheck size={18} className="text-brand-600 shrink-0" aria-hidden="true" />
      <div className="flex-1 min-w-[12rem]">
        <p className="text-sm font-medium text-slate-900" data-testid="regret-count">Regret Letters to Send: {v.regrets_to_send}</p>
        <p className="text-xs text-slate-500">Rejected applicants who were not told yet. Each gets one polite letter (e-mail with the letter, or WhatsApp / SMS); the reason is never in it.</p>
      </div>
      <button type="button" className="btn-secondary text-sm" onClick={() => send.mutate()} disabled={send.isPending} data-testid="regret-send">
        {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <MailCheck size={15} aria-hidden="true" />} {send.isPending ? 'Queueing…' : 'Send Regret Letters'}
      </button>
    </section>
  )
}

const ACTIONS = {
  open: { label: 'Open', icon: Play, from: ['draft', 'paused', 'closed'], note: 'It goes live on the careers page and Meera can take applications (if public).' },
  paused: { label: 'Pause', icon: Pause, from: ['open'], note: 'No new applications; its job-portal posts close. You can open it again.' },
  closed: { label: 'Close', icon: XCircle, from: ['draft', 'open', 'paused'], note: 'No new applications; its job-portal posts close. Open applications must be moved on or rejected first.' },
  filled: { label: 'Mark Filled', icon: CheckCircle2, from: ['open', 'paused'], note: 'All openings are filled: the vacancy and its requisition are done.' },
}

export default function VacancyPage() {
  const { id } = useParams()
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const qc = useQueryClient()
  const [ask, setAsk] = useState(null)
  const [rejectAsk, setRejectAsk] = useState(null)        // {status, n}: closing with open applications
  const [rejectMsg, setRejectMsg] = useState('')
  const [adding, setAdding] = useState(false)
  const q = useQuery({ queryKey: ['hiring', 'vacancy', Number(id)], queryFn: () => api.get(`/api/recruit/vacancies/${id}`).then((r) => r.data) })
  const status = useMutation({
    mutationFn: async (s) => {
      const body = typeof s === 'string' ? { status: s } : s
      const v = (await api.post(`/api/recruit/vacancies/${id}/status`, body)).data
      await api.post(`/api/recruit/channels/vacancies/${id}/sync`, {}).catch(() => toast.error('Status changed, but its job posts were not updated'))  // 29 F
      return v
    },
    onSuccess: (v) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${v.code}: ${v.status}`); setAsk(null); setRejectAsk(null); setRejectMsg('') },
    onError: (e, s) => {
      const n = e?.response?.status === 409 ? e.response.data?.detail?.open_applications : null
      if (n && typeof s === 'string') setRejectAsk({ status: s, n })
      else {
        toast.error(errorText(e, 'Could not change the status'), ADVERT_CODES.includes(errorCode(e)) ? { duration: 8000 } : undefined)
        if (ADVERT_CODES.includes(errorCode(e))) qc.invalidateQueries({ queryKey: ['hiring', 'vacancy', Number(id)] })
      }
      setAsk(null)
    },
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const v = q.data
  const actions = Object.entries(ACTIONS).filter(([, a]) => a.from.includes(v.status))
  // managers see only the vacancies they stand in for; HR when they are its hiring manager
  const acting = !hr || v.hiring_manager_id === user?.id
  return (
    <div className="space-y-4" data-testid="vacancy-page">
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-start gap-3">
          <Link to="/hiring/vacancies" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10 inline-flex items-center justify-center" aria-label="Back to vacancies"><ArrowLeft size={18} /></Link>
          <div className="flex-1 min-w-0">
            <h2 className="text-lg font-semibold text-slate-900 [overflow-wrap:anywhere] flex flex-wrap items-center gap-2">{v.title} <StatusBadge status={v.status} testid="vacancy-status" />
              {!v.is_public && <Badge>internal</Badge>}</h2>
            <p className="text-sm text-slate-500 [overflow-wrap:anywhere]"><span className="font-mono" dir="ltr">{v.code}</span> · {v.designation} · {v.location || '—'} · {EMPLOYMENT[v.employment_type] || v.employment_type} · {v.openings} opening{v.openings === 1 ? '' : 's'}</p>
            {hr && <CampaignChips vacancyId={v.id} />}
          </div>
          {hr && (
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary text-sm" onClick={() => setAdding(true)} data-testid="vacancy-add-applicant"><UserPlus size={15} /> Add Applicant</button>
              <Link to={`/hiring/vacancies/${v.id}/edit`} className="btn-secondary text-sm" data-testid="vacancy-edit"><Pencil size={15} /> Edit</Link>
              {actions.map(([s, a]) => {
                const Icon = a.icon
                return (
                  <button key={s} type="button" className={s === 'open' ? 'btn-primary text-sm' : 'btn-secondary text-sm'} disabled={status.isPending}
                    onClick={() => (s === 'open' ? status.mutate(s) : setAsk(s))} data-testid={`vacancy-status-${s}`}>
                    {status.isPending && status.variables === s ? <Loader2 size={15} className="animate-spin" /> : <Icon size={15} />} {a.label}
                  </button>
                )
              })}
            </div>
          )}
        </div>
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-4 [overflow-wrap:anywhere]">
          <div><dt className="text-xs text-slate-500">Pay candidates see</dt><dd>{v.pay_text || 'Nothing'}</dd></div>
          <div><dt className="text-xs text-slate-500">Hiring manager</dt><dd>{v.hiring_manager_name || '—'}</dd></div>
          <div><dt className="text-xs text-slate-500">Recruiter</dt><dd>{v.recruiter_name || '—'}</dd></div>
          <div><dt className="text-xs text-slate-500">Open / closes</dt><dd>{v.opens_on ? fmtDay(v.opens_on) : '—'} / {v.closes_on ? fmtDay(v.closes_on) : '—'}</dd></div>
          <div><dt className="text-xs text-slate-500">Criteria</dt><dd>{v.questions.length} question{v.questions.length === 1 ? '' : 's'} ({v.questions.filter((x) => x.knockout).length} knock-out), {v.skills.length} skills, {v.rounds.length} rounds</dd></div>
          {v.experience_min !== null && v.experience_min !== undefined && <div><dt className="text-xs text-slate-500">Experience</dt><dd>{v.experience_min}+ years</dd></div>}
          {v.education && <div><dt className="text-xs text-slate-500">Education</dt><dd>{v.education}</dd></div>}
          {v.requisition_id && <div><dt className="text-xs text-slate-500">From requisition</dt><dd><Link className="text-brand-700 underline" to={`/hiring/requisitions?id=${v.requisition_id}`}>View</Link></dd></div>}
          <div><dt className="text-xs text-slate-500">After screening</dt><dd data-testid="vacancy-after-screening">{v.instant_booking ? 'Candidates book an interview right away' : 'Screened: a person shortlists'}</dd></div>
        </dl>
      </div>
      <AdvertCard v={v} hr={hr} acting={acting} />
      {hr && v.regrets_to_send > 0 && <RegretLetters v={v} />}
      {hr && <VacancyPosts vacancy={v} />}
      <PipelineBoard vacancyId={v.id} hr={hr} managerName={v.hiring_manager_name} />
      {ask && (
        <ConfirmDialog title={`${ACTIONS[ask].label}: ${v.code}?`} confirmLabel={ACTIONS[ask].label} busy={status.isPending} danger={ask === 'closed'}
          onConfirm={() => status.mutate(ask)} onClose={() => setAsk(null)} testid="vacancy-status-confirm">
          <p>{ACTIONS[ask].note}</p>
        </ConfirmDialog>
      )}
      {rejectAsk && (
        <ConfirmDialog title={`${ACTIONS[rejectAsk.status].label}: ${v.code}?`} busy={status.isPending} danger
          confirmLabel={`${ACTIONS[rejectAsk.status].label} and Reject ${rejectAsk.n} Open Applicant${rejectAsk.n === 1 ? '' : 's'}`}
          onConfirm={() => status.mutate({ status: rejectAsk.status, reject_open: true, message: rejectMsg.trim() || null })}
          onClose={() => { if (!confirmDiscard(!!rejectMsg.trim())) return; setRejectAsk(null); setRejectMsg('') }} testid="vacancy-reject-open">
          <p>{rejectAsk.n} application{rejectAsk.n === 1 ? ' is' : 's are'} still open. They are moved to rejected and each candidate gets one regret letter within minutes, or your message below instead.</p>
          <div>
            <label className="label" htmlFor="vacancy-reject-msg">Message to the candidates <span className="font-normal text-slate-500">(optional: sent instead of the regret letter)</span></label>
            <textarea id="vacancy-reject-msg" className="input" rows={3} maxLength={1000} value={rejectMsg}
              onChange={(e) => setRejectMsg(e.target.value)} data-testid="vacancy-reject-msg" />
          </div>
        </ConfirmDialog>
      )}
      {adding && <AddApplicant vacancyId={v.id} onClose={() => setAdding(false)} />}
    </div>
  )
}
