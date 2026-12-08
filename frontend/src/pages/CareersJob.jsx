import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeft, CheckCircle2, FileUp, Loader2, Trash2 } from 'lucide-react'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import LoadError from '../components/LoadError'
import { PUBLIC, Problem, WithNumber, clock, sayError, statusOf } from '../components/linkCommon'
import { CAREERS_API, JobFacts, Loading, Notice, RESUME_EXT, RESUME_MAX_MB, Shell, isMissing, useCareersHome, useKeepQuery, useUrlLang } from '../components/careersCommon'
import MeeraChat from '../components/MeeraChat'
import { useI18n } from '../i18n'
import { formatProblem } from '../services/validate'

/* Roadmap 29 D: one job (/careers/:entityId/jobs/:code) and its apply form. No sign-in.
 *   GET  /api/public/careers/{entity}/jobs/{code}?lang   the job, its questions and the JSON-LD (Google for Jobs)
 *   POST /api/public/careers/{entity}/otp {phone, lang, name}   a code to the phone (when the company needs one)
 *   POST /api/public/careers/{entity}/otp/check {phone, code, lang}   a wrong code shows as soon as 6 digits are typed
 *   POST /api/public/careers/{entity}/apply (multipart)  -> {outcome, message, status_token}
 * ?src=naukri on the link is passed through as the source. */

const DIAL = { IN: '+91', AE: '+971', SA: '+966', QA: '+974', OM: '+968', KW: '+965', BH: '+973' }

// schema.org JobPosting in <head> while the page is open
function useJsonLd(data) {
  useEffect(() => {
    if (!data) return undefined
    const s = document.createElement('script')
    s.type = 'application/ld+json'
    s.setAttribute('data-careers-jsonld', '')
    s.text = JSON.stringify(data)
    document.head.appendChild(s)
    return () => s.remove()
  }, [data])
}

function useTitle(title) {
  useEffect(() => {
    if (!title) return undefined
    const old = document.title
    document.title = title
    return () => { document.title = old }
  }, [title])
}

function Msg({ id, text }) {
  if (!text) return null
  return <p id={id} className="text-base text-red-700 mt-1" role="alert">{text}</p>
}

function Question({ q, value, error, onChange }) {
  const { t } = useI18n()
  const id = `apply-q-${q.id}`
  const describedBy = error ? `${id}-msg` : undefined
  const legend = (
    <>
      <span dir="auto">{q.text}</span>
      {q.required && <span className="text-red-700"> *<span className="sr-only"> ({t('careers.requiredMark')})</span></span>}
    </>
  )
  if (q.kind === 'yes_no' || q.kind === 'choice') {
    const opts = q.kind === 'yes_no' ? [{ value: 'yes', label: t('careers.yes') }, { value: 'no', label: t('careers.no') }] : q.options || []
    return (
      <fieldset id={id} aria-describedby={describedBy} aria-invalid={error ? true : undefined} tabIndex={-1}>
        <legend className="text-base font-medium mb-2">{legend}</legend>
        <div className={q.kind === 'yes_no' ? 'grid grid-cols-2 gap-2' : 'space-y-2'}>
          {opts.map((o) => (
            <label key={o.value} className={`flex items-center gap-3 rounded-lg border px-4 min-h-12 cursor-pointer ${value === o.value ? 'border-brand-500 bg-brand-50' : 'border-slate-300 bg-white'}`}>
              <input type="radio" name={id} value={o.value} checked={value === o.value} onChange={() => onChange(o.value)} className="h-5 w-5 shrink-0" />
              <span className="text-base" dir="auto">{o.label}</span>
            </label>
          ))}
        </div>
        <Msg id={`${id}-msg`} text={error} />
      </fieldset>
    )
  }
  return (
    <div>
      <label htmlFor={id} className="block text-base font-medium mb-2">{legend}</label>
      {q.kind === 'number' ? (
        <input id={id} className="input min-h-12 text-base" inputMode="decimal" value={value || ''} maxLength={20}
          onChange={(e) => onChange(e.target.value)} aria-invalid={error ? true : undefined} aria-describedby={describedBy} />
      ) : (
        <textarea id={id} className="input text-base" rows={2} maxLength={500} dir="auto" value={value || ''}
          onChange={(e) => onChange(e.target.value)} aria-invalid={error ? true : undefined} aria-describedby={describedBy} />
      )}
      <Msg id={`${id}-msg`} text={error} />
    </div>
  )
}

