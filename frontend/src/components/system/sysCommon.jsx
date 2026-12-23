// The System Console's shared pieces: errors, fields, status chips, dialogs with a Tab trap, list states
import { useId, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { CheckCircle2, Copy } from 'lucide-react'
import sys from '../../services/systemApi'
import { fieldErrors } from '../../services/errors'
import { FieldError } from '../journeyCommon'
import { Modal } from '../salaryCommon'
import { ConfirmDialog } from '../hiringCommon'

export function msg(err, fallback = 'Something went wrong') {
  const d = err?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => `${x.loc?.[x.loc.length - 1] || ''}: ${(x.msg || '').replace(/^value error,\s*/i, '')}`).join('; ')
  if (!err?.response) return 'Cannot reach the server'
  return fallback
}

// Server field errors under their fields ("modules_off.0" under modules_off, "meta.api_version" when shown); the rest as one message
export function split(err, shown, fallback) {
  const fields = Object.fromEntries(Object.entries(fieldErrors(err)).map(([k, v]) => [shown.includes(k) ? k : k.split('.')[0], v]))
  const hidden = Object.keys(fields).some((k) => !shown.includes(k))
  return { fields, text: Object.keys(fields).length && !hidden ? '' : msg(err, fallback) }
}

export function Field({ id, label, req, err, hint, children }) {
  return (
    <div>
      <label className={`label ${req ? 'label-req' : ''}`} htmlFor={id}>{label}</label>
      {children}
      {hint && <p className="text-xs text-slate-500 mt-1">{hint}</p>}
      <FieldError id={`${id}-error`} text={err} />
    </div>
  )
}

export const NAME = { required: true, requiredText: 'Write the name', min: 2, max: 120 }
export const EMAIL = { required: true, requiredText: 'Write the email', pattern: 'email' }

export const localToday = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

// One date style in the console: "21 Dec 2026, 14:05"
const WHEN = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
export const when = (iso) => (iso ? WHEN.format(new Date(iso)) : '—')

