import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bot, Loader2, MapPin, MessageCircle, Paperclip, RotateCcw, Send, UserRound, X } from 'lucide-react'
import api from '../services/api'
import { errorText } from '../services/errors'
import { useI18n } from '../i18n'
import { PUBLIC, readSession, statusOf, writeSession } from './linkCommon'
import { CAREERS_API, RESUME_EXT, RESUME_MAX_MB, useKeepQuery } from './careersCommon'

/* Roadmap 29 D: Meera on the careers pages. A floating button opens the chat panel.
 *   POST {entity}/chat {token, message, lang, option}   -> {token, replies[{text, options, jobs}], state}
 *   GET  chat/history?token&after&lang                  -> {messages[{id, text, options, jobs}], last_id, state}: reopen, HR's replies
 *   POST chat/upload (token + file + lang)              when state.can_upload
 * The token is kept in sessionStorage per company. openMeera() opens it from a page button. */

export const openMeera = () => window.dispatchEvent(new CustomEvent('meera:open'))

const POLL_MS = 20_000

export default function MeeraChat({ entityId, name = 'Meera' }) {
  const { t, lang } = useI18n()
  const keep = useKeepQuery()
  const tokenKey = `meera-token:${entityId}`
  const openKey = `meera-open:${entityId}`
  const [open, setOpen] = useState(() => readSession(openKey) === '1')
  const [msgs, setMsgs] = useState([])
  const [state, setState] = useState(null)
  const [busy, setBusy] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [err, setErr] = useState('')
  const [info, setInfo] = useState('')
  const [text, setText] = useState('')
  const [loaded, setLoaded] = useState(false)
  const token = useRef(readSession(tokenKey))
  const seq = useRef(0)
  const lastId = useRef(0)
  const inputRef = useRef(null)
  const buttonRef = useRef(null)
  const endRef = useRef(null)
  const fileRef = useRef(null)
  const key = () => `m${++seq.current}`

  const setToken = (v) => { token.current = v || ''; writeSession(tokenKey, v || '') }
  const show = (v) => { setOpen(v); writeSession(openKey, v ? '1' : '') }

  const problem = (e) => {
    const s = statusOf(e)
    if (s === 429) return t('careers.chatTooMany')
    if (!s || s >= 500) return t('careers.chatDown')
    return errorText(e, t('careers.chatDown'))
  }

  const addReplies = (data) => {
    if (data?.token) setToken(data.token)
    if (data?.state) setState(data.state)
    const replies = (data?.replies || []).map((r) => ({ key: key(), author: r.author || 'meera', text: r.text, options: r.options || [], jobs: r.jobs || [] }))
    if (replies.length) setMsgs((m) => [...m, ...replies])
  }

  const talk = useCallback(async ({ message = '', option = null, label = '' } = {}) => {
    const said = label || message
    if (said) setMsgs((m) => [...m, { key: key(), author: 'candidate', text: said, options: [], jobs: [], local: true }])
    setBusy(true)
    setErr('')
    try {
      const { data } = await api.post(`${CAREERS_API}/${encodeURIComponent(entityId)}/chat`,
        { token: token.current || null, message, lang, option }, PUBLIC)
      addReplies(data)
    } catch (e) {
      setErr(problem(e))
    } finally {
      setBusy(false)
    }
  }, [entityId, lang]) // eslint-disable-line react-hooks/exhaustive-deps

  // Old threads kept a resume as "[resume: name]"
  const fromHistory = (rows) => (rows || []).map((m) => {
    const file = m.author === 'candidate' && /^\[resume:\s*(.*)\]$/.exec(m.text || '')
    return { key: `h${m.id}`, author: m.author, text: file ? `${t('careers.chatResumeSent')}: ${file[1]}` : m.text,
      options: m.options || [], jobs: m.jobs || [] }
  })

  const history = async (after) => {
    const { data } = await api.get(`${CAREERS_API}/chat/history`,
      { ...PUBLIC, params: { token: token.current, lang, ...(after ? { after } : {}) } })
    if (data?.state) setState(data.state)
    if (data?.last_id) lastId.current = data.last_id
    return fromHistory(data?.messages)
  }

  // New rows after the last seen id; a message this page already shows (sent here) is not added twice
  const append = (rows) => setMsgs((cur) => {
    const next = [...cur]
    for (const r of rows) {
      if (next.some((m) => m.key === r.key)) continue
      const i = r.author === 'candidate' ? next.findIndex((m) => m.local && m.text === r.text) : -1
      if (i >= 0) next[i] = r
      else next.push(r)
    }
    return next
  })

  // First open: the old chat (this tab) or a new one with Meera's greeting
  useEffect(() => {
    if (!open || loaded) return
    setLoaded(true)
    ;(async () => {
      if (token.current) {
        setBusy(true)
        try {
          const rows = await history()
          setBusy(false)
          if (rows.length) { setMsgs(rows); return }
        } catch (e) {
          setBusy(false)
          if (statusOf(e) === 404) { setToken(''); setInfo(t('careers.chatEnded')) } else { setErr(problem(e)); return }
        }
      }
      talk({ option: 'm:menu' })
    })()
  }, [open, loaded]) // eslint-disable-line react-hooks/exhaustive-deps

  // With HR: sync the thread once, then poll for what came after
  useEffect(() => {
    if (!open || !state?.handover || !token.current) return undefined
    let alive = true
    history().then((rows) => { if (alive && rows.length) setMsgs(rows) }).catch(() => {})
    const h = setInterval(() => {
      history(lastId.current).then((rows) => { if (alive && rows.length) append(rows) }).catch(() => {})
    }, POLL_MS)
    return () => { alive = false; clearInterval(h) }
  }, [open, state?.handover]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onOpen = () => show(true)
    window.addEventListener('meera:open', onOpen)
    return () => window.removeEventListener('meera:open', onOpen)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (open) setTimeout(() => inputRef.current?.focus(), 0)
  }, [open])

  useEffect(() => {
    const log = endRef.current?.parentElement      // only the chat log scrolls, not the page
    if (log) log.scrollTop = log.scrollHeight
  }, [msgs.length, busy, open])

  const close = () => { show(false); setTimeout(() => buttonRef.current?.focus(), 0) }

  const submit = (e) => {
    e.preventDefault()
    const m = text.trim()
    if (!m || busy) return
    setText('')
    talk({ message: m })
  }

  const restart = () => {
    setToken('')
    lastId.current = 0
    setMsgs([])
    setState(null)
    setErr('')
    setInfo('')
    talk({ option: 'm:menu' })
  }

  const upload = async (file) => {
    if (!file) return
    const ext = (file.name.match(/\.[^.]+$/)?.[0] || '').toLowerCase()
    if (!RESUME_EXT.includes(ext)) { setErr(t('careers.resumeType')); return }
    if (file.size > RESUME_MAX_MB * 1024 * 1024) { setErr(t('careers.resumeBig', { mb: RESUME_MAX_MB })); return }
    const fd = new FormData()
    fd.append('token', token.current)
    fd.append('file', file)
    fd.append('lang', lang)
    setMsgs((m) => [...m, { key: key(), author: 'candidate', text: `${t('careers.chatResumeSent')}: ${file.name}`, options: [], jobs: [], local: true }])
    setUploading(true)
    setErr('')
    try {
      const { data } = await api.post(`${CAREERS_API}/chat/upload`, fd, PUBLIC)
      addReplies(data)
    } catch (e) {
      setErr(problem(e))
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const lastMeera = (() => {
    for (let i = msgs.length - 1; i >= 0; i--) if (msgs[i].author !== 'candidate') return i
    return -1
  })()
  const who = (a) => (a === 'candidate' ? t('careers.chatYou') : a === 'hr' ? t('careers.chatHr') : name)

  if (!open) {
    return (
      <button ref={buttonRef} type="button" onClick={() => show(true)} data-testid="meera-open" aria-expanded="false" aria-controls="meera-panel"
        className="fixed bottom-4 end-4 z-40 inline-flex items-center gap-2 rounded-full bg-brand-600 px-5 min-h-14 text-base font-semibold text-white shadow-lg hover:bg-brand-700 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-300">
        <MessageCircle size={22} aria-hidden="true" />
        {t('careers.chatWith', { name })}
      </button>
    )
  }

  return (
    <section id="meera-panel" role="dialog" aria-modal="false" aria-labelledby="meera-title" data-testid="meera-panel"
      onKeyDown={(e) => { if (e.key === 'Escape') close() }}
      className="fixed inset-0 z-50 flex flex-col bg-white sm:inset-auto sm:bottom-4 sm:end-4 sm:h-[36rem] sm:max-h-[calc(100vh-2rem)] sm:w-[24rem] sm:rounded-2xl sm:border sm:border-slate-200 sm:shadow-2xl">
      <header className="flex items-center gap-3 border-b border-slate-200 px-4 py-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-100 text-brand-700"><Bot size={22} aria-hidden="true" /></span>
        <div className="min-w-0 flex-1">
          <h2 id="meera-title" className="text-lg font-semibold leading-tight">{name}</h2>
          <p className="text-sm text-slate-500" data-testid="meera-ai-label">{t('careers.meeraAi')}</p>
        </div>
        <button type="button" onClick={restart} disabled={busy} className="rounded-lg p-2 min-h-11 min-w-11 text-slate-500 hover:bg-slate-100"
          aria-label={t('careers.chatNew')} title={t('careers.chatNew')} data-testid="meera-restart">
          <RotateCcw size={20} aria-hidden="true" />
        </button>
        <button type="button" onClick={close} className="rounded-lg p-2 min-h-11 min-w-11 text-slate-500 hover:bg-slate-100"
          aria-label={t('careers.chatClose')} data-testid="meera-close">
          <X size={22} aria-hidden="true" />
        </button>
      </header>

      <div className="flex items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-4 py-2">
        <p className="text-xs text-slate-500 min-w-0">{t('careers.chatAiNote', { name })}</p>
        <button type="button" disabled={busy} onClick={() => talk({ option: 'm:hr', label: t('careers.talkPerson') })}
          className="shrink-0 inline-flex items-center gap-1 rounded-full border border-slate-300 bg-white px-3 min-h-11 text-sm font-medium text-slate-700 hover:bg-slate-100"
          data-testid="meera-person">
          <UserRound size={16} aria-hidden="true" /> {t('careers.talkPerson')}
        </button>
      </div>

      <div className="relative flex-1 overflow-y-auto px-4 py-3 space-y-3" role="log" aria-live="polite" aria-relevant="additions" aria-label={t('careers.chatLog')}>
        {info && <p className="text-sm text-slate-500 text-center">{info}</p>}
        {msgs.map((m, i) => {
          const mine = m.author === 'candidate'
          return (
            <div key={m.key} className={`flex flex-col ${mine ? 'items-end' : 'items-start'}`}>
              <span className="sr-only">{who(m.author)}: </span>
              <div data-testid={mine ? 'meera-mine' : 'meera-reply'} dir="auto"
                className={`max-w-[85%] whitespace-pre-line break-words rounded-2xl px-4 py-2 text-base ${mine ? 'bg-brand-600 text-white' : m.author === 'hr' ? 'bg-emerald-50 border border-emerald-200 text-slate-900' : 'bg-slate-100 text-slate-900'}`}>
                {m.author === 'hr' && <span className="block text-xs font-semibold text-emerald-800" aria-hidden="true">{t('careers.chatHr')}</span>}
                {m.text}
              </div>
              {m.jobs?.length > 0 && (
                <ul className="mt-2 w-full space-y-2">
                  {m.jobs.map((j) => (
                    <li key={j.code}>
                      <Link to={keep(`/careers/${entityId}/jobs/${encodeURIComponent(j.code)}`)} data-testid="meera-job"
                        className="block rounded-xl border border-slate-200 bg-white px-3 py-2 hover:border-brand-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-400">
                        <span className="block font-semibold" dir="auto">{j.title}</span>
                        <span className="flex flex-wrap gap-x-3 text-sm text-slate-600">
                          {j.location?.name && <span className="inline-flex items-center gap-1"><MapPin size={14} aria-hidden="true" />{j.location.name}</span>}
                          {j.pay_text && <span dir="auto">{j.pay_text}</span>}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
              {i === lastMeera && !mine && m.options?.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label={t('careers.choose')}>
                  {m.options.map((o) => (
                    <button key={o.id} type="button" disabled={busy} data-testid="meera-option"
                      onClick={() => talk({ option: o.id, label: o.label })}
                      className="rounded-full border border-brand-300 bg-white px-4 min-h-11 text-base text-brand-800 hover:bg-brand-50 disabled:opacity-50" dir="auto">
                      {o.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )
        })}
        {(busy || uploading) && (
          <p className="flex items-center gap-2 text-sm text-slate-500" role="status" data-testid="meera-typing">
            <span className="inline-flex gap-1" aria-hidden="true">
              <span className="h-2 w-2 animate-bounce rounded-full bg-slate-400" />
              <span className="h-2 w-2 animate-bounce rounded-full bg-slate-400 [animation-delay:150ms]" />
              <span className="h-2 w-2 animate-bounce rounded-full bg-slate-400 [animation-delay:300ms]" />
            </span>
            {uploading ? t('careers.chatUploading') : t('careers.chatTyping', { name })}
          </p>
        )}
        <div ref={endRef} />
      </div>

      {state?.handover && <p className="border-t border-emerald-100 bg-emerald-50 px-4 py-2 text-sm text-emerald-900" data-testid="meera-handover">{t('careers.chatHandover')}</p>}
      {err && <p className="border-t border-red-100 bg-red-50 px-4 py-2 text-sm text-red-800" role="alert" data-testid="meera-error">{err}</p>}

      <div className="border-t border-slate-200 p-3 space-y-2">
        {state?.can_upload && (
          <>
            <input ref={fileRef} id="meera-file" type="file" className="sr-only" accept={RESUME_EXT.join(',')}
              onChange={(e) => upload(e.target.files?.[0])} disabled={uploading} />
            <label htmlFor="meera-file" data-testid="meera-upload"
              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed border-brand-300 bg-brand-50 min-h-12 text-base font-medium text-brand-800 hover:bg-brand-100 focus-within:ring-2 focus-within:ring-brand-400">
              {uploading ? <Loader2 size={18} className="animate-spin" aria-hidden="true" /> : <Paperclip size={18} aria-hidden="true" />}
              {uploading ? t('careers.chatUploading') : t('careers.chatUpload')}
            </label>
          </>
        )}
        <form onSubmit={submit} noValidate className="flex items-center gap-2">
          <label htmlFor="meera-input" className="sr-only">{t('careers.chatPlaceholder')}</label>
          <input id="meera-input" ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} maxLength={1000}
            placeholder={t('careers.chatPlaceholder')} autoComplete="off" dir="auto" data-testid="meera-input"
            className="input min-h-12 min-w-0 flex-1 text-base" />
          <button type="submit" disabled={busy || !text.trim()} data-testid="meera-send"
            className="btn-primary min-h-12 min-w-12 justify-center" aria-label={t('careers.chatSend')}>
            <Send size={20} className="rtl:-scale-x-100" aria-hidden="true" />
          </button>
        </form>
      </div>
    </section>
  )
}
