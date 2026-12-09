import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  LifeBuoy, Search, Plus, ArrowLeft, Loader2, Send, BookOpen, Sparkles, ThumbsUp, ThumbsDown, CheckCircle2, X, Headset, ShieldCheck,
  ChevronRight, Inbox as InboxIcon,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { confirmDiscard, focusFirstError } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { FieldError, errProps } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import {
  useHelpCategories, useHelpRefresh, useQueueProbe, CategoryIcon, TicketCard, FilePicker, ArticleBody, useDebounced, PRIORITIES, isActive,
  useHelpText,
} from '../components/helpCommon'
import { useI18n } from '../i18n'

/* Phase 14 B: help for everyone, phone first. /help
 *   search the help articles; "Raise a ticket": what it is about → the question (matching articles and,
 *   when the AI is on, a short answer: "Did this answer it?") → the details (priority, photos / PDFs,
 *   for a grievance "keep my name hidden") → the ticket page; "My tickets".
 * /help/articles/:id: one article, "Was this helpful?". The server checks every rule again. */

const focusSoon = (id) => setTimeout(() => document.getElementById(id)?.focus(), 30)

/* ─────────────────────────────────────────────────────────────── articles */

function ArticleList({ q }) {
  const { t } = useI18n()
  const dq = useDebounced(q.trim(), 300)
  const list = useQuery({
    queryKey: ['help-articles', dq],
    queryFn: () => api.get('/api/help/articles', { params: { q: dq || undefined } }).then((r) => r.data),
    placeholderData: (prev) => prev,
  })
  const rows = (list.data || []).slice(0, dq ? 20 : 6)
  if (list.isLoading) return <LoadingSpinner size="sm" />
  if (list.isError) return <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback={t('help.articles_error')} compact testId="help-articles-error" />
  if (!rows.length) {
    return (
      <EmptyState compact icon={BookOpen} title={dq ? t('help.no_article_match') : t('help.no_articles')} testid="help-articles-empty" />
    )
  }
  return (
    <ul className={`divide-y divide-slate-100 ${list.isFetching ? 'opacity-70' : ''}`} data-testid="help-articles">
      {rows.map((a) => (
        <li key={a.id}>
          <Link to={`/help/articles/${a.id}`} className="flex items-start gap-2 py-2.5 min-h-11 hover:bg-slate-50 rounded-md px-1 -mx-1" data-testid={`help-article-${a.id}`}>
            <BookOpen size={15} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium text-slate-900 break-words">{a.title}</span>
              {a.snippet && <span className="block text-xs text-slate-500 break-words line-clamp-2">{a.snippet}</span>}
            </span>
            <ChevronRight size={15} className="mt-0.5 shrink-0 text-slate-300 rtl:rotate-180" aria-hidden="true" />
          </Link>
        </li>
      ))}
    </ul>
  )
}

/* ─────────────────────────────────────────────────────────────── suggestions */