function Success({ entityId, result }) {
  const { t } = useI18n()
  const keep = useKeepQuery()
  const outcome = t(`careers.outcome_${result.outcome}`)
  return (
    <div className="card p-5 space-y-4 border-emerald-200 bg-emerald-50/60" role="status" data-testid="apply-success">
      <p className="flex items-center gap-2 text-xl font-semibold text-emerald-800">
        <CheckCircle2 size={24} aria-hidden="true" /> {t('careers.successTitle')}
      </p>
      {result.message && <p className="text-base leading-relaxed" dir="auto">{result.message}</p>}
      {!outcome.startsWith('careers.') && <p className="text-base leading-relaxed" data-testid="apply-outcome">{outcome}</p>}
      {result.status_token && (
        <div className="space-y-1">
          <Link to={`/careers/link/${encodeURIComponent(result.status_token)}`} className="btn-primary w-full min-h-12 text-base justify-center" data-testid="apply-status-link">
            {t('careers.statusLink')}
          </Link>
          <p className="text-sm text-slate-600">{t('careers.statusLinkHint')}</p>
        </div>
      )}
      <Link to={keep(`/careers/${entityId}`)} className="btn-secondary w-full min-h-12 text-base justify-center">{t('careers.moreJobs')}</Link>
    </div>
  )
}

