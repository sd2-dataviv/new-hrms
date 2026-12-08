import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeft, Lock, Eye, Send, Loader2, CheckCircle2, AlertTriangle, Info, CalendarClock } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { fieldErrors, errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FormError } from '../components/expenseCommon'
import { ChoiceList, EnpsScale, LikertScale, dayText, pickText, useSurveyRefresh, useSurveyT } from '../components/surveyCommon'
import { useI18n } from '../i18n'

/* Phase 16 A: answering one survey (/surveys/:id), on a phone, in the person's language (each text falls back to
 * English). The top says whether it is anonymous or named. Required questions are checked here and by the server; after
 * a failed send the first unanswered one gets the focus. One send only: answers can't be changed afterwards. */

const MAX_TEXT = 2000
const empty = (v) => v == null || v === '' || (Array.isArray(v) && v.length === 0)

function Banner({ anonymous, st }) {
  return anonymous ? (
    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 flex items-start gap-2 text-sm text-emerald-900" data-testid="sa-anon">
      <Lock size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> <span>{st('anon_banner')}</span>
    </div>
  ) : (
    <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 flex items-start gap-2 text-sm text-amber-900 font-medium" data-testid="sa-named">
      <Eye size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> <span>{st('named_banner')}</span>
    </div>
  )
}

function Question({ q, n, value, onChange, error, disabled, lang, st }) {
  const id = `sq-${q.id}`
  const text = pickText(q.texts || q.text, lang)
  const left = MAX_TEXT - String(value || '').length
  return (
    <fieldset className={`card p-4 space-y-3 min-w-0 ${error ? 'border-red-300 ring-1 ring-red-200' : ''}`} data-testid={`sa-q-${q.id}`}>
      <legend className="sr-only">{text}</legend>
      <div className="flex items-start gap-2">
        <span className="h-6 min-w-6 px-1 rounded-full bg-slate-100 text-xs font-semibold text-slate-600 flex items-center justify-center shrink-0 tabular-nums" aria-hidden="true">{n}</span>
        <p className="font-medium text-slate-900 break-words min-w-0 flex-1" dir="auto" id={`${id}-label`}>
          {text}
          <span className={`ms-2 text-[11px] font-normal ${q.required ? 'text-red-700' : 'text-slate-500'}`}>
            {q.required ? `* ${st('required')}` : st('optional')}
          </span>
        </p>
      </div>
      {q.kind === 'rating' && <LikertScale id={id} name={text} value={value} onChange={onChange} disabled={disabled} error={error} />}
      {q.kind === 'enps' && <EnpsScale id={id} name={text} value={value} onChange={onChange} disabled={disabled} error={error} />}
      {(q.kind === 'single' || q.kind === 'multi') && (
        <>
          <p className="text-xs text-slate-500">{q.kind === 'multi' ? st('choose_any') : st('choose_one')}</p>
          <ChoiceList id={id} name={text} options={q.options} value={value} onChange={onChange} multi={q.kind === 'multi'}
            disabled={disabled} error={error} lang={lang} />
        </>
      )}
      {q.kind === 'text' && (
        <div>
          <textarea id={id} className="input min-h-24 w-full" rows={4} maxLength={MAX_TEXT} dir="auto" value={value || ''} disabled={disabled}
            aria-labelledby={`${id}-label`} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined}
            placeholder={q.required ? st('type_here_req') : st('type_here')} onChange={(e) => onChange(e.target.value)} data-testid={id} />
          {left < 200 && <p className="text-[11px] text-slate-500 text-end">{st('chars_left', { n: left })}</p>}
        </div>
      )}
      {error && (
        <p id={`${id}-error`} role="alert" className="text-sm text-red-700 flex items-center gap-1.5">
          <AlertTriangle size={14} aria-hidden="true" /> {error}
        </p>
      )}
    </fieldset>
  )
}

function Done({ title, text, sub, tone = 'emerald', testid, st }) {
  const Icon = tone === 'emerald' ? CheckCircle2 : Info
  return (
    <div className={`card p-6 text-center space-y-2 ${tone === 'emerald' ? 'border-emerald-200' : ''}`} data-testid={testid}>
      <Icon size={32} className={`mx-auto ${tone === 'emerald' ? 'text-emerald-600' : 'text-slate-400'}`} aria-hidden="true" />
      <p className="font-semibold text-slate-900" dir="auto">{title}</p>
      <p className="text-sm text-slate-700">{text}</p>
      {sub && <p className="text-xs text-slate-500">{sub}</p>}
      <Link to="/surveys" className="btn-secondary min-h-11 sm:min-h-0 inline-flex mt-2">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> {st('back')}
      </Link>
    </div>
  )
}

