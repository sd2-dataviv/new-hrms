// A list or page that could not load: the reason in plain words (with the server's
// reference for a 5xx), and a "Try again" that refetches without reloading the page.
import { AlertTriangle, Loader2, RotateCw } from 'lucide-react'
import { errorText, say } from '../services/errors'

export default function LoadError({ error, onRetry, fallback, retrying = false, compact = false, testId }) {
  // "Not found" / "not yours" will not change by trying again
  const final = [403, 404].includes(error?.response?.status)
  return (
    <div role="alert" data-testid={testId || 'load-error'}
      className={`card ${compact ? 'p-3' : 'p-5'} flex flex-wrap items-center gap-3 text-sm text-red-700 border-red-200 bg-red-50/60`}>
      <AlertTriangle size={16} className="shrink-0" aria-hidden="true" />
      <p className="flex-1 min-w-0 break-words">{errorText(error, fallback || say('err.load', 'Could not load this'))}</p>
      {onRetry && !final && (
        <button type="button" className="btn-secondary text-sm" onClick={() => onRetry()} disabled={retrying}>
          {retrying ? <Loader2 size={14} className="animate-spin" /> : <RotateCw size={14} />} {say('err.try_again', 'Try again')}
        </button>
      )}
    </div>
  )
}
