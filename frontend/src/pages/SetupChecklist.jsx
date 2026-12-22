// 53 S3: HR's first-run checklist (the page) and its card on the HR Dashboard
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowRight, Building2, Calculator, CalendarClock, CalendarDays, Cctv, ChevronDown, Landmark, ListChecks, MapPin,
  PartyPopper, Sparkles, UserCheck, Users,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { ProgressBar } from '../components/journeyCommon'
import { useConfirm } from '../components/hiringCommon'

const KEY = ['setup-checklist']
const ICONS = {
  sites: MapPin, departments: Building2, holidays: PartyPopper, leave_types: CalendarDays, shifts: CalendarClock,
  managers: UserCheck, people: Users, salary: Calculator, statutory: Landmark, cameras: Cctv,
}
const pctOf = (d) => (d?.total ? (100 * d.done) / d.total : 0)

// 403 (not HR) and 404 (no company yet) will not change by asking again
export function useSetupChecklist() {
  return useQuery({
    queryKey: KEY, staleTime: 60_000,
    queryFn: () => api.get('/api/setup-checklist').then((r) => r.data),
    retry: (n, e) => ![403, 404].includes(e?.response?.status) && n < 2,
  })
}

function useSetupWrite(url) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body) => api.post(url, body).then((r) => r.data),
    onSuccess: (data) => qc.setQueryData(KEY, data),
    onError: (e) => toast.error(errorText(e, 'Could not save. Please try again.')),
  })
}

function StatusChip({ item }) {
  const [label, tone] = !item.done ? ['To Do', 'bg-amber-50 text-amber-800 ring-amber-600/20']
    : item.marked ? ['Marked Done', 'bg-slate-100 text-slate-700'] : ['Done', 'bg-emerald-50 text-emerald-700 ring-emerald-600/15']
  return <span className={`chip ${tone}`} data-testid={`setup-status-${item.key}`}>{label}</span>
}