export default function SurveyAnswer() {
  const { id } = useParams()
  const { st, lang } = useSurveyT()
  const { locale } = useI18n()
  const refresh = useSurveyRefresh()
  const q = useQuery({ queryKey: ['survey', id], queryFn: () => api.get(`/api/surveys/${id}`).then((r) => r.data) })
  const [answers, setAnswers] = useState({})
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [sent, setSent] = useState(false)
  const s = q.data

  const focusFirstError = (errs) => {
    setTimeout(() => {
      const first = (s?.questions || []).find((x) => errs[x.id])
      const el = first && document.getElementById(`sq-${first.id}`)
      if (el) { el.focus(); el.scrollIntoView?.({ block: 'center', behavior: 'smooth' }) }
    }, 0)
  }
  const send = useMutation({
    // only this survey's questions, and only the ones answered
    mutationFn: () => api.post(`/api/surveys/${id}/answer`, {
      answers: Object.fromEntries(s.questions.filter((x) => !empty(answers[x.id])).map((x) => [x.id, answers[x.id]])),
    }).then((r) => r.data),
    onSuccess: () => { setSent(true); refresh(); window.scrollTo?.({ top: 0, behavior: 'smooth' }) },
    onError: (e) => {
      const fe = fieldErrors(e)
      const errs = {}
      for (const [k, v] of Object.entries(fe)) {
        const m = k.match(/^answers\.(\d+)$/)
        if (m) errs[m[1]] = v === 'Please answer this question' ? st('answer_this') : v
      }
      if (Object.keys(errs).length) {
        setErrors(errs)
        setFormError(st('fix_above'))
        focusFirstError(errs)
      } else {
        const text = errorText(e, st('could_not'))
        setFormError(text)
        if (e?.response?.status === 409) q.refetch()
      }
      toast.error(st('could_not'))
    },
  })

  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load this survey" />

  const set = (qid) => (v) => {
    setAnswers((a) => ({ ...a, [qid]: v }))
    setErrors((x) => (x[qid] ? { ...x, [qid]: undefined } : x))
  }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    for (const x of s.questions) if (x.required && empty(answers[x.id])) errs[x.id] = st('answer_this')
    if (Object.keys(errs).length) {
      setErrors(errs)
      setFormError(st('fix_above'))
      focusFirstError(errs)
      return
    }
    if (!s.questions.some((x) => !empty(answers[x.id]))) { setFormError(st('answer_one')); return }
    setFormError('')
    send.mutate()
  }
  const done = s.questions.filter((x) => !empty(answers[x.id])).length
  const header = (
    <div className="space-y-3">
      <Link to="/surveys" className="inline-flex items-center gap-1 min-h-11 sm:min-h-0 text-sm text-slate-500 hover:text-slate-800">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> {st('back')}
      </Link>
      <div>
        <h1 className="page-title break-words" dir="auto" data-testid="sa-title">{s.title}</h1>
        {s.status === 'open' && s.closes_on && (
          <p className="text-sm text-slate-500 mt-0.5 flex items-center gap-1">
            <CalendarClock size={14} aria-hidden="true" /> {st('closes', { day: dayText(s.closes_on, locale) })}
          </p>
        )}
      </div>
      <Banner anonymous={s.anonymous} st={st} />
    </div>
  )

  if (sent) {
    return (
      <div className="space-y-4 max-w-2xl">{header}
        <Done title={s.title} text={st('thanks')} sub={s.anonymous ? st('thanks_anon') : null} testid="sa-thanks" st={st} />
      </div>
    )
  }
  if (s.answered) return <div className="space-y-4 max-w-2xl">{header}<Done title={s.title} text={st('already')} tone="slate" testid="sa-already" st={st} /></div>
  if (!s.can_answer && !s.preview) {
    return (
      <div className="space-y-4 max-w-2xl">{header}
        <Done title={s.title} text={s.status === 'closed' || s.status === 'open' ? st('closed_note') : st('not_open')} tone="slate" testid="sa-closed" st={st} />
      </div>
    )
  }
  const intro = pickText(s.intros, lang)
  return (
    <form className="space-y-4 max-w-2xl pb-6" noValidate onSubmit={submit} data-testid="sa-form">
      {header}
      {s.preview && (
        <p className="rounded-lg bg-slate-100 p-3 text-sm text-slate-700 flex items-start gap-2" data-testid="sa-preview">
          <Info size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> {st('preview')}
        </p>
      )}
      {intro && <p className="text-sm text-slate-700 whitespace-pre-line break-words" dir="auto">{intro}</p>}
      {s.questions.map((x, i) => (
        <Question key={x.id} q={x} n={i + 1} value={answers[x.id]} onChange={set(x.id)} error={errors[x.id]}
          disabled={send.isPending || s.preview} lang={lang} st={st} />
      ))}
      <div className="pt-1 space-y-2">
        <FormError text={formError} testid="sa-error" />
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-xs text-slate-500 me-auto tabular-nums" data-testid="sa-progress">{st('progress', { a: done, n: s.questions.length })}</span>
          <button type="submit" className="btn-primary min-h-11 w-full sm:w-auto justify-center" disabled={send.isPending || s.preview} data-testid="sa-submit">
            {send.isPending ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Send size={16} className="rtl:rotate-180" aria-hidden="true" />}
            {send.isPending ? st('sending') : st('submit')}
          </button>
        </div>
      </div>
    </form>
  )
}
