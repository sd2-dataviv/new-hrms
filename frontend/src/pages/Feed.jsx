import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useInfiniteQuery, useMutation, useQuery } from '@tanstack/react-query'
import { Newspaper, Megaphone, Loader2, ImagePlus, Pin, Smartphone, Send, X, ChevronDown, ArrowLeft, Trophy, Globe, Users } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { PostCard, useFeedRefresh, imageProblem } from '../components/feedCommon'
import EmptyState from '../components/EmptyState'
import { confirmDiscard } from '../services/validate'

/* Phase 16 B: the company feed. Posts for my site and department (HR: all of theirs), pinned on top, then the
 * newest; 15 C's public praise appears in the same stream (read-only here). HR writes announcements: who sees
 * it, an optional photo, pinned or not, and "also on WhatsApp" (only to people who said yes to WhatsApp).
 * /feed?post=12 opens one post with all its comments; /feed?compose=1 opens HR's composer. */

const FILTERS = [['', 'All'], ['announcement', 'Announcements'], ['birthday', 'Birthdays'], ['anniversary', 'Anniversaries'],
  ['welcome', 'New Joiners'], ['award', 'Awards'], ['praise', 'Praise']]
const AUDIENCE_LISTS = [['location_ids', 'Sites', 'locations'], ['department_ids', 'Departments', 'departments'], ['entity_ids', 'Companies', 'entities']]
const ORDER = ['title', 'text', 'audience.location_ids', 'audience.department_ids', 'audience.entity_ids', 'audience', 'image']
const idOf = (k) => `feed-${k.replace(/\./g, '-')}`

