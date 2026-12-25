import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Download, FileSignature, Loader2, XCircle } from 'lucide-react'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { focusFirstError, invalidProps } from '../services/validate'
import LoadError from '../components/LoadError'
import LinkCodeStep, { PUBLIC, Problem, isGone, readSession, sayError, statusOf, useLongDate, writeSession } from '../components/linkCommon'
import LetterPages from '../components/LetterPages'
import SignaturePad from '../components/SignaturePad'
import SignerFields, { answerErrors, answersOut, unanswered } from '../components/SignerFields'
import { downloadPdf } from '../components/esignCommon'
import { useI18n, LanguagePicker } from '../i18n'

/* Roadmap 28 R: someone outside the app signs a document (an NDA, a contract, a service agreement).
 * No sign-in: the token in the address, a 6-digit code to their phone or email, then the pages
 * (watermarked images), a drawn signature, the typed name and a tick; or "Decline" with a reason.
 *   GET  /api/public/sign/{token}             who it is for, the request's state, signer_fields (Phase 5)
 *   POST .../otp, POST .../verify {code}      -> {session}, sent as X-Link-Session
 *   GET  .../document, .../pages/{i}          the pages; POST .../sign {.., answers} | .../decline; GET .../final */

const sessionKey = (token) => `sign-session:${token}`
const OPEN = ['sent', 'partly_signed']

function Shell({ children }) {
  const { t } = useI18n()
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b border-slate-200">
        <div className="max-w-xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <p className="text-lg font-semibold flex items-center gap-2 min-w-0">
            <FileSignature size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
            <span className="truncate">{t('sign.title')}</span>
          </p>
          <LanguagePicker compact save={false} />
        </div>
      </header>
      <main className="max-w-xl mx-auto px-4 py-5 space-y-4 text-base">{children}</main>
    </div>
  )
}

function Notice({ message, tone = 'amber', testid = 'sign-notice' }) {
  const { t } = useI18n()
  const box = tone === 'amber' ? 'border-amber-200 bg-amber-50/60 text-amber-900' : 'border-slate-200 bg-white text-slate-800'
  return (
    <div className={`card p-5 space-y-2 ${box}`} role={tone === 'amber' ? 'alert' : 'status'} data-testid={testid}>
      <p className="flex items-start gap-2 text-lg font-medium">
        <AlertTriangle size={20} className="mt-1 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{message}</span>
      </p>
      <p className="text-base opacity-80">{t('sign.questions')}</p>
    </div>
  )
}

function DownloadFinal({ token, session }) {
  const { t } = useI18n()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true)
    setErr('')
    const e = await downloadPdf(`/api/public/sign/${encodeURIComponent(token)}/final`, 'signed.pdf', { ...PUBLIC, headers: { 'X-Link-Session': session } })
    setBusy(false)
    if (e) setErr(e || t('sign.errDownload'))
  }
  return (
    <div className="space-y-2">
      <button type="button" className="btn-primary w-full min-h-12 text-base justify-center" onClick={go} disabled={busy} data-testid="sign-download">
        {busy ? <Loader2 size={18} className="animate-spin" aria-hidden="true" /> : <Download size={18} aria-hidden="true" />} {busy ? t('sign.downloading') : t('sign.download')}
      </button>
      <Problem text={err} testid="sign-download-error" />
    </div>
  )
}

function Done({ kind, name, status, canDownload, token, session }) {
  const { t } = useI18n()
  const signed = kind === 'signed'
  return (
    <div className={`card p-5 space-y-3 ${signed ? 'border-emerald-200 bg-emerald-50/60' : ''}`} role="status" data-testid={signed ? 'sign-done' : 'sign-declined'}>
      <p className={`flex items-center gap-2 text-xl font-semibold ${signed ? 'text-emerald-800' : 'text-slate-800'}`}>
        {signed ? <CheckCircle2 size={24} aria-hidden="true" /> : <XCircle size={24} aria-hidden="true" />}
        {t(signed ? (status === 'completed' ? 'sign.completedTitle' : 'sign.signedTitle') : 'sign.declinedTitle')}
      </p>
      <p className="text-base leading-relaxed">{t(signed ? 'sign.signedText' : 'sign.declinedText')}</p>
      {signed && name && <p className="text-sm text-slate-600">{t('sign.signedAs', { name })}</p>}
      {signed && status !== 'completed' && <p className="text-sm text-slate-600">{t('sign.waitOthers')}</p>}
      {signed && status === 'completed' && (canDownload && session ? <DownloadFinal token={token} session={session} /> : <p className="text-sm text-slate-600">{t(canDownload ? 'sign.completedText' : 'sign.senderKeeps')}</p>)}
    </div>
  )
}

