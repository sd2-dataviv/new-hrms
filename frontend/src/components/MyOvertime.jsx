import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Timer, Loader2, Plus, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useI18n } from '../i18n'
import { errorText } from '../services/errors'

const TONE = { pending: 'bg-amber-100 text-amber-800', approved: 'bg-green-100 text-green-700', rejected: 'bg-red-100 text-red-700', cancelled: 'bg-slate-100 text-slate-500' }
const today = () => new Date().toLocaleDateString('en-CA')

/* Ask for overtime before working it (Phase 6 B): in a factory, overtime is
 * paid only when your manager (or HR) approved it. */
export default function MyOvertime() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState({ date: today(), hours: '2', reason: '' })
  const { data = [] } = useQuery({ queryKey: ['ot-mine'], queryFn: () => api.get('/api/overtime?scope=mine').then((r) => r.data) })
  const ask = useMutation({
    mutationFn: (b) => api.post('/api/overtime', b).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['ot-mine'] }); toast.success(t('ot.sent')); setOpen(false) },
    onError: (e) => toast.error(errorText(e, t('ot.could_not_send'))),
  })
  const cancel = useMutation({
    mutationFn: (id) => api.post(`/api/overtime/${id}/cancel`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['ot-mine'] }); toast.success(t('ot.cancelled')) },
    onError: (e) => toast.error(errorText(e, t('ot.could_not_cancel'))),
  })
  return (
    <div className="card p-4" data-testid="my-overtime">
      <div className="flex items-center justify-between mb-2">
        <h2 className="text-sm font-semibold text-slate-700 flex items-center gap-1.5"><Timer size={15} /> {t('ot.title')}</h2>
        <button className="btn-secondary text-xs" onClick={() => setOpen(!open)}>{open ? <X size={13} /> : <Plus size={13} />} {t('ot.request')}</button>
      </div>
      {open && (
        <form className="grid gap-2 sm:grid-cols-[1fr_1fr_2fr_auto] items-end mb-3" data-testid="ot-request"
          onSubmit={(e) => { e.preventDefault(); ask.mutate({ date: form.date, hours: Number(form.hours), reason: form.reason || null }) }}>
          <div><label className="label" htmlFor="myot-date">{t('ot.date')}</label><input id="myot-date" type="date" min={today()} className="input" required value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} /></div>
          <div><label className="label" htmlFor="myot-hours">{t('ot.hours')}</label><input id="myot-hours" type="number" min="0.5" max="12" step="0.5" className="input" required value={form.hours} onChange={(e) => setForm({ ...form, hours: e.target.value })} /></div>
          <div><label className="label" htmlFor="myot-reason">{t('ot.why')}</label><input id="myot-reason" className="input" placeholder={t('ot.why_ph')} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></div>
          <button className="btn-primary" disabled={ask.isPending}>{ask.isPending && <Loader2 size={14} className="animate-spin" />} {t('ot.send')}</button>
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
              {r.status === 'pending' && <button onClick={() => cancel.mutate(r.id)} className="text-xs font-medium text-slate-500 hover:text-red-600">{t('ot.cancel')}</button>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
