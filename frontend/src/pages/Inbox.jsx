import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Inbox as InboxIcon, Check, X, Loader2, ExternalLink, AlertTriangle, CheckCircle2, UserCheck, EyeOff } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import LoadError from '../components/LoadError'
import { fmtDay } from '../components/journeyCommon'
import { errorText } from '../services/errors'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'

/* Phase 10 B: everything waiting for this person, from every module, in one list.
 * Each item carries the module's own approve / reject endpoints; the same permission
 * checks run there. Reminders (unmatched faces, draft payroll, ...) just link to the page.
 * Phase 11 A: journey tasks (kind journey_task). A tick-box one has a single "done" action
 * (Mark done); the rest open the journey. They are not part of bulk approve / reject:
 * "approve" means nothing for a task, and each one is a single tap anyway. */

const ACTIONABLE = ['leave', 'overtime', 'correction', 'access_request', 'probation_decision', 'expense', 'travel', 'document', 'profile_change', 'review', 'pip', 'job_change']   // probation_decision: Phase 12; expense, travel: Phase 14 A; document: 14 D
ACTIONABLE.push('supplies_request')   // 76: a manager approves or rejects a supplies request
// [filter, message key] (inbox.js)
const FILTERS = [
  ['all', 'f.all'], ['leave', 'k.leave'], ['overtime', 'k.overtime'], ['correction', 'f.correction'],
  ['access_request', 'f.access'], ['journey_task', 'f.tasks'], ['probation', 'f.reviews'], ['exit', 'f.exits'], ['expense', 'f.expenses'], ['travel', 'k.travel'], ['help', 'k.help'], ['policy', 'f.policies'], ['document', 'f.documents'], ['profile_change', 'f.profiles'], ['job_change', 'f.job_changes'], ['pay_revision', 'f.pay_revisions'], ['review', 'f.performance'], ['pip', 'f.pips'], ['survey', 'f.surveys'], ['course', 'f.courses'], ['feed_report', 'f.reported'], ['award_nomination', 'f.awards'], ['okr_checkin', 'f.okrs'], ['feedback_request', 'f.feedback'], ['one_on_one', 'f.one_on_ones'], ['jd_proposal', 'f.jd_proposals'], ['privacy_request', 'f.privacy'], ['reminders', 'f.reminders'],
]
const TASK = 'journey_task'
// Phase 13: a resignation. The manager's one action is labelled ("Acknowledge"); HR's items only open the exit.
const EXIT = 'exit'
// Phase 14 A: sending an expense claim or a trip back needs a reason (the person fixes it from that)
const NOTE_NEEDED = ['expense', 'travel', 'document', 'profile_change', 'pip', 'job_change']        // 14 D: rejecting a document needs a reason
// After acting on these, the module's own lists and pages are refreshed too
const KIND_KEYS = {
  exit: [['exits'], ['exit']],
  expense: [['expense-claims'], ['expense-claim']],
  travel: [['trips'], ['trip']],
  document: [['vault-queue'], ['vault-employee'], ['id-docs']],          // Phase 14 D
  profile_change: [['profile-requests'], ['directory'], ['org-chart']],   // Phase 14 F
  job_change: [['job-changes'], ['job-timeline']], pay_revision: [['pay-revisions'], ['pay-revision']],   // 15 D
  review: [['perf-me'], ['perf-form'], ['perf-cycle'], ['perf-calibration']], pip: [['perf-pip'], ['perf-me']],   // 15 B
  feed_report: [['feed'], ['feed-post'], ['feed-card']], award_nomination: [['awards']],   // 16 B
  survey: [['surveys-me'], ['survey-count'], ['survey']],   // 16 A
  course: [['learning-me'], ['learning-summary']],   // 34 J
  okr_checkin: [['okrs'], ['okr'], ['okr-tree']], feedback_request: [['feedback-requests']], one_on_one: [['one-on-ones'], ['one-on-one']],   // 15 C
  supplies_request: [['supplies-team'], ['supplies-mine']],   // 76
}
const isProbation = (kind) => kind === 'probation_review' || kind === 'probation_decision' || kind === 'internship_review'
// Phase 14 B: a helpdesk ticket (to answer, or the person's reply is needed). No actions: it opens the ticket.
const HELP = 'help'
// Phase 14 D: a policy to read and accept. No actions: it opens the policy.
const POLICY = 'policy'
const OKR_KINDS = ['okr_checkin', 'feedback_request', 'one_on_one']          // Phase 15 C: they open their page
const LINK_KINDS = ['jd_proposal', 'privacy_request']          // §77: no actions here, they open their page
LINK_KINDS.push('disclosure', 'disclosure_overdue')            // §80 D7: a disclosure to fill; HR: a round overdue
const isReminder = (kind) => !ACTIONABLE.includes(kind) && kind !== TASK && kind !== EXIT && kind !== HELP && kind !== POLICY && !isProbation(kind) && !OKR_KINDS.includes(kind) && !LINK_KINDS.includes(kind) && kind !== 'pay_revision' && kind !== 'survey' && kind !== 'course' && kind !== 'feed_report' && kind !== 'award_nomination' && kind !== 'letter_sign'
const KIND_TONE = {
  leave: 'bg-sky-50 text-sky-700', overtime: 'bg-orange-50 text-orange-700', correction: 'bg-violet-50 text-violet-700',
  access_request: 'bg-amber-50 text-amber-800', journey_task: 'bg-emerald-50 text-emerald-700',
  probation_review: 'bg-teal-50 text-teal-800', probation_decision: 'bg-teal-50 text-teal-800',
  internship_review: 'bg-brand-50 text-brand-700', exit: 'bg-rose-50 text-rose-700',
  expense: 'bg-lime-50 text-lime-800', travel: 'bg-cyan-50 text-cyan-800', help: 'bg-fuchsia-50 text-fuchsia-800',
  policy: 'bg-yellow-50 text-yellow-800', document: 'bg-stone-100 text-stone-700',
  profile_change: 'bg-blue-50 text-blue-800',
  job_change: 'bg-violet-50 text-violet-700', pay_revision: 'bg-emerald-50 text-emerald-700',
  successor_proposed: 'bg-brand-50 text-brand-700',   // §74
  review: 'bg-amber-50 text-amber-800', pip: 'bg-red-50 text-red-700',
  survey: 'bg-teal-50 text-teal-800', course: 'bg-sky-50 text-sky-800', feed_report: 'bg-amber-50 text-amber-800', award_nomination: 'bg-yellow-50 text-yellow-800', letter_sign: 'bg-brand-50 text-brand-700',
  okr_checkin: 'bg-brand-50 text-brand-700', feedback_request: 'bg-emerald-50 text-emerald-700', one_on_one: 'bg-sky-50 text-sky-800',
  advert: 'bg-amber-50 text-amber-800', shortlist: 'bg-emerald-50 text-emerald-700',
  supplies_request: 'bg-lime-50 text-lime-800', supplies_issue: 'bg-lime-50 text-lime-800', supplies_order: 'bg-lime-50 text-lime-800', supplies_adjustment: 'bg-lime-50 text-lime-800',   // 76
  jd_proposal: 'bg-brand-50 text-brand-700', privacy_request: 'bg-amber-50 text-amber-800',   // §77
  disclosure: 'bg-teal-50 text-teal-800', disclosure_overdue: 'bg-amber-50 text-amber-800',   // §80 D7
}
const KIND_LABEL = {
  leave: 'Leave', overtime: 'Overtime', correction: 'Correction', access_request: 'Access Request', journey_task: 'Task',
  probation_review: 'Probation', probation_decision: 'Probation', internship_review: 'Internship', exit: 'Exit', expense: 'Expense', travel: 'Travel', help: 'Helpdesk', policy: 'Policy', document: 'Document', profile_change: 'Profile Change', job_change: 'Job Change', pay_revision: 'Pay Revision', review: 'Review', pip: 'PIP', survey: 'Survey', course: 'Course', feed_report: 'Reported Comment', award_nomination: 'Nominate', letter_sign: 'Letter to Sign', okr_checkin: 'OKR Check-In', feedback_request: 'Feedback Asked', one_on_one: '1:1',
  successor_proposed: 'Successor',   // §74
  unmatched_faces: 'Faces', payroll_draft: 'Payroll', login_sheet: 'Login Sheets', incident: 'Incident', webhook_failing: 'Webhook',
  access_review: 'Access Review', access_review_hr: 'Access Review', access_review_due: 'Access Review',   // 34 K
  advert: 'Advert', shortlist: 'Shortlist',   // §70: the hiring manager's tasks
  payroll_check: 'Payroll', payroll_check_returned: 'Payroll',   // Phase 5: a new hire's pay, bank and IDs
  incentive_run: 'Incentive', incentive_line: 'Incentive', incentive_returned: 'Incentive', payroll_sent: 'Payroll',   // Phase 7
  supplies_request: 'Supplies', supplies_issue: 'Supplies', supplies_order: 'Supplies', supplies_adjustment: 'Supplies',   // 76
  jd_proposal: 'JD Template Change', privacy_request: 'Privacy Request',   // §77
  disclosure: 'Disclosure', disclosure_overdue: 'Disclosures overdue',   // §80 D7
}
// The chip in the reader's language (KIND_LABEL stays English: the server's titles start with it)
const KIND_ALIAS = { probation_decision: 'probation_review', access_review_hr: 'access_review', access_review_due: 'access_review',
  payroll_check: 'payroll_draft', payroll_check_returned: 'payroll_draft',
  supplies_request: 'supplies', supplies_issue: 'supplies', supplies_order: 'supplies', supplies_adjustment: 'supplies',
  incentive_run: 'incentive', incentive_line: 'incentive', incentive_returned: 'incentive', payroll_sent: 'payroll_draft',
  disclosure_overdue: 'disclosure' }
