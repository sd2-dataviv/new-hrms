import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Users, Wallet, Clock, Laptop, Building2, HelpCircle, Shield, Camera, Upload, X, AlertTriangle, Timer, PauseCircle, EyeOff,
  CircleDot, CheckCircle2, Loader2, Lock, Zap, Paperclip,
} from 'lucide-react'
import api from '../services/api'
import { receiptProblem, FormError, MAX_RECEIPT } from './expenseCommon'
import { useI18n, translate } from '../i18n'
import { RestrictedChip } from './CaseAccess'

/* Phase 14 B: what the helpdesk screens share (pages/Help.jsx, HelpTicket.jsx, Helpdesk.jsx).
 * Statuses: open, in_progress, waiting (the person is asked something; the clock is paused),
 * resolved ("Solved", closes by itself after some days), closed. */

export const HELP_KEYS = [['help-tickets'], ['help-ticket'], ['help-queue-probe'], ['inbox'], ['inbox-count']]
export function useHelpRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of HELP_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

export function useHelpCategories() {
  const { lang } = useI18n()
  return useQuery({
    queryKey: ['help-categories', lang],
    queryFn: () => api.get('/api/help/categories').then((r) => r.data),
    staleTime: 300_000,
  })
}

// "Is this person on the helpdesk team?" Anyone whose queue has tickets (IT / admin owners, the committee)
export function useQueueProbe(enabled = true) {
  return useQuery({
    queryKey: ['help-queue-probe'],
    queryFn: () => api.get('/api/help/tickets', { params: { scope: 'queue' } }).then((r) => r.data || []),
    staleTime: 60_000,
    retry: false,
    enabled,
  })
}

/* ─────────────────────────────────────────────────────────────── words and dates */

const asDate = (iso) => { const s = String(iso); return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`) }
const thisYear = (d) => d.getFullYear() === new Date().getFullYear()
export function whenText(iso, locale) {
  if (!iso) return ''
  const d = asDate(iso)
  if (Number.isNaN(d.getTime())) return String(iso)
  return d.toLocaleString(locale, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', ...(thisYear(d) ? {} : { year: 'numeric' }) })
}
export function dayText(iso, locale) {
  if (!iso) return ''
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`)
  if (Number.isNaN(d.getTime())) return String(iso)
  return d.toLocaleDateString(locale, { day: 'numeric', month: 'short', ...(thisYear(d) ? {} : { year: 'numeric' }) })
}
const EN_TEXT = { t: (k, v) => translate('en', k, v), when: (d) => whenText(d), day: (d) => dayText(d) }
// The team's view stays English; the person's follows their language
export function useHelpText(team = false) {
  const { t, locale } = useI18n()
  return useMemo(() => (team ? EN_TEXT : { t, when: (d) => whenText(d, locale), day: (d) => dayText(d, locale) }), [team, t, locale])
}

/* ─────────────────────────────────────────────────────────────── icons and badges */

const ICONS = { users: Users, wallet: Wallet, clock: Clock, laptop: Laptop, building: Building2, help: HelpCircle, shield: Shield }
export const ICON_CHOICES = Object.keys(ICONS)
export function CategoryIcon({ icon, size = 16, className = '' }) {
  const Icon = ICONS[icon] || HelpCircle
  return <Icon size={size} className={className} aria-hidden="true" />
}

const STATUS = {
  open: ['Open', 'bg-sky-50 text-sky-700', CircleDot],
  in_progress: ['In progress', 'bg-violet-50 text-violet-700', Loader2],
  waiting: ['Waiting for you', 'bg-amber-50 text-amber-800', PauseCircle],
  resolved: ['Solved', 'bg-emerald-50 text-emerald-700', CheckCircle2],
  closed: ['Closed', 'bg-slate-100 text-slate-600', Lock],
}
export const STATUS_KEYS = Object.keys(STATUS)
export const ACTIVE = ['open', 'in_progress', 'waiting']

// The person reads "Waiting for you" (their language, by code); the team reads "Waiting for the person"
export function statusLabel(status, team, serverLabel, tr) {
  if (team && status === 'waiting') return 'Waiting for the person'
  if (!team && tr && STATUS[status]) return tr(`help.st.${status}`)
  return serverLabel || STATUS[status]?.[0] || String(status || '').replace(/_/g, ' ')
}

export function TicketStatusBadge({ t, team, testid }) {
  const { t: tr } = useHelpText(team)
  const [, tone, Icon] = STATUS[t.status] || ['', 'bg-slate-100 text-slate-600', CircleDot]
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>
      <Icon size={11} aria-hidden="true" /> {statusLabel(t.status, team, t.status_label, tr)}
    </span>
  )
}

export const breached = (t) => !!(t?.response_breached || t?.resolution_breached)
export const isActive = (t) => ACTIVE.includes(t?.status)

