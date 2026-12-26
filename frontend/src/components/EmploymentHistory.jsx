import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarClock, Loader2, Pencil } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { Modal } from './salaryCommon'
import { Badge, Field } from './hiringCommon'
import { errProps, fmtDay } from './journeyCommon'

/* §74: a person's dated employment history (HR): every entry the reports read, where it came from, and an audited
 * Correct (the old entry stays, marked replaced). <EmploymentHistory employeeId={id} /> */

const TYPES = [['full_time', 'Full time'], ['part_time', 'Part time'], ['contract', 'Contract'], ['intern', 'Intern']]
const STATUSES = [['probation', 'Probation'], ['confirmed', 'Confirmed'], ['notice', 'Notice'], ['exited', 'Exited']]

function CorrectDialog({ employeeId, entry, onClose }) {
  const qc = useQueryClient()
  const keys = new Set(entry.changes.map((c) => c.key))
  const [day, setDay] = useState(entry.effective_date)
  const [type, setType] = useState('')
  const [status, setStatus] = useState('')
  const [reason, setReason] = useState('')
  const [errs, setErrs] = useState({})
  const save = useMutation({
    mutationFn: () => api.post(`/api/job-changes/history/entries/${entry.id}/correct`, {
      effective_date: day !== entry.effective_date ? day : null,
      values: { ...(type ? { employment_type: type } : {}), ...(status ? { employment_status: status } : {}) },
      reason: reason.trim(),
    }).then((r) => r.data),
    onSuccess: () => {
      toast.success('Corrected: the old entry is kept')
      qc.invalidateQueries({ queryKey: ['emp-history', employeeId] })
      qc.invalidateQueries({ queryKey: ['wf-needs-date'] })
      onClose()
    },
    onError: (e) => { setErrs(fieldErrors(e)); toast.error(errorText(e, 'Could not correct it')) },
  })
  const submit = (e) => {
    e.preventDefault()
    if (reason.trim().length < 10) { setErrs({ reason: 'Say why (at least 10 characters): it is kept with the correction' }); return }
    save.mutate()
  }
  const busy = save.isPending
  return (
    <Modal title="Correct the History" subtitle={`${entry.kind_label} from ${fmtDay(entry.effective_date)}`} onClose={onClose} testid="eh-correct-dialog">
      <form onSubmit={submit} noValidate className="space-y-4">
        <p className="text-sm text-slate-600">For a past date only: today's values are changed on the profile.</p>
        <Field id="eh-day" label="From" required error={errs.effective_date}>
          <input id="eh-day" type="date" className="input min-h-11 sm:min-h-0" value={day} onChange={(e) => setDay(e.target.value)} disabled={busy}
            data-testid="eh-day" {...errProps('eh-day', errs.effective_date)} />
        </Field>
        {keys.has('employment_type') && (
          <Field id="eh-type" label="Employment Type" hint="leave as it is to keep it" error={errs.employment_type}>
            <select id="eh-type" className="input min-h-11 sm:min-h-0" value={type} onChange={(e) => setType(e.target.value)} disabled={busy}>
              <option value="">No change</option>
              {TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
        )}
        {keys.has('employment_status') && (
          <Field id="eh-status" label="Status" hint="leave as it is to keep it" error={errs.employment_status}>
            <select id="eh-status" className="input min-h-11 sm:min-h-0" value={status} onChange={(e) => setStatus(e.target.value)} disabled={busy}>
              <option value="">No change</option>
              {STATUSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </Field>
        )}
        <Field id="eh-reason" label="Why" required error={errs.reason}>
          <textarea id="eh-reason" className="input" rows={3} maxLength={300} value={reason} onChange={(e) => { setReason(e.target.value); setErrs((x) => ({ ...x, reason: '' })) }}
            disabled={busy} data-testid="eh-reason" {...errProps('eh-reason', errs.reason)} />
        </Field>
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary justify-center min-h-11 sm:min-h-0" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary justify-center min-h-11 sm:min-h-0" disabled={busy} data-testid="eh-save">
            {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}{busy ? 'Saving…' : 'Correct'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export default function EmploymentHistory({ employeeId, canCorrect = true }) {
  const [open, setOpen] = useState(() => window.location.hash === '#employment-history')
  const [entry, setEntry] = useState(null)
  const q = useQuery({
    queryKey: ['emp-history', employeeId], enabled: !!employeeId && open,
    queryFn: () => api.get(`/api/job-changes/history/${employeeId}`).then((r) => r.data),
  })
  return (
    <section id="employment-history" className="card p-4 space-y-3" aria-labelledby="eh-title" data-testid="employment-history">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="eh-title" className="font-semibold text-slate-900 flex items-center gap-2 me-auto">
          <CalendarClock size={17} className="text-brand-600" aria-hidden="true" /> Employment History
        </h2>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpen((v) => !v)} aria-expanded={open} data-testid="eh-toggle">
          {open ? 'Hide' : 'Show'}
        </button>
      </div>
      <p className="text-xs text-slate-500">The dated company, site, department, job, type and status the reports read for past dates.</p>
      {open && (q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the history" testId="eh-error" />
      ) : (
        <ol className="divide-y divide-slate-100" data-testid="eh-entries">
          {q.data.entries.map((x) => (
            <li key={x.id} className={`py-3 space-y-1 ${x.replaced ? 'opacity-70' : ''}`} data-testid={`eh-entry-${x.id}`}>
              <p className="flex flex-wrap items-center gap-2 text-sm">
                <span className={`font-medium ${x.replaced ? 'line-through text-slate-500' : 'text-slate-900'}`}>{fmtDay(x.effective_date)}</span>
                <Badge tone={x.kind === 'leave' ? 'red' : x.kind === 'hire' || x.kind === 'rehire' ? 'green' : 'slate'}>{x.kind_label}</Badge>
                <span className="text-xs text-slate-500">{x.source_label}</span>
                {x.replaced && <Badge tone="amber">Replaced by a correction</Badge>}
                {canCorrect && !x.replaced && (
                  <button type="button" className="btn-secondary text-xs ms-auto min-h-11 sm:min-h-0" onClick={() => setEntry(x)} data-testid={`eh-correct-${x.id}`}
                    aria-label={`Correct the ${x.kind_label.toLowerCase()} from ${fmtDay(x.effective_date)}`}>
                    <Pencil size={13} aria-hidden="true" /> Correct
                  </button>
                )}
              </p>
              <ul className="text-xs text-slate-700 space-y-0.5">
                {x.changes.map((c) => (
                  <li key={c.key}><span className="text-slate-500">{c.label}:</span> {c.from != null ? <>{c.from} → </> : null}<span className="font-medium">{c.to ?? '—'}</span></li>
                ))}
              </ul>
              {x.note && <p className="text-xs text-slate-600 break-words">{x.note}</p>}
            </li>
          ))}
        </ol>
      ))}
      {entry && <CorrectDialog employeeId={employeeId} entry={entry} onClose={() => setEntry(null)} />}
    </section>
  )
}
