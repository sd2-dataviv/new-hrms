import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Upload, Users, CalendarDays, HandCoins, Coins, Images, Download, FileCheck2, Loader2, AlertTriangle,
  KeyRound, CheckCircle2, ArrowLeft, History, Boxes, CalendarClock,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { focusFirstError, invalidProps } from '../services/validate'

// A file of thousands of rows can take minutes to check and save
const LONG = { timeout: 15 * 60_000 }
import { errorText } from '../services/errors'
import Tabs from '../components/Tabs'

/* Phase 8 A: bulk registration and data import (HR only).
   A file is checked first (nothing saved), then imported. New employees get a temporary password,
   listed once in a login sheet. Face photos come as a zip of pictures named by employee code. */

// A blob request's error body is a Blob too: read the JSON detail out of it.
async function blobErrorText(e, fallback) {
  const data = e?.response?.data
  if (data instanceof Blob) {
    try {
      const d = JSON.parse(await data.text())?.detail
      if (typeof d === 'string') return d
      if (d?.message) return d.message
    } catch { /* not JSON */ }
  }
  return errorText(e, fallback)
}

async function saveBlob(path, fallbackName = 'file') {
  try {
    const r = await api.get(path, { responseType: 'blob' })
    const url = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = url
    a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || fallbackName
    a.click()
    URL.revokeObjectURL(url)
    return true
  } catch (e) {
    toast.error(await blobErrorText(e, 'Could not download'))
    return false
  }
}

const TABS = [
  ['employees', 'Employees', Users],
  ['leave_balances', 'Leave Balances', CalendarDays],
  ['loans', 'Loans', HandCoins],
  ['allowances', 'Allowances', Coins],
  ['ytd', 'Year So Far', CalendarClock],
  ['ytd_jm', 'Year So Far (Jamaica)', CalendarClock],                   // §83: shown with a Jamaican company
  ['assets', 'Assets', Boxes],
  ['faces', 'Face Photos', Images],
]
// 40 B: the server's limits (services/bulk_import.py)
const MB = 1024 * 1024
function fileProblem(f, { exts, maxMb }) {
  if (!f) return 'Choose a file first'
  if (!f.size) return 'This file is empty'
  if (!exts.some((x) => f.name.toLowerCase().endsWith(x))) return `Choose a ${exts.join(' or ')} file`
  if (f.size > maxMb * MB) return `The file is larger than ${maxMb} MB`
  return ''
}
const KIND_LABEL = { employees: 'Employees', leave_balances: 'Leave balances', loans: 'Loans', allowances: 'Allowances', ytd: 'The year so far (from the old payroll)', ytd_jm: 'The year so far, Jamaica', assets: 'Assets', faces: 'Face photos' }
const STATUS_TONE = { done: 'bg-green-100 text-green-700', running: 'bg-blue-100 text-blue-700', failed: 'bg-red-100 text-red-700' }
const STATUS_LABEL = { done: 'Done', running: 'Running', failed: 'Failed' }
const FACE_TONE = { enrolled: 'bg-green-100 text-green-700', failed: 'bg-red-100 text-red-700', skipped: 'bg-slate-100 text-slate-600' }
const FACE_LABEL = { enrolled: 'Enrolled', failed: 'Failed', skipped: 'Skipped' }

const Badge = ({ tone, children }) => <span className={`px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ${tone}`}>{children}</span>
const when = (s) => {
  if (!s) return '—'
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : `${s}Z`)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString()
}
const th = 'px-4 py-3 text-start font-medium'
const td = 'px-4 py-3'

