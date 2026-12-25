import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, ClipboardList, Loader2, Plus, Trash2 } from 'lucide-react'
import api from '../services/api'
import { fieldErrors } from '../services/errors'
import { formatProblem } from '../services/validate'
import LoadError from '../components/LoadError'
import { PUBLIC, Problem, isGone, sayError, statusOf, useLongDate } from '../components/linkCommon'
import { INTERVIEW_API, Loading, Notice, Shell, useServerLang, useUrlLang } from '../components/careersCommon'
import { useI18n } from '../i18n'

/* §70 (REC-07): the candidate's application form before the interview (/interview-form/:token). No sign-in.
 *   GET  /api/public/interview/form/{token}?lang   their details (filled from the resume) and what they sent before
 *   POST /api/public/interview/form/{token}?lang   {city, email, education, employers, references, declaration, typed_name} */

const LISTS = {
  education: { keys: ['degree', 'institute', 'year'], max: 10 },
  employers: { keys: ['name', 'title', 'from', 'to'], max: 15 },
  references: { keys: ['name', 'relation', 'phone'], max: 3 },
}
const blank = (list) => Object.fromEntries(LISTS[list].keys.map((k) => [k, '']))
const rowsOf = (list, raw) => (raw || []).filter((r) => r && typeof r === 'object').slice(0, LISTS[list].max)
  .map((r) => Object.fromEntries(LISTS[list].keys.map((k) => [k, String(r[k] ?? '')])))
const filled = (list, rows) => rows.map((r) => Object.fromEntries(LISTS[list].keys.map((k) => [k, r[k].trim()]))).filter((r) => Object.values(r).some(Boolean))

function linkProblem(t, e) {
  return statusOf(e) === 410 ? t('careers.linkExpired') : t('careers.linkBad')
}

function Msg({ id, text }) {
  if (!text) return null
  return <p id={id} className="text-base text-red-700 mt-1" role="alert">{text}</p>
}

const LABEL = {
  degree: 'careers.formDegree', institute: 'careers.formInstitute', year: 'careers.formYear', name: 'careers.formEmployer', title: 'careers.formJobTitle',
  from: 'careers.formFrom', to: 'careers.formTo',
}
const REF_LABEL = { name: 'careers.formRefName', relation: 'careers.formRefRelation', phone: 'careers.formRefPhone' }

// one list (education, past jobs, references): rows of small fields, add and remove
function ListSection({ list, title, hint, addLabel, rows, setRows, error }) {
  const { t } = useI18n()
  const labels = list === 'references' ? REF_LABEL : LABEL
  const wide = (k) => ['institute', 'name', 'title', 'relation'].includes(k)
  return (
    <fieldset className="space-y-3" data-testid={`form-${list}`}>
      <legend className="text-lg font-semibold">{title}</legend>
      {hint && <p className="text-base text-slate-600">{hint}</p>}
      {rows.map((r, i) => (
        <div key={i} className="rounded-lg border border-slate-200 bg-white p-3 space-y-3" data-testid={`form-${list}-${i}`}>
          <div className="grid gap-3 sm:grid-cols-2">
            {LISTS[list].keys.map((k) => {
              const id = `form-${list}-${i}-${k}`
              return (
                <div key={k} className={wide(k) && list !== 'references' ? 'sm:col-span-2' : ''}>
                  <label htmlFor={id} className="block text-base font-medium mb-1">{t(labels[k])}</label>
                  <input id={id} className="input min-h-12 text-base" maxLength={120} value={r[k]}
                    dir={k === 'phone' || k === 'year' ? 'ltr' : 'auto'} type={k === 'phone' ? 'tel' : 'text'}
                    inputMode={k === 'phone' ? 'tel' : k === 'year' ? 'numeric' : undefined} autoComplete="off"
                    onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)))} />
                </div>
              )
            })}
          </div>
          <button type="button" className="btn-secondary min-h-11 text-base text-red-700" onClick={() => setRows(rows.filter((_, j) => j !== i))}
            aria-label={t('careers.formRemoveRow', { n: i + 1 })}><Trash2 size={16} aria-hidden="true" /> {t('careers.formRemove')}</button>
        </div>
      ))}
      <Msg id={`form-${list}-msg`} text={error} />
      {rows.length < LISTS[list].max && (
        <button type="button" className="btn-secondary w-full sm:w-auto min-h-12 text-base justify-center" onClick={() => setRows([...rows, blank(list)])} data-testid={`form-${list}-add`}>
          <Plus size={18} aria-hidden="true" /> {addLabel}
        </button>
      )}
    </fieldset>
  )
}

