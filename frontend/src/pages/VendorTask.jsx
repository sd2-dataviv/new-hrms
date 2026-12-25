import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, CheckCircle2, Clock, Link2Off, Loader2 } from 'lucide-react'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { focusFirstError, todayISO } from '../services/validate'
import LoadError from '../components/LoadError'
import { PUBLIC, Problem, isGone, statusOf, useLongDate } from '../components/linkCommon'
import { useI18n, LanguagePicker, fillParts } from '../i18n'

// Phase 5 (ONB-05): an outside vendor marks one joiner's step done from an e-mailed link (/api/public/task/{token}).

function Shell({ company, children }) {
  const { t } = useI18n()
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 overflow-x-hidden">
      <header className="bg-white border-b border-slate-200">
        <div className="max-w-xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <p className="text-lg font-semibold flex items-center gap-2 min-w-0" data-testid="vendor-task-company">
            <Building2 size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
            <span className="truncate" dir="auto" title={company || undefined}>{company || t('vendortask.title')}</span>
          </p>
          <LanguagePicker compact save={false} />
        </div>
      </header>
      <main className="max-w-xl mx-auto px-4 py-5 space-y-4 text-base">{children}</main>
    </div>
  )
}

// The link does not open: not valid (404), or expired, replaced or closed (410)
function LinkNotice({ expired }) {
  const { t } = useI18n()
  const Icon = expired ? Clock : Link2Off
  return (
    <section className="card p-5 space-y-2 border-amber-200 bg-amber-50/60" role="alert" data-testid={expired ? 'vendor-task-expired' : 'vendor-task-invalid'}>
      <h1 className="flex items-start gap-2 text-lg font-semibold text-amber-900">
        <Icon size={20} className="mt-1 shrink-0" aria-hidden="true" />
        <span className="min-w-0 break-words">{t(expired ? 'vendortask.goneTitle' : 'vendortask.badTitle')}</span>
      </h1>
      <p className="text-base text-amber-900">{t(expired ? 'vendortask.goneText' : 'vendortask.badText')}</p>
    </section>
  )
}

function TaskCard({ d, company }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const j = d.joiner || {}
  const more = [j.designation, j.site].filter(Boolean).join(', ')
  const late = d.status !== 'done' && !!d.due_date && d.due_date < todayISO()
  return (
    <section className="card p-5 space-y-4" aria-labelledby="vendor-task-title" data-testid="vendor-task">
      <div className="space-y-1.5">
        <p className="text-base text-slate-600">{fillParts(t('vendortask.asks'), { company: <bdi className="font-medium text-slate-800">{company}</bdi> })}</p>
        <h1 id="vendor-task-title" className="text-2xl font-semibold leading-snug break-words" dir="auto" data-testid="vendor-task-title">{d.title}</h1>
        {d.help && <p className="text-base text-slate-700 whitespace-pre-line break-words" dir="auto" data-testid="vendor-task-help">{d.help}</p>}
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-3 border-t border-slate-100 pt-4">
        <div className="sm:col-span-2">
          <dt className="text-sm text-slate-500">{t('vendortask.for')}</dt>
          <dd className="break-words" data-testid="vendor-task-joiner">
            <bdi className="font-semibold">{j.name}</bdi>
            {more && <span className="block text-slate-700"><bdi>{more}</bdi></span>}
          </dd>
        </div>
        <div>
          <dt className="text-sm text-slate-500">{t('vendortask.joining')}</dt>
          <dd className="font-medium" data-testid="vendor-task-joining">{longDate(j.joining_date)}</dd>
        </div>
        <div>
          <dt className="text-sm text-slate-500">{t('vendortask.due')}</dt>
          <dd className="flex flex-wrap items-center gap-2 font-medium" data-testid="vendor-task-due">
            <span>{longDate(d.due_date)}</span>
            {late && (
              <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-sm font-semibold text-amber-800" data-testid="vendor-task-overdue">
                {t('vendortask.overdue')}
              </span>
            )}
          </dd>
        </div>
      </dl>
    </section>
  )
}

