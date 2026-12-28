import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeft, Send, Loader2, Paperclip, StickyNote, UserCheck, PlayCircle, PauseCircle, CheckCircle2, RotateCcw, Undo2, Star, EyeOff,
  CalendarClock, Info, MessageSquare, Zap, UserPlus, MapPin, CalendarDays,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { confirmDiscard, focusFirstError } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'
import { FieldError, errProps, todayIso } from '../components/journeyCommon'
import { splitErrors, FormError, blobError, ReceiptViewer } from '../components/expenseCommon'
import { ConfirmDialog } from '../components/hiringCommon'
import { CaseAccessCard, RestrictedChip } from '../components/CaseAccess'
import {
  useHelpRefresh, CategoryIcon, TicketStatusBadge, BreachBadges, dueLine, breached, isActive, personLine, FilePicker, fetchHelpFile, sizeText,
  RATING_LABELS, PRIORITIES, useHelpText,
} from '../components/helpCommon'

/* Phase 14 B: one helpdesk ticket, /help/tickets/:id, for both sides.
 *   the person: the thread, a reply (with photos / PDFs), "Mark as solved", "Withdraw", "Reopen"
 *     (with what is still wrong) and the 1–5 rating once it is solved
 *   the team (owners, HR, the committee for a grievance): the same thread plus internal notes,
 *     assign, In progress / Waiting for the person / Mark solved
 * `can` from the server says what this viewer may do; the server checks every rule again. */

function useApply(id) {
  const qc = useQueryClient()
  const refresh = useHelpRefresh()
  return (data) => {
    if (data?.id) qc.setQueryData(['help-ticket', String(id)], data)
    refresh()
  }
}

/* ─────────────────────────────────────────────────────────────── the thread */