function FormBody({ d, base, onGone, onSaved }) {
  const { t, lang } = useI18n()
  const longDate = useLongDate()
  const [city, setCity] = useState(d.city || '')
  const [email, setEmail] = useState(d.email || '')
  const [education, setEducation] = useState(() => rowsOf('education', d.education))
  const [employers, setEmployers] = useState(() => rowsOf('employers', d.employers))
  const [references, setReferences] = useState(() => {
    const r = rowsOf('references', d.references)
    return r.length ? r : [blank('references'), blank('references')]
  })
  const [declared, setDeclared] = useState(false)
  const [typed, setTyped] = useState(d.typed_name || '')
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.post(base, {
      city: city.trim() || null, email: email.trim() || null, education: filled('education', education), employers: filled('employers', employers),
      references: filled('references', references), declaration: declared, typed_name: typed.trim(),
    }, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    onSuccess: (r) => { setErrs({}); setFormErr(''); onSaved(r.saved_at); try { window.scrollTo({ top: 0, behavior: 'smooth' }) } catch { /* old browsers */ } },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (!Object.keys(fe).length && isGone(e)) { onGone(linkProblem(t, e)); return }
      const next = {
        ...(fe.declaration ? { declaration: t('careers.formNeedDeclaration') } : {}),
        ...(fe.typed_name ? { typed_name: t('careers.formNeedName') } : {}),
        ...(fe.email ? { email: formatProblem(email, 'email') || fe.email } : {}),
      }
      setErrs(next)
      setFormErr(Object.keys(next).length ? '' : statusOf(e) === 409 ? t('careers.appClosed') : sayError(e, t('careers.errForm')))
      focusFirst(next)
    },
  })
  const focusFirst = (e) => {
    const first = ['email', 'declaration', 'typed_name'].find((k) => e[k])
    if (first) setTimeout(() => document.getElementById(`form-${first.replace('_', '-')}`)?.focus(), 0)
  }
  const submit = (e) => {
    e.preventDefault()
    const next = {}
    if (email.trim() && formatProblem(email, 'email')) next.email = formatProblem(email, 'email')
    if (!declared) next.declaration = t('careers.formNeedDeclaration')
    if (typed.trim().length < 2) next.typed_name = t('careers.formNeedName')
    setErrs(next)
    setFormErr('')
    if (Object.keys(next).length) { focusFirst(next); return }
    save.mutate()
  }
  const inv = (k) => (errs[k] ? { 'aria-invalid': true, 'aria-describedby': `form-${k.replace('_', '-')}-msg` } : {})
  return (
    <form className="space-y-6" onSubmit={submit} noValidate data-testid="application-form">
      <section className="card p-5 space-y-4" aria-labelledby="form-contact-title">
        <h2 id="form-contact-title" className="text-lg font-semibold">{t('careers.formContact')}</h2>
        {d.phone && (
          <div>
            <p className="block text-base font-medium mb-1">{t('careers.phone')}</p>
            <p className="text-base text-slate-800" dir="ltr">{d.phone}</p>
          </div>
        )}
        <div>
          <label htmlFor="form-city" className="block text-base font-medium mb-1">{t('careers.formCity')}</label>
          <input id="form-city" className="input min-h-12 text-base" maxLength={100} autoComplete="address-level2" dir="auto" value={city} onChange={(e) => setCity(e.target.value)} />
        </div>
        <div>
          <label htmlFor="form-email" className="block text-base font-medium mb-1">{t('careers.email')}</label>
          <input id="form-email" type="email" inputMode="email" autoComplete="email" className="input min-h-12 text-base" dir="ltr" maxLength={120} value={email}
            onChange={(e) => { setEmail(e.target.value); if (errs.email) setErrs((x) => ({ ...x, email: '' })) }} {...inv('email')} />
          <Msg id="form-email-msg" text={errs.email} />
        </div>
      </section>
      <div className="card p-5 space-y-6">
        <ListSection list="education" title={t('careers.formEducation')} addLabel={t('careers.formAddEducation')} rows={education} setRows={setEducation} />
        <ListSection list="employers" title={t('careers.formEmployers')} addLabel={t('careers.formAddEmployer')} rows={employers} setRows={setEmployers} />
        <ListSection list="references" title={t('careers.formReferences')} hint={t('careers.formReferencesHint')} addLabel={t('careers.formAddReference')}
          rows={references} setRows={setReferences} />
      </div>
      <section className="card p-5 space-y-4 bg-slate-50" aria-labelledby="form-sign-title">
        <h2 id="form-sign-title" className="text-lg font-semibold">{t('careers.formSignTitle')}</h2>
        <label htmlFor="form-declaration" className="flex items-start gap-3 min-h-11 cursor-pointer">
          <input id="form-declaration" type="checkbox" className="mt-1 h-6 w-6 shrink-0 rounded border-slate-300" checked={declared}
            onChange={(e) => { setDeclared(e.target.checked); if (errs.declaration) setErrs((x) => ({ ...x, declaration: '' })) }} {...inv('declaration')} data-testid="form-declaration" />
          <span className="text-base">{t('careers.formDeclaration')}</span>
        </label>
        <Msg id="form-declaration-msg" text={errs.declaration} />
        <div>
          <label htmlFor="form-typed-name" className="block text-base font-medium mb-1">{t('careers.formSign')} <span className="text-red-700" aria-hidden="true">*</span></label>
          <input id="form-typed-name" className="input min-h-12 text-base" maxLength={120} autoComplete="name" dir="auto" value={typed}
            onChange={(e) => { setTyped(e.target.value); if (errs.typed_name) setErrs((x) => ({ ...x, typed_name: '' })) }} {...inv('typed_name')} data-testid="form-typed-name" />
          <Msg id="form-typed-name-msg" text={errs.typed_name} />
        </div>
        <Problem text={formErr} testid="form-error" />
        <button type="submit" className="btn-primary w-full min-h-12 text-base justify-center" disabled={save.isPending} data-testid="form-submit">
          {save.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
          {save.isPending ? t('careers.submitting') : t('careers.formSubmit')}
        </button>
        {d.submitted_at && <p className="text-base text-slate-600" data-testid="form-sent-on">{t('careers.formSentOn', { date: longDate(d.submitted_at) })}</p>}
      </section>
    </form>
  )
}

