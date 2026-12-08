import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Ban, BellRing, Download, FileSignature, Loader2, RefreshCw, Send, UserRoundCog, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { fmtDay, fmtWhen } from '../components/journeyCommon'
import { FormError, splitErrors } from '../components/expenseCommon'
import { confirmDiscard, focusFirstError } from '../services/validate'
import { CheckPdf } from '../components/SigningSeal'
import {
  EVENT_LABEL, PARTY_LABEL, ROLE_LABEL, SignerBadge, SignerFields, StatusBadge, VERIFIED, downloadPdf, emptySigner, signedText,
  signerBody, signerProblems, useSignerLookups,
} from '../components/esignCommon'

/* Roadmap 28 R: one request after it was sent: who signed, the record, and HR's actions (remind, send the
 * link again, replace a signer, cancel, download the document and the signed PDF, check a signed PDF). */

const OPEN = ['sent', 'partly_signed']

function useRefresh(id) {
  const qc = useQueryClient()
  return (d) => {
    if (d?.id) qc.setQueryData(['agreement', String(id)], d)
    else qc.invalidateQueries({ queryKey: ['agreement', String(id)] })
    qc.invalidateQueries({ queryKey: ['agreements'] })
  }
}

function ReplaceSigner({ r, s, onDone }) {
  const refresh = useRefresh(r.id)
  const lookups = useSignerLookups()
  const [row, setRow] = useState(() => emptySigner({ role: s.role, party: s.role === 'company' ? 'employee' : s.party }))
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const dirty = !!(row.employee_id || row.candidate_id || row.payee_id || row.name.trim() || row.phone.trim() || row.email.trim())
  const go = useMutation({
    mutationFn: () => api.post(`/api/agreements/${r.id}/signers/${s.id}/replace`, signerBody(row)).then((res) => res.data),
    onSuccess: (d) => { refresh(d); toast.success(`${s.name} replaced`); onDone() },
    onError: (e) => {
      const x = splitErrors(e, ['name', 'phone', 'email'], 'Could not replace the signer')
      setErrs(x.fields)
      setErr(x.text)
      focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const p = signerProblems(row)
    setErrs(p)
    setErr('')
    if (Object.keys(p).length) { focusFirstError(); return }
    go.mutate()
  }
  return (
    <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3" onSubmit={submit} noValidate data-testid={`ag-replace-form-${s.id}`}>
      <p className="text-sm font-medium text-slate-900">Replace {s.name} ({ROLE_LABEL[s.role]}) with</p>
      <SignerFields row={row} onChange={(x) => { setRow(x); setErrs({}) }} lookups={lookups} idp={`ag-rp-${s.id}`} errors={errs} disabled={go.isPending} fixedRole />
      <FormError text={err} testid={`ag-replace-error-${s.id}`} />
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={go.isPending} data-testid={`ag-replace-save-${s.id}`}>
          {go.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <UserRoundCog size={15} aria-hidden="true" />} Replace and Tell Them
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => { if (confirmDiscard(dirty)) onDone() }} disabled={go.isPending}>Cancel</button>
      </div>
    </form>
  )
}

function SignerCard({ r, s }) {
  const [replacing, setReplacing] = useState(false)
  const resend = useMutation({
    mutationFn: () => api.post(`/api/agreements/${r.id}/signers/${s.id}/resend`).then((res) => res.data),
    onSuccess: () => toast.success(s.party === 'employee' ? `${s.name} reminded` : `A new link was sent to ${s.name}; the old one stops working`),
    onError: (e) => toast.error(errorText(e, 'Could not send the link again')),
  })
  const open = OPEN.includes(r.status)
  const contact = [s.phone, s.email].filter(Boolean).join(' · ')
  return (
    <li className={`card p-4 space-y-2 ${s.status === 'replaced' ? 'opacity-60' : ''}`} data-testid={`ag-signer-${s.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-slate-200 text-slate-700 text-xs font-semibold" aria-label={`Position ${s.position}`}>{s.position}</span>
        <p className="font-medium text-slate-900 me-auto min-w-0 break-words">{s.name}<span className="text-xs text-slate-500"> · {ROLE_LABEL[s.role]} · {PARTY_LABEL[s.party] || s.party}</span></p>
        <SignerBadge status={s.status} testid={`ag-signer-status-${s.id}`} />
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-1 text-xs">
        {contact && <div className="min-w-0"><dt className="text-slate-500">Contact</dt><dd className="break-words" dir="ltr">{contact}</dd></div>}
        {s.signed_at && <div><dt className="text-slate-500">Signed</dt><dd>{fmtWhen(s.signed_at)}</dd></div>}
        {s.verified_by && <div><dt className="text-slate-500">Identity</dt><dd>{VERIFIED[s.verified_by] || s.verified_by}</dd></div>}
        {s.notified_at && <div><dt className="text-slate-500">Told</dt><dd>{fmtWhen(s.notified_at)}</dd></div>}
        {s.reminded_at && <div><dt className="text-slate-500">Last reminded</dt><dd>{fmtWhen(s.reminded_at)}</dd></div>}
        {s.ip && <div><dt className="text-slate-500">IP</dt><dd dir="ltr">{s.ip}</dd></div>}
        {s.boxes?.length > 0 && <div><dt className="text-slate-500">Signature boxes</dt><dd>{s.boxes.length}</dd></div>}
      </dl>
      {s.decline_reason && <p className="text-sm text-red-800 rounded bg-red-50 px-2 py-1 break-words" data-testid={`ag-decline-reason-${s.id}`}>Declined: {s.decline_reason}</p>}
      {open && s.role !== 'copy' && ['pending', 'waiting'].includes(s.status) && !replacing && (
        <div className="flex flex-wrap gap-2">
          {s.status === 'waiting' && (
            <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => resend.mutate()} disabled={resend.isPending} data-testid={`ag-resend-${s.id}`}>
              {resend.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <RefreshCw size={13} aria-hidden="true" />} {s.party === 'employee' ? 'Remind Again' : 'Send a New Link'}
            </button>
          )}
          <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => setReplacing(true)} data-testid={`ag-replace-${s.id}`}>
            <UserRoundCog size={13} aria-hidden="true" /> Replace
          </button>
        </div>
      )}
      {replacing && <ReplaceSigner r={r} s={s} onDone={() => setReplacing(false)} />}
    </li>
  )
}

function CancelRequest({ r }) {
  const refresh = useRefresh(r.id)
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [err, setErr] = useState('')
  const go = useMutation({
    mutationFn: () => api.post(`/api/agreements/${r.id}/cancel`, { reason: reason.trim() || null }).then((res) => res.data),
    onSuccess: (d) => { refresh(d); toast.success(`${r.number} cancelled`); setOpen(false) },
    onError: (e) => setErr(errorText(e, 'Could not cancel')),
  })
  if (!open) {
    return (
      <button type="button" className="btn-secondary text-red-700 min-h-11 sm:min-h-0" onClick={() => setOpen(true)} data-testid="ag-cancel">
        <Ban size={15} aria-hidden="true" /> Cancel the Request
      </button>
    )
  }
  return (
    <form className="basis-full rounded-lg border border-red-200 bg-red-50 p-3 space-y-2" onSubmit={(e) => { e.preventDefault(); go.mutate() }} noValidate data-testid="ag-cancel-form">
      <label className="label" htmlFor="ag-cancel-reason">Why? (the record keeps it)</label>
      <textarea id="ag-cancel-reason" rows={2} className="input" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} disabled={go.isPending} />
      <p className="text-sm text-red-800">The links stop working and nobody can sign any more. This can't be undone.</p>
      <FormError text={err} testid="ag-cancel-error" />
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0" disabled={go.isPending} data-testid="ag-cancel-yes">
          {go.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} Yes, Cancel It
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => { if (confirmDiscard(!!reason.trim())) { setOpen(false); setReason('') } }} disabled={go.isPending}><X size={15} aria-hidden="true" /> No, Keep It</button>
      </div>
    </form>
  )
}

export default function AgreementRequest({ r }) {
  const refresh = useRefresh(r.id)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const remind = useMutation({
    mutationFn: () => api.post(`/api/agreements/${r.id}/remind`).then((res) => res.data),
    onSuccess: (d) => { refresh(); toast.success(d.reminded ? `${d.reminded} reminded` : 'Nobody is waiting to sign right now') },
    onError: (e) => toast.error(errorText(e, 'Could not send the reminder')),
  })
  const get = async (what) => {
    setBusy(what)
    const e = await downloadPdf(`/api/agreements/${r.id}/${what}`, `${r.number}.pdf`)
    setBusy('')
    setErr(e)
  }
  const open = OPEN.includes(r.status)
  const names = Object.fromEntries((r.signers || []).map((s) => [s.id, s.name]))
  const signers = r.signers || []
  return (
    <div className="space-y-4 max-w-5xl" data-testid="ag-request">
      <Link to="/agreements" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 min-h-11">
        <ArrowLeft size={16} className="rtl:rotate-180" aria-hidden="true" /> Agreements
      </Link>
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <FileSignature size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
          <span className="font-mono text-sm text-slate-500" dir="ltr" data-testid="ag-number">{r.number}</span>
          <h1 className="page-title break-words min-w-0" data-testid="ag-title-h">{r.title}</h1>
          <StatusBadge status={r.status} testid="ag-request-status" />
        </div>
        <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-x-4 gap-y-2 text-sm">
          <div><dt className="text-xs text-slate-500">Kind</dt><dd>{r.kind_label}</dd></div>
          <div><dt className="text-xs text-slate-500">Signed</dt><dd data-testid="ag-signed-count">{signedText(r)}</dd></div>
          <div><dt className="text-xs text-slate-500">Order</dt><dd>{r.order === 'parallel' ? 'All at once' : 'One after another'}</dd></div>
          <div className="min-w-0"><dt className="text-xs text-slate-500">Document</dt><dd className="break-words">{r.source === 'pdf' ? `PDF: ${r.original_name || ''}` : r.template_id ? `Template, version ${r.template_version}` : 'Starter template'}{r.has_estamp ? ' + e-stamp' : ''}</dd></div>
          {r.created_by && <div><dt className="text-xs text-slate-500">Sent by</dt><dd>{r.created_by}</dd></div>}
          {r.sent_at && <div><dt className="text-xs text-slate-500">Sent</dt><dd>{fmtWhen(r.sent_at)}</dd></div>}
          {r.expires_at && open && <div><dt className="text-xs text-slate-500">To sign by</dt><dd>{fmtDay(r.expires_at)}</dd></div>}
          {r.completed_at && <div><dt className="text-xs text-slate-500">Completed</dt><dd>{fmtWhen(r.completed_at)}{r.sealed === false ? ' (not sealed)' : ''}</dd></div>}
          {r.batch && <div><dt className="text-xs text-slate-500">Sent together</dt><dd><Link className="text-brand-700 underline" to={`/agreements?batch=${encodeURIComponent(r.batch)}`}>The others</Link></dd></div>}
          {r.cancel_reason && <div className="sm:col-span-2"><dt className="text-xs text-slate-500">Cancelled because</dt><dd className="break-words">{r.cancel_reason}</dd></div>}
        </dl>
        {r.message && <p className="text-sm text-slate-700 rounded-lg bg-slate-50 px-3 py-2 break-words"><span className="text-xs text-slate-500 block">Message to the signers</span>{r.message}</p>}
        <div className="flex flex-wrap gap-2">
          {open && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => remind.mutate()} disabled={remind.isPending} data-testid="ag-remind">
              {remind.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <BellRing size={15} aria-hidden="true" />} Remind Who Must Sign Now
            </button>
          )}
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => get('document')} disabled={!!busy} data-testid="ag-doc">
            {busy === 'document' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} The Document as Sent
          </button>
          {r.status === 'completed' && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => get('final')} disabled={!!busy} data-testid="ag-final">
              {busy === 'final' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} The Signed PDF
            </button>
          )}
          {open && <CancelRequest r={r} />}
        </div>
        <FormError text={err} testid="ag-download-error" />
      </div>

      <section className="space-y-2" aria-labelledby="ag-signers-title">
        <h2 id="ag-signers-title" className="section-title mb-0">Who Signs</h2>
        <ol className="space-y-2">{signers.map((s) => <SignerCard key={s.id} r={r} s={s} />)}</ol>
      </section>

      <section className="card p-4" aria-labelledby="ag-timeline-title">
        <h2 id="ag-timeline-title" className="section-title">The Record</h2>
        <ol className="relative border-s-2 border-slate-100 ms-2" data-testid="ag-timeline">
          {(r.events || []).map((ev, i) => (
            <li key={i} className="relative ps-6 pb-3 last:pb-0" data-testid={`ag-event-${ev.kind}`}>
              <span className={`absolute -start-[7px] top-1.5 h-3 w-3 rounded-full ring-4 ring-white ${ev.kind === 'completed' || ev.kind === 'signed' ? 'bg-emerald-500' : ev.kind === 'declined' || ev.kind === 'cancelled' ? 'bg-red-500' : 'bg-slate-400'}`} aria-hidden="true" />
              <p className="text-xs text-slate-500"><time dateTime={ev.at}>{fmtWhen(ev.at)}</time>{ev.ip ? <span dir="ltr"> · {ev.ip}</span> : null}</p>
              <p className="text-sm text-slate-900 break-words">
                {EVENT_LABEL[ev.kind] || ev.kind}{ev.signer_id && names[ev.signer_id] ? `: ${names[ev.signer_id]}` : ''}{ev.detail ? ` (${ev.detail})` : ''}
              </p>
            </li>
          ))}
        </ol>
        {(r.doc_sha256 || r.final_sha256) && (
          <p className="mt-3 text-xs text-slate-500 break-all" dir="ltr">
            {r.doc_sha256 && <>SHA-256 as sent {r.doc_sha256}</>}{r.final_sha256 && <><br />SHA-256 signed {r.final_sha256}</>}
          </p>
        )}
      </section>

      <section className="card p-4" aria-label="Check a signed PDF">
        <CheckPdf url="/api/agreements/check" hint="Someone sent back a signed agreement, offer or appointment letter? Pick the PDF to see if it is one we sealed and if anything in it changed." />
      </section>
      {r.status === 'completed' && <p className="text-xs text-slate-500 flex items-center gap-1.5"><Send size={13} aria-hidden="true" /> {r.signer_download ? 'Employees got the signed copy in My documents; the others a link to it.' : 'Signers cannot download the signed copy: it was turned off for this request.'}</p>}
    </div>
  )
}
