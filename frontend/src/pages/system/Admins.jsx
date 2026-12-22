import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Loader2, Mail, Pencil, Plus, Power, RotateCcw, UserCog } from 'lucide-react'
import sys from '../../services/systemApi'
import { LANGS } from '../../i18n/langs'
import { fieldErrors } from '../../services/errors'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { FieldError } from '../../components/journeyCommon'
import { FormError } from '../../components/expenseCommon'
import EmptyState from '../../components/EmptyState'
import LoadError from '../../components/LoadError'
import {
  EMAIL, Field, IconBtn, InviteResult, NAME, OffConfirm, SkeletonRows, Status, SysModal, localToday, msg, split, useCompanies, when,
} from '../../components/system/sysCommon'

const HR_TYPES = [['full', 'Full HR'], ['assistant', 'HR Assistant'], ['payroll', 'Payroll Officer'], ['auditor', 'Auditor']]

function AdminForm({ initial, companies, onClose, onInvited }) {
  const qc = useQueryClient()
  const edit = !!initial
  const [f, setF] = useState(initial
    ? { hr_role: initial.hr_role, group: initial.group, company_ids: initial.company_ids, name: initial.name }
    : { name: '', email: '', hr_role: 'full', group: false, company_ids: [], language: 'en', join_date: localToday() })
  const [newEmail, setNewEmail] = useState('')
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setDirty(true); setErrors((x) => ({ ...x, [k]: '' })) }
  const pickCo = (id) => {
    setF((x) => ({ ...x, company_ids: x.company_ids.includes(id) ? x.company_ids.filter((c) => c !== id) : [...x.company_ids, id] }))
    setDirty(true); setErrors((x) => ({ ...x, company_ids: '' }))
  }
  const emailChange = useMutation({
    mutationFn: () => sys.post(`/api/system/admins/${initial.id}/email`, { email: newEmail.trim().toLowerCase() }).then((r) => r.data),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      toast.success(`Email changed to ${a.email}`)
      if (a.invite) onInvited(a)
      onClose()
    },
    onError: (e) => {
      const m = fieldErrors(e).email
      if (m) { setErrors((x) => ({ ...x, new_email: m })); focusFirstError() }
      toast.error(msg(e, 'Could not change the email'))
    },
  })
  const save = useMutation({
    mutationFn: () => (edit
      ? sys.put(`/api/system/admins/${initial.id}`, { name: f.name.trim(), hr_role: f.hr_role, group: f.group, company_ids: f.group ? [] : f.company_ids })
      : sys.post('/api/system/admins', { ...f, name: f.name.trim(), email: f.email.trim().toLowerCase(), company_ids: f.group ? [] : f.company_ids, join_date: f.join_date || null })
    ).then((r) => r.data),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      if (!edit) onInvited(a); else toast.success('Admin saved')
      onClose()
    },
    onError: (e) => {
      const x = split(e, ['name', 'email', 'hr_role', 'company_ids', 'group', 'language', 'join_date'], 'Could not save the Admin')
      setErrors(x.fields); setFormErr(x.text); toast.error(msg(e, 'Could not save the Admin')); focusFirstError()
    },
  })
  const changeEmail = () => {
    const m = checkForm({ e: newEmail }, { e: EMAIL }).e
    if (m) { setErrors((x) => ({ ...x, new_email: m })); focusFirstError(); return }
    emailChange.mutate()
  }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { name: NAME, ...(edit ? {} : { email: EMAIL }) })
    if (!f.group && !f.company_ids.length) errs.company_ids = 'Choose at least one company, or Group Admin.'
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    save.mutate()
  }
  const close = () => { if (confirmDiscard(dirty || !!newEmail.trim())) onClose() }
  return (
    <SysModal title={edit ? `Edit ${initial.name}` : 'Add Admin'} onClose={close} testid="sys-ad-dialog">
      <form className="space-y-3" onSubmit={submit} noValidate>
        <Field id="ad-name" label="Full Name" req err={errors.name}>
          <input id="ad-name" className="input" maxLength={120} value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="e.g. Sahil Gupta" data-testid="sys-ad-name" {...invalidProps('ad-name', errors.name)} />
        </Field>
        {edit && (
          <div><label className="label" htmlFor="ad-new-email">Sign-in Email</label>
            <p className="text-xs text-slate-500 mb-1 [overflow-wrap:anywhere]" dir="ltr">{initial.email}</p>
            <div className="flex flex-wrap gap-2">
              <input id="ad-new-email" type="email" className="input flex-1 min-w-[12rem]" value={newEmail} onChange={(e) => { setNewEmail(e.target.value); setErrors((x) => ({ ...x, new_email: '' })) }}
                placeholder="A new email (a typo, a new address)" dir="ltr" {...invalidProps('ad-new-email', errors.new_email)} />
              <button type="button" className="btn-secondary" disabled={!newEmail.trim() || emailChange.isPending} onClick={changeEmail}>
                {emailChange.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {emailChange.isPending ? 'Changing…' : 'Change'}</button>
            </div>
            <FieldError id="ad-new-email-error" text={errors.new_email} />
            <p className="text-xs text-slate-500 mt-1">They are signed out everywhere and the old address is told. A waiting invitation goes to the new one.</p></div>
        )}
        {!edit && (
          <Field id="ad-email" label="Email (Their Login)" req err={errors.email}>
            <input id="ad-email" type="email" className="input" value={f.email} onChange={(e) => set('email', e.target.value)} placeholder="name@company.com" dir="ltr" data-testid="sys-ad-email" {...invalidProps('ad-email', errors.email)} />
          </Field>
        )}
        <Field id="ad-type" label="HR Access" err={errors.hr_role}>
          <select id="ad-type" className="input" value={f.hr_role} onChange={(e) => set('hr_role', e.target.value)}>
            {HR_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <fieldset className="space-y-2" aria-describedby={errors.company_ids ? 'ad-cos-error' : undefined}>
          <legend className="label label-req">Which Companies</legend>
          <label className="flex min-h-11 items-start gap-2.5 text-sm">
            <input type="checkbox" className="mt-0.5 h-5 w-5" checked={f.group} onChange={(e) => { set('group', e.target.checked); setErrors((x) => ({ ...x, company_ids: '' })) }} data-testid="sys-ad-group"
              aria-invalid={errors.company_ids ? true : undefined} />
            <span>Group Admin: every company<span className="block text-xs text-slate-500">Sees all companies and can add other HR accounts.</span></span>
          </label>
          {!f.group && companies.filter((c) => c.is_active).map((c) => (
            <label key={c.id} className="flex min-h-11 items-center gap-2.5 text-sm ps-1">
              <input type="checkbox" className="h-5 w-5 shrink-0" checked={f.company_ids.includes(c.id)} onChange={() => pickCo(c.id)} data-testid={`sys-ad-co-${c.id}`} />
              <span className="min-w-0 [overflow-wrap:anywhere]"><bdi>{c.name}</bdi> <span className="text-xs text-slate-500">{c.country}</span></span>
            </label>
          ))}
          {!f.group && <p className="text-xs text-slate-500">They see only these companies' people, sites and payroll.</p>}
          <FieldError id="ad-cos-error" text={errors.company_ids} />
        </fieldset>
        {!edit && (
          <Field id="ad-joined" label="Joining Day" err={errors.join_date} hint="Days before it are not counted as absent; payroll pays from it. For someone already working here, set their real joining day.">
            <input id="ad-joined" type="date" className="input" value={f.join_date} onChange={(e) => set('join_date', e.target.value)} {...invalidProps('ad-joined', errors.join_date)} />
          </Field>
        )}
        {!edit && (
          <Field id="ad-lang" label="Email Language" err={errors.language}>
            <select id="ad-lang" className="input" value={f.language} onChange={(e) => set('language', e.target.value)}>
              {LANGS.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
            </select>
          </Field>
        )}
        {!edit && <p className="text-xs text-slate-500">They get an email: "The Administrator created an account for you… Click here to set your password". The link works for 2 days.</p>}
        <FormError text={formErr} testid="sys-ad-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="sys-ad-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : edit ? 'Save' : 'Create and Send Invitation'}</button>
        </div>
      </form>
    </SysModal>
  )
}

export default function Admins() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['sys', 'admins'], queryFn: () => sys.get('/api/system/admins').then((r) => r.data) })
  const rows = q.data || []
  const { data: companies = [] } = useCompanies()
  const [form, setForm] = useState(null)
  const [invited, setInvited] = useState(null)
  const [asking, setAsking] = useState(null)
  const act = useMutation({
    mutationFn: ({ a, what }) => sys.post(`/api/system/admins/${a.id}/${what}`).then((r) => ({ data: r.data, what, a })),
    onSuccess: ({ data, what, a }) => {
      qc.invalidateQueries({ queryKey: ['sys'] })
      setAsking(null)
      if (what === 'resend') setInvited(data)
      else toast.success({ deactivate: `Turned off: ${a.name}. Their sessions ended.`, reactivate: `Turned on: ${a.name}`, 'reset-2step': 'Two-step sign-in reset' }[what])
    },
    onError: (e) => { setAsking(null); toast.error(msg(e, 'Could not change the Admin')) },
  })
  const power = (a) => (a.is_active ? setAsking(a) : act.mutate({ a, what: 'reactivate' }))
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="min-w-0 flex-1 text-sm text-slate-600">Admins are the HR Heads of the companies. Each sets their own password from the email.</p>
        <button type="button" className="btn-primary min-h-11" onClick={() => setForm('new')} data-testid="sys-add-admin"><Plus size={15} aria-hidden="true" /> Add Admin</button>
      </div>
      {q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the Admins" testId="sys-admins-error" /> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm min-w-[760px]" data-testid="sys-admins">
            <thead className="table-head"><tr>
              <th className="px-3 py-2 text-start">Admin</th><th className="px-3 py-2 text-start">Companies</th><th className="px-3 py-2 text-start">HR Access</th>
              <th className="px-3 py-2 text-start">Status</th><th className="px-3 py-2 text-start">Last Sign-in</th><th className="px-3 py-2"><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.isLoading && <SkeletonRows cols={6} />}
              {!q.isLoading && !rows.length && <tr><td colSpan={6}><EmptyState icon={UserCog} title="No Admins Yet" text={companies.length ? 'Add the first Admin with Add Admin.' : 'Add a company first, then its Admin.'} compact testid="sys-admins-empty" /></td></tr>}
              {rows.map((a) => (
                <tr key={a.id}>
                  <td className="px-3 py-2 max-w-[16rem]"><p className="font-medium text-slate-900 [overflow-wrap:anywhere]"><bdi>{a.name}</bdi></p><p className="text-xs text-slate-500 [overflow-wrap:anywhere]" dir="ltr">{a.email}</p></td>
                  <td className="px-3 py-2 max-w-[14rem] [overflow-wrap:anywhere]">{a.group ? <span className="font-medium">All (Group)</span> : a.companies.join(', ')}</td>
                  <td className="px-3 py-2">{a.hr_role_label}</td>
                  <td className="px-3 py-2"><Status s={a.is_active ? a.status : 'inactive'} /></td>
                  <td className="px-3 py-2 text-xs text-slate-500">{when(a.last_login_at)}</td>
                  <td className="px-3 py-2 text-end whitespace-nowrap">
                    {(a.status === 'invited' || a.status === 'link_expired') && (
                      <IconBtn label={`Send a new link to ${a.name}`} title="Send a New Link" tone="text-brand-700 hover:text-brand-800" onClick={() => act.mutate({ a, what: 'resend' })}><Mail size={16} aria-hidden="true" /></IconBtn>
                    )}
                    <IconBtn label={`Edit ${a.name}`} title="Edit" onClick={() => setForm(a)}><Pencil size={16} aria-hidden="true" /></IconBtn>
                    {a.two_step && <IconBtn label={`Reset two-step sign-in of ${a.name}`} title="Reset Two-step Sign-in (a lost phone)" onClick={() => act.mutate({ a, what: 'reset-2step' })}><RotateCcw size={16} aria-hidden="true" /></IconBtn>}
                    <IconBtn label={`${a.is_active ? 'Turn off' : 'Turn on'} ${a.name}`} title={a.is_active ? 'Turn Off' : 'Turn On'} onClick={() => power(a)} testid={`sys-ad-power-${a.id}`}><Power size={16} aria-hidden="true" /></IconBtn>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {form && <AdminForm initial={form === 'new' ? null : form} companies={companies} onClose={() => setForm(null)} onInvited={setInvited} />}
      {invited?.invite && <InviteResult name={invited.name} email={invited.email} invite={invited.invite} onClose={() => setInvited(null)} />}
      {asking && (
        <OffConfirm title={`Turn Off ${asking.name}?`} busy={act.isPending} onConfirm={() => act.mutate({ a: asking, what: 'deactivate' })} onClose={() => setAsking(null)}>
          <p><b className="font-medium"><bdi>{asking.name}</bdi></b> can no longer sign in, and their sessions end now on every device.</p>
          <p>Nothing is deleted. You can turn them on again here.</p>
        </OffConfirm>
      )}
    </section>
  )
}
