import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Archive, BellRing, Check, Loader2, Mail, RefreshCw, Send, ShieldCheck } from 'lucide-react'
import sys from '../../services/systemApi'
import { checkField, checkForm, focusFirstError, invalidProps } from '../../services/validate'
import { FormError } from '../../components/expenseCommon'
import { FieldError } from '../../components/journeyCommon'
import { ConfirmDialog } from '../../components/hiringCommon'
import { BackupBody, BackupChip, Chip } from '../../components/SystemHealth'
import { Field, TabTrap, msg, split } from '../../components/system/sysCommon'
import { SecretInput, SettingsCard, Source, TestResult, jumpTo, ownPassword, settingsKey, useSetting } from './SettingsParts'

/* 57: the mail server, where IT alerts go, the virus scanner and the backups' state, for the whole install */
const BASE = '/api/system/settings'
const PORT = { required: true, label: 'Port', number: true, integer: true, minNum: 1, maxNum: 65535 }

function Busy({ on, idle: Icon, children }) {
  return <>{on ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Icon size={15} aria-hidden="true" />} {children}</>
}

// A yes / no question before a change that undoes what is set here
function Ask({ ask, busy, onClose, onConfirm, testid }) {
  return (
    <TabTrap>
      <ConfirmDialog title={ask.title} danger={ask.danger} busy={busy} confirmLabel={busy ? 'Saving…' : ask.confirmLabel} onClose={onClose} onConfirm={onConfirm} testid={testid}>
        <p>{ask.text}</p>
      </ConfirmDialog>
    </TabTrap>
  )
}

/* ───────────────────────────── Email (SMTP) */
const emailForm = (d) => ({ host: d.host || '', port: String(d.port || 587), user: d.user || '', from_name: d.from_name || '', security: d.security || 'starttls' })

