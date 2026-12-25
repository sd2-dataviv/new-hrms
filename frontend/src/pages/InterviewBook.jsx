import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarCheck2, CheckCircle2, ClipboardList, Clock, Loader2, MapPin, UserCheck } from 'lucide-react'
import api from '../services/api'
import { fieldErrors } from '../services/errors'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { PUBLIC, Problem, isGone, sayError, statusOf } from '../components/linkCommon'
import { INTERVIEW_API, Loading, Notice, PlaceText, Shell, modeText, useServerLang, useUrlLang } from '../components/careersCommon'
import { useI18n } from '../i18n'

/* Roadmap 29 E: the candidate books, changes or cancels their interview (/interview/:token). No sign-in.
 *   GET  /api/public/interview/book/{token}?lang   the round, the booked one, open slots (site's local time)
 *   POST /api/public/interview/book/{token}?lang {slot_id}    POST .../cancel?lang   (lang: texts and errors) */

function linkProblem(t, e) {
  return statusOf(e) === 410 ? t('careers.linkExpired') : t('careers.linkBad')
}

function Booked({ iv, round, movesLeft, canChange, onChange, onCancel, cancelling, fresh, onConfirm, confirming, formDone, onForm, opening }) {
  const { t } = useI18n()
  const [sure, setSure] = useState(false)
  const mode = iv.mode || round?.mode
  const ask = iv.status === 'scheduled' && !iv.confirmed
  return (
    <section className="card p-5 space-y-4 border-emerald-200 bg-emerald-50/50" data-testid="book-confirmed" role={fresh ? 'status' : undefined}>
      <p className="flex items-center gap-2 text-xl font-semibold text-emerald-800">
        <CheckCircle2 size={24} aria-hidden="true" /> {t('careers.confirmTitle')}
      </p>
      <dl className="grid grid-cols-1 gap-3 text-base">
        <div><dt className="text-sm text-slate-600">{t('careers.when')}</dt><dd className="text-lg font-semibold" data-testid="book-when">{iv.label}</dd></div>
        <div>
          <dt className="text-sm text-slate-600">{t('careers.how')}</dt>
          <dd>{[iv.round_name || round?.name, modeText(t, mode), iv.minutes && t('careers.minutes', { n: iv.minutes })].filter(Boolean).join(' · ')}</dd>
        </div>
        {(iv.place || mode === 'phone') && <div><dt className="text-sm text-slate-600">{t('careers.where')}</dt><dd><PlaceText place={iv.place} mode={mode} /></dd></div>}
      </dl>
      {iv.confirmed ? (
        <p className="flex items-start gap-2 rounded-lg bg-white border border-emerald-200 p-3 text-base text-emerald-900" data-testid="book-attend-confirmed">
          <UserCheck size={20} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{t('careers.attendConfirmed')}</span>
        </p>
      ) : ask && !sure && (
        <div className="space-y-2 rounded-lg bg-white border border-slate-200 p-3">
          <p className="text-base text-slate-800">{t('careers.attendAsk')}</p>
          <button type="button" className="btn-primary w-full min-h-12 text-base justify-center" disabled={confirming} onClick={onConfirm} data-testid="book-confirm-attend">
            {confirming ? <Loader2 size={18} className="animate-spin" aria-hidden="true" /> : <UserCheck size={18} aria-hidden="true" />}
            {confirming ? t('careers.confirming') : t('careers.confirmAttend')}
          </button>
        </div>
      )}
      {iv.status === 'scheduled' && !sure && (
        <div className="space-y-2 rounded-lg bg-white border border-slate-200 p-3" data-testid="book-form">
          {formDone && <p className="text-base text-slate-800" data-testid="book-form-done">{t('careers.formDone')}</p>}
          <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" disabled={opening} onClick={onForm} data-testid="book-form-open">
            {opening ? <Loader2 size={18} className="animate-spin" aria-hidden="true" /> : <ClipboardList size={18} aria-hidden="true" />}
            {t(formDone ? 'careers.formEdit' : 'careers.formOpen')}
          </button>
        </div>
      )}
      {sure ? (
        <div className="space-y-2 rounded-lg bg-red-50 border border-red-200 p-3" data-testid="book-cancel-confirm">
          <p className="text-base text-red-800" role="alert">{t('careers.cancelSure')}</p>
          <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 w-full min-h-12 text-base justify-center" disabled={cancelling}
            onClick={onCancel} data-testid="book-cancel-yes">
            {cancelling && <Loader2 size={18} className="animate-spin" aria-hidden="true" />}
            {cancelling ? t('careers.cancelling') : t('careers.cancelYes')}
          </button>
          <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" disabled={cancelling} onClick={() => setSure(false)}>{t('careers.cancelNo')}</button>
        </div>
      ) : (
        <div className="space-y-2">
          {canChange ? (
            <>
              <button type="button" className={`${ask ? 'btn-secondary' : 'btn-primary'} w-full min-h-12 text-base justify-center`} onClick={onChange} data-testid="book-change">{t('careers.change')}</button>
              <p className="text-sm text-slate-600">{t('careers.movesLeft', { n: movesLeft })}</p>
            </>
          ) : <p className="text-sm text-slate-700">{t('careers.noMoves')}</p>}
          <button type="button" className="btn-secondary text-red-700 w-full min-h-12 text-base justify-center" onClick={() => setSure(true)} data-testid="book-cancel">{t('careers.cancel')}</button>
        </div>
      )}
    </section>
  )
}

