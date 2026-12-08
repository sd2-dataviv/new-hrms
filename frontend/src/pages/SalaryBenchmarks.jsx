import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BarChart3, Download, Loader2, Upload, Save, Trash2, Eye, EyeOff, Table2, Info, AlertTriangle, Search, ChevronDown, ChevronUp, X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError } from '../services/validate'
import { FieldError, errProps, fmtDay, todayIso } from '../components/journeyCommon'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import { fmtCompa } from '../components/jobCommon'
import { Modal } from '../components/salaryCommon'
import { PositionBadge, basisText, fmtMoney } from '../components/benchmarkCommon'

// Roadmap 28 Q: our pay against the company's own survey files (pay HR)

const TABS = [['roles', 'By Role'], ['market', 'Market Data'], ['equity', 'Pay Equity'], ['attrition', 'Attrition'], ['settings', 'Settings']]
const BM = ['benchmarks']
const MAX_FILE = 5 * 1024 * 1024
const get = (url, params) => api.get(url, { params }).then((r) => r.data)
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`
const roleMany = (d) => (/s$/i.test(d) ? d : `${d}s`)

function useLookups() {
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => get('/api/org/entities'), staleTime: 300_000, retry: false })
  const locations = useQuery({ queryKey: ['locations'], queryFn: () => get('/api/locations'), staleTime: 300_000 })
  const grades = useQuery({ queryKey: ['pay-grades', false], queryFn: () => get('/api/pay-grades', { include_inactive: false }), staleTime: 60_000 })
  return { entities, locations, grades }
}

// One currency for our pay: the chosen company's, or the only one there is
function currencyOf(entities, entityId) {
  const list = entities || []
  if (entityId) return list.find((e) => String(e.id) === String(entityId))?.currency || null
  const all = [...new Set(list.map((e) => e.currency).filter(Boolean))]
  return all.length === 1 ? all[0] : null
}

function Segmented({ label, value, options, onChange, testid }) {
  return (
    <div className="inline-flex rounded-lg border border-slate-200 bg-white overflow-hidden" role="radiogroup" aria-label={label} data-testid={testid}>
      {options.map(([k, l]) => (
        <button key={k} type="button" role="radio" aria-checked={value === k} onClick={() => onChange(k)}
          className={`px-3 min-h-11 sm:min-h-8 text-sm ${value === k ? 'bg-brand-50 text-brand-700 font-medium' : 'text-slate-600 hover:bg-slate-50'}`}
          data-testid={testid ? `${testid}-${k}` : undefined}>{l}</button>
      ))}
    </div>
  )
}

const th = 'text-start font-medium px-3 py-2 whitespace-nowrap'
const td = 'px-3 py-2 align-top'

/* ─────────────────────────────────────────────────────────────── by role */

function vsTone(v) {
  if (v == null) return 'text-slate-500'
  if (v < 90) return 'text-red-700'
  if (v > 110) return 'text-sky-700'
  return 'text-emerald-700'
}

function RolePanel({ row, by, cur, onClose }) {
  const params = {
    designation: row.designation,
    location_id: by === 'site' && row.location_id ? row.location_id : undefined,
    grade_id: by === 'grade' && row.grade_id ? row.grade_id : undefined,
  }
  const people = useQuery({ queryKey: [...BM, 'people', params], queryFn: () => get('/api/benchmarks/people', params) })
  const sites = useQuery({ queryKey: [...BM, 'sites', row.designation], queryFn: () => get('/api/benchmarks/sites', { designation: row.designation }) })
  const place = by === 'site' ? row.site : row.grade || 'No grade'
  return (
    <Modal title={`${row.designation} · ${place}`} titleId="bm-panel-title" onClose={onClose} wide testid="bm-panel">
      <div className="space-y-5">
        <section aria-labelledby="bm-people-title" className="space-y-2">
          <h3 id="bm-people-title" className="text-sm font-semibold text-slate-900">People</h3>
          {people.isLoading ? <LoadingSpinner /> : people.isError ? (
            <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the people" testId="bm-people-error" />
          ) : !people.data.length ? <EmptyState compact icon={BarChart3} title="No One in This Group" text="No one in this group now." /> : (
            <div className="overflow-x-auto border border-slate-200 rounded-lg">
              <table className="w-full min-w-full text-sm sm:min-w-[44rem]" data-testid="bm-people">
                <thead className="bg-slate-50 text-xs text-slate-500">
                  <tr>{['Person', 'Site', 'Grade', 'Pay', 'Compa', 'Against the market', 'Years here', 'Last rise'].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}</tr>
                </thead>
                <tbody>
                  {people.data.map((p) => (
                    <tr key={p.employee_id} className="border-t border-slate-100" data-testid={`bm-person-${p.employee_id}`}>
                      <td className={td}>
                        <p className="font-medium text-slate-900 truncate max-w-[14rem]" title={p.name}>{p.name}</p>
                        {p.code && <p className="text-xs text-slate-500" dir="ltr">#{p.code}</p>}
                      </td>
                      <td className={td}>{p.site || '—'}</td>
                      <td className={td}>{p.grade || '—'}</td>
                      <td className={`${td} whitespace-nowrap`}>
                        <span dir="ltr">{fmtMoney(p.pay, cur)}</span>
                        <span className="block text-xs text-slate-500">{basisText(p.basis)}</span>
                      </td>
                      <td className={td}>{fmtCompa(p.compa_ratio)}</td>
                      <td className={td}><PositionBadge position={p.position} text={p.position_text} testid={`bm-person-pos-${p.employee_id}`} /></td>
                      <td className={td}>{p.years ?? '—'}</td>
                      <td className={`${td} whitespace-nowrap`}>{p.last_rise ? fmtDay(p.last_rise) : 'None on record'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <section aria-labelledby="bm-sites-title" className="space-y-2">
          <h3 id="bm-sites-title" className="text-sm font-semibold text-slate-900">Sites Side by Side</h3>
          {sites.isLoading ? <LoadingSpinner /> : sites.isError ? (
            <LoadError compact error={sites.error} onRetry={sites.refetch} retrying={sites.isFetching} fallback="Could not load the sites" testId="bm-sites-error" />
          ) : (
            <div className="overflow-x-auto border border-slate-200 rounded-lg">
              <table className="w-full min-w-full text-sm sm:min-w-[32rem]" data-testid="bm-sites">
                <thead className="bg-slate-50 text-xs text-slate-500">
                  <tr>{['Site', 'People', 'Our median', 'Market P50', 'Ours vs market'].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}</tr>
                </thead>
                <tbody>
                  {sites.data.map((s) => {
                    const here = by === 'site' && s.location_id === row.location_id
                    return (
                      <tr key={`${s.location_id}-${s.site}`} className={`border-t border-slate-100 ${here ? 'bg-brand-50/50' : ''}`} aria-current={here || undefined}>
                        <td className={td}>{s.site}{here && <span className="ms-1 text-xs text-slate-500">(this one)</span>}</td>
                        <td className={td}>{s.people}</td>
                        <td className={td} dir="ltr">{fmtMoney(s.median, cur)}</td>
                        <td className={td} dir="ltr">{s.market_p50 == null ? 'No market data' : fmtMoney(s.market_p50, row.market?.currency || cur)}</td>
                        <td className={`${td} ${vsTone(s.vs_market_pct)}`}>{s.vs_market_pct == null ? '—' : `${s.vs_market_pct} % of P50`}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </Modal>
  )
}

function ByRole({ goMarket }) {
  const { entities } = useLookups()
  const [by, setBy] = useState('site')
  const [entityId, setEntityId] = useState('')
  const [open, setOpen] = useState(null)
  const [exporting, setExporting] = useState(false)
  const params = { by, entity_id: entityId || undefined }
  const q = useQuery({ queryKey: [...BM, 'roles', by, entityId], queryFn: () => get('/api/benchmarks/roles', params) })
  const cur = currencyOf(entities.data, entityId)
  const download = async () => {
    setExporting(true)
    try {
      const { data } = await api.get('/api/benchmarks/export', { params, responseType: 'blob' })
      const url = URL.createObjectURL(data)
      const a = document.createElement('a')
      a.href = url
      a.download = `salary_benchmarks_by_${by}.xlsx`
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 30_000)
    } catch (e) {
      toast.error(await blobError(e, 'Could not download the Excel'))
    } finally {
      setExporting(false)
    }
  }
  const ents = entities.data || []
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <Segmented label="Group by" value={by} onChange={setBy} options={[['site', 'By Site'], ['grade', 'By Grade']]} testid="bm-by" />
        {ents.length > 1 && (
          <div>
            <label htmlFor="bm-entity" className="sr-only">Company</label>
            <select id="bm-entity" className="input min-h-11 sm:min-h-8 max-w-full" value={entityId} onChange={(e) => setEntityId(e.target.value)}>
              <option value="">Every company</option>
              {ents.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.currency})</option>)}
            </select>
          </div>
        )}
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 ms-auto" onClick={download} disabled={exporting} data-testid="bm-export">
          {exporting ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Excel
        </button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the roles" testId="bm-roles-error" />
      ) : !q.data.length ? (
        <div className="card"><EmptyState icon={BarChart3} testid="bm-roles-empty" title="No Roles to Compare Yet" text="No one with a designation on the payroll yet. Give people a designation and they show here." /></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full text-sm lg:min-w-[72rem]" data-testid="bm-roles">
            <caption className="sr-only">Our pay against the market, by role and {by}. Choose a role to see its people.</caption>
            <thead className="bg-slate-50 text-xs text-slate-500">
              <tr>
                {['Role', by === 'site' ? 'Site' : 'Grade', 'People', 'Our P25 · median · P75', 'Band min · mid · max', 'Compa (median)',
                  'Market P25 · P50 · P75', 'Ours vs market', 'Below market P25', 'Legal minimum'].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {q.data.map((r, i) => {
                const place = by === 'site' ? r.site || '—' : r.grade || 'No grade'
                const mk = r.market
                return (
                  <tr key={`${r.designation}-${r.location_id}-${r.grade_id}-${i}`} className="border-t border-slate-100 hover:bg-slate-50 cursor-pointer"
                    onClick={() => setOpen(r)} data-testid={`bm-row-${i}`}>
                    <td className={td}>
                      <button type="button" className="font-medium text-brand-700 hover:underline text-start min-h-11 sm:min-h-0"
                        onClick={(e) => { e.stopPropagation(); setOpen(r) }} aria-label={`${r.designation} at ${place}: see the people`} data-testid={`bm-open-${i}`}>
                        {r.designation}
                      </button>
                    </td>
                    <td className={td}>{place}</td>
                    <td className={td}>{r.people}</td>
                    <td className={`${td} whitespace-nowrap`}>
                      <span dir="ltr">{fmtMoney(r.p25, cur)} · <b>{fmtMoney(r.median, cur)}</b> · {fmtMoney(r.p75, cur)}</span>
                      <span className="block text-xs text-slate-500">{basisText(r.basis)}</span>
                    </td>
                    <td className={`${td} whitespace-nowrap`}>
                      {r.band ? (
                        <>
                          <span dir="ltr">{fmtMoney(r.band.min, cur)} · {fmtMoney(r.band.mid, cur)} · {fmtMoney(r.band.max, cur)}</span>
                          <span className="block text-xs text-slate-500">a month</span>
                        </>
                      ) : <span className="text-slate-400">No pay grade</span>}
                    </td>
                    <td className={td}>{fmtCompa(r.compa_median)}</td>
                    {mk ? (
                      <>
                        <td className={`${td} whitespace-nowrap`} data-testid={`bm-market-${i}`}>
                          <span dir="ltr">{fmtMoney(mk.p25, mk.currency)} · <b>{fmtMoney(mk.p50, mk.currency)}</b> · {fmtMoney(mk.p75, mk.currency)}</span>
                          <span className="block text-xs text-slate-500">{basisText(mk.basis)}{mk.aged_pct ? ` · aged by ${mk.aged_pct} %` : ''}</span>
                          <span className="block text-xs text-slate-500 whitespace-normal max-w-[16rem]">
                            {mk.source}, {fmtDay(mk.as_of)}{mk.job ? ` · ${mk.job}` : ''}{mk.level ? ` · ${mk.level}` : ''}{mk.region ? ` · ${mk.region}` : ''}
                          </span>
                        </td>
                        <td className={`${td} whitespace-nowrap font-medium ${vsTone(r.vs_market_pct)}`} data-testid={`bm-vs-${i}`}>
                          {r.vs_market_pct == null ? '—' : <>{r.vs_market_pct} %<span className="block text-xs font-normal text-slate-500">of the market P50</span></>}
                        </td>
                        <td className={`${td} whitespace-nowrap`}>
                          <span className={r.below_p25 ? 'font-semibold text-red-700' : ''}>{r.below_p25}</span>
                          <span className="text-xs text-slate-500"> of {r.people}</span>
                        </td>
                      </>
                    ) : (
                      <td colSpan={3} className={td}>
                        <button type="button" className="text-sm text-slate-500 hover:text-brand-700 underline decoration-dotted text-start min-h-11 sm:min-h-0"
                          onClick={(e) => { e.stopPropagation(); goMarket() }} data-testid={`bm-nomarket-${i}`}>
                          No Market Data — Map a Survey Job
                        </button>
                      </td>
                    )}
                    <td className={`${td} whitespace-nowrap`}>
                      {r.legal_minimum == null ? '—' : (
                        <>
                          <span dir="ltr">{fmtMoney(r.legal_minimum, cur)}</span> <span className="text-xs text-slate-500">a month</span>
                          {r.min_headroom != null && (r.min_headroom < 0 ? (
                            <span className="flex items-center gap-1 text-xs font-semibold text-red-700"><AlertTriangle size={12} aria-hidden="true" /> Someone is below it by {fmtMoney(-r.min_headroom, cur)}</span>
                          ) : <span className="block text-xs text-slate-500">Lowest headroom {fmtMoney(r.min_headroom, cur)}</span>)}
                        </>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {open && <RolePanel row={open} by={by} cur={cur} onClose={() => setOpen(null)} />}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── market data */

const uid = (f) => `bm-up-${f}`

function UploadForm({ onDone }) {
  const [v, setV] = useState({ name: '', as_of: todayIso(), currency: 'INR', basis: 'monthly', ageing_pct: '' })
  const [file, setFile] = useState(null)
  const [fileKey, setFileKey] = useState(0)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (f) => (e) => { setV((x) => ({ ...x, [f]: e.target.value })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }
  const save = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('name', v.name.trim())
      fd.append('as_of', v.as_of)
      fd.append('currency', v.currency.trim().toUpperCase() || 'INR')
      fd.append('basis', v.basis)
      if (v.ageing_pct !== '') fd.append('ageing_pct', String(Number(v.ageing_pct)))
      return api.post('/api/benchmarks/sources', fd).then((r) => r.data)
    },
    onSuccess: (r) => {
      toast.success(`${plural(r.rows, 'row', 'rows')} read`)
      setV((x) => ({ ...x, name: '', ageing_pct: '' }))
      setFile(null)
      setFileKey((k) => k + 1)
      onDone(r)
    },
    onError: (e) => {
      const x = splitErrors(e, ['file', 'name', 'as_of', 'currency', 'basis', 'ageing_pct'], 'Could not read the file')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, {
      name: { required: true, requiredText: 'The source, e.g. "Aon 2026, manufacturing, West India"', min: 3, max: 150 },
      as_of: { required: true, requiredText: 'The date the survey figures are for', maxDate: todayIso(), maxDateText: 'Not a future date' },
      ageing_pct: { number: true, minNum: 0, maxNum: 50 },
    })
    if (local.ageing_pct) local.ageing_pct = '0 to 50 % a year'
    if (!file) local.file = 'Choose the survey file (.xlsx or .csv)'
    else if (!/\.(xlsx|csv)$/i.test(file.name || '')) local.file = 'An .xlsx or .csv file, please'
    else if (file.size > MAX_FILE) local.file = 'The file is over 5 MB'
    if (!/^[A-Za-z]{3}$/.test(v.currency.trim())) local.currency = 'Three letters, e.g. INR or AED'
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  const field = (f, label, input, hint, req = false) => (
    <div>
      <label htmlFor={uid(f)} className={`label${req ? ' label-req' : ''}`}>{label}</label>
      {input}
      {hint && <p id={`${uid(f)}-hint`} className="text-xs text-slate-400 mt-1">{hint}</p>}
      <FieldError id={`${uid(f)}-error`} text={errs[f]} />
    </div>
  )
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" aria-labelledby="bm-up-title" data-testid="bm-upload">
      <h2 id="bm-up-title" className="font-semibold text-slate-900 flex items-center gap-2"><Upload size={16} className="text-brand-600" aria-hidden="true" /> Upload a Survey File</h2>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {field('file', 'File (.xlsx or .csv, up to 5 MB)',
          <input key={fileKey} id={uid('file')} type="file" accept=".xlsx,.csv" className="input min-h-11 sm:min-h-0" disabled={busy}
            onChange={(e) => { setFile(e.target.files?.[0] || null); setErrs((x) => ({ ...x, file: '' })); setFormErr('') }}
            aria-describedby={errs.file ? `${uid('file')}-error ${uid('file')}-hint` : `${uid('file')}-hint`} aria-invalid={errs.file ? true : undefined} data-testid="bm-up-file" />,
          'A header row with the job title or code and the median (P50). P10, P25, P75, P90, level and region are optional.', true)}
        <div className="sm:col-span-1 lg:col-span-2">
          {field('name', 'Name of the source',
            <input id={uid('name')} className="input min-h-11 sm:min-h-0" maxLength={150} value={v.name} onChange={set('name')} disabled={busy}
              placeholder="e.g. Aon 2026, manufacturing, West India" data-testid="bm-up-name" {...errProps(uid('name'), errs.name)} />, null, true)}
        </div>
        {field('as_of', 'Figures as of',
          <input id={uid('as_of')} type="date" max={todayIso()} className="input min-h-11 sm:min-h-0" value={v.as_of} onChange={set('as_of')} disabled={busy}
            data-testid="bm-up-as_of" {...errProps(uid('as_of'), errs.as_of)} />, null, true)}
        {field('currency', 'Currency',
          <input id={uid('currency')} className="input min-h-11 sm:min-h-0 uppercase" dir="ltr" maxLength={3} value={v.currency} onChange={set('currency')} disabled={busy}
            data-testid="bm-up-currency" {...errProps(uid('currency'), errs.currency)} />, null, true)}
        {field('basis', 'The figures are',
          <select id={uid('basis')} className="input min-h-11 sm:min-h-0" value={v.basis} onChange={set('basis')} disabled={busy} data-testid="bm-up-basis" {...errProps(uid('basis'), errs.basis)}>
            <option value="monthly">Monthly fixed pay</option>
            <option value="ctc_year">CTC a year</option>
          </select>)}
        {field('ageing_pct', <>Ageing % a year <span className="font-normal text-slate-400">(optional)</span></>,
          <input id={uid('ageing_pct')} type="number" min={0} max={50} step="0.5" inputMode="decimal" dir="ltr" className="input min-h-11 sm:min-h-0" value={v.ageing_pct}
            onChange={set('ageing_pct')} disabled={busy} data-testid="bm-up-ageing" {...errProps(uid('ageing_pct'), errs.ageing_pct)} />,
          'Blank: the company setting.')}
      </div>
      <FormError text={formErr} testid="bm-up-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="bm-up-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} {busy ? 'Uploading…' : 'Upload'}
        </button>
      </div>
    </form>
  )
}

function UploadResult({ r }) {
  const matched = (r.suggested || []).filter((s) => s.designation).length
  const open = (r.suggested || []).length - matched
  return (
    <div className="card p-4 space-y-1 border-emerald-200 bg-emerald-50/50 text-sm" role="status" data-testid="bm-upload-result">
      <p className="font-medium text-slate-900">{plural(r.rows, 'row', 'rows')} read from the file.</p>
      {r.skipped_rows?.length ? (
        <p className="text-amber-800" data-testid="bm-upload-skipped">
          Skipped {r.skipped_rows.length === 1 ? 'row' : 'rows'} {r.skipped_rows.join(', ')}: no median, or the percentiles not in order (P10 ≤ P25 ≤ P50 ≤ P75 ≤ P90).
        </p>
      ) : <p className="text-slate-600">No rows skipped.</p>}
      {matched > 0 && <p className="text-slate-700">{plural(matched, 'survey job has', 'survey jobs have')} the same title as one of our designations: filled in below. Check them and save the maps.</p>}
      {open > 0 && <p className="text-slate-600">{plural(open, 'new survey job is', 'new survey jobs are')} not mapped yet.</p>}
    </div>
  )
}

function Rates({ id, currency }) {
  const q = useQuery({ queryKey: [...BM, 'rates', id], queryFn: () => get(`/api/benchmarks/sources/${id}/rates`) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the rates" />
  return (
    <div className="overflow-x-auto border border-slate-200 rounded-lg max-h-96">
      <table className="w-full min-w-full text-sm sm:min-w-[40rem]" data-testid={`bm-rates-${id}`}>
        <thead className="bg-slate-50 text-xs text-slate-500 sticky top-0">
          <tr>{['Survey job', 'Code', 'Level', 'Region', 'P10', 'P25', 'P50', 'P75', 'P90'].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {q.data.map((r, i) => (
            <tr key={`${r.job_key}-${r.level}-${r.region}-${i}`} className="border-t border-slate-100">
              <td className={td}>{r.job_title || '—'}</td>
              <td className={td} dir="ltr">{r.job_code || '—'}</td>
              <td className={td}>{r.level || '—'}</td>
              <td className={td}>{r.region || 'Any'}</td>
              {['p10', 'p25', 'p50', 'p75', 'p90'].map((k) => <td key={k} className={`${td} whitespace-nowrap`} dir="ltr">{fmtMoney(r[k], currency)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function SourceItem({ s, ageing }) {
  const qc = useQueryClient()
  const [rates, setRates] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: BM })
  const toggle = useMutation({
    mutationFn: () => api.patch(`/api/benchmarks/sources/${s.id}`, { is_active: !s.is_active }).then((r) => r.data),
    onSuccess: () => { toast.success(s.is_active ? `${s.name} is not used now` : `${s.name} is used again`); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not change it')),
  })
  const del = useMutation({
    mutationFn: () => api.delete(`/api/benchmarks/sources/${s.id}`).then((r) => r.data),
    onSuccess: () => { toast.success(`${s.name} deleted`); setConfirming(false); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not delete it')),
  })
  const busy = toggle.isPending || del.isPending
  return (
    <li className={`card p-4 space-y-2 ${s.is_active ? '' : 'opacity-80'}`} data-testid={`bm-source-${s.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 [overflow-wrap:anywhere] flex flex-wrap items-center gap-2">
            {s.name}
            <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${s.is_active ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}>{s.is_active ? 'In use' : 'Not used'}</span>
          </p>
          <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
            As of {fmtDay(s.as_of)} · {s.currency} · {s.basis === 'ctc_year' ? 'CTC a year' : 'monthly fixed pay'} · ageing {s.ageing_pct != null ? `${s.ageing_pct} %` : `${ageing ?? '—'} % (the company setting)`} a year
            · {plural(s.rows, 'row', 'rows')}{s.file_name ? ` · ${s.file_name}` : ''}{s.uploaded_at ? ` · uploaded ${fmtDay(s.uploaded_at)}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setRates(!rates)} aria-expanded={rates} data-testid={`bm-source-rates-${s.id}`}>
            <Table2 size={14} aria-hidden="true" /> Rates {rates ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
          </button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => toggle.mutate()} disabled={busy} aria-pressed={s.is_active}
            aria-label={s.is_active ? `Stop using ${s.name}` : `Use ${s.name} again`} data-testid={`bm-source-toggle-${s.id}`}>
            {s.is_active ? <EyeOff size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />} {s.is_active ? 'Stop Using' : 'Use Again'}
          </button>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" onClick={() => setConfirming(true)} disabled={busy}
            aria-label={`Delete ${s.name}`} data-testid={`bm-source-delete-${s.id}`}>
            <Trash2 size={14} aria-hidden="true" /> Delete
          </button>
        </div>
      </div>
      {confirming && (
        <div className="rounded-lg border border-red-200 bg-red-50/60 p-3 space-y-2" role="alertdialog" aria-labelledby={`bm-del-${s.id}-title`} data-testid={`bm-source-confirm-${s.id}`}>
          <p id={`bm-del-${s.id}-title`} className="text-sm font-semibold text-slate-900">Delete {s.name} and its {plural(s.rows, 'rate', 'rates')}?</p>
          <p className="text-xs text-slate-600">The job maps stay, for the next survey with the same jobs.</p>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setConfirming(false)} disabled={del.isPending} autoFocus>Back</button>
            <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0" onClick={() => del.mutate()} disabled={del.isPending} data-testid={`bm-source-delete-yes-${s.id}`}>
              {del.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Trash2 size={15} aria-hidden="true" />} Delete
            </button>
          </div>
        </div>
      )}
      {rates && <Rates id={s.id} currency={s.currency} />}
    </li>
  )
}

function useMaps() {
  return useQuery({ queryKey: [...BM, 'maps'], queryFn: () => get('/api/benchmarks/maps') })
}

function MapEditor({ suggested }) {
  const qc = useQueryClient()
  const maps = useMaps()
  const { grades } = useLookups()
  const [draft, setDraft] = useState({})
  const [find, setFind] = useState('')
  const [onlyOpen, setOnlyOpen] = useState(false)
  const jobs = useMemo(() => maps.data?.jobs || [], [maps.data])
  // New jobs join the draft; edits stay
  useEffect(() => {
    setDraft((d) => {
      const n = { ...d }
      for (const j of jobs) if (!(j.job_key in n)) n[j.job_key] = { designation: j.designation || '', grade_id: j.grade_id ? String(j.grade_id) : '' }
      return n
    })
  }, [jobs])
  useEffect(() => {
    if (!suggested?.length) return
    setDraft((d) => {
      const n = { ...d }
      for (const s of suggested) if (s.designation && !n[s.job_key]?.designations?.length) n[s.job_key] = { designations: [s.designation], grade_id: n[s.job_key]?.grade_id || '' }
      return n
    })
  }, [suggested])
  // a survey job maps to one or more of our designations (e.g. the A, B and C shift supervisors)
  const saved = useMemo(() => Object.fromEntries(jobs.map((j) => [j.job_key, {
    designations: j.designations?.length ? j.designations : j.designation ? [j.designation] : [], grade_id: j.grade_id ? String(j.grade_id) : '',
  }])), [jobs])
  const names = (d) => (d?.designations || []).filter(Boolean)
  const changed = jobs.filter((j) => draft[j.job_key] && (names(draft[j.job_key]).join('|') !== names(saved[j.job_key]).join('|') || draft[j.job_key].grade_id !== saved[j.job_key].grade_id))
  const save = useMutation({
    mutationFn: () => api.put('/api/benchmarks/maps', changed.map((j) => ({
      job_key: j.job_key, designations: names(draft[j.job_key]),
      grade_id: names(draft[j.job_key]).length && draft[j.job_key].grade_id ? Number(draft[j.job_key].grade_id) : null,
    }))).then((r) => r.data),
    onSuccess: (r) => { toast.success(`Maps saved (${plural(r.saved, 'job', 'jobs')} mapped)`); qc.invalidateQueries({ queryKey: BM }) },
    onError: (e) => toast.error(errorText(e, 'Could not save the maps')),
  })
  const setRow = (key, patch) => setDraft((d) => ({ ...d, [key]: { ...d[key], ...patch, ...(patch.designations && !patch.designations.filter(Boolean).length ? { grade_id: '' } : {}) } }))
  const setName = (key, k, value) => {
    const list = [...(draft[key]?.designations || [''])]
    list[k] = value
    setRow(key, { designations: list })
  }
  const ours = maps.data?.designations || []
  const term = find.trim().toLowerCase()
  const shown = jobs.filter((j) => (!term || `${j.job_title || ''} ${j.job_code || ''}`.toLowerCase().includes(term)) && (!onlyOpen || !names(draft[j.job_key]).length))
  return (
    <section className="card p-4 space-y-3" aria-labelledby="bm-maps-title" data-testid="bm-maps">
      <div>
        <h2 id="bm-maps-title" className="font-semibold text-slate-900">Survey Jobs → Our Designations</h2>
        <p className="text-xs text-slate-500">Each survey job maps to one or more of our designations (from the people on the payroll), and optionally to one pay grade. Blank: not mapped.</p>
      </div>
      {maps.isLoading ? <LoadingSpinner /> : maps.isError ? (
        <LoadError compact error={maps.error} onRetry={maps.refetch} retrying={maps.isFetching} fallback="Could not load the maps" testId="bm-maps-error" />
      ) : !jobs.length ? <EmptyState compact icon={Table2} testid="bm-maps-empty" title="No Survey Jobs Yet" text="Upload a survey file first: its jobs are listed here." /> : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative w-full sm:w-auto">
              <label htmlFor="bm-map-find" className="sr-only">Find a survey job</label>
              <Search size={14} className="absolute start-2.5 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
              <input id="bm-map-find" type="search" className="input ps-8 min-h-11 sm:min-h-0 w-full sm:w-64" placeholder="Find a survey job" value={find} onChange={(e) => setFind(e.target.value)} />
            </div>
            <label className="inline-flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
              <input type="checkbox" checked={onlyOpen} onChange={(e) => setOnlyOpen(e.target.checked)} /> Only the ones not mapped
            </label>
          </div>
          <div className="overflow-x-auto border border-slate-200 rounded-lg max-h-[32rem]">
            <table className="w-full min-w-full text-sm sm:min-w-[40rem]" data-testid="bm-map-table">
              <thead className="bg-slate-50 text-xs text-slate-500 sticky top-0">
                <tr>{['Survey job', 'Our designation', 'Pay grade'].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}</tr>
              </thead>
              <tbody>
                {shown.map((j, i) => {
                  const d = draft[j.job_key] || { designations: [], grade_id: '' }
                  const list = d.designations?.length ? d.designations : ['']
                  const name = j.job_title || j.job_code || j.job_key
                  const optsFor = (v) => (v && !ours.includes(v) ? [v, ...ours] : ours)
                  return (
                    <tr key={j.job_key} className="border-t border-slate-100" data-testid={`bm-map-row-${i}`}>
                      <td className={td}>
                        <p className="font-medium text-slate-900 break-words">{j.job_title || '—'}</p>
                        {j.job_code && <p className="text-xs text-slate-500" dir="ltr">{j.job_code}</p>}
                      </td>
                      <td className={td}>
                        <div className="space-y-1.5">
                          {list.map((v, k) => (
                            <div key={k} className="flex items-center gap-1.5">
                              <label htmlFor={`bm-map-${i}-designation${k ? `-${k}` : ''}`} className="sr-only">Our designation {k + 1} for {name}</label>
                              <select id={`bm-map-${i}-designation${k ? `-${k}` : ''}`} className="input min-h-11 sm:min-h-0 min-w-[12rem]" value={v}
                                onChange={(e) => setName(j.job_key, k, e.target.value)} disabled={save.isPending}>
                                <option value="">{k ? 'Choose' : 'Not mapped'}</option>
                                {optsFor(v).map((o) => <option key={o} value={o}>{o}</option>)}
                              </select>
                              {list.length > 1 && (
                                <button type="button" className="btn-secondary px-2 min-h-11 sm:min-h-0" disabled={save.isPending}
                                  aria-label={`Remove ${v || 'this designation'} from ${name}`}
                                  onClick={() => setRow(j.job_key, { designations: list.filter((_, x) => x !== k) })}>
                                  <X size={14} aria-hidden="true" />
                                </button>
                              )}
                            </div>
                          ))}
                          {list[0] && (
                            <button type="button" className="text-xs font-medium text-brand-700 hover:underline" disabled={save.isPending}
                              onClick={() => setRow(j.job_key, { designations: [...list, ''] })} data-testid={`bm-map-${i}-add`}>
                              + Add a Designation
                            </button>
                          )}
                        </div>
                      </td>
                      <td className={td}>
                        <label htmlFor={`bm-map-${i}-grade`} className="sr-only">Pay grade for {name}</label>
                        <select id={`bm-map-${i}-grade`} className="input min-h-11 sm:min-h-0 min-w-[9rem]" value={d.grade_id}
                          onChange={(e) => setRow(j.job_key, { grade_id: e.target.value })} disabled={save.isPending || !names(d).length}>
                          <option value="">Any grade</option>
                          {(grades.data || []).map((g) => <option key={g.id} value={String(g.id)}>{g.name}</option>)}
                        </select>
                      </td>
                    </tr>
                  )
                })}
                {!shown.length && <tr><td colSpan={3}><EmptyState compact icon={Search} title="No Survey Job Matches" text="Try another word, or show all the jobs." /></td></tr>}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-3">
            <p className="text-xs text-slate-500" aria-live="polite">{changed.length ? `${plural(changed.length, 'change', 'changes')} not saved` : 'All saved'}</p>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => save.mutate()} disabled={save.isPending || !changed.length} data-testid="bm-maps-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save the Maps'}
            </button>
          </div>
        </>
      )}
    </section>
  )
}

function RegionEditor() {
  const qc = useQueryClient()
  const maps = useMaps()
  const { locations } = useLookups()
  const [draft, setDraft] = useState({})
  const [dirty, setDirty] = useState(false)
  const regions = useMemo(() => {
    const d = maps.data
    if (!d) return []
    return [...new Set([...(d.regions || []), ...(d.region_maps || []).map((r) => r.region)])].sort((a, b) => a.localeCompare(b))
  }, [maps.data])
  useEffect(() => {
    const saved = Object.fromEntries((maps.data?.region_maps || []).map((r) => [r.region, r.location_ids || []]))
    setDraft((d) => {
      const n = { ...d }
      for (const r of regions) if (!(r in n)) n[r] = saved[r] || []
      return n
    })
  }, [regions, maps.data])
  const save = useMutation({
    mutationFn: () => api.put('/api/benchmarks/regions', regions.map((r) => ({ region: r, location_ids: draft[r] || [] })).filter((r) => r.location_ids.length)).then((x) => x.data),
    onSuccess: () => { toast.success('Regions saved'); setDirty(false); qc.invalidateQueries({ queryKey: BM }) },
    onError: (e) => toast.error(errorText(e, 'Could not save the regions')),
  })
  const toggle = (r, id) => {
    setDraft((d) => ({ ...d, [r]: (d[r] || []).includes(id) ? d[r].filter((x) => x !== id) : [...(d[r] || []), id] }))
    setDirty(true)
  }
  const sites = (locations.data || []).filter((l) => l.is_active !== false)
  return (
    <section className="card p-4 space-y-3" aria-labelledby="bm-regions-title" data-testid="bm-regions">
      <div>
        <h2 id="bm-regions-title" className="font-semibold text-slate-900">Survey Regions → Our Sites</h2>
        <p className="text-xs text-slate-500">A site uses the rows of its region; a site in no region uses the rows without a region.</p>
      </div>
      {maps.isLoading || locations.isLoading ? <LoadingSpinner /> : maps.isError ? (
        <LoadError compact error={maps.error} onRetry={maps.refetch} retrying={maps.isFetching} fallback="Could not load the regions" />
      ) : !regions.length ? (
        <EmptyState compact icon={Info} testid="bm-regions-empty" title="No Survey Regions" text="No survey file has a region column: every site uses the same rows." />
      ) : (
        <>
          {regions.map((r, i) => (
            <fieldset key={r} data-testid={`bm-region-${i}`}>
              <legend className="label">{r}</legend>
              <div className="flex flex-wrap gap-2">
                {sites.map((l) => {
                  const on = (draft[r] || []).includes(l.id)
                  return (
                    <button key={l.id} type="button" aria-pressed={on} onClick={() => toggle(r, l.id)} disabled={save.isPending}
                      className={`px-3 min-h-11 sm:min-h-8 rounded-full border text-sm ${on ? 'border-brand-600 bg-brand-50 text-brand-700' : 'border-slate-200 text-slate-600'}`}>
                      {l.name}
                    </button>
                  )
                })}
                {!sites.length && <span className="text-xs text-slate-400">No sites set up</span>}
              </div>
            </fieldset>
          ))}
          <div className="flex justify-end">
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => save.mutate()} disabled={save.isPending || !dirty} data-testid="bm-regions-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save the Regions'}
            </button>
          </div>
        </>
      )}
    </section>
  )
}

function MarketData() {
  const qc = useQueryClient()
  const sources = useQuery({ queryKey: [...BM, 'sources'], queryFn: () => get('/api/benchmarks/sources') })
  const settings = useQuery({ queryKey: [...BM, 'settings'], queryFn: () => get('/api/benchmarks/settings') })
  const [result, setResult] = useState(null)
  return (
    <div className="space-y-4">
      <p className="flex items-start gap-2 text-sm text-slate-700 rounded-lg bg-sky-50 border border-sky-100 px-3 py-2" data-testid="bm-market-note">
        <Info size={16} className="mt-0.5 shrink-0 text-sky-700" aria-hidden="true" />
        <span>The figures come from the company's own survey files (Aon, Mercer, a local salary survey) or HR's own sheet. They are never fetched from the web.</span>
      </p>
      <UploadForm onDone={(r) => { setResult(r); qc.invalidateQueries({ queryKey: BM }) }} />
      {result && <UploadResult r={result} />}
      <section className="space-y-2" aria-labelledby="bm-sources-title">
        <h2 id="bm-sources-title" className="font-semibold text-slate-900">Sources</h2>
        <p className="text-xs text-slate-500">For each role, the latest source in use with a mapped job counts.</p>
        {sources.isLoading ? <LoadingSpinner /> : sources.isError ? (
          <LoadError error={sources.error} onRetry={sources.refetch} retrying={sources.isFetching} fallback="Could not load the sources" testId="bm-sources-error" />
        ) : !sources.data.length ? (
          <div className="card"><EmptyState compact icon={Upload} testid="bm-sources-empty" title="No Survey Files Yet" text="Upload a survey file above and it shows here." /></div>
        ) : (
          <ul className="space-y-3" data-testid="bm-sources">
            {sources.data.map((s) => <SourceItem key={s.id} s={s} ageing={settings.data?.ageing_pct} />)}
          </ul>
        )}
      </section>
      <MapEditor suggested={result?.suggested} />
      <RegionEditor />
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── pay equity */

function gapText(g) {
  if (g == null) return '—'
  if (g > 0) return `Women paid ${g} % less`
  if (g < 0) return `Women paid ${-g} % more`
  return 'No gap'
}

function Equity() {
  const { entities } = useLookups()
  const [by, setBy] = useState('role')
  const q = useQuery({ queryKey: [...BM, 'equity', by], queryFn: () => get('/api/benchmarks/equity', { by }) })
  const cur = currencyOf(entities.data, '')
  const d = q.data
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented label="Compare by" value={by} onChange={setBy} options={[['role', 'By Role'], ['site', 'By Site'], ['employment_type', 'By Employment Type']]} testid="bm-eq-by" />
      </div>
      <p className="text-xs text-slate-500">
        The median monthly pay of women and of men. {by === 'role' ? 'Like for like: the same role and pay grade.' : ''} No names: only groups.
      </p>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the pay equity" testId="bm-equity-error" />
      ) : (
        <>
          <div className="card p-4" data-testid="bm-equity-overall">
            <h2 className="text-sm font-semibold text-slate-900">Overall (Raw) Gap</h2>
            {d.overall ? (
              <p className="text-sm text-slate-700 mt-1">
                <b className={d.overall.gap_pct > 0 ? 'text-red-700' : 'text-slate-900'}>{gapText(d.overall.gap_pct)}</b>
                {' '}· women's median <span dir="ltr">{fmtMoney(d.overall.women_median, cur)}</span> ({plural(d.overall.women, 'woman', 'women')})
                {' '}· men's median <span dir="ltr">{fmtMoney(d.overall.men_median, cur)}</span> ({plural(d.overall.men, 'man', 'men')})
              </p>
            ) : <p className="text-sm text-slate-500 mt-1">Fewer than {d.min_group} women or {d.min_group} men with pay: not shown.</p>}
            <p className="text-xs text-slate-500 mt-1">The raw gap mixes roles and grades; the rows below compare like with like.</p>
          </div>
          {d.rows.length ? (
            <div className="card overflow-x-auto">
              <table className="w-full min-w-full text-sm sm:min-w-[40rem]" data-testid="bm-equity">
                <thead className="bg-slate-50 text-xs text-slate-500">
                  <tr>{[by === 'role' ? 'Role · grade' : by === 'site' ? 'Site' : 'Employment type', 'Women', 'Men', "Women's median", "Men's median", 'Gap'].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}</tr>
                </thead>
                <tbody>
                  {d.rows.map((r) => (
                    <tr key={r.group} className="border-t border-slate-100">
                      <td className={td}>{r.group.replace(/_/g, ' ')}</td>
                      <td className={td}>{r.women}</td>
                      <td className={td}>{r.men}</td>
                      <td className={td} dir="ltr">{fmtMoney(r.women_median, cur)}</td>
                      <td className={td} dir="ltr">{fmtMoney(r.men_median, cur)}</td>
                      <td className={`${td} ${r.gap_pct > 0 ? 'text-red-700 font-medium' : ''}`}>{gapText(r.gap_pct)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <div className="card"><EmptyState compact icon={BarChart3} title="No Group Big Enough" text="No group is big enough to show." /></div>}
          {d.hidden_groups > 0 && (
            <p className="text-sm text-slate-600" data-testid="bm-equity-hidden">
              {plural(d.hidden_groups, 'group', 'groups')} smaller than {d.min_group} {d.hidden_groups === 1 ? 'is' : 'are'} hidden so no one's pay can be worked out.
            </p>
          )}
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── attrition */

const POS_COLS = [['below_p25', 'Below P25'], ['p25_p50', 'P25 – median'], ['p50_p75', 'Median – P75'], ['above_p75', 'Above P75'], ['no_market', 'No market data']]

function AttritionTab() {
  const [months, setMonths] = useState('12')
  const q = useQuery({ queryKey: [...BM, 'attrition', months], queryFn: () => get('/api/benchmarks/attrition', { months }) })
  const rows = q.data || []
  const total = rows.reduce((n, r) => n + r.leavers, 0)
  const below = rows.reduce((n, r) => n + r.below_p25, 0)
  const known = rows.reduce((n, r) => n + r.leavers - r.no_market, 0)
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor="bm-att-months" className="text-sm text-slate-700">People who left in the last</label>
        <select id="bm-att-months" className="input w-auto min-h-11 sm:min-h-8" value={months} onChange={(e) => setMonths(e.target.value)}>
          {['6', '12', '24', '36'].map((m) => <option key={m} value={m}>{m} months</option>)}
        </select>
      </div>
      <p className="text-xs text-slate-500">Where their pay stood against the market on their last day.</p>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the attrition" testId="bm-attrition-error" />
      ) : !rows.length ? (
        <div className="card"><EmptyState compact icon={BarChart3} testid="bm-attrition-empty" title="No Leavers" text="No one left in this time. Try a longer time." /></div>
      ) : (
        <>
          {known > 0 && (
            <p className="text-sm text-slate-800" data-testid="bm-attrition-summary">
              {below} of the {plural(known, 'leaver', 'leavers')} with market data {below === 1 ? 'was' : 'were'} paid below the market P25.
            </p>
          )}
          <div className="card overflow-x-auto">
            <table className="w-full min-w-full text-sm sm:min-w-[44rem]" data-testid="bm-attrition">
              <thead className="bg-slate-50 text-xs text-slate-500">
                <tr>{['Role', 'Left', ...POS_COLS.map(([, l]) => l)].map((h) => <th key={h} scope="col" className={th}>{h}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.designation} className="border-t border-slate-100">
                    <td className={td}>
                      <p className="font-medium text-slate-900">{r.designation}</p>
                      {r.leavers - r.no_market > 0 && (
                        <p className="text-xs text-slate-600">
                          {r.below_p25} of {r.leavers - r.no_market} {r.leavers - r.no_market === 1 ? r.designation : roleMany(r.designation)} who left {r.below_p25 === 1 ? 'was' : 'were'} below the market P25
                        </p>
                      )}
                    </td>
                    <td className={`${td} font-medium`}>{r.leavers}</td>
                    {POS_COLS.map(([k]) => <td key={k} className={`${td} ${k === 'below_p25' && r[k] ? 'text-red-700 font-semibold' : ''}`}>{r[k]}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-slate-500">{plural(total, 'person', 'people')} left in all.</p>
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── settings */

const sid = (f) => `bm-set-${f}`

function SettingsForm({ s }) {
  const qc = useQueryClient()
  const [v, setV] = useState({ ageing_pct: String(s.ageing_pct), min_group: String(s.min_group), revision_market_guideline: !!s.revision_market_guideline })
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (f) => (e) => { const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV((x) => ({ ...x, [f]: val })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }
  const save = useMutation({
    mutationFn: () => api.put('/api/benchmarks/settings', {
      ageing_pct: Number(v.ageing_pct), min_group: Number(v.min_group), revision_market_guideline: v.revision_market_guideline,
    }).then((r) => r.data),
    onSuccess: (r) => { toast.success('Settings saved'); qc.setQueryData([...BM, 'settings'], r); qc.invalidateQueries({ queryKey: BM }); qc.invalidateQueries({ queryKey: ['pay-revision'] }) },
    onError: (e) => {
      const x = splitErrors(e, ['ageing_pct', 'min_group', 'revision_market_guideline'], 'Could not save the settings')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, {
      ageing_pct: { required: true, number: true, minNum: 0, maxNum: 50 },
      min_group: { required: true, number: true, integer: true, minNum: 3, maxNum: 50 },
    })
    if (local.ageing_pct) local.ageing_pct = '0 to 50 % a year'
    if (local.min_group) local.min_group = '3 to 50 people'
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4 max-w-2xl" data-testid="bm-settings">
      <div>
        <label htmlFor={sid('ageing_pct')} className="label label-req">Ageing % a year</label>
        <input id={sid('ageing_pct')} type="number" min={0} max={50} step="0.5" inputMode="decimal" dir="ltr" className="input w-32 min-h-11 sm:min-h-0" value={v.ageing_pct}
          onChange={set('ageing_pct')} disabled={busy} aria-describedby={`${sid('ageing_pct')}-hint${errs.ageing_pct ? ` ${sid('ageing_pct')}-error` : ''}`} aria-invalid={errs.ageing_pct ? true : undefined}
          data-testid="bm-set-ageing" />
        <p id={`${sid('ageing_pct')}-hint`} className="text-xs text-slate-500 mt-1">Survey figures are moved forward to today by this much a year, from their date. A source can have its own %.</p>
        <FieldError id={`${sid('ageing_pct')}-error`} text={errs.ageing_pct} />
      </div>
      <div>
        <label htmlFor={sid('min_group')} className="label label-req">Smallest group shown in pay equity</label>
        <input id={sid('min_group')} type="number" min={3} max={50} step="1" inputMode="numeric" dir="ltr" className="input w-32 min-h-11 sm:min-h-0" value={v.min_group}
          onChange={set('min_group')} disabled={busy} aria-describedby={`${sid('min_group')}-hint${errs.min_group ? ` ${sid('min_group')}-error` : ''}`} aria-invalid={errs.min_group ? true : undefined}
          data-testid="bm-set-min" />
        <p id={`${sid('min_group')}-hint`} className="text-xs text-slate-500 mt-1">A group with fewer women or men than this is hidden, so no one's pay can be worked out.</p>
        <FieldError id={`${sid('min_group')}-error`} text={errs.min_group} />
      </div>
      <div>
        <label className="flex items-start gap-2 text-sm text-slate-800 min-h-11 sm:min-h-0">
          <input id={sid('revision_market_guideline')} type="checkbox" className="mt-0.5" checked={v.revision_market_guideline} onChange={set('revision_market_guideline')} disabled={busy}
            aria-describedby={`${sid('revision_market_guideline')}-hint`} data-testid="bm-set-guideline" />
          <span>Pay revisions: use “below market P50” for the guideline</span>
        </label>
        <p id={`${sid('revision_market_guideline')}-hint`} className="text-xs text-slate-500 mt-1 ms-6">
          Off (the default): the merit matrix's “below mid” column is for people below their pay band's mid-point (compa-ratio under 1).
          On: for people paid below the market P50 for their role; anyone without market data still uses the band mid.
        </p>
      </div>
      <FormError text={formErr} testid="bm-set-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="bm-set-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function SettingsTab() {
  const q = useQuery({ queryKey: [...BM, 'settings'], queryFn: () => get('/api/benchmarks/settings') })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the settings" testId="bm-settings-error" />
  return <SettingsForm s={q.data} />
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function SalaryBenchmarks() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'roles'
  const go = (k) => setParams(k === 'roles' ? {} : { tab: k }, { replace: true })
  return (
    <div className="space-y-4 max-w-7xl" data-testid="benchmarks-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><BarChart3 size={20} className="text-brand-600" aria-hidden="true" /> Salary Benchmarks</h1>
        <p className="text-sm text-slate-600">Our pay against the market for each role and site, from the company's own salary surveys.</p>
      </div>
      <div className="flex gap-1 overflow-x-auto whitespace-nowrap -mx-1 px-1" role="tablist" aria-label="Salary benchmarks">
        {TABS.map(([k, label]) => (
          <button key={k} id={`bm-tab-${k}`} type="button" role="tab" aria-selected={tab === k} aria-controls={`bm-panel-${k}`} tabIndex={tab === k ? 0 : -1}
            className={`shrink-0 rounded-full px-3 min-h-11 sm:min-h-0 sm:py-1.5 text-sm font-medium ${tab === k ? 'bg-brand-600 text-white' : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-50'}`}
            onClick={() => go(k)}
            onKeyDown={(e) => {
              const i = TABS.findIndex(([x]) => x === k)
              const n = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : null
              if (n == null) return
              const next = TABS[(n + TABS.length) % TABS.length][0]
              go(next)
              setTimeout(() => document.getElementById(`bm-tab-${next}`)?.focus(), 0)
            }}
            data-testid={`bm-tab-${k}`}>
            {label}
          </button>
        ))}
      </div>
      <div id={`bm-panel-${tab}`} role="tabpanel" aria-labelledby={`bm-tab-${tab}`}>
        {tab === 'roles' ? <ByRole goMarket={() => go('market')} />
          : tab === 'market' ? <MarketData />
            : tab === 'equity' ? <Equity />
              : tab === 'attrition' ? <AttritionTab /> : <SettingsTab />}
      </div>
    </div>
  )
}