const kindLabel = (t, kind) => (KIND_LABEL[kind] ? t(`inbox.k.${KIND_ALIAS[kind] || kind}`) : kind)

const keyOf = (item) => `${item.kind}-${item.id}`
// UI-038: "Leave: Bob" beside a Leave chip shows just "Bob"
const titleOf = (item) => {
  const label = KIND_LABEL[item.kind]
  const t = String(item.title || '')
  return label && t.toLowerCase().startsWith(`${label.toLowerCase()}: `) ? t.slice(label.length + 2) : t
}
const actionable = (item) => ACTIONABLE.includes(item.kind) && (item.actions || []).length > 0
const inFilter = (filter, item) => filter === 'all' || (filter === 'reminders' ? isReminder(item.kind)
  : filter === 'probation' ? isProbation(item.kind) : item.kind === filter)
const doneAction = (item) => item.kind === TASK && (item.actions || []).some((a) => a.action === 'done')
// One labelled action, not part of bulk approve / reject (e.g. Acknowledge a resignation)
const singleAction = (item) => (item.kind === EXIT ? (item.actions || []).find((a) => a.action === 'approve') : null)
const PAST_LABEL = { Acknowledge: 'ack', 'Send back': 'back' }
const VERBS = ['approve', 'reject', 'done', 'hide', 'keep']

