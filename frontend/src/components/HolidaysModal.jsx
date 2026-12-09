import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { X, Loader2, Plus, Trash2, ChevronLeft, ChevronRight, CalendarDays, Copy } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import EmptyState from './EmptyState'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { FormError, splitErrors } from './expenseCommon'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../services/validate'

// routers/holidays.py: a date, a name of 1-100, years 2000-2100
const RULES = {
  date: { required: true, label: 'Date', minDate: '2000-01-01', maxDate: '2100-12-31' },
  name: { required: true, label: 'Name', max: 100 },
}
const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)

/* Company holiday calendar (HR Head). A holiday applies to one office or to all
 * of them; everyone it covers shows "Holiday" that day instead of absent. */
export default function HolidaysModal({ onClose }) {
  const qc = useQueryClient()
  const [year, setYear] = useState(new Date().getFullYear())
  const [draft, setDraft] = useState({ date: '', name: '', location_id: '' })
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [toSet, setToSet] = useState([])            // 42: moving festivals from the copy, waiting for a date
  const [setDates, setSetDates] = useState({})
  const dirty = !!(draft.date || draft.name.trim())
  const close = () => { if (confirmDiscard(dirty)) onClose() }

  useEffect(() => {
    // focus moves into the dialog, and back to what opened it on close
    const opener = document.activeElement
    document.getElementById('hol-date')?.focus()
    return () => { if (opener && typeof opener.focus === 'function') opener.focus() }
  }, [])
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') close() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })

  const { data: holidays = [], isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['holidays', year],
    queryFn: () => api.get(`/api/holidays?year=${year}`).then((r) => r.data),
  })
  const { data: locations = [] } = useQuery({
    queryKey: ['locations'],
    queryFn: () => api.get('/api/locations').then((r) => r.data),
  })

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['holidays'] })
    qc.invalidateQueries({ queryKey: ['daily-punches'] })
    qc.invalidateQueries({ queryKey: ['monthly-report'] })
  }
  // 42: waiting leave over a new holiday is counted again; approved leave is only listed
  const leaveNote = (l, added = true) => {
    if (!l) return
    const parts = []
    if (l.recounted) parts.push(`${l.recounted} waiting leave request(s) counted again ${added ? 'without' : 'with'} the day`)
    if (l.cancelled) parts.push(`${l.cancelled} cancelled (only the holiday was asked for)`)
    if (l.approved?.length) parts.push(`approved leave on it: ${l.approved.map((a) => a.employee).join(', ')} (check their balance)`)
    if (parts.length) toast(parts.join('; ') + '.', { duration: 9000 })
  }
  const create = useMutation({
    mutationFn: (data) => api.post('/api/holidays', data),
    onSuccess: (r) => { refresh(); setDraft({ date: '', name: '', location_id: draft.location_id }); setErrors({}); setFormError(''); toast.success('Holiday added'); leaveNote(r.data?.leave) },
    onError: (e) => {
      const r = splitErrors(e, ['date', 'name', 'location_id'], 'Could not add the holiday')
      // that day is a holiday already (a 400 with no field): said under the Date
      if (!Object.keys(r.fields).length && /is already a holiday/.test(r.text)) { setErrors({ date: r.text }); setFormError(''); focusFirstError(); return }
      setErrors(r.fields); setFormError(r.text); toast.error(r.toast); focusFirstError()
    },
  })
  const copy = useMutation({
    mutationFn: () => api.post('/api/holidays/copy', { from_year: year - 1, to_year: year }),
    onSuccess: (r) => {
      refresh()
      const d = r.data || {}
      toast.success(`Copied ${d.copied} same-date holiday(s) from ${year - 1}.`)
      setToSet(d.to_set || []); setSetDates({})
      if (d.skipped?.length) toast(`${d.skipped.length} not copied: ${d.skipped.map((x) => `${x.name} (${x.why})`).join(', ')}`, { duration: 9000 })
      leaveNote(d.leave)
    },
    onError: (e) => toast.error(errorText(e, 'Could not copy the holidays')),
  })
  const addDated = useMutation({
    mutationFn: ({ row, day }) => api.post('/api/holidays', { date: day, name: row.name, location_id: row.location_id }),
    onSuccess: (r, { row }) => {
      refresh(); leaveNote(r.data?.leave)
      setToSet((l) => l.filter((x) => x !== row))
      toast.success(`${row.name} added`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not add the holiday')),
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/holidays/${id}`),
    onSuccess: (r) => { refresh(); toast.success('Holiday removed'); leaveNote(r.data?.leave, false) },
    onError: (e) => toast.error(errorText(e, 'Could not remove the holiday')),
  })
  const removeOne = (h) => {
    const when = new Date(`${h.date}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
    if (window.confirm(`Remove ${h.name} (${when})? Everyone it covers is judged again for that day.`)) remove.mutate(h.id)
  }

  const set = (k) => (e) => { setDraft({ ...draft, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(draft, RULES)
    setFormError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    create.mutate({ ...draft, name: draft.name.trim(), location_id: draft.location_id ? parseInt(draft.location_id) : null })
  }

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[90dvh] flex flex-col" role="dialog" aria-modal="true" aria-labelledby="hol-title">
        <div className="flex items-start justify-between gap-4 px-4 sm:px-6 pt-5 pb-4 border-b border-slate-100">
          <div className="min-w-0">
            <h2 id="hol-title" className="text-base font-semibold text-slate-900">Holidays</h2>
            <p className="text-sm text-slate-500 mt-0.5">Everyone a holiday covers shows "Holiday" that day, not absent.</p>
          </div>
          <button type="button" onClick={close} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="overflow-y-auto px-4 sm:px-6 py-4 space-y-4">
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => setYear(year - 1)} disabled={year <= 2000} aria-label="Previous year"
              className="p-1.5 rounded-lg border border-slate-200 hover:bg-slate-50 disabled:opacity-40"><ChevronLeft size={15} /></button>
            <span className="text-sm font-semibold text-slate-700 w-12 text-center">{year}</span>
            <button type="button" onClick={() => setYear(year + 1)} disabled={year >= 2100} aria-label="Next year"
              className="p-1.5 rounded-lg border border-slate-200 hover:bg-slate-50 disabled:opacity-40"><ChevronRight size={15} /></button>
          </div>

          {isLoading ? <LoadingSpinner size="sm" /> : isError ? (
            <LoadError error={error} onRetry={refetch} retrying={isFetching} compact testId="holidays-load-error" />
          ) : holidays.length === 0 ? (
            <div className="space-y-2">
              <EmptyState icon={CalendarDays} title={`No Holidays in ${year} Yet`} text={`Add them below, or copy ${year - 1}'s same-date holidays and set the festival dates. Leave for ${year} can't be booked until its holidays are added.`} compact />
              <div className="flex justify-center">
                <button type="button" onClick={() => copy.mutate()} disabled={copy.isPending} className="btn-secondary" data-testid="hol-copy">
                  {copy.isPending ? <Loader2 size={15} className="animate-spin" /> : <Copy size={15} />} Copy From {year - 1}
                </button>
              </div>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-full text-sm">
                <thead className="table-head">
                  <tr>{['Date', 'Holiday', 'Applies To', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {holidays.map((h) => (
                    <tr key={h.id}>
                      <td className="px-3 py-2 text-slate-700 whitespace-nowrap">
                        {new Date(`${h.date}T00:00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}
                      </td>
                      <td className="px-3 py-2 font-medium text-slate-900 max-w-[14rem] [overflow-wrap:anywhere]">{h.name}</td>
                      <td className="px-3 py-2 text-slate-600 max-w-[10rem] truncate" title={h.location || 'All Offices'}>{h.location || 'All Offices'}</td>
                      <td className="px-3 py-2 text-right">
                        <button type="button" onClick={() => removeOne(h)} disabled={remove.isPending}
                          className="p-1.5 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50" title="Remove" aria-label={`Remove ${h.name}`}>
                          <Trash2 size={15} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {toSet.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 space-y-2" data-testid="hol-to-set">
              <p className="text-sm font-medium text-amber-900">Set These Dates for {year}</p>
              <p className="text-xs text-amber-800">These festivals fall on a different date each year, so they weren't copied. Enter this year's date and add each one.</p>
              <ul className="divide-y divide-amber-100">
                {toSet.map((row, i) => {
                  const id = `hol-set-${i}`
                  const k = `${row.name}|${row.location_id}`
                  const day = setDates[k] || ''
                  return (
                    <li key={k} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                      <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                        <span className="font-medium text-slate-900">{row.name}</span>
                        <span className="text-slate-500"> · {row.location || 'All Offices'} · {year - 1}: {new Date(`${row.last_date}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}</span>
                      </span>
                      <label htmlFor={id} className="sr-only">{`${row.name} date in ${year}`}</label>
                      <input id={id} type="date" className="input w-auto" min={`${year}-01-01`} max={`${year}-12-31`} value={day}
                        onChange={(e) => setSetDates((m) => ({ ...m, [k]: e.target.value }))} data-testid={id} />
                      <button type="button" className="btn-secondary" disabled={!day || addDated.isPending}
                        onClick={() => addDated.mutate({ row, day })}>Add</button>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}

          <form onSubmit={submit} noValidate className="grid grid-cols-1 sm:grid-cols-[auto_1fr_1fr_auto] gap-2 items-start border-t border-slate-100 pt-4">
            <div>
              <label htmlFor="hol-date" className="label label-req">Date</label>
              <input id="hol-date" type="date" min="2000-01-01" max="2100-12-31" value={draft.date} onChange={set('date')} className="input"
                {...invalidProps('hol-date', errors.date)} />
              <Msg id="hol-date" text={errors.date} />
            </div>
            <div className="min-w-0">
              <label htmlFor="hol-name" className="label label-req">Name</label>
              <input id="hol-name" value={draft.name} onChange={set('name')} maxLength={100}
                className="input" placeholder="e.g. Diwali" {...invalidProps('hol-name', errors.name)} />
              <Msg id="hol-name" text={errors.name} />
            </div>
            <div className="min-w-0">
              <label htmlFor="hol-loc" className="label">Applies To</label>
              <select id="hol-loc" value={draft.location_id} onChange={set('location_id')} className="input" {...invalidProps('hol-loc', errors.location_id)}>
                <option value="">All Offices</option>
                {locations.filter((l) => l.is_active).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select>
              <Msg id="hol-loc" text={errors.location_id} />
            </div>
            <button type="submit" disabled={create.isPending} className="btn-primary sm:mt-6 justify-center">
              {create.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {create.isPending ? 'Saving…' : 'Add'}
            </button>
            {formError && <div className="sm:col-span-4"><FormError text={formError} /></div>}
          </form>
        </div>
      </div>
    </div>
  )
}