function Suggestions({ cat, q, onAnswered, onNotAnswered, onShown, busy }) {
  const { t } = useI18n()
  const ok = q.length >= 3
  const instant = useQuery({
    queryKey: ['help-suggest', cat.id, q, false],
    queryFn: () => api.post('/api/help/suggest', { q, category_id: cat.id, ai: false }).then((r) => r.data),
    enabled: ok, staleTime: 300_000, retry: false, placeholderData: (prev) => prev,
  })
  const results = ok ? instant.data?.results || [] : []
  const ai = useQuery({
    queryKey: ['help-suggest', cat.id, q, true],
    queryFn: () => api.post('/api/help/suggest', { q, category_id: cat.id, ai: true }).then((r) => r.data),
    enabled: ok && !cat.confidential && results.length > 0 && !instant.isPlaceholderData,
    staleTime: 300_000, retry: false,
  })
  const shown = results.length > 0
  useEffect(() => { onShown(shown) }, [shown, onShown])
  if (!ok) return null
  if (instant.isLoading) return <p className="text-xs text-slate-500 flex items-center gap-1.5" role="status"><Loader2 size={13} className="animate-spin" aria-hidden="true" /> {t('help.looking')}</p>
  if (!results.length) return null
  const ids = results.filter((r) => r.kind === 'article').map((r) => r.id)
  const aiState = ai.isFetching && !ai.data ? 'loading' : ai.isError ? 'unavailable' : ai.data?.ai
  return (
    <section className="rounded-lg border border-brand-200 bg-brand-50/40 p-3 space-y-2" aria-labelledby="help-sugg-title" data-testid="help-suggestions">
      <h3 id="help-sugg-title" className="text-sm font-semibold text-slate-900">{t('help.may_answer')}</h3>
      <ul className="space-y-1.5">
        {results.map((r) => (
          <li key={`${r.kind}-${r.id}`} data-testid={`help-sugg-${r.kind}-${r.id}`}>
            <a href={r.url} target="_blank" rel="noopener noreferrer"
              className="block rounded-md bg-white border border-slate-200 p-2 hover:border-brand-300 min-h-11">
              <span className="flex items-center gap-1.5 text-sm font-medium text-brand-800 break-words">
                <BookOpen size={14} className="shrink-0" aria-hidden="true" /> {r.title}
                <span className="text-[11px] font-normal text-slate-400">{r.kind === 'policy' ? t('help.kind_policy') : t('help.kind_article')} · {t('help.new_tab')}</span>
              </span>
              {r.snippet && <span className="block text-xs text-slate-600 mt-0.5 break-words">{r.snippet}</span>}
            </a>
          </li>
        ))}
      </ul>
      {cat.confidential ? (
        <p className="text-xs text-slate-500 flex items-center gap-1.5"><ShieldCheck size={13} aria-hidden="true" /> {t('help.no_ai_grievance')}</p>
      ) : aiState === 'loading' ? (
        <p className="text-xs text-slate-600 flex items-center gap-1.5" role="status" data-testid="help-ai-loading">
          <Loader2 size={13} className="animate-spin" aria-hidden="true" /> {t('help.ai_loading')}
        </p>
      ) : aiState === 'ok' && ai.data?.answer ? (
        <div className="rounded-md bg-white border border-violet-200 p-2.5" data-testid="help-ai-answer">
          <p className="text-xs font-semibold text-violet-800 flex items-center gap-1"><Sparkles size={13} aria-hidden="true" /> {t('help.ai_title')}</p>
          <p className="text-sm text-slate-800 mt-1 whitespace-pre-wrap break-words">{ai.data.answer}</p>
          <p className="text-[11px] text-slate-400 mt-1">{t('help.ai_check')}</p>
        </div>
      ) : aiState === 'timeout' || aiState === 'unavailable' ? (
        <p className="text-xs text-slate-500" data-testid="help-ai-off">{t('help.ai_off')}</p>
      ) : null}
      <div className="pt-1 space-y-2" role="group" aria-labelledby="help-answered-q">
        <p id="help-answered-q" className="text-sm font-medium text-slate-900">{t('help.answered_q')}</p>
        <div className="grid grid-cols-1 sm:flex gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-emerald-800" disabled={busy}
            onClick={() => onAnswered({ q, ids })} data-testid="help-answered">
            <ThumbsUp size={15} aria-hidden="true" /> {t('help.answered_yes')}
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy}
            onClick={() => onNotAnswered({ q, ids })} data-testid="help-not-answered">
            <ThumbsDown size={15} aria-hidden="true" /> {t('help.answered_no')}
          </button>
        </div>
      </div>
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── raise a ticket */

const STEPS = { category: 1, describe: 2, details: 3 }
const FIELD_IDS = { subject: 'hp-subject', description: 'hp-description', priority: 'hp-priority', anonymous: 'hp-anonymous', files: 'hp-files' }

function RaiseTicket({ categories, preCat, onCancel, onAnswered }) {
  const { t } = useI18n()
  const { user } = useAuth()
  const navigate = useNavigate()
  const refresh = useHelpRefresh()
  const start = categories.find((c) => String(c.id) === String(preCat))
  const [cat, setCat] = useState(start || null)
  const [step, setStep] = useState(start ? 'describe' : 'category')
  const [subject, setSubject] = useState('')
  const [description, setDescription] = useState('')
  const [priority, setPriority] = useState('normal')
  const [anonymous, setAnonymous] = useState(false)
  const [files, setFiles] = useState([])
  const [fileErr, setFileErr] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const told = useRef(false)
  const [suggested, setSuggested] = useState(false)
  const headRef = useRef(null)
  const dq = useDebounced(subject.trim(), 600)
  useEffect(() => {
    if (step === 'describe') focusSoon('hp-subject')
    else headRef.current?.focus()
  }, [step])

  const deflect = (body) => api.post('/api/help/deflect', { ...body, category_id: cat?.id ?? null }).catch(() => {})
  const pick = (c) => {
    setCat(c); setErrors({}); setError('')
    if (!c.confidential) setAnonymous(false)
    setStep('describe')
  }
  const checkDescribe = () => {
    const errs = {}
    if (subject.trim().length < 3) errs.subject = t('help.err_subject')
    if (description.trim().length < 5) errs.description = t('help.err_description')
    setErrors(errs)
    if (errs.subject || errs.description) { focusFirstError(); return false }
    return true
  }
  const toDetails = ({ q, ids } = {}) => {
    if (!checkDescribe()) return
    if (ids?.length && !told.current) { told.current = true; deflect({ q, article_ids: ids, helped: false }) }
    setStep('details')
  }
  const answered = async ({ q, ids }) => {
    await deflect({ q, article_ids: ids, helped: true })
    onAnswered()
  }

  const create = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('category_id', String(cat.id))
      fd.append('subject', subject.trim())
      fd.append('description', description.trim())
      fd.append('priority', priority)
      fd.append('anonymous', cat.confidential && anonymous ? 'true' : 'false')
      for (const f of files) fd.append('files', f, f.name || 'photo.jpg')
      return api.post('/api/help/tickets', fd).then((r) => r.data)
    },
    onSuccess: (data) => {
      refresh()
      toast.success(data?.number ? t('help.raised', { number: data.number }) : t('help.raised_plain'))
      if (data?.id) navigate(`/help/tickets/${data.id}`)
    },
    onError: (e) => {
      const r = splitErrors(e, ['category_id', ...Object.keys(FIELD_IDS)], t('help.raise_failed'))
      const status = e?.response?.status
      const fileText = r.fields.files || (status === 413 || status === 415 ? r.toast : '')
      setErrors(r.fields)
      setError(fileText && !r.fields.files ? '' : r.text)
      if (fileText) setFileErr(fileText)
      toast.error(r.toast)
      if (r.fields.category_id) setStep('category')
      else if (r.fields.subject || r.fields.description) setStep('describe')
      else {
        const k = ['priority', 'anonymous', 'files'].find((x) => r.fields[x]) || (fileText ? 'files' : null)
        if (k) focusSoon(FIELD_IDS[k])
      }
    },
  })
  const submit = (e) => {
    e.preventDefault()
    setError(''); setFileErr('')            // a refused file was never added
    create.mutate()
  }
  const busy = create.isPending
  const n = STEPS[step]

  return (
    <section className="card p-4 space-y-4" aria-labelledby="hp-step-title" data-testid="help-raise-form">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs font-medium text-slate-500">{t('help.step_of', { n })}</p>
          <h2 id="hp-step-title" ref={headRef} tabIndex={-1} className="section-title mb-0 focus:outline-none">{t(`help.step.${step}`)}</h2>
        </div>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center shrink-0"
          aria-label={t('help.close_raise')} onClick={() => { if (confirmDiscard(!!(subject.trim() || description.trim() || files.length))) onCancel() }} data-testid="help-raise-cancel"><X size={16} /></button>
      </div>
      <div className="flex gap-1" aria-hidden="true">
        {[1, 2, 3].map((k) => <span key={k} className={`h-1 flex-1 rounded-full ${k <= n ? 'bg-brand-600' : 'bg-slate-200'}`} />)}
      </div>

      {step === 'category' && (
        <>
          <ul className="grid grid-cols-2 sm:grid-cols-3 gap-2" data-testid="help-categories">
            {categories.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => pick(c)} data-testid={`help-cat-${c.id}`} aria-pressed={cat?.id === c.id}
                  className={`w-full h-full text-start rounded-xl border p-3 min-h-11 hover:border-brand-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${c.confidential ? 'border-slate-300 bg-slate-50' : 'border-slate-200 bg-white'} ${cat?.id === c.id ? 'ring-2 ring-brand-500' : ''}`}>
                  <span className="flex items-center gap-2 font-medium text-slate-900 text-sm break-words">
                    <CategoryIcon icon={c.icon} size={18} className={c.confidential ? 'text-slate-700 shrink-0' : 'text-brand-600 shrink-0'} /> {c.name}
                  </span>
                  {c.description && <span className="block text-xs text-slate-500 mt-1 break-words">{c.description}</span>}
                  {c.confidential && <span className="mt-1.5 inline-block text-[11px] font-semibold rounded-full bg-slate-200 text-slate-700 px-2 py-0.5">{t('help.confidential')}</span>}
                </button>
              </li>
            ))}
          </ul>
          <FieldError id="hp-category-error" text={errors.category_id} />
        </>
      )}

      {step !== 'category' && cat && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-800" data-testid="help-chosen-cat">
            <CategoryIcon icon={cat.icon} size={14} /> {cat.name}
          </span>
          <button type="button" className="text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={() => setStep('category')} disabled={busy}>{t('help.change')}</button>
        </div>
      )}

      {step === 'describe' && cat && (
        <div className="space-y-3">
          {cat.confidential && (
            <p className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-sm text-slate-700 flex gap-2" data-testid="help-grievance-note">
              <ShieldCheck size={16} className="shrink-0 mt-0.5 text-slate-600" aria-hidden="true" />
              <span>{t('help.grievance_note')}</span>
            </p>
          )}
          <div>
            <label htmlFor="hp-subject" className="label label-req">{t('help.subject_label')}</label>
            <input id="hp-subject" className="input min-h-11 sm:min-h-0" maxLength={150} value={subject} disabled={busy}
              placeholder={cat.confidential ? t('help.subject_ph_grievance') : t('help.subject_ph')}
              onChange={(e) => { setSubject(e.target.value); setErrors((x) => ({ ...x, subject: undefined })) }} {...errProps('hp-subject', errors.subject)} />
            <FieldError id="hp-subject-error" text={errors.subject} />
          </div>
          <div>
            <label htmlFor="hp-description" className="label label-req">{t('help.desc_label')}</label>
            <textarea id="hp-description" rows={4} className="input" maxLength={5000} value={description} disabled={busy}
              placeholder={t('help.desc_ph')}
              onChange={(e) => { setDescription(e.target.value); setErrors((x) => ({ ...x, description: undefined })) }} {...errProps('hp-description', errors.description)} />
            <FieldError id="hp-description-error" text={errors.description} />
            <p className="text-[11px] text-slate-400 text-end tabular-nums" aria-hidden="true"><span dir="ltr">{description.length} / 5000</span></p>
          </div>
          <Suggestions cat={cat} q={dq} onAnswered={answered} onNotAnswered={toDetails} onShown={setSuggested} busy={busy} />
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setStep('category')}>
              <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> {t('help.back')}
            </button>
            {!suggested && (
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => toDetails()} data-testid="help-next">
                {t('help.next')} <ChevronRight size={15} className="rtl:rotate-180" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      )}

      {step === 'details' && cat && (
        <form className="space-y-3" onSubmit={submit} noValidate>
          <div className="rounded-lg bg-slate-50 p-3 text-sm">
            <p className="font-medium text-slate-900 break-words">{subject}</p>
            <p className="text-slate-600 mt-0.5 whitespace-pre-wrap break-words line-clamp-3">{description}</p>
            <button type="button" className="text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={() => setStep('describe')} disabled={busy}>{t('help.edit')}</button>
          </div>
          <div>
            <label htmlFor="hp-priority" className="label">{t('help.priority_label')}</label>
            <select id="hp-priority" className="input min-h-11 sm:min-h-0 sm:w-72" value={priority} disabled={busy}
              onChange={(e) => { setPriority(e.target.value); setErrors((x) => ({ ...x, priority: undefined })) }} {...errProps('hp-priority', errors.priority)}>
              {PRIORITIES.filter(([k]) => k !== 'urgent' || user?.role === 'admin').map(([k]) => <option key={k} value={k}>{t(`help.prio.${k}`)}</option>)}
            </select>
            <FieldError id="hp-priority-error" text={errors.priority} />
          </div>
          <div>
            <p className="label">{t('help.files_label')} <span className="font-normal text-slate-400">{t('help.optional')}</span></p>
            <FilePicker id="hp-files" files={files} onChange={(f) => { setFiles(f); setErrors((x) => ({ ...x, files: undefined })) }}
              error={fileErr || errors.files} setError={setFileErr} disabled={busy} />
          </div>
          {cat.confidential && (
            <div className="rounded-lg border border-slate-200 p-3">
              <label className="flex items-start gap-2.5 cursor-pointer min-h-11">
                <input id="hp-anonymous" type="checkbox" className="mt-1 h-5 w-5 rounded border-slate-300 text-brand-600 shrink-0" checked={anonymous}
                  disabled={busy} onChange={(e) => { setAnonymous(e.target.checked); setErrors((x) => ({ ...x, anonymous: undefined })) }}
                  aria-describedby={errors.anonymous ? 'hp-anonymous-error' : 'hp-anonymous-hint'} aria-invalid={errors.anonymous ? true : undefined} />
                <span>
                  <span className="block text-sm font-medium text-slate-900">{t('help.anon_label')}</span>
                  <span id="hp-anonymous-hint" className="block text-xs text-slate-500 mt-0.5">{t('help.anon_hint')}</span>
                </span>
              </label>
              <FieldError id="hp-anonymous-error" text={errors.anonymous} />
            </div>
          )}
          <FormError text={error} testid="hp-error" />
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setStep('describe')} disabled={busy}>
              <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> {t('help.back')}
            </button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="help-submit">
              {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {t('help.submit')}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── my tickets */

function MyTickets() {
  const { t } = useI18n()
  const q = useQuery({
    queryKey: ['help-tickets', { scope: 'mine' }],
    queryFn: () => api.get('/api/help/tickets', { params: { scope: 'mine' } }).then((r) => r.data),
  })
  const [showAll, setShowAll] = useState(false)
  const rows = q.data || []
  const active = rows.filter(isActive)
  const done = rows.filter((r) => !isActive(r))
  const waiting = rows.filter((r) => r.status === 'waiting').length
  const shown = showAll ? [...active, ...done] : [...active, ...done.slice(0, 3)]
  return (
    <section className="space-y-2" aria-labelledby="help-mine-title" data-testid="help-my-tickets">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="help-mine-title" className="section-title mb-0">{t('help.mine')}</h2>
        {waiting > 0 && <p className="text-sm font-semibold text-amber-800" data-testid="help-waiting-count">{t(waiting === 1 ? 'help.waiting_one' : 'help.waiting_many', { n: waiting })}</p>}
      </div>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('help.mine_error')} testId="help-mine-error" />
      ) : !rows.length ? (
        <div className="card">
          <EmptyState compact icon={InboxIcon} title={t('help.mine_empty')} text={t('help.mine_empty_hint')} testid="help-mine-empty" />
        </div>
      ) : (
        <>
          <ul className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {shown.map((r) => <TicketCard key={r.id} t={r} testid={`help-ticket-${r.id}`} />)}
          </ul>
          {done.length > 3 && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => setShowAll((v) => !v)} aria-expanded={showAll}>
              {showAll ? t('help.show_fewer') : t('help.show_all', { n: rows.length })}
            </button>
          )}
        </>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function Help() {
  const { t } = useI18n()
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const raising = params.get('new') === '1'
  const cats = useHelpCategories()
  const probe = useQueueProbe()
  const team = user?.role === 'admin' || (probe.data || []).length > 0
  const [q, setQ] = useState('')
  const [thanks, setThanks] = useState(false)
  const startRaise = () => { setThanks(false); setParams({ new: '1' }) }
  const stopRaise = () => setParams({})

  return (
    <div className="space-y-4 max-w-4xl" data-testid="help-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><LifeBuoy size={22} className="text-brand-600" aria-hidden="true" /> {t('help.title')}</h1>
          <p className="text-sm text-slate-500 mt-0.5">{t('help.intro')}</p>
        </div>
        <div className="grid grid-cols-1 sm:flex gap-2 w-full sm:w-auto">
          {team && (
            <Link to="/helpdesk" className="btn-secondary min-h-11 sm:min-h-0 justify-center" data-testid="help-queue-link">
              <Headset size={15} aria-hidden="true" /> Helpdesk Queue
            </Link>
          )}
          {!raising && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={startRaise} data-testid="help-raise">
              <Plus size={15} aria-hidden="true" /> {t('help.raise')}
            </button>
          )}
        </div>
      </div>

      {thanks && (
        <div className="card p-3 flex items-center gap-2 border-emerald-200 bg-emerald-50/60 text-sm text-emerald-900" role="status" data-testid="help-thanks">
          <CheckCircle2 size={16} className="shrink-0" aria-hidden="true" />
          <span className="flex-1 min-w-0">{t('help.glad')}</span>
          <button type="button" className="p-2 rounded-md hover:bg-emerald-100 min-h-11 min-w-11 inline-flex items-center justify-center" aria-label={t('help.close_msg')}
            onClick={() => setThanks(false)}><X size={14} /></button>
        </div>
      )}

      {raising ? (
        cats.isLoading ? <LoadingSpinner /> : cats.isError ? (
          <LoadError error={cats.error} onRetry={cats.refetch} retrying={cats.isFetching} fallback={t('help.cats_error')} testId="help-cats-error" />
        ) : (
          <RaiseTicket categories={(cats.data || []).filter((c) => c.is_active !== false)} preCat={params.get('cat')} onCancel={stopRaise}
            onAnswered={() => { stopRaise(); setThanks(true); toast.success(t('help.glad_toast')) }} />
        )
      ) : (
        <>
          <section className="card p-4 space-y-3" aria-labelledby="help-search-title">
            <h2 id="help-search-title" className="section-title mb-0">{t('help.search_title')}</h2>
            <div className="relative" data-testid="help-search">
              <label htmlFor="hp-search" className="sr-only">{t('help.search_title')}</label>
              <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
              <input id="hp-search" type="search" className="input ps-9 min-h-11 sm:min-h-0" value={q} onChange={(e) => setQ(e.target.value)}
                placeholder={t('help.search_ph')} autoComplete="off" />
            </div>
            {!q.trim() && <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{t('help.common')}</p>}
            <ArticleList q={q} />
          </section>
          <MyTickets />
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── /help/articles/:id */

export function HelpArticlePage() {
  const { id } = useParams()
  const { t, day } = useHelpText()
  const cats = useHelpCategories()
  const [vote, setVote] = useState(null)
  const a = useQuery({
    queryKey: ['help-article', String(id)],
    queryFn: () => api.get(`/api/help/articles/${id}`).then((r) => r.data),
    staleTime: Infinity,                     // each open counts as a view
  })
  const send = useMutation({
    mutationFn: (helped) => api.post(`/api/help/articles/${id}/feedback`, { helpful: helped }),
    onSuccess: (_, helped) => setVote(helped ? 'yes' : 'no'),
    onError: (e) => toast.error(errorText(e, t('help.save_failed'))),
  })
  const back = (
    <Link to="/help" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {t('help.title')}
    </Link>
  )
  if (a.isLoading) return <LoadingSpinner />
  if (a.isError || !a.data) {
    return <div className="space-y-4">{back}<LoadError error={a.error} onRetry={a.refetch} retrying={a.isFetching} fallback={t('help.article_error')} testId="help-article-error" /></div>
  }
  const art = a.data
  const cat = (cats.data || []).find((c) => c.id === art.category_id)
  return (
    <div className="space-y-4 max-w-3xl" data-testid="help-article-page">
      {back}
      <article className="card p-4 sm:p-6 space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
          {cat && <span className="inline-flex items-center gap-1"><CategoryIcon icon={cat.icon} size={12} /> {cat.name}</span>}
          {art.updated_at && <span>{t('help.updated', { date: day(art.updated_at) })}</span>}
          {art.status === 'draft' && <span className="rounded-full bg-amber-50 text-amber-800 px-2 py-0.5 font-semibold">Draft: only HR sees it</span>}
        </div>
        <h1 className="page-title break-words" data-testid="help-article-title">{art.title}</h1>
        <ArticleBody text={art.body} testid="help-article-body" />
      </article>
      <section className="card p-4 space-y-2" aria-labelledby="help-useful-title" data-testid="help-article-feedback">
        {vote ? (
          <div className="space-y-2" role="status">
            <p className="text-sm text-slate-800 flex items-center gap-1.5"><CheckCircle2 size={15} className="text-emerald-600" aria-hidden="true" /> {t('help.thanks')}</p>
            {vote === 'no' && (
              <Link to={`/help?new=1${art.category_id ? `&cat=${art.category_id}` : ''}`} className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto"
                data-testid="help-article-raise">
                <Plus size={15} aria-hidden="true" /> {t('help.raise')}
              </Link>
            )}
          </div>
        ) : (
          <>
            <h2 id="help-useful-title" className="text-sm font-semibold text-slate-900">{t('help.helpful_q')}</h2>
            <div className="grid grid-cols-2 sm:flex gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={send.isPending} onClick={() => send.mutate(true)} data-testid="help-article-yes">
                <ThumbsUp size={15} aria-hidden="true" /> {t('help.yes')}
              </button>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={send.isPending} onClick={() => send.mutate(false)} data-testid="help-article-no">
                <ThumbsDown size={15} aria-hidden="true" /> {t('help.no')}
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  )
}