// The server writes "due 14 Jun"; with the due date at hand, show the year when it is not this year
function subtitleOf(item) {
  if (item.kind !== TASK || !item.created_at) return item.subtitle
  return String(item.subtitle || '').replace(/due \d{1,2} [A-Za-z]{3}\b/, `due ${fmtDay(item.created_at)}`)
}

const hasRtf = typeof Intl !== 'undefined' && !!Intl.RelativeTimeFormat
const rtf = hasRtf ? new Intl.RelativeTimeFormat('en', { numeric: 'always' }) : null
function parseWhen(iso) {
  if (!iso) return null
  const s = String(iso)
  const d = new Date(s.length === 10 ? `${s}T00:00:00` : /[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`)
  return Number.isNaN(d.getTime()) ? null : d
}
// locale: the reader's (left out, English)
export function timeAgo(iso, locale) {
  const d = parseWhen(iso)
  if (!d) return ''
  const secs = Math.round((d.getTime() - Date.now()) / 1000)
  const abs = Math.abs(secs)
  const fmt = locale && hasRtf ? new Intl.RelativeTimeFormat(locale, { numeric: 'auto' }) : rtf
  if (abs < 60) return locale && hasRtf ? fmt.format(0, 'second') : 'just now'
  const [n, unit] = abs < 3600 ? [secs / 60, 'minute'] : abs < 86400 ? [secs / 3600, 'hour']
    : abs < 86400 * 30 ? [secs / 86400, 'day'] : abs < 86400 * 365 ? [secs / (86400 * 30), 'month'] : [secs / (86400 * 365), 'year']
  const v = Math.trunc(n)
  return fmt ? fmt.format(v, unit) : `${Math.abs(v)} ${unit}${Math.abs(v) === 1 ? '' : 's'} ago`
}

function callAction(item, name, note, t) {
  const a = (item.actions || []).find((x) => x.action === name)
  if (!a) return Promise.reject(new Error(t(name === 'done' ? 'inbox.cant_done' : name === 'approve' ? 'inbox.cant_approve' : 'inbox.cant_reject')))
  return api.request({
    method: (a.method || 'POST').toLowerCase(), url: a.path,
    data: a.needs_note ? { note: (note || '').trim() || null } : {},
  })
}

function Row({ item, gone, error, selected, onSelect, busy, onAct, onDismiss }) {
  const { t, lang, locale } = useI18n()
  const [noting, setNoting] = useState(false)
  const [note, setNote] = useState('')
  const k = keyOf(item)
  const canAct = actionable(item) && !gone
  const canDone = doneAction(item) && !gone
  const single = gone ? null : singleAction(item)
  const reject = (item.actions || []).find((a) => a.action === 'reject')
  const rejectLabel = reject?.label || t('inbox.reject')          // e.g. "Send back" (Phase 12 probation decisions)
  const noteRequired = !!reject?.note_required || NOTE_NEEDED.includes(item.kind)
  const [noteErr, setNoteErr] = useState('')
  const when = parseWhen(item.created_at)
  return (
    <li className={`px-4 py-3 ${error ? 'bg-red-50/50' : 'hover:bg-slate-50'}`} data-testid={`inbox-${k}`}>
      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="flex items-start gap-3 min-w-0 flex-1">
          {canAct ? (
            // UI-010: a 44 px tap area on phones around the box
            <label className="-m-3 flex min-h-11 min-w-11 shrink-0 cursor-pointer items-center justify-center self-start sm:m-0 sm:mt-1 sm:min-h-0 sm:min-w-0">
              <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600 sm:h-4 sm:w-4" checked={selected}
                onChange={(e) => onSelect(k, e.target.checked)} aria-label={t('inbox.select', { title: item.title })} />
            </label>
          ) : <span className="w-5 shrink-0 sm:w-4" aria-hidden="true" />}
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ${KIND_TONE[item.kind] || 'bg-slate-100 text-slate-600'}`}>
                {kindLabel(t, item.kind)}
              </span>
              <p className="text-sm font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{titleOf(item)}</p>
              {item.overdue && (
                <span className="px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap bg-red-50 text-red-700 ring-1 ring-inset ring-red-600/15" data-testid={`inbox-overdue-${k}`}>{t('inbox.overdue')}</span>
              )}
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              {subtitleOf(item)}
              {item.employee?.employee_code && <span className="ms-1.5 font-mono text-slate-400" dir="ltr">#{item.employee.employee_code}</span>}
              {when && <> · <time dateTime={when.toISOString()} title={when.toLocaleString()}>{timeAgo(item.created_at, lang === 'en' ? undefined : locale)}</time></>}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0 ps-7 sm:ps-0">
          {item.kind === 'feed_report' && !gone ? (                  // Phase 16 B: a reported comment, hide or keep
            <>
              {item.link && <Link to={item.link} className="btn-secondary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" aria-label={`${t('inbox.open')} ${item.title}`}><ExternalLink size={14} /> {t('inbox.open')}</Link>}
              {(item.actions || []).map((a) => (
                <button key={a.action} type="button" disabled={busy} data-testid={`inbox-${a.action}-${k}`} aria-label={`${a.label} ${item.title}`}
                  className={a.action === 'hide' ? 'btn-primary bg-red-600 hover:bg-red-700 min-h-11 px-3 py-1.5 text-xs sm:min-h-0' : 'btn-secondary min-h-11 px-3 py-1.5 text-xs sm:min-h-0'}
                  onClick={() => onAct(item, a.action)}>
                  {busy ? <Loader2 size={14} className="animate-spin" /> : a.action === 'hide' ? <EyeOff size={14} /> : <Check size={14} />} {a.label}
                </button>
              ))}
            </>
          ) : canAct ? (
            <>
              <button type="button" className="btn-secondary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" disabled={busy}
                aria-label={`${rejectLabel} ${item.title}`}
                onClick={() => (reject?.needs_note ? setNoting((v) => !v) : onAct(item, 'reject'))}>
                <X size={14} /> {rejectLabel}
              </button>
              <button type="button" className="btn-primary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" disabled={busy}
                aria-label={`${t('inbox.approve')} ${item.title}`} onClick={() => onAct(item, 'approve')}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} {t('inbox.approve')}
              </button>
            </>
          ) : single ? (
            <>
              {item.link && (
                <Link to={item.link} className="btn-secondary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" aria-label={`${t('inbox.open')} ${item.title}`}>
                  <ExternalLink size={14} /> {t('inbox.open')}
                </Link>
              )}
              <button type="button" className="btn-primary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" disabled={busy} data-testid={`inbox-single-${k}`}
                aria-label={`${single.label || t('inbox.approve')} ${item.title}`} onClick={() => onAct(item, 'approve')}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} {single.label || t('inbox.approve')}
              </button>
            </>
          ) : canDone ? (
            <button type="button" className="btn-primary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" disabled={busy}
              aria-label={`${t('inbox.mark_done_aria')} ${item.title}`} onClick={() => onAct(item, 'done')}>
              {busy ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} {t('inbox.mark_done')}
            </button>
          ) : gone ? (
            <button type="button" className="btn-secondary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" aria-label={`${t('inbox.dismiss')} ${item.title}`} onClick={() => onDismiss(k)}>
              {t('inbox.dismiss')}
            </button>
          ) : item.link ? (
            <Link to={item.link} className="btn-secondary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" aria-label={`${t('inbox.open')} ${item.title}`}>
              <ExternalLink size={14} /> {t('inbox.open')}
            </Link>
          ) : null}
        </div>
      </div>
      {noting && canAct && (
        <form className="mt-2 ms-7 flex flex-col sm:flex-row gap-2" data-testid={`inbox-note-form-${k}`}
          onSubmit={(e) => {
            e.preventDefault()
            if (noteRequired && note.trim().length < 3) { setNoteErr(t('inbox.note_err')); return }
            setNoteErr('')
            onAct(item, 'reject', note).then((ok) => ok && setNoting(false))
          }}>
          <label htmlFor={`inbox-note-${k}`} className="sr-only">
            {t(noteRequired ? 'inbox.note_req' : 'inbox.note_opt', { title: item.title })}
          </label>
          <div className="flex-1">
            <input id={`inbox-note-${k}`} className="input py-1.5 text-sm w-full" maxLength={300} autoFocus
              placeholder={t(noteRequired ? 'inbox.note_req_ph' : 'inbox.note_opt_ph')}
              value={note} onChange={(e) => { setNote(e.target.value); setNoteErr('') }}
              aria-invalid={noteErr ? true : undefined} aria-describedby={noteErr ? `inbox-note-${k}-error` : undefined}
              onKeyDown={(e) => { if (e.key === 'Escape') setNoting(false) }} />
            {noteErr && <p id={`inbox-note-${k}-error`} className="text-xs text-red-600 mt-1">{noteErr}</p>}
          </div>
          <div className="flex gap-2">
            <button type="button" className="btn-secondary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" onClick={() => setNoting(false)}>{t('common.cancel')}</button>
            <button type="submit" className="btn-primary min-h-11 px-3 py-1.5 text-xs sm:min-h-0 bg-red-600 hover:bg-red-700" disabled={busy}
              aria-label={t('inbox.confirm', { action: rejectLabel.toLowerCase(), title: item.title })}>
              {busy && <Loader2 size={14} className="animate-spin" />} {rejectLabel}
            </button>
          </div>
        </form>
      )}
      {error && (
        <p className="mt-2 ms-7 flex items-start gap-1.5 text-xs text-red-700" role="alert" data-testid={`inbox-error-${k}`}>
          <AlertTriangle size={13} className="mt-px shrink-0" /> {error}
        </p>
      )}
    </li>
  )
}

