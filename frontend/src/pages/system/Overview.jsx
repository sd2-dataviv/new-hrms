import { useId, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight, Building2, Camera, CheckCircle2, ClipboardList, Fingerprint, Gauge, Loader2, MapPin, RefreshCw, SlidersHorizontal, UserCog, Users,
} from 'lucide-react'
import sys from '../../services/systemApi'
import EmptyState from '../../components/EmptyState'
import LoadError from '../../components/LoadError'
import { ProgressBar } from '../../components/journeyCommon'
import { Fact, SystemHealthView } from '../../components/SystemHealth'
import { LIMITS, LIMIT_TONE, SkeletonRows, Status, presetLabel, useProfileCatalog, when } from '../../components/system/sysCommon'

// 55 D: the root's first screen: each company's state, what needs attention (most serious first) and the server's health

const LEVEL = { high: ['High', 'bg-red-50 text-red-700', 0], medium: ['Medium', 'bg-amber-50 text-amber-800', 1], low: ['Low', 'bg-slate-100 text-slate-600', 2] }
const rank = (i) => LEVEL[i.level]?.[2] ?? 3
const issueKey = (i) => `${i.code}-${i.company_id ?? 'sys'}`
const SHOWN = 10
// 57: an install issue opens its card on the Settings tab
const CARD = { face_down: 'face', backup_failed: 'backup', backup_stale: 'backup', backup_none: 'backup', scan_down: 'scanner', alerts_off: 'alerts' }
const issueLink = (i) => `?tab=${i.tab}${i.tab === 'settings' && CARD[i.code] ? `&card=${CARD[i.code]}` : ''}`

function Count({ label, n, tone, testid }) {
  return (
    <div className="rounded-lg border border-slate-200 px-3 py-2" data-testid={testid}>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className={`text-2xl font-semibold tabular-nums ${n ? tone : 'text-slate-400'}`}>{n ?? 0}</dd>
    </div>
  )
}

function Summary({ c }) {
  const issues = (c.issues_high || 0) + (c.issues_medium || 0) + (c.issues_low || 0)
  return (
    <div className="grid gap-3 lg:grid-cols-[3fr_2fr]" data-testid="ov-summary">
      <section className="card p-4" aria-labelledby="ov-sum-co">
        <h2 id="ov-sum-co" className="mb-3 text-sm font-semibold text-slate-900">Companies by Status <span className="font-normal text-slate-500">({c.companies ?? 0})</span></h2>
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Count label="Good" n={c.good} tone="text-emerald-700" testid="ov-count-good" />
          <Count label="Needs Attention" n={c.attention} tone="text-amber-800" testid="ov-count-attention" />
          <Count label="Not Set Up" n={c.not_set_up} tone="text-brand-700" testid="ov-count-not_set_up" />
          <Count label="Turned Off" n={c.off} tone="text-slate-700" testid="ov-count-off" />
        </dl>
      </section>
      <section className="card p-4" aria-labelledby="ov-sum-is">
        <h2 id="ov-sum-is" className="mb-3 text-sm font-semibold text-slate-900">Issues by Level <span className="font-normal text-slate-500">({issues})</span></h2>
        <dl className="grid grid-cols-3 gap-2">
          <Count label="High" n={c.issues_high} tone="text-red-700" testid="ov-count-high" />
          <Count label="Medium" n={c.issues_medium} tone="text-amber-800" testid="ov-count-medium" />
          <Count label="Low" n={c.issues_low} tone="text-slate-700" testid="ov-count-low" />
        </dl>
      </section>
    </div>
  )
}

// Who fixes it: a console tab (link), HR in the HR app (chip), or the server (the health panel below)
function IssueRow({ i, tabLabel, onSeeHealth }) {
  const textId = useId()
  const key = issueKey(i)
  const [label, tone] = LEVEL[i.level] || [i.level, 'bg-slate-100 text-slate-600']
  const tab = i.who === 'root' && tabLabel(i.tab)
  let action = null
  if (i.who === 'hr') {
    action = <span className="chip bg-slate-100 text-slate-700" title="HR does this in the HR app" data-testid={`ov-forhr-${key}`}><Users size={12} aria-hidden="true" /> For HR</span>
  } else if (tab) {
    action = (
      <Link to={issueLink(i)} className="btn-secondary min-h-11 sm:min-h-9" aria-describedby={textId} data-testid={`ov-open-${key}`}>
        Open {tab} <ArrowRight size={14} className="rtl:rotate-180" aria-hidden="true" /></Link>
    )
  } else if (i.company_id == null) {
    action = (
      <button type="button" className="btn-secondary min-h-11 sm:min-h-9" onClick={onSeeHealth} aria-describedby={textId} data-testid={`ov-see-health-${key}`}>
        See System Health</button>
    )
  }
  return (
    <li className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:gap-3" data-testid={`ov-issue-${key}`}>
      <div className="flex min-w-0 flex-1 items-start gap-2.5">
        <span className={`chip w-16 shrink-0 justify-center ${tone}`}>{label}</span>
        <div className="min-w-0">
          <p id={textId} className="text-sm text-slate-900 [overflow-wrap:anywhere]">{i.text}</p>
          <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{i.company_id == null ? 'System' : <bdi>{i.company}</bdi>}</p>
        </div>
      </div>
      {action && <div className="shrink-0 ps-[4.625rem] sm:ps-0">{action}</div>}
    </li>
  )
}

