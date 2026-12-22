import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Upload, Loader2, Send, Undo2, FileText, Link2, CheckCircle2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import EmployeePick from './EmployeePick'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { invalidProps, focusFirstError } from '../services/validate'
import { errorText } from '../services/errors'
import { FieldError, errProps } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'
import { rupees, dateText, downloadFile, taxYearText, certForm, SignedChip } from './taxCommon'

/* Roadmap 26 C, HR: salary TDS certificates from TRACES (Form 130 from 2026-27, Form 16 before):
 * upload the zip, match by PAN (the rest by hand), check against our figures, publish. */

const LONG = { timeout: 15 * 60_000 }
const MAX_PDF = 5 * 1024 * 1024

// The server takes TRACES' zip or one PDF of at most 5 MB (services/tds_certificates.py)
function fileProblem(f) {
  if (!f) return ''
  const n = (f.name || '').toLowerCase()
  if (!n.endsWith('.zip') && !n.endsWith('.pdf')) return "Upload TRACES' zip of certificates, or a PDF"
  if (n.endsWith('.pdf') && f.size > MAX_PDF) return `${f.name} is larger than 5 MB`
  return ''
}

// The year that ended last 31 March (its first year)
function lastYear() {
  const d = new Date()
  return d.getMonth() < 3 ? d.getFullYear() - 2 : d.getFullYear() - 1
}

const canPublish = (c) => !!c.employee_id && ['uploaded', 'unpublished'].includes(c.status)

function StatusChip({ c, testid }) {
  const base = 'inline-flex px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap'
  if (c.status === 'published') return <span className={`${base} bg-emerald-50 text-emerald-800`} data-testid={testid}>Published</span>
  if (c.status === 'unpublished') return <span className={`${base} bg-red-50 text-red-700`} data-testid={testid}>Unpublished</span>
  return <span className={`${base} bg-sky-50 text-sky-700`} data-testid={testid}>To publish</span>
}

function Ours({ o }) {
  if (!o) return <span className="text-xs text-slate-500">No final payslips</span>
  const differ = (o.quarters_differ || []).map(Number)
  return (
    <div className="text-xs tabular-nums" dir="ltr">
      <span className="block text-sm font-semibold text-slate-900">TDS {rupees(o.tds)}</span>
      <span className="block text-slate-500">
        {[1, 2, 3, 4].map((q) => (
          <span key={q} className={differ.includes(q) ? 'text-red-700 font-semibold' : ''}>{q > 1 ? ' · ' : ''}Q{q} {rupees(o.quarters?.[q])}</span>
        ))}
      </span>
      {differ.map((q) => <span key={q} className="block text-red-700">deducted ≠ deposited in Q{q}</span>)}
    </div>
  )
}

function Matcher({ c, refresh }) {
  const [who, setWho] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const id = `cert-match-${c.id}`
  const match = useMutation({
    mutationFn: () => api.post(`/api/tax/certificates/${c.id}/match`, { employee_id: Number(who) }).then((r) => r.data),
    onSuccess: (v) => { setErrors({}); setError(''); refresh(); toast.success(`Matched to ${v.name}`) },
    onError: (e) => { const r = splitErrors(e, ['employee_id'], 'Could not match it'); setErrors(r.fields); setError(r.text) },
  })
  return (
    <div className="mt-1 space-y-1">
      <label htmlFor={id} className="sr-only">Match {c.file_name} to</label>
      <div className="flex flex-wrap gap-1.5">
        <EmployeePick id={id} className="input min-h-11 sm:min-h-0 w-auto max-w-[14rem] text-sm" value={who} includeInactive
          searchClassName="input min-h-11 sm:min-h-0 w-auto max-w-[14rem] text-sm" placeholder="Match to…"
          onChange={(e) => { setWho(e.target.value); setErrors({}); setError('') }} {...errProps(id, errors.employee_id)} data-testid={`cert-match-select-${c.id}`}
          optionLabel={(p) => `${p.name}${p.employee_code ? ` (${p.employee_code})` : ''}${p.is_active === false ? ' · left' : ''}`} />
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" disabled={!who || match.isPending}
          onClick={() => match.mutate()} data-testid={`cert-match-${c.id}`}>
          {match.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Link2 size={14} aria-hidden="true" />} Match
        </button>
      </div>
      <FieldError id={`${id}-error`} text={errors.employee_id} />
      <FormError text={error} />
    </div>
  )
}

