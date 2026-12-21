import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, XCircle, Loader2, Gift, Timer, CalendarClock, RotateCw } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import EmptyState from './EmptyState'
import LoadingSpinner from './LoadingSpinner'
import { checkField, invalidProps } from '../services/validate'
import { useI18n } from '../i18n'

const DAY = { weekday: 'short', day: 'numeric', month: 'short' }
const REASONS = { 'Weekly off': 'lv.reason.weekly_off', Holiday: 'lv.reason.holiday' }
// "Holiday: Diwali" keeps the holiday's own name
const reasonText = (t, r = '') => (REASONS[r] ? t(REASONS[r]) : r.startsWith('Holiday: ') ? `${t('lv.reason.holiday')}: ${r.slice(9)}` : r)
const claimStatus = (t, s) => (['pending', 'approved', 'rejected'].includes(s) ? t(`lv.st.${s}`) : s)

const CLAIM_BADGE = {
  pending: 'bg-amber-50 text-amber-700 ring-amber-600/20',
  approved: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15',
  rejected: 'bg-red-50 text-red-700 ring-red-600/15',
}

/* Comp-off balance and this month's short-leave allowance, beside the day balances. */
export function ExtrasCards({ employeeId }) {
  const { t, fmtDate } = useI18n()
  const { data } = useQuery({
    queryKey: ['leave-extras', employeeId],
    queryFn: () => api.get(`/api/leaves/extras/${employeeId}`).then((r) => r.data),
    enabled: !!employeeId,
  })
  if (!data) return null
  const { comp_off: co, short } = data
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4" data-testid="leave-extras">
      <div className="card p-5">
        <div className="flex items-start justify-between gap-3 mb-2">
          <p className="min-w-0 text-sm font-medium text-slate-700">{t('lv.type.comp_off')}</p>
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-[10px] bg-violet-50 text-violet-700"><Gift size={18} aria-hidden="true" /></span>
        </div>
        <div className="flex items-end justify-between gap-2">
          <span className="text-2xl font-semibold text-slate-900 tabular-nums" data-testid="comp-off-left">{co.remaining_days}</span>
          <span className="text-sm text-slate-500">{t('lv.x.to_use')}</span>
        </div>
        <p className="text-xs text-slate-500 mt-2">
          {co.next_expiry ? t('lv.x.expires', { date: fmtDate(co.next_expiry, DAY) }) : t('lv.x.earned_by')}
        </p>
      </div>
      <div className="card p-5">
        <div className="flex items-start justify-between gap-3 mb-2">
          <p className="min-w-0 text-sm font-medium text-slate-700">{t('lv.x.short')}</p>
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-[10px] bg-amber-50 text-amber-700"><Timer size={18} aria-hidden="true" /></span>
        </div>
        <div className="flex items-end justify-between gap-2">
          <span className="text-2xl font-semibold text-slate-900 tabular-nums" data-testid="short-left">{t('lv.x.h', { n: short.remaining_hours })}</span>
          <span className="text-sm text-slate-500">{t('lv.x.of_h', { n: short.hours_per_month })}</span>
        </div>
        <p className="text-xs text-slate-500 mt-2">{t('lv.x.short_hint')}</p>
      </div>
    </div>
  )
}