function Issues({ issues, tabLabel, onSeeHealth }) {
  const [all, setAll] = useState(false)
  const list = [...issues].sort((a, b) => rank(a) - rank(b))
  const shown = all ? list : list.slice(0, SHOWN)
  return (
    <section className="card p-4" aria-labelledby="ov-issues-h" data-testid="ov-issues">
      <h2 id="ov-issues-h" className="text-sm font-semibold text-slate-900">Needs Attention{list.length > 0 && <span className="font-normal text-slate-500"> ({list.length})</span>}</h2>
      {list.length === 0 ? (
        <EmptyState icon={CheckCircle2} title="Nothing Needs Attention" text="Every company and the server look fine." compact testid="ov-issues-empty" />
      ) : (
        <>
          <ul className="mt-1 divide-y divide-slate-100">
            {shown.map((i, n) => <IssueRow key={`${issueKey(i)}-${n}`} i={i} tabLabel={tabLabel} onSeeHealth={onSeeHealth} />)}
          </ul>
          {list.length > SHOWN && (
            <button type="button" className="btn-secondary mt-2 min-h-11 sm:min-h-9" aria-expanded={all} onClick={() => setAll(!all)} data-testid="ov-issues-more">
              {all ? 'Show Fewer' : `Show All ${list.length} Issues`}</button>
          )}
        </>
      )}
    </section>
  )
}

const note = (n, text) => (n ? <p className="text-xs text-amber-800">{n} {text}</p> : null)

// 56 C: one limit the root set: "Employees 45 / 50", its state in words and a bar (colour is not the only sign)
function LimitRow({ label, u, testid }) {
  const [word, tone, bar] = LIMIT_TONE[u.state] || ['', 'text-slate-900', 'bg-brand-500']
  const pct = Math.min(100, Math.round(((u.used || 0) / u.limit) * 100))
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1" data-testid={testid}>
      <span className="text-slate-700">{label}</span>
      <span className={`tabular-nums ${tone}`}>{u.used ?? 0} / {u.limit}{word && <span className="ms-1.5 text-xs font-medium">· {word}</span>}</span>
      <span className="col-span-2 block h-1.5 overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
        <span className={`block h-full rounded-full ${bar}`} style={{ width: `${pct}%` }} /></span>
    </li>
  )
}

