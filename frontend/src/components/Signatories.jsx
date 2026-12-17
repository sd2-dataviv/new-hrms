import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Plus, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import EmployeePick from './EmployeePick'
import LoadError from './LoadError'
import { splitErrors, FormError } from './expenseCommon'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'

/* 48 A5: the people who may sign this company's letters. No letter goes out until one of them signed it. */
const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)
const EMPTY = { person_id: '', designation: '', authority: '' }

export default function Signatories({ entity, canEdit }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [v, setV] = useState(EMPTY)
  const [errs, setErrs] = useState({})
  const [asking, setAsking] = useState(null)
  const key = ['signatories', entity.id]
  const path = `/api/org/entities/${entity.id}/signatories`
  const id = `sg-${entity.id}`
  const q = useQuery({ queryKey: key, queryFn: () => api.get(path).then((r) => r.data) })
  const fresh = () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ['letter-signatories'] }) }
  const add = useMutation({
    mutationFn: () => api.post(path, { person_id: Number(v.person_id), designation: v.designation.trim() || null, authority: v.authority.trim() }).then((r) => r.data),
    onSuccess: (s) => { fresh(); setV(EMPTY); setErrs({}); setOpen(false); toast.success(`${s.name} can sign for ${entity.name}`) },
    onError: (e) => { const r = splitErrors(e, Object.keys(EMPTY), 'Could not add the signatory'); setErrs({ ...r.fields, form: r.text }); focusFirstError() },
  })
  const remove = useMutation({
    mutationFn: (s) => api.delete(`${path}/${s.id}`),
    onSuccess: () => { fresh(); setAsking(null); toast.success('Removed') },
    onError: (e) => { setAsking(null); toast.error(splitErrors(e, [], 'Could not remove the signatory').toast) },
  })
  const set = (k) => (e) => { setV({ ...v, [k]: e.target.value }); setErrs({ ...errs, [k]: undefined, form: undefined }) }
  const submit = (e) => {
    e.preventDefault()
    const er = checkForm(v, { person_id: { required: true, requiredText: 'Choose the person' }, designation: { max: 100 },
      authority: { required: true, requiredText: 'Where the authority comes from', min: 3, max: 200 } })
    setErrs(er)
    if (Object.keys(er).length) { focusFirstError(); return }
    add.mutate()
  }
  return (
    <div className="border-t border-slate-100 pt-2 space-y-2 text-sm" data-testid={`signatories-${entity.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-slate-500">Authorised Signatories:</span>
        {q.data?.length === 0 && <span className="text-xs text-amber-800">none yet, so offer and appointment letters can't go out</span>}
        {(q.data || []).map((s) => (
          <span key={s.id} className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs [overflow-wrap:anywhere]" title={s.authority}>
            {s.name}, {s.designation}
            {canEdit && (asking === s.id ? (
              <button type="button" className="font-medium text-red-700 hover:underline" disabled={remove.isPending} onClick={() => remove.mutate(s)}>Remove?</button>
            ) : <button type="button" className="p-0.5 text-slate-500 hover:text-red-700" aria-label={`Remove ${s.name}`} onClick={() => setAsking(s.id)}><X size={12} /></button>)}
          </span>
        ))}
        {canEdit && !open && <button type="button" className="btn-secondary text-xs" onClick={() => setOpen(true)} data-testid={`${id}-open`}><Plus size={13} /> Add a Signatory</button>}
      </div>
      {q.isError && <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the signatories" />}
      {open && (
        <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 grid gap-3 sm:grid-cols-3" noValidate onSubmit={submit} data-testid={`${id}-form`}>
          <div><label className="label label-req" htmlFor={`${id}-person`}>Person</label>
            <EmployeePick id={`${id}-person`} value={v.person_id} onChange={set('person_id')} placeholder="Choose…" {...invalidProps(`${id}-person`, errs.person_id)} /><Msg id={`${id}-person`} text={errs.person_id} /></div>
          <div><label className="label" htmlFor={`${id}-title`}>Designation on Letters</label>
            <input id={`${id}-title`} className="input" maxLength={100} placeholder="Theirs, if empty" value={v.designation} onChange={set('designation')} {...invalidProps(`${id}-title`, errs.designation)} /><Msg id={`${id}-title`} text={errs.designation} /></div>
          <div><label className="label label-req" htmlFor={`${id}-auth`}>Authority</label>
            <input id={`${id}-auth`} className="input" maxLength={200} placeholder="Board resolution of 1 Apr 2026" value={v.authority} onChange={set('authority')} {...invalidProps(`${id}-auth`, errs.authority)} /><Msg id={`${id}-auth`} text={errs.authority} /></div>
          <div className="sm:col-span-3 space-y-2">
            <FormError text={errs.form} />
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="btn-primary text-xs min-h-11 sm:min-h-0" disabled={add.isPending}>{add.isPending && <Loader2 size={14} className="animate-spin" />} Add Signatory</button>
              <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => { setOpen(false); setV(EMPTY); setErrs({}) }}>Cancel</button>
            </div>
          </div>
        </form>
      )}
    </div>
  )
}