// The server writes thread events in English: the person reads them in their language
const EVENTS = [
  [/^Unassigned$/, 'help.ev.unassigned'],
  [/^Assigned to (.+)$/, 'help.ev.assigned', 'name'],
  [/^Marked as solved(?:: ([\s\S]*))?$/, 'help.ev.solved', 'note'],
  [/^Reopened(?:: ([\s\S]*))?$/, 'help.ev.reopened', 'note'],
  [/^Withdrawn by the person$/, 'help.ev.withdrawn'],
  [/^Waiting for the person's reply(?:: ([\s\S]*))?$/, 'help.ev.waiting', 'note'],
  [/^In progress$/, 'help.ev.in_progress'],
  [/^Rated (\d) of 5$/, 'help.ev.rated', 'n'],
  [/^Closed: no reply in (\d+) days$/, 'help.ev.auto_closed', 'n'],
  [/^Priority changed to (Low|Normal|High|Urgent)$/, 'help.ev.priority', 'prio'],
]
function eventText(body, t) {
  for (const [re, key, arg] of EVENTS) {
    const m = re.exec(body || '')
    if (!m) continue
    if (arg === 'note') return m[1] ? `${t(key)}: ${m[1]}` : t(key)
    if (arg === 'prio') return t(key, { prio: m[1] === 'Urgent' ? t('help.urgent') : t(`help.prio.${m[1].toLowerCase()}`) })
    return t(key, arg ? { [arg]: m[1] } : undefined)
  }
  return body
}

function Files({ files, onView, label, team }) {
  const { t } = useHelpText(team)
  const [opening, setOpening] = useState(null)
  if (!files?.length) return null
  const open = async (f, i) => {
    setOpening(i)
    try { onView(await fetchHelpFile(f)) } catch (e) { toast.error(await blobError(e, t('help.open_failed'))) } finally { setOpening(null) }
  }
  return (
    <ul className="mt-2 flex flex-wrap gap-2">
      {files.map((f, i) => (
        <li key={`${f.url}-${i}`} className="min-w-0 max-w-full">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs max-w-full" onClick={() => open(f, i)} disabled={opening === i}
            aria-label={`${t('help.open_name', { name: f.name })}${label ? ` (${label})` : ''}`}>
            {opening === i ? <Loader2 size={13} className="animate-spin shrink-0" aria-hidden="true" /> : <Paperclip size={13} className="shrink-0" aria-hidden="true" />}
            <span className="truncate">{f.name}</span>
            {f.size ? <span className="text-slate-400 shrink-0" dir="ltr">{sizeText(f.size)}</span> : null}
          </button>
        </li>
      ))}
    </ul>
  )
}

function Message({ m, me, mine, onView }) {
  const { t, when } = useHelpText(!mine)
  if (m.kind === 'event') {
    return (
      <li className="flex justify-center" data-testid={`msg-${m.id}`}>
        <p className="text-xs text-slate-500 text-center break-words max-w-full px-2">
          <span aria-hidden="true">• </span>{mine ? eventText(m.body, t) : m.body}
          {m.author?.name && <> · {m.author.id === me ? t('help.you_lower') : m.author.name}</>}
          {' · '}<time dateTime={m.created_at}>{when(m.created_at)}</time>
        </p>
      </li>
    )
  }
  const who = m.author?.id === me ? t('help.you') : m.author?.name || (m.from_person ? t('help.anonymous') : t('help.helpdesk'))
  if (m.kind === 'note') {
    return (
      <li data-testid={`msg-${m.id}`}>
        <div className="rounded-xl border border-amber-300 bg-amber-50 p-3" data-testid={`msg-note-${m.id}`}>
          <p className="text-xs font-semibold text-amber-900 flex items-center gap-1.5">
            <StickyNote size={13} aria-hidden="true" /> Internal note — the person doesn't see this
          </p>
          <p className="text-xs text-amber-800 mt-0.5">{who} · <time dateTime={m.created_at}>{when(m.created_at)}</time></p>
          <p className="text-sm text-slate-900 mt-1.5 whitespace-pre-wrap break-words">{m.body}</p>
          <Files files={m.files} onView={onView} label="internal note" team />
        </div>
      </li>
    )
  }
  const self = m.author?.id === me
  // The person's words on the start side; the team's on the end side (for both viewers)
  const teamSide = !m.from_person
  return (
    <li className={`flex ${teamSide ? 'justify-end' : 'justify-start'}`} data-testid={`msg-${m.id}`}>
      <div className={`rounded-xl border p-3 max-w-[92%] sm:max-w-[80%] min-w-0 ${teamSide ? 'bg-brand-50 border-brand-100' : 'bg-white border-slate-200'}`}>
        <p className="text-xs text-slate-500">
          <span className="font-semibold text-slate-800">{who}</span>
          {teamSide && !self && mine && <span> {t('help.helpdesk_tag')}</span>}
          {!teamSide && !mine && !m.author && <EyeOff size={11} className="inline ms-1" aria-label="name hidden" />}
          {' · '}<time dateTime={m.created_at}>{when(m.created_at)}</time>
        </p>
        <p className="text-sm text-slate-900 mt-1 whitespace-pre-wrap break-words">{m.body}</p>
        <Files files={m.files} onView={onView} team={!mine} />
      </div>
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── reply */

function ReplyBox({ t, team }) {
  const { t: tr } = useHelpText(team)
  const apply = useApply(t.id)
  const can = t.can || {}
  const onlyNotes = team && !can.reply && can.note
  const [body, setBody] = useState('')
  const [internal, setInternal] = useState(false)
  const [files, setFiles] = useState([])
  const [fileErr, setFileErr] = useState('')
  const [err, setErr] = useState('')
  const [error, setError] = useState('')
  const note = onlyNotes || (team && internal)
  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('body', body.trim())
      fd.append('internal', note ? 'true' : 'false')
      for (const f of files) fd.append('files', f, f.name || 'photo.jpg')
      return api.post(`/api/help/tickets/${t.id}/messages`, fd).then((r) => r.data)
    },
    onSuccess: (data) => {
      apply(data)
      setBody(''); setFiles([]); setErr(''); setError(''); setFileErr('')
      toast.success(note ? 'Internal note saved' : tr('help.reply_sent'))
    },
    onError: (e) => {
      const r = splitErrors(e, ['body', 'files'], note ? 'Could not save the note' : tr('help.reply_failed'))
      setErr(r.fields.body || '')
      if (r.fields.files) setFileErr(r.fields.files)
      setError(r.text)
      toast.error(r.toast)
      if (r.fields.body) focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (body.trim().length < 2 && !files.length) { setErr(note ? 'Write the note' : tr('help.write_reply')); focusFirstError(); return }
    setErr(''); setError(''); setFileErr('')
    send.mutate()
  }
  const busy = send.isPending
  return (
    <form className={`card p-4 space-y-3 ${note ? 'border-amber-300 bg-amber-50/40' : ''}`} onSubmit={submit} noValidate aria-labelledby="tk-reply-title"
      data-testid="tk-reply-form">
      <h2 id="tk-reply-title" className="section-title mb-0">{note ? 'Internal Note' : team ? 'Reply to the Person' : tr('help.reply')}</h2>
      {!team && t.status === 'waiting' && (
        <p className="text-sm text-amber-900 flex items-start gap-1.5" data-testid="tk-waiting-hint">
          <Info size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> {tr('help.waiting_hint')}
        </p>
      )}
      {onlyNotes && <p className="text-xs text-slate-600">The ticket is {t.status === 'resolved' ? 'solved' : t.status}: only internal notes now. Reopen it to reply to the person.</p>}
      {team && !onlyNotes && (
        <label className="flex items-center gap-2.5 cursor-pointer min-h-11 sm:min-h-0 w-fit">
          <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-amber-600" checked={internal} disabled={busy}
            onChange={(e) => setInternal(e.target.checked)} data-testid="tk-internal" />
          <span className="text-sm text-slate-800"><StickyNote size={14} className="inline me-1 text-amber-700" aria-hidden="true" />Internal note (the person doesn't see it)</span>
        </label>
      )}
      <div>
        <label htmlFor="tk-reply" className="sr-only">{note ? 'The internal note' : tr('help.your_reply')}</label>
        <textarea id="tk-reply" rows={3} className="input" maxLength={5000} value={body} disabled={busy}
          placeholder={note ? 'Only the helpdesk team sees this' : team ? 'Write to the person' : tr('help.reply_ph')}
          onChange={(e) => { setBody(e.target.value); setErr('') }} {...errProps('tk-reply', err)} />
        <FieldError id="tk-reply-error" text={err} />
      </div>
      <FilePicker id="tk-files" files={files} onChange={setFiles} error={fileErr} setError={setFileErr} disabled={busy} team={team} />
      <FormError text={error} testid="tk-reply-error-text" />
      <div className="flex sm:justify-end">
        <button type="submit" className={`btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto ${note ? 'bg-amber-600 hover:bg-amber-700 border-amber-600' : ''}`}
          disabled={busy} data-testid="tk-send">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : note ? <StickyNote size={15} aria-hidden="true" /> : <Send size={15} aria-hidden="true" />}
          {note ? (busy ? 'Saving…' : 'Save the Note') : tr('help.send')}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── the team's actions */

function TeamActions({ t, me }) {
  const apply = useApply(t.id)
  const can = t.can || {}
  const handlers = t.handlers || []
  const [who, setWho] = useState(t.assignee ? String(t.assignee.id) : '')
  const [assignErr, setAssignErr] = useState('')
  const [error, setError] = useState('')
  const [prio, setPrio] = useState(t.priority || 'normal')
  const [prioErr, setPrioErr] = useState('')
  const priority = useMutation({
    mutationFn: (p) => api.post(`/api/help/tickets/${t.id}/priority`, { priority: p }).then((r) => r.data),
    onSuccess: (data) => { apply(data); setPrioErr(''); setError(''); setPrio(data?.priority || prio); toast.success('Priority changed') },
    onError: (e) => {
      const r = splitErrors(e, ['priority'], 'Could not change the priority')
      setPrioErr(r.fields.priority || ''); setError(r.text); toast.error(r.toast)
      if (r.fields.priority) focusFirstError()
    },
  })
  const assign = useMutation({
    mutationFn: (id) => api.post(`/api/help/tickets/${t.id}/assign`, { assignee_id: id }).then((r) => r.data),
    onSuccess: (data) => {
      apply(data); setAssignErr(''); setError('')
      setWho(data?.assignee ? String(data.assignee.id) : '')
      toast.success(data?.assignee ? `Assigned to ${data.assignee.id === me ? 'you' : data.assignee.name}` : 'Not assigned now')
    },
    onError: (e) => {
      const r = splitErrors(e, ['assignee_id'], 'Could not assign it')
      setAssignErr(r.fields.assignee_id || ''); setError(r.text); toast.error(r.toast)
      if (r.fields.assignee_id) focusFirstError()
    },
  })
  const status = useMutation({
    mutationFn: (s) => api.post(`/api/help/tickets/${t.id}/status`, { status: s }).then((r) => r.data),
    onSuccess: (data, s) => {
      apply(data); setError('')
      toast.success(s === 'resolved' ? 'Marked solved: the person is told' : s === 'waiting' ? 'Waiting for the person: the clock is paused' : 'In progress')
    },
    onError: (e) => { const msg = errorText(e, 'Could not change the status'); setError(msg); toast.error(msg) },
  })
  const busy = assign.isPending || status.isPending || priority.isPending
  const meHandler = handlers.some((h) => h.id === me)
  const current = t.assignee ? String(t.assignee.id) : ''
  const options = t.assignee && !handlers.some((h) => h.id === t.assignee.id) ? [t.assignee, ...handlers] : handlers
  return (
    <section className="card p-4 space-y-3" aria-labelledby="tk-team-title" data-testid="tk-team-actions">
      <h2 id="tk-team-title" className="section-title mb-0">Handle It</h2>
      {can.assign && (
        <div className="space-y-1.5">
          <label htmlFor="tk-assignee" className="label">Who Handles It</label>
          <div className="flex flex-col sm:flex-row gap-2">
            <select id="tk-assignee" className="input min-h-11 sm:min-h-0 sm:max-w-xs" value={who} disabled={busy}
              onChange={(e) => { setWho(e.target.value); setAssignErr('') }} {...errProps('tk-assignee', assignErr)}>
              <option value="">Not assigned</option>
              {options.map((h) => <option key={h.id} value={String(h.id)}>{h.id === me ? `${h.name} (you)` : h.name}</option>)}
            </select>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy || who === current}
              onClick={() => assign.mutate(who ? Number(who) : null)} data-testid="tk-assign">
              {assign.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <UserCheck size={15} aria-hidden="true" />} Assign
            </button>
            {meHandler && t.assignee?.id !== me && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={() => assign.mutate(me)} data-testid="tk-assign-me">
                <UserCheck size={15} aria-hidden="true" /> Assign to Me
              </button>
            )}
          </div>
          <FieldError id="tk-assignee-error" text={assignErr} />
        </div>
      )}
      {can.priority && (
        <div className="space-y-1.5">
          <label htmlFor="tk-priority" className="label">Priority</label>
          <div className="flex flex-col sm:flex-row gap-2">
            <select id="tk-priority" className="input min-h-11 sm:min-h-0 sm:max-w-xs" value={prio} disabled={busy} data-testid="tk-priority"
              onChange={(e) => { setPrio(e.target.value); setPrioErr('') }} {...errProps('tk-priority', prioErr)}>
              {PRIORITIES.map(([k, label]) => <option key={k} value={k}>{k === 'urgent' ? 'Urgent' : label}</option>)}
            </select>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy || prio === t.priority}
              onClick={() => priority.mutate(prio)} data-testid="tk-priority-save">
              {priority.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Zap size={15} aria-hidden="true" />} Change Priority
            </button>
          </div>
          <FieldError id="tk-priority-error" text={prioErr} />
        </div>
      )}
      {(can.status || can.solve) && (
        <div className="space-y-1.5">
          <p className="label">Status</p>
          <div className="grid grid-cols-1 sm:flex sm:flex-wrap gap-2">
            {can.status && t.status !== 'in_progress' && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={() => status.mutate('in_progress')}
                data-testid="tk-status-progress">
                <PlayCircle size={15} aria-hidden="true" /> In Progress
              </button>
            )}
            {can.status && t.status !== 'waiting' && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={() => status.mutate('waiting')}
                data-testid="tk-status-waiting">
                <PauseCircle size={15} aria-hidden="true" /> Waiting for the Person
              </button>
            )}
            {can.solve && (
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={() => status.mutate('resolved')} data-testid="tk-solve">
                {status.isPending && status.variables === 'resolved' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} Mark Solved
              </button>
            )}
          </div>
          {can.status && <p className="text-xs text-slate-500">Ask your question in a reply, then choose “Waiting for the Person”: the time limit pauses until they answer.</p>}
        </div>
      )}
      <FormError text={error} testid="tk-team-error" />
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── reopen, withdraw, solve (the person) */

function ReopenBox({ t, mine, onClose }) {
  const { t: tr } = useHelpText(!mine)
  const apply = useApply(t.id)
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const [error, setError] = useState('')
  const reopen = useMutation({
    mutationFn: () => api.post(`/api/help/tickets/${t.id}/status`, { status: 'reopen', note: note.trim() || null }).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success(tr('help.reopened_toast')); onClose() },
    onError: (e) => {
      const r = splitErrors(e, ['note'], tr('help.reopen_failed'))
      setErr(r.fields.note || ''); setError(r.text); toast.error(r.toast)
      if (r.fields.note) focusFirstError()
    },
  })
  const submit = () => {
    if (mine && note.trim().length < 3) { setErr(tr('help.say_wrong')); focusFirstError(); return }
    setErr(''); setError('')
    reopen.mutate()
  }
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" role="group" aria-label={tr('help.reopen_group')}>
      <div>
        <label htmlFor="tk-reopen-note" className={`label${mine ? ' label-req' : ''}`}>{mine ? tr('help.still_wrong') : 'Why reopen it? (optional, the person sees it)'}</label>
        <textarea id="tk-reopen-note" rows={2} className="input" maxLength={500} value={note} autoFocus disabled={reopen.isPending}
          onChange={(e) => { setNote(e.target.value); setErr('') }} {...errProps('tk-reopen-note', err)} />
        <FieldError id="tk-reopen-note-error" text={err} />
      </div>
      <FormError text={error} />
      <div className="flex flex-col-reverse sm:flex-row gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { if (confirmDiscard(!!note.trim())) onClose() }} disabled={reopen.isPending}>{tr('help.cancel')}</button>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={submit} disabled={reopen.isPending} data-testid="tk-reopen-yes">
          {reopen.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <RotateCcw size={15} aria-hidden="true" />} {tr('help.reopen_it')}
        </button>
      </div>
    </div>
  )
}