function Composer({ onClose }) {
  const refresh = useFeedRefresh()
  const meta = useQuery({ queryKey: ['feed-meta'], queryFn: () => api.get('/api/feed/meta').then((r) => r.data), staleTime: 300_000 })
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [who, setWho] = useState('everyone')
  const [aud, setAud] = useState({ location_ids: [], department_ids: [], entity_ids: [] })
  const [pinned, setPinned] = useState(false)
  const [whatsapp, setWhatsapp] = useState(false)
  const [file, setFile] = useState(null)
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const fileRef = useRef(null)
  const focus = (errs) => {
    const key = ORDER.find((k) => errs[k]) || Object.keys(errs)[0]
    if (key) setTimeout(() => document.getElementById(idOf(key))?.focus(), 0)
  }
  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      if (title.trim()) fd.append('title', title.trim())
      fd.append('text', text.trim())
      if (who === 'choose') fd.append('audience', JSON.stringify(aud))
      fd.append('pinned', pinned ? 'true' : 'false')
      fd.append('whatsapp', whatsapp ? 'true' : 'false')
      if (file) fd.append('image', file)
      return api.post('/api/feed/announcements', fd).then((r) => r.data)
    },
    onSuccess: (p) => {
      toast.success(`Posted: ${p.reached} ${p.reached === 1 ? 'person' : 'people'} told in the app${p.whatsapp ? `, ${p.whatsapp_sent} on WhatsApp` : ''}`)
      refresh()
      onClose()
    },
    onError: (e) => {
      const x = splitErrors(e, (k) => ORDER.includes(k), 'Could not post it')
      const st = e?.response?.status
      const fields = st === 413 || st === 415 ? { ...x.fields, image: x.toast } : x.fields
      setErrors(fields)
      setFormErr(st === 413 || st === 415 ? '' : x.text)
      toast.error(x.toast)
      focus(fields)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!text.trim()) errs.text = 'Write the announcement'
    else if (text.trim().length < 3) errs.text = 'At least 3 characters'
    const bad = imageProblem(file)
    if (bad) errs.image = bad
    if (who === 'choose' && !Object.values(aud).some((l) => l.length)) errs['audience.location_ids'] = 'Tick at least one site, department or company, or choose Everyone'
    if (Object.keys(errs).length) { setErrors(errs); focus(errs); return }
    setErrors({})
    setFormErr('')
    send.mutate()
  }
  const toggle = (key, id) => setAud((a) => ({ ...a, [key]: a[key].includes(id) ? a[key].filter((x) => x !== id) : [...a[key], id] }))
  const m = meta.data || {}
  const dirty = !!(title.trim() || text.trim() || file || pinned || whatsapp || who !== 'everyone')
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  return (
    <form className="card p-4 space-y-4" onSubmit={submit} noValidate data-testid="feed-composer" aria-label="Write an announcement">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-semibold text-slate-900 flex items-center gap-2"><Megaphone size={16} className="text-brand-600" aria-hidden="true" /> New Announcement</h2>
        <button type="button" className="btn-secondary min-h-11 min-w-11 justify-center sm:min-h-0" onClick={close} aria-label="Close the composer"><X size={15} aria-hidden="true" /></button>
      </div>
      <div>
        <label htmlFor={idOf('title')} className="label">Headline <span className="text-slate-400 font-normal">(optional)</span></label>
        <input id={idOf('title')} className="input min-h-11" maxLength={160} dir="auto" value={title} onChange={(e) => { setTitle(e.target.value); setErrors((x) => ({ ...x, title: undefined })) }}
          placeholder="e.g. Plant closed on Friday" data-testid="feed-title" {...errProps(idOf('title'), errors.title)} />
        <FieldError id={`${idOf('title')}-error`} text={errors.title} />
      </div>
      <div>
        <label htmlFor={idOf('text')} className="label label-req">Message</label>
        <textarea id={idOf('text')} className="input" rows={4} maxLength={4000} dir="auto" value={text}
          onChange={(e) => { setText(e.target.value); setErrors((x) => ({ ...x, text: undefined })) }} data-testid="feed-text" {...errProps(idOf('text'), errors.text)} />
        <FieldError id={`${idOf('text')}-error`} text={errors.text} />
      </div>
      <fieldset>
        <legend className="label">Who should see it</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {[['everyone', Globe, 'Everyone'], ['choose', Users, 'Some sites or departments']].map(([k, Icon, label]) => (
            <label key={k} className={`flex items-center gap-2 rounded-lg border-2 px-3 min-h-11 cursor-pointer text-sm font-medium ${who === k ? 'border-brand-500 bg-brand-50 text-brand-800' : 'border-slate-200 text-slate-700'}`}>
              <input type="radio" name="feed-who" className="sr-only" checked={who === k} onChange={() => { setWho(k); setErrors((x) => ({ ...x, 'audience.location_ids': undefined })) }} data-testid={`feed-who-${k}`} />
              <Icon size={16} aria-hidden="true" /> {label}
            </label>
          ))}
        </div>
        {who === 'choose' && (
          <div className="mt-3 space-y-3">
            <p className="text-xs text-slate-500">A person sees it when they match every list you tick in (e.g. a site and a department: that department at that site).</p>
            {AUDIENCE_LISTS.map(([key, label, src]) => {
              const rows = m[src] || []
              if (!rows.length) return null
              const err = errors[`audience.${key}`]
              return (
                <details key={key} className="rounded-lg border border-slate-200 px-3" open={key === 'location_ids'}>
                  <summary className="min-h-11 flex items-center gap-2 cursor-pointer text-sm font-medium text-slate-800">
                    <ChevronDown size={14} aria-hidden="true" /> {label}{aud[key].length ? ` (${aud[key].length})` : ''}
                  </summary>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1 pb-3" id={idOf(`audience.${key}`)} tabIndex={-1} {...errProps(idOf(`audience.${key}`), err)}>
                    {rows.map((r) => (
                      <label key={r.id} className="flex items-center gap-2 text-sm min-h-11 sm:min-h-9">
                        <input type="checkbox" checked={aud[key].includes(r.id)} onChange={() => { toggle(key, r.id); setErrors((x) => ({ ...x, [`audience.${key}`]: undefined })) }}
                          data-testid={`feed-aud-${key}-${r.id}`} className="rounded border-slate-300 text-brand-600" />
                        <span className="break-words min-w-0">{r.name}</span>
                      </label>
                    ))}
                  </div>
                  <FieldError id={`${idOf(`audience.${key}`)}-error`} text={err} />
                </details>
              )
            })}
            {meta.isLoading && <p className="text-xs text-slate-500"><Loader2 size={12} className="inline animate-spin" aria-hidden="true" /> Loading the sites…</p>}
          </div>
        )}
      </fieldset>
      <div>
        <span className="label">Photo <span className="text-slate-400 font-normal">(optional, up to 8 MB)</span></span>
        <input ref={fileRef} id={idOf('image')} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only"
          onChange={(e) => { const f = e.target.files?.[0] || null; setFile(f); setErrors((x) => ({ ...x, image: imageProblem(f) || undefined })) }}
          data-testid="feed-image-input" {...errProps(idOf('image'), errors.image)} />
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => fileRef.current?.click()}>
            <ImagePlus size={15} aria-hidden="true" /> {file ? 'Change the Photo' : 'Add a Photo'}
          </button>
          {file && (
            <span className="inline-flex items-center gap-1 text-sm text-slate-700 min-w-0">
              <span className="truncate max-w-[12rem]" title={file.name}>{file.name}</span>
              <button type="button" className="min-h-11 min-w-11 inline-flex items-center justify-center text-slate-500" aria-label="Remove the photo"
                onClick={() => { setFile(null); if (fileRef.current) fileRef.current.value = ''; setErrors((x) => ({ ...x, image: undefined })) }}><X size={14} aria-hidden="true" /></button>
            </span>
          )}
        </div>
        <FieldError id={`${idOf('image')}-error`} text={errors.image} />
      </div>
      <div className="space-y-2">
        <label className="flex items-start gap-2 text-sm min-h-11 sm:min-h-0">
          <input type="checkbox" className="mt-1 rounded border-slate-300 text-brand-600" checked={pinned} onChange={(e) => setPinned(e.target.checked)} data-testid="feed-pinned" />
          <span><Pin size={13} className="inline me-1" aria-hidden="true" />Pin it to the top of the feed</span>
        </label>
        <label className="flex items-start gap-2 text-sm min-h-11 sm:min-h-0">
          <input type="checkbox" className="mt-1 rounded border-slate-300 text-brand-600" checked={whatsapp} onChange={(e) => setWhatsapp(e.target.checked)} data-testid="feed-whatsapp" />
          <span><Smartphone size={13} className="inline me-1" aria-hidden="true" />Also send it on WhatsApp <span className="text-slate-500">(only to people who said yes to WhatsApp)</span></span>
        </label>
        <p className="text-xs text-slate-500">Everyone it is for gets a notification in the app.</p>
      </div>
      <FormError text={formErr} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={send.isPending}><X size={15} aria-hidden="true" /> Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={send.isPending} data-testid="feed-post">
          {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? 'Posting…' : 'Post'}
        </button>
      </div>
    </form>
  )
}

