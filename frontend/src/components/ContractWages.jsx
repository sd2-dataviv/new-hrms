import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Wallet, Play, Download, Upload, Loader2, FileCheck2, PenLine, AlertTriangle, CheckCircle2, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import SignaturePad from './SignaturePad'
import { errorText } from '../services/errors'
import { focusFirstError, invalidProps, todayISO } from '../services/validate'
import { splitErrors, FormError } from './expenseCommon'
import { plural } from '../services/plural'

/* Roadmap 36 C: the principal employer's monthly wage check of each contractor at each site: the wage sheet (from our
   attendance or the contractor's Excel), its findings, the ECR / ESI match, the paid proof and the signed certificate. */

const pill = 'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium'
const FINDING = {
  min_wage: 'Below the Minimum Wage', overtime: 'Overtime Below Double Rate', deductions: 'Deductions Over Half',
  net: 'Net Does Not Add Up', no_minimum: 'No Minimum Wage Set', no_grade: 'No Skill Grade',
}
const BAD = ['min_wage', 'overtime', 'deductions', 'net']
const PROOF = [['bank_file', 'Bank File'], ['wage_register', 'Signed Wage Register']]
const LONG = { timeout: 5 * 60_000 }
const thisMonth = () => todayISO().slice(0, 7)
const monthOk = (v) => /^\d{4}-(0[1-9]|1[0-2])$/.test(v || '') && v >= '2020-01' && v <= thisMonth()
const monthText = (y, m) => new Date(y, m - 1, 15).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })
const dateText = (iso) => (iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
const whenText = (iso) => (iso ? new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '')
const inr = (n) => (n == null ? '—' : `₹${Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`)
const ifMatch = (version) => (version ? { headers: { 'If-Match': `"${version}"` } } : {})
const digits = (v) => (/^\d+$/.test(v || '') ? v : '')

async function saveFile(path, fallbackName, params) {
  const r = await api.get(path, { params, responseType: 'blob' })
  const href = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = href
  a.download = (r.headers?.['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(href), 30_000)
}

function useWagesUrl() {
  const [params, setParams] = useSearchParams()
  const raw = params.get('month') || ''
  const month = monthOk(raw) ? raw : thisMonth()
  const set = (changes) => setParams((p) => {
    const n = new URLSearchParams(p)
    for (const [k, v] of Object.entries(changes)) { if (v) n.set(k, String(v)); else n.delete(k) }
    return n
  }, { replace: true })
  return { month, agency: digits(params.get('agency')), site: digits(params.get('site')), set }
}

function Yes({ ok, label }) {
  return ok ? <span className={`${pill} bg-emerald-50 text-emerald-700`}>{label}</span>
    : <span className={`${pill} bg-rose-50 text-rose-700`}>No {label}</span>
}

function StatusChip({ r }) {
  if (r.status === 'certified') return <span className={`${pill} bg-emerald-50 text-emerald-700`}>Certified</span>
  if (r.status === 'run') return r.with_findings ? <span className={`${pill} bg-amber-50 text-amber-800`}>{r.with_findings} With Findings</span>
    : <span className={`${pill} bg-sky-50 text-sky-700`}>Checked, Not Certified</span>
  return <span className={`${pill} bg-slate-100 text-slate-600`}>Not Run</span>
}

export default function ContractWages({ overview }) {
  const u = useWagesUrl()
  const [y, m] = u.month.split('-').map(Number)
  const [pickAgency, setPickAgency] = useState(u.agency)
  const [pickSite, setPickSite] = useState(u.site)
  const q = useQuery({ queryKey: ['contract-labour', 'wages', y, m],
    queryFn: () => api.get('/api/contract-labour/wages', { params: { year: y, month: m } }).then((r) => r.data) })
  const open = (agency, site) => { setPickAgency(String(agency)); setPickSite(String(site)); u.set({ agency, site }) }
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">Each month, check every contractor's wages at each site: the minimum wage for the skill grade, overtime at double rate, deductions within half the wages and pay by the 7th (the 10th from 1,000 workers). Then match the contractor's ECR and ESI list, upload the paid proof and certify. Confirm the rules with your labour law advisor.</p>
      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label className="label" htmlFor="cw-month">Month</label>
          <input id="cw-month" type="month" className="input w-auto" min="2020-01" max={thisMonth()} value={u.month}
            onChange={(e) => monthOk(e.target.value) && u.set({ month: e.target.value })} data-testid="cw-month" />
        </div>
        <div>
          <label className="label" htmlFor="cw-agency">Contractor</label>
          <select id="cw-agency" className="input w-full sm:w-auto sm:max-w-[16rem]" value={pickAgency} onChange={(e) => setPickAgency(e.target.value)} data-testid="cw-pick-agency">
            <option value="">Pick…</option>{overview.agencies.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
        </div>
        <div>
          <label className="label" htmlFor="cw-site">Site</label>
          <select id="cw-site" className="input w-full sm:w-auto sm:max-w-[16rem]" value={pickSite} onChange={(e) => setPickSite(e.target.value)} data-testid="cw-pick-site">
            <option value="">Pick…</option>{overview.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        </div>
        <button type="button" className="btn-secondary" disabled={!pickAgency || !pickSite} onClick={() => open(pickAgency, pickSite)} data-testid="cw-open">Open Check</button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the wage checks" /> : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm sm:min-w-[860px]" data-testid="cw-month-table">
            <caption className="sr-only">Contractors and sites in {monthText(y, m)}</caption>
            <thead className="table-head"><tr>{['Contractor', 'Site', 'Punched', 'Wage Check', 'Challans', 'ECR', 'ESI List', ''].map((h, i) => <th key={i} className="px-3 py-2 text-start font-medium">{h || <span className="sr-only">Open</span>}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.rows.map((r) => (
                <tr key={`${r.agency_id}-${r.location_id}`} className={String(r.agency_id) === u.agency && String(r.location_id) === u.site ? 'bg-brand-50/40' : ''}
                  data-testid={`cw-row-${r.agency_id}-${r.location_id}`}>
                  <td className="px-3 py-2 font-medium text-slate-900 max-w-[14rem] truncate" title={r.agency}>{r.agency}</td>
                  <td className="px-3 py-2 max-w-[12rem] truncate" title={r.location}>{r.location}</td>
                  <td className="px-3 py-2 tabular-nums">{r.punched}</td>
                  <td className="px-3 py-2"><StatusChip r={r} /></td>
                  <td className="px-3 py-2 space-x-1 whitespace-nowrap"><Yes ok={r.pf_challan} label="PF" /><Yes ok={r.esi_challan} label="ESI" /></td>
                  <td className="px-3 py-2"><Yes ok={r.ecr} label="ECR" /></td>
                  <td className="px-3 py-2"><Yes ok={r.esi_list} label="List" /></td>
                  <td className="px-3 py-2 text-end"><button type="button" className="btn-secondary text-xs" onClick={() => open(r.agency_id, r.location_id)}
                    aria-label={`Open the wage check of ${r.agency} at ${r.location}`} data-testid={`cw-open-${r.agency_id}-${r.location_id}`}>Open</button></td>
                </tr>
              ))}
              {q.data.rows.length === 0 && <tr><td colSpan={8}><EmptyState icon={Wallet} compact title="No Contract Work This Month"
                text={`No contract worker punched in ${monthText(y, m)}. Pick a contractor and site above to check them anyway.`} /></td></tr>}
            </tbody>
          </table>
        </div>
      )}
      {u.agency && u.site && <CheckPanel key={`${u.agency}-${u.site}-${u.month}`} agencyId={u.agency} siteId={u.site} y={y} m={m}
        onClose={() => u.set({ agency: '', site: '' })} />}
    </div>
  )
}

function CheckPanel({ agencyId, siteId, y, m, onClose }) {
  const qc = useQueryClient()
  const sheetRef = useRef(null)
  const [uploadErrors, setUploadErrors] = useState(null)
  const params = { agency_id: agencyId, location_id: siteId, year: y, month: m }
  const q = useQuery({ queryKey: ['contract-labour', 'wages', 'check', params],
    queryFn: () => api.get('/api/contract-labour/wages/check', { params }).then((r) => r.data) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['contract-labour', 'wages'] })
  const conflict = (e, fallback) => { if (e?.response?.status === 412) refresh(); toast.error(errorText(e, fallback)) }
  const c = q.data?.check
  const run = useMutation({
    mutationFn: () => api.post('/api/contract-labour/wages/run', { agency_id: Number(agencyId), location_id: Number(siteId), year: y, month: m },
      { ...ifMatch(c?.version), ...LONG }).then((r) => r.data),
    onSuccess: (d) => { setUploadErrors(null); refresh(); toast.success(`Checked ${plural(d.check.summary.workers, 'worker')}`) },
    onError: (e) => conflict(e, 'Could not run the wage check'),
  })
  const upload = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      Object.entries(params).forEach(([k, v]) => fd.append(k, String(v)))
      fd.append('file', file)
      return api.post('/api/contract-labour/wages/upload', fd, { ...ifMatch(c?.version), ...LONG }).then((r) => r.data)
    },
    onSuccess: (r) => {
      setUploadErrors(r.errors.length ? r.errors : null)
      refresh()
      if (!r.saved) toast.error('No row could be read: see the errors below')
      else toast.success(`${plural(r.saved, 'row')} saved${r.errors.length ? `, ${r.errors.length} skipped` : ''}`)
    },
    onError: (e) => conflict(e, 'Could not read the sheet'),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the wage check" />
  const d = q.data
  const locked = !!c?.locked
  return (
    <section className="card p-4 space-y-4" aria-labelledby="cw-title" data-testid="cw-panel">
      <div className="flex flex-wrap items-start gap-2">
        <div className="flex-1 min-w-[14rem]">
          <h2 id="cw-title" className="text-base font-semibold text-slate-900 [overflow-wrap:anywhere]">{d.agency.name} at {d.site.name}, {monthText(y, m)}</h2>
          <p className="text-xs text-slate-500" data-testid="cw-due">Wages due by {dateText(d.due.on)} ({plural(d.due.headcount, 'worker')} punched for this contractor; the {d.due.day}th applies {d.due.day === 10 ? 'from 1,000 workers' : 'under 1,000 workers'}). {d.punched} punched at this site.</p>
        </div>
        <button type="button" onClick={onClose} aria-label="Close the wage check" className="p-1 rounded-md text-slate-400 hover:bg-slate-100"><X size={18} /></button>
      </div>
      {!locked && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-primary" onClick={() => run.mutate()} disabled={run.isPending || upload.isPending} data-testid="cw-run">
            {run.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Play size={15} aria-hidden="true" />} {c ? 'Run Again from Attendance' : 'Run from Attendance'}</button>
          <button type="button" className="btn-secondary" onClick={() => saveFile('/api/contract-labour/wages/template.xlsx', 'contractor_wage_sheet.xlsx').catch((e) => toast.error(errorText(e, 'Could not download the template')))}>
            <Download size={15} aria-hidden="true" /> Template</button>
          <button type="button" className="btn-secondary" onClick={() => sheetRef.current?.click()} disabled={run.isPending || upload.isPending} data-testid="cw-upload">
            {upload.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} Upload Wage Sheet</button>
          <input ref={sheetRef} type="file" accept=".xlsx" className="hidden" tabIndex={-1} aria-hidden="true" data-testid="cw-upload-file"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) upload.mutate(f) }} />
          {c && <span className="text-xs text-slate-500">{c.source === 'upload' ? `From ${c.sheet_name}` : 'From attendance'}, {whenText(c.run_at)}</span>}
        </div>
      )}
      {uploadErrors && <RowErrors title="Rows Not Read" errors={uploadErrors} testid="cw-upload-errors" onClose={() => setUploadErrors(null)} />}
      {c ? <Findings c={c} /> : <p className="text-sm text-slate-600" data-testid="cw-not-run">Not checked yet: run it from attendance, or upload the contractor's wage sheet.</p>}
      <Statutory d={d} params={params} />
      {c && <Paid c={c} conflict={conflict} refresh={refresh} />}
    </section>
  )
}

