import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { ArrowLeft, ChevronLeft, ChevronRight, Download, ExternalLink, FileText, Loader2, CheckCircle2, XCircle, Award } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorText } from '../services/errors'
import { useI18n } from '../i18n'
import { StateBadge, downloadCertificate, dueText, useDay, useItemFile } from '../components/learningCommon'
import { FormError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { LmsNote, RemindersSwitch, useOpenedToken } from '../components/LearningRecommend'

/* Roadmap 34 J: the course player (/learning/:id, the id of my assignment). The items in order, then the quiz;
 * the server scores it (the right answers only come back after a pass or the last attempt). Phone first. */

const youTube = (url) => {
  const m = String(url || '').match(/(?:youtube\.com\/(?:watch\?v=|embed\/|shorts\/)|youtu\.be\/)([\w-]{6,})/)
  return m ? `https://www.youtube-nocookie.com/embed/${m[1]}` : null
}

function FileView({ it, lang }) {
  const { t } = useI18n()
  const { url, error } = useItemFile(it.id, lang, !!it.file)
  if (!it.file) return null
  if (error) return <p className="text-sm text-red-600">{errorText(null)}</p>
  if (!url) return <p className="text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> {t('learning.loading_file')}</p>
  if (it.kind === 'image') return <img src={url} alt={it.title || ''} className="max-w-full rounded-lg border border-slate-200" />
  if (it.kind === 'video') return <video src={url} controls playsInline className="w-full rounded-lg bg-black" />
  return (
    <div className="space-y-2">
      <iframe src={url} title={it.title || it.file.name} className="w-full h-[60vh] rounded-lg border border-slate-200 hidden sm:block" />
      <a href={url} target="_blank" rel="noreferrer" className="btn-secondary min-h-11 sm:min-h-0 inline-flex">
        <FileText size={14} aria-hidden="true" /> {t('learning.open_file')}
      </a>
    </div>
  )
}

function ItemView({ it, lang }) {
  const { t } = useI18n()
  const yt = (it.kind === 'video' || it.kind === 'link') && !it.file ? youTube(it.url) : null
  return (
    <div className="space-y-3">
      {it.title && <h2 className="text-lg font-semibold text-slate-900" dir="auto">{it.title}</h2>}
      {it.body && <div className="text-slate-800 whitespace-pre-wrap leading-relaxed" dir="auto">{it.body}</div>}
      <FileView it={it} lang={lang} />
      {yt && (
        <div className="aspect-video">
          <iframe src={yt} title={it.title || 'video'} className="w-full h-full rounded-lg" allowFullScreen
            allow="accelerometer; encrypted-media; gyroscope; picture-in-picture" />
        </div>
      )}
      {it.url && !yt && /^https?:\/\//i.test(it.url) && (
        <a href={it.url} target="_blank" rel="noreferrer noopener" className="btn-secondary min-h-11 sm:min-h-0 inline-flex" dir="ltr">
          <ExternalLink size={14} aria-hidden="true" /> {t('learning.open_link')}
        </a>
      )}
    </div>
  )
}

