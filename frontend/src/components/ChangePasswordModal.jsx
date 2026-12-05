import { useState } from 'react'
import { X, Loader2, Eye, EyeOff } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { setRefresh } from '../native'   // 34 E2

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
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })
  const close = () => { if (!forced) onClose?.() }

  const submit = async (e) => {
    e.preventDefault()
    if (form.next !== form.confirm) return toast.error('The new passwords do not match')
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
      close()
    } catch (err) {
      toast.error(errorText(err))
    } finally {
      setSaving(false)
    }
  }

  const card = (
    <div className="bg-white rounded-2xl shadow-pop w-full max-w-md">
      <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
        <div>
          <h2 className="text-base font-semibold text-slate-900">{forced ? 'Set your own password' : 'Change password'}</h2>
          <p className="text-sm text-slate-500 mt-0.5">
            {forced
              ? 'You signed in with a temporary password. Choose a new one to continue.'
              : 'You stay signed in here; other devices are signed out.'}
          </p>
        </div>
        {!forced && (
          <button onClick={close} className="p-1 -me-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        )}
      </div>
      <form onSubmit={submit} className="px-6 py-5 space-y-4" data-testid="change-password-form">
        <div>
          <label className="label" htmlFor="cp-current">
            Current password{forced && <span className="font-normal text-slate-400"> (the temporary one you were given)</span>}
          </label>
          <input id="cp-current" type={show ? 'text' : 'password'} required autoComplete="current-password"
            value={form.current} onChange={set('current')} className="input" />
        </div>
        <div>
          <label className="label" htmlFor="cp-new">New password <span className="font-normal text-slate-400">(at least 10 characters, not a common one)</span></label>
          <div className="relative">
            <input id="cp-new" type={show ? 'text' : 'password'} required minLength={10} autoComplete="new-password"
              value={form.next} onChange={set('next')} className="input pe-10" />
            <button type="button" onClick={() => setShow((v) => !v)}
              className="absolute inset-y-0 end-0 px-3 text-slate-400 hover:text-slate-600"
              aria-label={show ? 'Hide passwords' : 'Show passwords'}>
              {show ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </div>
        </div>
        <div>
          <label className="label" htmlFor="cp-confirm">Confirm new password</label>
          <input id="cp-confirm" type={show ? 'text' : 'password'} required minLength={10} autoComplete="new-password"
            value={form.confirm} onChange={set('confirm')} className="input" />
        </div>
        {!forced && (
          <p className="text-xs text-slate-500">
            Never had a password, or forgot it? Ask an HR Head to reset it from the Employees page.
          </p>
        )}
        <div className="flex justify-end gap-2 pt-1">
          {!forced && <button type="button" onClick={close} className="btn-secondary">Cancel</button>}
          <button type="submit" disabled={saving} className="btn-primary">
            {saving && <Loader2 size={15} className="animate-spin" />}
            {saving ? 'Saving…' : forced ? 'Set password' : 'Change password'}
          </button>
        </div>
      </form>
    </div>
  )

  if (forced) return card
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      {card}
    </div>
  )
}
