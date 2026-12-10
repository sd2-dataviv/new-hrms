import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { UserCog, Pencil, Loader2, X, Camera, Upload, Info, ShieldCheck, Contact, GitFork, History, Lock, Smartphone, Trophy } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { fileProblem, FileButton } from '../components/vaultCommon'
import CelebrationSettings from '../components/CelebrationSettings'   // Phase 16 B
import { ConnectedApps } from '../components/aiApps'   // AI-3
import CalendarFeeds from '../components/CalendarFeeds'   // roadmap 28 P
import PhoneNotifications from '../components/PhoneNotifications'   // roadmap 34 E1
import { useI18n } from '../i18n'
import { checkField, confirmDiscard } from '../services/validate'
import { VerifyContact, VerifiedBadge } from '../components/VerifyContact'   // roadmap 18 D
import { useAuth } from '../context/AuthContext'
import {
  GROUP_LABELS, GROUP_ORDER, PROOF_NEEDED, PROOF_HINT, groupFields, valueText, RequestStatus, useProfileRefresh, Avatar,
} from '../components/profileCommon'

/* Phase 14 F: my profile (everyone, phone first). What HR has on record, and "Ask to change" for the name,
 * phone, address, emergency contact and salary account: HR approves each one (a new name or bank account
 * needs proof). Whether colleagues see my phone in the Directory. */