function Unpublish({ c, refresh, onClose }) {
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const id = `cert-reason-${c.id}`
  const go = useMutation({
    mutationFn: () => api.post(`/api/tax/certificates/${c.id}/unpublish`, { reason: reason.trim() }).then((r) => r.data),
    onSuccess: () => { refresh(); onClose(); toast.success('Unpublished') },
    onError: (e) => { const r = splitErrors(e, ['reason'], 'Could not unpublish it'); setErrors(r.fields); setError(r.text); focusFirstError() },
  })
  const submit = () => {
    setError('')
    if (reason.trim().length < 3) { setErrors({ reason: 'Why (e.g. the wrong file)' }); document.getElementById(id)?.focus(); return }
    go.mutate()
  }
  return (
    <div className="mt-1 space-y-1" role="group" aria-label="Unpublish the certificate">
      <label htmlFor={id} className="label label-req">Why (kept in the log)</label>
      <input id={id} className="input min-h-11 sm:min-h-0 text-sm" value={reason} maxLength={300}
        onChange={(e) => { setReason(e.target.value); setErrors({}) }} {...errProps(id, errors.reason)} />
      <FieldError id={`${id}-error`} text={errors.reason} />
      <FormError text={error} />
      <div className="flex flex-wrap gap-1.5">
        <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 border-red-600 min-h-11 sm:min-h-0 text-sm" onClick={submit}
          disabled={go.isPending} data-testid={`cert-unpublish-save-${c.id}`}>
          {go.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Undo2 size={14} aria-hidden="true" />} Unpublish
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={onClose}>Cancel</button>
      </div>
    </div>
  )
}

function Row({ c, refresh, selected, onSelect, onPublish, publishing }) {
  const [unpub, setUnpub] = useState(false)
  const [opening, setOpening] = useState(false)
  const open = async () => {
    setOpening(true)
    const err = await downloadFile(`/api/tax/certificates/${c.id}/file`, undefined, c.file_name || 'certificate.pdf', 'Could not open the file')
    setOpening(false)
    if (err) toast.error(err)
  }
  return (
    <tr className="align-top" data-testid={`cert-row-${c.id}`}>
      <td className="px-3 py-2">
        {canPublish(c) && (
          <input type="checkbox" className="h-5 w-5 accent-brand-600" checked={selected} onChange={(e) => onSelect(e.target.checked)}
            aria-label={`Select ${c.name}`} data-testid={`cert-select-${c.id}`} />
        )}
      </td>
      <td className="px-3 py-2 min-w-[12rem]">
        {c.employee_id ? (
          <>
            <span className="block font-medium text-slate-900 [overflow-wrap:anywhere]">{c.name}</span>
            {c.code && <span className="block text-xs text-slate-500">{c.code}</span>}
          </>
        ) : (
          <>
            <span className="block font-medium text-amber-800" data-testid={`cert-unmatched-${c.id}`}>Not matched</span>
            <span className="block text-xs text-slate-500">{c.pan_in_name ? <>PAN in the name <span className="font-mono" dir="ltr">{c.pan_in_name}</span></> : 'No PAN in the name'}</span>
            <Matcher c={c} refresh={refresh} />
          </>
        )}
      </td>
      <td className="px-3 py-2">
        <button type="button" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0 break-all text-start"
          onClick={open} disabled={opening} data-testid={`cert-file-${c.id}`}>
          {opening ? <Loader2 size={14} className="animate-spin shrink-0" aria-hidden="true" /> : <FileText size={14} className="shrink-0" aria-hidden="true" />} {c.file_name}
        </button>
        {c.downloads > 0 && <span className="block text-xs text-slate-500">Downloaded {c.downloads}×</span>}
      </td>
      <td className="px-3 py-2"><SignedChip signed={c.signed} testid={`cert-signed-${c.id}`} /></td>
      <td className="px-3 py-2 tabular-nums">{c.version}</td>
      <td className="px-3 py-2">
        <StatusChip c={c} testid={`cert-status-${c.id}`} />
        {c.published_at && c.status === 'published' && <span className="block text-xs text-slate-500">{dateText(c.published_at)}</span>}
        {c.status === 'unpublished' && c.unpublish_reason && <span className="block text-xs text-slate-600 break-words">{c.unpublish_reason}</span>}
      </td>
      <td className="px-3 py-2">{c.employee_id ? <Ours o={c.ours} /> : null}</td>
      <td className="px-3 py-2 min-w-[9rem]">
        {canPublish(c) && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={onPublish} disabled={publishing} data-testid={`cert-publish-${c.id}`}>
            <Send size={14} aria-hidden="true" /> Publish
          </button>
        )}
        {c.status === 'published' && !unpub && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm text-red-700" onClick={() => setUnpub(true)} data-testid={`cert-unpublish-${c.id}`}>
            <Undo2 size={14} aria-hidden="true" /> Unpublish
          </button>
        )}
        {unpub && <Unpublish c={c} refresh={refresh} onClose={() => setUnpub(false)} />}
      </td>
    </tr>
  )
}