function ApplyForm({ entityId, job, home, src, onDone, onClosed }) {
  const { t, lang } = useI18n()
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [email, setEmail] = useState('')
  const [answers, setAnswers] = useState({})
  const [pay, setPay] = useState('')
  const [file, setFile] = useState(null)
  const [consent, setConsent] = useState(false)
  const [pool, setPool] = useState(false)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [sentTo, setSentTo] = useState('')
  const [wait, setWait] = useState(0)
  const [skip, setSkip] = useState(false)
  const [otpErr, setOtpErr] = useState('')
  const [codeOk, setCodeOk] = useState(false)
  const fileRef = useRef(null)
  const questions = job.questions || []
  const needCode = !!home.otp_required && !skip
  const dial = DIAL[home.country]
  const months = home.retention_months || {}

  useEffect(() => {
    if (wait <= 0) return undefined
    const h = setInterval(() => setWait((w) => (w > 1 ? w - 1 : 0)), 1000)
    return () => clearInterval(h)
  }, [wait > 0]) // eslint-disable-line react-hooks/exhaustive-deps

  const clearErr = (k) => { if (errs[k]) setErrs((e) => ({ ...e, [k]: '' })) }
  const focusFirst = (e) => {
    const order = ['name', 'phone', 'code', 'email', ...questions.map((q) => `answers.${q.id}`), 'expected_pay', 'resume', 'consent']
    const first = order.find((k) => e[k])
    const id = first && (first.startsWith('answers.') ? `apply-q-${first.slice(8)}` : `apply-${first.replace('_', '-')}`)
    if (id) setTimeout(() => document.getElementById(id)?.focus(), 0)
  }

  const check = useMutation({
    mutationFn: (c) => api.post(`${CAREERS_API}/${encodeURIComponent(entityId)}/otp/check`, { phone: phone.trim(), code: c, lang }, PUBLIC).then((r) => r.data),
    onSuccess: (d) => {
      if (d && d.otp_required === false) { setSkip(true); return }
      setCodeOk(true)
      clearErr('code')
    },
    onError: (e) => {
      setCodeOk(false)
      const fe = fieldErrors(e)
      if (fe.phone) { setErrs((x) => ({ ...x, phone: fe.phone })); return }
      setErrs((x) => ({ ...x, code: fe.code || sayError(e, t('careers.errAction')) }))
    },
  })
  const typeCode = (raw) => {
    const c = raw.replace(/\D/g, '').slice(0, 6)
    setCode(c)
    setCodeOk(false)
    clearErr('code')
    if (c.length === 6 && !check.isPending) check.mutate(c)
  }

  const otp = useMutation({
    mutationFn: () => api.post(`${CAREERS_API}/${encodeURIComponent(entityId)}/otp`, { phone: phone.trim(), lang, name: name.trim() || null }, PUBLIC).then((r) => r.data),
    onSuccess: (d) => {
      setOtpErr('')
      clearErr('phone')
      clearErr('code')
      if (d && d.otp_required === false) { setSkip(true); return }
      setSentTo(d?.sent_to || phone.trim())
      setWait(Number(d?.resend_in) || 60)
      setTimeout(() => document.getElementById('apply-code')?.focus(), 0)
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.phone) { setErrs((x) => ({ ...x, phone: fe.phone })); setOtpErr(''); document.getElementById('apply-phone')?.focus(); return }
      setOtpErr(sayError(e, t('careers.errAction')))
    },
  })

  const apply = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('name', name.trim())
      fd.append('phone', phone.trim())
      if (needCode) fd.append('code', code.trim())
      if (email.trim()) fd.append('email', email.trim())
      fd.append('vacancy', job.code)
      const given = Object.fromEntries(Object.entries(answers).filter(([, v]) => v !== '' && v != null))
      fd.append('answers', JSON.stringify(given))
      fd.append('consent', 'true')
      fd.append('pool_consent', pool ? 'true' : 'false')
      fd.append('language', lang)
      if (src) fd.append('src', src.slice(0, 150))
      if (pay.trim()) fd.append('expected_pay', pay.trim().replace(/[,\s]/g, ''))
      if (file) fd.append('resume', file)
      return api.post(`${CAREERS_API}/${encodeURIComponent(entityId)}/apply`, fd, PUBLIC).then((r) => r.data)
    },
    onSuccess: (d) => onDone(d),
    onError: (e) => {
      const s = statusOf(e)
      const fe = fieldErrors(e)
      if (Object.keys(fe).length) {
        setErrs(fe)
        setFormErr(t('careers.fixErrors'))
        focusFirst(fe)
        return
      }
      if (s === 404) { onClosed(); return }
      setFormErr(s === 429 ? sayError(e, t('careers.errApply')) : errorText(e, t('careers.errApply')))
    },
  })

  const pickFile = (f) => {
    clearErr('resume')
    if (!f) { setFile(null); return }
    const ext = (f.name.match(/\.[^.]+$/)?.[0] || '').toLowerCase()
    if (!RESUME_EXT.includes(ext)) { setErrs((x) => ({ ...x, resume: t('careers.resumeType') })); if (fileRef.current) fileRef.current.value = ''; return }
    if (f.size > RESUME_MAX_MB * 1024 * 1024) { setErrs((x) => ({ ...x, resume: t('careers.resumeBig', { mb: RESUME_MAX_MB }) })); if (fileRef.current) fileRef.current.value = ''; return }
    setFile(f)
  }

  const submit = (ev) => {
    ev.preventDefault()
    if (apply.isPending) return
    const e = {}
    if (name.trim().length < 2) e.name = t('careers.answerThis')
    if ((phone.match(/\d/g) || []).length < 6) e.phone = t('careers.answerThis')
    else if (formatProblem(phone, 'phone')) e.phone = formatProblem(phone, 'phone')
    if (needCode && !e.phone) {
      if (!sentTo) e.code = t('careers.needCode')
      else if (!/^\d{6}$/.test(code.trim())) e.code = t('careers.codeLength')
    }
    for (const q of questions) {
      const v = answers[q.id]
      const empty = v == null || String(v).trim() === ''
      if (q.required && empty) e[`answers.${q.id}`] = t('careers.answerThis')
      else if (!empty && q.kind === 'number' && !/\d/.test(String(v))) e[`answers.${q.id}`] = t('careers.numberOnly')
    }
    if (formatProblem(email, 'email')) e.email = formatProblem(email, 'email')
    if (pay.trim() && !/^\d[\d,\s]*(\.\d+)?$/.test(pay.trim())) e.expected_pay = t('careers.numberOnly')
    if (!consent) e.consent = t('careers.consentNeeded')
    setErrs(e)
    if (Object.keys(e).length) { setFormErr(t('careers.fixErrors')); focusFirst(e); return }
    setFormErr('')
    apply.mutate()
  }

  const inv = (k) => (errs[k] ? { 'aria-invalid': true, 'aria-describedby': `apply-${k.replace('_', '-')}-msg` } : {})
  return (
    <form id="apply" className="card p-5 space-y-5 scroll-mt-4" onSubmit={submit} noValidate data-testid="job-apply-form" aria-labelledby="apply-title">
      <h2 id="apply-title" className="text-xl font-semibold">{t('careers.applyTitle')}</h2>

      <div>
        <label htmlFor="apply-name" className="block text-base font-medium mb-2">{t('careers.name')} <span className="text-red-700" aria-hidden="true">*</span></label>
        <input id="apply-name" className="input min-h-12 text-base" autoComplete="name" maxLength={120} dir="auto" value={name}
          onChange={(e) => { setName(e.target.value); clearErr('name') }} {...inv('name')} data-testid="apply-name" />
        <Msg id="apply-name-msg" text={errs.name} />
      </div>

      <div className="space-y-2">
        <label htmlFor="apply-phone" className="block text-base font-medium">{t('careers.phone')} <span className="text-red-700" aria-hidden="true">*</span></label>
        <p id="apply-phone-hint" className="text-sm text-slate-600">{dial ? t('careers.phoneHint', { code: dial }) : t('careers.phoneHintPlain')}</p>
        <div className="flex flex-col sm:flex-row gap-2">
          <input id="apply-phone" type="tel" inputMode="tel" autoComplete="tel" className="input min-h-12 text-base flex-1" dir="ltr" maxLength={25} value={phone}
            placeholder={dial ? `${dial} …` : undefined}
            onChange={(e) => { setPhone(e.target.value); clearErr('phone'); if (sentTo) { setSentTo(''); setCode(''); setCodeOk(false); setWait(0) } }}
            aria-invalid={errs.phone ? true : undefined} aria-describedby={errs.phone ? 'apply-phone-hint apply-phone-msg' : 'apply-phone-hint'} data-testid="apply-phone" />
          {needCode && (
            <button type="button" className="btn-secondary min-h-12 text-base shrink-0" data-testid="apply-send-code"
              disabled={otp.isPending || wait > 0 || (phone.match(/\d/g) || []).length < 6} onClick={() => otp.mutate()}>
              {otp.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
              {otp.isPending ? t('careers.sending') : sentTo ? t('careers.sendNewCode') : t('careers.sendCode')}
            </button>
          )}
        </div>
        <Msg id="apply-phone-msg" text={errs.phone} />
        {needCode && !sentTo && <p className="text-sm text-slate-600">{t('careers.codeWhy')}</p>}
        <Problem text={otpErr} testid="apply-otp-error" />
        {needCode && sentTo && (
          <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 space-y-2">
            <p className="text-base" role="status"><WithNumber text={t('careers.codeSent', { phone: '{phone}' })} value={sentTo} /></p>
            {wait > 0 && <p className="text-sm text-slate-600">{t('careers.resendIn', { time: clock(wait) })}</p>}
          </div>
        )}
        {needCode && (sentTo || errs.code) && (
          <div>
            <label htmlFor="apply-code" className="block text-base font-medium mb-2">{t('careers.codeLabel')}</label>
            <input id="apply-code" className="input min-h-12 text-xl tracking-[0.4em] font-mono w-48" dir="ltr" inputMode="numeric" autoComplete="one-time-code"
              maxLength={6} value={code} onChange={(e) => typeCode(e.target.value)}
              {...inv('code')} data-testid="apply-code" />
            <Msg id="apply-code-msg" text={errs.code} />
            {check.isPending && <p className="text-sm text-slate-600 mt-1" role="status">{t('careers.checkingCode')}</p>}
            {codeOk && !errs.code && <p className="text-base text-emerald-700 mt-1 flex items-center gap-1" role="status" data-testid="apply-code-ok"><CheckCircle2 size={18} aria-hidden="true" /> {t('careers.codeOk')}</p>}
          </div>
        )}
      </div>

      <div>
        <label htmlFor="apply-email" className="block text-base font-medium mb-2">{t('careers.email')}</label>
        <input id="apply-email" type="email" inputMode="email" autoComplete="email" className="input min-h-12 text-base" dir="ltr" maxLength={120} value={email}
          onChange={(e) => { setEmail(e.target.value); clearErr('email') }} {...inv('email')} />
        <Msg id="apply-email-msg" text={errs.email} />
      </div>

      {questions.length > 0 && (
        <section className="space-y-4" aria-labelledby="apply-questions-title">
          <h3 id="apply-questions-title" className="text-lg font-semibold">{t('careers.questions')}</h3>
          {questions.map((q) => (
            <Question key={q.id} q={q} value={answers[q.id]} error={errs[`answers.${q.id}`]}
              onChange={(v) => { setAnswers((a) => ({ ...a, [q.id]: v })); clearErr(`answers.${q.id}`) }} />
          ))}
          {errs.answers && <Msg id="apply-answers-msg" text={errs.answers} />}
        </section>
      )}

      <div>
        <label htmlFor="apply-expected-pay" className="block text-base font-medium mb-1">{t('careers.expectedPay')}</label>
        <p id="apply-expected-pay-hint" className="text-sm text-slate-600 mb-2">
          {job.currency && job.pay_per ? t('careers.expectedPayUnit', { currency: job.currency, per: job.pay_per }) : t('careers.expectedPayHint')}
        </p>
        <input id="apply-expected-pay" className="input min-h-12 text-base" inputMode="decimal" dir="ltr" maxLength={12} value={pay}
          onChange={(e) => { setPay(e.target.value); clearErr('expected_pay') }}
          aria-invalid={errs.expected_pay ? true : undefined}
          aria-describedby={errs.expected_pay ? 'apply-expected-pay-hint apply-expected-pay-msg' : 'apply-expected-pay-hint'} />
        <Msg id="apply-expected-pay-msg" text={errs.expected_pay} />
      </div>

      <div>
        <p className="block text-base font-medium mb-1">{t('careers.resume')}</p>
        <p id="apply-resume-hint" className="text-sm text-slate-600 mb-2">{t('careers.resumeHint', { mb: RESUME_MAX_MB })}</p>
        <input ref={fileRef} id="apply-resume" type="file" className="sr-only" accept={RESUME_EXT.join(',')}
          onChange={(e) => pickFile(e.target.files?.[0])} aria-describedby={errs.resume ? 'apply-resume-hint apply-resume-msg' : 'apply-resume-hint'} data-testid="apply-resume" />
        {file ? (
          <div className="flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 min-h-12">
            <FileUp size={18} className="shrink-0 text-slate-500" aria-hidden="true" />
            <span className="flex-1 min-w-0 truncate text-base" dir="auto">{file.name}</span>
            <button type="button" className="p-2 min-h-11 min-w-11 text-slate-600 hover:text-red-700" aria-label={t('careers.resumeRemove')}
              onClick={() => { setFile(null); if (fileRef.current) fileRef.current.value = '' }}>
              <Trash2 size={18} aria-hidden="true" />
            </button>
          </div>
        ) : (
          <label htmlFor="apply-resume" className="flex cursor-pointer items-center justify-center gap-2 rounded-lg border border-dashed border-slate-400 bg-white min-h-12 text-base font-medium text-slate-700 hover:bg-slate-50 focus-within:ring-4 focus-within:ring-brand-500/30">
            <FileUp size={18} aria-hidden="true" /> {t('careers.resumePick')}
          </label>
        )}
        <Msg id="apply-resume-msg" text={errs.resume} />
      </div>

      <section className="space-y-3 rounded-lg bg-slate-50 border border-slate-200 p-4" aria-labelledby="apply-consent-title">
        <h3 id="apply-consent-title" className="text-base font-semibold">{t('careers.consentTitle')}</h3>
        <p className="text-base text-slate-700" data-testid="apply-notice">{t('careers.consentText', { company: home.company, months: months.application ?? 6 })}</p>
        <label htmlFor="apply-consent" className="flex items-start gap-3 min-h-11 cursor-pointer">
          <input id="apply-consent" type="checkbox" className="mt-1 h-6 w-6 shrink-0 rounded border-slate-300" checked={consent}
            onChange={(e) => { setConsent(e.target.checked); clearErr('consent') }} {...inv('consent')} data-testid="apply-consent" />
          <span className="text-base font-medium">{t('careers.consentTick')}</span>
        </label>
        <Msg id="apply-consent-msg" text={errs.consent} />
        <label htmlFor="apply-pool" className="flex items-start gap-3 min-h-11 cursor-pointer">
          <input id="apply-pool" type="checkbox" className="mt-1 h-6 w-6 shrink-0 rounded border-slate-300" checked={pool}
            onChange={(e) => setPool(e.target.checked)} data-testid="apply-pool" />
          <span className="text-base">{t('careers.poolTick', { months: months.pool ?? 12 })}</span>
        </label>
      </section>

      <Problem text={formErr} testid="apply-error" />
      <button type="submit" className="btn-primary w-full min-h-14 text-lg justify-center" disabled={apply.isPending} data-testid="apply-submit">
        {apply.isPending && <Loader2 size={20} className="animate-spin" aria-hidden="true" />}
        {apply.isPending ? t('careers.submitting') : t('careers.submit')}
      </button>
    </form>
  )
}

