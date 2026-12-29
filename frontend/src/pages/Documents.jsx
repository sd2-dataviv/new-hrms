import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileText, Download, Loader2, PenLine, ShieldCheck, CheckCircle2, XCircle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorText, fieldErrors } from '../services/errors'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import EmptyState from '../components/EmptyState'
import { fmtWhen } from '../components/journeyCommon'
import { useAuth } from '../context/AuthContext'
import EmployeePick from '../components/EmployeePick'

const DOC_TYPES = [
  { value: 'offer_letter',      label: 'Offer Letter' },
  { value: 'appointment_letter', label: 'Appointment Letter' },
  { value: 'employment_verification_letter', label: 'Employment Verification' },
  { value: 'payslip',           label: 'Payslip' },
  { value: 'warning_letter',    label: 'Warning Letter' },
  { value: 'experience_letter', label: 'Experience Letter' },
  { value: 'promotion_letter',  label: 'Promotion Letter' },
  { value: 'appraisal_letter',  label: 'Appraisal Letter' },
  { value: 'relieving_letter',  label: 'Relieving Letter' },
]

// §77: letters made from an exit (Exits → Letters), named here but not made from this page
const EXIT_LABELS = { termination_letter: 'Termination Letter', labour_office_notice: 'Notice to the Labour Office',
  retirement_statement: 'Retirement Benefits Statement', leaving_tax_statement: 'Leaving Tax Statement',
  p45: 'P45', nis_contribution_letter: 'NIS Contribution Letter' }     // §79 Jamaica
// The labour office notice is filed by HR, never published to the person
const HR_ONLY_TYPES = ['labour_office_notice']
// §79: made by Compliance → Monthly Files → Jamaica Returns
const RETURN_LABELS = { p24_certificate: 'P24 Certificate' }

// Employees only ever receive 'published' rows from the API, so the other
// states appear on admin screens alone.
const STATUS_STYLE = {
  draft:     'bg-slate-100 text-slate-600',
  published: 'bg-green-50 text-green-700',
  archived:  'bg-amber-50 text-amber-700',
  revoked:   'bg-rose-50 text-rose-700',
}

function StatusBadge({ status }) {
  if (!status) return null
  return (
    <span className={`text-[11px] px-1.5 py-0.5 rounded-full ${STATUS_STYLE[status] || STATUS_STYLE.draft}`}>
      {status}
    </span>
  )
}

const DOC_INFO = {
  offer_letter:      'Requires position and joining date',
  appointment_letter: 'Formal appointment with terms — requires position and joining date',
  employment_verification_letter: 'Confirms current employment. Expires after 90 days',
  payslip:           'Requires a computed payroll record for selected month/year',
  warning_letter:    'Requires a warning message',
  experience_letter: 'Auto-generated from employee profile (optional note)',
  promotion_letter:  'Requires new position title and effective date',
  appraisal_letter:  'Requires revised salary and effective date',
  relieving_letter:  'Requires last working day',
}

// GET /api/documents/{id}/verify, in words
function CheckResult({ r, testid }) {
  if (r.error) return <p className="text-xs text-red-700" role="alert" data-testid={testid}>{r.error}</p>
  return (
    <p className={`text-xs flex items-start gap-1 ${r.verified ? 'text-emerald-700' : 'text-red-700'}`} role="status" data-testid={testid}>
      {r.verified ? <CheckCircle2 size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> : <XCircle size={13} className="mt-0.5 shrink-0" aria-hidden="true" />}
      <span className="min-w-0 break-words">
        {r.verified ? (r.signed ? 'Unchanged, signature valid' : 'Unchanged, not signed') : 'Problem'}: {r.detail}
        {r.signed && r.signed_by ? ` (signed by ${r.signed_by})` : ''}
      </span>
    </p>
  )
}