function PersonActions({ t }) {
  const { t: tr } = useHelpText()
  const apply = useApply(t.id)
  const can = t.can || {}
  const [mode, setMode] = useState(null)       // 'withdraw' | 'reopen'
  const [error, setError] = useState('')
  const status = useMutation({
    mutationFn: (s) => api.post(`/api/help/tickets/${t.id}/status`, { status: s }).then((r) => r.data),
    onSuccess: (data, s) => { apply(data); setMode(null); setError(''); toast.success(s === 'resolved' ? tr('help.solved_thanks') : tr('help.withdrawn')) },
    onError: (e) => { const msg = errorText(e, tr('help.change_failed')); setError(msg); toast.error(msg) },
  })
  if (!can.solve && !can.withdraw && !can.reopen) return null
  const busy = status.isPending
  return (
    <section className="card p-4 space-y-3" aria-label={tr('help.your_ticket')} data-testid="tk-person-actions">
      {mode !== 'reopen' && (
        <div className="grid grid-cols-1 sm:flex sm:flex-wrap gap-2">
          {can.solve && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={() => status.mutate('resolved')} data-testid="tk-solve">
              {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />} {tr('help.mark_solved')}
            </button>
          )}
          {can.reopen && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={busy} onClick={() => setMode('reopen')} data-testid="tk-reopen">
              <RotateCcw size={15} aria-hidden="true" /> {tr('help.reopen_not_solved')}
            </button>
          )}
          {can.withdraw && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-red-700" disabled={busy} onClick={() => setMode('withdraw')} data-testid="tk-withdraw">
              <Undo2 size={15} aria-hidden="true" /> {tr('help.withdraw')}
            </button>
          )}
        </div>
      )}
      {mode === 'reopen' && <ReopenBox t={t} mine onClose={() => setMode(null)} />}
      {mode === 'withdraw' && (
        <ConfirmDialog title={tr('help.withdraw')} confirmLabel={tr('help.withdraw_yes')} cancelLabel={tr('help.keep_open')} danger busy={busy}
          onConfirm={() => status.mutate('withdrawn')} onClose={() => { if (!busy) { setMode(null); setError('') } }} testid="tk-withdraw-confirm" okTestid="tk-withdraw-yes">
          <p>{tr('help.withdraw_q')}</p>
          <FormError text={error} testid="tk-person-error" />
        </ConfirmDialog>
      )}
      {mode !== 'withdraw' && <FormError text={error} testid="tk-person-error" />}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── rating */