export default function CareersJob() {
  const { entityId = '', code = '' } = useParams()
  const [params] = useSearchParams()
  const { t, lang } = useI18n()
  const keep = useKeepQuery()
  useUrlLang()
  const src = params.get('src') || ''
  const [done, setDone] = useState(null)
  const [closed, setClosed] = useState(false)
  useEffect(() => { setDone(null); setClosed(false) }, [entityId, code])
  const home = useCareersHome(entityId)
  const job = useQuery({
    queryKey: ['careers-job', entityId, code, lang],
    queryFn: () => api.get(`${CAREERS_API}/${encodeURIComponent(entityId)}/jobs/${encodeURIComponent(code)}`, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    placeholderData: (prev) => prev,
  })
  const j = job.data
  useJsonLd(closed ? null : j?.jsonld)
  useTitle(j?.title && home.data?.company ? `${j.title} · ${home.data.company}` : '')

  const h = home.data
  const back = keep(`/careers/${entityId}`)
  const title = h ? t('careers.title', { company: h.company }) : t('careers.searchLabel')
  let body
  if (home.isLoading || job.isLoading) body = <Loading />
  else if (home.isError && isMissing(home.error)) body = <Notice title={t('careers.pageMissing')} testid="careers-missing" />
  else if (closed || (job.isError && isMissing(job.error))) {
    body = (
      <Notice title={t('careers.closedTitle')} text={t('careers.closedText')} testid="job-closed">
        <Link to={back} className="btn-primary min-h-12 text-base justify-center w-full">{t('careers.seeOpenJobs')}</Link>
      </Notice>
    )
  } else if (home.isError || job.isError) {
    const e = home.error || job.error
    body = <LoadError error={e} onRetry={() => { home.refetch(); job.refetch() }} retrying={home.isFetching || job.isFetching} fallback={t('careers.errLoad')} />
  } else if (done) {
    body = <Success entityId={entityId} result={done} />
  } else {
    const facts = [j.experience_min ? t('careers.exp', { n: j.experience_min }) : '', j.education ? t('careers.education', { text: j.education }) : ''].filter(Boolean)
    body = (
      <>
        <Link to={back} className="inline-flex items-center gap-1 min-h-11 text-base text-brand-700 hover:underline">
          <ArrowLeft size={18} className="rtl:-scale-x-100" aria-hidden="true" /> {t('careers.backToJobs')}
        </Link>
        <article className="card p-5 space-y-4" data-testid="job-detail">
          <h1 className="text-2xl font-semibold break-words" dir="auto">{j.title}</h1>
          <JobFacts job={j} />
          <a href="#apply" className="btn-primary w-full min-h-12 text-base justify-center sm:w-auto" data-testid="job-apply-jump"
            onClick={(e) => { e.preventDefault(); document.getElementById('apply')?.scrollIntoView({ behavior: 'smooth' }); setTimeout(() => document.getElementById('apply-name')?.focus({ preventScroll: true }), 400) }}>
            {t('careers.applyNow')}
          </a>
          {j.pay_text && (
            <section>
              <h2 className="text-lg font-semibold">{t('careers.pay')}</h2>
              <p className="text-base" dir="auto">{j.pay_text}</p>
            </section>
          )}
          {j.description && (
            <section>
              <h2 className="text-lg font-semibold">{t('careers.about')}</h2>
              <p className="text-base whitespace-pre-line leading-relaxed" dir="auto">{j.description}</p>
            </section>
          )}
          {(facts.length > 0 || j.skills?.length > 0) && (
            <section>
              <h2 className="text-lg font-semibold">{t('careers.requirements')}</h2>
              <ul className="list-disc ps-5 text-base space-y-1">
                {facts.map((f) => <li key={f} dir="auto">{f}</li>)}
                {j.skills?.length > 0 && <li dir="auto">{t('careers.skills')}: {j.skills.join(', ')}</li>}
              </ul>
            </section>
          )}
          {j.questions?.length > 0 && (
            <section>
              <h2 className="text-lg font-semibold">{t('careers.questionsPreview')}</h2>
              <ul className="list-disc ps-5 text-base space-y-1">
                {j.questions.map((q) => <li key={q.id} dir="auto">{q.text}</li>)}
              </ul>
            </section>
          )}
        </article>
        <ApplyForm entityId={entityId} job={j} home={h} src={src}
          onDone={(d) => { setDone(d); try { window.scrollTo({ top: 0, behavior: 'smooth' }) } catch { /* old browsers */ } }}
          onClosed={() => setClosed(true)} />
      </>
    )
  }
  return (
    <Shell title={title} homeTo={back} logo={h?.logo} company={h?.company}>
      {body}
      {h && <MeeraChat entityId={entityId} name={h.assistant_name || 'Meera'} />}
    </Shell>
  )
}