function MarkDone({ base, onDone, onAlready, onGone }) {
  const { t } = useI18n()
  const [note, setNote] = useState('')
  const [noteErr, setNoteErr] = useState('')
  const [err, setErr] = useState('')
  const noteProblem = () => { setNoteErr(t('vendortask.noteShort')); setErr(''); focusFirstError() }
  const save = useMutation({
    mutationFn: () => api.post(`${base}/done`, { note: note.trim() }, PUBLIC).then((r) => r.data),
    onSuccess: onDone,
    onError: (e) => {
      const s = statusOf(e)
      if (isGone(e)) { onGone(s); return }
      if (s === 409) { setErr(t('vendortask.already')); onAlready(); return }
      if (s === 422 && fieldErrors(e).note) { noteProblem(); return }
      setErr(errorText(e, t('vendortask.errSave')))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (save.isPending) return
    if (note.trim().length < 3) { noteProblem(); return }
    setNoteErr('')
    setErr('')
    save.mutate()
  }
  return (
    <form className="card p-5 space-y-4" noValidate onSubmit={submit} aria-labelledby="vendor-task-form-title" data-testid="vendor-task-form">
      <div className="space-y-1">
        <h2 id="vendor-task-form-title" className="text-lg font-semibold">{t('vendortask.markTitle')}</h2>
        <p className="text-base text-slate-600">{t('vendortask.markHelp')}</p>
      </div>
      <div>
        <label htmlFor="vendor-task-note" className="label label-req text-base text-slate-800">{t('vendortask.noteLabel')}</label>
        <p id="vendor-task-note-hint" className="text-sm text-slate-600 mb-2">{t('vendortask.noteHint')}</p>
        {/* read-only while saving, not disabled: a note the server sends back can take the focus */}
        <textarea id="vendor-task-note" className="input min-h-[7rem] text-base" rows={4} maxLength={500} dir="auto" required
          value={note} readOnly={save.isPending} onChange={(e) => { setNote(e.target.value); if (noteErr) setNoteErr('') }}
          aria-invalid={noteErr ? true : undefined}
          aria-describedby={noteErr ? 'vendor-task-note-hint vendor-task-note-error' : 'vendor-task-note-hint'} data-testid="vendor-task-note" />
        {noteErr && <p id="vendor-task-note-error" className="text-base text-red-700 mt-1" role="alert" data-testid="vendor-task-note-error">{noteErr}</p>}
      </div>
      <Problem text={err} testid="vendor-task-error" />
      <button type="submit" className="btn-primary w-full min-h-12 text-lg justify-center" disabled={save.isPending} data-testid="vendor-task-mark-done">
        {save.isPending
          ? <Loader2 size={20} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
          : <CheckCircle2 size={20} aria-hidden="true" />}
        {save.isPending ? t('vendortask.saving') : t('vendortask.markDone')}
      </button>
    </form>
  )
}

function DoneCard({ company, note, doneOn, already }) {
  const { t } = useI18n()
  const longDate = useLongDate()
  const head = useRef(null)
  // Marked done just now: the result takes the focus from the form it replaces
  useEffect(() => { if (doneOn || already) head.current?.focus() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <section className="card p-5 space-y-3 border-emerald-200 bg-emerald-50/60" aria-labelledby="vendor-task-done-title" data-testid="vendor-task-done">
      <h2 id="vendor-task-done-title" ref={head} tabIndex={-1}
        className="flex items-center gap-2 rounded-md text-xl font-semibold text-emerald-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40">
        <CheckCircle2 size={24} className="shrink-0" aria-hidden="true" /> {t('vendortask.doneTitle')}
      </h2>
      <p className="text-base leading-relaxed">{fillParts(t('vendortask.thanks'), { company: <bdi>{company}</bdi> })}</p>
      {doneOn && <p className="text-sm text-slate-600" data-testid="vendor-task-done-on">{t('vendortask.doneOn', { date: longDate(doneOn) })}</p>}
      {already && <p className="text-sm text-slate-600" data-testid="vendor-task-already">{t('vendortask.already')}</p>}
      {note && (
        <div className="rounded-lg border border-emerald-100 bg-white px-3 py-2">
          <p className="text-sm text-slate-500">{t('vendortask.yourNote')}</p>
          <p className="text-base whitespace-pre-line break-words" dir="auto" data-testid="vendor-task-done-note">{note}</p>
        </div>
      )}
    </section>
  )
}

export default function VendorTask() {
  const { token = '' } = useParams()
  const { t } = useI18n()
  const qc = useQueryClient()
  const base = `/api/public/task/${encodeURIComponent(token)}`
  const key = ['public-task', token]
  const [gone, setGone] = useState(0)            // 404 / 410 answered to Mark Done
  const [doneOn, setDoneOn] = useState('')       // marked done on this page, today
  const [already, setAlready] = useState(false)  // 409: marked done before (another tab, another person)
  const info = useQuery({
    queryKey: key,
    queryFn: () => api.get(base, PUBLIC).then((r) => r.data),
    retry: (n, e) => !statusOf(e) && n < 1,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
  })
  const d = info.data
  const company = d?.company || t('vendortask.theCompany')
  useEffect(() => {
    if (!d?.title) return undefined
    const old = document.title
    document.title = `${d.title} · ${company}`
    return () => { document.title = old }
  }, [d?.title, company])

  const lost = gone || (info.isError && isGone(info.error) ? statusOf(info.error) : 0)
  let body
  if (lost) body = <LinkNotice expired={lost === 410} />
  else if (info.isLoading) {
    body = (
      <p className="flex items-center gap-2 py-6 text-base text-slate-600" role="status">
        <Loader2 size={20} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> {t('vendortask.loading')}
      </p>
    )
  } else if (info.isError) {
    body = <LoadError error={info.error} onRetry={info.refetch} retrying={info.isFetching} fallback={t('vendortask.errLoad')} testId="vendor-task-load-error" />
  } else {
    body = (
      <>
        <TaskCard d={d} company={company} />
        {d.status === 'done'
          ? <DoneCard company={company} note={d.note} doneOn={doneOn || d.done_at} already={already} />
          : <MarkDone base={base} onGone={setGone}
              onDone={(x) => { qc.setQueryData(key, x); setDoneOn(todayISO()) }}
              onAlready={() => { setAlready(true); qc.invalidateQueries({ queryKey: key }) }} />}
        <p className="text-center text-sm text-slate-600" data-testid="vendor-task-questions">
          {fillParts(t('vendortask.questions'), { company: <bdi>{company}</bdi> })}
        </p>
      </>
    )
  }
  return <Shell company={lost ? '' : d?.company}>{body}</Shell>
}
