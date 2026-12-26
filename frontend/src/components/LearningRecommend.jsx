import { useEffect, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Bell, BellOff, ExternalLink, Lightbulb, Loader2, Play, X } from 'lucide-react'
import api from '../services/api'
import { errorText } from '../services/errors'
import { useI18n } from '../i18n'

/* §75 (§66 phase 9): the employee's side of learning nudges, in the person's language. Recommended for You (up to 5,
 * each with its reason; Start or Open in the outside LMS; Not Interested), the reminders switch of a non-mandatory
 * course, the outside LMS note, and the reminder link's token (?n=) that counts the message as opened. */

const isSafeUrl = (u) => /^https?:\/\//i.test(String(u || ''))

function Reason({ r }) {
  const { t } = useI18n()
  return <span className="chip text-[11px] max-w-full truncate" title={t(`learnnudge.rec.${r.kind}`, { value: r.value })}>{t(`learnnudge.rec.${r.kind}`, { value: r.value })}</span>
}

export function Recommended() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const q = useQuery({ queryKey: ['learning-recommended'], queryFn: () => api.get('/api/learning/me/recommendations').then((r) => r.data.items) })
  const start = useMutation({
    mutationFn: (id) => api.post(`/api/learning/me/recommendations/${id}/start`).then((r) => r.data),
    onSuccess: (a) => {
      toast.success(t('learnnudge.rec.started'))
      qc.invalidateQueries({ queryKey: ['learning-recommended'] })
      qc.invalidateQueries({ queryKey: ['learning-me'] })
      navigate(`/learning/${a.id}`)
    },
    onError: (e) => toast.error(errorText(e, t('learnnudge.error'))),
  })
  const hide = useMutation({
    mutationFn: (id) => api.post(`/api/learning/me/recommendations/${id}/hide`).then((r) => r.data),
    onSuccess: () => { toast.success(t('learnnudge.rec.hidden')); qc.invalidateQueries({ queryKey: ['learning-recommended'] }) },
    onError: (e) => toast.error(errorText(e, t('learnnudge.error'))),
  })
  if (q.isLoading || q.isError || !q.data?.length) return null
  return (
    <section aria-labelledby="lrn-rec" className="space-y-2" data-testid="lrn-recommended">
      <div>
        <h2 id="lrn-rec" className="section-title flex items-center gap-1.5"><Lightbulb size={16} className="text-brand-600" aria-hidden="true" /> {t('learnnudge.rec.title')}</h2>
        <p className="text-xs text-slate-500">{t('learnnudge.rec.intro')}</p>
      </div>
      <ul className="space-y-2">
        {q.data.map((c) => (
          <li key={c.course_id} className="card p-3.5 space-y-2" data-testid={`lrn-rec-${c.course_id}`}>
            <div className="flex items-start gap-2">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-slate-900 break-words" dir="auto">{c.title}</p>
                <p className="text-xs text-slate-500 flex flex-wrap items-center gap-x-2 gap-y-1 mt-0.5">
                  {c.category && <span>{t(`learning.cat.${c.category}`)}</span>}
                  {c.est_minutes && <span>{t('learning.minutes', { n: c.est_minutes })}</span>}
                  <span>{t('learnnudge.optional')}</span>
                </p>
              </div>
              <button type="button" className="btn-icon text-slate-500 hover:text-slate-700" onClick={() => hide.mutate(c.course_id)}
                aria-label={`${t('learnnudge.rec.hide')}: ${c.title}`} title={t('learnnudge.rec.hide')} disabled={hide.isPending} data-testid={`lrn-rec-hide-${c.course_id}`}>
                <X size={16} aria-hidden="true" />
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">{c.reasons.map((r, i) => <Reason key={i} r={r} />)}</div>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-primary text-sm min-h-11 sm:min-h-0" onClick={() => start.mutate(c.course_id)} disabled={start.isPending}
                data-testid={`lrn-rec-start-${c.course_id}`}>
                {start.isPending && start.variables === c.course_id ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Play size={14} aria-hidden="true" />} {t('learnnudge.rec.start')}
              </button>
              {c.lms?.url && isSafeUrl(c.lms.url) && (
                <a href={c.lms.url} target="_blank" rel="noopener noreferrer" className="btn-secondary text-sm min-h-11 sm:min-h-0">
                  <ExternalLink size={14} aria-hidden="true" /> {t('learnnudge.lms.open', { name: c.lms.name })}
                </a>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

// The reminders of one course: a non-mandatory course can be stopped and restarted; a mandatory one says why not.
export function RemindersSwitch({ a, compact = false }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: (on) => api.put(`/api/learning/courses/${a.course_id}/reminders`, { on }).then((r) => r.data),
    onSuccess: (d) => {
      toast.success(t(d.reminders_on ? 'learnnudge.reminders.restarted' : 'learnnudge.reminders.stopped'))
      qc.invalidateQueries({ queryKey: ['learning-me'] })
      qc.invalidateQueries({ queryKey: ['learning-course'] })
    },
    onError: (e) => toast.error(errorText(e, t('learnnudge.error'))),
  })
  if (a.mandatory) {
    return compact ? null : <p className="text-xs text-slate-500" data-testid="lrn-reminders-mandatory">{t('learnnudge.reminders.mandatory')}</p>
  }
  const on = a.reminders_on !== false
  const label = t(on ? 'learnnudge.reminders.stop' : 'learnnudge.reminders.restart')
  if (compact) {
    return (
      <button type="button" className="btn-icon text-slate-500 hover:text-slate-700" onClick={() => save.mutate(!on)} disabled={save.isPending}
        aria-label={`${label}: ${a.title}`} title={label} data-testid={`lrn-reminders-${a.id}`}>
        {on ? <Bell size={16} aria-hidden="true" /> : <BellOff size={16} aria-hidden="true" />}
      </button>
    )
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500" data-testid="lrn-reminders">
      {!on && <span>{t('learnnudge.reminders.off_note')}</span>}
      <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => save.mutate(!on)} disabled={save.isPending}
        data-testid="lrn-reminders-toggle">
        {save.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : on ? <BellOff size={13} aria-hidden="true" /> : <Bell size={13} aria-hidden="true" />} {label}
      </button>
    </div>
  )
}

export function LmsNote({ lms }) {
  const { t } = useI18n()
  if (!lms) return null
  return (
    <div className="rounded-lg bg-brand-50 p-3 text-sm text-brand-900 space-y-2" role="note" data-testid="lrn-lms-note">
      <p>{t('learnnudge.lms.note', { name: lms.name })}</p>
      {lms.url && isSafeUrl(lms.url) && (
        <a href={lms.url} target="_blank" rel="noopener noreferrer" className="btn-primary text-sm min-h-11 sm:min-h-0 inline-flex">
          <ExternalLink size={14} aria-hidden="true" /> {t('learnnudge.lms.open', { name: lms.name })}
        </a>
      )}
    </div>
  )
}

// A reminder's link (?n=<token>): counted as opened once, then the address is tidied.
export function useOpenedToken() {
  const [params, setParams] = useSearchParams()
  const token = params.get('n')
  const sent = useRef('')
  useEffect(() => {
    if (!token || sent.current === token) return
    sent.current = token
    api.post('/api/learning/nudges/opened', { token }).catch(() => {})
    const next = new URLSearchParams(params)
    next.delete('n')
    setParams(next, { replace: true })
  }, [token]) // eslint-disable-line react-hooks/exhaustive-deps
}
