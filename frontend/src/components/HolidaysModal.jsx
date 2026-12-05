import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { X, Loader2, Plus, Trash2, ChevronLeft, ChevronRight } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'

/* Company holiday calendar (HR Head). A holiday applies to one office or to all
 * of them; everyone it covers shows "Holiday" that day instead of absent. */
export default function HolidaysModal({ onClose }) {
  const qc = useQueryClient()
  const [year, setYear] = useState(new Date().getFullYear())
  const [draft, setDraft] = useState({ date: '', name: '', location_id: '' })

  const { data: holidays = [], isLoading } = useQuery({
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
  const create = useMutation({
    mutationFn: (data) => api.post('/api/holidays', data),
    onSuccess: () => { refresh(); setDraft({ date: '', name: '', location_id: draft.location_id }); toast.success('Holiday added') },
    onError: (e) => toast.error(errorText(e, 'Could not add the holiday')),
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/holidays/${id}`),
    onSuccess: () => { refresh(); toast.success('Holiday removed') },
    onError: (e) => toast.error(errorText(e, 'Could not remove the holiday')),
  })

  const submit = (e) => {
    e.preventDefault()
    create.mutate({ ...draft, location_id: draft.location_id ? parseInt(draft.location_id) : null })
  }

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[92vh] flex flex-col">
        <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Holidays</h2>
            <p className="text-sm text-slate-500 mt-0.5">Everyone a holiday covers shows "Holiday" that day, not absent.</p>
          </div>
          <button onClick={onClose} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="overflow-y-auto px-6 py-4 space-y-4">
          <div className="flex items-center gap-2">
            <button onClick={() => setYear(year - 1)} className="p-1.5 rounded-lg border border-slate-200 hover:bg-slate-50"><ChevronLeft size={15} /></button>
            <span className="text-sm font-semibold text-slate-700 w-12 text-center">{year}</span>
            <button onClick={() => setYear(year + 1)} className="p-1.5 rounded-lg border border-slate-200 hover:bg-slate-50"><ChevronRight size={15} /></button>
          </div>

          {isLoading ? <p className="text-sm text-slate-400">Loading…</p> : holidays.length === 0 ? (
            <p className="text-sm text-slate-400">No holidays in {year} yet.</p>
          ) : (
            <table className="w-full text-sm">
              <thead className="table-head">
                <tr>{['Date', 'Holiday', 'Applies to', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {holidays.map((h) => (
                  <tr key={h.id}>
                    <td className="px-3 py-2 text-slate-700 whitespace-nowrap">
                      {new Date(`${h.date}T00:00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}
                    </td>
                    <td className="px-3 py-2 font-medium text-slate-900">{h.name}</td>
                    <td className="px-3 py-2 text-slate-600">{h.location || 'All offices'}</td>
                    <td className="px-3 py-2 text-right">
                      <button onClick={() => remove.mutate(h.id)} disabled={remove.isPending}
                        className="p-1.5 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50" title="Remove">
                        <Trash2 size={15} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          <form onSubmit={submit} className="grid grid-cols-1 sm:grid-cols-[auto_1fr_1fr_auto] gap-2 items-end border-t border-slate-100 pt-4">
            <div>
              <label className="label">Date</label>
              <input type="date" required value={draft.date} onChange={(e) => setDraft({ ...draft, date: e.target.value })} className="input" />
            </div>
            <div>
              <label className="label">Name</label>
              <input required value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                className="input" placeholder="e.g. Diwali" />
            </div>
            <div>
              <label className="label">Applies to</label>
              <select value={draft.location_id} onChange={(e) => setDraft({ ...draft, location_id: e.target.value })} className="input">
                <option value="">All offices</option>
                {locations.filter((l) => l.is_active).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select>
            </div>
            <button type="submit" disabled={create.isPending} className="btn-primary">
              {create.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}
