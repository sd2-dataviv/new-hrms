import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, Siren, ArrowLeft, ExternalLink, ImageOff, ShieldAlert, Download, Loader2, Camera } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { invalidProps, todayISO } from '../services/validate'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { blobError } from '../components/expenseCommon'
import { useI18n } from '../i18n'

/* Roadmap 68: CCTV staff's alerts for cash and vault areas, phone first. /cctv and /cctv/alerts/:id
 *   the queue of their sites, one alert (watermarked pictures, actions, history) and the dashboard. */

const SEV_TONE = { critical: 'bg-red-100 text-red-800', high: 'bg-amber-100 text-amber-900', medium: 'bg-slate-100 text-slate-800', low: 'bg-slate-50 text-slate-700' }
const STATUS_TONE = { new: 'bg-red-50 text-red-800', escalated: 'bg-amber-50 text-amber-900', acknowledged: 'bg-brand-50 text-brand-800', resolved: 'bg-emerald-50 text-emerald-800', false_positive: 'bg-slate-100 text-slate-700' }
const OPEN = ['new', 'acknowledged', 'escalated']
const STATUSES = ['open', '', 'new', 'acknowledged', 'escalated', 'resolved', 'false_positive']
const SEVERITIES = ['critical', 'high', 'medium', 'low']
const NEEDS_NOTE = ['resolve', 'false-positive', 'reopen', 'hold', 'release', 'note']

function useWhen() {
  const { fmtDate, fmtTime } = useI18n()
  return (iso) => (iso ? `${fmtDate(iso, { day: 'numeric', month: 'short' })} ${fmtTime(iso)}` : '')
}