function OnePost({ id, hr, onBack }) {
  const q = useQuery({ queryKey: ['feed-post', id], queryFn: () => api.get(`/api/feed/posts/${id}`).then((r) => r.data) })
  return (
    <div className="space-y-3" data-testid="feed-one">
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onBack} data-testid="feed-back">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> Back to the Feed
      </button>
      {q.isLoading ? <LoadingSpinner /> : q.error?.response?.status === 404 ? (
        <div className="card"><EmptyState icon={Newspaper} testid="feed-one-removed" title="This Post Was Removed"
          text="It was hidden by HR or no longer exists." /></div>
      ) : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not open the post" testId="feed-one-error" />
      ) : <ul><PostCard item={q.data} hr={hr} all /></ul>}
    </div>
  )
}

export default function Feed() {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const postId = params.get('post')
  const [kind, setKind] = useState('')
  const [composing, setComposing] = useState(params.get('compose') === '1' && hr)
  useEffect(() => { if (params.get('compose') === '1' && hr) setComposing(true) }, [params, hr])
  const q = useInfiniteQuery({
    queryKey: ['feed', kind],
    queryFn: ({ pageParam }) => api.get('/api/feed', { params: { limit: 20, cursor: pageParam || undefined, kind: kind || undefined } }).then((r) => r.data),
    initialPageParam: null,
    getNextPageParam: (last) => last?.next || undefined,
    enabled: !postId,
  })
  const items = (q.data?.pages || []).flatMap((p) => p.items)
  const closeComposer = () => {
    setComposing(false)
    if (params.get('compose')) { const n = new URLSearchParams(params); n.delete('compose'); setParams(n, { replace: true }) }
  }
  return (
    <div className="space-y-4 max-w-2xl" data-testid="feed-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><Newspaper size={22} className="text-brand-600" aria-hidden="true" /> Feed</h1>
          <p className="text-sm text-slate-500 mt-0.5">News for your site and department, celebrations and praise.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/awards" className="btn-secondary min-h-11 sm:min-h-0"><Trophy size={15} aria-hidden="true" /> Awards</Link>
          {hr && !composing && !postId && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setComposing(true)} data-testid="feed-compose">
              <Megaphone size={15} aria-hidden="true" /> New Announcement
            </button>
          )}
        </div>
      </div>
      {postId ? (
        <OnePost id={postId} hr={hr} onBack={() => { const n = new URLSearchParams(params); n.delete('post'); setParams(n) }} />
      ) : (
        <>
          {composing && <Composer onClose={closeComposer} />}
          <div className="flex flex-wrap gap-2" role="group" aria-label="Show">
            {FILTERS.map(([k, label]) => (
              <button key={k || 'all'} type="button" aria-pressed={kind === k} onClick={() => setKind(k)} data-testid={`feed-filter-${k || 'all'}`}
                className={`rounded-full border px-3 min-h-11 sm:min-h-9 text-sm ${kind === k ? 'border-brand-500 bg-brand-50 text-brand-800 font-semibold' : 'border-slate-200 text-slate-700 hover:bg-slate-50'}`}>
                {label}
              </button>
            ))}
          </div>
          {q.isLoading ? <LoadingSpinner /> : q.isError ? (
            <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the feed" testId="feed-error" />
          ) : !items.length ? (
            <div className="card"><EmptyState icon={Newspaper} testid="feed-empty" title="Nothing Here Yet"
              text={kind ? 'No posts of this kind yet. Choose All to see everything.' : 'News, celebrations and praise for your site show here.'}
              action={hr && !composing ? <button type="button" className="btn-primary" onClick={() => setComposing(true)}><Megaphone size={15} aria-hidden="true" /> New Announcement</button> : null} /></div>
          ) : (
            <ul className="space-y-3" data-testid="feed-list">
              {items.map((it) => <PostCard key={it.key} item={it} hr={hr} />)}
            </ul>
          )}
          {q.hasNextPage && (
            <button type="button" className="btn-secondary w-full min-h-11 justify-center" onClick={() => q.fetchNextPage()} disabled={q.isFetchingNextPage} data-testid="feed-more">
              {q.isFetchingNextPage ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />} Show Older Posts
            </button>
          )}
        </>
      )}
    </div>
  )
}
