import { useRef, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { money, payText } from '../services/money'
import IdDocuments from '../components/IdDocuments'
import StatutoryDetails from '../components/StatutoryDetails'
import Allowances from '../components/Allowances'
import {
  ArrowLeft, User, Building2, Briefcase, IndianRupee,
  Upload, FileText, Download, Loader2, Phone, Briefcase as BagIcon, CalendarClock, ListChecks, Route as RouteIcon, Plus, Package, Cake, CalendarDays,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { useAuth } from '../context/AuthContext'
import { RoleBadge } from '../services/roles'
import { useI18n } from '../i18n'
import { customValueText, useCustomFields } from '../components/CustomFields'
import LoadError from '../components/LoadError'
import ProbationCard from '../components/ProbationCard'
import PastRatings from '../components/PastRatings'      // Phase 15 B
import JobHistory from '../components/JobHistory'        // Phase 15 D
import EmploymentHistory from '../components/EmploymentHistory'   // §74
import SalaryCard from '../components/SalaryCard'
import EmployeeSecurityCard from '../components/EmployeeSecurityCard'   // Phase 17 A
import InternshipCard from '../components/InternshipCard'
import { BalanceCards, HistoryTable } from './Leaves'
import { ProgressBar, KindBadge, JourneyStatusBadge, anchorText, useJourneyMeta, fmtDay } from '../components/journeyCommon'
import { AssetStatusBadge, assetMoney } from '../components/assetCommon'
import { AgreementsFor } from '../components/esignCommon'   // 28 R
import EmptyState from '../components/EmptyState'
import { errorText } from '../services/errors'
import { blobError } from '../components/expenseCommon'
import { useAiRecord } from '../components/ai/AiProvider'   // plan G
import { Badge } from '../components/hiringCommon'
import { ResubmitCheck } from '../components/PayrollChecks'   // Phase 5

const LABEL_OPTIONS = [
  { value: 'id_proof',    label: 'ID Proof' },
  { value: 'resume',      label: 'Resume / CV' },
  { value: 'signed_offer',label: 'Signed Offer Letter' },
  { value: 'pan_card',    label: 'PAN Card' },
  { value: 'aadhar_card', label: 'Aadhar Card' },
  { value: 'other',       label: 'Other' },
]

const LABEL_COLORS = {
  id_proof:     'bg-blue-100 text-blue-700',
  resume:       'bg-green-100 text-green-700',
  signed_offer: 'bg-purple-100 text-purple-700',
  pan_card:     'bg-orange-100 text-orange-700',
  aadhar_card:  'bg-pink-100 text-pink-700',
  other:        'bg-slate-100 text-slate-600',
}

function InfoCard({ icon: Icon, label, value }) {
  return (
    <div className="card p-5 flex items-center gap-4 min-w-0 flex-[1_1_14rem]">
      <div className="bg-brand-50 p-2.5 rounded-lg shrink-0">
        <Icon size={18} className="text-brand-600" aria-hidden="true" />
      </div>
      <div className="min-w-0">
        <p className="text-xs text-slate-500">{label}</p>
        <p className="text-sm font-semibold text-slate-900 [overflow-wrap:anywhere]" title={typeof value === 'string' ? value : undefined}>{value || '—'}</p>
      </div>
    </div>
  )
}

function DocumentUploadSection({ employeeId }) {
  const qc = useQueryClient()
  const fileRef = useRef(null)
  const [label, setLabel] = useState('resume')
  const [dragOver, setDragOver] = useState(false)

  const { data: docs = [], isLoading } = useQuery({
    queryKey: ['emp-docs', employeeId],
    queryFn: () => api.get(`/api/employees/${employeeId}/documents`).then((r) => r.data),
  })

  const uploadMutation = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('document_label', label)
      return api.post(`/api/employees/${employeeId}/upload-document`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
    },
    onSuccess: () => {
      qc.invalidateQueries(['emp-docs', employeeId])
      toast.success('Document uploaded!')
      if (fileRef.current) fileRef.current.value = ''
    },
    onError: (e) => toast.error(errorText(e, 'Could not upload the document')),
  })

  const handleFile = (file) => {
    if (!file) return
    if (!file.size) { toast.error('This file is empty'); return }
    if (file.size > 5 * 1024 * 1024) { toast.error('The file is over 5 MB. Choose a smaller one.'); return }
    const ext = file.name.split('.').pop().toLowerCase()
    if (!['pdf', 'jpg', 'jpeg', 'png'].includes(ext)) {
      toast.error('Choose a PDF, JPG or PNG file')
      return
    }
    uploadMutation.mutate(file)
  }

  const handleDownload = (filename) => {
    // Through the api client: a bare relative fetch hit the frontend's own
    // static server instead of the backend, and skipped token refresh.
    api
      .get(`/api/employees/${employeeId}/documents/download/${filename}`, { responseType: 'blob' })
      .then(({ data: blob }) => {
        const a = document.createElement('a')
        a.href = URL.createObjectURL(blob)
        a.download = filename
        a.click()
      })
      .catch(async (e) => toast.error(await blobError(e, 'Could not download the document')))
  }

  const fmtSize = (bytes) =>
    bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`

  return (
    <div className="card p-6 space-y-4">
      <h2 className="text-base font-semibold text-slate-800">Employee Documents</h2>

      {/* Upload area */}
      <div className="space-y-3">
        <div>
          <label className="label" htmlFor="emp-doc-label">Document type</label>
          <select
            id="emp-doc-label"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            className="input"
          >
            {LABEL_OPTIONS.map(({ value, label: lbl }) => (
              <option key={value} value={value}>{lbl}</option>
            ))}
          </select>
        </div>

        <div
          role="button"
          tabIndex={0}
          aria-label="Upload a document"
          aria-disabled={uploadMutation.isPending || undefined}
          onKeyDown={(e) => { if ((e.key === 'Enter' || e.key === ' ') && !uploadMutation.isPending) { e.preventDefault(); fileRef.current?.click() } }}
          onClick={() => !uploadMutation.isPending && fileRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragOver(false)
            handleFile(e.dataTransfer.files[0])
          }}
          className={`border-2 border-dashed rounded-xl p-6 text-center cursor-pointer transition-colors ${
            dragOver
              ? 'border-brand-400 bg-brand-50'
              : 'border-slate-200 hover:border-brand-300 hover:bg-slate-50'
          } ${uploadMutation.isPending ? 'opacity-50 cursor-not-allowed' : ''}`}
        >
          {uploadMutation.isPending ? (
            <div className="flex flex-col items-center gap-2">
              <Loader2 size={22} className="text-brand-500 animate-spin" />
              <p className="text-sm text-slate-500">Uploading…</p>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2">
              <Upload size={22} className="text-slate-400" aria-hidden="true" />
              <p className="text-sm text-slate-600">Click or drag & drop</p>
              <p className="text-xs text-slate-400">PDF, JPG, PNG · Max 5 MB</p>
            </div>
          )}
        </div>
        <input
          ref={fileRef}
          type="file"
          accept=".pdf,.jpg,.jpeg,.png"
          className="hidden"
          onChange={(e) => handleFile(e.target.files?.[0])}
        />
      </div>

      {/* Document list */}
      {isLoading ? (
        <LoadingSpinner />
      ) : docs.length === 0 ? (
        <EmptyState compact icon={FileText} title="No Documents Yet" text="Choose the type above, then click or drop a file to upload it." />
      ) : (
        <div className="space-y-2">
          {docs.map((doc) => (
            <div key={doc.filename} className="flex items-center justify-between gap-3 p-3 bg-slate-50 rounded-lg">
              <div className="flex items-center gap-3 min-w-0">
                <FileText size={16} className="text-slate-400 shrink-0" />
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className={`text-xs px-2 py-0.5 rounded-full font-medium capitalize ${LABEL_COLORS[doc.document_label] || LABEL_COLORS.other}`}>
                      {LABEL_OPTIONS.find((o) => o.value === doc.document_label)?.label || doc.document_label}
                    </span>
                    <span className="text-xs text-slate-400">{fmtSize(doc.size_bytes)}</span>
                  </div>
                  <p className="text-xs text-slate-400 truncate mt-0.5" title={doc.filename}>{doc.filename}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => handleDownload(doc.filename)}
                aria-label={`Download ${doc.filename}`}
                className="p-2 text-slate-400 hover:text-brand-600 hover:bg-brand-50 rounded-lg transition-colors shrink-0"
                title="Download"
              >
                <Download size={15} />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

/* Phase 10 B: HR's own fields (Organisation > Custom fields). A field that was turned off
 * still shows here while this person has a value in it. */
function MoreDetails({ custom }) {
  const { fmtDate } = useI18n()
  const { data: fields = [] } = useCustomFields({ includeInactive: true })
  const rows = fields
    .map((f) => [f, customValueText(f, custom?.[f.key], fmtDate)])
    .filter(([f, v]) => f.is_active || v !== null)
  if (!rows.length) return null
  return (
    <div className="card p-6" data-testid="employee-more-details">
      <h2 className="section-title flex items-center gap-2"><ListChecks size={18} className="text-brand-600" aria-hidden="true" /> More Details</h2>
      <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-2">
        {rows.map(([f, v]) => (
          <div key={f.key} className="flex justify-between gap-3 text-sm border-b border-slate-50 pb-2" data-testid={`cf-value-${f.key}`}>
            <dt className="text-slate-500 min-w-0">{f.label}</dt>
            <dd className={v === null ? 'text-slate-400' : 'font-medium text-slate-900 text-end min-w-0 [overflow-wrap:anywhere]'}>{v ?? '—'}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

/* Phase 14 C: what this person holds from the assets register (hidden for someone who can't see the register) */
function EmployeeAssets({ employeeId }) {
  const q = useQuery({
    queryKey: ['employee-assets', employeeId],
    queryFn: () => api.get('/api/assets', { params: { holder_id: employeeId } }).then((r) => r.data),
    retry: (n, e) => e?.response?.status !== 403 && n < 2,
  })
  if (q.error?.response?.status === 403) return null
  const rows = q.data || []
  const total = rows.reduce((t, a) => t + (Number(a.book_value) || 0), 0)
  return (
    <div className="card p-6" data-testid="emp-assets">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2"><Package size={18} className="text-brand-600" aria-hidden="true" /> Assets</h2>
        <Link to="/asset-register" className="text-xs font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0 inline-flex items-center">Open the Register</Link>
      </div>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the assets" testId="emp-assets-error" />
      ) : rows.length === 0 ? (
        <EmptyState compact icon={Package} title="No Assets" text="Holds nothing from the register." testid="emp-assets-empty" />
      ) : (
        <>
          <ul className="divide-y divide-slate-100">
            {rows.map((a) => (
              <li key={a.id} className="py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1" data-testid={`emp-asset-${a.id}`}>
                <Link to={`/asset-register/${a.id}`} className="font-mono text-sm font-semibold text-brand-700 hover:underline min-h-11 sm:min-h-0 inline-flex items-center" dir="ltr">{a.tag}</Link>
                <span className="text-sm text-slate-900 min-w-0 break-words me-auto">{a.name}</span>
                <AssetStatusBadge status={a.status} label={a.status_label} />
                <span className="text-xs text-slate-500 w-full sm:w-auto">
                  {a.assigned_at ? `Since ${fmtDay(a.assigned_at)}` : ''}{a.status === 'assigned' && !a.acknowledged_at ? ' · not confirmed yet' : ''}
                  {' · '}book value <span className="tabular-nums" dir="ltr">{assetMoney(a.book_value, a.currency)}</span>
                </span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-slate-500 mt-2">{rows.length} item{rows.length === 1 ? '' : 's'} · book value <span className="tabular-nums" dir="ltr">{assetMoney(total, rows[0]?.currency)}</span></p>
        </>
      )}
    </div>
  )
}

/* Phase 11 A: this person's journeys (onboarding, ...), and a quick way to start one */
function EmployeeJourneys({ employeeId, isAdmin }) {
  const { labels } = useJourneyMeta()
  const q = useQuery({
    queryKey: ['employee-journeys', employeeId],
    queryFn: () => api.get('/api/journeys', { params: { employee_id: employeeId, status: 'all' } }).then((r) => r.data),
  })
  const rows = q.data || []
  const hasActiveOnboarding = rows.some((j) => j.kind === 'onboarding' && j.status === 'active')
  return (
    <div className="card p-6" data-testid="employee-journeys">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2"><RouteIcon size={18} className="text-brand-600" aria-hidden="true" /> Journeys</h2>
        {isAdmin && !hasActiveOnboarding && (
          <Link to={`/journeys?tab=people&start=${employeeId}`} className="btn-secondary px-3 py-1.5 text-xs min-h-11 sm:min-h-0"
            data-testid="employee-start-onboarding">
            <Plus size={14} /> Start Onboarding
          </Link>
        )}
      </div>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the journeys" testId="employee-journeys-error" />
      ) : rows.length === 0 ? (
        <EmptyState compact icon={RouteIcon} title="No Journeys Yet" text="Onboarding and other journeys of this person show here." testid="employee-journeys-empty" />
      ) : (
        <ul className="divide-y divide-slate-100">
          {rows.map((j) => (
            <li key={j.id} className="py-3 flex flex-col sm:flex-row sm:items-center gap-2" data-testid={`employee-journey-${j.id}`}>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <KindBadge kind={j.kind} labels={labels} />
                  <Link to={`/journeys/${j.id}`} className="text-sm font-medium text-slate-900 hover:underline [overflow-wrap:anywhere]">{j.template}</Link>
                  <JourneyStatusBadge status={j.status} />
                </div>
                <p className="text-xs text-slate-500 mt-0.5">
                  {anchorText(j.kind, j.anchor_date)} · {j.open} open
                  {j.overdue > 0 && <> · <span className="font-medium text-red-600">{j.overdue} overdue</span></>}
                </p>
              </div>
              <div className="sm:w-48 shrink-0">
                <ProgressBar value={j.progress} label={`Progress of ${j.template}`} testid={`employee-journey-progress-${j.id}`} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function EmployeeDetail() {
  const { id } = useParams()
  const { user, can } = useAuth()
  const isAdmin = user?.role === 'admin'

  const { data: employee, isLoading: empLoading, isError: empError, error: empErr, refetch: empRefetch, isFetching: empFetching } = useQuery({
    queryKey: ['employee', id],
    queryFn: () => api.get(`/api/employees/${id}`).then((r) => r.data),
  })

  const { data: summary, isLoading: sumLoading } = useQuery({
    queryKey: ['attendance-summary', id],
    queryFn: () => api.get(`/api/attendance/summary/${id}`).then((r) => r.data),
  })

  const { data: payroll = [], isLoading: payLoading } = useQuery({
    queryKey: ['payroll', id],
    queryFn: () => api.get(`/api/payroll/${id}`).then((r) => r.data),
  })

  const { data: shift } = useQuery({
    queryKey: ['employee-shift', id],
    queryFn: () => api.get(`/api/shifts/employee/${id}`).then((r) => r.data),
  })
  // plan G: a question asked from this page is about this person
  useAiRecord(employee ? { kind: 'employee', id: employee.id, label: employee.name } : null)
  // Phase 5: Payroll's check of a new employee (null, or a 403 for HR without payroll access: nothing shown)
  const { data: payCheck } = useQuery({
    queryKey: ['payroll-check-of', id],
    queryFn: () => api.get(`/api/payroll/new-hires/of/${id}`).then((r) => r.data),
    enabled: isAdmin, retry: false,
  })

  if (empLoading) return <LoadingSpinner />
  if (empError) {
    return (
      <div className="space-y-4">
        <Link to="/employees" className="inline-flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-800 min-h-11"><ArrowLeft size={16} aria-hidden="true" /> Employees</Link>
        <LoadError error={empErr} onRetry={empRefetch} retrying={empFetching} fallback="Could not load this employee" />
      </div>
    )
  }

  const empType = employee?.employment_type?.replaceAll('_', ' ') || 'Full Time'

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Link to="/employees" className="text-slate-400 hover:text-slate-700 p-2 -m-2" aria-label="Back to Employees" title="Back to Employees">
          <ArrowLeft size={20} aria-hidden="true" />
        </Link>
        <h1 className="page-title min-w-0 [overflow-wrap:anywhere]">{employee?.name}</h1>
        {employee?.employee_code && <span className="text-sm text-slate-400 font-mono" dir="ltr" data-testid="employee-code">#{employee.employee_code}</span>}
        <RoleBadge role={employee?.role} />
        <span className="px-2 py-0.5 rounded-full text-xs font-medium capitalize bg-slate-100 text-slate-600">
          {empType}
        </span>
        {payCheck?.status === 'pending' && (
          <Badge tone="amber" testid="emp-payroll-check" title="Their pay is computed but held until a pay HR person who did not enter or check their pay, bank and IDs approves them">
            Pending Payroll Approval
          </Badge>
        )}
        {payCheck?.status === 'returned' && <Badge tone="red" testid="emp-payroll-check" title={payCheck.note || undefined}>Returned by Payroll</Badge>}
      </div>
      {payCheck?.status === 'returned' && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" data-testid="emp-payroll-returned">
          <p className="min-w-0 flex-1 break-words">
            Payroll returned their pay, bank or ID details{payCheck.note ? <>: “{payCheck.note}”.</> : '.'} Fix them on this page, then send them again.
          </p>
          <ResubmitCheck check={payCheck} name={employee?.name || 'them'} testid="emp-payroll-resubmit" />
        </div>
      )}

      <div className="flex flex-wrap gap-4">
        <InfoCard icon={User}         label="Email"
          value={employee?.has_email === false || String(employee?.email || '').endsWith('@no-email.hrms.internal')
            ? (employee?.employee_code ? `No email (signs in with code ${employee.employee_code})` : 'No email')
            : employee?.email} />
        <InfoCard icon={Building2}    label="Department"     value={employee?.department} />
        <InfoCard icon={Briefcase}    label="Designation"    value={employee?.designation} />
        <InfoCard icon={IndianRupee}  label={['daily', 'hourly', 'piece'].includes(employee?.pay_basis) ? 'Pay' : 'Monthly Salary'} value={payText(employee)} />
        {employee?.phone && <InfoCard icon={Phone} label="Phone" value={employee.phone} />}
        {employee?.date_of_birth && <InfoCard icon={Cake} label="Date of Birth" value={new Date(`${employee.date_of_birth}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })} />}
        <InfoCard icon={CalendarClock} label={shift?.rostered ? 'Shift Today (Rostered)' : 'Shift Today (Default)'}
          value={shift ? `${shift.name} · ${shift.start}–${shift.end}${shift.is_off ? ' · weekly off' : ''}` : null} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Attendance */}
        <div className="card p-6">
          <h2 className="section-title">Attendance Summary</h2>
          {sumLoading ? <LoadingSpinner /> : summary ? (
            <div className="space-y-3">
              {[
                ['Days Present',      summary.total_days],
                ['Active Minutes',    summary.total_active_minutes],
                ['Idle Minutes',      summary.total_idle_minutes],
                ['Productivity Score',`${summary.productivity_score}%`],
              ].map(([label, val]) => (
                <div key={label} className="flex justify-between text-sm border-b border-slate-50 pb-2">
                  <span className="text-slate-500">{label}</span>
                  <span className="font-medium text-slate-900">{val}</span>
                </div>
              ))}
              <div className="mt-2">
                <div className="flex justify-between text-xs text-slate-500 mb-1">
                  <span>Productivity</span>
                  <span>{summary.productivity_score}%</span>
                </div>
                <div className="w-full bg-slate-100 rounded-full h-2">
                  <div className="bg-brand-500 h-2 rounded-full" style={{ width: `${Math.min(summary.productivity_score, 100)}%` }} />
                </div>
              </div>
            </div>
          ) : (
            <EmptyState compact icon={CalendarClock} title="No Attendance Yet" text="Days they work show here." />
          )}
        </div>

        {/* Payroll */}
        <div className="card p-6">
          <h2 className="section-title">Payroll Records</h2>
          {payLoading ? <LoadingSpinner /> : payroll.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-full text-sm">
                <thead>
                  <tr className="text-xs text-slate-500 border-b">
                    <th scope="col" className="pb-2 text-start">Period</th>
                    <th scope="col" className="pb-2 text-end">Net Salary</th>
                    <th scope="col" className="pb-2 text-end">Active Hrs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {payroll.map((r) => (
                    <tr key={r.id}>
                      <td className="py-2 text-slate-700">
                        {r.run_kind === 'off_cycle'
                          ? `${new Date(r.year, r.month - 1, 15).toLocaleDateString(undefined, { month: 'short', year: 'numeric' })} · ${r.label || 'Off-cycle'}`
                          : `${r.month}/${r.year}`}
                      </td>
                      <td className="py-2 text-end font-medium text-slate-900 whitespace-nowrap tabular-nums">{money(r.net_salary, r.currency)}</td>
                      <td className="py-2 text-end text-slate-500 tabular-nums">{r.active_hours}h</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState compact icon={IndianRupee} title="No Payroll Records Yet" text="Their payslips show here once a payroll run includes them." />
          )}
        </div>
      </div>

      {(isAdmin || user?.role === 'manager') && (
        <div className="card p-6 space-y-4" data-testid="emp-leave">
          <h2 className="section-title flex items-center gap-2">
            <CalendarDays size={18} className="text-brand-600" aria-hidden="true" /> Leave
          </h2>
          <BalanceCards employeeId={parseInt(id)} />
          <HistoryTable employeeId={parseInt(id)} />
        </div>
      )}
      <MoreDetails custom={employee?.custom} />
      <EmployeeJourneys employeeId={parseInt(id)} isAdmin={isAdmin} />
      <EmployeeAssets employeeId={parseInt(id)} />
      {(isAdmin || user?.role === 'manager') && <ProbationCard employeeId={parseInt(id)} />}
      {(isAdmin || user?.role === 'manager') && <PastRatings employeeId={parseInt(id)} />}
      {(isAdmin || user?.role === 'manager') && <JobHistory employeeId={parseInt(id)} />}
      {isAdmin && (!can('hr.custom') || can('area.joining.view')) && <EmploymentHistory employeeId={parseInt(id)} canCorrect={!can('hr.auditor') && (!can('hr.custom') || can('area.joining.change'))} />}
      {can('payroll.compute') && <SalaryCard employeeId={parseInt(id)} />}
      {user?.role === 'admin' && <EmployeeSecurityCard employeeId={parseInt(id)} />}
      {can('document.manage') && <AgreementsFor party="employee" id={parseInt(id)} newLabel="Send a Document to Sign" testid="emp-agreements" />}
      {(isAdmin || user?.role === 'manager') && <InternshipCard employeeId={parseInt(id)} employmentType={employee?.employment_type} />}

      {/* Document Upload */}
      <DocumentUploadSection employeeId={parseInt(id)} />
      <IdDocuments employeeId={parseInt(id)} />
      <StatutoryDetails employeeId={parseInt(id)} entityId={employee?.entity_id} currency={employee?.currency} />
      <Allowances employeeId={parseInt(id)} />
    </div>
  )
}