// The time limit that matters now: the first reply, else the solution (tx from useHelpText)
export function dueLine(t, tx = EN_TEXT) {
  if (!t || !isActive(t)) return ''
  if (!t.first_response_at && t.response_due) return tx.t('help.first_reply_by', { when: tx.when(t.response_due) })
  if (t.resolution_due) return tx.t(t.paused ? 'help.solution_was_due' : 'help.solution_by', { when: tx.when(t.resolution_due) })
  return ''
}

export function BreachBadges({ t, team, testid }) {
  const { t: tr } = useHelpText(team)
  return (
    <>
      {breached(t) && (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-red-100 text-red-700 whitespace-nowrap"
          data-testid={testid}>
          <AlertTriangle size={11} aria-hidden="true" /> {tr('help.breached')}
        </span>
      )}
      {!breached(t) && t.breaching_soon && (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800 whitespace-nowrap">
          <Timer size={11} aria-hidden="true" /> {tr('help.due_soon')}
        </span>
      )}
      {t.paused && t.status === 'waiting' && (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800 whitespace-nowrap">
          <PauseCircle size={11} aria-hidden="true" /> {team ? 'Paused: waiting for the person' : tr('help.paused_you')}
        </span>
      )}
      {t.priority === 'urgent' && (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-50 text-rose-700 whitespace-nowrap">
          <Zap size={11} aria-hidden="true" /> {tr('help.urgent')}
        </span>
      )}
    </>
  )
}

// Breached first, then due soon, then the earliest time limit, then the newest
export function sortQueue(rows) {
  const due = (t) => Date.parse((!t.first_response_at ? t.response_due : t.resolution_due) || '') || Infinity
  const rank = (t) => (breached(t) && isActive(t) ? 0 : t.breaching_soon ? 1 : isActive(t) ? 2 : 3)
  return [...(rows || [])].sort((a, b) => rank(a) - rank(b) || due(a) - due(b) || String(b.created_at).localeCompare(String(a.created_at)))
}

export function personLine(t) {
  if (!t.employee) return 'Anonymous'
  return [t.employee.name, t.employee.employee_code ? `#${t.employee.employee_code}` : '', t.employee.department].filter(Boolean).join(' · ')
}

/* One ticket in a list (the person's "My tickets", the team's queue) */
export function TicketCard({ t, team, testid }) {
  const tx = useHelpText(team)
  const due = dueLine(t, tx)
  return (
    <li data-testid={testid}>
      <Link to={`/help/tickets/${t.id}`}
        className={`card block p-3 hover:border-brand-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 min-h-11 ${breached(t) && isActive(t) ? 'border-red-200' : ''}`}>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-mono text-[11px] text-slate-400" dir="ltr">{t.number}</span>
          <TicketStatusBadge t={t} team={team} />
          <BreachBadges t={t} team={team} />
          {team && t.restricted && <RestrictedChip testid={testid ? `${testid}-restricted` : undefined} />}
        </div>
        <p className="mt-1 font-medium text-slate-900 break-words">{t.subject}</p>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1">
            <CategoryIcon icon={t.category?.icon} size={12} /> {t.category?.name}
          </span>
          {team && (
            <span className="inline-flex items-center gap-1 min-w-0 break-words">
              {!t.employee && <EyeOff size={12} aria-hidden="true" />} {personLine(t)}
            </span>
          )}
          {team && <span>{t.assignee ? `With ${t.assignee.name}` : 'Not assigned'}</span>}
          {due && <span>{due}</span>}
          {!team && t.status === 'waiting' && <span className="font-semibold text-amber-800">{tx.t('help.reply_needed')}</span>}
          {!team && t.status === 'resolved' && !t.rating && <span className="font-medium text-emerald-700">{tx.t('help.solved_rate')}</span>}
        </div>
      </Link>
    </li>
  )
}

/* ─────────────────────────────────────────────────────────────── files */

export const MAX_FILES = 5
const kb = (n) => (n >= 1024 * 1024 ? `${(n / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`)
export const sizeText = (n) => (Number(n) > 0 ? kb(Number(n)) : '')

