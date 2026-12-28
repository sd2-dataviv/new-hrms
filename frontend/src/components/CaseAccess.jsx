import { useId, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Lock, LockOpen, ShieldCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadError from './LoadError'
import { Modal } from './salaryCommon'
import { FieldError, errProps } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'
import { confirmDiscard, focusFirstError } from '../services/validate'

/* §78 C: who in HR may open a discipline case, a grievance or a confidential exit. A restriction narrows HR to named
 * people (the parties by role keep their access); only a named person changes or lifts it, with a reason. HR only. */

const BASE = { discipline: '/api/discipline/cases', grievance: '/api/help/tickets', exit: '/api/exits' }
const NOUN = { discipline: 'case', grievance: 'grievance', exit: 'exit' }
const when = (v) => (v ? new Date(v).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '')

export function RestrictedChip({ testid }) {
  return (
    <span className="chip bg-slate-800 text-white ring-slate-800" title="Only the HR people named on it can open it" data-testid={testid}>
      <Lock size={11} aria-hidden="true" /> Restricted
    </span>
  )
}

function PersonTags({ p }) {
  return (
    <>
      {p.head && <span className="chip bg-slate-100 text-slate-700">HR Head</span>}
      {p.me && <span className="text-xs text-slate-500">(you)</span>}
      {!p.active && <span className="text-xs text-amber-800">no longer active or handling it</span>}
    </>
  )
}

function useSave(kind, caseId, onChanged) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body) => api.put(`${BASE[kind]}/${caseId}/access`, body).then((r) => r.data),
    onSuccess: (data) => {
      qc.setQueryData(['case-access', kind, String(caseId)], data)
      onChanged?.()
    },
  })
}