function EmailForm({ d, keep }) {
  const ref = useRef(null)
  const [f, setF] = useState(() => emailForm(d))
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [asking, setAsking] = useState(false)
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })); setFormErr('') }
  // the usual port follows the security, unless the root typed another one
  const setSecurity = (v) => { set('security', v); if (['587', '465'].includes(f.port)) set('port', v === 'ssl' ? '465' : '587') }
  const saved = (v, words) => { keep(v); setF(emailForm(v)); setPassword(''); setErrors({}); setFormErr(''); toast.success(words) }
  const save = useMutation({
    mutationFn: (b) => sys.put(`${BASE}/email`, b).then((r) => r.data),
    onSuccess: (v) => saved(v, 'Email saved: the mail server accepted the sign-in'),
    onError: (e) => {
      const x = split(e, ['host', 'port', 'user', 'password', 'from_name', 'security'], 'Could not save the email settings')
      const own = ownPassword(e, { "mail server's password": 'password' })
      setErrors(own || x.fields); setFormErr(own ? '' : x.text); toast.error(msg(e, 'Could not save the email settings')); focusFirstError(ref.current)
    },
  })
  const toEnv = useMutation({
    mutationFn: () => sys.delete(`${BASE}/email`).then((r) => r.data),
    onSuccess: (v) => { setAsking(false); saved(v, 'Email uses the .env values again') },
    onError: (e) => { setAsking(false); toast.error(msg(e, 'Could not go back to the .env values')) },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, {
      host: { required: true, requiredText: 'Type the mail server, like smtp.gmail.com', max: 253 },
      port: PORT, user: { required: true, requiredText: 'Type the user name the server signs in with', max: 254 }, from_name: { max: 80 },
    })
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(ref.current); return }
    save.mutate({ host: f.host.trim(), port: Number(f.port), user: f.user.trim(), from_name: f.from_name.trim() || 'HR Manager', security: f.security,
      ...(password ? { password } : {}) })
  }
  const env = d.env || {}
  return (
    <form ref={ref} className="space-y-3" noValidate onSubmit={submit} data-testid="set-email-form">
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_7rem]">
        <Field id="set-email-host" label="Mail Server" req err={errors.host}>
          <input id="set-email-host" className="input font-mono text-xs" dir="ltr" autoComplete="off" spellCheck={false} maxLength={253} placeholder="smtp.gmail.com"
            value={f.host} onChange={(e) => set('host', e.target.value)} data-testid="set-email-host" {...invalidProps('set-email-host', errors.host)} />
        </Field>
        <Field id="set-email-port" label="Port" req err={errors.port}>
          <input id="set-email-port" className="input tabular-nums" inputMode="numeric" dir="ltr" maxLength={5} value={f.port}
            onChange={(e) => set('port', e.target.value.replace(/\D/g, ''))} data-testid="set-email-port" {...invalidProps('set-email-port', errors.port)} />
        </Field>
      </div>
      <fieldset>
        <legend className="label">Security</legend>
        <div className="flex flex-wrap gap-x-5">
          {[['starttls', 'STARTTLS (port 587)'], ['ssl', 'SSL (port 465)']].map(([v, l]) => (
            <label key={v} className="flex min-h-11 items-center gap-2 text-sm text-slate-700 sm:min-h-8">
              <input type="radio" name="set-email-security" className="h-4 w-4" checked={f.security === v} onChange={() => setSecurity(v)} data-testid={`set-email-security-${v}`} /> {l}
            </label>
          ))}
        </div>
        <FieldError id="set-email-security-error" text={errors.security} />
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="set-email-user" label="User Name" req err={errors.user}>
          <input id="set-email-user" className="input" dir="ltr" autoComplete="off" spellCheck={false} maxLength={254} placeholder="hr@company.com"
            value={f.user} onChange={(e) => set('user', e.target.value)} data-testid="set-email-user" {...invalidProps('set-email-user', errors.user)} />
        </Field>
        <SecretInput id="set-email-password" label="Password" saved={d.password_set} value={password} maxLength={256} testid="set-email-password"
          onChange={(v) => { setPassword(v); setErrors((x) => ({ ...x, password: undefined })) }} err={errors.password}
          keepText="Leave empty to keep it (same server and user)" />
      </div>
      <Field id="set-email-from" label="From Name" err={errors.from_name} hint="The name people see on the emails, like HR Manager.">
        <input id="set-email-from" className="input" maxLength={80} value={f.from_name} onChange={(e) => set('from_name', e.target.value)} data-testid="set-email-from" {...invalidProps('set-email-from', errors.from_name)} />
      </Field>
      <p className="text-xs text-slate-500" data-testid="set-email-note">Your own sign-in codes come by this email, so the server is checked before it is saved.</p>
      {env.host && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">In .env: <span className="font-mono" dir="ltr">{env.host}:{env.port}</span>{env.user ? <> as <span className="font-mono" dir="ltr">{env.user}</span></> : ''}{env.password_set ? ', with a password' : ', no password'}.</p>}
      <FormError text={formErr} testid="set-email-error" />
      <div className="flex flex-wrap justify-end gap-2">
        {d.source === 'app' && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAsking(true)} data-testid="set-email-env">Use .env Values</button>}
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="set-email-save">
          <Busy on={save.isPending} idle={Check}>{save.isPending ? 'Checking the Server…' : 'Check and Save'}</Busy></button>
      </div>
      {asking && (
        <Ask busy={toEnv.isPending} onClose={() => setAsking(false)} onConfirm={() => toEnv.mutate()} testid="set-email-env-confirm"
          ask={{ title: 'Use the .env Values?', confirmLabel: 'Use .env Values', text: `The mail server set here and its password are removed; email goes through ${env.host || 'the .env server (none is set there)'} again.` }} />
      )}
    </form>
  )
}