function Quiz({ c, onDone }) {
  const { t } = useI18n()
  const qs = c.items.filter((i) => i.kind === 'question')
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [err, setErr] = useState('')
  const reveal = result?.correct || (c.status === 'passed' || (c.status === 'failed' && c.attempts_left === 0)
    ? Object.fromEntries(qs.filter((q) => q.answer).map((q) => [String(q.id), q.answer])) : null)
  const mine = result ? answers : (c.last_answers || answers)
  const send = useMutation({
    mutationFn: () => api.post(`/api/learning/assignments/${c.id}/quiz`, { answers }).then((r) => r.data),
    onSuccess: (r) => { setResult(r); onDone() },
    onError: (e) => setErr(errorText(e)),
  })
  const pick = (q, k) => {
    const cur = answers[q.id] || []
    setAnswers({ ...answers, [q.id]: q.q_kind === 'multi' ? (cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k]) : [k] })
  }
  const submit = () => {
    if (qs.some((q) => !(answers[q.id] || []).length)) return setErr(t('learning.answer_all'))
    setErr('')
    send.mutate()
  }
  const locked = !!reveal || c.status === 'passed'
  return (
    <div className="space-y-4" data-testid="lrn-quiz">
      <h2 className="text-lg font-semibold text-slate-900">{t('learning.quiz')}</h2>
      {!locked && <p className="text-sm text-slate-600">{t('learning.quiz_intro', { mark: c.pass_mark, left: c.attempts_left })}</p>}
      {result && (
        <div className={`rounded-xl border px-3.5 py-3 text-sm ${result.passed ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-amber-200 bg-amber-50 text-amber-800'}`}
          role="status" data-testid="lrn-result">
          {result.passed ? t('learning.passed', { score: result.score }) : t('learning.not_passed', { score: result.score, mark: result.pass_mark })}
          {!result.passed && (result.attempts_left > 0 ? ` ${t('learning.try_again', { left: result.attempts_left })}` : ` ${t('learning.no_attempts')}`)}
        </div>
      )}
      <ol className="space-y-4">
        {qs.map((q, n) => {
          const right = reveal?.[String(q.id)] || null
          const got = mine[q.id] || mine[String(q.id)] || []
          return (
            <li key={q.id} className="card p-3.5 space-y-2">
              <p className="font-medium text-slate-900 [overflow-wrap:anywhere]" dir="auto">{n + 1}. {q.body}</p>
              <p className="text-xs text-slate-500">{q.q_kind === 'multi' ? t('learning.many_answers') : t('learning.one_answer')}</p>
              <div className="space-y-1" role={q.q_kind === 'multi' ? 'group' : 'radiogroup'}>
                {q.options.map((o, k) => {
                  const ok = right?.includes(k)
                  return (
                    <label key={k} className={`flex items-center gap-2.5 rounded-lg border px-3 min-h-11 text-sm ${right ? (ok ? 'border-emerald-300 bg-emerald-50' : got.includes(k) ? 'border-red-200 bg-red-50' : 'border-slate-200') : 'border-slate-200 hover:border-brand-300'}`}>
                      <input type={q.q_kind === 'multi' ? 'checkbox' : 'radio'} name={`q-${q.id}`} disabled={locked} checked={got.includes(k)} onChange={() => pick(q, k)} />
                      <span className="flex-1 min-w-0 [overflow-wrap:anywhere]" dir="auto">{o}</span>
                      {right && ok && <span className="text-xs text-emerald-700 inline-flex items-center gap-1"><CheckCircle2 size={13} aria-hidden="true" /> {t('learning.right_answer')}</span>}
                      {right && !ok && got.includes(k) && <span className="text-xs text-red-700 inline-flex items-center gap-1"><XCircle size={13} aria-hidden="true" /> {t('learning.your_answer')}</span>}
                    </label>
                  )
                })}
              </div>
            </li>
          )
        })}
      </ol>
      <FormError text={err} testid="lrn-quiz-error" />
      {!locked && (
        <button type="button" className="btn-primary min-h-11 w-full sm:w-auto" onClick={submit} disabled={send.isPending} data-testid="lrn-submit">
          {send.isPending && <Loader2 size={14} className="animate-spin" />} {t('learning.submit')}
        </button>
      )}
      {result && !result.passed && result.attempts_left > 0 && (
        <button type="button" className="btn-secondary min-h-11" onClick={() => { setResult(null); setAnswers({}) }}>{t('learning.try_again', { left: result.attempts_left })}</button>
      )}
    </div>
  )
}

