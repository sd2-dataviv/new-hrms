/* §70 (REC-02): the hiring manager (or the person standing in for them) approves the job advert before it opens.
 *   POST /api/recruit/vacancies/{id}/advert/ask (HR)   POST .../advert/approve   POST .../advert/changes {note} */
import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, BadgeCheck, Check, Hourglass, Loader2, MessageSquareWarning, Send } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { Modal } from '../../components/salaryCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { fmtDay, fmtWhen } from '../../components/journeyCommon'
import { Badge, Field } from '../../components/hiringCommon'

export const ADVERT = { none: ['Not Asked', 'slate'], waiting: ['Waiting', 'amber'], approved: ['Approved', 'green'], changes: ['Changes Asked', 'red'] }

function ChangesDialog({ vacancyId, title, onClose, onDone }) {
  const qc = useQueryClient()
  const [note, setNote] = useState('')
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const send = useMutation({
    mutationFn: () => api.post(`/api/recruit/vacancies/${vacancyId}/advert/changes`, { note: note.trim() }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('HR is told what to change'); onDone?.(); onClose() },
    onError: (e) => { const x = splitErrors(e, ['note'], 'Could not send your note'); setErrs(x.fields); setErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const es = checkForm({ note }, { note: { required: true, requiredText: 'Say what to change', min: 3, max: 500 } })
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    send.mutate()
  }
  return (
    <Modal title={`Ask for Changes: ${title}`} titleId="advert-changes-title" onClose={() => confirmDiscard(!!note.trim()) && onClose()} testid="advert-changes-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <Field id="adv-note" label="What should change?" required error={errs.note}>
          <textarea id="adv-note" className="input" rows={3} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); setErrs({}); setErr('') }}
            placeholder="e.g. Ask for 2 years on a CNC lathe, and say it is a night shift" data-testid="advert-changes-note" {...invalidProps('adv-note', errs.note)} />
        </Field>
        <p className="text-xs text-slate-500">HR changes the advert and asks you again. It is not published until you approve it.</p>
        <FormError text={err} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={() => confirmDiscard(!!note.trim()) && onClose()}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={send.isPending} data-testid="advert-changes-send">
            {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? 'Sending…' : 'Send to HR'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

// Approve / Ask for Changes (the acting manager)
export function AdvertDecision({ vacancyId, title, onDone }) {
  const qc = useQueryClient()
  const [asking, setAsking] = useState(false)
  const approve = useMutation({
    mutationFn: () => api.post(`/api/recruit/vacancies/${vacancyId}/advert/approve`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`Advert approved: ${title}`); onDone?.() },
    onError: (e) => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.error(errorText(e, 'Could not approve the advert')) },
  })
  return (
    <div className="flex flex-wrap gap-2">
      <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => approve.mutate()} disabled={approve.isPending} data-testid="advert-approve">
        {approve.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {approve.isPending ? 'Approving…' : 'Approve'}
      </button>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAsking(true)} disabled={approve.isPending} data-testid="advert-ask-changes">
        <MessageSquareWarning size={15} aria-hidden="true" /> Ask for Changes
      </button>
      {asking && <ChangesDialog vacancyId={vacancyId} title={title} onClose={() => setAsking(false)} onDone={onDone} />}
    </div>
  )
}

// The advert as candidates will read it, for the manager deciding on it
export function AdvertText({ description, pay, questions = [], facts = [] }) {
  return (
    <div className="space-y-2 text-sm">
      {facts.filter(Boolean).length > 0 && <p className="text-slate-600 [overflow-wrap:anywhere]">{facts.filter(Boolean).join(' · ')}</p>}
      <p className="whitespace-pre-wrap text-slate-800 [overflow-wrap:anywhere]" dir="auto">{description || <span className="text-slate-500">No description yet.</span>}</p>
      <p><span className="text-slate-500">Pay candidates see:</span> {pay || 'Nothing'}</p>
      {questions.length > 0 && (
        <div>
          <p className="text-slate-500">Screening questions</p>
          <ol className="list-decimal ps-5 space-y-0.5">{questions.map((q, i) => <li key={i} className="[overflow-wrap:anywhere]">{q}</li>)}</ol>
        </div>
      )}
    </div>
  )
}