function ChangeForm({ group, country, current, onClose }) {
  const refresh = useProfileRefresh()
  const fields = groupFields(group, country)
  const [form, setForm] = useState(() => Object.fromEntries(fields.map(([k]) => [k, group === 'bank' ? '' : (current?.[k] || '')])))
  const [note, setNote] = useState('')
  const [file, setFile] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const refs = useRef({})
  const proof = PROOF_NEEDED.includes(group)
  const keys = [...fields.map(([k]) => k), 'proof', 'note']
  const focusFirst = (errs) => {
    const k = keys.find((f) => errs[f])
    if (k) setTimeout(() => refs.current[k]?.focus(), 0)        // the inputs are disabled while saving
  }

  const save = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('group', group)
      fd.append('values', JSON.stringify(Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v.trim()]))))
      if (note.trim()) fd.append('note', note.trim())
      if (file) fd.append('file', file, file.name || 'proof')
      return api.post('/api/profile/requests', fd).then((r) => r.data)
    },
    onSuccess: () => {
      toast.success(`Sent to HR. Your ${GROUP_LABELS[group].toLowerCase()} changes when they approve it.`)
      refresh()
      onClose()
    },
    onError: (e) => {
      const status = e?.response?.status
      const r = splitErrors(e, keys, 'Could not send it')
      const errs = { ...r.fields }
      if ((status === 413 || status === 415) && !errs.proof) errs.proof = r.toast
      setErrors(errs)
      setError(status === 413 || status === 415 ? '' : r.text)
      toast.error(r.toast)
      focusFirst(errs)
    },
  })

  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    for (const [k, label, o] of fields) if (!o.optional && !form[k].trim()) errs[k] = `${label}: required`
    // same minimums as the server
    const short = { name: 2, line: 5, city: 2, relation: 2, bank_name: 2 }
    for (const [k] of fields) {
      if (!errs[k] && short[k] && form[k].trim() && form[k].trim().length < short[k]) errs[k] = `At least ${short[k]} characters`
    }
    if (!errs.pin && form.pin !== undefined && country === 'IN' && checkField(form.pin, { pattern: 'pincode' })) errs.pin = 'PIN code: 6 digits'
    if (!errs.phone && form.phone !== undefined && checkField(form.phone, { pattern: 'phone' })) errs.phone = checkField(form.phone, { pattern: 'phone' })
    if (!errs.account && form.account !== undefined && form.account.trim() && !/^\d{6,18}$/.test(form.account.replace(/\s/g, ''))) {
      errs.account = 'The account number: 6 to 18 digits'
    }
    if (!errs.ifsc && form.ifsc !== undefined && form.ifsc.trim() && !/^[A-Z]{4}0[A-Z0-9]{6}$/.test(form.ifsc.trim().toUpperCase())) {
      errs.ifsc = 'IFSC: 11 characters, like SBIN0001234'
    }
    if (!errs.iban && form.iban !== undefined && form.iban.trim() && !/^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$/.test(form.iban.replace(/\s/g, '').toUpperCase())) {
      errs.iban = 'The IBAN, like AE070331234567890123456'
    }
    if (form.account_again !== undefined && form.account.trim() && form.account.replace(/\s/g, '') !== form.account_again.replace(/\s/g, '')) {
      errs.account_again = 'The two account numbers are not the same'
    }
    if (form.iban_again !== undefined && form.iban.trim() && form.iban.replace(/\s/g, '').toUpperCase() !== form.iban_again.replace(/\s/g, '').toUpperCase()) {
      errs.iban_again = 'The two IBANs are not the same'
    }
    if (proof) {
      const p = fileProblem(file)
      if (p) errs.proof = file ? p : `${PROOF_HINT[group]}: required`
    } else if (file && fileProblem(file)) errs.proof = fileProblem(file)
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirst(errs); return }
    save.mutate()
  }

  const pick = (e) => {
    const f = e.target.files?.[0] || null
    e.target.value = ''
    setFile(f)
    setErrors((x) => ({ ...x, proof: f ? fileProblem(f) : '' }))
  }
  const busy = save.isPending
  const dirty = !!file || !!note.trim() || fields.some(([k]) => form[k] !== (group === 'bank' ? '' : (current?.[k] || '')))
  const id = (k) => `pf-${group}-${k}`
  return (
    <form onSubmit={submit} noValidate className="mt-3 space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3" data-testid={`pf-form-${group}`}
      aria-label={`Ask to change your ${GROUP_LABELS[group].toLowerCase()}`}>
      {group === 'bank' && (
        <p className="flex items-start gap-1.5 text-xs text-slate-600"><ShieldCheck size={14} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
          Your salary goes to this account once HR approves. You will get a message when it changes.</p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {fields.map(([k, label, o]) => (
          <div key={k} className={k === 'line' ? 'sm:col-span-2' : ''}>
            <label htmlFor={id(k)} className="label">{label}{o.optional && <span className="text-slate-400 font-normal"> (optional)</span>}</label>
            <input id={id(k)} ref={(el) => { refs.current[k] = el }} className="input min-h-11 sm:min-h-0" value={form[k]} disabled={busy}
              type={o.type || 'text'} inputMode={o.inputMode} autoComplete={o.autoComplete} placeholder={o.placeholder} maxLength={o.maxLength}
              dir={o.dir} onPaste={o.paste === false ? (e) => e.preventDefault() : undefined}
              onChange={(e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: '' })) }}
              data-testid={id(k)} {...errProps(id(k), errors[k])} />
            <FieldError id={`${id(k)}-error`} text={errors[k]} />
          </div>
        ))}
      </div>
      <div>
        <p className="label">Proof{!proof && <span className="text-slate-400 font-normal"> (optional)</span>}</p>
        {proof && <p className="text-xs text-slate-500 mb-1.5">{PROOF_HINT[group]}. A photo or a PDF, up to 8 MB.</p>}
        <div className="flex flex-col sm:flex-row gap-2">
          <label className="btn-secondary min-h-11 sm:min-h-0 justify-center cursor-pointer has-[:disabled]:opacity-60">
            <input type="file" accept="image/*" capture="environment" className="sr-only" onChange={pick} disabled={busy}
              ref={(el) => { refs.current.proof = el }} data-testid={`pf-camera-${group}`} {...errProps(id('proof'), errors.proof)} />
            <Camera size={15} aria-hidden="true" /> Take a Photo
          </label>
          <label className="btn-secondary min-h-11 sm:min-h-0 justify-center cursor-pointer has-[:disabled]:opacity-60">
            <input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" className="sr-only" onChange={pick} disabled={busy}
              data-testid={`pf-file-${group}`} />
            <Upload size={15} aria-hidden="true" /> Choose a File
          </label>
        </div>
        {file && <p className="mt-1 text-xs text-slate-600 break-all" data-testid={`pf-file-name-${group}`}>{file.name}</p>}
        <FieldError id={`${id('proof')}-error`} text={errors.proof} />
      </div>
      <div>
        <label htmlFor={id('note')} className="label">Note for HR <span className="text-slate-400 font-normal">(optional)</span></label>
        <input id={id('note')} ref={(el) => { refs.current.note = el }} className="input min-h-11 sm:min-h-0" value={note} maxLength={300}
          disabled={busy} onChange={(e) => setNote(e.target.value)} placeholder={group === 'name' ? 'e.g. After marriage' : ''} data-testid={id('note')} />
      </div>
      <FormError text={error} testid={`pf-error-${group}`} />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { if (confirmDiscard(dirty)) onClose() }} disabled={busy}>
          <X size={15} aria-hidden="true" /> Cancel
        </button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid={`pf-send-${group}`}>
          {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {busy ? 'Sending…' : 'Send to HR'}
        </button>
      </div>
    </form>
  )
}

