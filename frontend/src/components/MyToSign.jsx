import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, CheckCircle2, ChevronRight, Download, FileSignature, Loader2, PenLine, XCircle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import LetterPages from './LetterPages'
import SignaturePad from './SignaturePad'
import SignerFields, { answerErrors, answersOut, unanswered } from './SignerFields'
import { fmtWhen } from './journeyCommon'
import { FormError } from './expenseCommon'
import { confirmDiscard, focusFirstError, invalidProps } from '../services/validate'
import { SIGNER_STATUS, STATUS, downloadPdf } from './esignCommon'
import { useDay } from './vaultCommon'
import { useI18n } from '../i18n'
import { isRtl } from '../i18n/langs'

// Roadmap 28 R: My documents → To sign. The sign-in is the identity: draw, type the name, tick; or decline.

const pill = 'px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'
const SIGNER_KEY = { pending: 'sign.st_pending', waiting: 'sign.st_waiting', signed: 'sign.st_signed', declined: 'sign.st_declined', replaced: 'doc.sign.signer_replaced' }
const roleText = (t, role) => (['signer', 'company', 'copy'].includes(role) ? t(`doc.sign.you_role.${role}`) : '')

function StatusBadge({ status, testid }) {
  const { t } = useI18n()
  const label = STATUS[status] ? t(`doc.sign.st.${status}`) : String(status || '').replace(/_/g, ' ')
  return <span className={`${pill} ${STATUS[status]?.[1] || 'bg-slate-100 text-slate-600'}`} data-testid={testid}>{label}</span>
}
function SignerBadge({ status }) {
  const { t } = useI18n()
  return <span className={`${pill} ${SIGNER_STATUS[status]?.[1] || 'bg-slate-100 text-slate-600'}`}>{SIGNER_KEY[status] ? t(SIGNER_KEY[status]) : status}</span>
}