function EmailTest({ ready }) {
  const [to, setTo] = useState('')
  const [err, setErr] = useState('')
  const [result, setResult] = useState(null)
  const send = useMutation({
    mutationFn: () => sys.post(`${BASE}/email/test`, { to: to.trim() }).then((r) => r.data),
    onSuccess: (r) => setResult({ ok: r.ok, text: r.ok ? `Sent to ${to.trim()}. Check that inbox (and its spam folder).` : `Not sent: ${r.error}` }),
    onError: (e) => { const x = split(e, ['to'], 'Could not send the test email'); if (x.fields.to) { setErr(x.fields.to); setResult(null) } else setResult({ ok: false, text: x.text }) },
  })
  const submit = (e) => {
    e.preventDefault()
    const m = checkField(to, { required: true, requiredText: 'Type the address to send it to', pattern: 'email' })
    setErr(m); setResult(null)
    if (m) { document.getElementById('set-email-to')?.focus(); return }
    send.mutate()
  }
  return (
    <form className="space-y-2 border-t border-slate-100 pt-3" noValidate onSubmit={submit} data-testid="set-email-test">
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-0 flex-1 basis-56">
          <label className="label label-req" htmlFor="set-email-to">Send a Test Email To</label>
          <input id="set-email-to" type="email" className="input min-h-11 sm:min-h-0" dir="ltr" autoComplete="off" maxLength={254} placeholder="you@company.com"
            value={to} onChange={(e) => { setTo(e.target.value); setErr('') }} data-testid="set-email-to" {...invalidProps('set-email-to', err)} />
        </div>
        <button type="submit" className="btn-secondary min-h-11 sm:min-h-0" disabled={send.isPending || !ready} data-testid="set-email-test-send">
          <Busy on={send.isPending} idle={Send}>{send.isPending ? 'Sending…' : 'Send Test Email'}</Busy></button>
      </div>
      <FieldError id="set-email-to-error" text={err} />
      {!ready && <p className="text-xs text-slate-500">Save a mail server first.</p>}
      <TestResult r={result} testid="set-email-result" />
    </form>
  )
}

export function EmailCard() {
  const qc = useQueryClient()
  const q = useSetting('email')
  const d = q.data
  const keep = (v) => { qc.setQueryData(settingsKey('email'), v); qc.invalidateQueries({ queryKey: settingsKey('alerts') }) }
  return (
    <SettingsCard id="email" icon={Mail} title="Email (SMTP)" q={q} fallback="Could not load the email settings"
      text="Sign-in codes, invitations, payslips and alerts go out through this mail server, for every company."
      status={d && <><Source s={d.source} testid="set-email-source" /><Chip status={d.ready ? 'ok' : 'degraded'} label={d.ready ? 'Ready' : 'Not Set Up'} /></>}>
      {(data) => (
        <div className="space-y-4">
          <EmailForm key={`${data.source}-${data.host}-${data.user}`} d={data} keep={keep} />
          <EmailTest ready={data.ready} />
        </div>
      )}
    </SettingsCard>
  )
}

/* ───────────────────────────── Alerts to IT */
const alertChoice = (d) => (d.source === 'env' ? 'env' : d.it_email ? 'email' : 'app')

