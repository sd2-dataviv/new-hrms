import { useQuery } from '@tanstack/react-query'
import {
  Activity, CheckCircle2, AlertTriangle, XCircle, Database, HardDrive, Clock, ScanFace, Mail, RefreshCw, Loader2, Bug, Archive, KeyRound, ShieldCheck, MinusCircle,
  History, Lock, Webhook,
} from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { plural } from '../services/plural'

/* Go-live Stage 4: System health for HR (GET /api/health/details): the scheduled jobs' last runs,
 * server errors, the disk, the database version, the face model and the backups. Phone-first: cards, not a wide table. */

const when = (s) => {
  if (!s) return '—'
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString()
}

const mb = (n) => (n == null ? '—' : n > 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(1)} GB` : `${Math.max(0.1, n / 1024 ** 2).toFixed(1)} MB`)

const BACKUP = {
  ok: ['ok', 'Nightly backup OK'], failed: ['down', 'Last backup failed'], stale: ['degraded', 'No recent backup'],
  not_set_up: ['unknown', 'Not set up'],
}
const BACKUP_WARN = {
  unencrypted: 'Not encrypted: set BACKUP_KEY in the server .env and keep a copy in the password safe.',
  restore_check_failed: 'The last test restore failed.',
  restore_check_due: 'No test restore in the last 40 days.',
}

export function BackupChip({ b }) {
  const [status, label] = BACKUP[b?.status] || BACKUP.not_set_up
  return <Chip status={status} label={label} />
}

/* Roadmap 31: the backup container's last run, last good backup and monthly test restore (also the console's Settings, 57) */
export function BackupBody({ b }) {
  const ok = b?.last_success || {}
  const run = b?.last_run || {}
  const rc = b?.restore_check
  return (
    <>
      {b?.status === 'not_set_up' ? (
        <p className="text-sm text-slate-500">No backup has reported here yet. On the server the backup container writes one every night (RUNBOOK §8).</p>
      ) : (
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-3 text-sm">
          <div>
            <p className="text-xs text-slate-500">Last good backup</p>
            <p className="text-slate-900">{when(ok.at)}</p>
            <p className="text-xs text-slate-500">{ok.set ? `${ok.set} · database ${mb(ok.db_bytes)} · ${ok.documents ?? 0} files (${mb(ok.docs_bytes)})` : '—'}</p>
            <p className="text-xs mt-0.5">{ok.encrypted ? <span className="text-green-700">Encrypted</span> : <span className="text-red-700">Not encrypted</span>}{ok.copied ? ' · copied off the server' : ''}</p>
          </div>
          <div>
            <p className="text-xs text-slate-500">Last run</p>
            <p className="text-slate-900">{when(run.at)}</p>
            <p className={`text-xs ${run.ok === false ? 'text-red-700' : 'text-slate-500'}`}>{run.ok === false ? `Failed at: ${run.step}` : run.seconds != null ? `Took ${run.seconds} s` : ''}</p>
          </div>
          <div data-testid="health-restore-check">
            <p className="text-xs text-slate-500">Test restore (monthly)</p>
            {rc ? (
              <>
                <p className="text-slate-900">{when(rc.at)}</p>
                <p className={`text-xs ${rc.ok ? 'text-green-700' : 'text-red-700'}`}>{rc.ok ? `Passed: ${rc.tables} tables, ${rc.rows} rows, ${rc.documents} files` : `Failed: ${rc.error}`}</p>
              </>
            ) : <p className="text-slate-500">Not run yet</p>}
          </div>
        </div>
      )}
      {(b?.warnings || []).map((w) => (
        <p key={w} className="text-xs text-amber-800 bg-amber-50 rounded-md px-2 py-1 flex items-start gap-1.5" data-testid={`health-backup-${w}`}>
          <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> {BACKUP_WARN[w] || w}
        </p>
      ))}
    </>
  )
}

function BackupCard({ b }) {
  return (
    <div className="card p-4 space-y-2" data-testid="health-backup">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-slate-700 flex items-center gap-1.5 flex-1"><Archive size={15} aria-hidden="true" /> Backups</h3>
        <BackupChip b={b} />
      </div>
      <BackupBody b={b} />
    </div>
  )
}

// §66 phase 6: point-in-time recovery (the WAL archive, the weekly base backup, the monthly restore drill)
const PITR = {
  ok: ['ok', 'WAL archived'], failing: ['down', 'WAL archiving failing'], off: ['off', 'Off'], unknown: ['unknown', 'Not known'],
}
const PITR_WARN = {
  base_backup_old: 'The weekly base backup is missing or older than 8 days (basebackup.sh).',
  drill_failed: 'The last restore drill failed.',
  drill_due: 'No restore drill in the last 35 days (pitr-drill.sh).',
}

function PitrCard({ p }) {
  if (!p || p.status === 'na') return null
  const [status, label] = PITR[p.status] || PITR.unknown
  const a = p.archive || {}
  return (
    <div className="card p-4 space-y-2" data-testid="health-pitr">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-slate-700 flex items-center gap-1.5 flex-1"><History size={15} aria-hidden="true" /> Point-in-Time Recovery</h3>
        <Chip status={status} label={label} />
      </div>
      {p.status === 'off' ? (
        <p className="text-sm text-slate-500">WAL archiving is off on the database: a restore can only go back to the last nightly backup (RUNBOOK: Point-in-time recovery).</p>
      ) : (
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-3 text-sm">
          <div><p className="text-xs text-slate-500">Last WAL archived</p><p className="text-slate-900">{when(a.last_archived_at)}</p>
            {a.last_failed_at && <p className="text-xs text-red-700">Last failure {when(a.last_failed_at)}</p>}</div>
          <div><p className="text-xs text-slate-500">Base backup</p><p className="text-slate-900">{p.base?.ok ? when(p.base.at) : '—'}</p></div>
          <div><p className="text-xs text-slate-500">Restore drill</p><p className="text-slate-900">
            {p.drill ? `${when(p.drill.at)}${p.drill.ok ? ` · ${p.drill.minutes} min` : ' · failed'}` : '—'}</p></div>
        </div>
      )}
      {(p.warnings || []).map((w) => (
        <p key={w} className="text-xs text-amber-800 bg-amber-50 rounded-md px-2 py-1 flex items-start gap-1.5" data-testid={`health-pitr-${w}`}>
          <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> {PITR_WARN[w] || w}</p>
      ))}
    </div>
  )
}

const STATUS = {
  ok: ['OK', 'bg-green-100 text-green-700', CheckCircle2],
  degraded: ['Needs attention', 'bg-amber-100 text-amber-800', AlertTriangle],
  down: ['Down', 'bg-red-100 text-red-700', XCircle],
  unknown: ['Not known yet', 'bg-slate-100 text-slate-600', Clock],
  off: ['Off', 'bg-slate-100 text-slate-600', MinusCircle],
}

export function Chip({ status, label }) {
  const [word, tone, Icon] = STATUS[status] || STATUS.unknown
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ${tone}`}>
      <Icon size={13} aria-hidden="true" /> {label || word}
    </span>
  )
}

