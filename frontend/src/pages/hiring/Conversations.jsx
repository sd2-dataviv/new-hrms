import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Globe, Hand, Loader2, Mail, MessageCircle, Search, Send, Smartphone, StickyNote, Undo2, UserRound, ArrowLeft } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { invalidProps } from '../../services/validate'
import { FormError, splitErrors } from '../../components/expenseCommon'
import { FieldError, fmtWhen } from '../../components/journeyCommon'
import { Badge, StatusBadge, HR_REASON, useDebounced } from '../../components/hiringCommon'
import { ALL_LANGS } from '../../i18n/langs'

/* Roadmap 29 D: HR's inbox of candidate chats (Meera, WhatsApp, SMS, web) and visitor chats handed to HR.
 *   GET /api/recruit/conversations?q&needs_hr&visitors   GET /{applicant_id}   POST /{applicant_id}/send|note|takeover|handback
 *   GET /sessions/{id}   POST /sessions/{id}/send|note|takeover|handback */

const BASE = '/api/recruit/conversations'
const POLL = 15_000
const OPEN = ['applied', 'screening', 'hr_review', 'shortlisted', 'interview', 'on_hold']
const CHANNEL_ICON = { whatsapp: MessageCircle, web: Globe, sms: Smartphone, email: Mail, note: StickyNote }
const CHANNEL_NAME = { whatsapp: 'WhatsApp', web: 'Web chat', sms: 'SMS', email: 'E-mail', note: 'Note' }
const LANG_NAME = Object.fromEntries(ALL_LANGS.map((l) => [l.code, l.english]))

const keyOf = (row) => (row.applicant_id ? `a${row.applicant_id}` : `s${row.session_id}`)

function ChannelIcon({ channel, size = 13 }) {
  const Icon = CHANNEL_ICON[channel]
  if (!Icon) return null
  return <Icon size={size} aria-label={CHANNEL_NAME[channel] || channel} className="shrink-0" />
}

/* ─────────────────────────────────────────────── thread list */

