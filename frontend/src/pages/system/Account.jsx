import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import sys from '../../services/systemApi'
import { fieldErrors } from '../../services/errors'
import { focusFirstError, invalidProps } from '../../services/validate'
import { FieldError } from '../../components/journeyCommon'
import { msg, when } from '../../components/system/sysCommon'

export default function Account({ me }) {
  const qc = useQueryClient()
  const [setup, setSetup] = useState(null)
  const [code, setCode] = useState('')
  const [pw, setPw] = useState('')
  const [pwErr, setPwErr] = useState('')
  const start = useMutation({ mutationFn: () => sys.post('/api/system/me/app/start').then((r) => r.data), onSuccess: setSetup, onError: (e) => toast.error(msg(e, 'Could not start the set-up')) })
  const confirm = useMutation({
    mutationFn: () => sys.post('/api/system/me/app/confirm', { setup_token: setup.setup_token, code }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sys'] }); setSetup(null); setCode(''); toast.success('Authenticator app is on') },
    onError: (e) => toast.error(msg(e, 'That code is not right.')),
  })
  const off = useMutation({
    mutationFn: () => sys.post('/api/system/me/app/disable', { password: pw }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sys'] }); setPw(''); setPwErr(''); toast.success('Back to codes by email') },
    onError: (e) => {
      const m = fieldErrors(e).password
      if (m) { setPwErr(m); focusFirstError() }
      toast.error(msg(e, 'Could not remove the authenticator app'))
    },
  })
  return (
    <section className="grid gap-4 md:grid-cols-2">
      <div className="card p-5 space-y-2">
        <h2 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{me.name}</h2>
        <p className="text-sm text-slate-600 [overflow-wrap:anywhere]" dir="ltr">{me.email}</p>
        <p className="text-xs text-slate-500">Last sign-in: {when(me.last_login_at)}</p>
        {!me.email_ready && <p className="text-xs text-amber-800 bg-amber-50 rounded-lg px-3 py-2">Email (SMTP) is not set up on this server: invitations show a link to copy, and sign-in codes go to the server log (test stacks only).</p>}
        {!me.public_url_set && <p className="text-xs text-amber-800 bg-amber-50 rounded-lg px-3 py-2">PUBLIC_APP_URL is not set: links use the address you opened this console with.</p>}
      </div>
      <div className="card p-5 space-y-3">
        <h2 className="font-semibold text-slate-900">Two-step Sign-in</h2>
        <p className="text-sm text-slate-600">Every sign-in asks for a code sent to your email. You can also use an authenticator app.</p>
        {me.app ? (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); off.mutate() }}>
            <p className="text-sm text-emerald-700">Authenticator app: on</p>
            <label className="label" htmlFor="acc-pw">Your Password, To Remove It</label>
            <input id="acc-pw" type="password" className="input" maxLength={200} value={pw} onChange={(e) => { setPw(e.target.value); setPwErr('') }} autoComplete="current-password" dir="ltr" {...invalidProps('acc-pw', pwErr)} />
            <FieldError id="acc-pw-error" text={pwErr} />
            <button type="submit" className="btn-secondary min-h-11" disabled={!pw || off.isPending}>{off.isPending ? 'Removing…' : 'Remove the Authenticator App'}</button>
          </form>
        ) : setup ? (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); confirm.mutate() }}>
            <img src={setup.qr} alt="QR code for the authenticator app" className="h-44 w-44" />
            <p className="text-xs text-slate-500">Or type this key: <span className="font-mono break-all" dir="ltr">{setup.secret}</span></p>
            <label className="label" htmlFor="acc-code">The 6-digit Code From the App</label>
            <input id="acc-code" className="input font-mono" inputMode="numeric" autoComplete="one-time-code" maxLength={6} dir="ltr" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
            <button type="submit" className="btn-primary min-h-11" disabled={code.length !== 6 || confirm.isPending}>{confirm.isPending ? 'Turning On…' : 'Turn On'}</button>
          </form>
        ) : (
          <button type="button" className="btn-secondary min-h-11" onClick={() => start.mutate()} disabled={start.isPending}>Set Up an Authenticator App</button>
        )}
      </div>
    </section>
  )
}