/* The employee's side: worked holidays / weekly offs to claim, and their claims. */
export function CompOffPanel() {
  const { t, fmtDate } = useI18n()
  const fmt = (iso) => fmtDate(iso, DAY)
  const qc = useQueryClient()
  const { data: eligible = [], isLoading } = useQuery({
    queryKey: ['comp-off-eligible'],
    queryFn: () => api.get('/api/leaves/comp-off/eligible').then((r) => r.data),
  })
  const { data: mine = [] } = useQuery({
    queryKey: ['comp-off', 'mine'],
    queryFn: () => api.get('/api/leaves/comp-off?scope=mine').then((r) => r.data),
  })
  const claim = useMutation({
    mutationFn: (day) => api.post('/api/leaves/comp-off/claim', { worked_date: day }).then((r) => r.data),
    onSuccess: (c) => {
      toast.success(t('lv.c.claimed', { n: c.days, date: fmt(c.worked_date) }))
      qc.invalidateQueries({ queryKey: ['comp-off-eligible'] })
      qc.invalidateQueries({ queryKey: ['comp-off'] })
    },
    onError: (e) => toast.error(errorText(e, t('lv.c.claim_failed'))),
  })
  return (
    <div className="space-y-4">
      <div className="card p-5">
        <h3 className="section-title flex items-center gap-2"><CalendarClock size={16} /> {t('lv.c.title')}</h3>
        <p className="text-sm text-slate-500 mb-3">
          {t('lv.c.hint')}
        </p>
        {isLoading ? <LoadingSpinner size="sm" /> : eligible.length === 0 ? (
          <EmptyState icon={CalendarClock} title={t('lv.c.nothing')} testid="comp-off-none" compact />
        ) : (
          <ul className="divide-y divide-slate-100" data-testid="comp-off-eligible">
            {eligible.map((e) => (
              <li key={e.date} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                <span className="font-medium text-slate-900 w-32">{fmt(e.date)}</span>
                <span className="text-slate-600 flex-1">{t('lv.c.worked', { reason: reasonText(t, e.reason), h: Math.floor(e.worked_minutes / 60), m: String(e.worked_minutes % 60).padStart(2, '0') })}</span>
                <span className="text-slate-700 font-medium">{t('lv.c.day', { n: e.days })}</span>
                <button className="btn-primary text-xs" disabled={claim.isPending} onClick={() => claim.mutate(e.date)}>
                  {t('lv.c.claim')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="card p-5">
        <h3 className="section-title">{t('lv.c.mine')}</h3>
        {mine.length === 0 ? <EmptyState icon={Gift} title={t('lv.c.none')} compact /> : (
          <ul className="divide-y divide-slate-100" data-testid="comp-off-mine">
            {mine.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                <span className="font-medium text-slate-900 w-32">{fmt(c.worked_date)}</span>
                <span className="text-slate-700">{t('lv.c.day', { n: c.days })}</span>
                <span className={`chip ${CLAIM_BADGE[c.status] || 'bg-slate-100 text-slate-600'}`}>{claimStatus(t, c.status)}</span>
                <span className="text-slate-500 flex-1">
                  {c.status === 'approved' && t('lv.c.used', { n: c.used_days, date: fmt(c.expires_on) })}
                  {c.decision_note && ` · "${c.decision_note}"`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

/* The approver's side: comp-off claims to decide (manager: their team; HR: everyone). */
export function CompOffQueue() {
  const { t, fmtDate } = useI18n()
  const fmt = (iso) => fmtDate(iso, DAY)
  const qc = useQueryClient()
  const { data: claims = [] } = useQuery({
    queryKey: ['comp-off', 'team'],
    queryFn: () => api.get('/api/leaves/comp-off?scope=team&status=pending').then((r) => r.data),
  })
  const decide = useMutation({
    mutationFn: ({ id, ok }) => api.post(`/api/leaves/comp-off/${id}/${ok ? 'approve' : 'reject'}`, {}).then((r) => r.data),
    onSuccess: (c) => {
      toast.success(c.status === 'approved' ? t('lv.q.approved') : c.status === 'rejected' ? t('lv.q.rejected') : c.status)
      qc.invalidateQueries({ queryKey: ['comp-off'] })
    },
    onError: (e) => toast.error(errorText(e, t('lv.q.failed'))),
  })
  if (!claims.length) return null
  return (
    <div className="card overflow-hidden" data-testid="comp-off-queue">
      <div className="px-4 py-2.5 bg-violet-50 border-b border-violet-100 text-xs font-medium text-violet-700">
        {claims.length === 1 ? t('lv.q.awaiting_one') : t('lv.q.awaiting', { n: claims.length })}
      </div>
      <ul className="divide-y divide-slate-100">
        {claims.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
            <span className="font-medium text-slate-900 w-44 max-w-full truncate" title={c.employee_name}>{c.employee_name}</span>
            <span className="text-slate-600 flex-1">{t('lv.q.worked', { date: fmt(c.worked_date), reason: reasonText(t, c.reason), n: c.days })}</span>
            <button onClick={() => decide.mutate({ id: c.id, ok: true })} disabled={decide.isPending}
              className="inline-flex items-center gap-1 min-h-10 sm:min-h-0 rounded-lg px-2.5 py-1.5 text-xs font-medium bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20 hover:bg-emerald-100 disabled:opacity-50"
              aria-label={t('lv.q.approve_for', { name: c.employee_name })}>
              <CheckCircle2 size={13} /> {t('lv.approve')}
            </button>
            <button onClick={() => decide.mutate({ id: c.id, ok: false })} disabled={decide.isPending}
              className="inline-flex items-center gap-1 min-h-10 sm:min-h-0 rounded-lg px-2.5 py-1.5 text-xs font-medium bg-red-50 text-red-700 ring-1 ring-inset ring-red-600/15 hover:bg-red-100 disabled:opacity-50"
              aria-label={t('lv.q.reject_for', { name: c.employee_name })}>
              <XCircle size={13} /> {t('lv.reject')}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* HR: carry unused leave into the new year (also runs by itself on 1 January). */
export function YearEndButton() {
  const { t } = useI18n()
  const [year, setYear] = useState(new Date().getFullYear() + (new Date().getMonth() === 11 ? 1 : 0))
  const [err, setErr] = useState('')
  const run = useMutation({
    mutationFn: () => api.post('/api/leaves/year-end', { year: Number(year) }).then((r) => r.data),
    onSuccess: (r) => toast.success(t('lv.y.done', { days: r.days_carried, from: r.from_year, year: r.year, n: r.employees_changed }),
      { duration: 6000 }),
    onError: (e) => toast.error(errorText(e, t('lv.y.failed'))),
  })
  return (
    <form className="card p-5 flex flex-wrap items-end gap-3" data-testid="year-end" noValidate
      onSubmit={(e) => {
        e.preventDefault()
        const m = checkField(year, { required: true, label: t('lv.y.into'), integer: true, number: true })
        setErr(m)
        if (!m) run.mutate()
      }}>
      {/* a full row on a phone, so the hint is not squeezed beside the year */}
      <div className="flex-1 basis-full sm:basis-0 min-w-0 sm:min-w-[16rem]">
        <p className="text-sm font-semibold text-slate-900">{t('lv.y.title')}</p>
        <p className="text-xs text-slate-500">{t('lv.y.hint')}</p>
      </div>
      <div>
        <label className="label label-req" htmlFor="ye-year">{t('lv.y.into')}</label>
        <input id="ye-year" type="number" inputMode="numeric" step={1} className="input w-24" value={year}
          onChange={(e) => { setYear(e.target.value); setErr('') }} {...invalidProps('ye-year', err)} />
        {err && <p id="ye-year-error" className="field-error" role="alert">{err}</p>}
      </div>
      <button type="submit" className="btn-secondary" disabled={run.isPending}>
        {run.isPending ? <Loader2 size={15} className="animate-spin" /> : <RotateCw size={15} />} {t('lv.y.run')}
      </button>
    </form>
  )
}