function CompanyCard({ c, presetName }) {
  const off = c.status === 'off'
  const ck = c.checklist || {}
  const cam = c.cameras || {}
  const ad = c.admins || {}
  const sub = [c.country_name || c.country, c.is_default && 'Default', c.preset && presetName(c.preset)].filter(Boolean).join(' · ')
  const limited = LIMITS.filter(({ key }) => c.limits?.[key]?.limit)
  return (
    <article className={`card flex flex-col gap-3 p-4 ${off ? 'is-off' : ''}`} aria-labelledby={`ov-co-${c.id}`} data-testid={`ov-company-${c.id}`}>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h3 id={`ov-co-${c.id}`} className="font-semibold text-slate-900 [overflow-wrap:anywhere]"><bdi>{c.name}</bdi></h3>
          {sub && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{sub}</p>}
        </div>
        <Status s={c.status} testid={`ov-company-status-${c.id}`} />
      </div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-3">
        <Fact icon={SlidersHorizontal} label="Setup">
          {c.setup_done ? <span className="text-emerald-700">Done</span> : <span>Not Done</span>}
          {!c.setup_done && !off && (
            <Link to={`?tab=companies&setup=${c.id}`} className="flex min-h-11 items-center font-medium text-brand-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 sm:min-h-0"
              data-testid={`ov-company-setup-${c.id}`}>Complete Setup</Link>
          )}
        </Fact>
        <Fact icon={ClipboardList} label="HR Checklist">
          {ck.total ? (
            <div data-testid={`ov-company-checklist-${c.id}`}>
              <p>{ck.done ?? 0} of {ck.total}{ck.hidden && <span className="text-xs text-slate-500"> · hidden by HR</span>}</p>
              <ProgressBar value={((ck.done || 0) / ck.total) * 100} label={`HR checklist of ${c.name}`} />
            </div>
          ) : <span className="text-slate-500">Nothing to do</span>}
        </Fact>
        <Fact icon={Users} label="People">{c.people ?? 0}</Fact>
        <Fact icon={MapPin} label="Sites">{c.sites ?? 0}</Fact>
        <Fact icon={Fingerprint} label="Punches, Last 24 h">
          {c.punches_24h ?? 0}
          <p className="text-xs text-slate-500">Last {c.last_punch_at ? when(c.last_punch_at) : 'never'}</p>
        </Fact>
        <Fact icon={Camera} label="Cameras">
          {cam.total ? `${cam.working ?? 0} of ${cam.total} working` : <span className="text-slate-500">None</span>}
          {note(cam.trouble, 'with trouble')}
        </Fact>
        <div className="col-span-2">
          <Fact icon={UserCog} label="Admins (HR Heads)">
            {ad.total ? ad.total : <span className="text-amber-800">None</span>}
            {note(ad.invite_pending, ad.invite_pending === 1 ? 'invite pending' : 'invites pending')}
            {note(ad.link_expired, ad.link_expired === 1 ? 'invite link expired' : 'invite links expired')}
            {note(ad.no_two_step, 'without two-step sign-in')}
          </Fact>
        </div>
        {limited.length > 0 && (
          <div className="col-span-2" data-testid={`ov-limits-${c.id}`}>
            <Fact icon={Gauge} label="Limits" wide>
              <ul className="mt-1 space-y-2">
                {limited.map(({ key, short }) => <LimitRow key={key} label={short} u={c.limits[key]} testid={`ov-limit-${c.id}-${key}`} />)}
              </ul>
            </Fact>
          </div>
        )}
      </div>
    </article>
  )
}

export default function Overview({ tabs }) {
  const q = useQuery({
    queryKey: ['sys', 'overview'],
    queryFn: () => sys.get('/api/system/overview').then((r) => r.data),
    refetchOnMount: 'always', refetchOnWindowFocus: false,
  })
  const { data: cat } = useProfileCatalog()
  const health = useRef(null)
  const d = q.data
  const tabLabel = (k) => tabs.find(([x]) => x === k)?.[1]
  const companies = d?.companies || []
  return (
    <section className="space-y-4" data-testid="sys-overview">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="page-title">Overview</h1>
            {d?.status && <Status s={d.status} testid="ov-status" />}
          </div>
          <p className="page-subtitle" role="status">{d ? `Every company and the server, checked ${when(d.time)}.` : q.isLoading ? 'Checking every company and the server…' : ''}</p>
        </div>
        <button type="button" className="btn-secondary min-h-11" onClick={() => q.refetch()} disabled={q.isFetching} data-testid="ov-refresh">
          {q.isFetching ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <RefreshCw size={15} aria-hidden="true" />}
          {q.isFetching ? 'Refreshing…' : 'Refresh'}</button>
      </div>

      {q.isLoading ? (
        <div className="card overflow-hidden"><table className="w-full" aria-hidden="true"><tbody><SkeletonRows cols={4} rows={5} /></tbody></table></div>
      ) : !d ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the overview" testId="ov-error" />
      ) : (
        <>
          {q.isError && <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not refresh the overview" compact testId="ov-error" />}
          <Summary c={d.counts || {}} />
          <Issues issues={d.issues || []} tabLabel={tabLabel} onSeeHealth={() => { health.current?.scrollIntoView({ block: 'start' }); health.current?.focus({ preventScroll: true }) }} />
          <section className="space-y-3" aria-labelledby="ov-companies-h">
            <h2 id="ov-companies-h" className="text-sm font-semibold text-slate-900">Companies</h2>
            {companies.length === 0 ? (
              <div className="card">
                <EmptyState icon={Building2} title="No Companies Yet" text="Add the first company: its country sets the currency and payroll rules." compact testid="ov-companies-empty"
                  action={<Link to="?tab=companies" className="btn-primary min-h-11">Open Companies</Link>} />
              </div>
            ) : (
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="ov-companies">
                {companies.map((c) => <CompanyCard key={c.id} c={c} presetName={(k) => presetLabel(cat, k)} />)}
              </div>
            )}
          </section>
          {d.health && (
            <section ref={health} tabIndex={-1} aria-label="System Health" data-testid="ov-health"
              className="rounded-[14px] focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40">
              <SystemHealthView h={d.health} />
            </section>
          )}
        </>
      )}
    </section>
  )
}
