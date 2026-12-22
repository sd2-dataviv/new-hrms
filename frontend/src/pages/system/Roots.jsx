import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Loader2, Mail, Plus, Power } from 'lucide-react'
import sys from '../../services/systemApi'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { FormError } from '../../components/expenseCommon'
import LoadError from '../../components/LoadError'
import {
  EMAIL, Field, IconBtn, InviteResult, NAME, OffConfirm, SkeletonRows, Status, SysModal, msg, split, when,
} from '../../components/system/sysCommon'

export default function Roots() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['sys', 'roots'], queryFn: () => sys.get('/api/system/roots').then((r) => r.data) })
  const rows = q.data || []
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ name: '', email: '' })
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [invited, setInvited] = useState(null)
  const [asking, setAsking] = useState(null)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((x) => ({ ...x, [k]: '' })) }
  const add = useMutation({
    mutationFn: () => sys.post('/api/system/roots', { name: f.name.trim(), email: f.email.trim().toLowerCase() }).then((r) => r.data),
    onSuccess: (u) => { qc.invalidateQueries({ queryKey: ['sys'] }); setOpen(false); setF({ name: '', email: '' }); setInvited(u) },
    onError: (e) => {
      const x = split(e, ['name', 'email'], 'Could not invite')
      setErrors(x.fields); setFormErr(x.text); toast.error(msg(e, 'Could not invite')); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { name: NAME, email: EMAIL })
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    add.mutate()
  }
  const close = () => {
    if (!confirmDiscard(!!(f.name.trim() || f.email.trim()))) return
    setOpen(false); setF({ name: '', email: '' }); setErrors({}); setFormErr('')
  }
  const act = useMutation({
    mutationFn: ({ u, what }) => sys.post(`/api/system/roots/${u.id}/${what}`).then((r) => ({ data: r.data, what, u })),
    onSuccess: ({ data, what, u }) => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      setAsking(null)
      if (what === 'resend') setInvited(data)
      else toast.success(`${what === 'deactivate' ? 'Turned off' : 'Turned on'}: ${u.name}`)
    },
    onError: (e) => { setAsking(null); toast.error(msg(e, 'Could not change the root')) },
  })
  const power = (u) => (u.is_active ? setAsking(u) : act.mutate({ u, what: 'reactivate' }))
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="min-w-0 flex-1 text-sm text-slate-600">System roots run this installation. The last active root can't be turned off.</p>
        <button type="button" className="btn-primary min-h-11" onClick={() => setOpen(true)} data-testid="sys-add-root"><Plus size={15} aria-hidden="true" /> Invite a Root</button>
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the system roots" testId="sys-roots-error" /> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[560px]">
            <thead className="table-head"><tr>
              <th className="px-3 py-2 text-start">Root</th><th className="px-3 py-2 text-start">Status</th><th className="px-3 py-2 text-start">Authenticator</th><th className="px-3 py-2 text-start">Last Sign-in</th><th className="px-3 py-2"><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.isLoading && <SkeletonRows cols={5} rows={2} />}
              {rows.map((u) => (
                <tr key={u.id}>
                  <td className="px-3 py-2 max-w-[16rem]"><p className="font-medium text-slate-900 [overflow-wrap:anywhere]"><bdi>{u.name}</bdi>{u.is_me && <span className="ms-2 text-xs text-slate-500">you</span>}</p>
                    <p className="text-xs text-slate-500 [overflow-wrap:anywhere]" dir="ltr">{u.email}</p></td>
                  <td className="px-3 py-2"><Status s={u.is_active ? u.status : 'inactive'} /></td>
                  <td className="px-3 py-2">{u.app ? 'On' : 'Email Codes'}</td>
                  <td className="px-3 py-2 text-xs text-slate-500">{when(u.last_login_at)}</td>
                  <td className="px-3 py-2 text-end whitespace-nowrap">
                    {(u.status === 'invited' || u.status === 'link_expired') && <IconBtn label={`Send a new link to ${u.name}`} title="Send a New Link"
                      tone="text-brand-700 hover:text-brand-800" onClick={() => act.mutate({ u, what: 'resend' })}><Mail size={16} aria-hidden="true" /></IconBtn>}
                    {!u.is_me && <IconBtn label={`${u.is_active ? 'Turn off' : 'Turn on'} ${u.name}`} title={u.is_active ? 'Turn Off' : 'Turn On'}
                      onClick={() => power(u)} testid={`sys-rt-power-${u.id}`}><Power size={16} aria-hidden="true" /></IconBtn>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && (
        <SysModal title="Invite a System Root" onClose={close} testid="sys-rt-dialog">
          <form className="space-y-3" onSubmit={submit} noValidate>
            <Field id="rt-name" label="Full Name" req err={errors.name}>
              <input id="rt-name" className="input" maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} {...invalidProps('rt-name', errors.name)} />
            </Field>
            <Field id="rt-email" label="Email" req err={errors.email}>
              <input id="rt-email" type="email" className="input" value={f.email} onChange={(e) => set('email', e.target.value)} dir="ltr" {...invalidProps('rt-email', errors.email)} />
            </Field>
            <p className="text-xs text-slate-500">A root can do everything here, including adding Admins and other roots.</p>
            <FormError text={formErr} testid="sys-rt-error" />
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
              <button type="submit" className="btn-primary" disabled={add.isPending}>{add.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {add.isPending ? 'Sending…' : 'Send Invitation'}</button>
            </div>
          </form>
        </SysModal>
      )}
      {invited?.invite && <InviteResult name={invited.name} email={invited.email} invite={invited.invite} onClose={() => setInvited(null)} />}
      {asking && (
        <OffConfirm title={`Turn Off ${asking.name}?`} busy={act.isPending} onConfirm={() => act.mutate({ u: asking, what: 'deactivate' })} onClose={() => setAsking(null)}>
          <p><b className="font-medium"><bdi>{asking.name}</bdi></b> can no longer sign in to the System Console.</p>
          <p>Nothing is deleted. You can turn them on again here.</p>
        </OffConfirm>
      )}
    </section>
  )
}
