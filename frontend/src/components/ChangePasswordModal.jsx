import { useState } from 'react'
import { X, Loader2, Eye, EyeOff } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText, fieldErrors } from '../services/errors'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'
import { FormError } from './expenseCommon'
import { setRefresh } from '../native'   // 34 E2

// The server's map of its field names to this form's
const SERVER_FIELD = { current_password: 'current', new_password: 'next' }

function Err({ id, text }) {
  return text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null
}

// Change your own password. The backend signs out every other session and
// returns a fresh one for this browser, so the person stays signed in here.
//
// `forced` (Phase 8 A): first sign-in with a temporary password. Rendered in
// place (no backdrop), with no close or cancel: the person cannot go on
// without setting their own password. `onDone` runs after a successful change.
export default function ChangePasswordModal({ onClose, forced = false, onDone }) {
  const [form, setForm] = useState({ current: '', next: '', confirm: '' })
  const [show, setShow] = useState(false)
  const [saving, setSaving] = useState(false)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setErrors((x) => ({ ...x, [key]: '' })) }
  const dirty = !!(form.current || form.next || form.confirm)
  const close = () => { if (!forced && confirmDiscard(dirty)) onClose?.() }

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    const errs = checkForm(form, {
      current: { required: true, requiredText: 'Enter your current password' },
      next: { required: true, requiredText: 'Choose a new password', min: 10 },
      confirm: { required: true, requiredText: 'Type the new password again' },
    })
    if (!errs.confirm && !errs.next && form.next !== form.confirm) errs.confirm = 'The new passwords do not match'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    setSaving(true)
    try {
      const { data } = await api.post('/api/auth/change-password', {
        current_password: form.current,
        new_password: form.next,
      })
      localStorage.setItem('token', data.access_token)
      setRefresh(data.refresh_token)
      toast.success(forced ? 'Password changed. You can continue.' : 'Password changed. Other devices have been signed out.')
      onDone?.(data)
      if (!forced) onClose?.()
    } catch (err) {
      const fe = Object.fromEntries(Object.entries(fieldErrors(err)).filter(([k]) => SERVER_FIELD[k]).map(([k, v]) => [SERVER_FIELD[k], v]))
      setErrors(fe)
      if (Object.keys(fe).length) focusFirstError()
      else setError(errorText(err, 'Could not change the password'))
    } finally {
      setSaving(false)
    }
  }

  const card = (
    <div className="bg-white rounded-2xl shadow-pop w-full max-w-md max-h-[90dvh] overflow-y-auto"
      role={forced ? undefined : 'dialog'} aria-modal={forced ? undefined : true} aria-labelledby="cp-title">
      <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
        <div>
          <h2 id="cp-title" className="text-base font-semibold text-slate-900">{forced ? 'Set Your Own Password' : 'Change Password'}</h2>
          <p className="text-sm text-slate-500 mt-0.5">
            {forced
              ? 'You signed in with a temporary password. Choose a new one to continue.'
              : 'You stay signed in here; other devices are signed out.'}
          </p>
        </div>
        {!forced && (
          <button type="button" onClick={close} className="p-1 -me-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        )}
      </div>
      <form onSubmit={submit} noValidate className="px-6 py-5 space-y-4" data-testid="change-password-form">
        <div>
          <label className="label label-req" htmlFor="cp-current">
            Current password{forced && <span className="font-normal text-slate-400"> (the temporary one you were given)</span>}
          </label>
          <input id="cp-current" type={show ? 'text' : 'password'} required autoComplete="current-password"
            value={form.current} onChange={set('current')} className="input" {...invalidProps('cp-current', errors.current)} />
          <Err id="cp-current" text={errors.current} />
        </div>
        <div>
          <label className="label label-req" htmlFor="cp-new">New password <span className="font-normal text-slate-400">(at least 10 characters, not a common one)</span></label>
          <div className="relative">
            <input id="cp-new" type={show ? 'text' : 'password'} required minLength={10} autoComplete="new-password"
              value={form.next} onChange={set('next')} className="input pe-10" {...invalidProps('cp-new', errors.next)} />
            <button type="button" onClick={() => setShow((v) => !v)}
              className="absolute inset-y-0 end-0 px-3 text-slate-400 hover:text-slate-600"
              aria-label={show ? 'Hide passwords' : 'Show passwords'}>
              {show ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </div>
          <Err id="cp-new" text={errors.next} />
        </div>
        <div>
          <label className="label label-req" htmlFor="cp-confirm">Confirm new password</label>
          <input id="cp-confirm" type={show ? 'text' : 'password'} required minLength={10} autoComplete="new-password"
            value={form.confirm} onChange={set('confirm')} className="input" {...invalidProps('cp-confirm', errors.confirm)} />
          <Err id="cp-confirm" text={errors.confirm} />
        </div>
        {!forced && (
          <p className="text-xs text-slate-500">
            Never had a password, or forgot it? Ask an HR Head to reset it from the Employees page.
          </p>
        )}
        <FormError text={error} testid="change-password-error" />
        <div className="flex justify-end gap-2 pt-1">
          {!forced && <button type="button" onClick={close} className="btn-secondary">Cancel</button>}
          <button type="submit" disabled={saving} className="btn-primary">
            {saving && <Loader2 size={15} className="animate-spin" />}
            {saving ? 'Saving…' : forced ? 'Set Password' : 'Change Password'}
          </button>
        </div>
      </form>
    </div>
  )

  if (forced) return card
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()} onKeyDown={(e) => e.key === 'Escape' && close()}>
      {card}
    </div>
  )
}