export function Fact({ icon: Icon, label, children, wide }) {
  return (
    <div className="flex items-start gap-2 min-w-0">
      <Icon size={16} className="text-slate-400 mt-0.5 shrink-0" aria-hidden="true" />
      <div className={`min-w-0 ${wide ? 'flex-1' : ''}`}>
        <p className="text-xs text-slate-500">{label}</p>
        <div className="text-sm text-slate-900 break-words">{children}</div>
      </div>
    </div>
  )
}

// The panel from data: HR's page below and the System Console's Overview (55 D); no onRefresh, no Refresh button
export function SystemHealthView({ h, onRefresh, fetching = false }) {
  const disk = h.disk || {}
  const face = h.face_model || {}
  const key = h.encryption || {}
  const errs = h.server_errors || { recent: [] }
  return (
    <div className="space-y-4" data-testid="system-health">
      <div className="card p-4 space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-semibold text-slate-900 flex items-center gap-1.5 flex-1"><Activity size={18} className="text-brand-600" aria-hidden="true" /> System Health</h2>
          <Chip status={h.status} />
          {onRefresh && (
            <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => onRefresh()} disabled={fetching}>
              {fetching ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <RefreshCw size={14} aria-hidden="true" />} Refresh
            </button>
          )}
        </div>
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3">
          <Fact icon={Database} label="Database">
            <Chip status={h.db === 'ok' ? 'ok' : 'down'} label={h.db === 'ok' ? 'Connected' : 'Not reachable'} />
            <p className="text-xs text-slate-500 mt-1">Version {h.version || '—'}</p>
          </Fact>
          <Fact icon={Clock} label="Scheduled jobs">
            <Chip status={h.scheduler?.status} label={h.scheduler?.status === 'degraded' ? 'Stopped running' : undefined} />
            <p className="text-xs text-slate-500 mt-1">Last finished {when(h.scheduler?.last_heartbeat)}</p>
          </Fact>
          <Fact icon={HardDrive} label="Disk (documents)">
            <Chip status={disk.status === 'low' ? 'degraded' : disk.status === 'ok' ? 'ok' : 'unknown'}
              label={disk.free_pct != null ? `${disk.free_pct}% free` : undefined} />
            {(disk.volumes || []).map((v) => (
              <p key={v.label} className="text-xs text-slate-500 mt-1">{v.label}: {v.free_gb} GB free of {v.total_gb} GB</p>
            ))}
          </Fact>
          <Fact icon={ScanFace} label="Face model">
            {face.configured
              ? <Chip status={face.reachable ? 'ok' : 'degraded'} label={face.reachable ? 'Reachable' : 'Not answering'} />
              : <span className="text-sm text-slate-500">Not set up</span>}
          </Fact>
          <Fact icon={Mail} label="E-mail alerts to IT">
            {h.alerts?.email ? <Chip status="ok" label="On" /> : <span className="text-sm text-slate-500">Off: in-app only (System Console → Settings)</span>}
          </Fact>
          <Fact icon={KeyRound} label="Encryption key">
            <Chip status={{ ok: 'ok', wrong_key: 'down' }[key.status] || (key.message ? 'degraded' : 'unknown')}
              label={{ ok: 'Right key', wrong_key: 'Wrong key', old_key_missing: 'An old key is missing', secret_key: 'SECRET_KEY changed' }[key.status] || 'Not checked'} />
            {key.message && <p className="text-xs text-red-700 mt-1" data-testid="health-encryption-message">{key.message}</p>}
          </Fact>
          <Fact icon={ShieldCheck} label="Virus scan of uploads">
            {h.malware_scan?.enabled
              ? <Chip status={h.malware_scan.state === 'up' ? 'ok' : 'degraded'}
                  label={h.malware_scan.state === 'up' ? 'Working' : 'Not answering: new files are held'} />
              : <span className="text-sm text-slate-500" data-testid="health-scan-off">Off: files are not scanned (System Console → Settings)</span>}
          </Fact>
          <Fact icon={Bug} label="Server errors, last 24 h">
            <Chip status={h.counts?.server_errors_24h ? 'degraded' : 'ok'} label={String(h.counts?.server_errors_24h ?? 0)} />
          </Fact>
          {h.audit_log && h.audit_log.status !== 'na' && (
            <Fact icon={Lock} label="Audit log">
              <Chip status={h.audit_log.protected ? 'ok' : 'degraded'} label={h.audit_log.protected ? 'Append-only for the app' : 'Not protected by the database'} />
              <p className="text-xs text-slate-500 mt-1" data-testid="health-audit-log">{h.audit_log.message}</p>
            </Fact>
          )}
          {h.webhooks && (
            <Fact icon={Webhook} label="Webhook dead letters">
              <Chip status={h.webhooks.dead_letters ? 'degraded' : 'ok'} label={String(h.webhooks.dead_letters ?? 0)} />
            </Fact>
          )}
        </div>
      </div>

      <BackupCard b={h.backup} />
      <PitrCard p={h.pitr} />

      <div className="card p-4">
        <h3 className="text-sm font-semibold text-slate-700 mb-2 flex items-center gap-1.5"><Clock size={15} aria-hidden="true" /> Jobs</h3>
        {(h.jobs || []).length === 0 ? (
          <p className="text-sm text-slate-500">No scheduled job has reported yet.</p>
        ) : (
          <ul className="divide-y divide-slate-100" data-testid="health-jobs">
            {h.jobs.map((j) => (
              <li key={j.name} className="py-2 flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-3" data-testid={`health-job-${j.name}`}>
                <span className="font-medium text-slate-900 sm:w-48 break-words">{j.name}</span>
                <span>{j.running ? <Chip status="unknown" label="Running" /> : j.last_ok === false ? <Chip status="down" label="Failed" /> : j.last_ok ? <Chip status="ok" /> : <Chip status="unknown" />}</span>
                <span className="text-xs text-slate-500 sm:flex-1">
                  Last run {when(j.last_finish || j.last_start)}{j.duration_s != null ? ` · ${j.duration_s} s` : ''} · {plural(j.runs, 'run')}, {j.failures} failed
                  {j.last_error && <span className="block text-red-600 break-words">Error ({when(j.last_error_at)}): {j.last_error}</span>}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="card p-4">
        <h3 className="text-sm font-semibold text-slate-700 mb-2 flex items-center gap-1.5"><Bug size={15} aria-hidden="true" /> Recent Server Errors</h3>
        {errs.recent.length === 0 ? (
          <p className="text-sm text-slate-500">None recorded.</p>
        ) : (
          <ul className="divide-y divide-slate-100 text-sm" data-testid="health-errors">
            {errs.recent.map((e) => (
              <li key={`${e.request_id}-${e.at}`} className="py-2 flex flex-col sm:flex-row sm:gap-3">
                <span className="text-xs text-slate-500 sm:w-44">{when(e.at)}</span>
                <span className="font-mono text-xs [overflow-wrap:anywhere] sm:flex-1 min-w-0">{e.path}</span>
                <span className="text-xs text-slate-600 [overflow-wrap:anywhere]">{e.error} · reference {e.request_id}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

export default function SystemHealth() {
  const q = useQuery({
    queryKey: ['health-details'],
    queryFn: () => api.get('/api/health/details').then((r) => r.data),
    refetchInterval: 60_000,
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the system health" testId="health-load-error" />
  return <SystemHealthView h={q.data} onRefresh={q.refetch} fetching={q.isFetching} />
}