function AlertsForm({ d, keep }) {
  const ref = useRef(null)
  const [choice, setChoice] = useState(() => alertChoice(d))
  const [email, setEmail] = useState(d.source === 'app' ? d.it_email || '' : '')
  const [err, setErr] = useState('')
  const [formErr, setFormErr] = useState('')
  const save = useMutation({
    mutationFn: (b) => sys.put(`${BASE}/alerts`, b).then((r) => r.data),
    onSuccess: (v) => { keep(v); setFormErr(''); toast.success(v.it_email ? `IT alerts go to ${v.it_email}` : 'IT alerts stay in the app') },
    onError: (e) => {
      const x = split(e, ['it_email'], 'Could not save where alerts go')
      setErr(x.fields.it_email || ''); setFormErr(x.text); toast.error(msg(e, 'Could not save where alerts go')); focusFirstError(ref.current)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    setFormErr('')
    if (choice === 'email') {
      const m = checkField(email, { required: true, requiredText: "Type IT's email address", pattern: 'email' })
      setErr(m)
      if (m) { focusFirstError(ref.current); return }
      save.mutate({ it_email: email.trim() })
    } else save.mutate(choice === 'env' ? { use_env: true } : { it_email: null })
  }
  const options = [
    ['email', 'Email IT', 'Alerts also go to this address.'],
    ['app', 'In the App Only', 'HR sees the alerts in the app; nobody is emailed.'],
    ['env', 'As in .env', d.env_it_email ? `IT_ALERT_EMAIL: ${d.env_it_email}` : 'IT_ALERT_EMAIL is empty there: in the app only.'],
  ]
  return (
    <form ref={ref} className="space-y-3" noValidate onSubmit={submit} data-testid="set-alerts-form">
      <fieldset>
        <legend className="label">Where IT Alerts Go</legend>
        <div className="space-y-1">
          {options.map(([v, label, hint]) => (
            <label key={v} className="flex min-h-11 items-start gap-2 text-sm">
              <input type="radio" name="set-alerts-choice" className="mt-1 h-4 w-4" checked={choice === v} onChange={() => { setChoice(v); setErr('') }} data-testid={`set-alerts-choice-${v}`} />
              <span className="min-w-0"><b className="font-medium text-slate-900">{label}</b><span className="block text-xs text-slate-500 [overflow-wrap:anywhere]">{hint}</span></span>
            </label>
          ))}
        </div>
      </fieldset>
      {choice === 'email' && (
        <Field id="set-alerts-email" label="IT Email" req err={err}>
          <input id="set-alerts-email" type="email" className="input" dir="ltr" autoComplete="off" maxLength={254} placeholder="it@company.com"
            value={email} onChange={(e) => { setEmail(e.target.value); setErr('') }} data-testid="set-alerts-email" {...invalidProps('set-alerts-email', err)} />
        </Field>
      )}
      {!d.email_ready && choice !== 'app' && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800" data-testid="set-alerts-no-email">
          Email is not set up yet, so no alert can be emailed. <button type="button" className="min-h-11 font-medium underline sm:min-h-0" onClick={() => jumpTo('email')}>Set Up Email (SMTP)</button>
        </p>
      )}
      <FormError text={formErr} testid="set-alerts-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="set-alerts-save">
          <Busy on={save.isPending} idle={Check}>{save.isPending ? 'Saving…' : 'Save'}</Busy></button>
      </div>
    </form>
  )
}

export function AlertsCard() {
  const qc = useQueryClient()
  const q = useSetting('alerts')
  const d = q.data
  return (
    <SettingsCard id="alerts" icon={BellRing} title="Alerts to IT" q={q} fallback="Could not load where alerts go"
      text="A camera or machine offline, a failed backup, a full disk: HR always sees them in the app; IT can get an email too."
      status={d && <><Source s={d.source} testid="set-alerts-source" />{d.it_email ? <Chip status="ok" label="Emailed to IT" /> : <Chip status="off" label="In the App Only" />}</>}>
      {(data) => <AlertsForm key={`${data.source}-${data.it_email}`} d={data} keep={(v) => qc.setQueryData(settingsKey('alerts'), v)} />}
    </SettingsCard>
  )
}

/* ───────────────────────────── Virus scan */
const SCAN = { up: ['ok', 'Working'], down: ['down', 'Not Answering'], off: ['off', 'Off'] }

function ScannerForm({ d, keep, onCheck, checking }) {
  const ref = useRef(null)
  const [f, setF] = useState({ host: d.host || '', port: String(d.port || 3310) })
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const [asking, setAsking] = useState(null)     // 'off' | 'env'
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })); setFormErr('') }
  const save = useMutation({
    mutationFn: (b) => sys.put(`${BASE}/scanner`, b).then((r) => r.data),
    onSuccess: (v, b) => {
      setAsking(null); keep(v); setErrors({}); setFormErr('')
      toast.success(b.use_env ? 'The virus scan uses the .env values again' : b.host ? 'Saved: the virus scanner answered' : 'The virus scan of uploads is off')
    },
    onError: (e) => {
      setAsking(null)
      const x = split(e, ['host', 'port'], 'Could not save the virus scanner')
      setErrors(x.fields); setFormErr(x.text); toast.error(msg(e, 'Could not save the virus scanner')); focusFirstError(ref.current)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, { host: { required: true, requiredText: 'Type the scanner, like clamav or 192.168.1.20', max: 253 }, port: PORT })
    setErrors(errs); setFormErr('')
    if (Object.keys(errs).length) { focusFirstError(ref.current); return }
    save.mutate({ host: f.host.trim(), port: Number(f.port) })
  }
  const st = d.status || {}
  return (
    <form ref={ref} className="space-y-3" noValidate onSubmit={submit} data-testid="set-scanner-form">
      {st.state === 'up' && st.version && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]" data-testid="set-scanner-version">{st.version}</p>}
      {st.state === 'down' && (
        <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 [overflow-wrap:anywhere]" role="alert" data-testid="set-scanner-down">
          Not answering{st.reason ? ` (${st.reason})` : ''}: new files are held until it is back.</p>
      )}
      {st.state === 'off' && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">Uploads are not scanned for viruses.</p>}
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_7rem]">
        <Field id="set-scan-host" label="Scanner (clamd)" req err={errors.host}>
          <input id="set-scan-host" className="input font-mono text-xs" dir="ltr" autoComplete="off" spellCheck={false} maxLength={253} placeholder="clamav"
            value={f.host} onChange={(e) => set('host', e.target.value)} data-testid="set-scan-host" {...invalidProps('set-scan-host', errors.host)} />
        </Field>
        <Field id="set-scan-port" label="Port" req err={errors.port}>
          <input id="set-scan-port" className="input tabular-nums" inputMode="numeric" dir="ltr" maxLength={5} value={f.port}
            onChange={(e) => set('port', e.target.value.replace(/\D/g, ''))} data-testid="set-scan-port" {...invalidProps('set-scan-port', errors.port)} />
        </Field>
      </div>
      <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">Saved only if the scanner answers.{d.env?.host ? <> In .env: <span className="font-mono" dir="ltr">{d.env.host}:{d.env.port}</span>.</> : ' Nothing is set in .env.'}</p>
      <FormError text={formErr} testid="set-scanner-error" />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onCheck} disabled={checking} data-testid="set-scanner-check">
          <RefreshCw size={15} className={checking ? 'animate-spin motion-reduce:animate-none' : ''} aria-hidden="true" /> {checking ? 'Checking…' : 'Check Again'}</button>
        {d.source === 'app' && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAsking('env')} data-testid="set-scanner-env">Use .env Values</button>}
        {d.host && <button type="button" className="btn-secondary min-h-11 text-red-700 sm:min-h-0" onClick={() => setAsking('off')} data-testid="set-scanner-off">Turn Off Scanning</button>}
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="set-scanner-save">
          <Busy on={save.isPending && !asking} idle={Check}>{save.isPending && !asking ? 'Checking the Scanner…' : 'Check and Save'}</Busy></button>
      </div>
      {asking && (
        <Ask busy={save.isPending} onClose={() => setAsking(null)} testid="set-scanner-confirm"
          onConfirm={() => save.mutate(asking === 'env' ? { use_env: true } : { host: '', port: Number(f.port) || 3310 })}
          ask={asking === 'off'
            ? { title: 'Turn Off the Virus Scan?', danger: true, confirmLabel: 'Turn Off', text: 'Files people upload are no longer checked for viruses, in every company.' }
            : { title: 'Use the .env Values?', confirmLabel: 'Use .env Values', text: `The scanner set here is removed; ${d.env?.host ? `${d.env.host}:${d.env.port} from .env is used again` : 'nothing is set in .env, so uploads are not scanned'}.` }} />
      )}
    </form>
  )
}