// Take a photo (phones) or pick photos / PDFs; the same checks as the server, before any upload
export function FilePicker({ id, files, onChange, error, setError, disabled, testid, team }) {
  const { t } = useHelpText(team)
  // receiptProblem's checks, in the viewer's words
  const problem = (f) => {
    if (!receiptProblem(f)) return ''
    if (!f.size) return t('help.file_empty')
    if (f.size > MAX_RECEIPT) return t('help.file_big', { mb: (f.size / (1024 * 1024)).toFixed(1) })
    return t('help.file_type')
  }
  const add = (e) => {
    const picked = [...(e.target.files || [])]
    e.target.value = ''                                           // the same file can be picked again
    if (!picked.length) return
    for (const f of picked) {
      const bad = problem(f)
      if (bad) { setError(`${f.name || t('help.file_fallback')}: ${bad}`); return }
    }
    if (files.length + picked.length > MAX_FILES) { setError(t('help.max_files', { n: MAX_FILES })); return }
    setError('')
    onChange([...files, ...picked])
  }
  const full = files.length >= MAX_FILES
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-2">
        <input id={`${id}-camera`} type="file" accept="image/*" capture="environment" className="sr-only peer/cam" onChange={add}
          disabled={disabled || full} aria-label={t('help.take_photo')} data-testid={`${testid || id}-camera`} />
        <label htmlFor={`${id}-camera`}
          className={`btn-secondary sm:hidden min-h-11 justify-center cursor-pointer text-sm peer-focus-visible/cam:ring-2 peer-focus-visible/cam:ring-brand-500 ${disabled || full ? 'opacity-60 pointer-events-none' : ''}`}>
          <Camera size={15} aria-hidden="true" /> {t('help.take_photo')}
        </label>
        <input id={id} type="file" multiple accept="image/jpeg,image/png,image/webp,application/pdf" className="sr-only peer/file" onChange={add}
          disabled={disabled || full} aria-label={t('help.attach_label', { n: MAX_FILES })} data-testid={testid || id}
          aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : `${id}-hint`} />
        <label htmlFor={id}
          className={`btn-secondary min-h-11 sm:min-h-0 justify-center cursor-pointer text-sm peer-focus-visible/file:ring-2 peer-focus-visible/file:ring-brand-500 ${disabled || full ? 'opacity-60 pointer-events-none' : ''}`}>
          <Upload size={15} aria-hidden="true" /> {t('help.photo_or_pdf')}
        </label>
      </div>
      <p id={`${id}-hint`} className="text-xs text-slate-400">{t('help.files_hint', { n: MAX_FILES })}</p>
      {files.length > 0 && (
        <ul className="space-y-1" data-testid={`${testid || id}-list`}>
          {files.map((f, i) => (
            <li key={`${f.name}-${i}`} className="flex items-center gap-2 text-sm text-slate-700 min-w-0">
              <Paperclip size={13} className="shrink-0 text-slate-400" aria-hidden="true" />
              <span className="min-w-0 flex-1 break-all">{f.name || t('help.photo')}</span>
              <span className="text-xs text-slate-400 shrink-0" dir="ltr">{sizeText(f.size)}</span>
              <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center shrink-0"
                onClick={() => onChange(files.filter((_, k) => k !== i))} disabled={disabled} aria-label={t('help.remove', { name: f.name || t('help.the_file') })}>
                <X size={14} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div id={`${id}-error`}><FormError text={error} testid={`${testid || id}-error`} /></div>
    </div>
  )
}

// A file of a message comes through the api client (it needs the sign-in header): { url, type, name }
export async function fetchHelpFile(f) {
  const { data, headers } = await api.get(f.url, { responseType: 'blob' })
  return { url: URL.createObjectURL(data), type: data.type || headers?.['content-type'] || f.type, name: f.name || 'file', title: f.name || 'File' }
}

/* ─────────────────────────────────────────────────────────────── text */

// Plain text with line breaks; "- " lines become a list
export function ArticleBody({ text, testid }) {
  const blocks = []
  for (const raw of String(text || '').split('\n')) {
    const line = raw.trimEnd()
    const item = /^\s*[-•*]\s+(.*)$/.exec(line)
    const last = blocks[blocks.length - 1]
    if (item) {
      if (last?.type === 'list') last.items.push(item[1])
      else blocks.push({ type: 'list', items: [item[1]] })
    } else if (!line.trim()) {
      blocks.push({ type: 'gap' })
    } else if (last?.type === 'p') {
      last.lines.push(line)
    } else {
      blocks.push({ type: 'p', lines: [line] })
    }
  }
  return (
    <div className="space-y-2 text-sm text-slate-800 leading-relaxed break-words" data-testid={testid}>
      {blocks.map((b, i) => (b.type === 'list' ? (
        <ul key={i} className="list-disc ps-5 space-y-1">{b.items.map((x, k) => <li key={k}>{x}</li>)}</ul>
      ) : b.type === 'p' ? (
        <p key={i} className="whitespace-pre-wrap">{b.lines.join('\n')}</p>
      ) : null))}
    </div>
  )
}

export function useDebounced(value, ms = 600) {
  const [v, setV] = useState(value)
  useEffect(() => { const h = setTimeout(() => setV(value), ms); return () => clearTimeout(h) }, [value, ms])
  return v
}

export const RATING_LABELS = { 1: 'Very poor', 2: 'Poor', 3: 'OK', 4: 'Good', 5: 'Very good' }
export const PRIORITIES = [['low', 'Low'], ['normal', 'Normal'], ['high', 'High'], ['urgent', 'Urgent: my work has stopped']]
export const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
