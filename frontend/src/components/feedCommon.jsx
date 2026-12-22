import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Megaphone, Cake, PartyPopper, UserPlus, Trophy, BarChart3, ThumbsUp, Pin, PinOff, EyeOff, Eye, Flag, Trash2, Send,
  Loader2, MessageCircle, Users, Smartphone, ExternalLink, Tag, X, Check, RotateCcw, ImageOff,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { fmtWhen } from './journeyCommon'
import { splitErrors } from './expenseCommon'
import { Avatar } from './profileCommon'
import { usePageOff } from '../services/plan'
import { useI18n, fillParts } from '../i18n'

/* Phase 16 B: what the feed screens share (pages/Feed.jsx, components/FeedCard.jsx, pages/Awards.jsx).
 * A post's photo needs the sign-in header, so it is fetched through the api client as a blob and shown from an
 * object URL (freed when the card goes away), like FileButton does for documents. */

export const REACTIONS = [
  { kind: 'like', emoji: '👍', label: 'Like' }, { kind: 'clap', emoji: '👏', label: 'Well done' },
  { kind: 'heart', emoji: '❤️', label: 'Love' }, { kind: 'party', emoji: '🎉', label: 'Celebrate' },
]

export const KIND_META = {
  announcement: { label: 'Announcement', Icon: Megaphone, tone: 'bg-brand-50 text-brand-700' },
  birthday: { label: 'Birthday', Icon: Cake, tone: 'bg-pink-50 text-pink-700' },
  anniversary: { label: 'Work Anniversary', Icon: PartyPopper, tone: 'bg-amber-50 text-amber-800' },
  welcome: { label: 'Welcome', Icon: UserPlus, tone: 'bg-emerald-50 text-emerald-800' },
  award: { label: 'Award', Icon: Trophy, tone: 'bg-yellow-50 text-yellow-800' },
  survey_result: { label: 'Survey Result', Icon: BarChart3, tone: 'bg-brand-50 text-brand-700' },
  praise: { label: 'Praise', Icon: ThumbsUp, tone: 'bg-teal-50 text-teal-800' },
}

export const FEED_KEYS = [['feed'], ['feed-post'], ['feed-card'], ['inbox'], ['inbox-count']]
export function useFeedRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of FEED_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

const pill = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'