export function ScannerCard() {
  const qc = useQueryClient()
  const q = useSetting('scanner')
  const d = q.data
  const [word, label] = SCAN[d?.status?.state] || SCAN.off
  return (
    <SettingsCard id="scanner" icon={ShieldCheck} title="Virus Scan" q={q} fallback="Could not load the virus scanner"
      text="Every file people upload is checked by this ClamAV scanner before it is kept."
      status={d && <><Source s={d.source} testid="set-scanner-source" /><Chip status={word} label={label} /></>}>
      {(data) => <ScannerForm key={`${data.source}-${data.host}-${data.port}`} d={data} keep={(v) => qc.setQueryData(settingsKey('scanner'), v)}
        onCheck={() => q.refetch()} checking={q.isFetching} />}
    </SettingsCard>
  )
}

/* ───────────────────────────── Backups: their state only (the key and schedule stay on the server) */
export function BackupsCard() {
  const q = useSetting('backup')
  return (
    <SettingsCard id="backup" icon={Archive} title="Backups" q={q} fallback="Could not load the backups"
      text="The nightly encrypted backup and the monthly test restore." status={q.data && <BackupChip b={q.data} />}>
      {(b) => (
        <div className="space-y-3 text-sm" data-testid="set-backup-body">
          <BackupBody b={b} />
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
            <p className="min-w-0 flex-1 text-xs text-slate-500" data-testid="set-backup-note">The backup key and schedule are set on the server (docs/RUNBOOK).</p>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => q.refetch()} disabled={q.isFetching} data-testid="set-backup-check">
              <RefreshCw size={15} className={q.isFetching ? 'animate-spin motion-reduce:animate-none' : ''} aria-hidden="true" /> {q.isFetching ? 'Checking…' : 'Check Again'}</button>
          </div>
        </div>
      )}
    </SettingsCard>
  )
}
