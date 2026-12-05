import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Package, CheckCircle2, Loader2, SearchX, Boxes, CalendarDays, Hash, Info } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { fmtDay } from '../components/journeyCommon'
import { useAssetMeta, AssetStatusBadge, useAcknowledge, LostForm, heldText } from '../components/assetCommon'

/* Phase 14 C: my assets (everyone, phone first). What the company has handed me: laptop, phone, SIM,
 * tools, uniform, access card. "I have received it" on the ones I have not confirmed yet, and
 * "Report it lost" (a note is required). Category owners also get a link to the register. */

function AssetCard({ a, meta }) {
  const ack = useAcknowledge()
  const [losing, setLosing] = useState(false)
  const unconfirmed = a.status === 'assigned' && !a.acknowledged_at
  const canAck = a.can ? a.can.acknowledge : unconfirmed
  const canLose = a.can ? a.can.lost : a.status === 'assigned'
  return (
    <li className={`card p-4 space-y-3 ${unconfirmed ? 'border-amber-300' : ''}`} data-testid={`myasset-${a.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 break-words">{a.name}</p>
          <p className="text-xs text-slate-500 break-words">{a.category?.name}</p>
        </div>
        <AssetStatusBadge status={a.status} label={a.status_label} meta={meta} testid={`myasset-status-${a.id}`} />
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-1.5 text-sm">
        <div className="min-w-0">
          <dt className="text-xs text-slate-500">Tag</dt>
          <dd className="font-mono text-slate-900 break-all" dir="ltr">{a.tag}</dd>
        </div>
        {a.serial && (
          <div className="min-w-0">
            <dt className="text-xs text-slate-500 flex items-center gap-1"><Hash size={11} aria-hidden="true" /> Serial number</dt>
            <dd className="font-mono text-slate-900 break-all" dir="ltr">{a.serial}</dd>
          </div>
        )}
        {a.assigned_at && (
          <div className="min-w-0">
            <dt className="text-xs text-slate-500 flex items-center gap-1"><CalendarDays size={11} aria-hidden="true" /> With you</dt>
            <dd className="text-slate-900">{heldText(a)}</dd>
          </div>
        )}
        {a.expected_return && (
          <div className="min-w-0">
            <dt className="text-xs text-slate-500">Give it back by</dt>
            <dd className="text-slate-900">{fmtDay(a.expected_return)}</dd>
          </div>
        )}
      </dl>

      {a.acknowledged_at && (
        <p className="text-xs text-emerald-800 flex items-center gap-1.5" data-testid={`myasset-acked-${a.id}`}>
          <CheckCircle2 size={14} aria-hidden="true" /> You confirmed you received it on {fmtDay(a.acknowledged_at)}
        </p>
      )}
      {a.status === 'lost' && (
        <p className="text-xs text-red-700 flex items-center gap-1.5">
          <SearchX size={14} aria-hidden="true" /> Reported lost. IT / Admin will contact you.
        </p>
      )}

      {canAck && (
        <div className="rounded-lg bg-amber-50 border border-amber-200 p-3 space-y-2">
          <p className="text-sm text-amber-900">Did you get it? Please confirm.</p>
          <button type="button" className="btn-primary w-full sm:w-auto min-h-11 justify-center" disabled={ack.isPending}
            onClick={() => ack.mutate(a.id)} data-testid={`myasset-ack-${a.id}`}>
            {ack.isPending ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />} I have received it
          </button>
        </div>
      )}

      {canLose && !losing && (
        <button type="button" className="btn-secondary text-red-700 w-full sm:w-auto min-h-11 sm:min-h-0 justify-center"
          onClick={() => setLosing(true)} data-testid={`myasset-lost-${a.id}`}>
          <SearchX size={15} aria-hidden="true" /> Report it lost
        </button>
      )}
      {losing && (
        <LostForm asset={a} noteId={`ma-lost-note-${a.id}`} yesTestid={`myasset-lost-yes-${a.id}`}
          onDone={() => setLosing(false)} onCancel={() => setLosing(false)} />
      )}
    </li>
  )
}

export default function MyAssets() {
  const meta = useAssetMeta()
  const q = useQuery({ queryKey: ['my-assets'], queryFn: () => api.get('/api/assets/mine').then((r) => r.data) })
  const rows = q.data || []
  const waiting = rows.filter((a) => a.status === 'assigned' && !a.acknowledged_at).length
  return (
    <div className="space-y-4 max-w-3xl" data-testid="myassets-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><Package size={22} className="text-brand-600" aria-hidden="true" /> My assets</h1>
          <p className="text-sm text-slate-500 mt-0.5">What the company has given you to use. Give it all back when you leave.</p>
        </div>
        {meta.manager && (
          <Link to="/asset-register" className="btn-secondary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" data-testid="myassets-manage">
            <Boxes size={15} aria-hidden="true" /> Manage assets
          </Link>
        )}
      </div>

      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your assets" testId="myassets-load-error" />
      ) : !rows.length ? (
        <div className="card p-8 text-center" data-testid="myassets-empty">
          <Package size={28} className="mx-auto text-slate-300" aria-hidden="true" />
          <p className="mt-2 font-medium text-slate-900">Nothing here</p>
          <p className="text-sm text-slate-500">When you are given a laptop, phone, tool or card, it shows here.</p>
        </div>
      ) : (
        <>
          {waiting > 0 && (
            <p className="text-sm text-amber-900 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 flex items-start gap-1.5" role="status" data-testid="myassets-waiting">
              <Info size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>{waiting === 1 ? '1 item waits' : `${waiting} items wait`} for you to confirm you received {waiting === 1 ? 'it' : 'them'}.</span>
            </p>
          )}
          <ul className="space-y-3" data-testid="myassets-list">
            {rows.map((a) => <AssetCard key={a.id} a={a} meta={meta} />)}
          </ul>
        </>
      )}
      <p className="text-xs text-slate-500">Damaged or not working? Take it to IT / Admin. Something here is not with you? Tell IT / Admin.</p>
    </div>
  )
}
