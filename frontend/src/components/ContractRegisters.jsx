import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { BookOpen, FileSpreadsheet, FileText, Loader2, AlertTriangle, ScrollText } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { errorText } from '../services/errors'
import { todayISO } from '../services/validate'
import { blobError } from './expenseCommon'

/* Roadmap 36 D: the registers and returns of a site in its format pack (Excel and PDF), wage slips, and the
   contractor's half-yearly and the principal employer's annual returns, prefilled to file by hand. */

const pill = 'inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium'
const LONG = { timeout: 5 * 60_000 }
const thisMonth = () => todayISO().slice(0, 7)
const monthOk = (v) => /^\d{4}-(0[1-9]|1[0-2])$/.test(v || '') && v >= '2020-01' && v <= thisMonth()
const digits = (v) => (/^\d+$/.test(v || '') ? v : '')
const ifMatch = (version) => (version ? { headers: { 'If-Match': `"${version}"` } } : {})
const LANGS = [['en', 'English'], ['hi', 'हिन्दी (Hindi)']]

async function saveFile(path, fallbackName, params) {
  const r = await api.get(path, { params, responseType: 'blob', ...LONG })
  const href = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = href
  a.download = (r.headers?.['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(href), 30_000)
}

function useRegistersUrl(sites) {
  const [params, setParams] = useSearchParams()
  const raw = params.get('month') || ''
  const site = digits(params.get('site')) || (sites.length === 1 ? String(sites[0].id) : '')
  const set = (changes) => setParams((p) => {
    const n = new URLSearchParams(p)
    for (const [k, v] of Object.entries(changes)) { if (v) n.set(k, String(v)); else n.delete(k) }
    return n
  }, { replace: true })
  return { month: monthOk(raw) ? raw : thisMonth(), site, agency: digits(params.get('agency')), set }
}

function useDownload() {
  const [busy, setBusy] = useState('')
  const run = async (id, path, name, params, what) => {
    setBusy(id)
    try {
      await saveFile(path, name, params)
    } catch (e) {
      toast.error(await blobError(e, `Could not download the ${what}`))
    } finally {
      setBusy('')
    }
  }
  return { busy, run }
}

function FileButtons({ id, busy, onGet, label, disabled = false }) {
  return (
    <div className="flex gap-2">
      {[['xlsx', 'Excel', FileSpreadsheet], ['pdf', 'PDF', FileText]].map(([fmt, text, Icon]) => (
        <button key={fmt} type="button" className="btn-secondary text-xs" disabled={!!busy || disabled} onClick={() => onGet(fmt)}
          aria-label={`Download ${label} as ${text}`} data-testid={`${id}-${fmt}`}>
          {busy === `${id}-${fmt}` ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Icon size={14} aria-hidden="true" />} {text}
        </button>
      ))}
    </div>
  )
}

export default function ContractRegisters({ overview }) {
  const u = useRegistersUrl(overview.sites)
  const [y, m] = u.month.split('-').map(Number)
  const q = useQuery({
    queryKey: ['contract-labour', 'registers', u.site, y, m, u.agency],
    queryFn: () => api.get('/api/contract-labour/registers', { params: { location_id: u.site, year: y, month: m, agency_id: u.agency || undefined } }).then((r) => r.data),
    enabled: !!u.site,
  })
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">Download a site's registers for a month in the format its rules and state need, wage slips for each worker, and the returns prefilled to file by hand on Shram Suvidha. Wages come from the certified wage check when there is one, otherwise from attendance, and each file says which.</p>
      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label className="label" htmlFor="cr-site">Site</label>
          <select id="cr-site" className="input w-full sm:w-auto sm:max-w-[16rem]" value={u.site} onChange={(e) => u.set({ site: e.target.value })} data-testid="cr-site">
            <option value="">Pick…</option>{overview.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        </div>
        <div>
          <label className="label" htmlFor="cr-month">Month</label>
          <input id="cr-month" type="month" className="input w-auto" min="2020-01" max={thisMonth()} value={u.month}
            onChange={(e) => monthOk(e.target.value) && u.set({ month: e.target.value })} data-testid="cr-month" />
        </div>
        <div>
          <label className="label" htmlFor="cr-agency">Contractor</label>
          <select id="cr-agency" className="input w-full sm:w-auto sm:max-w-[16rem]" value={u.agency} onChange={(e) => u.set({ agency: e.target.value })} data-testid="cr-agency">
            <option value="">All Contractors</option>{overview.agencies.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
        </div>
      </div>
      {!u.site ? <EmptyState icon={BookOpen} title="Pick a Site" description="Registers are kept per site: pick one to see its format pack and files." />
        : q.isLoading ? <LoadingSpinner />
          : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the registers" />
            : <Registers d={q.data} u={u} y={y} m={m} overview={overview} />}
    </div>
  )
}

function Registers({ d, u, y, m, overview }) {
  const dl = useDownload()
  const params = { location_id: d.site.id, year: y, month: m, agency_id: u.agency || undefined }
  return (
    <div className="space-y-4">
      <PackCard key={`pack-${d.site.id}`} d={d} />
      <div className="card p-4 space-y-2" data-testid="cr-sources">
        <h3 className="text-sm font-semibold text-slate-900">Wages in {d.label}</h3>
        {d.agencies.length === 0 ? <p className="text-sm text-slate-500" data-testid="cr-no-workers">No contract worker at {d.site.name} in {d.label}. The registers download with a Nil line.</p> : (
          <ul className="flex flex-wrap gap-2">
            {d.agencies.map((a) => (
              <li key={a.id} className="flex min-w-0 flex-wrap items-center gap-2 rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm" data-testid={`cr-source-${a.id}`}>
                <span className="font-medium text-slate-900">{a.name}</span>
                <span className="text-slate-500">{a.workers} {a.workers === 1 ? 'Worker' : 'Workers'}</span>
                {a.source === 'certified' ? <span className={`${pill} bg-emerald-50 text-emerald-700`}>Certified Wage Sheet</span>
                  : <span className={`${pill} bg-amber-50 text-amber-800`}>From Attendance, Not Certified</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" data-testid="cr-registers">
        {d.pack.registers.map((r) => (
          <div key={r.key} className="card p-4 flex flex-col justify-between gap-3" data-testid={`cr-register-${r.key}`}>
            <div>
              <h3 className="text-sm font-semibold text-slate-900" data-testid={`cr-title-${r.key}`}>{r.title}</h3>
              <p className="text-xs text-slate-500">{r.form || 'No Form Number in This Pack'}</p>
            </div>
            <FileButtons id={`cr-${r.key}`} busy={dl.busy} label={r.title}
              onGet={(fmt) => dl.run(`cr-${r.key}-${fmt}`, `/api/contract-labour/registers/${r.key}.${fmt}`, `${r.key}.${fmt}`, params, r.title.toLowerCase())} />
          </div>
        ))}
      </div>
      <Slips key={`slips-${d.site.id}`} d={d} dl={dl} params={params} />
      <Returns key={`returns-${d.site.id}`} d={d} dl={dl} u={u} overview={overview} />
    </div>
  )
}

function PackCard({ d }) {
  const qc = useQueryClient()
  const [pick, setPick] = useState(d.pack.override ? d.pack.key : '')
  const save = useMutation({
    mutationFn: () => api.put(`/api/contract-labour/registers/sites/${d.site.id}`, { pack: pick || null }, ifMatch(d.pack.version)).then((r) => r.data),
    onSuccess: (p) => { toast.success(`${d.site.name} now uses ${p.label}`); qc.invalidateQueries({ queryKey: ['contract-labour', 'registers'] }) },
    onError: (e) => {
      toast.error(errorText(e, 'Could not change the format pack'))
      if (e?.response?.status === 412) qc.invalidateQueries({ queryKey: ['contract-labour', 'registers'] })
    },
  })
  const changed = (pick || '') !== (d.pack.override ? d.pack.key : '')
  return (
    <div className="card p-4 space-y-3" data-testid="cr-pack">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Format Pack</p>
          <h3 className="text-base font-semibold text-slate-900" data-testid="cr-pack-label">{d.pack.label}</h3>
          <p className="text-sm text-slate-600 break-words" data-testid="cr-pack-law">{d.pack.law}</p>
          <p className="text-xs text-slate-500">{d.pack.override ? `Picked by HR (the default for this site is ${d.pack.default_label})` : `The default for ${d.site.name}: ${d.site.labour_rules === 'clra' ? 'CLRA' : 'OSH'} rules${d.site.state ? `, ${d.site.state}` : ''}`}</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <div>
            <label className="label" htmlFor="cr-pack-pick">Change Pack</label>
            <select id="cr-pack-pick" className="input w-full sm:w-auto" value={pick} onChange={(e) => setPick(e.target.value)} data-testid="cr-pack-pick">
              <option value="">Default ({d.pack.default_label})</option>
              {d.packs.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
            </select>
          </div>
          <button type="button" className="btn-primary" disabled={!changed || save.isPending} onClick={() => save.mutate()} data-testid="cr-pack-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Save Pack</button>
        </div>
      </div>
      <p className="flex items-start gap-1.5 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900" data-testid="cr-advisor">
        <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> <span>{d.pack.advisor} Every file carries this note.</span>
      </p>
    </div>
  )
}

function Slips({ d, dl, params }) {
  const [lang, setLang] = useState(d.pack.lang === 'hi' ? 'hi' : 'en')
  const [who, setWho] = useState('')
  const slip = (employee) => dl.run(employee ? 'cr-slip-one' : 'cr-slips-all', '/api/contract-labour/registers/slips.pdf',
    'wage_slips.pdf', { ...params, lang, employee_id: employee || undefined }, 'wage slips')
  return (
    <div className="card p-4 space-y-3" data-testid="cr-slips">
      <div>
        <h3 className="text-sm font-semibold text-slate-900">Wage Slips</h3>
        <p className="text-xs text-slate-500">One page per worker with wages in {d.label}.</p>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label className="label" htmlFor="cr-slip-lang">Language</label>
          <select id="cr-slip-lang" className="input w-auto" value={lang} onChange={(e) => setLang(e.target.value)} data-testid="cr-slip-lang">
            {LANGS.filter(([k]) => d.slip_langs.includes(k)).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
        </div>
        <button type="button" className="btn-secondary" disabled={!!dl.busy || d.workers.length === 0} onClick={() => slip(null)} data-testid="cr-slips-all">
          {dl.busy === 'cr-slips-all' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />} All Workers (One PDF)</button>
        <div>
          <label className="label" htmlFor="cr-slip-worker">Worker</label>
          <select id="cr-slip-worker" className="input w-full sm:w-auto sm:max-w-[18rem]" value={who} onChange={(e) => setWho(e.target.value)} data-testid="cr-slip-worker">
            <option value="">Pick…</option>
            {d.workers.map((w) => <option key={w.employee_id} value={w.employee_id}>{w.name}{w.code ? ` (${w.code})` : ''}</option>)}</select>
        </div>
        <button type="button" className="btn-secondary" disabled={!who || !!dl.busy} onClick={() => slip(who)} data-testid="cr-slip-one">
          {dl.busy === 'cr-slip-one' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileText size={15} aria-hidden="true" />} Download Slip</button>
      </div>
    </div>
  )
}

function halves(year) {
  const now = thisMonth()
  return [[1, 'January to June'], [2, 'July to December']].filter(([h]) => `${year}-${h === 1 ? '01' : '07'}` <= now)
}

function Returns({ d, dl, u, overview }) {
  const thisYear = Number(thisMonth().slice(0, 4))
  const years = Array.from({ length: thisYear - 2019 }, (_, i) => thisYear - i)
  const [hy, setHy] = useState(thisYear)
  const [half, setHalf] = useState(halves(thisYear).at(-1)[0])
  const [ag, setAg] = useState(u.agency || (d.agencies.length === 1 ? String(d.agencies[0].id) : ''))
  const [an, setAn] = useState(thisYear)
  const hyTitle = d.pack.returns.find((r) => r.key === 'half_yearly')
  const anTitle = d.pack.returns.find((r) => r.key === 'annual')
  const pickYear = (v) => { const yy = Number(v); setHy(yy); const hs = halves(yy); if (!hs.some(([h]) => h === half)) setHalf(hs.at(-1)[0]) }
  return (
    <div className="grid gap-3 lg:grid-cols-2" data-testid="cr-returns">
      <div className="card p-4 space-y-3" data-testid="cr-half-yearly">
        <div className="flex items-start gap-2">
          <ScrollText size={18} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900" data-testid="cr-hy-title">{hyTitle.title}{hyTitle.form ? ` (${hyTitle.form})` : ''}</h3>
            <p className="text-xs text-slate-500">Prefilled for one contractor at {d.site.name}: check it, fill the blanks and file it by hand on Shram Suvidha.</p>
          </div>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <div>
            <label className="label" htmlFor="cr-hy-agency">Contractor</label>
            <select id="cr-hy-agency" className="input w-full sm:w-auto sm:max-w-[14rem]" value={ag} onChange={(e) => setAg(e.target.value)} data-testid="cr-hy-agency">
              <option value="">Pick…</option>{overview.agencies.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
          </div>
          <div>
            <label className="label" htmlFor="cr-hy-year">Year</label>
            <select id="cr-hy-year" className="input w-auto" value={hy} onChange={(e) => pickYear(e.target.value)} data-testid="cr-hy-year">
              {years.map((yy) => <option key={yy} value={yy}>{yy}</option>)}</select>
          </div>
          <div>
            <label className="label" htmlFor="cr-hy-half">Half-Year</label>
            <select id="cr-hy-half" className="input w-auto" value={half} onChange={(e) => setHalf(Number(e.target.value))} data-testid="cr-hy-half">
              {halves(hy).map(([h, t]) => <option key={h} value={h}>{t}</option>)}</select>
          </div>
        </div>
        {!ag && <p className="text-xs text-slate-500" data-testid="cr-hy-need">Pick the contractor to download the return.</p>}
        <FileButtons id="cr-hy" busy={dl.busy} disabled={!ag} label={hyTitle.title}
          onGet={(fmt) => dl.run(`cr-hy-${fmt}`, `/api/contract-labour/registers/returns/half-yearly.${fmt}`, `half_yearly.${fmt}`,
            { location_id: d.site.id, agency_id: ag, year: hy, half }, 'half-yearly return')} />
      </div>
      <div className="card p-4 space-y-3" data-testid="cr-annual">
        <div className="flex items-start gap-2">
          <ScrollText size={18} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900" data-testid="cr-an-title">{anTitle.title}{anTitle.form ? ` (${anTitle.form})` : ''}</h3>
            <p className="text-xs text-slate-500">Prefilled for {d.site.name} with every contractor who worked there in the year.</p>
          </div>
        </div>
        <div>
          <label className="label" htmlFor="cr-an-year">Year</label>
          <select id="cr-an-year" className="input w-auto" value={an} onChange={(e) => setAn(Number(e.target.value))} data-testid="cr-an-year">
            {years.map((yy) => <option key={yy} value={yy}>{yy}</option>)}</select>
        </div>
        <FileButtons id="cr-an" busy={dl.busy} label={anTitle.title}
          onGet={(fmt) => dl.run(`cr-an-${fmt}`, `/api/contract-labour/registers/returns/annual.${fmt}`, `annual.${fmt}`,
            { location_id: d.site.id, year: an }, 'annual return')} />
      </div>
    </div>
  )
}