function GroupRow({ group, data, open, onOpen, onClose }) {
  const refresh = useProfileRefresh()
  const pending = data.requests.find((r) => r.group === group && r.status === 'pending')
  const lastRejected = data.requests.find((r) => r.group === group && r.status !== 'pending')
  const cancel = useMutation({
    mutationFn: () => api.delete(`/api/profile/requests/${pending.id}`).then((r) => r.data),
    onSuccess: () => { toast.success('Request cancelled'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not cancel it').toast),
  })
  const now = valueText(group, data.current[group])
  return (
    <li className="p-4" data-testid={`pf-row-${group}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 flex items-center gap-1.5">
            {GROUP_LABELS[group]}{group === 'bank' && <Lock size={11} aria-label="private" />}
          </p>
          <p className={`text-sm break-words ${now ? 'text-slate-900' : 'text-slate-400 italic'}`} dir="auto" data-testid={`pf-now-${group}`}>
            {now || 'Not given yet'}
          </p>
        </div>
        {!pending && !open && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onOpen} data-testid={`pf-change-${group}`}
            aria-label={`Ask to change your ${GROUP_LABELS[group].toLowerCase()}`}>
            <Pencil size={14} aria-hidden="true" /> {now ? 'Ask to Change' : 'Add'}
          </button>
        )}
      </div>
      {pending && (
        <div className="mt-2 rounded-lg bg-amber-50 border border-amber-100 p-3 text-sm space-y-2" data-testid={`pf-pending-${group}`}>
          <div className="flex flex-wrap items-center gap-2">
            <RequestStatus status="pending" />
            <span className="text-xs text-slate-600">sent {fmtDay(pending.created_at)}</span>
          </div>
          <p className="text-slate-800 break-words" dir="auto">New: {valueText(group, pending.new_values)}</p>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" onClick={() => cancel.mutate()} disabled={cancel.isPending}
            data-testid={`pf-cancel-${group}`}>
            {cancel.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <X size={14} aria-hidden="true" />} Cancel the Request
          </button>
        </div>
      )}
      {!pending && lastRejected?.status === 'rejected' && (
        <p className="mt-2 text-xs text-red-700 break-words" role="status" data-testid={`pf-rejected-${group}`}>
          HR did not approve your last request ({fmtDay(lastRejected.decided_at)}): {lastRejected.reject_reason}
        </p>
      )}
      {open && <ChangeForm group={group} country={data.country} current={data.current[group]} onClose={onClose} />}
    </li>
  )
}

function PhoneInDirectory({ data }) {
  const refresh = useProfileRefresh()
  const on = !!data.employee.directory_show_phone
  const save = useMutation({
    mutationFn: (v) => api.put('/api/profile/me/settings', { directory_show_phone: v }).then((r) => r.data),
    onSuccess: (r) => { toast.success(r.directory_show_phone ? 'Colleagues can now see your phone' : 'Your phone is hidden from colleagues'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not save it').toast),
  })
  return (
    <div className="card p-4 flex items-start gap-3" data-testid="pf-directory">
      <Contact size={18} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="font-medium text-slate-900">Show My Phone in the Directory</p>
        <p className="text-xs text-slate-500">Off: only HR sees it. Your name, job and department are always shown.</p>
      </div>
      <button type="button" role="switch" aria-checked={on} aria-label="Show my phone in the Directory" disabled={save.isPending}
        onClick={() => save.mutate(!on)} data-testid="pf-directory-toggle"
        className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition ${on ? 'bg-brand-600' : 'bg-slate-300'} disabled:opacity-60`}>
        <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition ${on ? 'translate-x-6 rtl:-translate-x-6' : 'translate-x-1 rtl:-translate-x-1'}`} />
      </button>
    </div>
  )
}

// 43 C: others see "A Colleague" in my place on leaderboards (HR and my manager still see my name)
function NameOnBoards({ data }) {
  const refresh = useProfileRefresh()
  const hidden = !!data.employee.board_hidden
  const save = useMutation({
    mutationFn: (v) => api.put('/api/profile/me/settings', { board_hidden: v }).then((r) => r.data),
    onSuccess: (r) => { toast.success(r.board_hidden ? 'Colleagues now see "A Colleague" in your place' : 'Your name is shown on leaderboards'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not save it').toast),
  })
  return (
    <div className="card p-4 flex items-start gap-3" data-testid="pf-boards">
      <Trophy size={18} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="font-medium text-slate-900">Hide My Name on Leaderboards</p>
        <p className="text-xs text-slate-500">On: colleagues see "A Colleague" in your place. HR and your manager still see your name.</p>
      </div>
      <button type="button" role="switch" aria-checked={hidden} aria-label="Hide my name on leaderboards" disabled={save.isPending}
        onClick={() => save.mutate(!hidden)} data-testid="pf-boards-toggle"
        className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition ${hidden ? 'bg-brand-600' : 'bg-slate-300'} disabled:opacity-60`}>
        <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition ${hidden ? 'translate-x-6 rtl:-translate-x-6' : 'translate-x-1 rtl:-translate-x-1'}`} />
      </button>
    </div>
  )
}

/* Roadmap 18 D: my email and phone, verified or not; "Verify" sends a 6-digit code to it */
function VerifyCard({ email, phone, emailVerified, phoneVerified }) {
  const qc = useQueryClient()
  const { clearVerifyEmail } = useAuth()
  if (!email && !phone) return null
  const done = (channel) => {
    if (channel === 'email') clearVerifyEmail()
    qc.invalidateQueries({ queryKey: ['profile-me'] })
    qc.invalidateQueries({ queryKey: ['security-me'] })
  }
  return (
    <div className="card px-4" data-testid="pf-verify">
      <ul className="divide-y divide-slate-100">
        {email && <VerifyContact channel="email" masked={email} verified={emailVerified} onVerified={() => done('email')} />}
        {phone && <VerifyContact channel="phone" masked={phone} verified={phoneVerified} onVerified={() => done('phone')} />}
      </ul>
    </div>
  )
}

export default function MyProfile() {
  const { t } = useI18n()
  const [open, setOpen] = useState(null)
  const q = useQuery({ queryKey: ['profile-me'], queryFn: () => api.get('/api/profile/me').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load your profile" testId="pf-load-error" />
  const d = q.data
  const e = d.employee
  const history = d.requests.filter((r) => r.status !== 'pending')
  return (
    <div className="space-y-4 max-w-3xl" data-testid="myprofile-page">
      <div className="card p-4 flex items-center gap-3">
        <Avatar name={e.name} />
        <div className="min-w-0">
          <h1 className="page-title break-words" data-testid="pf-name">{e.name}</h1>
          <p className="text-sm text-slate-600 break-words">
            {[e.designation, e.department].filter(Boolean).join(' · ') || 'No job title yet'}
            {e.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-500" dir="ltr">#{e.employee_code}</span>}
          </p>
          {e.email && (
            <p className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500 break-all">
              <span dir="ltr">{e.email}</span> <VerifiedBadge verified={e.email_verified} testid="pf-email-verified" />
            </p>
          )}
        </div>
      </div>
      <VerifyCard email={e.email} phone={d.current?.phone?.phone} emailVerified={!!e.email_verified} phoneVerified={!!e.phone_verified} />
      <p className="flex items-start gap-1.5 text-sm text-slate-600">
        <Info size={15} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
        HR approves a change before it shows here. A new name or bank account needs proof.
      </p>
      <ul className="card divide-y divide-slate-100" data-testid="pf-groups">
        {GROUP_ORDER.map((g) => (
          <GroupRow key={g} group={g} data={d} open={open === g} onOpen={() => setOpen(g)} onClose={() => setOpen(null)} />
        ))}
      </ul>
      <PhoneInDirectory data={d} />
      <NameOnBoards data={d} />
      <CelebrationSettings />
      <PhoneNotifications />
      <CalendarFeeds />
      <ConnectedApps />
      <div className="flex flex-wrap gap-2 text-sm">
        <Link to="/directory" className="btn-secondary min-h-11 sm:min-h-0"><Contact size={15} aria-hidden="true" /> Directory</Link>
        <Link to="/org-chart" className="btn-secondary min-h-11 sm:min-h-0"><GitFork size={15} aria-hidden="true" /> Org Chart</Link>
        <Link to="/privacy" className="btn-secondary min-h-11 sm:min-h-0"><ShieldCheck size={15} aria-hidden="true" /> Privacy and My Data</Link>
        <Link to="/security" className="btn-secondary min-h-11 sm:min-h-0"><Lock size={15} aria-hidden="true" /> Sign-in Security</Link>
        <Link to="/install-app" className="btn-secondary min-h-11 sm:min-h-0" data-testid="pf-install-app"><Smartphone size={15} aria-hidden="true" /> {t('app.install.title')}</Link>
      </div>
      {history.length > 0 && (
        <details className="card p-4" data-testid="pf-history">
          <summary className="cursor-pointer font-medium text-slate-900 flex items-center gap-1.5 min-h-11 sm:min-h-0">
            <History size={15} aria-hidden="true" /> Earlier Requests ({history.length})
          </summary>
          <ul className="mt-3 space-y-2">
            {history.map((r) => (
              <li key={r.id} className="text-sm flex flex-wrap items-center gap-2" data-testid={`pf-hist-${r.id}`}>
                <RequestStatus status={r.status} />
                <span className="font-medium [overflow-wrap:anywhere]">{r.label}</span>
                <span className="text-slate-600 break-words min-w-0" dir="auto">{valueText(r.group, r.new_values)}</span>
                <span className="text-xs text-slate-500">{fmtDay(r.decided_at || r.created_at)}</span>
                {r.proof && <FileButton url={r.proof.url} name={r.proof.name} title={`Proof: ${r.label}`} label="Proof" className="!py-1" />}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
