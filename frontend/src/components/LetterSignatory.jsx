import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { CheckCircle2, FileSignature, Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadError from './LoadError'
import { errorText, fieldErrors } from '../services/errors'
import { FieldError, errProps, fmtWhen } from './journeyCommon'

/* 48 A5: who signs this joiner's letter for the company, and where that stands.
 *   letter     the draft (null before an appointment letter is made)
 *   choose     (signatoryId) => promise: puts that person on the letter
 *   onChanged  after it */
export default function LetterSignatory({ c, letter, choose, onChanged, action = 'Ask to Sign', id = 'letter-sign' }) {
  const { user } = useAuth()
  const [picked, setPicked] = useState('')
  const [changing, setChanging] = useState(false)
  const [err, setErr] = useState('')
  const people = useQuery({ queryKey: ['letter-signatories', String(c.id)],
    queryFn: () => api.get(`/api/candidates/${c.id}/signatories`).then((r) => r.data) })
  const list = people.data?.signatories || []
  const value = picked || (list.length === 1 ? String(list[0].id) : '')
  const save = useMutation({
    mutationFn: () => choose(Number(value)),
    onSuccess: () => { setErr(''); setChanging(false); setPicked(''); toast.success('Signatory chosen'); onChanged() },
    onError: (e) => setErr(fieldErrors(e).signatory_id || errorText(e, 'Could not choose the signatory')),
  })
  const who = letter?.signatory
  const sign = letter?.sign
  const asking = !sign || sign.status === 'returned' || changing
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2 text-sm" data-testid={id}>
      {sign?.status === 'waiting' && (
        <p className="text-slate-700" data-testid={`${id}-waiting`}>
          {who.person_id === user?.id
            ? <>This letter waits for your signature. <Link to={`/letters/${letter.id}`} className="font-medium text-brand-700 hover:underline">Read and Sign</Link></>
            : <>Waiting for <b>{who.name}</b> ({who.designation}) to sign. Asked {fmtWhen(sign.asked_at)}.</>}
        </p>
      )}
      {sign?.status === 'signed' && (
        <p className="flex items-start gap-1.5 text-emerald-800" data-testid={`${id}-signed`}>
          <CheckCircle2 size={15} className="mt-0.5 shrink-0" aria-hidden="true" /><span>Signed by <b>{who.name}</b>, {who.designation}, on {fmtWhen(sign.at)}. It can go to the candidate.</span>
        </p>
      )}
      {sign?.status === 'returned' && <p className="text-red-700 [overflow-wrap:anywhere]" data-testid={`${id}-returned`}><b>{who.name}</b> sent it back: “{sign.note}”. Fix it, then ask again.</p>}
      {people.isError && <LoadError compact error={people.error} onRetry={people.refetch} retrying={people.isFetching} fallback="Could not load the signatories" />}
      {asking && people.data && (list.length === 0 ? (
        <p className="text-amber-800" data-testid={`${id}-none`}>{people.data.company || 'This company'} has no authorised signatory yet, so no letter can go out. Add one on <Link to="/organisation" className="font-medium underline">Organisation</Link>.</p>
      ) : (
        <div className="flex flex-col sm:flex-row sm:items-end gap-2">
          <div className="flex-1 min-w-0">
            <label htmlFor={`${id}-pick`} className="label label-req">Who Signs for the Company</label>
            <select id={`${id}-pick`} className="input min-h-11 sm:min-h-0" value={value} onChange={(e) => { setPicked(e.target.value); setErr('') }} {...errProps(`${id}-pick`, err)}>
              <option value="">Choose…</option>
              {list.map((p) => <option key={p.id} value={p.id}>{p.name}, {p.designation}</option>)}
            </select>
            <FieldError id={`${id}-pick-error`} text={err} />
          </div>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid={`${id}-ask`}
            onClick={() => { if (!value) { setErr('Choose who signs'); document.getElementById(`${id}-pick`)?.focus(); return } save.mutate() }}>
            {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <FileSignature size={15} aria-hidden="true" />} {action}
          </button>
        </div>
      ))}
      {!asking && <button type="button" className="text-xs font-medium text-brand-700 hover:underline min-h-11 sm:min-h-0" onClick={() => setChanging(true)} data-testid={`${id}-change`}>Choose Someone Else</button>}
    </div>
  )
}