// Date and time in the screen's language
function useWhen() {
  const { lang, locale } = useI18n()
  return (iso) => {
    if (lang === 'en' || !iso) return fmtWhen(iso)
    const s = String(iso)
    const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`)
    if (Number.isNaN(d.getTime())) return s
    return d.toLocaleString(locale, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false,
      ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) })
  }
}

export const myToSignQuery = {
  queryKey: ['agreements-mine'],
  queryFn: () => api.get('/api/agreements/mine/list').then((r) => r.data),
  staleTime: 30_000,
}

function Decline({ sid, onDone }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const [reasonErr, setReasonErr] = useState('')
  const go = useMutation({
    mutationFn: () => api.post(`/api/agreements/mine/${sid}/decline`, { reason: reason.trim() }).then((r) => r.data),
    onSuccess: () => { toast.success(t('doc.sign.declined_toast')); onDone() },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.reason) { setReasonErr(fe.reason); setErr(''); focusFirstError(); return }
      setErr(errorText(e, t('sign.errDecline')))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (reason.trim().length < 3) { setReasonErr(t('sign.reasonShort')); focusFirstError(); return }
    setErr('')
    go.mutate()
  }
  const cancel = () => { if (confirmDiscard(!!reason.trim())) { setOpen(false); setReason(''); setReasonErr(''); setErr('') } }
  if (!open) {
    return (
      <button type="button" className="text-sm text-slate-600 underline underline-offset-4 min-h-11 px-1" onClick={() => setOpen(true)} data-testid="ms-decline-open">
        {t('sign.declineLink')}
      </button>
    )
  }
  return (
    <form className="card p-4 space-y-2 border-red-200" onSubmit={submit} noValidate data-testid="ms-decline-form">
      <div>
        <label className="label label-req" htmlFor="ms-decline-reason">{t('sign.reasonLabel')}</label>
        <textarea id="ms-decline-reason" rows={3} className="input" maxLength={500} value={reason} required disabled={go.isPending}
          onChange={(e) => { setReason(e.target.value); if (reasonErr) setReasonErr('') }} {...invalidProps('ms-decline-reason', reasonErr)} data-testid="ms-decline-reason" />
        {reasonErr && <p id="ms-decline-reason-error" className="field-error" role="alert">{reasonErr}</p>}
      </div>
      <p className="text-sm text-red-800">{t('doc.sign.decline_warn')}</p>
      <FormError text={err} testid="ms-decline-error" />
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0" disabled={go.isPending} data-testid="ms-decline-yes">
          {go.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {t('sign.declineYes')}
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={cancel} disabled={go.isPending}>{t('sign.declineNo')}</button>
      </div>
    </form>
  )
}

function SignItem({ sid, onBack }) {
  const { t, lang } = useI18n()
  const day = useDay()
  const when = useWhen()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['agreement-mine', sid], queryFn: () => api.get(`/api/agreements/mine/${sid}`).then((r) => r.data) })
  const [name, setName] = useState('')
  const [drawing, setDrawing] = useState('')
  const [agree, setAgree] = useState(false)
  const [errs, setErrs] = useState({})
  const [busy, setBusy] = useState(false)
  const [answers, setAnswers] = useState(null)             // null: the earlier answers from the server, as they were
  const [showMissing, setShowMissing] = useState(false)
  const asked = q.data?.signer_fields || []
  const vals = answers ?? (q.data?.answers || {})
  const refresh = () => { qc.invalidateQueries({ queryKey: ['agreement-mine', sid] }); qc.invalidateQueries({ queryKey: ['agreements-mine'] }); qc.invalidateQueries({ queryKey: ['vault-me'] }) }
  const sign = useMutation({
    mutationFn: () => api.post(`/api/agreements/mine/${sid}/sign`,
      { full_name: name.trim(), drawing, agree: true, ...(asked.length ? { answers: answersOut(asked, vals) } : {}) }).then((r) => r.data),
    onSuccess: (d) => { toast.success(d.status === 'completed' ? t('doc.sign.signed_all') : t('doc.sign.signed_thanks')); refresh() },
    onError: (e) => {
      const fe = fieldErrors(e)
      const ae = answerErrors(fe)
      const shown = fe.full_name || fe.drawing || Object.keys(ae).length
      setErrs({ full_name: fe.full_name, drawing: fe.drawing, answers: ae, form: shown ? '' : errorText(e, t('sign.errSign')) })
      if (Object.keys(ae).length) focusFirstError()
      else if (fe.full_name) document.getElementById('ms-name')?.focus()
    },
  })
  const back = (
    <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
      <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> {t('doc.tab.sign')}
    </button>
  )
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <div className="space-y-3">{back}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('sign.errDoc')} testId="ms-item-error" /></div>
  const d = q.data
  const r = d.request
  const me = (r.signers || []).find((s) => s.id === d.signer_id)
  const missing = [!drawing && t('sign.needDrawing'), name.trim().length < 2 && t('sign.needName'), !agree && t('sign.needAgree')].filter(Boolean)
  const ready = !missing.length
  const save = async () => {
    setBusy(true)
    const e = await downloadPdf(`/api/agreements/mine/${sid}/final`, `${r.number}-signed.pdf`)
    setBusy(false)
    if (e) toast.error(e)
  }
  return (
    <div className="space-y-4" data-testid="ms-item">
      {back}
      <div className="card p-4 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs text-slate-500" dir="ltr">{r.number}</span>
          <h2 className="text-lg font-semibold text-slate-900 break-words min-w-0 me-auto">{r.title}</h2>
          <StatusBadge status={r.status} testid="ms-item-status" />
        </div>
        <p className="text-sm text-slate-600">{[r.kind_label, roleText(t, d.role), t('doc.sign.count', { signed: r.signed ?? 0, total: r.to_sign ?? 0 }),
          r.expires_at && d.can_sign && t('doc.sign.sign_by', { date: day(r.expires_at) })].filter(Boolean).join(' · ')}</p>
        {d.message && <p className="text-sm text-slate-700 rounded-lg bg-slate-50 px-3 py-2 break-words"><span className="block text-xs text-slate-500">{t('doc.sign.hr_message')}</span>{d.message}</p>}
        <ul className="text-sm space-y-1" data-testid="ms-item-signers">
          {(r.signers || []).filter((s) => s.role !== 'copy').map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-2"><span className="min-w-0 break-words">{s.position}. {s.id === d.signer_id ? t('doc.sign.you_name', { name: s.name }) : s.name}</span><SignerBadge status={s.status} /></li>
          ))}
        </ul>
        {d.can_download && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={save} disabled={busy} data-testid="ms-download">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} {t('sign.download')}
          </button>
        )}
      </div>
      <LetterPages auth src={`/api/agreements/mine/${sid}/pages`} pages={d.pages} testid="ms-pages"
        note={t('doc.sign.view_note')} />
      {d.can_sign ? (<>
        <SignerFields fields={asked} values={vals} errors={errs.answers} showMissing={showMissing} disabled={sign.isPending} idPrefix="ms-q"
          testid="ms-questions"
          onChange={(k, v) => {
            setAnswers((x) => ({ ...(x ?? d.answers ?? {}), [k]: v }))
            setErrs((x) => (x.answers?.[k] ? { ...x, answers: { ...x.answers, [k]: '' } } : x))
          }} />
        <form className="card p-4 space-y-4" noValidate data-testid="ms-sign-form"
          onSubmit={(e) => {
            e.preventDefault()
            if (!ready || sign.isPending) return
            if (unanswered(asked, vals).length) { setShowMissing(true); focusFirstError(); return }
            setErrs({}); sign.mutate()
          }}>
          <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2"><PenLine size={16} className="text-brand-600" aria-hidden="true" /> {t('sign.signTitle')}</h2>
          <p id="ms-sign-help" className="text-sm text-slate-600">{t('sign.signHelp')}</p>
          <div>
            <SignaturePad id="ms-signature" label={t('letter.signLabel')} error={errs.drawing} disabled={sign.isPending} describedBy="ms-sign-help"
              labels={{ signHere: t('letter.signHere'), clear: t('letter.clear'), pad: t('letter.padLabel') }}
              onChange={(v) => { setDrawing(v); setErrs((x) => ({ ...x, drawing: '' })) }} />
            {errs.drawing && <p className="text-sm text-red-700 mt-1" role="alert">{errs.drawing}</p>}
          </div>
          <div>
            <label htmlFor="ms-name" className="label label-req">{me?.name ? t('doc.sign.name_label_as', { name: me.name }) : t('doc.sign.name_label')}</label>
            <input id="ms-name" className="input min-h-11 sm:min-h-0" autoComplete="name" maxLength={120} dir="auto" value={name}
              onChange={(e) => { setName(e.target.value); setErrs((x) => ({ ...x, full_name: '' })) }}
              aria-invalid={errs.full_name ? true : undefined} aria-describedby={errs.full_name ? 'ms-name-error' : undefined} data-testid="ms-name" />
            {errs.full_name && <p id="ms-name-error" className="text-sm text-red-700 mt-1" role="alert">{errs.full_name}</p>}
          </div>
          <label htmlFor="ms-agree" className="flex items-start gap-2 text-sm min-h-11 sm:min-h-0 cursor-pointer">
            <input id="ms-agree" type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={agree} onChange={(e) => setAgree(e.target.checked)} data-testid="ms-agree" />
            {t('sign.agree')}
          </label>
          <FormError text={errs.form} testid="ms-sign-error" />
          {!ready && !sign.isPending && <p className="text-sm text-slate-600" data-testid="ms-sign-hint">{t('sign.needed', { items: missing.join(isRtl(lang) ? '، ' : ', ') })}</p>}
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={!ready || sign.isPending} data-testid="ag-sign">
            {sign.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileSignature size={15} aria-hidden="true" />} {sign.isPending ? t('sign.signing') : t('sign.submit')}
          </button>
        </form>
        {/* 39: outside the sign form (a nested form submitted the page) */}
        <div><Decline sid={sid} onDone={refresh} /></div>
      </>) : (
        <p className="card p-4 text-sm text-slate-700 flex items-start gap-2" role="status" data-testid="ms-item-state">
          {d.status === 'signed' ? <><CheckCircle2 size={16} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" /> {d.signed_at ? t('doc.sign.you_signed_on', { date: when(d.signed_at) }) : t('doc.sign.you_signed')} {r.status === 'completed' ? t('doc.sign.all_signed') : t('doc.sign.others_told')}</>
            : d.status === 'declined' ? <><XCircle size={16} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" /> {t('doc.sign.you_declined')}</>
              : r.status === 'cancelled' ? t('doc.sign.hr_cancelled') : r.status === 'expired' ? t('doc.sign.expired') : r.status === 'declined' ? t('doc.sign.someone_declined')
                : d.role === 'copy' ? t('doc.sign.copy_wait') : t('doc.sign.not_turn')}
        </p>
      )}
    </div>
  )
}

export default function MyToSign() {
  const { t } = useI18n()
  const day = useDay()
  const [params, setParams] = useSearchParams()
  const item = /^\d+$/.test(params.get('item') || '') ? params.get('item') : ''
  const q = useQuery(myToSignQuery)
  if (item) return <SignItem key={item} sid={item} onBack={() => setParams({ tab: 'sign' }, { replace: true })} />
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('doc.sign.load_error')} testId="ms-error" />
  const toSign = q.data?.to_sign || []
  const others = q.data?.others || []
  const openItem = (sid) => setParams({ tab: 'sign', item: String(sid) })
  if (!toSign.length && !others.length) {
    return (
      <div className="card">
        <EmptyState icon={FileSignature} title={t('doc.sign.empty')} text={t('doc.sign.empty_hint')} testid="ms-empty" />
      </div>
    )
  }
  return (
    <div className="space-y-5" data-testid="ms-list">
      <section className="space-y-2" aria-labelledby="ms-to-sign">
        <h2 id="ms-to-sign" className="section-title mb-0">{t('doc.sign.now', { n: toSign.length })}</h2>
        {!toSign.length ? <p className="text-sm text-slate-500">{t('doc.sign.nothing')}</p> : (
          <ul className="space-y-2">
            {toSign.map((x) => (
              <li key={x.signer_id} className="card p-4 flex flex-col sm:flex-row sm:items-center gap-3 border-amber-300" data-testid={`ms-row-${x.signer_id}`}>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-slate-900 break-words">{x.request.title}</p>
                  <p className="text-xs text-slate-500"><span dir="ltr">{x.request.number}</span> · {x.request.kind_label}{x.request.expires_at ? ` · ${t('doc.sign.sign_by', { date: day(x.request.expires_at) })}` : ''}</p>
                </div>
                <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => openItem(x.signer_id)} data-testid={`ms-open-${x.signer_id}`}>
                  <PenLine size={15} aria-hidden="true" /> {t('doc.sign.open')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {others.length > 0 && (
        <section className="space-y-2" aria-labelledby="ms-others">
          <h2 id="ms-others" className="section-title mb-0">{t('doc.sign.others')}</h2>
          <ul className="card divide-y divide-slate-100">
            {others.map((x) => (
              <li key={x.signer_id} data-testid={`ms-row-${x.signer_id}`}>
                <button type="button" onClick={() => openItem(x.signer_id)} className="w-full text-start flex items-center gap-3 px-4 py-3 min-h-11 hover:bg-slate-50" data-testid={`ms-open-${x.signer_id}`}>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium text-slate-900 break-words">{x.request.title}</span>
                    <span className="block text-xs text-slate-500"><span dir="ltr">{x.request.number}</span> · {x.status === 'signed' ? (x.signed_at ? t('doc.sign.you_signed_day', { date: day(x.signed_at) }) : t('doc.sign.you_signed_short')) : roleText(t, x.role)}</span>
                  </span>
                  <StatusBadge status={x.request.status} />
                  <ChevronRight size={16} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
