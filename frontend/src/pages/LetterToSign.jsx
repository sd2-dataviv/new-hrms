import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, FileSignature, Loader2, Undo2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import SignaturePad from '../components/SignaturePad'
import { FieldError, errProps, fmtDay, fmtWhen } from '../components/journeyCommon'
import { errorText, fieldErrors } from '../services/errors'

/* 48 A5: /letters/:id — the company's authorised signatory reads a letter and signs it, or sends it back to HR. */
export default function LetterToSign() {
  const { id } = useParams()
  const qc = useQueryClient()
  const [drawing, setDrawing] = useState('')
  const [back, setBack] = useState(false)
  const [note, setNote] = useState('')
  const [errs, setErrs] = useState({})
  const q = useQuery({ queryKey: ['letter', id], queryFn: () => api.get(`/api/letters/${id}`).then((r) => r.data) })
  const done = (text) => () => {
    toast.success(text)
    setErrs({})
    setBack(false)
    for (const key of [['letter', id], ['inbox'], ['candidate'], ['preboarding']]) qc.invalidateQueries({ queryKey: key })
  }
  const fail = (text) => (e) => { const f = fieldErrors(e); setErrs({ ...f, form: f.drawing || f.note ? '' : errorText(e, text) }) }
  const sign = useMutation({ mutationFn: () => api.post(`/api/letters/${id}/sign`, { drawing }), onSuccess: done('Signed'), onError: fail('Could not sign the letter') })
  const sendBack = useMutation({ mutationFn: () => api.post(`/api/letters/${id}/send-back`, { note: note.trim() }), onSuccess: done('Sent back to HR'), onError: fail('Could not send it back') })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the letter" />
  const l = q.data
  const waiting = l.status === 'waiting'
  return (
    <div className="space-y-4 max-w-4xl" data-testid="letter-to-sign">
      <div>
        <h1 className="page-title flex items-center gap-2"><FileSignature size={22} className="text-brand-600" aria-hidden="true" /> {l.what}: {l.candidate}</h1>
        <p className="text-sm text-slate-500 mt-0.5 [overflow-wrap:anywhere]">{l.designation}{l.joining_date ? `, joining ${fmtDay(l.joining_date)}` : ''} · {l.company} · {l.ref_no}{l.asked_by ? ` · asked by ${l.asked_by}` : ''}</p>
      </div>
      {l.override && (
        <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 flex gap-2 [overflow-wrap:anywhere]" role="note" data-testid="letter-override">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> {l.override}
        </p>
      )}
      {l.above_band && (
        <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 flex gap-2 [overflow-wrap:anywhere]" role="note" data-testid="letter-above-band">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> {l.above_band} Your signature approves it.
        </p>
      )}
      <iframe title={l.what} sandbox="" srcDoc={l.html || ''} className="block w-full h-[65vh] rounded-lg border border-slate-200 bg-white" data-testid="letter-frame" />
      {!waiting ? (
        <p className="card p-4 text-sm text-slate-700 flex items-center gap-2" data-testid="letter-done">
          <CheckCircle2 size={16} className="text-emerald-600 shrink-0" aria-hidden="true" /> {l.status === 'signed' ? 'You signed this letter. HR sends it to the candidate.' : l.status === 'returned' ? 'You sent this letter back to HR.' : 'This letter does not wait for you any more.'}
          <Link to="/inbox" className="ms-auto text-brand-700 font-medium hover:underline">Back to the Inbox</Link>
        </p>
      ) : (
        <div className="card p-4 space-y-3">
          <p className="text-sm text-slate-700">You sign as <b>{l.signatory?.name}</b>, {l.signatory?.designation}, for {l.company}. Asked {fmtWhen(l.asked_at)}.</p>
          <div>
            <SignaturePad id="letter-signature" label="Your Signature" error={errs.drawing} disabled={sign.isPending}
              describedBy={errs.drawing ? 'letter-signature-error' : undefined} onChange={(d) => { setDrawing(d); setErrs({}) }} />
            <FieldError id="letter-signature-error" text={errs.drawing} />
          </div>
          {back && (
            <div>
              <label htmlFor="letter-note" className="label label-req">What Is Wrong</label>
              <input id="letter-note" className="input" maxLength={300} autoFocus value={note} onChange={(e) => { setNote(e.target.value); setErrs({}) }} {...errProps('letter-note', errs.note)} />
              <FieldError id="letter-note-error" text={errs.note} />
            </div>
          )}
          {errs.form && <p className="text-sm text-red-700" role="alert">{errs.form}</p>}
          <div className="flex flex-col sm:flex-row gap-2">
            {!back && (
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={sign.isPending} data-testid="letter-sign"
                onClick={() => { if (!drawing) { setErrs({ drawing: 'Sign in the box' }); return } sign.mutate() }}>
                {sign.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileSignature size={15} aria-hidden="true" />} Sign the Letter
              </button>
            )}
            {back ? (
              <>
                <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={sendBack.isPending} data-testid="letter-back-send"
                  onClick={() => { if (note.trim().length < 3) { setErrs({ note: 'Say what is wrong' }); return } sendBack.mutate() }}>
                  {sendBack.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Undo2 size={15} aria-hidden="true" />} Send Back to HR
                </button>
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setBack(false); setErrs({}) }}>Cancel</button>
              </>
            ) : (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { setBack(true); setErrs({}) }} data-testid="letter-back"><Undo2 size={15} aria-hidden="true" /> Send Back…</button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
