import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { CalendarDays, CheckCircle2, XCircle, Clock3, AlertTriangle, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { hijri, useHijri } from '../services/hijri'
import { useI18n } from '../i18n'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import { FormError, splitErrors } from '../components/expenseCommon'
import { checkForm, focusFirstError, invalidProps, isoDaysFromToday, todayISO } from '../services/validate'
import { useAuth } from '../context/AuthContext'
import { CompOffPanel, CompOffQueue, ExtrasCards, YearEndButton } from '../components/LeaveExtras'
import SavedCopyNote from '../components/SavedCopyNote'
import { withSavedCopy } from '../services/savedCopy'
import EmployeePick, { usePick } from '../components/EmployeePick'

const LEAVE_COLORS = {
  sick:    { bg: 'bg-red-50',    text: 'text-red-700',    bar: 'bg-red-400' },
  casual:  { bg: 'bg-blue-50',   text: 'text-blue-700',   bar: 'bg-blue-400' },
  earned:  { bg: 'bg-green-50',  text: 'text-green-700',  bar: 'bg-green-400' },   // stored as 'earned'
  comp_off: { bg: 'bg-violet-50', text: 'text-violet-700', bar: 'bg-violet-400' },
  short:   { bg: 'bg-amber-50',  text: 'text-amber-700',  bar: 'bg-amber-400' },
  wfh:     { bg: 'bg-sky-50',    text: 'text-sky-700',    bar: 'bg-sky-400' },
}

const typeLabel = (t, k) => (LEAVE_COLORS[k] ? t(`lv.type.${k}`) : k)
const statusLabel = (t, s) => (['pending', 'pending_hr', 'approved', 'rejected', 'cancelled'].includes(s) ? t(`lv.st.${s}`) : s)

const STATUS_BADGE = {
  pending:  'bg-yellow-100 text-yellow-700',
  pending_hr: 'bg-orange-100 text-orange-700',
  approved: 'bg-green-100 text-green-700',
  rejected: 'bg-red-100 text-red-700',
  cancelled: 'bg-slate-100 text-slate-600',
}

function BalanceCards({ employeeId }) {
  const { t } = useI18n()
  // 34 E1: kept for offline viewing
  const { data: got, isLoading } = useQuery({
    queryKey: ['leave-balance', employeeId],
    queryFn: () => withSavedCopy('leave-balance', employeeId, () => api.get(`/api/leaves/balance/${employeeId}`).then((r) => r.data)),
  })
  const balances = got?.data || []

  if (isLoading) return <LoadingSpinner />

  return (
    <div className="space-y-4">
    <SavedCopyNote at={got?.savedAt} testId="leave-balance-saved-copy" />
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
      {balances.map((b) => {
        const c = LEAVE_COLORS[b.leave_type] || LEAVE_COLORS.casual
        const pct = b.total_days > 0 ? Math.round((b.remaining_days / b.total_days) * 100) : 0
        return (
          <div key={b.leave_type} className={`rounded-xl p-5 ${c.bg} border border-white shadow-sm`}>
            <p className={`text-xs font-semibold uppercase tracking-wide ${c.text} mb-3`}>{typeLabel(t, b.leave_type)}</p>
            <div className="flex items-end justify-between mb-2">
              <span className={`text-3xl font-bold ${c.text}`}>{b.remaining_days}</span>
              <span className="text-sm text-slate-500">{t('lv.of_days', { n: b.total_days })}</span>
            </div>
            <div className="w-full bg-white/60 rounded-full h-2 mb-2">
              <div className={`${c.bar} h-2 rounded-full`} style={{ width: `${pct}%` }} />
            </div>
            <div className="flex justify-between text-xs text-slate-500 mt-1">
              <span>{t('lv.used', { n: b.used_days })}{b.carried_days > 0 ? t('lv.carried', { n: b.carried_days }) : ''}</span>
              {b.lop_days > 0 && <span className="text-red-500">{t('lv.lop', { n: b.lop_days })}</span>}
            </div>
          </div>
        )
      })}
    </div>
    <ExtrasCards employeeId={employeeId} />
    </div>
  )
}

// "1", "0.5 (first half)", ...
const daysText = (t, r) => (r.hours ? t('lv.hours', { n: r.hours, from: (r.start_time || '').slice(0, 5), to: (r.end_time || '').slice(0, 5) })
  : r.half_day ? t(r.half_day === 'first' ? 'lv.half_first' : 'lv.half_second') : `${+r.days_requested}`)

const BLANK = { leave_type: 'casual', start_date: '', end_date: '', reason: '', half_day: '', start_time: '', end_time: '' }
const LEAVE_FIELDS = ['employee_id', 'leave_type', 'start_date', 'end_date', 'reason', 'half_day', 'start_time', 'end_time']
const toHours = (a, b) => { const m = (v) => { const [h, mi] = v.split(':').map(Number); return h * 60 + mi }; return (m(b) - m(a)) / 60 }

function FieldMsg({ id, text }) {
  return text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null
}

function RequestForm({ onSuccess }) {
  const { t } = useI18n()          // Phase 7 C: the worker's own form in their language
  const [form, setForm] = useState(BLANK)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [forId, setForId] = useState('')
  const isShort = form.leave_type === 'short'
  const qc = useQueryClient()
  const { user } = useAuth()
  // HR, or a manager for their team, can file leave for someone (e.g. sick leave after the absence)
  const canFileFor = user?.role === 'admin' || user?.role === 'manager'
  const people = usePick({ enabled: canFileFor, limit: 2 })      // 34 S: is there anyone to file for
  const change = (patch) => {
    setForm((f) => ({ ...f, ...patch }))
    setErrors((er) => { const n = { ...er }; for (const k of Object.keys(patch)) delete n[k]; return n })
  }

  const mutation = useMutation({
    mutationFn: (data) => api.post('/api/leaves/request', { ...data, employee_id: forId ? Number(forId) : null }),
    onSuccess: () => {
      qc.invalidateQueries(['leave-balance', user.id])
      qc.invalidateQueries(['leave-history', user.id])
      toast.success(t('leave.submitted'))
      setForm(BLANK)
      onSuccess?.()
    },
    onError: (e) => {
      const r = splitErrors(e, LEAVE_FIELDS, t('leave.failed'))
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })

  const today = todayISO()
  const earliest = isoDaysFromToday(-31)    // a past absence, up to 31 days back
  const latest = `${new Date().getFullYear() + 1}-12-31`     // 37 B2: this year and next only

  const check = () => {
    const errs = {}
    const day = { maxDate: latest }
    if (isShort) {
      Object.assign(errs, checkForm(form, {
        start_date: { required: true, requiredText: t('leave.pick_day_hours'), ...day, minDate: today, minDateText: t('leave.past_day') },
        start_time: { required: true, requiredText: t('leave.pick_day_hours') },
        end_time: { required: true, requiredText: t('leave.pick_day_hours') },
      }))
      if (!errs.start_time && !errs.end_time) {
        const h = toHours(form.start_time, form.end_time)
        if (h < 0.5 || h > 4) errs.end_time = t('lv.x.short_hint')
      }
    } else if (form.half_day) {
      Object.assign(errs, checkForm(form, {
        start_date: { required: true, requiredText: t('leave.pick_day'), ...day, minDate: earliest, minDateText: t('leave.past_start') },
      }))
    } else {
      Object.assign(errs, checkForm(form, {
        start_date: { required: true, requiredText: t('leave.pick_dates'), minDate: earliest, minDateText: t('leave.past_start') },
        end_date: { required: true, requiredText: t('leave.pick_dates'), ...day },
      }))
      if (!errs.start_date && !errs.end_date && form.end_date < form.start_date) errs.end_date = t('leave.end_before')
    }
    Object.assign(errs, checkForm(form, { reason: { max: 500 } }))
    return errs
  }

  const handle = (e) => {
    e.preventDefault()
    const errs = check()
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    if (isShort) {
      const { half_day, ...rest } = form
      return mutation.mutate({ ...rest, end_date: form.start_date })
    }
    if (form.half_day) return mutation.mutate({ ...form, end_date: form.start_date, start_time: null, end_time: null })
    mutation.mutate({ ...form, half_day: null, start_time: null, end_time: null })
  }

  return (
    <div className="bg-white rounded-xl border border-slate-100 shadow-sm p-4 sm:p-6 max-w-lg">
      <h3 className="section-title">{t('leave.request_title')}</h3>
      <form onSubmit={handle} noValidate className="space-y-4">
        {canFileFor && (people.data || []).some((p) => p.id !== user.id) && (
          <div>
            <label className="label" htmlFor="leave-for">{t('leave.for_whom')}</label>
            <EmployeePick id="leave-for" value={forId} onChange={(e) => { setForId(e.target.value); setErrors((er) => ({ ...er, employee_id: undefined })) }} data-testid="leave-for"
              placeholder={t('leave.myself')} exclude={user.id}
              searchLabel={t('common.search_people')} searchPlaceholder={t('common.search_people_hint')} {...invalidProps('leave-for', errors.employee_id)} />
            <FieldMsg id="leave-for" text={errors.employee_id} />
          </div>
        )}
        <div>
          <label className="label label-req" htmlFor="leave-type">{t('leave.type')}</label>
          <select
            id="leave-type"
            value={form.leave_type}
            onChange={(e) => change({ leave_type: e.target.value })}
            className="input"
            {...invalidProps('leave-type', errors.leave_type)}
          >
            <option value="casual">{t('leave.casual')}</option>
            <option value="sick">{t('leave.sick')}</option>
            <option value="earned">{t('leave.earned')}</option>
            <option value="comp_off">{t('leave.comp_off')}</option>
            <option value="short">{t('leave.short')}</option>
            <option value="wfh">{t('leave.wfh')}</option>
          </select>
          <FieldMsg id="leave-type" text={errors.leave_type} />
        </div>

        {!isShort && <div>
          <label className="label" htmlFor="leave-duration">{t('leave.duration')}</label>
          <select id="leave-duration" value={form.half_day}
            onChange={(e) => change({ half_day: e.target.value, end_date: e.target.value ? form.start_date : form.end_date })}
            className="input" {...invalidProps('leave-duration', errors.half_day)}>
            <option value="">{t('leave.full')}</option>
            <option value="first">{t('leave.first_half')}</option>
            <option value="second">{t('leave.second_half')}</option>
          </select>
          <FieldMsg id="leave-duration" text={errors.half_day} />
        </div>}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="label label-req" htmlFor="leave-start">{form.half_day || isShort ? t('leave.day') : t('leave.from')}</label>
            <input
              id="leave-start"
              type="date"
              min={isShort ? today : earliest}
              max={latest}
              value={form.start_date}
              onChange={(e) => change({ start_date: e.target.value, ...(form.half_day || isShort ? { end_date: e.target.value } : {}) })}
              className="input"
              {...invalidProps('leave-start', errors.start_date)}
            />
            <FieldMsg id="leave-start" text={errors.start_date} />
          </div>
          {isShort && <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="label label-req" htmlFor="short-from">{t('leave.from')}</label>
              <input id="short-from" type="time" className="input" value={form.start_time}
                onChange={(e) => change({ start_time: e.target.value })} {...invalidProps('short-from', errors.start_time)} />
              <FieldMsg id="short-from" text={errors.start_time} />
            </div>
            <div>
              <label className="label label-req" htmlFor="short-to">{t('leave.to')}</label>
              <input id="short-to" type="time" className="input" value={form.end_time}
                onChange={(e) => change({ end_time: e.target.value })} {...invalidProps('short-to', errors.end_time)} />
              <FieldMsg id="short-to" text={errors.end_time} />
            </div>
          </div>}
          {!form.half_day && !isShort && <div>
            <label className="label label-req" htmlFor="leave-end">{t('leave.to')}</label>
            <input
              id="leave-end"
              type="date"
              min={form.start_date || earliest}
              max={latest}
              value={form.end_date}
              onChange={(e) => change({ end_date: e.target.value })}
              className="input"
              {...invalidProps('leave-end', errors.end_date)}
            />
            <FieldMsg id="leave-end" text={errors.end_date} />
          </div>}
        </div>

        <div>
          <label className="label" htmlFor="leave-reason">{t('leave.reason')}</label>
          <textarea
            id="leave-reason"
            value={form.reason}
            onChange={(e) => change({ reason: e.target.value })}
            rows={3}
            maxLength={500}
            placeholder={t('leave.reason_ph')}
            className="input resize-none"
            {...invalidProps('leave-reason', errors.reason)}
          />
          <FieldMsg id="leave-reason" text={errors.reason} />
        </div>

        <FormError text={error} testid="leave-form-error" />
        <button
          type="submit"
          disabled={mutation.isPending}
          className="w-full bg-brand-600 hover:bg-brand-700 text-white text-sm font-medium py-2.5 rounded-lg flex items-center justify-center gap-2 disabled:opacity-60"
        >
          {mutation.isPending && <Loader2 size={15} className="animate-spin" />}
          {mutation.isPending ? t('join.sending') : t('leave.submit')}
        </button>
      </form>
    </div>
  )
}

function HistoryTable({ employeeId, onRequest }) {
  const { t } = useI18n()
  const { user } = useAuth()
  const qc = useQueryClient()
  const showHijri = useHijri()
  const { data: requests = [], isLoading } = useQuery({
    queryKey: ['leave-history', employeeId],
    queryFn: () => api.get(`/api/leaves/history/${employeeId}`).then((r) => r.data),
  })
  // 37 A1: withdraw a pending leave, or cancel an approved one (yours before it starts; HR: anyone else's)
  const cancel = useMutation({
    mutationFn: (id) => api.put(`/api/leaves/${id}/cancel`, {}),
    onSuccess: () => {
      toast.success(t('lv.cancelled_ok'))
      qc.invalidateQueries({ queryKey: ['leave-history'] })
      qc.invalidateQueries({ queryKey: ['leave-balance'] })
    },
    onError: (e) => toast.error(errorText(e, t('lv.cancel_failed'))),
  })
  const today = todayISO()                  // local day, as the server's site day
  const canCancel = (r) => {
    const own = r.employee_id === user?.id
    if (r.status === 'pending' || r.status === 'pending_hr') return own || user?.role === 'admin'
    if (r.status === 'approved') return own ? r.start_date > today : user?.role === 'admin'
    return false
  }

  if (isLoading) return <LoadingSpinner />

  return (
    <div className="bg-white rounded-xl border border-slate-100 shadow-sm overflow-x-auto">
      <table className="w-full min-w-full sm:min-w-[640px] text-sm">
        <thead className="table-head">
          <tr>
            {['type', 'from', 'to', 'days', 'status', 'lop', 'reason', 'action'].map((h) => (
              <th key={h} className="px-4 py-3 text-start font-medium">{t(`lv.col.${h}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-50">
          {requests.map((r) => (
            <tr key={r.id} className="hover:bg-slate-50">
              <td className="px-4 py-3 font-medium text-slate-700">{typeLabel(t, r.leave_type)}</td>
              <td className="px-4 py-3 text-slate-500">{r.start_date}{showHijri && <div className="text-xs text-slate-400">{hijri(r.start_date)}</div>}</td>
              <td className="px-4 py-3 text-slate-500">{r.end_date}{showHijri && <div className="text-xs text-slate-400">{hijri(r.end_date)}</div>}</td>
              <td className="px-4 py-3 text-slate-700">{daysText(t, r)}</td>
              <td className="px-4 py-3">
                <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${STATUS_BADGE[r.status]}`}>
                  {r.status === 'approved' && <CheckCircle2 size={11} />}
                  {r.status === 'rejected' && <XCircle size={11} />}
                  {(r.status === 'pending' || r.status === 'pending_hr') && <Clock3 size={11} />}
                  {statusLabel(t, r.status)}
                </span>
                {r.status === 'rejected' && r.decision_note && (
                  <div className="text-xs text-slate-500 mt-1 max-w-[220px]" data-testid={`leave-reject-note-${r.id}`}>{t('lv.reject_note', { note: r.decision_note })}</div>
                )}
              </td>
              <td className="px-4 py-3">
                {r.is_lop ? (
                  <span className="text-xs text-red-600 font-medium flex items-center gap-1">
                    <AlertTriangle size={11} /> {t('lv.lop_days', { n: r.lop_days })}
                  </span>
                ) : <span className="text-slate-400 text-xs">—</span>}
              </td>
              <td className="px-4 py-3 text-slate-500 max-w-[180px] truncate" title={r.reason || undefined}>{r.reason || '—'}</td>
              <td className="px-4 py-3">
                {canCancel(r) && (
                  <button type="button" className="text-xs text-red-600 hover:underline disabled:opacity-50"
                    disabled={cancel.isPending} data-testid={`leave-cancel-${r.id}`}
                    onClick={() => { if (window.confirm(t('lv.cancel_confirm'))) cancel.mutate(r.id) }}>
                    {r.status === 'approved' ? t('lv.cancel_leave') : t('lv.withdraw')}
                  </button>
                )}
              </td>
            </tr>
          ))}
          {requests.length === 0 && (
            <tr>
              <td colSpan={8}>
                <EmptyState icon={CalendarDays} title={t('lv.none')} compact
                  action={onRequest && <button type="button" className="btn-primary" onClick={onRequest}>{t('lv.tab.request')}</button>} />
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}

function PendingApprovals({ orgWide }) {
  const { t } = useI18n()
  const showHijri = useHijri()
  const qc = useQueryClient()

  // Admins read the organisation-wide queue; managers read only their own
  // team's. Calling the org endpoint as a manager would 403 — the backend
  // keeps team scope and org scope deliberately separate.
  const { data: pending = [], isLoading } = useQuery({
    queryKey: ['leaves-pending', orgWide],
    queryFn: () =>
      orgWide
        ? api.get('/api/leaves/pending').then((r) => r.data)
        : api.get('/api/team/leaves/pending').then((r) => r.data.pending),
  })

  const approve = useMutation({
    mutationFn: (id) => api.put(`/api/leaves/${id}/approve`),
    onSuccess: () => { qc.invalidateQueries(['leaves-pending']); toast.success(t('lv.approved')) },
    onError: (e) => toast.error(errorText(e, t('lv.error'))),
  })

  // Phase 11 D: rejecting asks for an optional reason; the employee sees it
  const [rejecting, setRejecting] = useState(null)
  const [note, setNote] = useState('')
  const reject = useMutation({
    mutationFn: ({ id, note }) => api.put(`/api/leaves/${id}/reject`, { note: note.trim() || null }),
    onSuccess: () => { qc.invalidateQueries(['leaves-pending']); toast.success(t('lv.rejected')); setRejecting(null); setNote('') },
    onError: (e) => toast.error(errorText(e, t('lv.reject_failed'))),
  })

  if (isLoading) return <LoadingSpinner />

  return (
    <div className="bg-white rounded-xl border border-slate-100 shadow-sm overflow-x-auto">
      {pending.length > 0 && (
        <div className="px-4 py-2 bg-yellow-50 border-b border-yellow-100 text-xs font-medium text-yellow-700">
          {pending.length === 1 ? t('lv.awaiting_one') : t('lv.awaiting', { n: pending.length })}
        </div>
      )}
      <table className="w-full min-w-full sm:min-w-[760px] text-sm">
        <thead className="table-head">
          <tr>
            {['employee', 'type', 'from', 'to', 'days', 'lop', 'reason', 'action'].map((h) => (
              <th key={h} className="px-4 py-3 text-start font-medium">{t(`lv.col.${h}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-50">
          {pending.map((r) => (
            <tr key={r.id} className="hover:bg-slate-50">
              <td className="px-4 py-3">
                <div className="font-medium text-slate-900 max-w-[14rem] truncate" title={r.employee_name || undefined}>{r.employee_name || t('lv.employee_n', { id: r.employee_id })}</div>
                <div className="text-xs text-slate-500 max-w-[14rem] truncate" title={r.employee_email || undefined}>{r.employee_email || t('lv.id', { id: r.employee_id })}</div>
              </td>
              <td className="px-4 py-3 text-slate-700">
                {typeLabel(t, r.leave_type)}
                {r.status === 'pending_hr' && <div className="text-xs text-orange-700" data-testid={`pending-hr-${r.id}`}>{t('lv.mgr_ok')}</div>}
              </td>
              <td className="px-4 py-3 text-slate-500">{r.start_date}{showHijri && <div className="text-xs text-slate-400">{hijri(r.start_date)}</div>}</td>
              <td className="px-4 py-3 text-slate-500">{r.end_date}{showHijri && <div className="text-xs text-slate-400">{hijri(r.end_date)}</div>}</td>
              <td className="px-4 py-3 text-slate-700">{daysText(t, r)}</td>
              <td className="px-4 py-3">
                {r.is_lop
                  ? <span className="text-xs text-red-600 font-medium">{t('lv.lop_days', { n: r.lop_days })}</span>
                  : <span className="text-slate-400 text-xs">—</span>}
              </td>
              <td className="px-4 py-3 text-slate-500 max-w-[160px] truncate" title={r.reason || undefined}>{r.reason || '—'}</td>
              <td className="px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    onClick={() => approve.mutate(r.id)}
                    disabled={approve.isPending}
                    className="flex items-center gap-1 text-xs bg-green-50 hover:bg-green-100 text-green-700 px-2.5 py-1.5 rounded-lg font-medium disabled:opacity-50"
                  >
                    <CheckCircle2 size={13} /> {t('lv.approve')}
                  </button>
                  <button
                    onClick={() => { setRejecting(rejecting === r.id ? null : r.id); setNote('') }}
                    disabled={reject.isPending}
                    aria-expanded={rejecting === r.id}
                    data-testid={`leave-reject-open-${r.id}`}
                    className="flex items-center gap-1 text-xs bg-red-50 hover:bg-red-100 text-red-700 px-2.5 py-1.5 rounded-lg font-medium disabled:opacity-50"
                  >
                    <XCircle size={13} /> {t('lv.reject')}
                  </button>
                </div>
                {rejecting === r.id && (
                  <form className="mt-2 space-y-1.5 w-56" data-testid={`leave-reject-form-${r.id}`} noValidate
                    onSubmit={(e) => { e.preventDefault(); reject.mutate({ id: r.id, note }) }}>
                    <label htmlFor={`leave-reject-note-in-${r.id}`} className="text-xs text-slate-600">
                      {t('lv.reason')} <span className="text-slate-400">{t('lv.reason_optional', { name: r.employee_name?.split(' ')[0] || t('lv.they') })}</span>
                    </label>
                    <input id={`leave-reject-note-in-${r.id}`} className="input text-xs py-1.5" maxLength={500} autoFocus value={note}
                      placeholder={t('lv.reject_ph')} onChange={(e) => setNote(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Escape') setRejecting(null) }} />
                    <div className="flex gap-1.5">
                      <button type="button" className="btn-secondary px-2.5 py-1 text-xs" onClick={() => setRejecting(null)}>{t('lv.cancel')}</button>
                      <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 px-2.5 py-1 text-xs" disabled={reject.isPending}
                        data-testid={`leave-reject-confirm-${r.id}`}>{t('lv.reject')}</button>
                    </div>
                  </form>
                )}
              </td>
            </tr>
          ))}
          {pending.length === 0 && (
            <tr>
              <td colSpan={8}>
                <EmptyState icon={CheckCircle2} title={t('lv.no_pending')} compact />
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}

export default function Leaves() {
  const { user, can } = useAuth()
  const { t } = useI18n()
  // Managers hold team.leave.approve too — gating this tab on role === 'admin'
  // hid the approvals queue from the very people expected to action it.
  const canApprove = can('team.leave.approve')
  const orgWide = can('leave.read.all')
  const [tab, setTab] = useState(canApprove ? 'pending' : 'balance')
  const [historyOf, setHistoryOf] = useState('')   // 37 A1: HR looks at (and cancels) someone's leave
  // Permissions arrive after the first render: open the approvals for whoever can approve.
  const opened = useRef(false)
  useEffect(() => {
    if (canApprove && !opened.current) { opened.current = true; setTab('pending') }
  }, [canApprove])

  const tabs = [
    ...(canApprove ? ['pending'] : []), 'balance', 'request', 'compoff', 'history',
  ]

  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2">
          <CalendarDays size={24} className="text-brand-600" />
          {t('lv.title')}
        </h1>
        <p className="text-sm text-slate-500 mt-0.5">{t('lv.subtitle')}</p>
      </div>

      {/* Tabs */}
      <div className="flex gap-1 bg-slate-100 p-1 rounded-xl w-fit max-w-full overflow-x-auto whitespace-nowrap">
        {tabs.map((id) => (
          <button
            key={id}
            onClick={() => { opened.current = true; setTab(id) }}
            aria-pressed={tab === id}
            className={`shrink-0 px-3 sm:px-4 py-2 text-sm font-medium rounded-lg transition-colors ${
              tab === id
                ? 'bg-white text-brand-600 shadow-sm'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            {t(`lv.tab.${id}`)}
          </button>
        ))}
      </div>

      {/* Content */}
      {tab === 'pending' && canApprove && (
        <div className="space-y-4">
          <PendingApprovals orgWide={orgWide} />
          <CompOffQueue />
          {user?.role === 'admin' && <YearEndButton />}
        </div>
      )}
      {tab === 'compoff' && <CompOffPanel />}
      {tab === 'balance' && <BalanceCards employeeId={user?.id} />}
      {tab === 'request' && <RequestForm onSuccess={() => setTab('history')} />}
      {tab === 'history' && (
        <div className="space-y-3">
          {user?.role === 'admin' && (
            <div className="max-w-xs">
              <EmployeePick id="leave-history-of" value={historyOf} onChange={(e) => setHistoryOf(e.target.value)}
                data-testid="leave-history-of" placeholder={t('leave.myself')} exclude={user.id}
                searchLabel={t('common.search_people')} searchPlaceholder={t('common.search_people_hint')} />
            </div>
          )}
          <HistoryTable employeeId={historyOf ? Number(historyOf) : user?.id} onRequest={historyOf ? undefined : () => setTab('request')} />
        </div>
      )}
    </div>
  )
}