function Chip({ tone, children, testid }) {
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${tone}`} data-testid={testid}>{children}</span>
}

const noRole = (e) => e?.response?.status === 403

/* ─────────────────────────────── the queue */

function AlertsList() {
  const { t } = useI18n()
  const when = useWhen()
  const [f, setF] = useState({ status: 'open', severity: '', site: '' })
  const [page, setPage] = useState(1)
  const q = useQuery({
    queryKey: ['cctv-alerts', f, page], refetchInterval: 15_000, placeholderData: (prev) => prev,
    queryFn: () => api.get('/api/cctv/alerts', { params: { status: f.status || undefined, severity: f.severity || undefined, site: f.site || undefined, page } }).then((r) => r.data),
  })
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setPage(1) }
  if (q.isError && noRole(q.error)) return <div className="card"><EmptyState icon={ShieldAlert} title={t('cctv.title')} text={t('cctv.no_role')} testid="cctv-no-role" /></div>
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="cctv-error" />
  if (q.isLoading) return <LoadingSpinner />
  const d = q.data
  const pages = Math.max(1, Math.ceil(d.total / d.size))
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div><label htmlFor="cctv-f-status" className="label">{t('cctv.f.status')}</label>
          <select id="cctv-f-status" className="input min-h-11 sm:min-h-0" value={f.status} onChange={set('status')} data-testid="cctv-filter-status">
            {STATUSES.map((s) => <option key={s || 'all'} value={s}>{s ? t(`cctv.status.${s}`) : t('cctv.f.all')}</option>)}
          </select></div>
        <div><label htmlFor="cctv-f-sev" className="label">{t('cctv.f.severity')}</label>
          <select id="cctv-f-sev" className="input min-h-11 sm:min-h-0" value={f.severity} onChange={set('severity')}>
            <option value="">{t('cctv.f.all')}</option>
            {SEVERITIES.map((s) => <option key={s} value={s}>{t(`cctv.sev.${s}`)}</option>)}
          </select></div>
        {d.sites.length > 1 && (
          <div className="min-w-0 max-w-full"><label htmlFor="cctv-f-site" className="label">{t('cctv.f.site')}</label>
            <select id="cctv-f-site" className="input min-h-11 sm:min-h-0 max-w-full" value={f.site} onChange={set('site')}>
              <option value="">{t('cctv.f.all')}</option>
              {d.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></div>
        )}
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 ms-auto" onClick={() => q.refetch()} disabled={q.isFetching} data-testid="cctv-refresh">
          <RefreshCw size={15} className={q.isFetching ? 'animate-spin motion-reduce:animate-none' : ''} aria-hidden="true" /> {t('cctv.refresh')}
        </button>
      </div>
      <p className="text-sm text-slate-600" role="status">{t('cctv.count', { n: d.total })}</p>
      {!d.rows.length ? <div className="card"><EmptyState icon={Siren} title={t('cctv.none')} text={t('cctv.none_text')} testid="cctv-empty" /></div> : (
        <ul className="space-y-2" data-testid="cctv-list">
          {d.rows.map((a) => (
            <li key={a.id}>
              <Link to={`/cctv/alerts/${a.id}`} className="card p-3 flex flex-col gap-1.5 hover:border-brand-300 focus-visible:ring-2 focus-visible:ring-brand-500/40 outline-none" data-testid={`cctv-row-${a.id}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <Chip tone={SEV_TONE[a.severity]}>{t(`cctv.sev.${a.severity}`)}</Chip>
                  <Chip tone={STATUS_TONE[a.status]}>{t(`cctv.status.${a.status}`)}</Chip>
                  {a.legal_hold && <Chip tone="bg-amber-50 text-amber-900">{t('cctv.hold')}</Chip>}
                  <span className="ms-auto text-xs text-slate-600">{when(a.occurred_at)}</span>
                </div>
                <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{a.label}</p>
                <p className="text-sm text-slate-600 [overflow-wrap:anywhere]"><bdi>{[a.zone, a.site, a.camera].filter(Boolean).join(' · ')}</bdi></p>
                <p className="text-xs text-slate-600 flex flex-wrap gap-x-3">
                  {a.repeat_count > 1 && <span>{t('cctv.repeats', { n: a.repeat_count })}</span>}
                  {a.assignee && <span>{t('cctv.assigned_to', { name: a.assignee })}</span>}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {pages > 1 && (
        <div className="flex items-center justify-between gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('cctv.prev')}</button>
          <span className="text-sm text-slate-600">{page} / {pages}</span>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('cctv.next')}</button>
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────── a picture (watermarked by the server, never cached) */

function EvidenceImage({ pic, n }) {
  const { t } = useI18n()
  const [src, setSrc] = useState(null)
  const [problem, setProblem] = useState(pic.removed ? 'removed' : pic.checking ? 'checking' : '')
  useEffect(() => {
    if (pic.removed || pic.checking) return undefined
    let alive = true
    let made = null
    api.get(`/api/cctv/evidence/${pic.id}.jpg`, { responseType: 'blob' })
      .then((r) => { made = URL.createObjectURL(r.data); if (alive) setSrc(made); else URL.revokeObjectURL(made) })
      .catch(async (e) => {
        let code = ''
        try { code = JSON.parse(await e?.response?.data?.text?.())?.code || '' } catch { /* not JSON */ }
        if (alive) setProblem(code === 'evidence_changed' ? 'changed' : code === 'evidence_held' ? 'checking' : e?.response?.status === 410 ? 'removed' : 'error')
      })
    return () => { alive = false; if (made) URL.revokeObjectURL(made) }
  }, [pic.id, pic.removed, pic.checking])
  if (problem) {
    return (
      <div className={`flex min-h-32 items-center justify-center gap-2 rounded-lg p-3 text-center text-sm ${problem === 'changed' ? 'bg-red-50 text-red-800' : 'bg-slate-50 text-slate-600'}`}
        role={problem === 'changed' ? 'alert' : 'note'} data-testid={`cctv-pic-${problem}`}>
        <ImageOff size={18} aria-hidden="true" className="shrink-0" /> {t(`cctv.pic.${problem}`)}
      </div>
    )
  }
  if (!src) return <div className="aspect-video rounded-lg bg-slate-100 animate-pulse motion-reduce:animate-none" aria-hidden="true" />
  return <img src={src} alt={t('cctv.pic.alt', { n })} className="w-full rounded-lg bg-slate-50 object-contain" data-testid="cctv-pic" />
}

/* ─────────────────────────────── one alert */

function NoteModal({ action, alert, onClose, onDone }) {
  const { t } = useI18n()
  const [note, setNote] = useState('')
  const [assignee, setAssignee] = useState('')
  const [err, setErr] = useState('')
  const exporting = action === 'export'
  const need = NEEDS_NOTE.includes(action) || exporting
  const save = useMutation({
    mutationFn: async () => {
      if (exporting) {
        const res = await api.post(`/api/cctv/alerts/${alert.id}/export`, { reason: note.trim() }, { responseType: 'blob' })
        const href = URL.createObjectURL(new Blob([res.data], { type: 'application/zip' }))
        const a = document.createElement('a')
        a.href = href
        a.download = `cctv-alert-${alert.id}.zip`
        document.body.appendChild(a)
        a.click()
        a.remove()
        setTimeout(() => URL.revokeObjectURL(href), 1000)
        return null
      }
      return api.post(`/api/cctv/alerts/${alert.id}/${action}`, { note: note.trim() || null, assignee_id: assignee ? Number(assignee) : null }).then((r) => r.data)
    },
    onSuccess: () => { toast.success(exporting ? t('cctv.export_done') : t('cctv.saved')); onDone() },
    onError: async (e) => setErr(exporting ? await blobError(e, 'Could not export') : errorText(e, 'Could not save it')),
  })
  const submit = (e) => {
    e.preventDefault()
    if (action === 'assign' && !assignee) return setErr(t('cctv.choose'))
    if (need && note.trim().length < 3) return setErr(t('cctv.note_req'))
    setErr('')
    save.mutate()
  }
  const label = exporting ? t('cctv.reason') : t('cctv.note')
  return (
    <Modal title={t(`cctv.a.${action}`)} titleId="cctv-act-title" onClose={onClose} testid="cctv-act-modal">
      <form onSubmit={submit} noValidate className="space-y-3">
        {action === 'assign' && (
          <div><label htmlFor="cctv-assignee" className="label label-req">{t('cctv.assign_to')}</label>
            <select id="cctv-assignee" className="input min-h-11 sm:min-h-0" value={assignee} onChange={(e) => setAssignee(e.target.value)} data-testid="cctv-assignee">
              <option value="">{t('cctv.choose')}</option>
              {alert.staff.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></div>
        )}
        <div>
          <label htmlFor="cctv-note" className={`label ${need ? 'label-req' : ''}`}>{label}</label>
          <textarea id="cctv-note" className="input" rows={3} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); if (err) setErr('') }}
            {...invalidProps('cctv-note', err)} data-testid="cctv-note" />
          {err && <p id="cctv-note-error" className="field-error" role="alert">{err}</p>}
        </div>
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>{t('cctv.cancel')}</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="cctv-act-save">
            {save.isPending ? <><Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> {t('cctv.saving')}</> : exporting ? <><Download size={14} aria-hidden="true" /> {t('cctv.a.export')}</> : t('cctv.save')}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function Fact({ label, children }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-slate-600">{label}</dt>
      <dd className="text-sm text-slate-900 [overflow-wrap:anywhere]">{children || '-'}</dd>
    </div>
  )
}

function AlertDetail({ id }) {
  const { t } = useI18n()
  const when = useWhen()
  const qc = useQueryClient()
  const [doing, setDoing] = useState(null)
  const q = useQuery({ queryKey: ['cctv-alert', id], refetchInterval: 15_000, queryFn: () => api.get(`/api/cctv/alerts/${id}`).then((r) => r.data) })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['cctv-alert', id] }); qc.invalidateQueries({ queryKey: ['cctv-alerts'] }) }
  const ack = useMutation({
    mutationFn: () => api.post(`/api/cctv/alerts/${id}/acknowledge`).then((r) => r.data),
    onSuccess: () => { toast.success(t('cctv.saved')); refresh() },
    onError: (e) => toast.error(errorText(e, 'Could not save it')),
  })
  const back = <Link to="/cctv" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0"><ArrowLeft size={14} className="rtl:rotate-180" aria-hidden="true" /> {t('cctv.back')}</Link>
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <div className="space-y-3">{back}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="cctv-alert-error" /></div>
  const a = q.data
  const open = OPEN.includes(a.status)
  const sup = a.my_level === 'supervisor'
  const can = {
    acknowledge: a.status === 'new' || (a.status === 'escalated' && sup),
    assign: open, escalate: ['new', 'acknowledged'].includes(a.status), resolve: open, 'false-positive': open, note: true,
    reopen: sup && !open, hold: sup && !a.legal_hold, release: sup && a.legal_hold, export: sup,
  }
  const btn = (action, primary = false) => can[action] && (
    <button key={action} type="button" className={`${primary ? 'btn-primary' : 'btn-secondary'} min-h-11 sm:min-h-0`} data-testid={`cctv-do-${action}`}
      disabled={ack.isPending} onClick={() => (action === 'acknowledge' ? ack.mutate() : setDoing(action))}>{t(`cctv.a.${action}`)}</button>
  )
  return (
    <div className="space-y-4 max-w-4xl" data-testid="cctv-alert">
      {back}
      <div className="space-y-2">
        <h1 className="page-title [overflow-wrap:anywhere]">{a.label}</h1>
        <div className="flex flex-wrap items-center gap-2">
          <Chip tone={SEV_TONE[a.severity]}>{t(`cctv.sev.${a.severity}`)}</Chip>
          <Chip tone={STATUS_TONE[a.status]} testid="cctv-alert-status">{t(`cctv.status.${a.status}`)}</Chip>
          {a.legal_hold && <Chip tone="bg-amber-50 text-amber-900" testid="cctv-alert-hold">{t('cctv.hold')}</Chip>}
        </div>
      </div>
      <div className="flex flex-wrap gap-2" data-testid="cctv-actions">
        {btn('acknowledge', true)}{btn('assign')}{btn('escalate')}{btn('resolve')}{btn('false-positive')}{btn('note')}
        {btn('reopen')}{btn('hold')}{btn('release')}
        {can.export && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setDoing('export')} data-testid="cctv-do-export"><Download size={15} aria-hidden="true" /> {t('cctv.a.export')}</button>}
      </div>
      <section className="card p-4" aria-label={t('cctv.title')}>
        <dl className="grid grid-cols-2 sm:grid-cols-3 gap-3">
          <Fact label={t('cctv.d.zone')}><bdi>{a.zone}</bdi></Fact>
          <Fact label={t('cctv.d.site')}><bdi>{a.site}</bdi></Fact>
          <Fact label={t('cctv.d.camera')}><bdi>{a.camera}</bdi></Fact>
          <Fact label={t('cctv.d.when')}>{when(a.occurred_at)}</Fact>
          <Fact label={t('cctv.d.last')}>{when(a.last_seen_at)}{a.repeat_count > 1 ? ` · ${t('cctv.repeats', { n: a.repeat_count })}` : ''}</Fact>
          <Fact label={t('cctv.d.confidence')}>{a.confidence != null ? `${Math.round(a.confidence * 100)}%` : ''}</Fact>
          <Fact label={t('cctv.d.model')}>{[a.model_name, a.model_version].filter(Boolean).join(' ')}</Fact>
          <Fact label={t('cctv.d.assignee')}>{a.assignee || t('cctv.d.nobody')}</Fact>
        </dl>
        {a.clip_url && (
          <a href={a.clip_url} target="_blank" rel="noopener noreferrer" className="btn-secondary mt-3 min-h-11 sm:min-h-0" data-testid="cctv-clip">
            <ExternalLink size={15} aria-hidden="true" /> {t('cctv.clip')}
          </a>
        )}
      </section>
      <section className="card p-4 space-y-3" aria-labelledby="cctv-pics-h">
        <h2 id="cctv-pics-h" className="section-title flex items-center gap-2"><Camera size={16} aria-hidden="true" /> {t('cctv.pictures')}</h2>
        {!a.pictures.length ? <p className="text-sm text-slate-600">{t('cctv.no_pictures')}</p> : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3" data-testid="cctv-pictures">
            {a.pictures.map((p, i) => <EvidenceImage key={p.id} pic={p} n={i + 1} />)}
          </div>
        )}
      </section>
      <section className="card p-4" aria-labelledby="cctv-hist-h">
        <h2 id="cctv-hist-h" className="section-title">{t('cctv.history')}</h2>
        {!a.actions.length ? <p className="text-sm text-slate-600">{t('cctv.no_history')}</p> : (
          <ol className="mt-2 space-y-2" data-testid="cctv-history">
            {a.actions.map((x, i) => (
              <li key={i} className="text-sm border-s-2 border-slate-200 ps-3">
                <p className="text-slate-900"><span className="font-medium">{t(`cctv.a.${x.action}`)}</span> · <bdi>{x.by}</bdi> · <span className="text-slate-600">{when(x.at)}</span></p>
                {x.note && <p className="text-slate-700 [overflow-wrap:anywhere]">{x.note}</p>}
              </li>
            ))}
          </ol>
        )}
      </section>
      {a.events.length > 1 && (
        <section className="card p-4" aria-labelledby="cctv-ev-h">
          <h2 id="cctv-ev-h" className="section-title">{t('cctv.events')}</h2>
          <ul className="mt-2 text-sm text-slate-700 space-y-1">
            {a.events.map((e) => <li key={e.event_id}>{when(e.occurred_at)} · {e.confidence != null ? `${Math.round(e.confidence * 100)}%` : ''}</li>)}
          </ul>
        </section>
      )}
      <p className="text-xs text-slate-600">{t('cctv.not_proof')}</p>
      {doing && <NoteModal action={doing} alert={a} onClose={() => setDoing(null)} onDone={() => { setDoing(null); refresh() }} />}
    </div>
  )
}