function EditDialog({ kind, caseId, v, onClose, onChanged }) {
  const meId = v.candidates.find((p) => p.me)?.id
  const [people, setPeople] = useState(() => (v.restricted ? v.people.filter((p) => p.active).map((p) => p.id) : [meId]).filter(Boolean))
  const [reason, setReason] = useState('')
  const [err, setErr] = useState({ fields: {}, text: '' })
  const save = useSave(kind, caseId, onChanged)
  const heads = v.candidates.filter((p) => p.head).map((p) => p.id)
  const dirty = !!reason.trim()
  const toggle = (id, on) => { setPeople((x) => (on ? [...x, id] : x.filter((i) => i !== id))); setErr({ fields: {}, text: '' }) }
  const submit = (e) => {
    e.preventDefault()
    const fields = {}
    if (v.needs_head && !people.some((i) => heads.includes(i))) fields.people = 'Name at least one HR Head, so approvals still work'
    if (reason.trim().length < 5) fields.reason = 'Say why (at least 5 characters)'
    if (Object.keys(fields).length) { setErr({ fields, text: '' }); focusFirstError(); return }
    save.mutate({ restricted: true, people: [...new Set([meId, ...people])].filter(Boolean), reason: reason.trim() }, {
      onSuccess: () => { toast.success(v.restricted ? 'Who sees it is changed' : `The ${NOUN[kind]} is restricted`); onClose() },
      onError: (x) => { const s = splitErrors(x, ['people', 'reason'], 'Could not save'); setErr(s); toast.error(s.toast); focusFirstError() },
    })
  }
  const close = () => { if (!save.isPending && confirmDiscard(dirty)) onClose() }
  const fe = err.fields
  return (
    <Modal title={v.restricted ? 'Change Who Sees It' : 'Restrict Access'} onClose={close} testid="case-access-dialog">
      <form className="space-y-4" onSubmit={submit} noValidate>
        <p className="text-sm text-slate-600">Only the people you tick can open this {NOUN[kind]} in HR. The people involved by role keep
          what they see today; notifications and approvals go only to the people named.</p>
        <fieldset aria-describedby={fe.people ? 'ca-people-error' : 'ca-people-hint'}>
          <legend className="label label-req">Who May See It</legend>
          <ul className="mt-1 space-y-1 max-h-64 overflow-auto scroll-thin" data-testid="case-access-people">
            {v.candidates.map((p) => (
              <li key={p.id}>
                <label className="flex flex-wrap items-center gap-2 min-h-11 sm:min-h-0 text-sm text-slate-800 cursor-pointer">
                  <input type="checkbox" className="h-5 w-5 sm:h-4 sm:w-4 rounded border-slate-300 text-brand-600" disabled={p.me || save.isPending}
                    checked={p.me || people.includes(p.id)} onChange={(e) => toggle(p.id, e.target.checked)} data-testid={`case-access-person-${p.id}`} />
                  <bdi className="font-medium">{p.name}</bdi> <PersonTags p={p} />
                </label>
              </li>
            ))}
          </ul>
          <p id="ca-people-hint" className="mt-1 text-xs text-slate-500">You stay on the list.{v.needs_head ? ' Name at least one HR Head, so approvals still work.' : ''}</p>
          <FieldError id="ca-people-error" text={fe.people} />
        </fieldset>
        <div>
          <label htmlFor="ca-reason" className="label label-req">Why</label>
          <textarea id="ca-reason" rows={3} className="input" maxLength={500} value={reason} disabled={save.isPending} data-testid="case-access-reason"
            placeholder="e.g. The person is related to someone in HR" onChange={(e) => { setReason(e.target.value); setErr({ fields: {}, text: '' }) }}
            {...errProps('ca-reason', fe.reason)} />
          <FieldError id="ca-reason-error" text={fe.reason} />
        </div>
        <FormError text={err.text} testid="case-access-error" />
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={save.isPending}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="case-access-save">
            {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Lock size={15} aria-hidden="true" />}
            {save.isPending ? 'Saving…' : v.restricted ? 'Save Changes' : 'Restrict Access'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function LiftDialog({ kind, caseId, onClose, onChanged }) {
  const [reason, setReason] = useState('')
  const [err, setErr] = useState({ fields: {}, text: '' })
  const save = useSave(kind, caseId, onChanged)
  const submit = (e) => {
    e.preventDefault()
    if (reason.trim().length < 5) { setErr({ fields: { reason: 'Say why (at least 5 characters)' }, text: '' }); focusFirstError(); return }
    save.mutate({ restricted: false, reason: reason.trim() }, {
      onSuccess: () => { toast.success('Restriction lifted'); onClose() },
      onError: (x) => { const s = splitErrors(x, ['reason'], 'Could not lift it'); setErr(s); toast.error(s.toast) },
    })
  }
  const close = () => { if (!save.isPending && confirmDiscard(!!reason.trim())) onClose() }
  return (
    <Modal title="Lift the Restriction?" onClose={close} testid="case-access-lift-dialog">
      <form className="space-y-4" onSubmit={submit} noValidate>
        <p className="text-sm text-slate-600">Every HR person who handles this kind of {NOUN[kind]} for the person can open it again.</p>
        <div>
          <label htmlFor="ca-lift-reason" className="label label-req">Why</label>
          <textarea id="ca-lift-reason" rows={3} className="input" maxLength={500} value={reason} disabled={save.isPending} data-testid="case-access-lift-reason"
            onChange={(e) => { setReason(e.target.value); setErr({ fields: {}, text: '' }) }} {...errProps('ca-lift-reason', err.fields.reason)} />
          <FieldError id="ca-lift-reason-error" text={err.fields.reason} />
        </div>
        <FormError text={err.text} />
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={save.isPending}>Cancel</button>
          <button type="submit" className="btn bg-red-600 text-white hover:bg-red-700 min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="case-access-lift-save">
            {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <LockOpen size={15} aria-hidden="true" />}
            {save.isPending ? 'Lifting…' : 'Lift the Restriction'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export function CaseAccessCard({ kind, caseId, onChanged, className = 'card p-4' }) {
  const q = useQuery({ queryKey: ['case-access', kind, String(caseId)], queryFn: () => api.get(`${BASE[kind]}/${caseId}/access`).then((r) => r.data), retry: false })
  const [open, setOpen] = useState(null)        // 'edit' | 'lift'
  const titleId = `ca-title-${useId().replace(/:/g, '')}`
  const v = q.data
  return (
    <section className={`${className} space-y-2`} aria-labelledby={titleId} data-testid="case-access">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id={titleId} className="section-title mb-0 me-auto inline-flex items-center gap-1.5">
          <ShieldCheck size={16} className="text-brand-600" aria-hidden="true" /> Restrict Access
        </h2>
        {v?.restricted && <RestrictedChip testid="case-access-chip" />}
      </div>
      {q.isLoading ? <div className="h-10 rounded-lg bg-slate-100 animate-pulse motion-reduce:animate-none" aria-hidden="true" />
        : q.isError ? <LoadError error={q.error} onRetry={q.refetch} compact fallback="Could not load who sees this" />
          : !v.restricted ? (
            <p className="text-sm text-slate-600" data-testid="case-access-open">Every HR person who handles this kind of {NOUN[kind]} for the person can open it.</p>
          ) : (
            <div className="space-y-1.5 text-sm" data-testid="case-access-state">
              <p className="text-slate-700">Only these HR people can open it:</p>
              <ul className="space-y-1">
                {v.people.map((p) => (
                  <li key={p.id} className="flex flex-wrap items-center gap-1.5"><bdi className="font-medium text-slate-900">{p.name}</bdi> <PersonTags p={p} /></li>
                ))}
              </ul>
              <p className="text-slate-700 whitespace-pre-wrap break-words"><span className="text-slate-500">Why:</span> {v.reason}</p>
              {v.by && <p className="text-xs text-slate-500">By <bdi>{v.by}</bdi>, {when(v.at)}</p>}
            </div>
          )}
      {v?.can_change && (
        <div className="flex flex-col sm:flex-row sm:flex-wrap gap-2 pt-1">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen('edit')}
            data-testid={v.restricted ? 'case-access-change' : 'case-access-restrict'}>
            <Lock size={15} aria-hidden="true" /> {v.restricted ? 'Change People…' : 'Restrict Access…'}
          </button>
          {v.restricted && (
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-red-700" onClick={() => setOpen('lift')} data-testid="case-access-lift">
              <LockOpen size={15} aria-hidden="true" /> Lift…
            </button>
          )}
        </div>
      )}
      {open === 'edit' && <EditDialog kind={kind} caseId={caseId} v={v} onClose={() => setOpen(null)} onChanged={onChanged} />}
      {open === 'lift' && <LiftDialog kind={kind} caseId={caseId} onClose={() => setOpen(null)} onChanged={onChanged} />}
    </section>
  )
}