export function KindBadge({ kind, testid }) {
  const { t } = useI18n()
  const m = KIND_META[kind] || { label: String(kind || ''), Icon: Megaphone, tone: 'bg-slate-100 text-slate-700' }
  const { Icon } = m
  return <span className={`${pill} ${m.tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {KIND_META[kind] ? t(`feed.kind.${kind}`) : m.label}</span>
}

// "320 of 410 have read it"
export const readText = (r) => (r ? `${r.read} of ${r.total} ${r.read === 1 ? 'has' : 'have'} read it` : '')

// A photo for the feed: JPG / PNG / WebP up to 8 MB (the server checks the content too)
export const MAX_IMAGE = 8 * 1024 * 1024
export function imageProblem(file) {
  if (!file) return ''
  if (!file.size) return 'The photo is empty.'
  if (file.size > MAX_IMAGE) return `The photo is over 8 MB (${(file.size / 1048576).toFixed(1)} MB). Take it again, or choose a smaller one.`
  const type = String(file.type || '').toLowerCase()
  if (type ? !['image/jpeg', 'image/png', 'image/webp'].includes(type) : !/\.(jpe?g|png|webp)$/i.test(file.name || '')) return 'A photo (JPG, PNG or WebP), please.'
  return ''
}

// Photos the server said are missing: shown as the placeholder without asking again (no repeated 404s)
const MISSING = new Set()

export function FeedImage({ url, alt = '', testid }) {
  const { t } = useI18n()
  const [src, setSrc] = useState(null)
  const [failed, setFailed] = useState(() => !url || MISSING.has(url))
  useEffect(() => {
    let alive = true
    let made = null
    setSrc(null)
    if (!url || MISSING.has(url)) { setFailed(true); return undefined }
    setFailed(false)
    api.get(url, { responseType: 'blob' })
      .then((r) => {
        made = URL.createObjectURL(r.data)
        if (alive) setSrc(made)
        else URL.revokeObjectURL(made)
      })
      .catch((e) => { if (e?.response?.status === 404) MISSING.add(url); if (alive) setFailed(true) })
    return () => { alive = false; if (made) URL.revokeObjectURL(made) }
  }, [url])
  if (failed) {
    return (
      <div className="w-full h-24 rounded-lg bg-slate-50 flex items-center justify-center text-slate-400" role="img"
        aria-label={alt || t('feed.no_photo')} title={t('feed.no_photo')} data-testid={testid ? `${testid}-missing` : undefined}>
        <ImageOff size={28} aria-hidden="true" />
      </div>
    )
  }
  if (!src) return <div className="w-full aspect-video rounded-lg bg-slate-100 animate-pulse" aria-hidden="true" />
  return <img src={src} alt={alt} className="w-full max-h-96 object-contain rounded-lg bg-slate-50" loading="lazy" data-testid={testid} />
}

/* ─────────────────────────────────────────────────────────────── reactions */

export function ReactionBar({ item }) {
  const { t } = useI18n()
  const refresh = useFeedRefresh()
  const [busy, setBusy] = useState(null)
  const toggle = async (kind, on) => {
    setBusy(kind)
    try {
      if (on) await api.delete(`/api/feed/posts/${item.id}/reactions/${kind}`)
      else await api.post(`/api/feed/posts/${item.id}/reactions`, { kind })
      refresh()
    } catch (e) {
      toast.error(splitErrors(e, [], t('feed.react_fail')).toast)
    } finally {
      setBusy(null)
    }
  }
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label={t('feed.reactions')} data-testid={`feed-reactions-${item.id}`}>
      {REACTIONS.map((r) => {
        const on = (item.my_reactions || []).includes(r.kind)
        const n = item.reactions?.[r.kind] || 0
        return (
          <button key={r.kind} type="button" aria-pressed={on} disabled={busy !== null || !item.can_react}
            aria-label={`${t(`feed.r.${r.kind}`)}${n ? `, ${n}` : ''}${on ? ` ${t('feed.r.yours')}` : ''}`}
            onClick={() => toggle(r.kind, on)} data-testid={`feed-react-${item.id}-${r.kind}`}
            className={`inline-flex items-center gap-1 rounded-full border px-3 min-h-11 sm:min-h-9 text-sm ${on ? 'border-brand-500 bg-brand-50 text-brand-800 font-semibold' : 'border-slate-200 text-slate-700 hover:bg-slate-50'} disabled:opacity-60`}>
            {busy === r.kind ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <span aria-hidden="true">{r.emoji}</span>}
            <span className="tabular-nums" data-testid={`feed-react-count-${item.id}-${r.kind}`}>{n}</span>
          </button>
        )
      })}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── comments */

function ReportForm({ comment, onDone }) {
  const { t } = useI18n()
  const refresh = useFeedRefresh()
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const ref = useRef(null)
  useEffect(() => { ref.current?.focus() }, [])
  const send = useMutation({
    mutationFn: () => api.post(`/api/feed/comments/${comment.id}/report`, { reason: reason.trim() || null }).then((r) => r.data),
    onSuccess: () => { toast.success(t('feed.reported')); refresh(); onDone() },
    onError: (e) => {
      const x = splitErrors(e, ['reason'], t('feed.report_fail'))
      setErr(x.fields.reason || x.text)
      toast.error(x.toast)
      setTimeout(() => ref.current?.focus(), 0)
    },
  })
  const id = `feed-report-reason-${comment.id}`
  return (
    <form className="mt-2 rounded-lg border border-amber-200 bg-amber-50/60 p-2 space-y-2" noValidate
      onSubmit={(e) => { e.preventDefault(); setErr(''); send.mutate() }} aria-label={t('feed.report_aria')}>
      <label htmlFor={id} className="label">{t('feed.why')} <span className="text-slate-400 font-normal">{t('feed.why_note')}</span></label>
      <input id={id} ref={ref} className="input min-h-11" maxLength={300} dir="auto" value={reason}
        onChange={(e) => { setReason(e.target.value); setErr('') }} aria-invalid={err ? true : undefined} aria-describedby={err ? `${id}-error` : undefined} />
      {err && <p id={`${id}-error`} className="field-error" role="alert">{err}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending} data-testid={`feed-report-send-${comment.id}`}>
          {send.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Flag size={14} aria-hidden="true" />} {t('feed.report_hr')}
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onDone}><X size={14} aria-hidden="true" /> {t('common.cancel')}</button>
      </div>
    </form>
  )
}

function Comment({ c, hr }) {
  const { t } = useI18n()
  const refresh = useFeedRefresh()
  const [reporting, setReporting] = useState(false)
  const act = useMutation({
    mutationFn: ({ method, path }) => api.request({ method, url: path }),
    onSuccess: (_, v) => { toast.success(v.done); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], t('feed.do_fail')).toast),
  })
  const base = `/api/feed/comments/${c.id}`
  return (
    <li className={`rounded-lg px-3 py-2 ${c.hidden ? 'bg-slate-100 border border-dashed border-slate-300' : 'bg-slate-50'}`} data-testid={`feed-comment-${c.id}`}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-sm font-semibold text-slate-900 min-w-0 [overflow-wrap:anywhere]">{c.author?.name}</span>
        <time className="text-[11px] text-slate-500" dateTime={c.created_at}>{fmtWhen(c.created_at)}</time>
        {hr && c.hidden && <span className={`${pill} bg-slate-200 text-slate-700`}><EyeOff size={11} aria-hidden="true" /> Hidden</span>}
        {hr && c.reported && <span className={`${pill} bg-amber-100 text-amber-900`} data-testid={`feed-comment-reported-${c.id}`}><Flag size={11} aria-hidden="true" /> <span className="whitespace-normal [overflow-wrap:anywhere]">Reported{c.report_reason ? `: ${c.report_reason}` : ''}</span></span>}
      </div>
      <p className="text-sm text-slate-800 whitespace-pre-line break-words" dir="auto">{c.text}</p>
      <div className="flex flex-wrap gap-1 mt-1">
        {c.can_delete && (
          <button type="button" className="inline-flex items-center gap-1 text-xs text-red-700 min-h-11 sm:min-h-0 px-1" disabled={act.isPending}
            onClick={() => act.mutate({ method: 'delete', path: base, done: t('feed.deleted') })} data-testid={`feed-comment-delete-${c.id}`}>
            <Trash2 size={12} aria-hidden="true" /> {t('feed.delete')}
          </button>
        )}
        {c.can_report && !reporting && (
          <button type="button" className="inline-flex items-center gap-1 text-xs text-slate-600 min-h-11 sm:min-h-0 px-1"
            onClick={() => setReporting(true)} data-testid={`feed-comment-report-${c.id}`}>
            <Flag size={12} aria-hidden="true" /> {t('feed.report')}
          </button>
        )}
        {hr && (c.hidden ? (
          <button type="button" className="inline-flex items-center gap-1 text-xs text-slate-700 min-h-11 sm:min-h-0 px-1" disabled={act.isPending}
            onClick={() => act.mutate({ method: 'post', path: `${base}/unhide`, done: 'Comment shown again' })} data-testid={`feed-comment-unhide-${c.id}`}>
            <Eye size={12} aria-hidden="true" /> Show Again
          </button>
        ) : (
          <>
            <button type="button" className="inline-flex items-center gap-1 text-xs text-red-700 min-h-11 sm:min-h-0 px-1" disabled={act.isPending}
              onClick={() => act.mutate({ method: 'post', path: `${base}/hide`, done: 'Comment hidden' })} data-testid={`feed-comment-hide-${c.id}`}>
              <EyeOff size={12} aria-hidden="true" /> Hide
            </button>
            {c.reported && (
              <button type="button" className="inline-flex items-center gap-1 text-xs text-slate-700 min-h-11 sm:min-h-0 px-1" disabled={act.isPending}
                onClick={() => act.mutate({ method: 'post', path: `${base}/keep`, done: 'Kept: the report is closed' })} data-testid={`feed-comment-keep-${c.id}`}>
                <Check size={12} aria-hidden="true" /> Keep
              </button>
            )}
          </>
        ))}
      </div>
      {reporting && <ReportForm comment={c} onDone={() => setReporting(false)} />}
    </li>
  )
}

function CommentBox({ item }) {
  const { t } = useI18n()
  const refresh = useFeedRefresh()
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const ref = useRef(null)
  const id = `feed-comment-text-${item.id}`
  const send = useMutation({
    mutationFn: () => api.post(`/api/feed/posts/${item.id}/comments`, { text: text.trim() }).then((r) => r.data),
    onSuccess: () => { setText(''); refresh() },
    onError: (e) => {
      const x = splitErrors(e, ['text'], t('feed.comment_fail'))
      setErr(x.fields.text || x.text)
      toast.error(x.toast)
      setTimeout(() => ref.current?.focus(), 0)
    },
  })
  return (
    <form className="flex items-start gap-2" noValidate data-testid={`feed-comment-form-${item.id}`}
      onSubmit={(e) => {
        e.preventDefault()
        if (!text.trim()) { setErr(t('feed.comment_need')); ref.current?.focus(); return }
        setErr('')
        send.mutate()
      }}>
      <div className="flex-1 min-w-0">
        <label htmlFor={id} className="sr-only">{t('feed.comment_label')}</label>
        <input id={id} ref={ref} className="input min-h-11" maxLength={1000} dir="auto" placeholder={t('feed.comment_ph')} value={text}
          onChange={(e) => { setText(e.target.value); setErr('') }} data-testid={`feed-comment-input-${item.id}`}
          aria-invalid={err ? true : undefined} aria-describedby={err ? `${id}-error` : undefined} />
        {err && <p id={`${id}-error`} className="field-error" role="alert">{err}</p>}
      </div>
      <button type="submit" className="btn-primary min-h-11 min-w-11 justify-center" disabled={send.isPending}
        aria-label={t('feed.comment_send')} data-testid={`feed-comment-send-${item.id}`}>
        {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />}
        <span className="hidden sm:inline">{t('feed.post')}</span>
      </button>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── one post */

function Moderation({ item }) {
  const refresh = useFeedRefresh()
  const act = useMutation({
    mutationFn: (path) => api.post(`/api/feed/posts/${item.id}/${path}`).then((r) => r.data),
    onSuccess: (_, path) => { toast.success({ pin: 'Pinned to the top', unpin: 'Unpinned', hide: 'Hidden from the feed', unhide: 'Shown again' }[path]); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change it').toast),
  })
  const btn = 'btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs'
  return (
    <div className="flex flex-wrap gap-2" data-testid={`feed-moderate-${item.id}`}>
      <button type="button" className={btn} disabled={act.isPending} onClick={() => act.mutate(item.pinned ? 'unpin' : 'pin')} data-testid={`feed-pin-${item.id}`}>
        {item.pinned ? <><PinOff size={14} aria-hidden="true" /> Unpin</> : <><Pin size={14} aria-hidden="true" /> Pin to the Top</>}
      </button>
      <button type="button" className={`${btn} ${item.hidden ? '' : 'text-red-700'}`} disabled={act.isPending}
        onClick={() => act.mutate(item.hidden ? 'unhide' : 'hide')} data-testid={`feed-hide-${item.id}`}>
        {item.hidden ? <><RotateCcw size={14} aria-hidden="true" /> Show Again</> : <><EyeOff size={14} aria-hidden="true" /> Hide Post</>}
      </button>
    </div>
  )
}

function Who({ item }) {
  const { t } = useI18n()
  const s = item.subject
  if (item.kind === 'praise') {
    return (
      <p className="text-sm text-slate-900 break-words">
        {fillParts(t('feed.praised'), {
          from: <bdi className="font-semibold">{item.author?.name}</bdi>,
          to: <bdi className="font-semibold">{s?.name}</bdi>,
        })}
      </p>
    )
  }
  if (s && item.kind !== 'announcement' && item.kind !== 'survey_result') {
    return (
      <div className="flex items-center gap-2 min-w-0">
        <Avatar name={s.name} id={s.employee_id ?? s.id} photo={s.photo} size="sm" />
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900 truncate">{s.name}</p>
          <p className="text-xs text-slate-500 truncate">{[s.designation, s.department, s.site].filter(Boolean).join(' · ')}</p>
        </div>
      </div>
    )
  }
  return <p className="text-xs text-slate-500">{item.author ? fillParts(t('feed.from'), { name: <bdi>{item.author.name}</bdi> }) : t('feed.from_company')}</p>
}

/* A post (or a praise item, read-only) with its reactions and comments.
 * all: every comment (the post opened on its own); otherwise the last 3 and a "See all" link. */
export function PostCard({ item, hr = false, all = false }) {
  const { t } = useI18n()
  const shown = item.comments || []
  const off = usePageOff()   // 50 E: Feedback switched off for the company
  return (
    <li className={`card p-4 space-y-3 ${item.pinned ? 'border-brand-200' : ''} ${item.hidden ? 'border-dashed bg-slate-50' : ''}`} data-testid={`feed-item-${item.key}`}>
      <div className="flex flex-wrap items-center gap-1.5">
        <KindBadge kind={item.kind} />
        {item.pinned && <span className={`${pill} bg-brand-600 text-white`} data-testid={`feed-pinned-${item.key}`}><Pin size={11} aria-hidden="true" /> {t('feed.pinned')}</span>}
        {item.hidden && <span className={`${pill} bg-slate-200 text-slate-700`} data-testid={`feed-hidden-${item.key}`}><EyeOff size={11} aria-hidden="true" /> Hidden by HR</span>}
        {item.value_tag && <span className={`${pill} bg-brand-50 text-brand-700`}><Tag size={11} aria-hidden="true" /> {item.value_tag}</span>}
        <time className="text-[11px] text-slate-500 ms-auto" dateTime={item.created_at}>{fmtWhen(item.created_at)}</time>
      </div>
      <Who item={item} />
      {item.title && <h3 className="font-semibold text-slate-900 break-words" dir="auto">{item.title}</h3>}
      <p className="text-sm text-slate-800 whitespace-pre-line break-words" dir="auto" data-testid={`feed-text-${item.key}`}>{item.text}</p>
      {item.image && <FeedImage url={item.image.url} alt={item.title || t('feed.photo_alt')} testid={`feed-image-${item.key}`} />}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
        <span className="inline-flex items-center gap-1 min-w-0 [overflow-wrap:anywhere]"><Users size={12} className="shrink-0" aria-hidden="true" /> {t('feed.for', { who: item.audience_label })}</span>
        {hr && item.reads && <span className="inline-flex items-center gap-1 font-medium text-slate-700" data-testid={`feed-reads-${item.id}`}><Eye size={12} aria-hidden="true" /> {readText(item.reads)}</span>}
        {hr && item.whatsapp && <span className="inline-flex items-center gap-1"><Smartphone size={12} aria-hidden="true" /> Also sent on WhatsApp</span>}
      </div>
      {item.read_only ? (off(item.link || '/feedback') ? null : (
        <Link to={item.link || '/feedback'} className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0">
          <ExternalLink size={14} aria-hidden="true" /> {t('feed.open_feedback')}
        </Link>
      )) : (
        <>
          <ReactionBar item={item} />
          {(shown.length > 0 || item.comment_count > 0) && (
            <div className="space-y-2">
              {!all && item.comment_count > shown.length && (
                <Link to={`/feed?post=${item.id}`} className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0">
                  <MessageCircle size={14} aria-hidden="true" /> {t('feed.see_all', { n: item.comment_count })}
                </Link>
              )}
              <ul className="space-y-2" aria-label={t('feed.comments')}>{shown.map((c) => <Comment key={c.id} c={c} hr={hr} />)}</ul>
            </div>
          )}
          {item.can_comment && <CommentBox item={item} />}
          {hr && item.can_moderate && <Moderation item={item} />}
        </>
      )}
    </li>
  )
}