function RateBox({ t }) {
  const { t: tr } = useHelpText()
  const apply = useApply(t.id)
  const [rating, setRating] = useState(0)
  const [comment, setComment] = useState('')
  const [err, setErr] = useState('')
  const [error, setError] = useState('')
  const rate = useMutation({
    mutationFn: () => api.post(`/api/help/tickets/${t.id}/rate`, { rating, comment: comment.trim() || null }).then((r) => r.data),
    onSuccess: (data) => { apply(data); toast.success(tr('help.rated_thanks')) },
    onError: (e) => {
      const r = splitErrors(e, ['rating', 'comment'], tr('help.rate_failed'))
      setErr(r.fields.rating || r.fields.comment || ''); setError(r.text); toast.error(r.toast)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (!rating) { setErr(tr('help.choose_rating')); document.getElementById('tk-rate-1')?.focus(); return }
    setErr(''); setError('')
    rate.mutate()
  }
  return (
    <form className="card p-4 space-y-3 border-emerald-200" onSubmit={submit} noValidate aria-labelledby="tk-rate-title" data-testid="tk-rate">
      <div>
        <h2 id="tk-rate-title" className="section-title mb-0">{tr('help.how_did')}</h2>
        <p className="text-xs text-slate-500 mt-0.5">{tr('help.rate_hint')}</p>
      </div>
      <div role="radiogroup" aria-labelledby="tk-rate-title" aria-describedby={err ? 'tk-rate-error' : undefined} className="grid grid-cols-5 gap-1.5 sm:flex sm:gap-2">
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} id={`tk-rate-${n}`} type="button" role="radio" aria-checked={rating === n} onClick={() => { setRating(n); setErr('') }}
            data-testid={`tk-rate-${n}`} disabled={rate.isPending}
            className={`flex flex-col items-center justify-center gap-0.5 rounded-lg border px-1 sm:px-3 py-2 min-h-11 text-xs font-medium ${rating === n ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300'}`}>
            <span className="flex items-center gap-0.5 text-sm font-semibold"><Star size={13} aria-hidden="true" className={rating >= n ? 'fill-current' : ''} /> {n}</span>
            <span className="text-[10px] sm:text-xs leading-tight text-center">{tr(`help.rate.${n}`)}</span>
          </button>
        ))}
      </div>
      <FieldError id="tk-rate-error" text={err} />
      <div>
        <label htmlFor="tk-rate-comment" className="label">{tr('help.add_comment')} <span className="font-normal text-slate-400">{tr('help.optional')}</span></label>
        <textarea id="tk-rate-comment" rows={2} className="input" maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} disabled={rate.isPending} />
      </div>
      <FormError text={error} />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" disabled={rate.isPending} data-testid="tk-rate-save">
        {rate.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Star size={15} aria-hidden="true" />} {tr('help.save_rating')}
      </button>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── Phase 5: the joiner a ticket is for */