export default function Inbox() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const { can } = useAuth()
  const hasTeam = can('team.leave.approve') || can('team.timesheet.approve')
  const [filter, setFilter] = useState('all')
  const [allFilters, setAllFilters] = useState(false)
  const [selected, setSelected] = useState(() => new Set())
  const [failed, setFailed] = useState({})          // key -> { item, text }: stays listed until it works or is dismissed
  const [busy, setBusy] = useState(() => new Set())
  const [bulkRunning, setBulkRunning] = useState(null)   // 'approve' | 'reject'
  const [bulkNote, setBulkNote] = useState('')

  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['inbox'],
    queryFn: () => api.get('/api/inbox').then((r) => r.data),
    refetchInterval: 60_000,
  })
  const serverItems = data?.items || []
  const counts = data?.counts || { total: 0, by_kind: {}, overdue: 0 }

  // The server's list, plus anything that failed and is no longer there (decided elsewhere)
  const items = useMemo(() => {
    const live = new Set(serverItems.map(keyOf))
    const orphans = Object.entries(failed).filter(([k]) => !live.has(k)).map(([, f]) => ({ ...f.item, __gone: true }))
    return [...serverItems, ...orphans]
  }, [serverItems, failed])
  const shown = items.filter((i) => inFilter(filter, i))
  const selectable = shown.filter((i) => actionable(i) && !i.__gone)
  const chosen = selectable.filter((i) => selected.has(keyOf(i)))
  const allChosen = selectable.length > 0 && chosen.length === selectable.length
  const chosenNeedNote = chosen.some((i) => (i.actions || []).find((a) => a.action === 'reject')?.needs_note)

  const chipCount = (key) => {
    const by = counts.by_kind || {}
    if (key === 'all') return counts.total ?? serverItems.length
    if (key === 'reminders') return Object.entries(by).filter(([k]) => isReminder(k)).reduce((s, [, n]) => s + (n || 0), 0)
    if (key === 'probation') return (by.probation_review || 0) + (by.probation_decision || 0) + (by.internship_review || 0)
    return by[key] || 0
  }

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['inbox'] })
    qc.invalidateQueries({ queryKey: ['inbox-count'] })
    for (const key of [['journey-tasks'], ['journeys'], ['journey']]) qc.invalidateQueries({ queryKey: key })   // a task done here
  }
  const setBusyKey = (k, on) => setBusy((b) => { const n = new Set(b); on ? n.add(k) : n.delete(k); return n })
  const select = (k, on) => setSelected((s) => { const n = new Set(s); on ? n.add(k) : n.delete(k); return n })

  // One call; returns true when it worked. Errors are kept on the row.
  const run = async (item, name, note) => {
    const k = keyOf(item)
    setBusyKey(k, true)
    try {
      await callAction(item, name, note, t)
      setFailed((f) => { const n = { ...f }; delete n[k]; return n })
      select(k, false)
      return true
    } catch (e) {
      const custom = (item.actions || []).find((x) => x.action === name)?.label
      setFailed((f) => ({ ...f, [k]: { item, text: errorText(e, t('inbox.fail_item', { verb: verbOf(name, custom) })) } }))
      return false
    } finally {
      setBusyKey(k, false)
    }
  }

  // "approve" / a server label like "Send back", for "Could not ..."
  const verbOf = (name, custom) => (custom ? custom.toLowerCase() : VERBS.includes(name) ? t(`inbox.verb.${name}`) : name)
  const actOne = async (item, name, note) => {
    const ok = await run(item, name, note)
    const custom = (item.actions || []).find((x) => x.action === name)?.label     // e.g. "Send back" -> "Sent back"
    const past = PAST_LABEL[custom] ? t(`inbox.past.${PAST_LABEL[custom]}`) : VERBS.includes(name) ? t(`inbox.past.${name}`) : name
    if (ok) toast.success(`${past}: ${item.title}`)
    else toast.error(t('inbox.fail', { verb: verbOf(name, custom), title: item.title }))
    if (ok) for (const key of KIND_KEYS[item.kind] || []) qc.invalidateQueries({ queryKey: key })
    refresh()
    return ok
  }

  const bulk = async (name) => {
    const list = [...chosen]
    if (!list.length) return
    setBulkRunning(name)
    let ok = 0
    let bad = 0
    for (const item of list) {              // one after another: each module checks its own rules
      if (await run(item, name, bulkNote)) ok += 1
      else bad += 1
    }
    setBulkRunning(null)
    const msg = `${t(name === 'approve' ? 'inbox.bulk.approve' : 'inbox.bulk.reject', { n: ok })}${bad ? t('inbox.bulk.failed', { n: bad }) : ''}`
    if (bad) toast.error(msg)
    else toast.success(msg)
    if (name === 'reject') setBulkNote('')
    for (const kind of new Set(list.map((i) => i.kind))) for (const key of KIND_KEYS[kind] || []) qc.invalidateQueries({ queryKey: key })
    refresh()
  }

  const dismiss = (k) => setFailed((f) => { const n = { ...f }; delete n[k]; return n })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><InboxIcon size={22} className="text-brand-600" aria-hidden="true" /> {t('inbox.title')}</h1>
          <p className="page-subtitle">
            <span data-testid="inbox-total">{t('inbox.waiting', { n: counts.total || 0 })}</span>
            {counts.overdue > 0 && <> · <span className="font-medium text-red-600" data-testid="inbox-overdue-count">{t('inbox.overdue_n', { n: counts.overdue })}</span></>}
            <span className="hidden sm:inline"> · {t('inbox.sub')}</span>
          </p>
        </div>
        {can('team.timesheet.approve') && (
          <Link to="/workflow?tab=stand-in" className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-brand-700 hover:underline sm:min-h-0"
            data-testid="inbox-standin-link">
            <UserCheck size={15} /> {t('inbox.standin')}
          </Link>
        )}
      </div>

      <div className="flex flex-wrap gap-2" role="group" aria-label={t('inbox.show')}>
        {FILTERS.map(([key, labelKey]) => {
          const n = chipCount(key)
          if (!allFilters && !n && key !== 'all' && key !== filter) return null
          return (
            <button key={key} type="button" aria-pressed={filter === key} data-testid={`inbox-filter-${key}`}
              onClick={() => { setFilter(key); setSelected(new Set()) }}
              className={`inline-flex min-h-11 items-center gap-1.5 rounded-full border px-3 py-1 text-sm sm:min-h-0 ${filter === key
                ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50'}`}>
              {t(`inbox.${labelKey}`)}
              <span className={`text-xs tabular-nums ${filter === key ? 'text-white' : 'text-slate-500'}`}>{n}</span>
            </button>
          )
        })}
        <button type="button" onClick={() => setAllFilters((v) => !v)} aria-expanded={allFilters} data-testid="inbox-more-filters"
          className="inline-flex min-h-11 items-center rounded-full px-3 py-1 text-sm font-medium text-brand-700 hover:underline sm:min-h-0">
          {t(allFilters ? 'inbox.fewer' : 'inbox.more')}
        </button>
      </div>

      {isLoading ? <LoadingSpinner /> : isError ? (
        <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback={t('inbox.load_error')} testId="inbox-load-error" />
      ) : shown.length === 0 ? (
        <div className="card"><EmptyState icon={CheckCircle2} title={t('inbox.empty')} testid="inbox-empty"
          text={t(filter !== 'all' ? 'inbox.empty_kind' : hasTeam ? 'inbox.empty_team' : 'inbox.empty_me')} /></div>
      ) : (
        <div className="card overflow-hidden">
          {selectable.length > 0 && (
            <div className="flex flex-wrap items-center gap-3 px-4 py-2.5 border-b border-slate-200 bg-slate-50">
              <label className="flex min-h-11 items-center gap-2 text-sm text-slate-600 cursor-pointer select-none sm:min-h-0">
                <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600 sm:h-4 sm:w-4" checked={allChosen} data-testid="inbox-select-all"
                  onChange={(e) => setSelected(e.target.checked ? new Set(selectable.map(keyOf)) : new Set())} />
                {t('inbox.select_all')}
              </label>
              {chosen.length > 0 && chosenNeedNote && (
                <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
                  <label htmlFor="inbox-bulk-note" className="text-xs text-slate-500">{t('inbox.bulk_reason')}</label>
                  <input id="inbox-bulk-note" className="input py-1 text-sm w-full sm:w-48" maxLength={300} value={bulkNote}
                    onChange={(e) => setBulkNote(e.target.value)} />
                </div>
              )}
              {chosen.length > 0 && <div className="flex flex-wrap gap-2 ms-auto">
                <button type="button" className="btn-secondary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" data-testid="bulk-reject"
                  disabled={!chosen.length || !!bulkRunning} onClick={() => bulk('reject')}>
                  {bulkRunning === 'reject' ? <Loader2 size={14} className="animate-spin" /> : <X size={14} />} {t('inbox.reject_sel', { n: chosen.length })}
                </button>
                <button type="button" className="btn-primary min-h-11 px-3 py-1.5 text-xs sm:min-h-0" data-testid="bulk-approve"
                  disabled={!chosen.length || !!bulkRunning} onClick={() => bulk('approve')}>
                  {bulkRunning === 'approve' ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} {t('inbox.approve_sel', { n: chosen.length })}
                </button>
              </div>}
            </div>
          )}
          <ul className="divide-y divide-slate-100" data-testid="inbox-list">
            {shown.map((item) => {
              const k = keyOf(item)
              return (
                <Row key={k} item={item} gone={!!item.__gone} error={failed[k]?.text} selected={selected.has(k)} onSelect={select}
                  busy={busy.has(k) || !!bulkRunning} onAct={actOne} onDismiss={dismiss} />
              )
            })}
          </ul>
        </div>
      )}
    </div>
  )
}