function Decline({ token, session, onDone, onSessionEnded, onGone }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const [sure, setSure] = useState(false)
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const [reasonErr, setReasonErr] = useState('')
  const decline = useMutation({
    mutationFn: () => api.post(`/api/public/sign/${encodeURIComponent(token)}/decline`, { reason: reason.trim() },
      { ...PUBLIC, headers: { 'X-Link-Session': session } }).then((r) => r.data),
    onSuccess: () => onDone('declined'),
    onError: (e) => {
      if (statusOf(e) === 401) { onSessionEnded(); return }
      if (isGone(e)) { onGone(errorText(e, t('sign.errDecline'))); return }
      const fe = fieldErrors(e)
      setSure(false)
      if (fe.reason) { setReasonErr(fe.reason); setErr(''); focusFirstError(); return }
      setErr(sayError(e, t('sign.errDecline')))
    },
  })
  if (!open) {
    return (
      <p className="text-center">
        <button type="button" className="text-base text-slate-600 underline underline-offset-4 min-h-11 px-3" data-testid="sign-decline-open" onClick={() => { setOpen(true); setErr('') }}>
          {t('sign.declineLink')}
        </button>
      </p>
    )
  }
  return (
    <form className="card p-5 space-y-3 border-slate-300" data-testid="sign-decline-form" noValidate
      onSubmit={(e) => {
        e.preventDefault()
        if (reason.trim().length < 3) { setReasonErr(t('sign.reasonShort')); setSure(false); focusFirstError(); return }
        if (!sure) { setSure(true); return }
        decline.mutate()
      }}>
      <h2 className="text-lg font-semibold">{t('sign.declineTitle')}</h2>
      <div>
        <label htmlFor="sign-decline-reason" className="label label-req text-base">{t('sign.reasonLabel')}</label>
        <textarea id="sign-decline-reason" className="input min-h-[5rem] text-base" maxLength={500} rows={3} value={reason} required disabled={sure}
          onChange={(e) => { setReason(e.target.value); if (reasonErr) setReasonErr('') }} {...invalidProps('sign-decline-reason', reasonErr)} />
        {reasonErr && <p id="sign-decline-reason-error" className="field-error text-base" role="alert" data-testid="sign-decline-reason-error">{reasonErr}</p>}
      </div>
      <Problem text={err} testid="sign-decline-error" />
      {sure ? (
        <div className="space-y-2 rounded-lg bg-red-50 border border-red-200 p-3" data-testid="sign-decline-confirm">
          <p className="text-base text-red-800" role="alert">{t('sign.declineSure')}</p>
          <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 w-full min-h-12 text-base justify-center" data-testid="sign-decline-yes" disabled={decline.isPending}>
            {decline.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
            {decline.isPending ? t('sign.declining') : t('sign.declineYes')}
          </button>
          <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" disabled={decline.isPending} onClick={() => { setSure(false); setOpen(false) }}>
            {t('sign.declineNo')}
          </button>
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          <button type="submit" className="btn-secondary text-red-700 w-full min-h-12 text-base justify-center" data-testid="sign-decline" disabled={decline.isPending}>{t('sign.decline')}</button>
          <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={() => { setOpen(false); setReasonErr('') }}>{t('sign.declineNo')}</button>
        </div>
      )}
    </form>
  )
}

function DocStep({ token, session, fields, onDone, onSessionEnded, onGone }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [agree, setAgree] = useState(false)
  const [drawing, setDrawing] = useState('')
  const [nameErr, setNameErr] = useState('')
  const [drawErr, setDrawErr] = useState('')
  const [err, setErr] = useState('')
  const [answers, setAnswers] = useState({})
  const [ansErr, setAnsErr] = useState({})
  const [showMissing, setShowMissing] = useState(false)
  const headers = { 'X-Link-Session': session }
  const doc = useQuery({
    queryKey: ['public-sign-doc', token, session],
    queryFn: () => api.get(`/api/public/sign/${encodeURIComponent(token)}/document`, { ...PUBLIC, headers }).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
  })
  useEffect(() => {
    if (!doc.error) return
    if (statusOf(doc.error) === 401) onSessionEnded()
    else if (isGone(doc.error)) onGone(errorText(doc.error, t('sign.errDoc')))
  }, [doc.error]) // eslint-disable-line react-hooks/exhaustive-deps
  const asked = (doc.data?.signer_fields?.length ? doc.data.signer_fields : fields) || []
  const sign = useMutation({
    mutationFn: () => api.post(`/api/public/sign/${encodeURIComponent(token)}/sign`,
      { full_name: name.trim(), drawing, agree: true, ...(asked.length ? { answers: answersOut(asked, answers) } : {}) }, { ...PUBLIC, headers }).then((r) => r.data),
    onSuccess: (d) => onDone('signed', { name: name.trim(), status: d?.status }),
    onError: (e) => {
      const s = statusOf(e)
      if (s === 401) { onSessionEnded(); return }
      if (isGone(e)) { onGone(errorText(e, t('sign.errSign'))); return }
      if (s === 422) {
        const fe = fieldErrors(e)
        const ae = answerErrors(fe)
        if (fe.drawing || fe.full_name || Object.keys(ae).length) {
          setDrawErr(fe.drawing || '')
          setNameErr(fe.full_name || '')
          setAnsErr(ae)
          setErr('')
          if (Object.keys(ae).length) focusFirstError()
          else if (fe.full_name && !fe.drawing) document.getElementById('sign-name')?.focus()
          return
        }
      }
      if (s === 409) qc.invalidateQueries({ queryKey: ['public-sign', token] })
      setErr(sayError(e, t('sign.errSign')))
    },
  })
  if (doc.isLoading) return <p className="flex items-center gap-2 text-slate-500" role="status"><Loader2 size={18} className="animate-spin" aria-hidden="true" /> {t('sign.loading')}</p>
  if (doc.isError) {
    if (statusOf(doc.error) === 401 || isGone(doc.error)) return null
    return <LoadError error={doc.error} onRetry={doc.refetch} retrying={doc.isFetching} fallback={t('sign.errDoc')} testId="sign-doc-error" />
  }
  const d = doc.data || {}
  const linkError = (e) => {
    if (statusOf(e) === 401) { onSessionEnded(); return true }
    if (isGone(e)) { onGone(t('sign.errDoc')); return true }
    return false
  }
  const missing = [!drawing && t('sign.needDrawing'), name.trim().length < 2 && t('sign.needName'), !agree && t('sign.needAgree')].filter(Boolean)
  const ready = !missing.length
  return (
    <>
      {d.signers?.length > 0 && (
        <section className="card p-5 space-y-2" aria-labelledby="sign-who-title" data-testid="sign-signers">
          <h2 id="sign-who-title" className="text-lg font-semibold">{t('sign.who')}</h2>
          <ol className="space-y-1.5">
            {d.signers.map((s, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2 text-base">
                <span className="min-w-0 break-words me-auto">{i + 1}. {s.name} <span className="text-sm text-slate-500">· {t(`sign.role_${s.role}`)}</span></span>
                <span className={`text-sm rounded-full px-2 py-0.5 ${s.status === 'signed' ? 'bg-emerald-100 text-emerald-800' : s.status === 'declined' ? 'bg-red-50 text-red-700' : 'bg-slate-100 text-slate-700'}`}>{t(`sign.st_${s.status}`)}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
      <section className="space-y-2" aria-labelledby="sign-doc-title">
        <h2 id="sign-doc-title" className="text-lg font-semibold">{t('sign.document')}</h2>
        <p className="text-sm text-slate-500">{t('sign.docHint')}</p>
        <LetterPages src={`/api/public/sign/${encodeURIComponent(token)}/pages`} session={session} pages={d.pages} testid="sign-pages" onLinkError={linkError}
          note={d.status === 'completed' && !d.can_download ? `${t('sign.viewOnly')} ${t('sign.senderKeeps')}` : t('sign.viewOnly')} />
      </section>
      {d.status === 'completed' && d.can_download && <DownloadFinal token={token} session={session} />}
      {d.can_sign && (
        <>
          <SignerFields fields={asked} values={answers} errors={ansErr} showMissing={showMissing} disabled={sign.isPending} idPrefix="sign-q" big
            testid="sign-questions"
            onChange={(k, v) => { setAnswers((x) => ({ ...x, [k]: v })); setAnsErr((x) => (x[k] ? { ...x, [k]: '' } : x)) }} />
          <form className="card p-5 space-y-4" data-testid="sign-form" noValidate
            onSubmit={(e) => {
              e.preventDefault()
              if (!ready || sign.isPending) return
              if (unanswered(asked, answers).length) { setShowMissing(true); focusFirstError(); return }
              setNameErr(''); setDrawErr(''); setErr(''); setAnsErr({}); sign.mutate()
            }}>
            <h2 className="text-lg font-semibold">{t('sign.signTitle')}</h2>
            <p id="sign-help" className="text-sm text-slate-600">{t('sign.signHelp')}</p>
            <div>
              <SignaturePad id="sign-signature" label={t('letter.signLabel')} error={drawErr} disabled={sign.isPending}
                labels={{ signHere: t('letter.signHere'), clear: t('letter.clear'), pad: t('letter.padLabel') }}
                describedBy={drawErr ? 'sign-help sign-signature-msg' : 'sign-help'}
                onChange={(v) => { setDrawing(v); if (drawErr) setDrawErr('') }} />
              {drawErr && <p id="sign-signature-msg" className="text-base text-red-700 mt-1" role="alert" data-testid="sign-signature-error">{drawErr}</p>}
            </div>
            <div>
              <label htmlFor="sign-name" className="label label-req text-base">{t('sign.nameLabel')}</label>
              <input id="sign-name" className="input min-h-12 text-base" autoComplete="name" maxLength={120} dir="auto" value={name}
                onChange={(e) => { setName(e.target.value); if (nameErr) setNameErr('') }}
                aria-invalid={nameErr ? true : undefined} aria-describedby={nameErr ? 'sign-name-msg' : undefined} />
              {nameErr && <p id="sign-name-msg" className="text-base text-red-700 mt-1" role="alert" data-testid="sign-name-error">{nameErr}</p>}
            </div>
            <label htmlFor="sign-agree" className="flex items-start gap-3 min-h-11 cursor-pointer">
              <input id="sign-agree" type="checkbox" className="mt-1 h-6 w-6 shrink-0 rounded border-slate-300" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
              <span className="text-base">{t('sign.agree')}</span>
            </label>
            <Problem text={err} testid="sign-error" />
            {!ready && !sign.isPending && <p className="text-sm text-slate-600" data-testid="sign-hint">{t('sign.needed', { items: missing.join(', ') })}</p>}
            <button type="submit" className="btn-primary w-full min-h-12 text-lg justify-center" data-testid="sign-submit" disabled={!ready || sign.isPending}>
              {sign.isPending && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
              {sign.isPending ? t('sign.signing') : t('sign.submit')}
            </button>
          </form>
          <Decline token={token} session={session} onDone={onDone} onSessionEnded={onSessionEnded} onGone={onGone} />
        </>
      )}
    </>
  )
}

export default function SignLink() {
  const { token = '' } = useParams()
  const { t, setLang } = useI18n()
  const longDate = useLongDate()
  const qc = useQueryClient()
  const [session, setSession] = useState(() => readSession(sessionKey(token)))
  const [notice, setNotice] = useState('')
  const [gone, setGone] = useState('')
  const [done, setDone] = useState(null)
  const langSet = useRef(false)
  const info = useQuery({
    queryKey: ['public-sign', token],
    queryFn: () => api.get(`/api/public/sign/${encodeURIComponent(token)}`, PUBLIC).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  })
  const d = info.data
  useEffect(() => {
    if (!d?.language || langSet.current) return
    langSet.current = true
    setLang(d.language, { save: false })
  }, [d?.language, setLang])

  const verified = (s) => { writeSession(sessionKey(token), s); setSession(s); setNotice('') }
  const sessionEnded = () => { writeSession(sessionKey(token), ''); setSession(''); setNotice(t('sign.sessionEnded')) }
  const finish = (kind, extra = {}) => {
    setDone({ kind, ...extra })
    qc.invalidateQueries({ queryKey: ['public-sign', token] })
    try { window.scrollTo({ top: 0, behavior: 'smooth' }) } catch { /* old browsers */ }
  }

  let body
  if (gone) body = <Notice message={gone} testid="sign-link-error" />
  else if (done) body = <Done {...done} canDownload={!!d?.can_download} token={token} session={session} />
  else if (info.isLoading) body = <p className="flex items-center gap-2 text-slate-500" role="status"><Loader2 size={18} className="animate-spin" aria-hidden="true" /> {t('sign.loading')}</p>
  else if (info.isError) {
    body = isGone(info.error) ? <Notice message={errorText(info.error, t('sign.errLoad'))} testid="sign-link-error" />
      : <LoadError error={info.error} onRetry={info.refetch} retrying={info.isFetching} fallback={t('sign.errLoad')} testId="sign-load-error" />
  } else {
    const copy = d.role === 'copy'
    const hello = (
      <section className="card p-5 space-y-2" data-testid="sign-hello">
        <p className="text-xl leading-relaxed font-medium">
          {t(copy ? 'sign.helloCopy' : 'sign.hello', { first_name: d.first_name, company: d.company || t('sign.theCompany'), title: d.title, kind: d.kind_label })}
        </p>
        {OPEN.includes(d.status) && d.can_sign && d.expires_at && <p className="text-base text-slate-600">{t('sign.signBy', { date: longDate(d.expires_at) })}</p>}
        {d.message && <p className="text-base text-slate-700 rounded-lg bg-slate-50 px-3 py-2 break-words"><span className="block text-sm text-slate-500">{t('sign.message')}</span>{d.message}</p>}
      </section>
    )
    const needsDoc = d.can_sign || (d.status === 'completed' && d.can_download)
    const code = (
      <div data-testid="sign-otp">
        <LinkCodeStep base={`/api/public/sign/${encodeURIComponent(token)}`} ns="sign" prefix="sign" info={{ phone: d.code_to }} notice={notice}
          onVerified={verified} onGone={setGone} verifyLabel="sign.openDoc" verifyingLabel="sign.opening" />
      </div>
    )
    let rest
    if (d.signer_status === 'declined') rest = <Notice message={t('sign.declinedText')} tone="slate" testid="sign-state" />
    else if (d.status === 'declined') rest = <Notice message={t('sign.isDeclined')} testid="sign-state" />
    else if (d.status === 'cancelled') rest = <Notice message={t('sign.isCancelled')} testid="sign-state" />
    else if (d.status === 'expired') rest = <Notice message={t('sign.isExpired')} testid="sign-state" />
    else if (needsDoc) rest = session ? <DocStep token={token} session={session} fields={d.signer_fields} onDone={finish} onSessionEnded={sessionEnded} onGone={setGone} /> : code
    else if (d.status === 'completed') rest = <Notice message={`${t('sign.completedText')} ${t('sign.senderKeeps')}`} tone="slate" testid="sign-state" />
    else if (copy) rest = <Notice message={t('sign.copyWait')} tone="slate" testid="sign-state" />
    else if (d.signer_status === 'signed') rest = <Notice message={t('sign.alreadySigned')} tone="slate" testid="sign-state" />
    else rest = <Notice message={t('sign.notYourTurn')} tone="slate" testid="sign-state" />
    body = <>{hello}{rest}</>
  }
  return <Shell>{body}</Shell>
}