function RowErrors({ title, errors, testid, onClose }) {
  return (
    <div className="rounded-lg border border-rose-200 bg-rose-50/60 p-3 space-y-1" role="alert" data-testid={testid}>
      <div className="flex items-center gap-2">
        <p className="text-sm font-medium text-rose-800 flex-1">{title} ({errors.length})</p>
        {onClose && <button type="button" onClick={onClose} aria-label="Hide the errors" className="p-1 rounded-md text-rose-500 hover:bg-rose-100"><X size={15} /></button>}
      </div>
      <ul className="relative text-xs text-rose-800 space-y-0.5 max-h-48 overflow-y-auto" tabIndex={0}>
        {errors.map((e, i) => <li key={i}>Row {e.row}{e.column ? ` (${e.column})` : ''}: {e.error}</li>)}
      </ul>
    </div>
  )
}

function Findings({ c }) {
  const [show, setShow] = useState('all')
  const rows = c.rows.filter((r) => show === 'all' || (show === 'any' ? r.findings.length > 0 : r.findings.some((f) => f.code === show)))
  const s = c.summary
  return (
    <div className="space-y-2">
      {c.findings.map((f) => (
        <p key={f.code} className="flex items-start gap-1.5 text-sm text-rose-700 font-medium" data-testid={`cw-check-${f.code}`}>
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> {f.msg}</p>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm text-slate-700 flex-1 min-w-[14rem]" data-testid="cw-summary">{plural(s.workers, 'worker')}, {s.with_findings} with findings · wages {inr(s.wages)} · net {inr(s.net)}</p>
        <label className="sr-only" htmlFor="cw-filter">Show</label>
        <select id="cw-filter" className="input w-auto" value={show} onChange={(e) => setShow(e.target.value)} data-testid="cw-filter">
          <option value="all">All Workers</option><option value="any">With Findings</option>
          {Object.entries(FINDING).map(([k, label]) => <option key={k} value={k}>{label}{s.by_code?.[k] ? ` (${s.by_code[k]})` : ''}</option>)}
        </select>
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="w-full min-w-full text-sm sm:min-w-[900px]" data-testid="cw-rows">
          <thead className="table-head"><tr>{['Worker', 'Days', 'Wages', 'OT Hours', 'OT Pay', 'Deductions', 'Net', 'Findings'].map((h) => <th key={h} className="px-3 py-2 text-start font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => (
              <tr key={r.employee_id} data-testid={`cw-worker-${r.employee_id}`}>
                <td className="px-3 py-2 max-w-[14rem]"><div className="font-medium text-slate-900 truncate" title={r.name}>{r.name}</div><div className="text-xs text-slate-500 font-mono">{r.code}</div></td>
                <td className="px-3 py-2 tabular-nums">{r.days}</td><td className="px-3 py-2 tabular-nums">{inr(r.wages)}</td>
                <td className="px-3 py-2 tabular-nums">{r.ot_hours}</td><td className="px-3 py-2 tabular-nums">{inr(r.ot_pay)}</td>
                <td className="px-3 py-2 tabular-nums">{inr(r.deductions)}</td><td className="px-3 py-2 tabular-nums">{inr(r.net)}</td>
                <td className="px-3 py-2 min-w-[16rem]">{r.findings.length ? (
                  <ul className="space-y-1">{r.findings.map((f) => (
                    <li key={f.code} className={`text-xs ${BAD.includes(f.code) ? 'text-rose-700' : 'text-amber-800'}`}>
                      <span className="font-semibold">{FINDING[f.code] || f.code}:</span> {f.msg}</li>))}</ul>
                ) : <span className={`${pill} bg-emerald-50 text-emerald-700`}>OK</span>}</td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={8} className="px-3 py-4 text-sm text-slate-500 text-center">No worker matches this filter.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function Statutory({ d, params }) {
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold text-slate-900">PF and ESI by Worker</h3>
      <p className="text-xs text-slate-500">Upload the contractor's ECR (the EPFO text file) and ESI list (Excel) for the month; they are matched by UAN and IP number with the workers who punched here. PF challan: {d.challans.pf ? 'uploaded' : 'missing'} · ESI challan: {d.challans.esi ? 'uploaded' : 'missing'} (Compliance → Challans).</p>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <StatFile kind="ecr" label="ECR" accept=".txt,text/plain" part={d.ecr} params={params} number="UAN" />
        <StatFile kind="esi" label="ESI List" accept=".xlsx" part={d.esi} params={params} number="IP number" />
      </div>
    </div>
  )
}

function StatFile({ kind, label, accept, part, params, number }) {
  const qc = useQueryClient()
  const ref = useRef(null)
  const [err, setErr] = useState('')
  const up = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('agency_id', String(params.agency_id)); fd.append('year', String(params.year)); fd.append('month', String(params.month))
      fd.append('kind', kind); fd.append('file', file)
      return api.post('/api/contract-labour/wages/statutory', fd, LONG).then((r) => r.data)
    },
    onSuccess: (r) => { setErr(''); qc.invalidateQueries({ queryKey: ['contract-labour', 'wages'] }); toast.success(`${label}: ${plural(r.rows, 'line')} read${r.errors.length ? `, ${r.errors.length} with errors` : ''}`) },
    onError: (e) => setErr(splitErrors(e, [], `Could not read the ${label}`).toast),
  })
  const f = part.file
  const mt = part.match
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`cw-${kind}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium text-slate-900 flex-1">{label}</span>
        <button type="button" className="btn-secondary text-xs" onClick={() => ref.current?.click()} disabled={up.isPending} data-testid={`cw-${kind}-upload`}>
          {up.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Upload size={13} aria-hidden="true" />} {f ? 'Replace' : 'Upload'} {label}</button>
        <input ref={ref} type="file" accept={accept} className="hidden" tabIndex={-1} aria-hidden="true" data-testid={`cw-${kind}-file`}
          onChange={(e) => { const x = e.target.files?.[0]; e.target.value = ''; if (x) up.mutate(x) }} />
      </div>
      <FormError text={err} testid={`cw-${kind}-error`} />
      {!f ? <p className="text-xs text-slate-500">Not uploaded for this month.</p> : (
        <div className="space-y-1.5 text-xs">
          <p className="text-slate-600">{f.file_name}: {plural(f.rows, 'line')}, {whenText(f.uploaded_at)}</p>
          {f.errors.length > 0 && <RowErrors title="Lines Not Read" errors={f.errors} testid={`cw-${kind}-line-errors`} />}
          {mt && (
            <ul className="space-y-1" data-testid={`cw-${kind}-match`}>
              <li className="text-slate-700">{mt.matched} matched{mt.others ? ` · ${mt.others} in the file are not among this site's workers` : ''}{mt.not_covered ? ` · ${mt.not_covered} above the ESI wage limit` : ''}</li>
              {mt.missing.length > 0 && <li className="text-rose-700" data-testid={`cw-${kind}-missing`}><span className="font-semibold">Missing ({mt.missing.length}):</span> {mt.missing.map((w) => `${w.name} (${w.no})`).join(', ')}</li>}
              {mt.below.length > 0 && <li className="text-rose-700" data-testid={`cw-${kind}-below`}><span className="font-semibold">Wages below the sheet ({mt.below.length}):</span> {mt.below.map((w) => `${w.name} ${inr(w.filed)} < ${inr(w.sheet)}`).join(', ')}</li>}
              {mt.no_number.length > 0 && <li className="text-amber-800" data-testid={`cw-${kind}-no-number`}><span className="font-semibold">No {number} on record ({mt.no_number.length}):</span> {mt.no_number.map((w) => w.name).join(', ')}</li>}
              {!mt.missing.length && !mt.below.length && !mt.no_number.length && <li className="text-emerald-700 flex items-center gap-1"><CheckCircle2 size={13} aria-hidden="true" /> Every worker who punched is in the {label}.</li>}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}

function Paid({ c, conflict, refresh }) {
  const proofRef = useRef(null)
  const [paidOn, setPaidOn] = useState(c.paid_on || '')
  const [kind, setKind] = useState(c.proof?.kind || 'bank_file')
  const [f, setF] = useState({ name: '', designation: '', confirm: false, drawing: '' })
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const firstDay = `${c.year}-${String(c.month).padStart(2, '0')}-01`
  const ver = useRef(c.version)                    // each save returns the new version: the next step sends it at once
  useEffect(() => { ver.current = c.version }, [c.version])
  const chain = useRef(Promise.resolve())          // one step at a time: a quick upload waits for the date's save
  const step = (send) => {
    const p = chain.current.then(() => send(ifMatch(ver.current))).then((r) => { if (r.data?.version) ver.current = r.data.version; return r.data })
    chain.current = p.catch(() => {})
    return p
  }
  const savePaid = useMutation({
    mutationFn: () => step((h) => api.put(`/api/contract-labour/wages/${c.id}`, { paid_on: paidOn || null }, h)),
    onSuccess: () => { setErrors((e) => ({ ...e, paid_on: undefined })); refresh(); toast.success('Payment date saved') },
    onError: (e) => { const r = splitErrors(e, ['paid_on'], 'Could not save the date'); if (r.fields.paid_on) { setErrors((x) => ({ ...x, paid_on: r.fields.paid_on })); focusFirstError() } else conflict(e, 'Could not save the date') },
  })
  const proof = useMutation({
    mutationFn: ({ file, kind }) => { const fd = new FormData(); fd.append('kind', kind); fd.append('file', file); return step((h) => api.post(`/api/contract-labour/wages/${c.id}/proof`, fd, { ...h, ...LONG })) },
    onSuccess: () => { refresh(); toast.success('Proof uploaded') },
    onError: (e) => conflict(e, 'Could not upload the proof'),
  })
  const certify = useMutation({
    mutationFn: () => step((h) => api.post(`/api/contract-labour/wages/${c.id}/certify`, f, h)),
    onSuccess: () => { refresh(); toast.success('Wages certified as paid') },
    onError: (e) => {
      if (e?.response?.status === 412) refresh()
      const r = splitErrors(e, ['name', 'designation', 'confirm', 'drawing'], 'Could not certify')
      setErrors(r.fields); setFormError(r.text); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (f.name.trim().length < 2) errs.name = "Type the representative's name"
    if (!f.confirm) errs.confirm = 'Tick to certify that the wages were paid'
    if (!f.drawing) errs.drawing = 'Sign in the box'
    setErrors(errs); setFormError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    certify.mutate()
  }
  if (c.certified) {
    return (
      <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3 text-sm text-emerald-900 space-y-1" data-testid="cw-certified">
        <p className="flex items-center gap-1.5 font-medium"><FileCheck2 size={15} aria-hidden="true" /> Wages certified as paid on {dateText(c.paid_on)}</p>
        <p>By {c.certified.name}{c.certified.designation ? `, ${c.certified.designation}` : ''} ({c.certified.by}), {whenText(c.certified.at)}. Proof: {c.proof?.label}, {c.proof?.file_name}.</p>
      </div>
    )
  }
  const ready = c.paid_on && c.proof
  return (
    <div className="space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Paid Proof and Certificate</h3>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="space-y-1">
          <label className="label label-req" htmlFor="cw-paid-on">Wages Paid On</label>
          <div className="flex gap-2">
            <input id="cw-paid-on" type="date" className="input" min={firstDay} max={todayISO()} value={paidOn} onChange={(e) => setPaidOn(e.target.value)}
              {...invalidProps('cw-paid-on', errors.paid_on)} data-testid="cw-paid-on" />
            <button type="button" className="btn-secondary" onClick={() => savePaid.mutate()} disabled={savePaid.isPending || paidOn === (c.paid_on || '')} data-testid="cw-paid-save">
              {savePaid.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : null} Save</button>
          </div>
          {errors.paid_on && <p id="cw-paid-on-error" className="field-error" role="alert">{errors.paid_on}</p>}
        </div>
        <div className="space-y-1">
          <label className="label label-req" htmlFor="cw-proof-kind">Proof</label>
          <div className="flex flex-wrap gap-2">
            <select id="cw-proof-kind" className="input w-auto" value={kind} onChange={(e) => setKind(e.target.value)} data-testid="cw-proof-kind">
              {PROOF.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
            <button type="button" className="btn-secondary" onClick={() => proofRef.current?.click()} disabled={proof.isPending} data-testid="cw-proof-upload">
              {proof.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} {c.proof ? 'Replace' : 'Upload'}</button>
            <input ref={proofRef} type="file" accept=".pdf,.jpg,.jpeg,.png,.xlsx,.csv,.txt" className="hidden" tabIndex={-1} aria-hidden="true" data-testid="cw-proof-file"
              onChange={(e) => { const x = e.target.files?.[0]; e.target.value = ''; if (x) proof.mutate({ file: x, kind }) }} />
          </div>
          {c.proof ? (
            <button type="button" className="text-xs text-brand-700 underline break-all text-start" data-testid="cw-proof-name"
              onClick={() => saveFile(`/api/contract-labour/wages/${c.id}/proof`, c.proof.file_name).catch((e) => toast.error(errorText(e, 'Could not open the file')))}>
              {c.proof.label}: {c.proof.file_name}</button>
          ) : <p className="text-xs text-slate-500">The bank file (XLSX, CSV or TXT), or the signed wage register (PDF, JPG or PNG).</p>}
        </div>
      </div>
      <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" noValidate onSubmit={submit} aria-labelledby="cw-cert-title" data-testid="cw-certify-form">
        <p id="cw-cert-title" className="text-sm font-medium text-slate-900 flex items-center gap-1.5"><PenLine size={15} aria-hidden="true" /> Certify Wages Paid</p>
        {!ready && <p className="text-xs text-slate-600" data-testid="cw-cert-needs">First save the day wages were paid and upload the proof.</p>}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div><label className="label label-req" htmlFor="cw-cert-name">Representative's Name</label>
            <input id="cw-cert-name" className="input" maxLength={120} value={f.name} disabled={!ready} onChange={(e) => { setF({ ...f, name: e.target.value }); setErrors({ ...errors, name: undefined }) }}
              {...invalidProps('cw-cert-name', errors.name)} data-testid="cw-cert-name" />
            {errors.name && <p id="cw-cert-name-error" className="field-error" role="alert">{errors.name}</p>}</div>
          <div><label className="label" htmlFor="cw-cert-role">Designation</label>
            <input id="cw-cert-role" className="input" maxLength={120} value={f.designation} disabled={!ready} onChange={(e) => { setF({ ...f, designation: e.target.value }); setErrors({ ...errors, designation: undefined }) }}
              {...invalidProps('cw-cert-role', errors.designation)} />
            {errors.designation && <p id="cw-cert-role-error" className="field-error" role="alert">{errors.designation}</p>}</div>
        </div>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={f.confirm} disabled={!ready} onChange={(e) => { setF({ ...f, confirm: e.target.checked }); setErrors({ ...errors, confirm: undefined }) }}
            {...invalidProps('cw-cert-confirm', errors.confirm)} data-testid="cw-cert-confirm" />
          <span>As the principal employer's representative, I certify that the contractor paid these wages to the workers on {dateText(c.paid_on)}.</span>
        </label>
        {errors.confirm && <p id="cw-cert-confirm-error" className="field-error" role="alert">{errors.confirm}</p>}
        <div>
          <SignaturePad id="cw-cert-signature" label="Your Signature" error={errors.drawing} disabled={!ready || certify.isPending}
            describedBy={errors.drawing ? 'cw-cert-signature-error' : undefined} testid="cw-cert-signature"
            onChange={(v) => { setF((x) => ({ ...x, drawing: v })); if (errors.drawing) setErrors((x) => ({ ...x, drawing: undefined })) }} />
          {errors.drawing && <p id="cw-cert-signature-error" className="field-error" role="alert">{errors.drawing}</p>}
        </div>
        <FormError text={formError} testid="cw-cert-error" />
        <button type="submit" className="btn-primary" disabled={!ready || certify.isPending} data-testid="cw-certify">
          {certify.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileCheck2 size={15} aria-hidden="true" />} Certify</button>
      </form>
    </div>
  )
}