export default function TaxCertificates() {
  const qc = useQueryClient()
  const first = lastYear()
  const [year, setYear] = useState(first)
  const [entity, setEntity] = useState('')
  const [file, setFile] = useState(null)
  const [fileKey, setFileKey] = useState(0)
  const [result, setResult] = useState(null)
  const [uploadError, setUploadError] = useState('')
  const [fileError, setFileError] = useState('')
  const [picked, setPicked] = useState([])
  const [confirmAll, setConfirmAll] = useState(false)
  const key = ['tax-certs', year]
  const list = useQuery({ queryKey: key, queryFn: () => api.get('/api/tax/certificates', { params: { tax_year: year } }).then((r) => r.data) })
  const { data: entities = [] } = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const unmatched = (list.data?.certificates || []).some((c) => !c.employee_id)
  const refresh = () => qc.invalidateQueries({ queryKey: ['tax-certs'] })

  const upload = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('file', file)
      return api.post('/api/tax/certificates/upload', fd, { params: { tax_year: year, entity_id: entity || undefined }, ...LONG }).then((r) => r.data)
    },
    onSuccess: (r) => { setResult(r); setUploadError(''); setFile(null); setFileKey((k) => k + 1); refresh(); toast.success('Uploaded') },
    onError: (e) => { setResult(null); setUploadError(errorText(e, 'Could not upload the file')) },
  })
  const publish = useMutation({
    mutationFn: (ids) => api.post('/api/tax/certificates/publish', { tax_year: year, ...(ids ? { ids } : {}) }).then((r) => r.data),
    onSuccess: (r) => {
      setPicked([]); setConfirmAll(false); refresh()
      if (r.published) toast.success(`Published ${r.published}: each person gets a message`)
      else toast.error('Nothing published (your own certificate is published by another HR person)')
    },
    onError: (e) => toast.error(errorText(e, 'Could not publish')),
  })

  const changeYear = (y) => { setYear(y); setResult(null); setUploadError(''); setPicked([]); setConfirmAll(false) }
  const years = [first + 1, first, first - 1, first - 2]
  const d = list.data
  const rows = d?.certificates || []
  const publishable = rows.filter(canPublish).map((c) => c.id)
  const counts = d?.counts || {}
  const activeEntities = entities.filter((x) => x.is_active !== false)

  return (
    <div className="space-y-4" data-testid="taxadmin-certs">
      <div className="card p-4 space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-[14rem_1fr] gap-3 items-end">
          <div>
            <label htmlFor="cert-year" className="label">Tax year</label>
            <select id="cert-year" className="input min-h-11 sm:min-h-0" value={year} onChange={(e) => changeYear(Number(e.target.value))} data-testid="cert-year">
              {years.map((y) => <option key={y} value={y}>{taxYearText(y)} · Form {certForm(y)}</option>)}
            </select>
          </div>
          <p className="text-sm font-semibold text-slate-900" data-testid="cert-form">Form {d?.form || certForm(year)} for {d?.year || taxYearText(year)}</p>
        </div>
        <p className="text-sm text-slate-600">
          Download the certificates from TRACES after filing Form 138 (sign them there with your DSC if you use one), then upload the zip here.
          The app matches them by PAN, you check, then publish.
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto] gap-3 items-end">
          <div className="flex flex-col sm:flex-row gap-3">
            {activeEntities.length > 1 && (
              <div>
                <label htmlFor="cert-entity" className="label">Company</label>
                <select id="cert-entity" className="input min-h-11 sm:min-h-0 max-w-full" value={entity} onChange={(e) => setEntity(e.target.value)}>
                  <option value="">Not set</option>
                  {activeEntities.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                </select>
              </div>
            )}
            <div className="min-w-0 flex-1">
              <label htmlFor="cert-file" className="label">TRACES zip (or one PDF)</label>
              <input key={fileKey} id="cert-file" type="file" accept=".zip,.pdf,application/zip,application/pdf" className="input min-h-11 sm:min-h-0 text-sm"
                onChange={(e) => { const f = e.target.files?.[0] || null; const bad = fileProblem(f); setFileError(bad); setFile(bad ? null : f); setUploadError(''); setResult(null); if (bad) focusFirstError() }}
                data-testid="cert-file" {...invalidProps('cert-file', fileError)} />
              {fileError && <p id="cert-file-error" className="field-error" role="alert">{fileError}</p>}
            </div>
          </div>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={!file || upload.isPending}
            onClick={() => upload.mutate()} data-testid="cert-upload">
            {upload.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} Upload
          </button>
        </div>
        <FormError text={uploadError} testid="cert-upload-error" />
        {result && (
          <p className="text-sm text-slate-700" role="status" data-testid="cert-upload-result">
            Form {result.form}: {result.matched} matched · {result.unmatched} not matched · {(result.skipped_same_file || []).length} already uploaded · {result.unsigned} not signed
            {(result.skipped_same_file || []).length > 0 && <span className="block text-xs text-slate-500 break-words">Already here: {result.skipped_same_file.join(', ')}</span>}
          </p>
        )}
      </div>

      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the certificates" />
      ) : (
        <>
          <dl className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2" data-testid="cert-counts">
            {[['published', 'Published'], ['to_publish', 'To publish'], ['unmatched', 'Not matched'], ['unsigned', 'Not signed'], ['missing', 'Still missing']].map(([k, label]) => (
              <div key={k} className="card p-3">
                <dt className="text-xs text-slate-500">{label}</dt>
                <dd className="text-lg font-semibold text-slate-900 tabular-nums" data-testid={`cert-count-${k}`}>{counts[k] ?? 0}</dd>
              </div>
            ))}
          </dl>

          <section className="card p-4 space-y-3" aria-labelledby="cert-list-title">
            <div className="flex flex-wrap items-center gap-2">
              <h2 id="cert-list-title" className="section-title mb-0 me-auto">Certificates</h2>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" disabled={!picked.length || publish.isPending}
                onClick={() => publish.mutate(picked)} data-testid="cert-publish-selected">
                <Send size={14} aria-hidden="true" /> Publish Selected{picked.length ? ` (${picked.length})` : ''}
              </button>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 text-sm" disabled={!publishable.length || publish.isPending}
                onClick={() => setConfirmAll(true)} data-testid="cert-publish-all">
                {publish.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Send size={14} aria-hidden="true" />} Publish All Matched
              </button>
            </div>
            {confirmAll && (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="Publish all matched?">
                <span>Publish {publishable.length} certificate{publishable.length === 1 ? '' : 's'}? Each person sees it in My Tax and gets a message.</span>
                <button type="button" className="btn-primary min-h-11 sm:min-h-0 text-sm" onClick={() => publish.mutate(null)} disabled={publish.isPending}
                  data-testid="cert-publish-all-yes">Yes, Publish</button>
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => setConfirmAll(false)}>Cancel</button>
              </div>
            )}
            {rows.length === 0 ? (
              <EmptyState compact icon={FileText} title="No Certificates Yet" text={`No certificates uploaded for ${d.year} yet. Upload the TRACES zip above and they show here.`} testid="cert-empty" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm min-w-[960px]" data-testid="cert-table">
                  <thead className="table-head">
                    <tr>
                      <th className="px-3 py-2 text-start font-medium">
                        {publishable.length > 0 && (
                          <input type="checkbox" className="h-5 w-5 accent-brand-600" aria-label="Select all to publish"
                            checked={publishable.every((id) => picked.includes(id))} onChange={(e) => setPicked(e.target.checked ? publishable : [])} />
                        )}
                      </th>
                      {['Person', 'File', 'Signed', 'Version', 'Status', 'Our Figures', ''].map((x, i) => <th key={i} className="px-3 py-2 text-start font-medium">{x}</th>)}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {rows.map((c) => (
                      <Row key={c.id} c={c} refresh={refresh} publishing={publish.isPending}
                        selected={picked.includes(c.id)} onSelect={(on) => setPicked((p) => (on ? [...p, c.id] : p.filter((x) => x !== c.id)))}
                        onPublish={() => publish.mutate([c.id])} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card p-4 space-y-2" aria-labelledby="cert-missing-title" data-testid="cert-missing">
            <h2 id="cert-missing-title" className="section-title mb-0">Still Missing</h2>
            <p className="text-xs text-slate-500">People with TDS in {d.year} and no certificate here yet.</p>
            {(d.missing || []).length === 0 ? <EmptyState compact icon={CheckCircle2} title="No One Missing" text="Everyone with TDS this year has a certificate here." /> : (
              <ul className="divide-y divide-slate-100">
                {d.missing.map((m) => (
                  <li key={m.employee_id} className="py-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm" data-testid={`cert-missing-${m.employee_id}`}>
                    <span className="font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{m.name}</span>
                    {m.code && <span className="text-xs text-slate-500">{m.code}</span>}
                    {!m.active && <span className="text-[11px] font-semibold rounded-full bg-slate-100 text-slate-700 px-2 py-0.5">Left</span>}
                    <span className="ms-auto tabular-nums text-slate-700" dir="ltr">TDS {rupees(m.tds)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  )
}