function ItemCard({ item, onMark, saving }) {
  const Icon = ICONS[item.key] || ListChecks
  const titleId = `setup-title-${item.key}`
  return (
    <li className="card p-4 flex flex-col gap-3 sm:flex-row sm:items-center" data-testid={`setup-item-${item.key}`}>
      <div className="flex min-w-0 flex-1 items-start gap-3">
        <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-[10px] ${item.done ? 'bg-emerald-50 text-emerald-600' : 'bg-brand-50 text-brand-600'}`}>
          <Icon size={20} aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 id={titleId} className="text-sm font-semibold text-slate-900 [overflow-wrap:anywhere]">{item.title}</h3>
            <StatusChip item={item} />
            {item.count > 0 && <span className="text-xs text-slate-500 tabular-nums">{item.count} added</span>}
          </div>
          <p className="mt-0.5 text-sm text-slate-600 text-pretty">{item.text}</p>
        </div>
      </div>
      <div className="flex flex-wrap gap-2 sm:shrink-0 sm:justify-end">
        <Link to={item.path} className="btn-secondary min-h-11 sm:min-h-0" aria-describedby={titleId} data-testid={`setup-open-${item.key}`}>
          Open <ArrowRight size={15} className="rtl:rotate-180" aria-hidden="true" />
        </Link>
        {!item.done && (
          <button type="button" className={`${item.manual ? 'btn-primary' : 'btn-secondary'} min-h-11 sm:min-h-0`} disabled={saving}
            aria-describedby={titleId} onClick={() => onMark(item, true)} data-testid={`setup-mark-${item.key}`}>
            {saving ? 'Saving…' : 'Mark as Done'}
          </button>
        )}
        {item.marked && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={saving} aria-describedby={titleId}
            onClick={() => onMark(item, false)} data-testid={`setup-undo-${item.key}`}>
            {saving ? 'Saving…' : 'Undo'}
          </button>
        )}
      </div>
    </li>
  )
}

function Head({ company }) {
  return (
    <div>
      <h1 className="page-title">Set Up Your Company</h1>
      <p className="page-subtitle">
        A few things to set up{company?.name ? <> for <bdi className="font-medium text-slate-700">{company.name}</bdi></> : null} so
        attendance, leave and pay work from day one.
      </p>
    </div>
  )
}

export default function SetupChecklist() {
  const q = useSetupChecklist()
  const mark = useSetupWrite('/api/setup-checklist/mark')
  const show = useSetupWrite('/api/setup-checklist/hide')
  const [said, setSaid] = useState('')
  const progressRef = useRef(null)

  if (q.isLoading) {
    return (
      <div className="space-y-5" aria-busy="true" data-testid="setup-loading">
        <Head />
        <div className="card h-24 animate-pulse bg-slate-50" />
        {[1, 2, 3].map((n) => <div key={n} className="card h-20 animate-pulse bg-slate-50" />)}
      </div>
    )
  }
  if (q.isError) {
    return (
      <div className="space-y-5">
        <Head />
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the setup list" testId="setup-error" />
      </div>
    )
  }

  const d = q.data
  const items = d.items || []
  const todo = items.filter((i) => !i.done)
  const done = items.filter((i) => i.done)
  // the button the person pressed leaves the list: say what happened and keep focus on the page
  const onMark = (item, value) => mark.mutate({ key: item.key, done: value }, {
    onSuccess: (r) => {
      setSaid(`${item.title} ${value ? 'marked as done' : 'is back on the list'}. ${r.done} of ${r.total} done.`)
      progressRef.current?.focus()
    },
  })
  const savingKey = mark.isPending ? mark.variables?.key : null

  return (
    <div className="space-y-5 max-w-4xl" data-testid="setup-page">
      <Head company={d.company} />

      <section ref={progressRef} tabIndex={-1} aria-labelledby="setup-count" data-testid="setup-progress"
        className="card p-5 space-y-3 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="setup-count" className="text-sm font-semibold text-slate-900" data-testid="setup-count">{d.done} of {d.total} done</h2>
          {d.hidden && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={show.isPending}
              onClick={() => show.mutate({ hidden: false }, { onSuccess: () => toast.success('The setup list is back on the Dashboard') })}
              data-testid="setup-show">
              {show.isPending ? 'Saving…' : 'Show on Dashboard'}
            </button>
          )}
        </div>
        <ProgressBar value={pctOf(d)} label="Setup progress" testid="setup-bar" />
        {d.hidden && <p className="text-xs text-slate-500" data-testid="setup-hidden-note">Hidden from the Dashboard. This page stays under Settings.</p>}
      </section>
      <p role="status" className="sr-only">{said}</p>

      {todo.length ? (
        <section aria-labelledby="setup-todo-title" className="space-y-3">
          <h2 id="setup-todo-title" className="text-sm font-semibold text-slate-900">To Do ({todo.length})</h2>
          <ul className="space-y-3" data-testid="setup-todo">
            {todo.map((i) => <ItemCard key={i.key} item={i} onMark={onMark} saving={savingKey === i.key} />)}
          </ul>
        </section>
      ) : (
        <div className="card">
          <EmptyState icon={Sparkles} title="All Set" testid="setup-all-set"
            text="Everything on the list is done. You can change any of it later from the same pages."
            action={<Link to="/dashboard" className="btn-primary">Go to Dashboard</Link>} />
        </div>
      )}

      {done.length > 0 && (
        <details className="group" data-testid="setup-done">
          <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-lg px-1 text-sm font-semibold text-slate-900 hover:text-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 [&::-webkit-details-marker]:hidden">
            <ChevronDown size={16} className="text-slate-500 transition-transform -rotate-90 rtl:rotate-90 group-open:rotate-0" aria-hidden="true" />
            Done ({done.length})
          </summary>
          <ul className="mt-2 space-y-3">
            {done.map((i) => <ItemCard key={i.key} item={i} onMark={onMark} saving={savingKey === i.key} />)}
          </ul>
        </details>
      )}
    </div>
  )
}

/* The HR Dashboard's card: shown until everything is done or HR hides it */
export function SetupChecklistCard() {
  const { data: d } = useSetupChecklist()
  const hide = useSetupWrite('/api/setup-checklist/hide')
  const [ask, dialog] = useConfirm()
  if (!d || d.hidden || !d.total || d.done >= d.total) return dialog || null
  const next = (d.items || []).filter((i) => !i.done).slice(0, 3)
  const onHide = async () => {
    const yes = await ask({ title: 'Hide the Setup List?', text: 'You can open it again from Settings.', confirmLabel: 'Hide', testid: 'setup-hide-confirm' })
    if (yes) hide.mutate({ hidden: true }, { onSuccess: () => toast.success('Hidden. Open it again from Settings → Company Setup.') })
  }
  return (
    <section className="card p-5 space-y-3" aria-labelledby="setup-card-title" data-testid="setup-card">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="setup-card-title" className="text-sm font-semibold text-slate-900">
            Set Up Your Company <span className="font-normal text-slate-500" data-testid="setup-card-count">· {d.done} of {d.total}</span>
          </h2>
          <p className="mt-0.5 text-sm text-slate-600">A few steps so attendance, leave and pay work from day one.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/setup-checklist" className="btn-secondary min-h-11 sm:min-h-0" data-testid="setup-see-all">See All</Link>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onHide} disabled={hide.isPending} data-testid="setup-hide">
            {hide.isPending ? 'Hiding…' : 'Hide'}
          </button>
        </div>
      </div>
      <ProgressBar value={pctOf(d)} label="Setup progress" testid="setup-card-bar" />
      <ul className="divide-y divide-slate-100">
        {next.map((i) => {
          const Icon = ICONS[i.key] || ListChecks
          return (
            <li key={i.key} className="flex items-center gap-3 py-2.5" data-testid={`setup-card-item-${i.key}`}>
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-600"><Icon size={16} aria-hidden="true" /></span>
              <span className="min-w-0 flex-1">
                <span id={`setup-card-title-${i.key}`} className="block text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">{i.title}</span>
                <span className="block text-xs text-slate-500 truncate" title={i.text}>{i.text}</span>
              </span>
              <Link to={i.path} className="btn-secondary shrink-0 px-3 min-h-11 sm:min-h-0" aria-describedby={`setup-card-title-${i.key}`}
                data-testid={`setup-card-open-${i.key}`}>Open</Link>
            </li>
          )
        })}
      </ul>
      {dialog}
    </section>
  )
}
