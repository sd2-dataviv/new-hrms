import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ScrollText, ArrowLeft, CheckCircle2, Loader2, CalendarDays } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, fmtDay, fmtWhen } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { useVaultRefresh, FileButton, PolicyVersion } from '../components/vaultCommon'
import { useAiRecord } from '../components/ai/AiProvider'   // plan G

/* Phase 14 D: one policy to read (everyone it is published for; HR sees any). The text keeps its line
 * breaks; the PDF, when HR attached one, opens in the viewer. A policy that needs an acknowledgement has a
 * bar at the bottom: tick "I have read it", then "I have read and accept this policy". */

export default function PolicyRead() {
  const { id } = useParams()
  const refresh = useVaultRefresh()
  const [read, setRead] = useState(false)
  const [checkErr, setCheckErr] = useState('')
  const [error, setError] = useState('')
  const checkRef = useRef(null)
  const q = useQuery({ queryKey: ['policy', id], queryFn: () => api.get(`/api/vault/policies/${id}`).then((r) => r.data) })
  const accept = useMutation({
    mutationFn: () => api.post(`/api/vault/policies/${id}/ack`).then((r) => r.data),
    onSuccess: () => { toast.success('Thank you. You accepted the policy.'); setError(''); refresh() },
    onError: (e) => { const r = splitErrors(e, [], 'Could not save your acceptance'); setError(r.text || r.toast); toast.error(r.toast) },
  })
  // plan G: a question asked from this page is about this policy
  useAiRecord(q.data ? { kind: 'policy', id, label: q.data.policy_name } : null)

  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    return (
      <div className="space-y-4 max-w-3xl" data-testid="policy-page">
        <Link to="/my-documents?tab=policies" className="inline-flex items-center gap-1.5 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0">
          <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> My Policies
        </Link>
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the policy" testId="policy-load-error" />
      </div>
    )
  }
  const p = q.data
  const submit = (e) => {
    e.preventDefault()
    if (!read) { setCheckErr('Tick "I have read it" first.'); checkRef.current?.focus(); return }
    setCheckErr('')
    accept.mutate()
  }

  return (
    <div className="space-y-4 max-w-3xl" data-testid="policy-page">
      <Link to="/my-documents?tab=policies" className="inline-flex items-center gap-1.5 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> My Policies
      </Link>
      <article className="card p-4 sm:p-6 space-y-4" aria-labelledby="policy-title">
        <header className="space-y-2">
          <h1 id="policy-title" className="page-title flex items-start gap-2 break-words">
            <ScrollText size={22} className="text-brand-600 mt-1 shrink-0" aria-hidden="true" /> <span className="min-w-0">{p.policy_name}</span>
          </h1>
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
            <PolicyVersion p={p} testid="policy-version" />
            {p.category && <span className="capitalize">{p.category}</span>}
            {p.effective_date && (
              <span className="inline-flex items-center gap-1"><CalendarDays size={12} aria-hidden="true" /> In force from {fmtDay(p.effective_date)}</span>
            )}
            {p.published_at && <span>Published {fmtDay(p.published_at)}</span>}
          </div>
        </header>
        {p.file && (
          <div className="flex flex-col sm:flex-row gap-2">
            <FileButton url={p.file.url} name={p.file.name} title={p.policy_name} label="Open the PDF" testid="policy-pdf" />
          </div>
        )}
        <div className="text-[15px] leading-relaxed text-slate-800 whitespace-pre-line break-words" data-testid="policy-text">
          {p.description || (p.file ? 'The full policy is in the PDF.' : '')}
        </div>
      </article>

      {accept.isSuccess || (!p.needs_ack && p.acknowledged_at) ? (
        <p className="card p-4 text-sm text-emerald-800 flex items-start gap-2" role="status" data-testid="policy-accepted">
          <CheckCircle2 size={18} className="shrink-0" aria-hidden="true" />
          <span>You accepted this policy{(accept.data?.acknowledged_at || p.acknowledged_at) ? ` on ${fmtWhen(accept.data?.acknowledged_at || p.acknowledged_at)}` : ''}.</span>
        </p>
      ) : p.needs_ack ? (
        <form onSubmit={submit} noValidate data-testid="policy-ack-bar"
          className="sticky bottom-[calc(4.75rem+env(safe-area-inset-bottom))] lg:bottom-4 z-10 card p-4 space-y-3 shadow-pop border-brand-200">
          <div>
            <label htmlFor="pr-read" className="flex items-center gap-3 min-h-11 cursor-pointer text-sm font-medium text-slate-900">
              <input id="pr-read" ref={checkRef} type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600 shrink-0" checked={read}
                disabled={accept.isPending} onChange={(e) => { setRead(e.target.checked); setCheckErr('') }} data-testid="policy-read-check"
                aria-invalid={checkErr ? true : undefined} aria-describedby={checkErr ? 'pr-read-error' : undefined} />
              I have read it
            </label>
            <FieldError id="pr-read-error" text={checkErr} />
          </div>
          <FormError text={error} testid="policy-ack-error" />
          <button type="submit" className="btn-primary w-full min-h-11 justify-center" disabled={accept.isPending} data-testid="policy-accept">
            {accept.isPending ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />}
            {accept.isPending ? 'Saving…' : 'I Have Read and Accept This Policy'}
          </button>
        </form>
      ) : null}
    </div>
  )
}
