import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { GraduationCap, ChevronRight, CheckCircle2, Settings2, Download, Loader2, Users, Presentation, RotateCcw } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'
import { splitErrors, FormError } from '../components/expenseCommon'
import { useI18n } from '../i18n'
import { InductionNudge, StateBadge, downloadCertificate, dueText, useDay } from '../components/learningCommon'
import { downloadPdf } from '../components/esignCommon'
import EmptyState from '../components/EmptyState'
import { FieldError } from '../components/journeyCommon'
import { focusFirstError, invalidProps, todayISO } from '../services/validate'

/* Roadmap 34 J: /learning. My courses (overdue first), my team's (managers: status, assign, one more attempt),
 * and the classroom sessions I train (mark who came: present = passed). In the person's language. */

function CourseRow({ a }) {
  const { t } = useI18n()
  const day = useDay()
  const done = a.status === 'passed' || a.status === 'expired'
  return (
    <li className="card p-3.5 flex items-center gap-3 min-h-11" data-testid={`lrn-row-${a.id}`}>
      {done ? <CheckCircle2 size={18} className="text-emerald-600 shrink-0" aria-hidden="true" />
        : <GraduationCap size={18} className="text-brand-600 shrink-0" aria-hidden="true" />}
      <Link to={`/learning/${a.id}`} className="min-w-0 flex-1 hover:text-brand-700">
        <p className="font-medium text-slate-900 break-words" dir="auto">{a.title}</p>
        <p className="text-xs text-slate-500 flex flex-wrap items-center gap-x-2 gap-y-1 mt-0.5">
          <StateBadge state={a.state} />
          {a.category && <span>{t(`learning.cat.${a.category}`)}</span>}
          {!done && a.due_on && <span className={a.state === 'overdue' ? 'text-red-700' : ''}>{dueText(a, t, day)}</span>}
          {!done && a.est_minutes && <span>{t('learning.minutes', { n: a.est_minutes })}</span>}
          {!done && a.required_before_work && <span className="text-red-700 font-medium">{t('learning.before_work')}</span>}
          {done && a.score != null && <span>{t('learning.score', { score: a.score })}</span>}
          {done && <span>{a.valid_until ? t('learning.valid_until', { day: day(a.valid_until) }) : t('learning.no_expiry')}</span>}
        </p>
      </Link>
      {done && a.certificate_no ? (
        <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={async () => { const e = await downloadCertificate(a); if (e) toast.error(e) }}
          aria-label={t('learning.download')} data-testid={`lrn-cert-${a.id}`}>
          <Download size={14} aria-hidden="true" /> <span className="hidden sm:inline">{t('learning.certificate')}</span>
        </button>
      ) : <ChevronRight size={16} className="text-slate-400 shrink-0 rtl:rotate-180" aria-hidden="true" />}
    </li>
  )
}

function Mine({ data }) {
  const { t } = useI18n()
  return (
    <div className="space-y-5">
      <InductionNudge />
      <section aria-labelledby="lrn-due" className="space-y-2">
        <h2 id="lrn-due" className="section-title">{t('learning.due')}</h2>
        {data.due.length ? <ul className="space-y-2">{data.due.map((a) => <CourseRow key={a.id} a={a} />)}</ul>
          : <div className="card"><EmptyState compact icon={CheckCircle2} title={t('learning.none_due')} testid="lrn-none-due" /></div>}
      </section>
      <section aria-labelledby="lrn-done" className="space-y-2">
        <h2 id="lrn-done" className="section-title">{t('learning.done')}</h2>
        {data.done.length ? <ul className="space-y-2">{data.done.map((a) => <CourseRow key={a.id} a={a} />)}</ul>
          : <div className="card"><EmptyState compact icon={GraduationCap} title={t('learning.none_done')} /></div>}
      </section>
    </div>
  )
}