export default function ApplicationForm() {
  const { token = '' } = useParams()
  const { t, lang } = useI18n()
  const qc = useQueryClient()
  const urlLang = useUrlLang()
  const [qlang, setQlang] = useState(urlLang)
  const [gone, setGone] = useState('')
  const [saved, setSaved] = useState(false)
  const base = `${INTERVIEW_API}/form/${encodeURIComponent(token)}`
  const q = useQuery({
    queryKey: ['interview-form', token, qlang],
    queryFn: () => api.get(base, { ...PUBLIC, params: qlang ? { lang: qlang } : {} }).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    placeholderData: (prev) => prev,
  })
  const d = q.data
  useServerLang(d?.language, urlLang)
  useEffect(() => {
    if (d && lang !== (qlang || d.language)) setQlang(lang)
  }, [lang, d]) // eslint-disable-line react-hooks/exhaustive-deps

  let body
  if (gone) body = <Notice title={gone} testid="form-link-error" />
  else if (q.isLoading) body = <Loading />
  else if (q.isError) {
    body = isGone(q.error) ? <Notice title={linkProblem(t, q.error)} testid="form-link-error" />
      : <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('careers.errLoad')} />
  } else if (d.closed) {
    body = <Notice title={t('careers.appClosed')} testid="form-closed" />
  } else {
    body = (
      <div className="space-y-4" data-testid="form-page">
        <section className="card p-5 space-y-2" aria-labelledby="form-title">
          <h1 id="form-title" className="text-xl font-semibold flex items-center gap-2"><ClipboardList size={22} className="text-brand-600" aria-hidden="true" /> {t('careers.formTitle')}</h1>
          <p className="text-base break-words" dir="auto">{t('careers.formHello', { name: (d.name || '').split(' ')[0], job: d.job })}</p>
          <p className="text-base text-slate-600">{t('careers.formWhy')}</p>
        </section>
        {saved && (
          <p className="card p-4 flex items-start gap-2 text-base border-emerald-200 bg-emerald-50/60 text-emerald-900" role="status" data-testid="form-saved">
            <CheckCircle2 size={20} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{t('careers.formSaved')}</span>
          </p>
        )}
        <FormBody key={d.submitted_at || 'new'} d={d} base={base} onGone={setGone}
          onSaved={() => { setSaved(true); qc.invalidateQueries({ queryKey: ['interview-form', token] }) }} />
      </div>
    )
  }
  return <Shell title={t('careers.formTitle')}>{body}</Shell>
}