/* ─────────────────────────────── the dashboard */

function Tile({ label, value, testid }) {
  return (
    <div className="card p-3 min-w-0" data-testid={testid}>
      <p className="text-xs text-slate-600">{label}</p>
      <p className="text-xl font-semibold text-slate-900">{value ?? '-'}</p>
    </div>
  )
}

function Bars({ title, items }) {
  const max = Math.max(1, ...items.map((x) => x.count))
  return (
    <section className="card p-4 min-w-0">
      <h2 className="section-title">{title}</h2>
      <ul className="mt-2 space-y-1.5">
        {items.slice(0, 8).map((x) => (
          <li key={x.key} className="text-sm">
            <div className="flex justify-between gap-2"><bdi className="truncate" title={x.key}>{x.key}</bdi><span className="text-slate-600">{x.count}</span></div>
            <div className="h-1.5 rounded bg-slate-100"><div className="h-1.5 rounded bg-brand-500" style={{ width: `${(100 * x.count) / max}%` }} /></div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Dashboard() {
  const { t } = useI18n()
  const when = useWhen()
  const today = todayISO()
  const weekAgo = new Date(Date.now() - 6 * 86400000).toISOString().slice(0, 10)
  const [range, setRange] = useState({ from: weekAgo, to: today })
  const q = useQuery({
    queryKey: ['cctv-dash', range], refetchInterval: 60_000,
    queryFn: () => api.get('/api/cctv/dashboard', { params: { day_from: range.from, day_to: range.to } }).then((r) => r.data),
  })
  if (q.isError && noRole(q.error)) return <div className="card"><EmptyState icon={ShieldAlert} title={t('cctv.title')} text={t('cctv.no_role')} /></div>
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const d = q.data
  const minutes = (n) => (n == null ? null : t('cctv.dash.minutes', { n }))
  return (
    <div className="space-y-3" data-testid="cctv-dashboard">
      <div className="flex flex-wrap items-end gap-3">
        <div><label htmlFor="cctv-d-from" className="label">{t('cctv.dash.from')}</label>
          <input id="cctv-d-from" type="date" className="input min-h-11 sm:min-h-0" value={range.from} max={range.to} onChange={(e) => e.target.value && setRange({ ...range, from: e.target.value })} /></div>
        <div><label htmlFor="cctv-d-to" className="label">{t('cctv.dash.to')}</label>
          <input id="cctv-d-to" type="date" className="input min-h-11 sm:min-h-0" value={range.to} min={range.from} max={today} onChange={(e) => e.target.value && setRange({ ...range, to: e.target.value })} /></div>
      </div>
      {q.isLoading || !d ? <LoadingSpinner /> : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <Tile label={t('cctv.dash.total')} value={d.total} testid="cctv-dash-total" />
            <Tile label={t('cctv.dash.open')} value={d.open_now} testid="cctv-dash-open" />
            <Tile label={t('cctv.dash.ack')} value={minutes(d.median_ack_minutes)} />
            <Tile label={t('cctv.dash.close')} value={minutes(d.median_close_minutes)} />
            <Tile label={t('cctv.dash.fp')} value={d.false_positive_rate == null ? null : `${d.false_positive_rate}%`} />
          </div>
          {!d.total ? <p className="text-sm text-slate-600">{t('cctv.dash.none')}</p> : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <Bars title={t('cctv.dash.by_type')} items={d.by_type} />
              <Bars title={t('cctv.dash.by_zone')} items={d.by_zone} />
            </div>
          )}
          <section className="card p-4">
            <h2 className="section-title">{t('cctv.dash.events')}</h2>
            <p className="mt-1 text-sm text-slate-700 flex flex-wrap gap-x-4">
              <span>{t('cctv.dash.alerted')}: {d.events.alerted}</span><span>{t('cctv.dash.merged')}: {d.events.merged}</span>
              <span>{t('cctv.dash.not_alerted')}: {d.events.not_alerted}</span>
            </p>
          </section>
          <section className="card p-4" aria-labelledby="cctv-cams-h">
            <h2 id="cctv-cams-h" className="section-title">{t('cctv.dash.cameras')}</h2>
            <ul className="mt-2 divide-y divide-slate-100" data-testid="cctv-cameras">
              {d.cameras.map((c) => (
                <li key={c.id} className="py-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                  <bdi className="font-medium text-slate-900 min-w-0 [overflow-wrap:anywhere]">{c.name}</bdi>
                  <span className={c.state === 'online' ? 'text-emerald-800' : c.state ? 'text-red-800' : 'text-slate-600'}>{t(`cctv.cam.${c.state || 'unknown'}`)}</span>
                  <span className="text-slate-600">{t('cctv.dash.uptime')}: {c.uptime}%</span>
                  {c.last_seen_at && <span className="text-slate-600 text-xs ms-auto">{when(c.last_seen_at)}</span>}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  )
}

export default function CctvAlerts() {
  const { id } = useParams()
  const { t } = useI18n()
  const [params, setParams] = useSearchParams()
  if (id) return <AlertDetail id={Number(id)} />
  const tab = params.get('tab') === 'dashboard' ? 'dashboard' : 'alerts'
  return (
    <div className="space-y-4 max-w-5xl" data-testid="cctv-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><Siren size={22} className="text-brand-600" aria-hidden="true" /> {t('cctv.title')}</h1>
        <p className="page-subtitle">{t('cctv.intro')}</p>
      </div>
      <Tabs label={t('cctv.title')} value={tab} onChange={(k) => setParams(k === 'alerts' ? {} : { tab: k })}
        tabs={[{ id: 'alerts', label: t('cctv.tab.alerts'), testid: 'cctv-tab-alerts' }, { id: 'dashboard', label: t('cctv.tab.dashboard'), testid: 'cctv-tab-dashboard' }]} />
      {tab === 'alerts' ? <AlertsList /> : <Dashboard />}
    </div>
  )
}