function AssignForm({ people, onDone }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const courses = useQuery({ queryKey: ['learning-courses'], queryFn: () => api.get('/api/learning/courses').then((r) => r.data) })
  const [course, setCourse] = useState('')
  const [who, setWho] = useState([])
  const [due, setDue] = useState('')
  const [err, setErr] = useState('')
  const [errors, setErrors] = useState({})
  const send = useMutation({
    mutationFn: () => api.post('/api/learning/assign', { course_id: Number(course), employee_ids: who, due_on: due || null }).then((r) => r.data),
    onSuccess: (d) => { toast.success(t('learning.team.assigned', { n: d.assigned, skipped: d.skipped })); qc.invalidateQueries({ queryKey: ['learning-team'] }); onDone() },
    onError: (e) => {
      const r = splitErrors(e, ['course_id', 'employee_ids', 'due_on'], 'Could not assign the course')
      setErrors(r.fields)
      setErr(r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!course) errs.course_id = t('learning.team.pick')
    if (!who.length) errs.employee_ids = t('learning.team.pick_people')
    if (due && due < todayISO()) errs.due_on = "The due date can't be in the past"
    setErrors(errs)
    setErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    send.mutate()
  }
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" data-testid="lrn-assign-form">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="label label-req" htmlFor="lrn-a-course">{t('learning.team.course')}</label>
          <select id="lrn-a-course" className="input min-h-11 sm:min-h-0" value={course} {...invalidProps('lrn-a-course', errors.course_id)}
            onChange={(e) => { setCourse(e.target.value); setErrors((x) => ({ ...x, course_id: undefined })) }}>
            <option value="">{t('learning.team.pick')}</option>
            {(courses.data || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
          <FieldError id="lrn-a-course-error" text={errors.course_id} />
        </div>
        <div>
          <label className="label" htmlFor="lrn-a-due">{t('learning.team.due')}</label>
          <input id="lrn-a-due" type="date" className="input min-h-11 sm:min-h-0" value={due} min={todayISO()} {...invalidProps('lrn-a-due', errors.due_on)}
            onChange={(e) => { setDue(e.target.value); setErrors((x) => ({ ...x, due_on: undefined })) }} />
          <FieldError id="lrn-a-due-error" text={errors.due_on} />
        </div>
      </div>
      <fieldset aria-describedby={errors.employee_ids ? 'lrn-a-who-error' : undefined}>
        <legend className="label label-req">{t('learning.team.people')}</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1">
          {people.map((p) => (
            <label key={p.employee_id} className="flex items-center gap-2 min-h-11 sm:min-h-0 text-sm">
              <input type="checkbox" checked={who.includes(p.employee_id)} {...(people[0] === p ? invalidProps('lrn-a-who', errors.employee_ids) : {})}
                onChange={(e) => { setWho(e.target.checked ? [...who, p.employee_id] : who.filter((x) => x !== p.employee_id)); setErrors((x) => ({ ...x, employee_ids: undefined })) }} />
              <span dir="auto" className="min-w-0 [overflow-wrap:anywhere]">{p.name}</span>
            </label>
          ))}
        </div>
        <FieldError id="lrn-a-who-error" text={errors.employee_ids} />
      </fieldset>
      <FormError text={err} />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending}>
        {send.isPending && <Loader2 size={14} className="animate-spin" />} {t('learning.team.send')}
      </button>
    </form>
  )
}

function Team() {
  const { t } = useI18n()
  const day = useDay()
  const qc = useQueryClient()
  const [assigning, setAssigning] = useState(false)
  const q = useQuery({ queryKey: ['learning-team'], queryFn: () => api.get('/api/learning/team').then((r) => r.data) })
  const retry = useMutation({
    mutationFn: (id) => api.post(`/api/learning/assignments/${id}/retry`).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['learning-team'] }),
    onError: (e) => toast.error(errorText(e, 'Could not allow another attempt')),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const people = q.data.people || []
  return (
    <div className="space-y-3">
      {people.length > 0 && !assigning && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAssigning(true)} data-testid="lrn-assign">
          {t('learning.team.assign')}
        </button>
      )}
      {assigning && <AssignForm people={people} onDone={() => setAssigning(false)} />}
      {!people.length ? <div className="card"><EmptyState icon={Users} title={t('learning.team.none')} /></div> : (
        <ul className="space-y-2">
          {people.map((p) => (
            <li key={p.employee_id} className="card p-3.5 space-y-2" data-testid={`lrn-team-${p.employee_id}`}>
              <div className="flex flex-wrap items-center gap-2">
                <p className="font-medium text-slate-900 me-auto" dir="auto">{p.name}</p>
                <span className="text-xs text-slate-600">{t('learning.team.open', { n: p.open })}</span>
                {p.overdue > 0 && <span className="text-xs text-red-700">{t('learning.team.overdue', { n: p.overdue })}</span>}
                <span className="text-xs text-emerald-700">{t('learning.team.passed', { n: p.passed })}</span>
              </div>
              {p.courses.length > 0 && (
                <ul className="divide-y divide-slate-100">
                  {p.courses.map((a) => (
                    <li key={a.id} className="flex flex-wrap items-center gap-2 py-1.5 text-sm">
                      <span className="flex-1 min-w-0 break-words" dir="auto">{a.title}</span>
                      <StateBadge state={a.state} />
                      {a.status !== 'passed' && a.due_on && <span className="text-xs text-slate-500">{dueText(a, t, day)}</span>}
                      {a.status === 'failed' && a.attempts_left === 0 && (
                        <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => retry.mutate(a.id)} disabled={retry.isPending}>
                          <RotateCcw size={13} aria-hidden="true" /> {t('learning.team.retry')}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function SessionMark({ s }) {
  const { t, fmtDate, fmtTime } = useI18n()
  const qc = useQueryClient()
  const [marks, setMarks] = useState(() => Object.fromEntries(s.attendees.map((x) => [x.employee_id, { present: x.present ?? true, score: x.score ?? '' }])))
  const [bad, setBad] = useState({})
  const submit = () => {
    const errs = {}
    for (const [id, m] of Object.entries(marks)) {
      if (m.score !== '' && m.score != null && !(Number(m.score) >= 0 && Number(m.score) <= 100)) errs[id] = 'A score is 0 to 100'
    }
    setBad(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => api.post(`/api/learning/sessions/${s.id}/mark`, {
      marks: Object.entries(marks).map(([id, m]) => ({ employee_id: Number(id), present: m.present, score: m.score === '' ? null : Number(m.score) })),
    }).then((r) => r.data),
    onSuccess: (d) => { toast.success(t('learning.s.saved', { n: d.passed })); qc.invalidateQueries({ queryKey: ['learning-me'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not save who came')),
  })
  return (
    <li className="card p-3.5 space-y-2" data-testid={`lrn-session-${s.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-medium text-slate-900 me-auto" dir="auto">{s.course}</p>
        <span className="text-xs text-slate-500">{fmtDate(s.starts_at, { day: 'numeric', month: 'short' })} {fmtTime(s.starts_at)}</span>
        <span className="text-xs">{t(`learning.s.status.${s.status}`)}</span>
        <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0"
          onClick={async () => { const e = await downloadPdf(`/api/learning/sessions/${s.id}/sheet.pdf`, `training-attendance-${s.id}.pdf`); if (e) toast.error(e) }}>
          <Download size={13} aria-hidden="true" /> {t('learning.s.sheet')}
        </button>
      </div>
      {s.status !== 'cancelled' && (
        <>
          <p className="text-xs font-semibold text-slate-600">{t('learning.s.mark')}</p>
          <ul className="divide-y divide-slate-100">
            {s.attendees.map((x) => (
              <li key={x.employee_id} className="flex flex-wrap items-center gap-3 py-1.5 text-sm">
                <label className="flex items-center gap-2 flex-1 min-w-0 min-h-11 sm:min-h-0">
                  <input type="checkbox" checked={!!marks[x.employee_id]?.present}
                    onChange={(e) => setMarks({ ...marks, [x.employee_id]: { ...marks[x.employee_id], present: e.target.checked } })} />
                  <span dir="auto">{x.name}</span> <span className="sr-only">{t('learning.s.present')}</span>
                </label>
                <div>
                  <input type="number" min={0} max={100} step={1} inputMode="numeric" className="input w-24 min-h-11 sm:min-h-0" dir="ltr" placeholder="%" aria-label={`${t('learning.s.score')}: ${x.name}`}
                    {...invalidProps(`lrn-score-${s.id}-${x.employee_id}`, bad[x.employee_id])}
                    value={marks[x.employee_id]?.score ?? ''} onChange={(e) => { setMarks({ ...marks, [x.employee_id]: { ...marks[x.employee_id], score: e.target.value } }); setBad((b) => ({ ...b, [x.employee_id]: undefined })) }} />
                  <FieldError id={`lrn-score-${s.id}-${x.employee_id}-error`} text={bad[x.employee_id]} />
                </div>
              </li>
            ))}
          </ul>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={submit} disabled={save.isPending || !s.attendees.length}>
            {save.isPending && <Loader2 size={14} className="animate-spin" />} {t('learning.s.save')}
          </button>
        </>
      )}
    </li>
  )
}

export default function Learning() {
  const { t } = useI18n()
  const { user } = useAuth() || {}
  const [params, setParams] = useSearchParams()
  const q = useQuery({ queryKey: ['learning-me'], queryFn: () => api.get('/api/learning/me').then((r) => r.data) })
  const manager = user?.role === 'manager' || user?.role === 'admin'
  const trainer = (q.data?.trainer_sessions || []).length > 0
  const tabs = [['mine', t('learning.tab.mine'), GraduationCap], ...(manager ? [['team', t('learning.tab.team'), Users]] : []),
    ...(trainer ? [['sessions', t('learning.tab.sessions'), Presentation]] : [])]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'mine'
  return (
    <div className="space-y-5 max-w-3xl" data-testid="learning-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 me-auto">
          <h1 className="page-title">{t('learning.title')}</h1>
          <p className="text-sm text-slate-500 mt-0.5">{t('learning.intro')}</p>
        </div>
        {user?.role === 'admin' && (
          <Link to="/learning/admin" className="btn-secondary min-h-11 sm:min-h-0" data-testid="lrn-manage">
            <Settings2 size={15} aria-hidden="true" /> {t('learning.manage')}
          </Link>
        )}
      </div>
      {tabs.length > 1 && (
        <div className="flex gap-1 border-b border-slate-200 overflow-x-auto whitespace-nowrap" role="tablist">
          {tabs.map(([k, label, Icon]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} data-testid={`lrn-tab-${k}`}
              className={`px-3 py-2 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px inline-flex items-center gap-1.5 ${tab === k ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
              onClick={() => setParams(k === 'mine' ? {} : { tab: k })}>
              <Icon size={14} aria-hidden="true" /> {label}
            </button>
          ))}
        </div>
      )}
      {tab === 'team' ? <Team /> : q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('learning.error')} />
      ) : tab === 'sessions' ? (
        <ul className="space-y-2">{q.data.trainer_sessions.map((s) => <SessionMark key={s.id} s={s} />)}</ul>
      ) : <Mine data={q.data} />}
    </div>
  )
}
