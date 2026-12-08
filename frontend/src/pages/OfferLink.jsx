import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, FileText, Loader2, XCircle } from 'lucide-react'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import LoadError from '../components/LoadError'
import LinkCodeStep, { PUBLIC, Problem, isGone, readSession, sayError, statusOf, useLongDate, usePayText, writeSession } from '../components/linkCommon'
import LetterPages from '../components/LetterPages'
import SignaturePad from '../components/SignaturePad'
import { useI18n, LanguagePicker } from '../i18n'

/* Phase 11 B: the candidate's offer, opened from a WhatsApp / SMS link on their own phone.
 * No sign-in and no app shell: a token in the address, then (when messaging is on) a 6-digit
 * code to the phone, then the letter, then "Accept" with a drawn signature and the typed full name (or "Decline").
 *   1  GET  /api/public/offer/{token}            who it is for; is a code needed
 *   2  POST .../otp, POST .../verify {code}      -> {session}, kept in sessionStorage per link
 *   3  GET  .../letter (X-Link-Session)          a summary and the page count; .../letter/pages/{i} the page images
 *   4  POST .../accept {full_name, drawing} | .../decline {reason}
 * Every call passes `__public` so no stale staff sign-in gets in the way (services/api.js).
 * The code step and the link helpers are shared with the pre-boarding link (components/linkCommon.jsx). */

const sessionKey = (token) => `offer-session:${token}`

/* ─────────────────────────────────────────────────────────────── bits */

function Shell({ children }) {
  const { t } = useI18n()
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b border-slate-200">
        <div className="max-w-xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <p className="text-lg font-semibold flex items-center gap-2 min-w-0">
            <FileText size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
            <span className="truncate">{t('offer.title')}</span>
          </p>
          <LanguagePicker compact save={false} />
        </div>
      </header>
      <main className="max-w-xl mx-auto px-4 py-5 space-y-4 text-base">{children}</main>
    </div>
  )
}

function LinkGone({ message }) {
  const { t } = useI18n()
  return (
    <div className="card p-5 space-y-2 border-amber-200 bg-amber-50/60" role="alert" data-testid="offer-link-error">
      <p className="flex items-start gap-2 text-lg font-medium text-amber-900">
        <AlertTriangle size={20} className="mt-1 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{message}</span>
      </p>
      <p className="text-base text-amber-900/80">{t('offer.questions')}</p>
    </div>
  )
}

