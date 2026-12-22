import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BarChart3, CalendarClock, ChevronDown, ChevronRight, ClipboardCheck, Download, ExternalLink, FileSpreadsheet, LayoutTemplate, Loader2, Lock, Pin, Plus,
  Search, Share2, Star, Users,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { errorText } from '../services/errors'
import { plural } from '../services/plural'
import {
  FREQ_LABELS, RUN_FORMAT_LABELS, RunStatus, downloadRun, fmtWhenShort, useLibrary,
} from '../components/reportBuilderCommon'

/* Phase 17 D: the report builder's home (35 A: the library of ready-made reports, report pages and pay checks,
 * with search, categories and favourites).
 *   HR        ready-made templates, my reports, reports shared with me, the latest runs, "New report"
 *   managers  the reports HR shared with them (their team's rows only)
 * Every export and every opened saved report is logged (the runs list). */

function ReportRow({ r, testid }) {
  return (
    <Link to={`/report-builder/${r.id}`} className="flex items-center gap-3 p-4 hover:bg-slate-50 min-w-0" data-testid={testid}>
      <span className="shrink-0 rounded-lg bg-brand-50 text-brand-700 p-2"><FileSpreadsheet size={18} aria-hidden="true" /></span>
      <span className="flex-1 min-w-0">
        <span className="block font-medium text-slate-900 truncate">{r.name}</span>
        <span className="block text-xs text-slate-500 truncate">
          {r.dataset_label}
          {!r.mine && r.owner?.name ? ` · by ${r.owner.name}` : ''}
          {r.last_run_at ? ` · last run ${fmtWhenShort(r.last_run_at)}` : ''}
        </span>
        <span className="mt-1 flex flex-wrap gap-1.5">
          {r.pinned && (
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 text-amber-800 px-2 py-0.5 text-[11px] font-semibold">
              <Pin size={11} aria-hidden="true" /> On My Dashboard
            </span>
          )}
          {(r.shared_with?.length > 0 || r.share_all_hr) && (
            <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 text-sky-800 px-2 py-0.5 text-[11px] font-semibold">
              <Share2 size={11} aria-hidden="true" /> {r.share_all_hr ? 'All HR' : `Shared with ${r.shared_with.length}`}
            </span>
          )}
          {r.schedule && r.schedule.frequency !== 'none' && (
            <span className="inline-flex items-center gap-1 rounded-full bg-violet-50 text-violet-800 px-2 py-0.5 text-[11px] font-semibold">
              <CalendarClock size={11} aria-hidden="true" /> {FREQ_LABELS[r.schedule.frequency]} {r.schedule.time}
            </span>
          )}
        </span>
      </span>
      <ChevronRight size={16} className="shrink-0 text-slate-400 rtl:rotate-180" aria-hidden="true" />
    </Link>
  )
}

const KIND_ICON = { template: LayoutTemplate, builtin: ClipboardCheck, link: ExternalLink }
const KIND_WORD = { template: 'Edit and save', builtin: 'Pay check', link: 'Report page' }

function entryLink(e) {
  if (e.kind === 'builtin') return `/report-builder/check/${e.key.split(':')[1]}`
  if (e.kind === 'link') return e.link
  return `/report-builder/new?lib=${encodeURIComponent(e.key)}`
}

const GROUP_SHOWN = 6
const catLabel = (c) => (c ? String(c).charAt(0).toUpperCase() + String(c).slice(1).replace(/_/g, ' ') : '')

