import { useEffect, useRef, useState } from 'react'
import { Eye, EyeOff, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import { errorText } from '../services/errors'

const SHOW_SECONDS = 60

/* §66 phase 6: an ID or account number shown masked ("••••1234"). Show asks the server for the full value (each
 * Show is logged there) and masks it again after a minute. `onReveal` returns a promise of the full value. */
export default function RevealField({ value, canReveal = false, onReveal, label, testid, className = '' }) {
  const [full, setFull] = useState(null)
  const [busy, setBusy] = useState(false)
  const timer = useRef(null)
  useEffect(() => () => clearTimeout(timer.current), [])
  useEffect(() => { setFull(null) }, [value])
  if (!value) return <span className={className}>—</span>
  const hide = () => { clearTimeout(timer.current); setFull(null) }
  const show = async () => {
    setBusy(true)
    try {
      const v = await onReveal()
      setFull(v || null)
      clearTimeout(timer.current)
      timer.current = setTimeout(() => setFull(null), SHOW_SECONDS * 1000)
    } catch (e) {
      toast.error(errorText(e, 'Could not show the full number'))
    } finally {
      setBusy(false)
    }
  }
  const verb = full ? 'Hide' : 'Show'
  return (
    <span className={`inline-flex max-w-full items-center gap-1 ${className}`}>
      <span className="min-w-0 font-mono [overflow-wrap:anywhere]" dir="ltr" data-testid={testid}>{full ?? value}</span>
      {canReveal && (
        <button type="button" className="btn-icon text-slate-500 hover:bg-slate-100 hover:text-slate-800" onClick={full ? hide : show}
          disabled={busy} aria-label={`${verb} ${label}`} title={full ? `Hide ${label}` : `Show ${label} (logged)`}
          aria-pressed={!!full} data-testid={testid ? `${testid}-show` : undefined}>
          {busy ? <Loader2 size={14} className="animate-spin" aria-hidden="true" />
            : full ? <EyeOff size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />}
        </button>
      )}
    </span>
  )
}