function Slots({ data, onPick, picking, pickingId }) {
  const { t, fmtDate } = useI18n()
  const days = []
  for (const s of data.slots || []) {
    const last = days[days.length - 1]
    if (last && last.date === s.date) last.slots.push(s)
    else days.push({ date: s.date, slots: [s] })
  }
  if (!days.length) return <div className="card"><EmptyState icon={Clock} compact title={t('careers.noSlots')} testid="book-none" /></div>
  return (
    <div className="space-y-4">
      {data.timezone && <p className="text-sm text-slate-600">{t('careers.tzNote', { tz: data.timezone })}</p>}
      {days.map((d) => (
        <section key={d.date} className="space-y-2" aria-labelledby={`day-${d.date}`}>
          <h3 id={`day-${d.date}`} className="text-base font-semibold">{fmtDate(d.date, { weekday: 'long', day: 'numeric', month: 'long' })}</h3>
          <ul className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            {d.slots.map((s) => (
              <li key={s.id}>
                <button type="button" disabled={picking || s.mine} onClick={() => onPick(s.id)} data-testid="book-slot"
                  aria-label={`${t('careers.bookThis', { time: s.label })}${s.mine ? ` (${t('careers.booked')})` : ''}`}
                  className={`w-full rounded-xl border px-3 min-h-14 text-lg font-semibold flex flex-col items-center justify-center ${s.mine ? 'border-emerald-400 bg-emerald-50 text-emerald-900' : 'border-slate-300 bg-white hover:border-brand-400 hover:bg-brand-50'} disabled:cursor-not-allowed`}>
                  <span dir="ltr">{pickingId === s.id ? <Loader2 size={18} className="animate-spin" aria-hidden="true" /> : s.time}</span>
                  {s.mine && <span className="text-xs font-medium">{t('careers.booked')}</span>}
                  {!s.mine && s.place && s.place !== data.slots[0]?.place && <span className="text-xs font-normal text-slate-600 truncate max-w-full" dir="auto">{s.place}</span>}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

export default function InterviewBook() {
  const { token = '' } = useParams()
  const { t, lang } = useI18n()
  const qc = useQueryClient()
  const urlLang = useUrlLang()
  const [qlang, setQlang] = useState(urlLang)
  const [changing, setChanging] = useState(false)
  const [fresh, setFresh] = useState(false)
  const [cancelled, setCancelled] = useState(false)
  const [err, setErr] = useState('')
  const [gone, setGone] = useState('')
  const [pickingId, setPickingId] = useState(null)
  const base = `${INTERVIEW_API}/book/${encodeURIComponent(token)}`
  const q = useQuery({
    queryKey: ['interview-book', token, qlang],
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

  const refresh = () => qc.invalidateQueries({ queryKey: ['interview-book', token] })
  const book = useMutation({
    mutationFn: (slotId) => api.post(base, { slot_id: slotId }, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    onMutate: (slotId) => { setPickingId(slotId); setErr('') },
    onSuccess: () => { setChanging(false); setCancelled(false); setFresh(true); refresh(); try { window.scrollTo({ top: 0, behavior: 'smooth' }) } catch { /* old browsers */ } },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (!fe.slot_id && isGone(e)) { setGone(linkProblem(t, e)); return }
      setErr(fe.slot_id || sayError(e, t('careers.errBook')))
      refresh()
    },
    onSettled: () => setPickingId(null),
  })
  // §70: the candidate confirms they will come
  const confirm = useMutation({
    mutationFn: () => api.post(`${base}/confirm`, {}, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    onSuccess: () => { setErr(''); refresh() },
    onError: (e) => {
      if (isGone(e)) { setGone(linkProblem(t, e)); return }
      setErr(statusOf(e) === 429 ? sayError(e, t('careers.errConfirm')) : t('careers.errConfirm'))
      refresh()
    },
  })
  // §70: a fresh application-form link, then the form
  const navigate = useNavigate()
  const openForm = useMutation({
    mutationFn: () => api.post(`${base}/form`, {}, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    onSuccess: (x) => navigate(x.path),
    onError: (e) => {
      if (isGone(e)) { setGone(linkProblem(t, e)); return }
      setErr(sayError(e, t('careers.errAction')))
    },
  })
  const cancel = useMutation({
    mutationFn: () => api.post(`${base}/cancel`, {}, { ...PUBLIC, params: { lang } }).then((r) => r.data),
    onSuccess: () => { setCancelled(true); setFresh(false); setChanging(false); setErr(''); refresh() },
    onError: (e) => {
      if (statusOf(e) === 410) { setGone(linkProblem(t, e)); return }
      setErr(sayError(e, t('careers.errAction')))
      refresh()
    },
  })

  let body
  if (gone) body = <Notice title={gone} testid="book-link-error" />
  else if (q.isLoading) body = <Loading />
  else if (q.isError) {
    body = isGone(q.error) ? <Notice title={linkProblem(t, q.error)} testid="book-link-error" />
      : <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('careers.errLoad')} />
  } else if (d.closed) {
    body = <Notice title={t('careers.appClosed')} testid="book-closed" />
  } else {
    const r = d.round
    const cur = d.current
    body = (
      <div className="space-y-4" data-testid="book-page">
        {cancelled && <p className="card p-4 text-base border-amber-200 bg-amber-50/60" role="status" data-testid="book-cancelled">{t('careers.cancelled')}</p>}
        {cur && !changing && (
          <Booked iv={cur} round={r} movesLeft={d.moves_left} canChange={d.moves_left > 0} fresh={fresh}
            onChange={() => { setChanging(true); setFresh(false); setErr('') }} onCancel={() => cancel.mutate()} cancelling={cancel.isPending}
            onConfirm={() => confirm.mutate()} confirming={confirm.isPending}
            formDone={!!d.form_submitted} onForm={() => openForm.mutate()} opening={openForm.isPending} />
        )}
        {(!cur || changing) && (r ? (
          <section className="card p-5 space-y-4" aria-labelledby="book-title">
            <div className="space-y-1">
              <h1 id="book-title" className="text-xl font-semibold flex items-center gap-2"><CalendarCheck2 size={22} className="text-brand-600" aria-hidden="true" /> {t('careers.bookTitle')}</h1>
              <p className="text-base break-words" dir="auto">{t('careers.bookHello', { name: d.name || '', job: d.job })}</p>
              <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-600">
                {r.name && <li dir="auto">{t('careers.round', { round: r.name })}</li>}
                {r.mode && <li className="inline-flex items-center gap-1"><MapPin size={14} aria-hidden="true" />{modeText(t, r.mode)}</li>}
                {r.minutes && <li className="inline-flex items-center gap-1"><Clock size={14} aria-hidden="true" />{t('careers.minutes', { n: r.minutes })}</li>}
              </ul>
              {d.slots?.[0]?.place && <p className="text-sm text-slate-600">{t('careers.place', { place: d.slots[0].place })}</p>}
            </div>
            <Problem text={err} testid="book-error" />
            <Slots data={d} onPick={(id) => book.mutate(id)} picking={book.isPending} pickingId={pickingId} />
            {changing && (
              <button type="button" className="btn-secondary w-full min-h-12 text-base justify-center" onClick={() => setChanging(false)}>{t('careers.keepTime')}</button>
            )}
          </section>
        ) : !cur && <div className="card"><EmptyState icon={CalendarCheck2} compact title={t('careers.noRound')} testid="book-no-round" /></div>)}
        {!changing && cur && <Problem text={err} testid="book-error" />}
      </div>
    )
  }
  return <Shell title={t('careers.bookTitle')}>{body}</Shell>
}