function LibraryCard({ e, onFav }) {
  const Icon = e.allowed ? KIND_ICON[e.kind] || LayoutTemplate : Lock
  const inner = (
    <span className="min-w-0 flex-1">
      <span className="block font-medium text-slate-900 [overflow-wrap:anywhere]">{e.name}</span>
      <span className="block text-xs text-slate-500 mt-0.5 [overflow-wrap:anywhere]">{e.allowed ? e.description : e.why}</span>
      <span className="mt-1.5 inline-flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
        {catLabel(e.category)} · {KIND_WORD[e.kind]}{e.dataset_label ? ` · ${e.dataset_label}` : ''}
        {e.sensitive && <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 text-amber-800 px-2 py-0.5 font-semibold"><Lock size={11} aria-hidden="true" /> Pay: HR Only</span>}
      </span>
    </span>
  )
  return (
    <li className="card p-4 flex gap-3 h-full min-w-0 relative hover:border-brand-300" data-testid={`rb-lib-${e.key}`}>
      <Icon size={18} className={`shrink-0 mt-0.5 ${e.allowed ? 'text-brand-600' : 'text-slate-400'}`} aria-hidden="true" />
      {e.allowed ? <Link to={entryLink(e)} className="min-w-0 flex-1 after:absolute after:inset-0 after:content-['']">{inner}</Link> : <span className="min-w-0 flex-1 opacity-70">{inner}</span>}
      <button type="button" className="relative z-10 shrink-0 self-start -m-2 sm:m-0 inline-flex items-center justify-center min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 rounded-md sm:p-1.5 hover:bg-slate-100" aria-pressed={!!e.favourite}
        aria-label={`${e.favourite ? 'Remove from' : 'Add to'} favourites: ${e.name}`} onClick={() => onFav(e)}
        data-testid={`rb-fav-${e.key}`}>
        <Star size={16} aria-hidden="true" className={e.favourite ? 'fill-amber-400 text-amber-500' : 'text-slate-400'} />
      </button>
    </li>
  )
}

function Library() {
  const qc = useQueryClient()
  const { data, isLoading, error, refetch } = useLibrary()
  const [q, setQ] = useState('')
  const [catg, setCatg] = useState('')
  const [favOnly, setFavOnly] = useState(false)
  const [opened, setOpened] = useState({})
  const fav = useMutation({
    mutationFn: ({ key, on }) => (on ? api.post(`/api/report-builder/favourites/${encodeURIComponent(key)}`)
      : api.delete(`/api/report-builder/favourites/${encodeURIComponent(key)}`)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['rb-library'] }),
    onError: (e) => toast.error(errorText(e, 'Could not change the favourites')),
  })
  const list = useMemo(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
    return (data?.entries || []).filter((e) => (!catg || e.category === catg) && (!favOnly || e.favourite)
      && words.every((w) => `${e.name} ${e.description || ''} ${e.category}`.toLowerCase().includes(w)))
  }, [data, q, catg, favOnly])
  if (isLoading) return <LoadingSpinner />
  if (error) return <LoadError error={error} onRetry={refetch} fallback="Could not load the reports library" compact />
  const counts = {}
  for (const e of data.entries) counts[e.category] = (counts[e.category] || 0) + 1
  const onFav = (e) => fav.mutate({ key: e.key, on: !e.favourite })
  // A search, a category or Favourites shows every match; otherwise the library is grouped by area, favourites first
  const flat = !!(q.trim() || catg || favOnly)
  const groups = flat ? [] : data.categories.map((c) => {
    const rows = list.filter((e) => e.category === c)
    return { c, rows: [...rows.filter((e) => e.favourite), ...rows.filter((e) => !e.favourite)] }
  }).filter((g) => g.rows.length)
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="relative min-w-0 flex-1 max-w-md">
          <label htmlFor="rb-lib-q" className="sr-only">Search the reports</label>
          <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" aria-hidden="true" />
          <input id="rb-lib-q" type="search" className="input ps-9" placeholder={`Search ${data.entries.length} reports`} value={q} onChange={(e) => setQ(e.target.value)} data-testid="rb-lib-q" />
        </div>
        <button type="button" className={`btn-secondary text-sm min-h-11 sm:min-h-0 ${favOnly ? '!bg-amber-50 !border-amber-300' : ''}`} aria-pressed={favOnly}
          onClick={() => setFavOnly(!favOnly)} data-testid="rb-lib-fav-only">
          <Star size={14} aria-hidden="true" className={favOnly ? 'fill-amber-400 text-amber-500' : ''} /> Favourites ({data.favourites.length})
        </button>
      </div>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Category">
        {['', ...data.categories].map((c) => (
          <button key={c || 'all'} type="button" aria-pressed={catg === c} onClick={() => setCatg(c)}
            className={`rounded-full px-3 py-1 min-h-11 sm:min-h-0 text-xs font-medium border ${catg === c ? 'bg-brand-600 text-white border-brand-600' : 'bg-white text-slate-700 border-slate-200 hover:border-brand-300'}`}>
            {catLabel(c) || 'All'} <span className="opacity-90">{c ? counts[c] : data.entries.length}</span>
          </button>
        ))}
      </div>
      {list.length === 0 && (
        <div className="card"><EmptyState compact icon={Search} title="No Report Matches" text="Try other words, another category or all reports." testid="rb-lib-empty" /></div>
      )}
      {flat ? (
        <>
          {list.length > 0 && <p className="sr-only" role="status">{plural(list.length, 'report')} found</p>}
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" data-testid="rb-library">
            {list.map((e) => <LibraryCard key={e.key} e={e} onFav={onFav} />)}
          </ul>
        </>
      ) : (
        <div className="space-y-5" data-testid="rb-library">
          {groups.map(({ c, rows }) => {
            const open = !!opened[c] || rows.length <= GROUP_SHOWN
            const shown = open ? rows : rows.slice(0, GROUP_SHOWN)
            const listId = `rb-group-${c}`
            return (
              <section key={c} aria-labelledby={`${listId}-h`} className="space-y-2" data-testid={`rb-group-${c}`}>
                <h3 id={`${listId}-h`} className="text-sm font-semibold text-slate-800">
                  {catLabel(c)} <span className="font-normal text-slate-500">· {rows.length}</span>
                </h3>
                <ul id={listId} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                  {shown.map((e) => <LibraryCard key={e.key} e={e} onFav={onFav} />)}
                </ul>
                {rows.length > GROUP_SHOWN && (
                  <button type="button" className="btn-secondary text-sm min-h-11 sm:min-h-0" aria-expanded={open} aria-controls={listId}
                    onClick={() => setOpened((o) => ({ ...o, [c]: !o[c] }))} data-testid={`rb-group-more-${c}`}>
                    <ChevronDown size={15} className={`transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
                    {open ? 'Show Fewer' : `Show All ${rows.length}`}
                  </button>
                )}
              </section>
            )
          })}
        </div>
      )}
    </div>
  )
}

/* A scheduled report someone was told about (/report-builder?run=…): its file */
function RunFromLink({ id }) {
  const [busy, setBusy] = useState(false)
  return (
    <div className="card p-4 flex flex-wrap items-center gap-3 border-brand-200 bg-brand-50/40" data-testid="rb-run-link">
      <Download size={18} className="text-brand-600" aria-hidden="true" />
      <p className="text-sm text-slate-800 flex-1 min-w-0">A scheduled report is ready for you, made with the rows you may see.</p>
      <button type="button" className="btn-primary" disabled={busy}
        onClick={async () => { setBusy(true); try { await downloadRun(id) } catch (e) { toast.error(errorText(e, 'Could not download the file')) } finally { setBusy(false) } }}>
        {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Download
      </button>
    </div>
  )
}

function Runs() {
  const [busy, setBusy] = useState(null)
  const { data = [], isLoading, error, refetch } = useQuery({
    queryKey: ['rb-runs', 'all'],
    queryFn: () => api.get('/api/report-builder/runs', { params: { limit: 20 } }).then((r) => r.data),
  })
  const take = async (id) => {
    setBusy(id)
    try { await downloadRun(id) } catch (e) { toast.error(errorText(e, 'Could not download the file')) } finally { setBusy(null) }
  }
  if (isLoading) return <LoadingSpinner />
  if (error) return <LoadError error={error} onRetry={refetch} fallback="Could not load the runs" compact />
  if (!data.length) return <div className="card"><EmptyState compact icon={Download} title="No Runs Yet" text="Each export, each opened report and each scheduled send is listed here." /></div>
  return (
    <div className="card max-w-full overflow-x-auto scroll-thin" data-testid="rb-runs" tabIndex={0} role="region" aria-label="Latest runs">
      <table className="w-full min-w-full sm:min-w-[40rem] text-sm">
        <thead className="table-head">
          <tr>
            <th scope="col" className="px-3 py-2 text-start">When</th>
            <th scope="col" className="px-3 py-2 text-start">Report</th>
            <th scope="col" className="px-3 py-2 text-start">Who</th>
            <th scope="col" className="px-3 py-2 text-start">How</th>
            <th scope="col" className="px-3 py-2 text-end">Rows</th>
            <th scope="col" className="px-3 py-2 text-start">Result</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {data.map((r) => (
            <tr key={r.id} data-testid={`rb-run-${r.id}`}>
              <td className="px-3 py-2 whitespace-nowrap text-slate-600">{fmtWhenShort(r.created_at)}</td>
              <td className="px-3 py-2 max-w-[16rem] truncate" title={r.name}>{r.report_id ? <Link className="text-brand-700 hover:underline" to={`/report-builder/${r.report_id}`}>{r.name}</Link> : r.name}</td>
              <td className="px-3 py-2 whitespace-nowrap">{r.scheduled ? 'Schedule' : r.run_by?.name || '–'}</td>
              <td className="px-3 py-2 whitespace-nowrap">{RUN_FORMAT_LABELS[r.format] || r.format}</td>
              <td className="px-3 py-2 text-end tabular-nums">{r.rows.toLocaleString()}{r.capped ? ' (capped)' : ''}</td>
              <td className="px-3 py-2">
                <span className="inline-flex flex-wrap items-center gap-2">
                  <RunStatus status={r.status} />
                  {r.downloadable && (
                    <button type="button" className="btn-secondary text-xs px-2 py-1" onClick={() => take(r.id)} disabled={busy === r.id}
                      aria-label={`Download ${r.name}`}>
                      {busy === r.id ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Download size={13} aria-hidden="true" />} File
                    </button>
                  )}
                </span>
                {r.error && <span className="block text-xs text-slate-500 mt-0.5">{r.error}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function ReportBuilder() {
  const [params] = useSearchParams()
  const runId = Number(params.get('run')) || null
  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['rb-reports'],
    queryFn: () => api.get('/api/report-builder/reports').then((r) => r.data),
  })
  if (isLoading) return <LoadingSpinner />
  if (error) return <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the reports" />
  const { mine = [], shared = [], can_run: canRun, can_build: canBuild } = data
  return (
    <div className="space-y-6 min-w-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><BarChart3 size={22} className="text-brand-600" aria-hidden="true" /> Report Builder</h1>
          <p className="page-subtitle">
            {canRun
              ? 'Pick a dataset, the fields, filters and totals; see the first rows as you go; save, share, schedule or export.'
              : 'Reports HR has shared with you. They show your team only.'}
          </p>
        </div>
        {canRun && (
          <Link to="/report-builder/new" className="btn-primary shrink-0" data-testid="rb-new"><Plus size={16} aria-hidden="true" /> New Report</Link>
        )}
      </div>
      {canRun && !canBuild && (
        <p className="card p-3 text-sm text-slate-600 flex items-start gap-2"><Lock size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          Your HR access is read only: you can run and export reports (each export is logged), not save them.</p>
      )}

      {runId && <RunFromLink id={runId} />}
      {canRun && (
        <section aria-labelledby="rb-templates-h" className="space-y-3">
          <h2 id="rb-templates-h" className="section-title !mb-0 flex items-center gap-2"><LayoutTemplate size={16} aria-hidden="true" /> Reports Library</h2>
          <Library />
        </section>
      )}

      {canRun && (
        <section aria-labelledby="rb-mine-h" className="space-y-3">
          <h2 id="rb-mine-h" className="section-title !mb-0 flex items-center gap-2"><FileSpreadsheet size={16} aria-hidden="true" /> My Reports</h2>
          {mine.length === 0 ? (
            <div className="card"><EmptyState compact icon={FileSpreadsheet} title="No Saved Reports Yet" text="Start from the library above or make a new one." testid="rb-mine-empty"
              action={<Link to="/report-builder/new" className="btn-primary"><Plus size={16} aria-hidden="true" /> New Report</Link>} /></div>
          ) : (
            <div className="card divide-y divide-slate-100" data-testid="rb-mine">
              {mine.map((r) => <ReportRow key={r.id} r={r} testid={`rb-report-${r.id}`} />)}
            </div>
          )}
        </section>
      )}

      <section aria-labelledby="rb-shared-h" className="space-y-3">
        <h2 id="rb-shared-h" className="section-title !mb-0 flex items-center gap-2"><Users size={16} aria-hidden="true" /> Shared with Me</h2>
        {shared.length === 0 ? (
          <div className="card"><EmptyState compact icon={Users} title="Nothing Shared with You Yet" text="Reports HR shares with you show here." testid="rb-shared-empty" /></div>
        ) : (
          <div className="card divide-y divide-slate-100" data-testid="rb-shared">
            {shared.map((r) => <ReportRow key={r.id} r={r} testid={`rb-report-${r.id}`} />)}
          </div>
        )}
      </section>

      {canRun && (
        <section aria-labelledby="rb-runs-h" className="space-y-3">
          <h2 id="rb-runs-h" className="section-title !mb-0 flex items-center gap-2"><Download size={16} aria-hidden="true" /> Latest Runs</h2>
          <Runs />
        </section>
      )}
    </div>
  )
}