export function Status({ s, testid }) {
  const map = {
    active: ['Active', 'bg-emerald-50 text-emerald-700'], inactive: ['Turned Off', 'bg-slate-100 text-slate-600'],
    invited: ['Invited', 'bg-brand-50 text-brand-700'], link_expired: ['Link Expired', 'bg-amber-50 text-amber-800'],
    good: ['Good', 'bg-emerald-50 text-emerald-700'], attention: ['Needs Attention', 'bg-amber-50 text-amber-800'],
    not_set_up: ['Not Set Up', 'bg-brand-50 text-brand-700'], off: ['Turned Off', 'bg-slate-100 text-slate-600'],
    down: ['Down', 'bg-red-50 text-red-700'],
  }
  const [label, cls] = map[s] || [s, 'bg-slate-100 text-slate-600']
  return <span className={`chip ${cls}`} data-testid={testid}>{label}</span>
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

// Keeps Tab inside the dialog it wraps (the shared Modal has Esc and focus in / back, not the trap)
export function TabTrap({ children }) {
  const ref = useRef(null)
  const onKeyDown = (e) => {
    if (e.key !== 'Tab' || e.defaultPrevented || !ref.current) return
    const items = [...ref.current.querySelectorAll(FOCUSABLE)].filter((el) => el.getClientRects().length)
    if (!items.length) return
    const first = items[0]
    const last = items[items.length - 1]
    if (e.shiftKey && (document.activeElement === first || !ref.current.contains(document.activeElement))) { e.preventDefault(); last.focus() }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
  }
  return <div ref={ref} className="contents" onKeyDown={onKeyDown}>{children}</div>
}

export function SysModal({ title, onClose, children, testid, wide }) {
  const id = useId()
  return <TabTrap><Modal title={title} titleId={`sys-dlg-${id}`} onClose={onClose} testid={testid} wide={wide}>{children}</Modal></TabTrap>
}

// "Turn Off <name>?" before a company, site, Admin or root is switched off
export function OffConfirm({ title, children, busy, onConfirm, onClose }) {
  return (
    <TabTrap>
      <ConfirmDialog title={title} danger busy={busy} confirmLabel={busy ? 'Turning Off…' : 'Turn Off'} onConfirm={onConfirm} onClose={onClose} testid="sys-off-confirm">
        {children}
      </ConfirmDialog>
    </TabTrap>
  )
}

// A 44 px icon button with its name for screen readers and a tooltip
export function IconBtn({ label, title, onClick, children, testid, tone = 'text-slate-500 hover:text-slate-800' }) {
  return (
    <button type="button" className={`inline-flex h-11 w-11 items-center justify-center rounded-lg hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 ${tone}`}
      title={title || label} aria-label={label} onClick={onClick} data-testid={testid}>{children}</button>
  )
}

// Grey rows shaped like the table while it loads
export function SkeletonRows({ cols, rows = 3 }) {
  return Array.from({ length: rows }, (_, r) => (
    <tr key={r} aria-hidden="true" data-testid={r === 0 ? 'sys-skeleton' : undefined}>
      {Array.from({ length: cols }, (__, c) => (
        <td key={c} className="px-3 py-3"><div className={`h-3.5 animate-pulse rounded bg-slate-100 motion-reduce:animate-none ${c === 0 ? 'w-40' : 'w-16'}`} /></td>
      ))}
    </tr>
  ))
}

export const useCompanies = () => useQuery({ queryKey: ['sys', 'companies'], queryFn: () => sys.get('/api/system/companies').then((r) => r.data) })
export const useKinds = () => useQuery({ queryKey: ['sys', 'company-kinds'], queryFn: () => sys.get('/api/system/company-kinds').then((r) => r.data), staleTime: 10 * 60_000 })
export const useFactories = (company = '') => useQuery({
  queryKey: ['sys', 'factories', company],
  queryFn: () => sys.get('/api/system/factories', { params: company ? { company_id: company } : {} }).then((r) => r.data),
})
export const useProfileCatalog = () => useQuery({ queryKey: ['sys', 'profile-catalog'], queryFn: () => sys.get('/api/system/profile-catalog').then((r) => r.data), staleTime: 10 * 60_000 })

// 56 C: a company's own limits (the server's keys and highest numbers) and how full each one is
export const LIMITS = [
  { key: 'employees', label: 'Active Employees', short: 'Employees', max: 1_000_000 },
  { key: 'sites', label: 'Sites', short: 'Sites', max: 10_000 },
  { key: 'hr', label: 'HR Accounts', short: 'HR Accounts', max: 10_000 },
]
export const limitState = (used, limit) => (!limit ? 'none' : used > limit ? 'over' : used === limit ? 'full' : used * 10 >= limit * 9 ? 'near' : 'ok')
// state: [word, text tone, bar tone]
export const LIMIT_TONE = {
  near: ['Near Limit', 'text-amber-800', 'bg-amber-500'], full: ['Full', 'text-red-700', 'bg-red-500'], over: ['Over Limit', 'text-red-700', 'bg-red-500'],
}

export const kindLabel = (kinds, key) => kinds?.kinds?.find((k) => k.key === (key || 'all'))?.label || ''
export const presetLabel = (cat, key) => cat?.presets?.find((p) => p.key === key)?.label
  || (key ? key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()) : '')

/* After an invitation: emailed, or the link to copy when email isn't set up */
export function InviteResult({ name, email, invite, onClose }) {
  const copy = async () => {
    try { await navigator.clipboard.writeText(invite.url); toast.success('Link copied') } catch { toast.error('Copy failed: select the link') }
  }
  return (
    <SysModal title="Invitation" onClose={onClose}>
      <div className="space-y-4">
        <p className="flex items-center gap-2 text-sm text-emerald-700 [overflow-wrap:anywhere]"><CheckCircle2 size={18} className="shrink-0" aria-hidden="true" /> <span><bdi>{name}</bdi>'s account is ready.</span></p>
        {invite.emailed ? (
          <p className="text-sm text-slate-700 [overflow-wrap:anywhere]">We emailed <b dir="ltr">{email}</b> a link to set the password. It works for 2 days; after that they can ask for a new one.</p>
        ) : (
          <>
            <p className="text-sm text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Email is not set up, so nothing was sent. Share this link privately. It works once, for 2 days.</p>
            {invite.url
              ? <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs break-all select-all" dir="ltr" data-testid="sys-invite-url">{invite.url}</div>
              : <p className="text-sm text-red-600">No link could be made: set PUBLIC_APP_URL on the server.</p>}
          </>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          {!invite.emailed && invite.url && <button type="button" className="btn-secondary" onClick={copy}><Copy size={15} aria-hidden="true" /> Copy Link</button>}
          <button type="button" className="btn-primary" onClick={onClose}>Done</button>
        </div>
      </div>
    </SysModal>
  )
}
