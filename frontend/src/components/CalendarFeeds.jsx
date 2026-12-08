import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarDays, Copy, ExternalLink, Link2, Loader2, CircleStop, X, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { FormError } from './expenseCommon'
import LoadingSpinner from './LoadingSpinner'
import EmptyState from './EmptyState'

/* Roadmap 28 P: my calendar links (mine, my team, holidays) for Google, Outlook or Apple Calendar */

// The server sends UTC times without a zone
const when = (s) => {
  if (!s) return ''
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString()
}

async function copyText(text) {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text)
    else {
      const t = document.createElement('textarea')
      t.value = text
      document.body.appendChild(t)
      t.select()
      document.execCommand('copy')
      t.remove()
    }
    toast.success('Copied')
  } catch { toast.error('Could not copy: select it and copy by hand') }
}

function NewLink({ feed, link, onDone }) {
  const id = `cal-url-${feed.kind}`
  const google = `https://calendar.google.com/calendar/r?cid=${encodeURIComponent(link.webcal)}`
  const outlook = `https://outlook.live.com/calendar/0/addfromweb?url=${encodeURIComponent(link.url)}&name=${encodeURIComponent(feed.label)}`
  return (
    <div className="mt-2 rounded-lg border border-amber-300 bg-amber-50 p-3 space-y-2" data-testid={`cal-link-${feed.kind}`}>
      <p className="text-sm font-semibold text-amber-900 flex items-center gap-1">
        <AlertTriangle size={15} className="shrink-0" aria-hidden="true" /> Copy it now: it won't be shown again.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor={id} className="sr-only">{`Calendar link: ${feed.label}`}</label>
        <input id={id} readOnly value={link.url} dir="ltr" onFocus={(e) => e.target.select()}
          className="input flex-1 min-w-0 font-mono text-xs bg-white" data-testid={`cal-url-${feed.kind}`} />
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" onClick={() => copyText(link.url)}>
          <Copy size={13} aria-hidden="true" /> Copy
        </button>
      </div>
      <div className="flex flex-wrap gap-2">
        <a className="btn-secondary min-h-11 sm:min-h-0 text-xs" href={google} target="_blank" rel="noopener noreferrer">
          <ExternalLink size={13} aria-hidden="true" /> Add to Google Calendar
        </a>
        <a className="btn-secondary min-h-11 sm:min-h-0 text-xs" href={outlook} target="_blank" rel="noopener noreferrer">
          <ExternalLink size={13} aria-hidden="true" /> Add to Outlook
        </a>
        <a className="btn-secondary min-h-11 sm:min-h-0 text-xs" href={link.webcal}>
          <CalendarDays size={13} aria-hidden="true" /> Open in Apple Calendar / Other
        </a>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" onClick={onDone}>
          <X size={13} aria-hidden="true" /> Done
        </button>
      </div>
    </div>
  )
}

function FeedRow({ feed }) {
  const qc = useQueryClient()
  const [link, setLink] = useState(null)
  const [error, setError] = useState('')
  const refresh = () => qc.invalidateQueries({ queryKey: ['calendar-feeds'] })
  const make = useMutation({
    mutationFn: () => api.post('/api/calendar-feeds', { kind: feed.kind }).then((r) => r.data),
    onSuccess: (r) => { setLink(r); setError(''); refresh() },
    onError: (e) => setError(errorText(e, 'Could not make the link')),
  })
  const stop = useMutation({
    mutationFn: () => api.delete(`/api/calendar-feeds/${feed.kind}`).then((r) => r.data),
    onSuccess: () => { setLink(null); setError(''); toast.success('The link has stopped working'); refresh() },
    onError: (e) => setError(errorText(e, 'Could not stop the link')),
  })
  const busy = make.isPending || stop.isPending
  return (
    <li className="py-3" data-testid={`cal-feed-${feed.kind}`}>
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{feed.label}</p>
          <p className="text-xs text-slate-500" data-testid={`cal-state-${feed.kind}`}>
            {feed.active ? <span className="font-medium text-green-700">Active</span> : 'Not set up'}
            {feed.active && ` · last used ${feed.last_used_at ? when(feed.last_used_at) : 'never'}`}
          </p>
        </div>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs" disabled={busy} onClick={() => make.mutate()}
          data-testid={`cal-make-${feed.kind}`}>
          {make.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Link2 size={13} aria-hidden="true" />}
          {feed.active ? 'New Link' : 'Get Link'}
        </button>
        {feed.active && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-xs text-red-700" disabled={busy} onClick={() => stop.mutate()}
            data-testid={`cal-stop-${feed.kind}`}>
            {stop.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <CircleStop size={13} aria-hidden="true" />} Stop
          </button>
        )}
      </div>
      {feed.active && !link && <p className="mt-1 text-xs text-slate-500">A new link makes the old link stop working.</p>}
      <FormError text={error} testid={`cal-error-${feed.kind}`} />
      {link && <NewLink feed={feed} link={link} onDone={() => setLink(null)} />}
    </li>
  )
}

export default function CalendarFeeds() {
  const q = useQuery({ queryKey: ['calendar-feeds'], queryFn: () => api.get('/api/calendar-feeds').then((r) => r.data) })
  const feeds = (q.data || []).filter((f) => f.available)
  return (
    <div className="card p-4" data-testid="calendar-feeds">
      <div className="flex items-start gap-3">
        <CalendarDays size={18} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
        <div className="min-w-0">
          <h2 className="font-medium text-slate-900">Calendar</h2>
          <p className="text-xs text-slate-500">
            Your calendar shows your leave as "On leave" (never the type or reason), holidays, the days your shift changes and your 1:1s.
            Anyone with the link can see it: keep it to yourself, or make a new one.
          </p>
        </div>
      </div>
      {q.isLoading ? <div className="mt-3"><LoadingSpinner size="sm" /></div>
        : q.isError ? <FormError text={errorText(q.error, 'Could not load your calendar links')} testid="cal-load-error" />
          : !feeds.length ? <EmptyState compact icon={CalendarDays} title="No Calendar Links" text="There is no calendar you can link here yet." />
          : (
            <ul className="mt-2 divide-y divide-slate-100">
              {feeds.map((f) => <FeedRow key={f.kind} feed={f} />)}
            </ul>
          )}
    </div>
  )
}