/* Roadmap 22: rows that import, but are worth a look (e.g. no joining day) */
function WarningsTable({ warnings }) {
  if (!warnings?.length) return null
  return (
    <div className="card overflow-x-auto">
      <p className="px-4 pt-3 text-sm font-semibold text-amber-700 flex items-center gap-1.5"><AlertTriangle size={15} aria-hidden="true" /> Worth a Look ({warnings.length})</p>
      <table className="w-full text-sm min-w-[480px] mt-2" data-testid="import-warnings">
        <thead className="table-head"><tr>{['Row', 'Column', 'Note'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {warnings.slice(0, 200).map((w, i) => (
            <tr key={i}><td className={`${td} tabular-nums`}>{w.row ?? '—'}</td><td className={td}>{w.column || '—'}</td><td className={`${td} text-amber-800`}>{w.message}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ErrorsTable({ errors }) {
  if (!errors?.length) return null
  return (
    <div className="card overflow-x-auto">
      <p className="px-4 pt-3 text-sm font-semibold text-red-700 flex items-center gap-1.5"><AlertTriangle size={15} aria-hidden="true" /> Rows with Problems</p>
      <table className="w-full text-sm min-w-[480px] mt-2" data-testid="import-errors">
        <thead className="table-head"><tr>{['Row', 'Column', 'Problem'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {errors.map((e, i) => (
            <tr key={i}><td className={`${td} tabular-nums`}>{e.row ?? '—'}</td><td className={td}>{e.column || '—'}</td><td className={`${td} text-red-700`}>{e.message}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function CheckSummary({ check }) {
  const items = [['Rows', check.rows], ['OK', check.ok_rows], ['With errors', check.error_rows], ['Will be added', check.creates], ['Will be updated', check.updates]]
  return (
    <div className="grid grid-cols-2 sm:grid-cols-5 gap-3" data-testid="import-summary">
      {items.map(([l, v]) => (
        <div key={l} className="card p-3">
          <p className="text-xs text-slate-500">{l}</p>
          <p className={`text-lg font-semibold ${l === 'With errors' && v > 0 ? 'text-red-600' : 'text-slate-900'}`}>{v ?? 0}</p>
        </div>
      ))}
    </div>
  )
}

function PreviewTable({ preview }) {
  if (!preview?.length) return null
  return (
    <div className="card overflow-x-auto">
      <p className="px-4 pt-3 text-sm font-semibold text-slate-800">First Rows</p>
      <table className="w-full text-sm min-w-[480px] mt-2" data-testid="import-preview">
        <thead className="table-head"><tr>{['Row', 'Action', 'Details'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {preview.slice(0, 20).map((p, i) => (
            <tr key={i}>
              <td className={`${td} tabular-nums`}>{p.row}</td>
              <td className={td}>{p.action === 'update' ? <Badge tone="bg-amber-100 text-amber-800">Update</Badge> : <Badge tone="bg-green-100 text-green-700">New</Badge>}</td>
              <td className={`${td} text-slate-600`}>{p.summary}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function CredentialsCard({ batchId, onDownloaded }) {
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const download = async () => {
    setBusy(true)
    const ok = await saveBlob(`/api/imports/batches/${batchId}/credentials.xlsx`, 'login-sheet.xlsx')
    setBusy(false)
    if (ok) { setDone(true); toast.success('Login sheet downloaded'); onDownloaded?.() }
  }
  return (
    <div className="rounded-xl border-2 border-amber-300 bg-amber-50 p-4 space-y-3" data-testid="credentials-card" role="alert">
      <p className="flex gap-2 text-sm text-amber-900">
        <KeyRound size={18} className="mt-0.5 shrink-0 text-amber-600" />
        <span><strong>Download the login sheet now:</strong> it has each new employee's temporary password and can be downloaded only once. Everyone must change it at first sign-in.</span>
      </p>
      {done
        ? <p className="text-sm font-medium text-green-700 flex items-center gap-1.5"><CheckCircle2 size={15} /> Downloaded. Keep the sheet somewhere safe and hand each person their own line.</p>
        : <button type="button" className="btn-primary" disabled={busy} onClick={download}>
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} {busy ? 'Downloading…' : 'Download Login Sheet'}
        </button>}
    </div>
  )
}

function ResultCard({ result }) {
  return (
    <div className="card p-4 space-y-2" data-testid="import-result">
      <p className="font-semibold text-slate-900 flex items-center gap-1.5"><CheckCircle2 size={16} className="text-green-600" aria-hidden="true" /> Import Finished</p>
      <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-slate-700">
        <span>Added: <strong data-testid="import-created">{result.created ?? 0}</strong></span>
        <span>Updated: <strong data-testid="import-updated">{result.updated ?? 0}</strong></span>
        <span>Skipped: <strong data-testid="import-skipped">{result.skipped ?? 0}</strong></span>
      </div>
      {result.skipped > 0 && <p className="text-xs text-slate-500">Skipped rows had errors: fix them in the file and import it again (rows already imported are updated, not added twice).</p>}
    </div>
  )
}

/* ─────────────────────────────────────── Employees, leave balances, loans, allowances */
function DataImport({ kind, info }) {
  const qc = useQueryClient()
  const [file, setFile] = useState(null)
  const [check, setCheck] = useState(null)
  const [mode, setMode] = useState('valid_only')
  const [result, setResult] = useState(null)
  const [fileError, setFileError] = useState('')
  const label = KIND_LABEL[kind] || info?.label || kind
  const fileId = `import-file-${kind}`

  const form = (extra = {}) => {
    const fd = new FormData()
    fd.append('file', file)
    Object.entries(extra).forEach(([k, v]) => fd.append(k, v))
    return fd
  }
  const doCheck = useMutation({
    mutationFn: () => api.post(`/api/imports/${kind}/check`, form(), LONG).then((r) => r.data),
    onSuccess: (r) => { setCheck(r); setResult(null); toast.success('File checked') },
    onError: (e) => { setCheck(null); setFileError(errorText(e, 'Could not check the file')); focusFirstError() },
  })
  const doImport = useMutation({
    mutationFn: () => api.post(`/api/imports/${kind}`, form({ mode }), LONG).then((r) => r.data),
    onSuccess: (r) => {
      setResult(r)
      qc.invalidateQueries({ queryKey: ['import-batches'] })
      qc.invalidateQueries({ queryKey: ['employees'] })
      toast.success(`Imported: ${r.created ?? 0} new, ${r.updated ?? 0} updated`)
    },
    onError: (e) => {
      // All or nothing with errors: the server answers with the check result, nothing saved
      const d = e?.response?.data?.detail
      if (d && typeof d === 'object' && !Array.isArray(d) && Array.isArray(d.errors)) setCheck({ ...check, ...d })
      toast.error(errorText(e, 'Could not import the file'))
    },
  })

  const pick = (f) => { setFile(f || null); setCheck(null); setResult(null); setFileError('') }
  const submitCheck = (e) => {
    e.preventDefault()
    const bad = fileProblem(file, { exts: ['.xlsx', '.xlsm', '.csv'], maxMb: 10 })
    if (bad) { setFileError(bad); focusFirstError(); return }
    doCheck.mutate()
  }
  const count = check ? (mode === 'all_or_nothing' ? check.rows : check.ok_rows) ?? 0 : 0
  const canImport = !!file && !!check && !result && !doImport.isPending && count > 0
  const columns = info?.columns || []

  return (
    <div className="space-y-4">
      <div className="card p-4 space-y-3">
        <p className="text-sm text-slate-600">{info?.description || `Add or update ${label.toLowerCase()} from an Excel or CSV file.`}</p>
        {kind === 'employees' && <p className="text-xs text-slate-500" data-testid="import-other-exports">Exports from Keka, greytHR, Zoho People or RazorpayX Payroll can be uploaded as they are: their column names are recognised.</p>}
        {columns.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm min-w-[480px]" data-testid="import-columns">
              <thead className="table-head"><tr>{['Column', 'Needed', 'What to Put in'].map((h) => <th key={h} className="px-3 py-2 text-start font-medium">{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-slate-100">
                {columns.map((c) => (
                  <tr key={c.key}>
                    <td className="px-3 py-2 font-medium text-slate-800">{c.label}</td>
                    <td className="px-3 py-2">{c.required ? <Badge tone="bg-red-100 text-red-700">Required</Badge> : <span className="text-xs text-slate-400">Optional</span>}</td>
                    <td className="px-3 py-2 text-slate-600">{c.help || ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-secondary" aria-label={`Download template for ${label}`}
            onClick={() => saveBlob(`/api/imports/${kind}/template.xlsx`, `${kind}-template.xlsx`)}>
            <Download size={15} /> Download Template
          </button>
          <span className="text-xs text-slate-500">Fill in the template, one row per {kind === 'employees' ? 'person' : kind === 'ytd' || kind === 'ytd_jm' ? 'person and month' : 'entry'}, and keep the header row.</span>
        </div>
      </div>

      <form className="card p-4 space-y-4" data-testid={`import-form-${kind}`} onSubmit={submitCheck} noValidate>
        <div className="grid gap-3 md:grid-cols-[1fr_auto] items-start">
          <div className="min-w-0">
            <label className="label label-req" htmlFor={fileId}>Excel or CSV file</label>
            <input id={fileId} type="file" accept=".xlsx,.xlsm,.csv" className="input py-1.5" data-testid="import-file"
              onChange={(e) => pick(e.target.files?.[0])} {...invalidProps(fileId, fileError)} />
            {fileError ? <p id={`${fileId}-error`} className="field-error" role="alert">{fileError}</p>
              : <p className="text-xs text-slate-500 mt-1">Up to 10 MB and 5,000 rows.</p>}
          </div>
          <button type="submit" className="btn-secondary md:mt-6" disabled={doCheck.isPending}>
            {doCheck.isPending ? <Loader2 size={15} className="animate-spin" /> : <FileCheck2 size={15} />} {doCheck.isPending ? 'Checking…' : 'Check File'}
          </button>
        </div>

        {check && <CheckSummary check={check} />}
        {check && <ErrorsTable errors={check.errors} />}
        {check && <WarningsTable warnings={check.warnings} />}
        {check && <PreviewTable preview={check.preview} />}

        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold text-slate-800">If Some Rows Have Errors</legend>
          <div className="flex items-start gap-2 text-sm">
            <input type="radio" id={`mode-valid-${kind}`} name={`mode-${kind}`} value="valid_only" className="mt-1"
              checked={mode === 'valid_only'} onChange={() => setMode('valid_only')} />
            <label htmlFor={`mode-valid-${kind}`}>Import the good rows, skip rows with errors</label>
          </div>
          <div className="flex items-start gap-2 text-sm">
            <input type="radio" id={`mode-all-${kind}`} name={`mode-${kind}`} value="all_or_nothing" className="mt-1"
              checked={mode === 'all_or_nothing'} onChange={() => setMode('all_or_nothing')} />
            <label htmlFor={`mode-all-${kind}`}>Import nothing unless every row is correct</label>
          </div>
        </fieldset>

        <div className="flex flex-wrap items-center justify-end gap-3">
          {!check && <p className="text-xs text-slate-500">Check the file first: nothing is saved until you press Import.</p>}
          {check && mode === 'all_or_nothing' && check.error_rows > 0 && !result && (
            <p className="text-xs text-red-600">This file has rows with errors, so nothing will be imported. Fix them and check again.</p>
          )}
          <button type="button" className="btn-primary" disabled={!canImport} onClick={() => doImport.mutate()} data-testid="import-run">
            {doImport.isPending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />} {doImport.isPending ? 'Importing…' : `Import ${count} ${count === 1 ? 'Row' : 'Rows'}`}
          </button>
        </div>
      </form>

      {result && <ResultCard result={result} />}
      {result?.errors?.length > 0 && !check?.errors?.length && <ErrorsTable errors={result.errors} />}
      {result?.credentials && result.batch_id != null && (
        <CredentialsCard batchId={result.batch_id} onDownloaded={() => qc.invalidateQueries({ queryKey: ['import-batches'] })} />
      )}
    </div>
  )
}

/* ─────────────────────────────────────── Face photos (zip, processed in the background) */
function FaceImport() {
  const qc = useQueryClient()
  const [file, setFile] = useState(null)
  const [replace, setReplace] = useState(false)
  const [batchId, setBatchId] = useState(null)
  const [fileError, setFileError] = useState('')
  const upload = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('replace', replace ? 'true' : 'false')
      return api.post('/api/imports/faces', fd, LONG).then((r) => r.data)
    },
    onSuccess: (r) => { setBatchId(r.batch_id); qc.invalidateQueries({ queryKey: ['import-batches'] }); toast.success('Photos uploaded: enrolling faces') },
    onError: (e) => { setFileError(errorText(e, 'Could not upload the photos')); focusFirstError() },
  })
  const batch = useQuery({
    queryKey: ['import-batch', batchId],
    enabled: batchId != null,
    queryFn: () => api.get(`/api/imports/batches/${batchId}`).then((r) => r.data),
    refetchInterval: (q) => (!q.state.data || q.state.data.status === 'running' ? 2000 : false),
  })
  const b = batch.data
  const status = b?.status
  const prevStatus = useRef(null)
  useEffect(() => {
    if (prevStatus.current === 'running' && status && status !== 'running') {
      qc.invalidateQueries({ queryKey: ['import-batches'] })
      if (status === 'done') toast.success('Face photos processed')
      else toast.error('The face import stopped with an error')
    }
    prevStatus.current = status
  }, [status, qc])

  const done = b?.progress?.done ?? (status === 'running' ? 0 : b?.results?.length ?? 0)
  const total = b?.progress?.total ?? (b?.results?.length || 0)
  const pct = total ? Math.round((done / total) * 100) : status && status !== 'running' ? 100 : 0
  const results = b?.results || []
  const counts = results.reduce((a, r) => ({ ...a, [r.status]: (a[r.status] || 0) + 1 }), {})

  return (
    <div className="space-y-4">
      <div className="card p-4 space-y-2 text-sm text-slate-600">
        <p>Enrol many faces at once. Put the photos in one zip file, each named by the person's employee code: <span className="font-mono" dir="ltr">E1023.jpg</span>, and for more photos of the same person <span className="font-mono" dir="ltr">E1023_2.jpg</span>, <span className="font-mono" dir="ltr">E1023_3.jpg</span>.</p>
        <ul className="list-disc ps-5 space-y-0.5">
          <li>One photo or more per person. Three photos (straight on, a little to each side) give the best recognition.</li>
          <li>Clear, well-lit faces, one face per photo, no sunglasses or masks.</li>
          <li>The CCTV cameras are the main way attendance is taken, so good photos here matter.</li>
        </ul>
      </div>
      <form className="card p-4 space-y-3" data-testid="face-form" noValidate onSubmit={(e) => {
        e.preventDefault()
        const bad = fileProblem(file, { exts: ['.zip'], maxMb: 300 })
        if (bad) { setFileError(bad); focusFirstError(); return }
        upload.mutate()
      }}>
        <div className="min-w-0">
          <label className="label label-req" htmlFor="face-zip">Zip file of photos</label>
          <input id="face-zip" type="file" accept=".zip" className="input py-1.5" data-testid="face-file"
            onChange={(e) => { setFile(e.target.files?.[0] || null); setFileError('') }} {...invalidProps('face-zip', fileError)} />
          {fileError ? <p id="face-zip-error" className="field-error" role="alert">{fileError}</p>
            : <p className="text-xs text-slate-500 mt-1">Up to 300 MB.</p>}
        </div>
        <div className="flex items-start gap-2 text-sm">
          <input id="face-replace" type="checkbox" className="mt-1" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
          <label htmlFor="face-replace">Replace existing faces (otherwise the photos are added to what is enrolled)</label>
        </div>
        <div className="flex justify-end">
          <button type="submit" className="btn-primary" disabled={upload.isPending || status === 'running'}>
            {upload.isPending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />} {upload.isPending ? 'Uploading…' : 'Upload Photos'}
          </button>
        </div>
      </form>

      {batchId != null && (
        <div className="card p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <span className="font-medium text-slate-800 flex items-center gap-1.5">
              {status === 'running' || !b ? <Loader2 size={15} className="animate-spin text-brand-600" /> : status === 'done' ? <CheckCircle2 size={15} className="text-green-600" /> : <AlertTriangle size={15} className="text-red-600" />}
              {!b || status === 'running' ? 'Enrolling faces…' : status === 'done' ? 'Finished' : 'Stopped with an error'}
            </span>
            <span className="text-slate-500 tabular-nums" data-testid="face-progress-text">{done} of {total}</span>
          </div>
          <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden" data-testid="face-progress" role="progressbar"
            aria-label="Face photos processed" aria-valuemin={0} aria-valuemax={total || 100} aria-valuenow={total ? done : pct}>
            <div className={`h-full rounded-full transition-all ${status === 'failed' ? 'bg-red-500' : 'bg-brand-600'}`} style={{ width: `${pct}%` }} />
          </div>
          {status && status !== 'running' && results.length > 0 && (
            <p className="text-sm text-slate-600">Enrolled: <strong>{counts.enrolled || 0}</strong> · Failed: <strong>{counts.failed || 0}</strong> · Skipped: <strong>{counts.skipped || 0}</strong></p>
          )}
        </div>
      )}

      {status && status !== 'running' && (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[520px]" data-testid="face-results">
            <thead className="table-head"><tr>{['Code', 'Name', 'Result', 'Note'].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {results.length === 0 && <tr><td colSpan={4}><EmptyState compact icon={Images} title="No Photos Found" text="The zip file had no photos named by employee code, like E1023.jpg." /></td></tr>}
              {results.map((r, i) => (
                <tr key={`${r.code}-${i}`}>
                  <td className={`${td} font-mono`} dir="ltr">{r.code}</td>
                  <td className={td}>{r.name || '—'}</td>
                  <td className={td}><Badge tone={FACE_TONE[r.status] || 'bg-slate-100'}>{FACE_LABEL[r.status] || r.status}</Badge></td>
                  <td className={`${td} ${r.status === 'failed' ? 'text-red-700' : 'text-slate-500'}`}>{r.message || ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────────────── Recent imports */
function RecentImports() {
  const qc = useQueryClient()
  const batchesQ = useQuery({
    queryKey: ['import-batches'],
    queryFn: () => api.get('/api/imports/batches').then((r) => r.data),
    refetchInterval: (q) => ((q.state.data || []).some((b) => b.status === 'running') ? 5000 : false),
  })
  const { data: rows = [], isLoading } = batchesQ
  const [busy, setBusy] = useState(null)
  const sheet = async (b) => {
    setBusy(b.id)
    const ok = await saveBlob(`/api/imports/batches/${b.id}/credentials.xlsx`, 'login-sheet.xlsx')
    setBusy(null)
    qc.invalidateQueries({ queryKey: ['import-batches'] })
    if (ok) toast.success('Login sheet downloaded')
  }
  return (
    <section className="space-y-2">
      <h2 className="font-semibold text-slate-800 flex items-center gap-2"><History size={16} aria-hidden="true" /> Recent Imports</h2>
      {isLoading ? <LoadingSpinner /> : batchesQ.isError ? (
        <LoadError error={batchesQ.error} onRetry={batchesQ.refetch} retrying={batchesQ.isFetching} fallback="Could not load the recent imports" testId="import-batches-load-error" />
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[820px]" data-testid="import-batches">
            <thead className="table-head"><tr>{['When', 'What', 'File', 'Added', 'Updated', 'Skipped', 'Errors', 'Status', ''].map((h, i) => <th key={i} className={th}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.length === 0 && <tr><td colSpan={9}><EmptyState compact icon={History} title="No Imports Yet" text="Check and import a file above, and it is listed here." /></td></tr>}
              {rows.map((b) => (
                <tr key={b.id} data-testid={`import-batch-${b.id}`}>
                  <td className={`${td} whitespace-nowrap`}>{when(b.created_at)}{b.by && <span className="block text-xs text-slate-400">{b.by}</span>}</td>
                  <td className={td}>{KIND_LABEL[b.kind] || b.kind}</td>
                  <td className={`${td} text-slate-600 break-all`}>{b.file_name}</td>
                  <td className={`${td} tabular-nums`}>{b.created ?? 0}</td>
                  <td className={`${td} tabular-nums`}>{b.updated ?? 0}</td>
                  <td className={`${td} tabular-nums`}>{b.skipped ?? 0}</td>
                  <td className={`${td} tabular-nums ${b.error_count ? 'text-red-600 font-medium' : ''}`}>{b.error_count ?? 0}</td>
                  <td className={td}>
                    <Badge tone={STATUS_TONE[b.status] || 'bg-slate-100'}>{STATUS_LABEL[b.status] || b.status}</Badge>
                    {b.status === 'running' && b.progress && <span className="block text-xs text-slate-400 tabular-nums">{b.progress.done} of {b.progress.total}</span>}
                  </td>
                  <td className={`${td} text-end`}>
                    {b.credentials_available && (
                      <button type="button" className="btn-secondary text-xs py-1" disabled={busy === b.id} onClick={() => sheet(b)}
                        aria-label={`Download login sheet for ${b.file_name}`}>
                        {busy === b.id ? <Loader2 size={13} className="animate-spin" /> : <KeyRound size={13} />} Login Sheet
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export default function BulkImport() {
  const [params, setParams] = useSearchParams()
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const jamaica = (entities.data || []).some((e) => e.is_active && e.payroll_pack === 'jamaica')
  const tabs = TABS.filter(([k]) => k !== 'ytd_jm' || jamaica || params.get('tab') === 'ytd_jm')
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'employees'
  const kindsQ = useQuery({
    queryKey: ['import-kinds'],
    queryFn: () => api.get('/api/imports/kinds').then((r) => r.data),
    staleTime: 5 * 60_000,
  })
  const { data: kinds = [], isLoading } = kindsQ
  const info = kinds.find((k) => k.kind === tab)
  return (
    <div className="space-y-5">
      <div>
        <Link to={tab === 'assets' ? '/asset-register' : '/employees'} className="text-xs text-slate-500 hover:text-brand-700 inline-flex items-center gap-1"><ArrowLeft size={13} className="rtl:rotate-180" /> {tab === 'assets' ? 'Assets' : 'Employees'}</Link>
        <h1 className="page-title flex items-center gap-2 mt-1"><Upload size={22} className="text-brand-600" aria-hidden="true" /> Bulk Import</h1>
        <p className="text-sm text-slate-500 mt-0.5">Add or update many people at once from an Excel or CSV file: employees, leave balances, loans and allowances, the year so far from the old payroll, and face photos for the cameras. Check the file first; nothing is saved until you import it.</p>
      </div>
      <Tabs label="What to Import" value={tab} onChange={(key) => setParams({ tab: key })}
        tabs={tabs.map(([key, label, Icon]) => ({ id: key, label, icon: Icon }))} />
      {tab === 'faces' ? <FaceImport /> : isLoading ? <LoadingSpinner /> : kindsQ.isError
        ? <LoadError error={kindsQ.error} onRetry={kindsQ.refetch} retrying={kindsQ.isFetching} fallback="Could not load the import types" testId="import-kinds-load-error" />
        : <DataImport key={tab} kind={tab} info={info} />}
      <RecentImports />
    </div>
  )
}