/* The advert's approval on the vacancy page: shown when the company's switch is on, or once it was asked */
export function AdvertCard({ v, hr, acting }) {
  const qc = useQueryClient()
  const a = v.advert || { status: 'none', required: false }
  const status = a.status || 'none'
  const manager = a.manager_name || v.hiring_manager_name
  const ask = useMutation({
    mutationFn: () => api.post(`/api/recruit/vacancies/${v.id}/advert/ask`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success(`${manager || 'The hiring manager'} is asked to approve the advert`) },
    onError: (e) => { qc.invalidateQueries({ queryKey: ['hiring', 'vacancy', v.id] }); toast.error(errorText(e, 'Could not ask for approval')) },
  })
  if (!a.required && status === 'none') return null
  const [label, tone] = ADVERT[status] || ADVERT.none
  const canAsk = hr && (status === 'none' || status === 'changes' || (status === 'approved' && a.changed))
  let line
  if (status === 'waiting') line = <>Waiting for {manager || 'the hiring manager'}{a.asked_at ? <span className="text-slate-500"> · asked {fmtWhen(a.asked_at)}</span> : null}</>
  else if (status === 'approved') line = <>Approved by {a.decided_by_name || manager || 'the hiring manager'}{a.decided_at ? ` ${fmtDay(a.decided_at)}` : ''}</>
  else if (status === 'changes') line = <>Changes Asked{a.decided_by_name ? ` by ${a.decided_by_name}` : ''}: <span className="[overflow-wrap:anywhere]">{a.note}</span></>
  else line = <>Not Asked: {manager || 'the hiring manager'} approves the advert before the job opens.</>
  const Icon = status === 'approved' ? BadgeCheck : status === 'changes' ? MessageSquareWarning : Hourglass
  return (
    <section className={`card p-4 space-y-3 ${status === 'changes' ? 'border-red-200' : status === 'waiting' ? 'border-amber-200' : ''}`} aria-labelledby="advert-h" data-testid="advert-card">
      <div className="flex flex-wrap items-start gap-2">
        <h3 id="advert-h" className="text-sm font-semibold text-slate-900 flex items-center gap-2 me-auto"><Icon size={16} className="text-brand-600" aria-hidden="true" /> Advert Approval</h3>
        <Badge tone={tone} testid="advert-status">{label}</Badge>
      </div>
      <p className="text-sm text-slate-700" data-testid="advert-line">{line}</p>
      {status === 'approved' && a.changed && (
        <p className="flex items-start gap-1.5 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900" role="status" data-testid="advert-changed">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> Changed since approval: ask {manager || 'the hiring manager'} again before the job opens.
        </p>
      )}
      {acting && status === 'waiting' && (
        <div className="space-y-3 rounded-lg border border-slate-200 p-3">
          <details open>
            <summary className="cursor-pointer text-sm font-medium text-brand-700">Read the Advert</summary>
            <div className="mt-2"><AdvertText description={v.description} pay={v.pay_text} questions={(v.questions || []).map((x) => x.text)}
              facts={[v.location, `${v.openings} opening${v.openings === 1 ? '' : 's'}`, v.closes_on ? `closes ${fmtDay(v.closes_on)}` : null]} /></div>
          </details>
          <AdvertDecision vacancyId={v.id} title={v.title} />
        </div>
      )}
      {canAsk && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary text-sm" onClick={() => ask.mutate()} disabled={ask.isPending || !v.hiring_manager_id} data-testid="advert-ask">
            {ask.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Ask {manager || 'the Manager'} to Approve
          </button>
          {!v.hiring_manager_id && <span className="text-xs text-amber-800">Choose the hiring manager first (Edit): they approve the advert.</span>}
        </div>
      )}
    </section>
  )
}