// For the helpdesk team (English): who joins, where and when, and the day IT must be ready by
function JoinerBox({ j, isHR, tx, active }) {
  const to = j.employee_id ? `/employees/${j.employee_id}` : j.candidate_id ? `/joiners/${j.candidate_id}` : null
  const late = active && j.needed_by && j.needed_by < todayIso()
  const job = [j.designation, j.department].filter(Boolean).join(' · ')
  return (
    <section className="card p-4 space-y-1.5 border-sky-200" aria-labelledby="tk-joiner-title" data-testid="ticket-joiner">
      <h2 id="tk-joiner-title" className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
        <UserPlus size={13} aria-hidden="true" /> For Joiner
      </h2>
      <p className="text-sm font-semibold text-slate-900 break-words">
        {isHR && to ? <Link to={to} className="text-brand-700 hover:underline" data-testid="ticket-joiner-link"><bdi>{j.name}</bdi></Link> : <bdi>{j.name}</bdi>}
        {j.employee_id && <span className="ms-2 text-xs font-medium text-emerald-700">Joined</span>}
      </p>
      {job && <p className="text-sm text-slate-700 break-words">{job}</p>}
      <p className="text-sm text-slate-600 flex flex-wrap items-center gap-x-4 gap-y-1">
        {j.site && <span className="inline-flex items-center gap-1"><MapPin size={13} aria-hidden="true" /> {j.site}</span>}
        {j.joining_date && <span className="inline-flex items-center gap-1"><CalendarDays size={13} aria-hidden="true" /> Joining {tx.day(j.joining_date)}</span>}
      </p>
      {j.needed_by && (
        <p className={`text-sm inline-flex items-center gap-1 ${late ? 'font-semibold text-red-700' : 'font-medium text-slate-900'}`} data-testid="ticket-joiner-needed">
          <CalendarClock size={13} aria-hidden="true" /> Needed by {tx.day(j.needed_by)}{late ? ' (past)' : ''}
        </p>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function HelpTicket() {
  const { id } = useParams()
  const { user } = useAuth()
  const [view, setView] = useState(null)
  const [teamReopen, setTeamReopen] = useState(false)
  const helpRefresh = useHelpRefresh()
  const q = useQuery({ queryKey: ['help-ticket', String(id)], queryFn: () => api.get(`/api/help/tickets/${id}`).then((r) => r.data) })
  const t = q.data
  const me = user?.id
  const mine = !!t && t.employee?.id === me
  const team = !!t && !mine
  const tx = useHelpText(team)
  const tr = tx.t
  const back = (
    <Link to={!t || mine ? '/help' : '/helpdesk'} className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {!t || mine ? tr('help.title') : 'Helpdesk'}
    </Link>
  )
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError || !t) {
    return <div className="space-y-4">{back}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={tr('help.ticket_error')} testId="ticket-load-error" /></div>
  }
  const can = t.can || {}
  const due = dueLine(t, tx)
  const msgs = t.messages || []
  return (
    <div className="space-y-4 max-w-4xl" data-testid="ticket-page">
      {back}
      <section className={`card p-4 space-y-2 ${breached(t) && isActive(t) ? 'border-red-200' : ''}`} aria-labelledby="tk-title">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-mono text-xs text-slate-500" dir="ltr" data-testid="ticket-number">{t.number}</span>
          <TicketStatusBadge t={t} team={team} testid="ticket-status" />
          <BreachBadges t={t} team={team} testid="ticket-breach" />
          {t.reopened > 0 && <span className="text-[11px] rounded-full bg-slate-100 text-slate-600 px-2 py-0.5">{tr('help.reopened_n', { n: t.reopened })}</span>}
          {team && t.restricted && <RestrictedChip testid="ticket-restricted" />}
        </div>
        <h1 id="tk-title" className="page-title break-words">{t.subject}</h1>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-600">
          <span className="inline-flex items-center gap-1.5" data-testid="ticket-category"><CategoryIcon icon={t.category?.icon} size={14} /> {t.category?.name}</span>
          <span>{t.priority === 'urgent' ? tr('help.urgent') : t.priority === 'low' || t.priority === 'high' ? tr(`help.prio.${t.priority}`) : tr('help.prio_normal')}</span>
          {team && (
            <span className="inline-flex items-center gap-1 min-w-0 break-words" data-testid="ticket-person">
              {!t.employee && <EyeOff size={14} aria-hidden="true" />}
              {t.employee ? personLine(t) : 'Anonymous: the name is hidden'}
            </span>
          )}
          <span data-testid="ticket-assignee">{t.assignee ? tr('help.with', { name: t.assignee.id === me ? tr('help.you_lower') : t.assignee.name }) : tr('help.not_assigned_yet')}</span>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
          <span>{tr('help.raised_at', { when: tx.when(t.created_at) })}</span>
          {due && <span className={`inline-flex items-center gap-1 ${breached(t) ? 'text-red-700 font-semibold' : 'text-slate-700'}`} data-testid="ticket-due"><CalendarClock size={12} aria-hidden="true" /> {due}</span>}
          {t.first_response_at && <span>{tr('help.first_reply', { when: tx.when(t.first_response_at) })}</span>}
          {t.resolved_at && <span>{tr('help.solved_at', { when: tx.when(t.resolved_at) })}</span>}
          {t.closed_at && <span>{tr('help.closed_at', { when: tx.when(t.closed_at) })}</span>}
        </div>
        {t.closes_on && (
          <p className="text-sm text-slate-700" data-testid="ticket-closes-on">
            {mine ? tr('help.closes_on', { date: tx.day(t.closes_on) }) : `Closes by itself on ${tx.day(t.closes_on)}.`}
          </p>
        )}
        {t.category?.confidential && (
          <p className="text-xs text-slate-500">{mine ? tr('help.confidential_mine') : 'Confidential: only the grievance committee can see this ticket.'}</p>
        )}
      </section>

      {t.joiner && <JoinerBox j={t.joiner} isHR={user?.role === 'admin'} tx={tx} active={isActive(t)} />}

      <section className="card p-4" aria-labelledby="tk-desc-title">
        <h2 id="tk-desc-title" className="text-xs font-semibold uppercase tracking-wider text-slate-500">{mine ? tr('help.what_you_asked') : 'What they asked'}</h2>
        <p className="text-sm text-slate-900 mt-1.5 whitespace-pre-wrap break-words" data-testid="ticket-description">{t.description}</p>
      </section>

      <section aria-labelledby="tk-thread-title" className="space-y-2">
        <h2 id="tk-thread-title" className="section-title mb-0">{tr('help.conversation')}</h2>
        {msgs.length === 0 ? (
          <div className="card"><EmptyState compact icon={MessageSquare} title={mine ? tr('help.no_replies') : 'No Replies Yet'} testid="ticket-thread" /></div>
        ) : (
          <ul className="space-y-2" data-testid="ticket-thread">
            {msgs.map((m) => <Message key={m.id} m={m} me={me} mine={mine} onView={setView} />)}
          </ul>
        )}
      </section>

      {t.rating ? (
        <section className="card p-4" data-testid="ticket-rating">
          <p className="text-sm text-slate-800 flex items-center gap-1.5">
            <Star size={15} className="text-amber-500 fill-current" aria-hidden="true" />
            {mine ? tr('help.you_rated') : 'Rated'} <b>{tr('help.of5', { n: t.rating })}</b> ({mine ? tr(`help.rate.${t.rating}`) : RATING_LABELS[t.rating]})
          </p>
          {t.rating_comment && <p className="text-sm text-slate-600 mt-1 whitespace-pre-wrap break-words">“{t.rating_comment}”</p>}
        </section>
      ) : null}

      {mine && can.rate && <RateBox t={t} />}
      {(can.reply || (team && can.note)) && <ReplyBox t={t} team={team} />}
      {team && (can.assign || can.status || can.solve || can.priority) && <TeamActions key={`${t.assignee?.id || 'none'}-${t.priority}`} t={t} me={me} />}
      {team && t.category?.confidential && <CaseAccessCard kind="grievance" caseId={t.id} onChanged={helpRefresh} />}
      {team && can.reopen && (
        <section className="card p-4 space-y-2" aria-label="Reopen">
          {teamReopen ? <ReopenBox t={t} mine={false} onClose={() => setTeamReopen(false)} /> : (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={() => setTeamReopen(true)} data-testid="tk-reopen">
              <RotateCcw size={15} aria-hidden="true" /> Reopen
            </button>
          )}
        </section>
      )}
      {mine && <PersonActions t={t} />}
      {view && <ReceiptViewer view={view} onClose={() => setView(null)} />}
    </div>
  )
}
