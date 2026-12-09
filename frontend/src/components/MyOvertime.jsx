import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Timer, Loader2, Plus, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useI18n } from '../i18n'
import { errorText } from '../services/errors'
import { FormError, splitErrors } from './expenseCommon'
import { checkForm, focusFirstError, invalidProps, isoDaysFromToday } from '../services/validate'

const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)

const TONE = { pending: 'bg-amber-100 text-amber-800', approved: 'bg-green-100 text-green-700', rejected: 'bg-red-100 text-red-700', cancelled: 'bg-slate-100 text-slate-500' }
const today = () => new Date().toLocaleDateString('en-CA')

/* Ask for overtime before working it (Phase 6 B): in a factory, overtime is
 * paid only when your manager (or HR) approved it. */
export default function MyOvertime() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState({ date: today(), hours: '2', reason: '' })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const latest = isoDaysFromToday(31)      // the server takes at most 31 days ahead
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, {
      date: { required: true, label: t('ot.date'), notPast: true, maxDate: latest },
      hours: { required: true, label: t('ot.hours'), number: true, maxNum: 12 },
      reason: { required: true, requiredText: t('ot.why_req'), min: 3, max: 300 },
    })
    if (!errs.hours && Number(form.hours) <= 0) errs.hours = t('ot.hours_min')
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    ask.mutate({ date: form.date, hours: Number(form.hours), reason: form.reason || null })
  }
  const { data = [] } = useQuery({ queryKey: ['ot-mine'], queryFn: () => api.get('/api/overtime?scope=mine').then((r) => r.data) })
  const ask = useMutation({
    mutationFn: (b) => api.post('/api/overtime', b).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['ot-mine'] }); toast.success(t('ot.sent')); setOpen(false) },
    onError: (e) => { const r = splitErrors(e, ['date', 'hours', 'reason'], t('ot.could_not_send')); setErrors(r.fields); setError(r.text); focusFirstError() },
  })
  const cancel = useMutation({
    mutationFn: (id) => api.post(`/api/overtime/${id}/cancel`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['ot-mine'] }); toast.success(t('ot.cancelled')) },
    onError: (e) => toast.error(errorText(e, t('ot.could_not_cancel'))),
  })
  return (
    <div className="card p-4" data-testid="my-overtime">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <h2 className="text-sm font-semibold text-slate-700 flex items-center gap-1.5"><Timer size={15} /> {t('ot.title')}</h2>
        <button className="btn-secondary text-xs" onClick={() => setOpen(!open)}>{open ? <X size={13} /> : <Plus size={13} />} {t('ot.request')}</button>
      </div>
      {open && (
        <form className="grid gap-2 sm:grid-cols-[1fr_1fr_2fr_auto] items-start mb-3" data-testid="ot-request" noValidate onSubmit={submit}>
          <div><label className="label label-req" htmlFor="myot-date">{t('ot.date')}</label><input id="myot-date" type="date" min={today()} max={latest} className="input" value={form.date} onChange={(e) => set('date', e.target.value)} {...invalidProps('myot-date', errors.date)} /><Msg id="myot-date" text={errors.date} /></div>
          <div><label className="label label-req" htmlFor="myot-hours">{t('ot.hours')}</label><input id="myot-hours" type="number" min="0.5" max="12" step="0.5" inputMode="decimal" className="input" value={form.hours} onChange={(e) => set('hours', e.target.value)} {...invalidProps('myot-hours', errors.hours)} /><Msg id="myot-hours" text={errors.hours} /></div>
          <div><label className="label label-req" htmlFor="myot-reason">{t('ot.why')}</label><input id="myot-reason" className="input" maxLength={300} placeholder={t('ot.why_ph')} value={form.reason} onChange={(e) => set('reason', e.target.value)} {...invalidProps('myot-reason', errors.reason)} /><Msg id="myot-reason" text={errors.reason} /></div>
          <button className="btn-primary sm:mt-6" disabled={ask.isPending}>{ask.isPending && <Loader2 size={14} className="animate-spin" />} {t('ot.send')}</button>
          <div className="sm:col-span-4"><FormError text={error} testid="ot-request-error" /></div>
        </form>
      )}
      {data.length === 0 ? <p className="text-xs text-slate-400">{t('ot.hint')}</p> : (
        <ul className="divide-y divide-slate-50">
          {data.slice(0, 10).map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
              <span className="w-28 font-medium text-slate-900">{r.date}</span>
              <span className="text-slate-700">{t('ot.h', { hours: r.hours })}</span>
              <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${TONE[r.status]}`}>{t(`ot.status.${r.status}`)}</span>
              {r.note && <span className="text-xs text-slate-500">“{r.note}”</span>}
              <span className="flex-1" />
              {(r.status === 'pending' || (r.status === 'approved' && r.date >= today())) && <button onClick={() => cancel.mutate(r.id)} className="text-xs font-medium text-slate-500 hover:text-red-600">{t('ot.cancel')}</button>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