export default function LearningPlayer() {
  const { id } = useParams()
  const { t, lang } = useI18n()
  useOpenedToken()
  const day = useDay()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['learning-course', id, lang], queryFn: () => api.get(`/api/learning/assignments/${id}`, { params: { lang } }).then((r) => r.data) })
  const c = q.data
  const content = (c?.items || []).filter((i) => i.kind !== 'question')
  const steps = content.length + (c?.has_quiz ? 1 : 0)
  const [step, setStep] = useState(0)
  useEffect(() => {
    if (!c) return
    const firstUnseen = content.findIndex((i) => !(c.seen || []).includes(i.id))
    setStep(firstUnseen >= 0 ? firstUnseen : (c.has_quiz ? content.length : 0))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c?.id])
  const refresh = () => { qc.invalidateQueries({ queryKey: ['learning-course', id] }); qc.invalidateQueries({ queryKey: ['learning-me'] }); qc.invalidateQueries({ queryKey: ['learning-summary'] }) }
  const seen = useMutation({
    mutationFn: (itemId) => api.post(`/api/learning/assignments/${id}/seen`, { item_id: itemId }).then((r) => r.data),
    onSuccess: (r) => { if (r.passed) toast.success(t('learning.finished')); refresh() },
    onError: (e) => toast.error(errorText(e)),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} fallback={t('learning.error')} />
  const done = c.status === 'passed' || c.status === 'expired'
  const it = content[step]
  const next = () => {
    if (it && c.status !== 'passed') seen.mutate(it.id)
    setStep(Math.min(step + 1, steps - 1))
    window.scrollTo?.(0, 0)
  }
  return (
    <div className="mx-auto w-full max-w-2xl space-y-4" data-testid="learning-player">
      <Link to="/learning" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0">
        <ArrowLeft size={14} className="rtl:rotate-180" aria-hidden="true" /> {t('learning.back')}
      </Link>
      <div className="space-y-1">
        <h1 className="page-title" dir="auto">{c.title}</h1>
        <p className="text-xs text-slate-500 flex flex-wrap items-center gap-x-2 gap-y-1">
          <StateBadge state={c.state} />
          {c.category && <span>{t(`learning.cat.${c.category}`)}</span>}
          {!done && c.due_on && <span>{dueText(c, t, day)}</span>}
          {c.est_minutes && <span>{t('learning.minutes', { n: c.est_minutes })}</span>}
        </p>
        {c.description && <p className="text-sm text-slate-600 whitespace-pre-wrap" dir="auto">{c.description}</p>}
        {c.languages?.length > 1 && <p className="text-xs text-slate-400">{t('learning.lang_note')}</p>}
        {!done && c.status !== 'cancelled' && <RemindersSwitch a={c} />}
      </div>
      {!done && c.status !== 'cancelled' && <LmsNote lms={c.lms} />}
      {c.status === 'cancelled' ? <div className="card"><EmptyState icon={XCircle} title={t('learning.removed')} /></div> : (
        <>
          {done && c.certificate_no && (
            <div className="card p-4 flex flex-wrap items-center gap-3 border-emerald-200 bg-emerald-50/60" data-testid="lrn-done">
              <Award size={22} className="text-emerald-700" aria-hidden="true" />
              <div className="flex-1 min-w-0 text-sm text-emerald-900">
                <p className="font-semibold">{t('learning.finished')}{c.score != null ? ` · ${t('learning.score', { score: c.score })}` : ''}</p>
                <p>{c.valid_until ? t('learning.valid_until', { day: day(c.valid_until) }) : t('learning.no_expiry')} · {c.certificate_no}</p>
              </div>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0" data-testid="lrn-download"
                onClick={async () => { const e = await downloadCertificate(c, lang); if (e) toast.error(e) }}>
                <Download size={14} aria-hidden="true" /> {t('learning.download')}
              </button>
            </div>
          )}
          {steps > 0 && (
            <div className="card p-4 space-y-4">
              <p className="text-xs font-semibold text-slate-500" aria-live="polite">{t('learning.step', { n: step + 1, total: steps })}</p>
              {step < content.length ? <ItemView it={it} lang={lang} /> : <Quiz c={c} onDone={refresh} />}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={step === 0} onClick={() => setStep(step - 1)}>
                  <ChevronLeft size={14} className="rtl:rotate-180" aria-hidden="true" /> {t('learning.prev')}
                </button>
                {step < content.length && (
                  <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={next} disabled={seen.isPending} data-testid="lrn-next">
                    {step === steps - 1 ? t('learning.mark_read') : t('learning.next')} <ChevronRight size={14} className="rtl:rotate-180" aria-hidden="true" />
                  </button>
                )}
              </div>
            </div>
          )}
          {!c.has_quiz && !done && !c.lms && <p className="text-xs text-slate-500" data-testid={c.hr_marks ? 'learning-hr-marks' : undefined}>{t(c.hr_marks ? 'learning.hr_marks' : 'learning.no_quiz_done')}</p>}
        </>
      )}
    </div>
  )
}