export default function Documents() {
  const { user, can } = useAuth()
  const canGenerate = can('document.generate')
  const canManage = can('document.manage')
  const [checks, setChecks] = useState({})             // id -> the verify result or {error}
  const now = new Date()
  // Phase 13: /documents?employee=12 opens that person's documents (e.g. from an exit's letters)
  const [params] = useSearchParams()
  const linked = /^\d+$/.test(params.get('employee') || '') ? params.get('employee') : ''
  const [form, setForm] = useState({
    employee_id:      user?.role === 'admin' ? linked : String(user?.id),
    document_type:    'offer_letter',
    position:         '',
    start_date:       '',
    month:            String(now.getMonth() + 1),
    year:             String(now.getFullYear()),
    message:          '',
    note:             '',
    new_position:     '',
    effective_date:   '',
    revised_salary:   '',
    last_working_day: '',
  })
  const [loading, setLoading] = useState(false)

  const qc = useQueryClient()


  // Whose documents to list: the admin's selected employee, or the user themselves.
  const targetId = form.employee_id || (user?.role !== 'admin' ? String(user?.id) : '')

  const docsQ = useQuery({
    queryKey: ['documents', targetId],
    queryFn: () => api.get(`/api/documents/list/${targetId}`).then((r) => r.data),
    enabled: !!targetId,
  })
  const { data: pastDocs = [], isFetching: docsLoading } = docsQ
  // Revoke needs a reason: { id, reason, error }
  const [revoking, setRevoking] = useState(null)

  const lifecycle = useMutation({
    mutationFn: ({ id, action, reason }) =>
      api.post(`/api/documents/${id}/${action}`, action === 'revoke' ? { reason } : {}),
    onSuccess: (_, { action }) => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      if (action === 'revoke') setRevoking(null)
      toast.success(action === 'publish' ? 'Released to the employee' : `Document ${action}d`)
    },
    onError: (e, { action }) => {
      const msg = errorText(e, action === 'publish' ? 'Could not publish the document' : 'Could not revoke the document')
      if (action === 'revoke' && fieldErrors(e).reason) setRevoking((r) => r && { ...r, error: fieldErrors(e).reason })
      else toast.error(msg)
    },
  })
  const confirmRevoke = () => {
    const reason = (revoking?.reason || '').trim()
    if (reason.length < 3) { setRevoking((r) => ({ ...r, error: 'Say why it is withdrawn (3 characters or more)' })); return }
    lifecycle.mutate({ id: revoking.id, action: 'revoke', reason })
  }

  const signDoc = useMutation({
    mutationFn: (id) => api.post(`/api/documents/${id}/sign`).then((r) => r.data),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      setChecks((x) => ({ ...x, [d.id]: undefined }))
      toast.success(`Signed${d.signed_by ? ` by ${d.signed_by}` : ''}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not sign the document')),
  })
  const checkDoc = useMutation({
    mutationFn: (id) => api.get(`/api/documents/${id}/verify`).then((r) => r.data),
    onSuccess: (d, id) => setChecks((x) => ({ ...x, [id]: d })),
    onError: (e, id) => setChecks((x) => ({ ...x, [id]: { error: errorText(e, 'Could not check the document') } })),
  })

  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (key, v) => { setForm((x) => ({ ...x, [key]: v })); setErrors((x) => ({ ...x, [key]: undefined })) }
  const f = (key) => ({ value: form[key], onChange: (e) => set(key, e.target.value) })
  const inputCls = 'input'
  // One field: its id, red border when wrong, and the message under it
  const fp = (key) => ({ id: `doc-${key}`, ...f(key), ...invalidProps(`doc-${key}`, errors[key]) })
  const Err = ({ k }) => (errors[k] ? <p id={`doc-${k}-error`} className="field-error" role="alert">{errors[k]}</p> : null)

  const docLabel = (t) => DOC_TYPES.find((d) => d.value === t)?.label || EXIT_LABELS[t] || RETURN_LABELS[t] || t

  const handleDownload = async (filename) => {
    try {
      const res = await api.get(`/api/documents/download/${filename}`, { responseType: 'blob' })
      const url = URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }))
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      toast.error(await blobError(e, 'Could not download the document'))
    }
  }

  // Fields that must be filled before a given document type can be generated (the server checks the same).
  const REQUIRED_FIELDS = {
    offer_letter:       [['position', 'Position'], ['start_date', 'Joining date']],
    appointment_letter: [['position', 'Position'], ['start_date', 'Joining date']],
    promotion_letter:   [['new_position', 'New position'], ['effective_date', 'Effective date']],
    appraisal_letter:   [['revised_salary', 'Revised salary'], ['effective_date', 'Effective date']],
    relieving_letter:   [['last_working_day', 'Last working day']],
    warning_letter:     [['message', 'Message']],
  }
  const rulesFor = (type) => {
    const r = { employee_id: { required: true, requiredText: 'Choose the employee' } }
    for (const [key, label] of REQUIRED_FIELDS[type] || []) r[key] = { required: true, label }
    if (type === 'appraisal_letter') r.revised_salary = { ...r.revised_salary, number: true, minNum: 1 }
    if (type === 'payslip') r.year = { required: true, label: 'Year', integer: true, minNum: 1 }
    return r
  }

  const handleGenerate = async (e) => {
    e?.preventDefault()
    const errs = checkForm(form, rulesFor(form.document_type))
    if (Object.keys(errs).length) { setErrors(errs); setFormErr(''); focusFirstError(); return }
    setErrors({})
    setFormErr('')

    setLoading(true)
    try {
      const body = {
        employee_id:   parseInt(form.employee_id),
        document_type: form.document_type,
      }
      if (form.document_type === 'offer_letter' || form.document_type === 'appointment_letter') {
        body.position   = form.position.trim()
        body.start_date = form.start_date
      }
      if (form.document_type === 'payslip') {
        body.month = parseInt(form.month)
        body.year  = parseInt(form.year)
      }
      if (form.document_type === 'warning_letter') body.message = form.message
      if (form.document_type === 'experience_letter') body.note = form.note
      if (form.document_type === 'promotion_letter') {
        body.new_position   = form.new_position.trim()
        body.effective_date = form.effective_date
        body.note           = form.note
      }
      if (form.document_type === 'appraisal_letter') {
        body.revised_salary = form.revised_salary
        body.effective_date = form.effective_date
        body.note           = form.note
      }
      if (form.document_type === 'relieving_letter') {
        body.last_working_day = form.last_working_day
        body.note             = form.note
      }

      const res = await api.post('/api/documents/generate', body, { responseType: 'blob' })
      const url = URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }))
      const a = document.createElement('a')
      a.href = url
      a.download = `${form.document_type}_${form.employee_id}.pdf`
      a.click()
      URL.revokeObjectURL(url)
      toast.success('PDF downloaded')
      qc.invalidateQueries({ queryKey: ['documents', String(form.employee_id)] })
    } catch (err) {
      const text = await blobError(err, 'Could not generate the document')
      const r = splitErrors(err, Object.keys(form), text)
      setErrors(r.fields)
      setFormErr(r.text)
      focusFirstError()
    } finally {
      setLoading(false)
    }
  }


  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <h1 className="page-title">
          {canGenerate ? 'Documents' : 'My Documents'}
        </h1>
        {!canGenerate && (
          <p className="text-sm text-slate-500 mt-0.5">
            Documents issued to you by HR. Contact HR if you need a new one.
          </p>
        )}
      </div>

      {/* The whole generation panel is gated, not just the employee picker.
          Previously an employee saw the form and the submit button and only
          discovered they could not use it when the server returned 403.
          Gated on the PERMISSION, not on role === 'admin', so it follows the
          same rule the backend enforces. */}
      {canGenerate && (
      <form className="card p-4 sm:p-6 space-y-4" noValidate onSubmit={handleGenerate}>
        <h2 className="text-base font-semibold text-slate-800">Generate Document</h2>

        <div>
          <label className="label label-req" htmlFor="doc-employee_id">Employee</label>
          <EmployeePick {...fp('employee_id')} className={inputCls} placeholder="Select employee..." optionLabel={(e) => e.name}
            searchClassName={`${inputCls} mt-1`} enabled={user?.role === 'admin'} />
          <Err k="employee_id" />
        </div>

        <div>
          <p className="block text-xs font-medium text-slate-700 mb-2" id="doc-type-label">Document Type</p>
          <div className="grid grid-cols-1 min-[400px]:grid-cols-2 sm:grid-cols-3 gap-2" role="group" aria-labelledby="doc-type-label">
            {DOC_TYPES.map(({ value, label }) => (
              <button key={value} type="button"
                aria-pressed={form.document_type === value}
                onClick={() => { setForm({ ...form, document_type: value }); setErrors({}); setFormErr('') }}
                className={`border rounded-lg px-3 py-2 text-sm font-medium transition-colors text-start ${
                  form.document_type === value
                    ? 'border-brand-500 bg-brand-50 text-brand-700'
                    : 'border-slate-300 text-slate-600 hover:border-slate-400'
                }`}>
                {label}
              </button>
            ))}
          </div>
        </div>

        {/* Offer Letter fields */}
        {(form.document_type === 'offer_letter' || form.document_type === 'appointment_letter') && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="label label-req" htmlFor="doc-position">Position</label>
              <input type="text" {...fp('position')} placeholder="Software Engineer" className={inputCls} />
              <Err k="position" />
            </div>
            <div>
              <label className="label label-req" htmlFor="doc-start_date">Joining Date</label>
              <input type="date" {...fp('start_date')} className={inputCls} />
              <Err k="start_date" />
            </div>
          </div>
        )}

        {/* Payslip fields */}
        {form.document_type === 'payslip' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="label label-req" htmlFor="doc-month">Month</label>
              <select {...fp('month')} className={inputCls}>
                {Array.from({ length: 12 }, (_, i) => (
                  <option key={i + 1} value={i + 1}>{new Date(0, i).toLocaleString('default', { month: 'long' })}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label label-req" htmlFor="doc-year">Year</label>
              <input type="number" {...fp('year')} className={inputCls} step={1} min={1} inputMode="numeric" />
              <Err k="year" />
            </div>
          </div>
        )}

        {/* Warning Letter fields */}
        {form.document_type === 'warning_letter' && (
          <div>
            <label className="label label-req" htmlFor="doc-message">Warning Message</label>
            <textarea {...fp('message')} rows={4} placeholder="Describe the reason for the warning..."
              className={`${inputCls} resize-none`} />
            <Err k="message" />
          </div>
        )}

        {/* Experience Letter fields */}
        {form.document_type === 'experience_letter' && (
          <div>
            <label className="label" htmlFor="doc-note">Additional Note (optional)</label>
            <textarea {...fp('note')} rows={2} placeholder="Any specific note to add..."
              className={`${inputCls} resize-none`} />
          </div>
        )}

        {/* Promotion Letter fields */}
        {form.document_type === 'promotion_letter' && (
          <div className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="label label-req" htmlFor="doc-new_position">New Position</label>
                <input type="text" {...fp('new_position')} placeholder="Senior Engineer" className={inputCls} />
                <Err k="new_position" />
              </div>
              <div>
                <label className="label">Effective Date *</label>
                <input type="date" {...f('effective_date')} className={inputCls} required />
              </div>
            </div>
            <div>
              <label className="label">Note (optional)</label>
              <textarea {...f('note')} rows={2} placeholder="Additional message..."
                className={`${inputCls} resize-none`} />
            </div>
          </div>
        )}

        {/* Appraisal Letter fields */}
        {form.document_type === 'appraisal_letter' && (
          <div className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="label label-req" htmlFor="doc-revised_salary">Revised Monthly Salary</label>
                <input type="number" {...fp('revised_salary')} placeholder="85000" className={inputCls} min="1" step="any" inputMode="decimal" />
                <Err k="revised_salary" />
              </div>
              <div>
                <label className="label">Effective Date *</label>
                <input type="date" {...f('effective_date')} className={inputCls} required />
              </div>
            </div>
            <div>
              <label className="label">Note (optional)</label>
              <textarea {...f('note')} rows={2} placeholder="Additional message..."
                className={`${inputCls} resize-none`} />
            </div>
          </div>
        )}

        {/* Relieving Letter fields */}
        {form.document_type === 'relieving_letter' && (
          <div className="space-y-3">
            <div>
              <label className="label label-req" htmlFor="doc-last_working_day">Last Working Day</label>
              <input type="date" {...fp('last_working_day')} className={inputCls} />
              <Err k="last_working_day" />
            </div>
            <div>
              <label className="label">Note (optional)</label>
              <textarea {...f('note')} rows={2} placeholder="Additional message..."
                className={`${inputCls} resize-none`} />
            </div>
          </div>
        )}

        <FormError text={formErr} />

        <button type="submit" disabled={loading}
          className="flex items-center gap-2 bg-brand-600 hover:bg-brand-700 disabled:opacity-60 text-white font-medium px-6 py-2.5 rounded-lg text-sm">
          {loading ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />}
          {loading ? 'Generating…' : 'Generate & Download PDF'}
        </button>
      </form>
      )}

      {/* Past documents for the selected employee */}
      {targetId && (
        <div className="card p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <h2 className="text-base font-semibold text-slate-800">Past Documents</h2>
            {docsLoading && <Loader2 size={15} className="animate-spin text-slate-400" />}
          </div>

          {docsQ.isError ? (
            <LoadError compact error={docsQ.error} onRetry={docsQ.refetch} retrying={docsQ.isFetching} fallback="Could not load the documents" testId="documents-load-error" />
          ) : pastDocs.length === 0 && !docsLoading ? (
            <EmptyState compact icon={FileText} title="No Documents Yet" text={canGenerate ? 'No documents generated yet for this employee. Generate one above.' : 'Documents HR issues to you show here.'} />
          ) : (
            <ul className="divide-y divide-slate-50">
              {pastDocs.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between py-3 gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <FileText size={18} className="text-brand-500 shrink-0" />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <p className="text-sm font-medium text-slate-800">{docLabel(d.document_type)}</p>
                        <StatusBadge status={d.status} />
                        {d.version > 1 && (
                          <span className="text-[11px] text-slate-400">v{d.version}</span>
                        )}
                      </div>
                      <p className="text-xs text-slate-500 truncate">
                        {user?.role === 'admin' && d.employee_name && <span>{d.employee_name} · </span>}
                        {new Date(d.created_at).toLocaleString()}
                        {user?.role === 'admin' && d.download_count > 0 && (
                          <span> · {d.download_count} download{d.download_count > 1 ? 's' : ''}</span>
                        )}
                      </p>
                      {d.is_signed && (
                        <p className="text-xs text-emerald-700" data-testid={`doc-signed-${d.id}`}>
                          Signed{d.signed_by ? ` by ${d.signed_by}` : ''}{d.signed_at ? ` on ${fmtWhen(d.signed_at)}` : ''}
                        </p>
                      )}
                      {checks[d.id] && <CheckResult r={checks[d.id]} testid={`doc-check-result-${d.id}`} />}
                      {revoking?.id === d.id && (
                        <div className="mt-2 flex flex-wrap items-start gap-2" data-testid={`doc-revoke-form-${d.id}`}>
                          <div className="min-w-0">
                            <label className="sr-only" htmlFor={`doc-revoke-reason-${d.id}`}>Reason For Revoking</label>
                            <input id={`doc-revoke-reason-${d.id}`} className="input text-sm py-1.5 w-64 max-w-full" maxLength={300} autoFocus
                              placeholder="Why is it withdrawn?" value={revoking.reason}
                              aria-invalid={revoking.error ? 'true' : undefined} aria-describedby={revoking.error ? `doc-revoke-err-${d.id}` : undefined}
                              onChange={(e) => setRevoking({ ...revoking, reason: e.target.value, error: null })}
                              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); confirmRevoke() } }} />
                            {revoking.error && <p id={`doc-revoke-err-${d.id}`} className="text-xs text-rose-600 mt-1">{revoking.error}</p>}
                          </div>
                          <button type="button" className="text-xs font-medium text-white bg-rose-600 hover:bg-rose-700 disabled:opacity-60 rounded px-3 py-1.5"
                            disabled={lifecycle.isPending} onClick={confirmRevoke} data-testid={`doc-revoke-confirm-${d.id}`}>
                            {lifecycle.isPending ? 'Revoking…' : 'Revoke'}
                          </button>
                          <button type="button" className="text-xs font-medium text-slate-600 hover:text-slate-800 px-2 py-1.5" onClick={() => setRevoking(null)}>Cancel</button>
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-end gap-3 ms-auto">
                    {canManage && d.status !== 'revoked' && !d.is_signed && (
                      <button type="button" onClick={() => signDoc.mutate(d.id)} disabled={signDoc.isPending}
                        className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:text-brand-800 min-h-11 sm:min-h-0"
                        aria-label={`Sign ${docLabel(d.document_type)}`} data-testid={`doc-sign-${d.id}`}>
                        {signDoc.isPending && signDoc.variables === d.id ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <PenLine size={13} aria-hidden="true" />} Sign
                      </button>
                    )}
                    {canManage && (
                      <button type="button" onClick={() => checkDoc.mutate(d.id)} disabled={checkDoc.isPending && checkDoc.variables === d.id}
                        className="inline-flex items-center gap-1 text-xs font-medium text-slate-700 hover:text-slate-900 min-h-11 sm:min-h-0"
                        aria-label={`Check ${docLabel(d.document_type)}`} data-testid={`doc-check-${d.id}`}>
                        {checkDoc.isPending && checkDoc.variables === d.id ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <ShieldCheck size={13} aria-hidden="true" />} Check
                      </button>
                    )}
                    {/* Lifecycle controls are admin-only. Employees get download
                        alone — and only published documents reach them at all. */}
                    {user?.role === 'admin' && d.status === 'draft' && !HR_ONLY_TYPES.includes(d.document_type) && (
                      <button type="button" onClick={() => lifecycle.mutate({ id: d.id, action: 'publish' })}
                        disabled={lifecycle.isPending}
                        className="text-xs font-medium text-green-700 hover:text-green-800 min-h-11 sm:min-h-0">
                        Publish
                      </button>
                    )}
                    {user?.role === 'admin' && d.status === 'published' && (
                      <button type="button" onClick={() => setRevoking({ id: d.id, reason: '', error: null })}
                        disabled={lifecycle.isPending || revoking?.id === d.id} data-testid={`doc-revoke-${d.id}`}
                        className="text-xs font-medium text-rose-600 hover:text-rose-700 min-h-11 sm:min-h-0">
                        Revoke
                      </button>
                    )}
                    {(user?.role === 'admin' || d.status === 'published') && (
                      <button type="button" onClick={() => handleDownload(d.filename)}
                        className="flex items-center gap-1.5 text-brand-600 hover:text-brand-800 text-sm font-medium min-h-11 sm:min-h-0">
                        <Download size={15} aria-hidden="true" /> Download
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* A catalogue of document types with the inputs each one needs reads as
          a menu of things you can produce. Only useful to whoever issues them. */}
      {canGenerate && (
        <div className="bg-brand-50 border border-brand-100 rounded-xl p-4">
          <div className="flex gap-3">
            <FileText size={18} className="text-brand-500 mt-0.5 shrink-0" />
            <div className="text-sm text-brand-700">
              <p className="font-medium mb-2">Available Documents</p>
              <ul className="space-y-1 text-brand-600 text-xs">
                {DOC_TYPES.map(({ value, label }) => (
                  <li key={value}><b>{label}</b> — {DOC_INFO[value]}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