function Done({ kind, name, joining }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const accepted = kind === 'accepted'
  return (
    <div className={`card p-5 space-y-3 ${accepted ? 'border-emerald-200 bg-emerald-50/60' : ''}`} role="status"
      data-testid={accepted ? 'offer-accepted' : 'offer-declined'}>
      <p className={`flex items-center gap-2 text-xl font-semibold ${accepted ? 'text-emerald-800' : 'text-slate-800'}`}>
        {accepted ? <CheckCircle2 size={24} aria-hidden="true" /> : <XCircle size={24} aria-hidden="true" />}
        {t(accepted ? 'offer.acceptedTitle' : 'offer.declinedTitle')}
      </p>
      <p className="text-base leading-relaxed">{t(accepted ? 'offer.accepted' : 'offer.declined')}</p>
      {accepted && name && <p className="text-sm text-slate-600">{t('offer.signedAs', { name })}</p>}
      {accepted && joining && <p className="text-sm text-slate-600">{t('offer.joinOn', { date: longDate(joining) })}</p>}
      <p className="text-sm text-slate-500">{t('offer.questions')}</p>
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── steps 3 + 4: the letter */

function Decline({ token, session, onDone, onSessionEnded, onGone }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const [sure, setSure] = useState(false)
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const decline = useMutation({
    mutationFn: () => api.post(`/api/public/offer/${encodeURIComponent(token)}/decline`, { reason: reason.trim() || null },
      { ...PUBLIC, headers: session ? { 'X-Link-Session': session } : {} }).then((r) => r.data),
    onSuccess: () => onDone('declined'),
    onError: (e) => {
      if (statusOf(e) === 401) { onSessionEnded(); return }
      if (isGone(e)) { onGone(errorText(e, t('offer.errDecline'))); return }
      setErr(sayError(e, t('offer.errDecline')))
      setSure(false)
    },
  })
  if (!open) {
    return (
      <p className="text-center">
        <button type="button" className="text-base text-slate-600 underline underline-offset-4 min-h-11 px-3" data-testid="offer-decline-open"
          onClick={() => { setOpen(true); setErr('') }}>
          {t('offer.declineLink')}
        </button>
      </p>
    )
  }
  return (
    <form className="card p-5 space-y-3 border-slate-300" data-testid="offer-decline-form" noValidate
      onSubmit={(e) => { e.preventDefault(); if (!sure) { setSure(true); return } decline.mutate() }}>
      <h2 className="text-lg font-semibold">{t('offer.declineTitle')}</h2>
      <label htmlFor="offer-decline-reason" className="label text-base">{t('offer.declineReason')}</label>
      <textarea id="offer-decline-reason" className="input min-h-[5rem] text-base" maxLength={500} rows={3} value={reason}
        onChange={(e) => setReason(e.target.value)} disabled={sure} />
      <Problem text={err} testid="offer-decline-error" />
      {sure ? (
        <div className="space-y-2 rounded-lg bg-red-50 border border-red-200 p-3" data-testid="offer-decline-confirm">
          <p className="text-base text-red-800" role="alert">{t('offer.declineSure')}</p>
          <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 w-full min-h-12 text-base justify-center"
            data-testid="offer-decline-yes" disabled={decline.isPending}>
            {decline.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
            {decline.isPending ? t('offer.declining') : t('offer.declineYes')}
          </button>
          <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" disabled={decline.isPending}
            onClick={() => { setSure(false); setOpen(false) }}>
            {t('offer.declineNo')}
          </button>
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          <button type="submit" className="btn-secondary text-red-700 w-full min-h-12 text-base justify-center" data-testid="offer-decline">
            {t('offer.decline')}
          </button>
          <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={() => setOpen(false)}>
            {t('offer.declineNo')}
          </button>
        </div>
      )}
    </form>
  )
}

function LetterStep({ token, session, onDone, onSessionEnded, onGone }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const payText = usePayText()
  const [name, setName] = useState('')
  const [agree, setAgree] = useState(false)
  const [nameErr, setNameErr] = useState('')
  const [drawing, setDrawing] = useState('')
  const [drawErr, setDrawErr] = useState('')
  const [err, setErr] = useState('')
  const qc = useQueryClient()
  const headers = session ? { 'X-Link-Session': session } : {}
  const letter = useQuery({
    queryKey: ['public-offer-letter', token, session],
    queryFn: () => api.get(`/api/public/offer/${encodeURIComponent(token)}/letter`, { ...PUBLIC, headers }).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  })
  useEffect(() => {
    if (!letter.error) return
    if (statusOf(letter.error) === 401) onSessionEnded()
    else if (isGone(letter.error)) onGone(errorText(letter.error, t('offer.errLetter')))
  }, [letter.error]) // eslint-disable-line react-hooks/exhaustive-deps

  const accept = useMutation({
    mutationFn: () => api.post(`/api/public/offer/${encodeURIComponent(token)}/accept`, { full_name: name.trim(), drawing },
      { ...PUBLIC, headers }).then((r) => r.data),
    onSuccess: (d) => onDone('accepted', { name: name.trim(), joining: d?.joining_date }),
    onError: (e) => {
      const s = statusOf(e)
      if (s === 401) { onSessionEnded(); return }
      if (isGone(e)) { onGone(errorText(e, t('offer.errAccept'))); return }
      if (s === 422) {
        const fe = fieldErrors(e)
        if (fe.drawing || fe.full_name) {
          setDrawErr(fe.drawing || '')
          setNameErr(fe.full_name || '')
          setErr('')
          if (fe.full_name && !fe.drawing) document.getElementById('offer-name')?.focus()
          return
        }
      }
      if (s === 409) qc.invalidateQueries({ queryKey: ['public-offer', token] })
      setErr(sayError(e, t('offer.errAccept')))
    },
  })

  if (letter.isLoading) {
    return <p className="flex items-center gap-2 text-slate-500" role="status"><Loader2 size={18} className="animate-spin" aria-hidden="true" /> {t('offer.loading')}</p>
  }
  if (letter.isError) {
    if (statusOf(letter.error) === 401 || isGone(letter.error)) return null      // handled above
    return <LoadError error={letter.error} onRetry={letter.refetch} retrying={letter.isFetching} fallback={t('offer.errLetter')} testId="offer-letter-error" />
  }
  const l = letter.data || {}
  if (l.status === 'accepted' || l.status === 'declined') return <Done kind={l.status} name={l.signed_name} joining={l.joining_date} />
  const ready = name.trim().length >= 2 && agree && !!drawing
  const linkError = (e) => {
    if (statusOf(e) === 401) { onSessionEnded(); return true }
    if (isGone(e)) { onGone(t('offer.errLetter')); return true }
    return false
  }
  return (
    <>
      <section className="card p-5 space-y-2" aria-labelledby="offer-summary-title" data-testid="offer-summary">
        <h2 id="offer-summary-title" className="text-lg font-semibold">{t('offer.summary')}</h2>
        <dl className="grid grid-cols-1 gap-2 text-base">
          <div><dt className="text-sm text-slate-500">{t('offer.job')}</dt><dd className="font-medium" data-testid="offer-summary-job">{l.designation}</dd></div>
          <div><dt className="text-sm text-slate-500">{t('offer.joiningDate')}</dt><dd className="font-medium" data-testid="offer-summary-joining">{longDate(l.joining_date)}</dd></div>
          {(l.pay || l.pay_parts) && <div><dt className="text-sm text-slate-500">{t('offer.pay')}</dt><dd className="font-medium" dir="auto" data-testid="offer-summary-pay">{payText(l.pay_parts, l.pay)}</dd></div>}
        </dl>
        {l.expires_at && <p className="text-sm text-amber-800">{t('offer.answerBy', { date: longDate(l.expires_at) })}</p>}
      </section>

      <section className="space-y-2" aria-labelledby="offer-letter-title">
        <h2 id="offer-letter-title" className="text-lg font-semibold">{t('offer.letter')}</h2>
        <p className="text-sm text-slate-500">{t('offer.letterHint')}</p>
        <LetterPages src={`/api/public/offer/${encodeURIComponent(token)}/letter/pages`} session={session} pages={l.pages} testid="offer-letter" onLinkError={linkError} />
      </section>

      <form className="card p-5 space-y-4" data-testid="offer-accept-form" noValidate
        onSubmit={(e) => { e.preventDefault(); if (!ready || accept.isPending) return; setNameErr(''); setDrawErr(''); setErr(''); accept.mutate() }}>
        <h2 className="text-lg font-semibold">{t('offer.acceptTitle')}</h2>
        <p id="offer-sign-help" className="text-sm text-slate-600">{t('letter.signHelp')}</p>
        <div>
          <SignaturePad id="offer-signature" label={t('letter.signLabel')} error={drawErr} disabled={accept.isPending}
            labels={{ signHere: t('letter.signHere'), clear: t('letter.clear'), pad: t('letter.padLabel') }}
            describedBy={drawErr ? 'offer-sign-help offer-signature-msg' : 'offer-sign-help'}
            onChange={(d) => { setDrawing(d); if (drawErr) setDrawErr('') }} />
          {drawErr && <p id="offer-signature-msg" className="text-base text-red-700 mt-1" role="alert" data-testid="offer-signature-error">{drawErr}</p>}
        </div>
        <div>
          <label htmlFor="offer-name" className="label label-req text-base">{t('offer.nameLabel')}</label>
          <input id="offer-name" className="input min-h-12 text-base" autoComplete="name" maxLength={120} dir="auto" value={name}
            onChange={(e) => { setName(e.target.value); if (nameErr) setNameErr('') }}
            aria-invalid={nameErr ? true : undefined} aria-describedby={nameErr ? 'offer-name-msg' : undefined} />
          {nameErr && <p id="offer-name-msg" className="text-base text-red-700 mt-1" role="alert" data-testid="offer-name-error">{nameErr}</p>}
        </div>
        <label htmlFor="offer-agree" className="flex items-start gap-3 min-h-11 cursor-pointer">
          <input id="offer-agree" type="checkbox" className="mt-1 h-6 w-6 shrink-0 rounded border-slate-300" checked={agree}
            onChange={(e) => setAgree(e.target.checked)} />
          <span className="text-base">{t('offer.agree')}</span>
        </label>
        <Problem text={err} testid="offer-accept-error" />
        {!ready && !accept.isPending && <p className="text-sm text-slate-600" data-testid="offer-accept-hint">{t('offer.acceptHint')}</p>}
        <button type="submit" className="btn-primary w-full min-h-12 text-lg justify-center" data-testid="offer-accept" disabled={!ready || accept.isPending}>
          {accept.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
          {accept.isPending ? t('offer.accepting') : t('offer.accept')}
        </button>
      </form>

      <Decline token={token} session={session} onDone={onDone} onSessionEnded={onSessionEnded} onGone={onGone} />
    </>
  )
}

/* ─────────────────────────────────────────────────────────────── page */

export default function OfferLink() {
  const { token = '' } = useParams()
  const { t, setLang } = useI18n()
  const longDate = useLongDate()
  const qc = useQueryClient()
  const [session, setSession] = useState(() => readSession(sessionKey(token)))
  const [notice, setNotice] = useState('')
  const [gone, setGone] = useState('')
  const [done, setDone] = useState(null)        // {kind, name, joining}
  const langSet = useRef(false)

  const info = useQuery({
    queryKey: ['public-offer', token],
    queryFn: () => api.get(`/api/public/offer/${encodeURIComponent(token)}`, PUBLIC).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  })
  const d = info.data

  // The language HR chose for this person, once; the picker changes it after that
  useEffect(() => {
    if (!d?.language || langSet.current) return
    langSet.current = true
    setLang(d.language, { save: false })
  }, [d?.language, setLang])

  const verified = (s) => {
    writeSession(sessionKey(token), s)
    setSession(s)
    setNotice('')
    if (!s) qc.invalidateQueries({ queryKey: ['public-offer', token] })   // no code needed after all: ask again
  }
  const sessionEnded = () => { writeSession(sessionKey(token), ''); setSession(''); setNotice(t('offer.sessionEnded')) }
  const finish = (kind, extra = {}) => {
    setDone({ kind, ...extra })
    qc.invalidateQueries({ queryKey: ['public-offer', token] })
    try { window.scrollTo({ top: 0, behavior: 'smooth' }) } catch { /* old browsers */ }
  }

  let body
  if (gone) body = <LinkGone message={gone} />
  else if (done) body = <Done kind={done.kind} name={done.name} joining={done.joining || d?.joining_date} />
  else if (info.isLoading) {
    body = <p className="flex items-center gap-2 text-slate-500" role="status"><Loader2 size={18} className="animate-spin" aria-hidden="true" /> {t('offer.loading')}</p>
  } else if (info.isError) {
    body = isGone(info.error) ? <LinkGone message={errorText(info.error, t('offer.errLoad'))} />
      : <LoadError error={info.error} onRetry={info.refetch} retrying={info.isFetching} fallback={t('offer.errLoad')} testId="offer-load-error" />
  } else if (d.status === 'accepted' || d.status === 'declined') {
    body = <Done kind={d.status} joining={d.joining_date} />
  } else {
    const hello = (
      <section className="card p-5 space-y-2" data-testid="offer-hello">
        <p className="text-xl leading-relaxed font-medium">
          {t('offer.hello', { first_name: d.first_name, company: d.company || t('offer.theCompany'), designation: d.designation, date: longDate(d.joining_date) })}
        </p>
        {d.status === 'sent' && d.expires_at && <p className="text-base text-slate-600">{t('offer.answerBy', { date: longDate(d.expires_at) })}</p>}
      </section>
    )
    if (d.status !== 'sent') {
      body = <>{hello}<LinkGone message={t('offer.notOpen')} /></>
    } else if (d.otp_required && !session) {
      body = <>{hello}<LinkCodeStep base={`/api/public/offer/${encodeURIComponent(token)}`} ns="offer" prefix="offer" info={d} notice={notice} onVerified={verified} onGone={setGone} /></>
    } else {
      body = <>{hello}<LetterStep token={token} session={session} onDone={finish} onSessionEnded={sessionEnded} onGone={setGone} /></>
    }
  }
  return <Shell>{body}</Shell>
}
