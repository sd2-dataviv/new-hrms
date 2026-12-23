// 57: the Settings tab's shared pieces: a card per server (loads on its own), a key field that never shows the key
import { useQuery } from '@tanstack/react-query'
import sys from '../../services/systemApi'
import LoadError from '../../components/LoadError'
import { FieldError } from '../../components/journeyCommon'

export const settingsKey = (k) => ['sys', 'settings', k]
export const useSetting = (k, path = k) => useQuery({
  queryKey: settingsKey(k),
  queryFn: () => sys.get(`/api/system/settings/${path}`).then((r) => r.data),
  refetchOnWindowFocus: false,
})

// The API refuses the root's own sign-in password as a key (422, words only): the label it names, to show on that field
const OWN = /^That is your own sign-in password, not the (.+?)\./
export function ownPassword(err, fields) {
  const d = err?.response?.data?.detail
  const m = typeof d === 'string' && OWN.exec(d)
  if (!m) return null
  const field = fields[m[1]] || Object.values(fields)[0]
  return field ? { [field]: d } : null
}

function Skeleton() {
  return (
    <div className="space-y-2" aria-hidden="true" data-testid="set-skeleton">
      {['w-2/3', 'w-1/2', 'w-5/6'].map((w) => <div key={w} className={`h-3.5 animate-pulse rounded bg-slate-100 motion-reduce:animate-none ${w}`} />)}
    </div>
  )
}

// One server's section: its heading and state, then its form once loaded (children(data)); fields and buttons 44 px on phones
export function SettingsCard({ id, icon: Icon, title, text, status, q, fallback, children }) {
  return (
    <section id={`set-${id}`} tabIndex={-1} aria-labelledby={`set-${id}-h`} aria-busy={q.isLoading || undefined} data-testid={`set-${id}`}
      className="card min-w-0 scroll-mt-4 space-y-4 p-4 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 sm:p-5 [&_:is(.btn,.btn-primary,.btn-secondary,.input)]:min-h-11 sm:[&_:is(.btn,.btn-primary,.btn-secondary,.input)]:min-h-0">
      <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-700"><Icon size={18} aria-hidden="true" /></span>
        <div className="min-w-0 flex-1 basis-48">
          <h2 id={`set-${id}-h`} className="font-semibold text-slate-900">{title}</h2>
          {text && <p className="text-sm text-slate-500">{text}</p>}
        </div>
        {q.data && status && <div className="flex flex-wrap items-center gap-1.5" data-testid={`set-${id}-status`}>{status}</div>}
      </div>
      {q.isLoading ? <Skeleton /> : !q.data ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={fallback} compact testId={`set-${id}-load-error`} />
      ) : children(q.data)}
    </section>
  )
}

// Where a value comes from: set here, or the server's .env
export function Source({ s, testid }) {
  return s === 'app'
    ? <span className="chip bg-brand-50 text-brand-700" data-testid={testid}>Set Here</span>
    : <span className="chip bg-slate-100 text-slate-700" data-testid={testid}>From .env</span>
}

/* A key or password: never shown, only "Saved (…1234)" or "Not set"; empty keeps the saved one. onClear: a way to remove it */
export function SecretInput({ id, label, saved, hint, value, onChange, err, testid, maxLength = 300, clearing, onClear, keepText = 'Leave empty to keep it' }) {
  const state = clearing ? 'Removed when you save' : saved ? `Saved${hint && hint !== 'set' ? ` (${hint})` : ''}` : 'Not set'
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-2">
        <label className="label" htmlFor={id}>{label}</label>
        <span id={`${id}-state`} className={`mb-1.5 text-xs ${saved && !clearing ? 'text-emerald-700' : 'text-slate-500'}`} data-testid={`${testid}-state`}>{state}</span>
      </div>
      <input id={id} type="password" autoComplete="new-password" spellCheck={false} className="input font-mono min-h-11 sm:min-h-0" maxLength={maxLength}
        value={value} onChange={(e) => onChange(e.target.value)} disabled={clearing} placeholder={saved && !clearing ? keepText : ''}
        aria-invalid={err ? true : undefined} aria-describedby={[`${id}-state`, err && `${id}-error`].filter(Boolean).join(' ')} data-testid={testid} />
      {onClear && saved && (
        <button type="button" className="mt-1 min-h-11 text-xs font-medium text-brand-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 sm:min-h-0"
          aria-pressed={!!clearing} onClick={onClear} data-testid={`${testid}-clear`}>{clearing ? 'Keep the Saved Key' : 'Remove the Saved Key'}</button>
      )}
      <FieldError id={`${id}-error`} text={err} />
    </div>
  )
}

// The answer of a test (a message, an e-mail, the AI): read out when it comes
export function TestResult({ r, testid }) {
  return (
    <p role="status" className={`min-w-0 text-sm [overflow-wrap:anywhere] ${!r ? 'sr-only' : r.ok ? 'text-emerald-700' : 'text-red-700'}`} data-testid={testid}>
      {r?.text || ''}
    </p>
  )
}

// Scroll a card into view and move the focus to it (the jump links, the Overview's issue links)
export function jumpTo(id, focus = true) {
  const el = document.getElementById(`set-${id}`)
  if (!el) return
  el.scrollIntoView({ block: 'start' })
  if (focus) el.focus({ preventScroll: true })
}