function ThreadList({ rows, selected, onPick }) {
  return (
    <ul className="divide-y divide-slate-100" data-testid="conv-list">
      {rows.map((r) => {
        const k = keyOf(r)
        const on = k === selected
        return (
          <li key={k}>
            <button type="button" onClick={() => onPick(r)} aria-current={on ? 'true' : undefined} data-testid="conv-thread-row"
              className={`w-full text-start px-3 py-2.5 min-h-11 flex flex-col gap-1 hover:bg-slate-50 ${on ? 'bg-brand-50/70' : ''}`}>
              <span className="flex items-center gap-2 min-w-0">
                <span className="font-medium text-slate-900 truncate flex-1 min-w-0">{r.name || 'Unknown'}</span>
                {r.unread > 0 && <span className="rounded-full bg-brand-600 text-white text-[11px] font-semibold px-1.5 min-w-5 text-center tabular-nums"
                  data-testid="conv-unread"><span aria-hidden="true">{r.unread}</span><span className="sr-only">{r.unread} unread</span></span>}
                {r.last?.at && <span className="text-[11px] text-slate-400 whitespace-nowrap">{fmtWhen(r.last.at)}</span>}
              </span>
              {r.last && (
                <span className="flex items-center gap-1 text-xs text-slate-500 min-w-0">
                  <ChannelIcon channel={r.last.channel} size={12} />
                  <span className="truncate">{r.last.author === 'candidate' ? '' : `${authorWord(r.last.author)}: `}{r.last.text}</span>
                </span>
              )}
              <span className="flex flex-wrap items-center gap-1">
                {r.needs_hr && <Badge tone="amber" testid="conv-needs-hr">Needs HR</Badge>}
                {(r.hr_reasons || []).map((x) => <Badge key={x}>{HR_REASON[x] || x}</Badge>)}
                {r.meera_active ? <Badge tone="blue"><Bot size={11} aria-hidden="true" /> Meera</Badge> : <Badge tone="brand"><UserRound size={11} aria-hidden="true" /> HR has it</Badge>}
                {!r.applicant_id && <Badge>Visitor</Badge>}
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}

const authorWord = (a, hrName) => ({ candidate: 'Candidate', meera: 'Meera', hr: hrName || 'HR', system: 'System' }[a] || a)

/* ─────────────────────────────────────────────── messages */

function Message({ m, name }) {
  if (m.author === 'system' && !m.note) {
    return (
      <li className="flex justify-center" data-testid="conv-message" data-author="system">
        <p className="max-w-[85%] text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-lg px-3 py-1.5 whitespace-pre-wrap break-words">
          {m.text} <span className="text-slate-400">· {fmtWhen(m.at)}</span>
        </p>
      </li>
    )
  }
  const mine = m.author !== 'candidate'
  const tone = m.note ? 'bg-amber-50 border-amber-200 text-amber-950'
    : m.author === 'candidate' ? 'bg-white border-slate-200 text-slate-900'
      : m.author === 'meera' ? 'bg-sky-50 border-sky-200 text-slate-900' : 'bg-brand-50 border-brand-200 text-slate-900'
  const Who = m.note ? StickyNote : m.author === 'meera' ? Bot : UserRound
  return (
    <li className={`flex ${mine ? 'justify-end' : 'justify-start'}`} data-testid="conv-message" data-author={m.note ? 'note' : m.author}>
      <div className={`max-w-[85%] rounded-xl border px-3 py-2 ${tone}`}>
        <p className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 mb-0.5">
          <Who size={12} aria-hidden="true" />
          <span>{m.note ? `Note by ${m.hr_name || 'HR'} (only HR sees it)` : m.author === 'candidate' ? (name || 'Candidate') : authorWord(m.author, m.hr_name)}</span>
          {!m.note && <ChannelIcon channel={m.channel} size={12} />}
          <span className="text-slate-400 font-normal">· {fmtWhen(m.at)}</span>
        </p>
        <p className="text-sm whitespace-pre-wrap break-words" dir="auto">{m.text}</p>
      </div>
    </li>
  )
}

function Messages({ list, name }) {
  const end = useRef(null)
  const last = list[list.length - 1]?.id
  useEffect(() => {        // only the message list scrolls, not the page
    const box = end.current?.closest('[data-scroll]')
    if (box) box.scrollTop = box.scrollHeight
  }, [last])
  if (!list.length) return <EmptyState compact icon={MessageCircle} title="No Messages Yet" text="Write below to start the chat." />
  return (
    <ol className="space-y-2 p-3" aria-label="Messages" aria-live="polite">
      {list.map((m) => <Message key={m.id} m={m} name={name} />)}
      <li ref={end} aria-hidden="true" />
    </ol>
  )
}

/* ─────────────────────────────────────────────── composer */

function Composer({ path, canNote, applications = [] }) {
  const qc = useQueryClient()
  const [text, setText] = useState('')
  const [note, setNote] = useState(false)
  const [appId, setAppId] = useState('')
  const [err, setErr] = useState({ fields: {}, text: '' })
  const send = useMutation({
    mutationFn: () => api.post(`${path}/${note ? 'note' : 'send'}`, { text: text.trim(), ...(appId ? { application_id: Number(appId) } : {}) }).then((r) => r.data),
    onSuccess: () => {
      setText(''); setErr({ fields: {}, text: '' })
      qc.invalidateQueries({ queryKey: ['hiring', 'conversations'] })
      toast.success(note ? 'Note added' : 'Sent')
    },
    onError: (e) => setErr(splitErrors(e, ['text', 'application_id'], note ? 'Could not add the note' : 'Could not send the message')),
  })
  const submit = (e) => {
    e.preventDefault()
    // TextIn: 1 to 4000 characters
    if (!text.trim()) { setErr({ fields: { text: 'Write a message first' }, text: '' }); return }
    if (text.trim().length > 4000) { setErr({ fields: { text: `Keep it to 4000 characters (now ${text.trim().length})` }, text: '' }); return }
    send.mutate()
  }
  return (
    <form onSubmit={submit} noValidate className="border-t border-slate-200 p-3 space-y-2" data-testid="conv-composer">
      {(canNote || applications.length > 1) && (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          {canNote && (
            <fieldset className="flex flex-wrap items-center gap-3">
              <legend className="sr-only">Send as</legend>
              <label className="flex items-center gap-1.5"><input type="radio" name="conv-kind" checked={!note} onChange={() => setNote(false)} /> To the candidate</label>
              <label className="flex items-center gap-1.5"><input type="radio" name="conv-kind" checked={note} onChange={() => setNote(true)} data-testid="conv-note-toggle" /> Note (only HR sees it)</label>
            </fieldset>
          )}
          {applications.length > 1 && (
            <label className="flex items-center gap-1.5 ms-auto">
              <span className="text-slate-500">About</span>
              <select id="conv-app" className="input py-1 min-h-9 max-w-[16rem]" value={appId} onChange={(e) => { setAppId(e.target.value); setErr((x) => ({ ...x, fields: { ...x.fields, application_id: '' } })) }} {...invalidProps('conv-app', err.fields.application_id)}>
                <option value="">No job in particular</option>
                {applications.map((a) => <option key={a.id} value={a.id}>{a.code} · {a.title}</option>)}
              </select>
            </label>
          )}
        </div>
      )}
      <div className="flex items-end gap-2">
        <div className="flex-1 min-w-0">
          <label htmlFor="conv-text" className="sr-only">{note ? 'Note' : 'Message'}</label>
          <textarea id="conv-text" rows={2} maxLength={4000} className={`input ${note ? 'bg-amber-50' : ''}`} value={text}
            placeholder={note ? 'A note for HR (the candidate never sees it)' : 'Write to the candidate'}
            onChange={(e) => { setText(e.target.value); if (err.fields.text) setErr((x) => ({ ...x, fields: { ...x.fields, text: '' } })) }} {...invalidProps('conv-text', err.fields.text)} data-testid="conv-text"
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit(e) }} />
        </div>
        <button type="submit" className="btn-primary" disabled={send.isPending} data-testid="conv-send">
          {send.isPending ? <Loader2 size={16} className="animate-spin" /> : note ? <StickyNote size={16} /> : <Send size={16} />} {note ? 'Add Note' : 'Send'}
        </button>
      </div>
      <FieldError id="conv-text-error" text={err.fields.text} />
      <FieldError id="conv-app-error" text={err.fields.application_id} />
      <FormError text={err.text} />
    </form>
  )
}

/* ─────────────────────────────────────────────── one thread */

function useAfterRead(key) {
  const qc = useQueryClient()
  return () => qc.setQueriesData({ queryKey: ['hiring', 'conversations', 'list'] }, (rows) => (Array.isArray(rows) ? rows.map((r) => (keyOf(r) === key ? { ...r, unread: 0 } : r)) : rows))
}

function HandButtons({ meeraActive, path, onDone }) {
  const qc = useQueryClient()
  const act = useMutation({
    mutationFn: (what) => api.post(`${path}/${what}`, {}).then((r) => r.data),
    onSuccess: (_, what) => { qc.invalidateQueries({ queryKey: ['hiring', 'conversations'] }); toast.success(what === 'takeover' ? 'You have the chat now; Meera stays quiet' : 'Handed back to Meera'); onDone?.() },
    onError: (e) => toast.error(errorText(e, 'Could not change who answers')),
  })
  return meeraActive ? (
    <button type="button" className="btn-secondary text-sm" onClick={() => act.mutate('takeover')} disabled={act.isPending} data-testid="conv-takeover">
      {act.isPending ? <Loader2 size={15} className="animate-spin" /> : <Hand size={15} />} Take Over
    </button>
  ) : (
    <button type="button" className="btn-secondary text-sm" onClick={() => act.mutate('handback')} disabled={act.isPending} data-testid="conv-handback">
      {act.isPending ? <Loader2 size={15} className="animate-spin" /> : <Undo2 size={15} />} Hand Back to Meera
    </button>
  )
}

function ApplicantThread({ id, row, onBack }) {
  const path = `${BASE}/${id}`
  const read = useAfterRead(`a${id}`)
  const q = useQuery({ queryKey: ['hiring', 'conversations', 'thread', 'a', id], queryFn: () => api.get(path).then((r) => r.data), refetchInterval: POLL })
  useEffect(() => { if (q.data) read() }, [q.dataUpdatedAt]) // eslint-disable-line react-hooks/exhaustive-deps
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const { applicant: a, applications, messages } = q.data
  const open = applications.filter((x) => OPEN.includes(x.stage))
  const meeraActive = open.length ? open.every((x) => x.meera_active) : (row ? row.meera_active : true)
  return (
    <div className="flex flex-col h-full min-h-0" data-testid="conv-thread">
      <header className="border-b border-slate-200 p-3 space-y-2">
        <div className="flex flex-wrap items-start gap-2">
          <button type="button" className="lg:hidden p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10" onClick={onBack} aria-label="Back to the list"><ArrowLeft size={18} className="rtl:rotate-180" /></button>
          <div className="flex-1 min-w-0">
            <h2 className="font-semibold text-slate-900 break-words">
              <Link to={`/hiring/applicants/${a.id}`} className="hover:text-brand-700">{a.name}</Link>
            </h2>
            <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
              <span dir="ltr">{a.phone || 'no phone'}</span>{a.phone_verified ? ' (verified)' : ''}{a.email ? ` · ${a.email}` : ''} · {LANG_NAME[a.language] || a.language}
            </p>
          </div>
          {meeraActive ? <Badge tone="blue"><Bot size={11} aria-hidden="true" /> Meera answers</Badge> : <Badge tone="brand"><UserRound size={11} aria-hidden="true" /> HR has it</Badge>}
          <HandButtons meeraActive={meeraActive} path={path} />
        </div>
        {applications.length > 0 && (
          <ul className="flex flex-wrap gap-2" aria-label="Applications" data-testid="conv-applications">
            {applications.map((x) => (
              <li key={x.id}>
                <Link to={`/hiring/applicants/${a.id}?application=${x.id}`} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2 py-1 text-xs hover:border-brand-300 hover:bg-brand-50">
                  <span className="font-mono" dir="ltr">{x.code}</span> <span className="text-slate-700 [overflow-wrap:anywhere]">{x.title}</span> <StatusBadge status={x.stage} />
                  {x.screening === 'needs_hr' && <Badge tone="amber">{HR_REASON[x.hr_reason] || 'Needs HR'}</Badge>}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </header>
      <div data-scroll className="relative flex-1 min-h-0 overflow-y-auto bg-slate-50/60"><Messages list={messages} name={a.name} /></div>
      <Composer path={path} canNote applications={open} />
    </div>
  )
}

function SessionThread({ id, onBack }) {
  const path = `${BASE}/sessions/${id}`
  const read = useAfterRead(`s${id}`)
  const q = useQuery({ queryKey: ['hiring', 'conversations', 'thread', 's', id], queryFn: () => api.get(path).then((r) => r.data), refetchInterval: POLL })
  useEffect(() => { if (q.data) read() }, [q.dataUpdatedAt]) // eslint-disable-line react-hooks/exhaustive-deps
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const s = q.data
  return (
    <div className="flex flex-col h-full min-h-0" data-testid="conv-thread">
      <header className="border-b border-slate-200 p-3 flex flex-wrap items-start gap-2">
        <button type="button" className="lg:hidden p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10" onClick={onBack} aria-label="Back to the list"><ArrowLeft size={18} className="rtl:rotate-180" /></button>
        <div className="flex-1 min-w-0">
          <h2 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{s.name || 'Visitor'} <span className="text-xs font-normal text-slate-500">(has not applied yet)</span></h2>
          <p className="text-xs text-slate-500 flex flex-wrap items-center gap-1"><ChannelIcon channel={s.channel} /> {CHANNEL_NAME[s.channel] || s.channel}{s.phone ? <> · <span dir="ltr">{s.phone}</span></> : ''} · {LANG_NAME[s.language] || s.language}</p>
        </div>
        {s.handover ? <Badge tone="brand"><UserRound size={11} aria-hidden="true" /> HR has it</Badge> : <Badge tone="blue"><Bot size={11} aria-hidden="true" /> Meera answers</Badge>}
        <HandButtons meeraActive={!s.handover} path={path} />
      </header>
      <div data-scroll className="relative flex-1 min-h-0 overflow-y-auto bg-slate-50/60"><Messages list={s.messages} name={s.name} /></div>
      <Composer path={path} canNote />
    </div>
  )
}

/* ─────────────────────────────────────────────── the page */

export default function Conversations() {
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState('')
  const [needs, setNeeds] = useState(params.get('needs_hr') === '1')
  const [visitors, setVisitors] = useState(false)
  const words = useDebounced(q.trim())
  const query = { ...(words ? { q: words } : {}), ...(needs ? { needs_hr: true } : {}), ...(visitors ? { visitors: true } : {}) }
  const list = useQuery({
    queryKey: ['hiring', 'conversations', 'list', query],
    queryFn: () => api.get(BASE, { params: query }).then((r) => r.data),
    refetchInterval: POLL,
  })
  const rows = useMemo(() => list.data || [], [list.data])
  const a = params.get('a')
  const s = params.get('s')
  const selected = a ? `a${a}` : s ? `s${s}` : null
  const row = rows.find((r) => keyOf(r) === selected)
  const pick = (r) => {
    const next = new URLSearchParams(params)
    next.delete('a'); next.delete('s')
    if (r) next.set(r.applicant_id ? 'a' : 's', String(r.applicant_id || r.session_id))
    setParams(next, { replace: true })
  }
  return (
    <div className="flex-1 min-h-0 flex flex-col space-y-3" data-testid="conversations-page">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[12rem]">
          <label className="label" htmlFor="conv-q">Search</label>
          <div className="relative">
            <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input id="conv-q" type="search" className="input ps-9" placeholder="Name, phone or e-mail" maxLength={60} value={q} onChange={(e) => setQ(e.target.value)} data-testid="conv-search" />
          </div>
        </div>
        <label className="flex items-center gap-2 text-sm min-h-11">
          <input type="checkbox" checked={needs} onChange={(e) => setNeeds(e.target.checked)} data-testid="conv-needs-filter" /> Only those that need HR
        </label>
        <label className="flex items-center gap-2 text-sm min-h-11" title="Chats with Meera in the last 24 hours from people who have not applied">
          <input type="checkbox" checked={visitors} onChange={(e) => setVisitors(e.target.checked)} data-testid="conv-visitors-filter" /> Live visitors
        </label>
      </div>
      {/* fills the screen below the filters (Layout's fill mode); no guessed calc() height */}
      <div className="card overflow-hidden grid grid-rows-[minmax(0,1fr)] lg:grid-cols-[22rem_1fr] flex-1 min-h-[20rem]">
        <div className={`relative border-e border-slate-200 overflow-y-auto ${selected ? 'hidden lg:block' : ''}`}>
          {list.isLoading ? <LoadingSpinner /> : list.isError ? <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} compact />
            : rows.length === 0 ? (needs || words || visitors
              ? <EmptyState compact icon={Search} testid="conv-empty" title="Nothing Matches" text="Try other words or clear the filters." />
              : <EmptyState compact icon={MessageCircle} testid="conv-empty" title="No Conversations Yet" text="They start when someone chats with Meera or replies on WhatsApp." />)
              : <ThreadList rows={rows} selected={selected} onPick={pick} />}
        </div>
        <div className={`min-h-0 ${selected ? '' : 'hidden lg:block'}`}>
          {a ? <ApplicantThread key={selected} id={Number(a)} row={row} onBack={() => pick(null)} />
            : s ? <SessionThread key={selected} id={Number(s)} onBack={() => pick(null)} />
              : <EmptyState icon={MessageCircle} title="Pick a Conversation" text="Choose a chat on the left to read it and reply." />}
        </div>
      </div>
    </div>
  )
}
