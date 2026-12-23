import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Copy, KeyRound, Loader2, Save } from 'lucide-react'
import sys from '../../services/systemApi'
import LoadError from '../../components/LoadError'
import { FormError } from '../../components/expenseCommon'
import { ConfirmDialog } from '../../components/hiringCommon'
import { copyText } from '../hiring/channelsCommon'
import { msg, split } from '../../components/system/sysCommon'
import { SecretInput, ownPassword, settingsKey, useSetting } from './SettingsParts'

/* 57 (moved from HR's WhatsApp Self-Service): the link that lets workers' WhatsApp messages in. The webhook addresses
 * and verify token go into the Meta / Twilio app; the app secret checks each message came from Meta. */
const PATH = '/api/system/settings/whatsapp-link'
const KEY = settingsKey('whatsapp-link')

function CopyRow({ id, label, value, hint, testid, children }) {
  const copy = async () => (await copyText(value || '')) ? toast.success('Copied') : toast.error('Could not copy: select it and copy by hand')
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="label">{label}</label>
      <div className="flex flex-wrap items-center gap-2">
        <input id={id} readOnly dir="ltr" className="input min-w-[14rem] flex-1 font-mono text-xs" value={value || ''} onFocus={(e) => e.target.select()}
          aria-describedby={hint ? `${id}-hint` : undefined} data-testid={testid} />
        <button type="button" className="btn-secondary" onClick={copy} disabled={!value} aria-label={`Copy the ${label.toLowerCase()}`} data-testid={`${testid}-copy`}>
          <Copy size={14} aria-hidden="true" /> Copy
        </button>
        {children}
      </div>
      {hint && <p id={`${id}-hint`} className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  )
}

function LinkForm({ s }) {
  const qc = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const [secret, setSecret] = useState('')
  const [err, setErr] = useState('')
  const [formErr, setFormErr] = useState('')
  const put = (body) => sys.put(PATH, body).then((r) => r.data)
  const token = useMutation({
    mutationFn: () => put({ new_verify_token: true }),
    onSuccess: (d) => { qc.setQueryData(KEY, d); setConfirming(false); toast.success('New token made: paste it in the Meta app') },
    onError: (e) => toast.error(msg(e, 'Could not make a new token')),
  })
  const save = useMutation({
    mutationFn: () => put({ app_secret: secret.trim() }),
    onSuccess: (d) => { qc.setQueryData(KEY, d); setSecret(''); toast.success('App secret saved') },
    onError: (e) => {
      const own = ownPassword(e, { 'Meta app secret': 'app_secret' })
      const x = split(e, ['app_secret'], 'Could not save the app secret')
      setErr((own || x.fields).app_secret || ''); setFormErr(own ? '' : x.text); toast.error(msg(e, 'Could not save the app secret'))
      document.getElementById('set-wa-secret')?.focus()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (!secret.trim()) { setErr('Paste the app secret'); document.getElementById('set-wa-secret')?.focus(); return }
    setErr(''); setFormErr('')
    save.mutate()
  }
  return (
    <div className="space-y-3">
      <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3">
        <legend className="px-1 text-sm font-semibold text-slate-800">Meta (WhatsApp Cloud API)</legend>
        <p className="text-xs text-slate-600">In the Meta app → WhatsApp → Configuration: paste the address and token, then subscribe to 'messages'.</p>
        <CopyRow id="set-wa-webhook" label="Webhook Address" value={s.meta_webhook} testid="set-wa-webhook" />
        <CopyRow id="set-wa-token" label="Verify Token" value={s.verify_token} testid="set-wa-token">
          <button type="button" className="btn-secondary" onClick={() => setConfirming(true)} disabled={token.isPending} aria-haspopup="dialog" data-testid="set-wa-new-token">
            <KeyRound size={14} aria-hidden="true" /> New Token
          </button>
        </CopyRow>
        {confirming && (
          <ConfirmDialog title="Make a New Verify Token?" confirmLabel="Make a New Token" cancelLabel="Back" busy={token.isPending}
            onConfirm={() => token.mutate()} onClose={() => { if (!token.isPending) setConfirming(false) }} testid="set-wa-token-confirm" okTestid="set-wa-new-token-yes">
            <p>The old one stops working: paste the new one in the Meta app and verify again.</p>
          </ConfirmDialog>
        )}
        <form onSubmit={submit} noValidate className="space-y-2" data-testid="set-wa-secret-form">
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-0 flex-1 basis-56">
              <SecretInput id="set-wa-secret" label="App Secret" saved={s.has_app_secret} value={secret} err={err} maxLength={200} testid="set-wa-secret"
                keepText="Enter a new one to change it" onChange={(v) => { setSecret(v); setErr(''); setFormErr('') }} />
            </div>
            <button type="submit" className="btn-secondary" disabled={save.isPending} data-testid="set-wa-secret-save">
              {save.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Secret'}
            </button>
          </div>
          <p className="text-xs text-slate-500">Meta app → App settings → Basic. It checks that a message really came from Meta; it is never shown again.</p>
          <FormError text={formErr} testid="set-wa-secret-error" />
        </form>
      </fieldset>
      <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3">
        <legend className="px-1 text-sm font-semibold text-slate-800">Twilio</legend>
        <CopyRow id="set-wa-twilio" label="Twilio Address" value={s.twilio_webhook} testid="set-wa-twilio"
          hint="Set it as 'A message comes in' for the WhatsApp sender. The Twilio auth token above checks the signature." />
      </fieldset>
    </div>
  )
}

export default function WaLinkSection() {
  const q = useSetting('whatsapp-link')
  return (
    <section className="space-y-3 border-t border-slate-100 pt-3" aria-labelledby="set-wa-h" data-testid="set-wa-link">
      <div>
        <h3 id="set-wa-h" className="text-sm font-semibold text-slate-900">Incoming WhatsApp (Self-Service)</h3>
        <p className="text-xs text-slate-500">Workers message the WhatsApp number and get their payslip, leave balance and more. Connect it once here; each company's HR turns self-service on and chooses what it answers.</p>
      </div>
      {q.isLoading ? <Loader2 size={16} className="animate-spin text-slate-400 motion-reduce:animate-none" aria-label="Loading" />
        : !q.data ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the WhatsApp link" compact testId="set-wa-load-error" />
          : <LinkForm s={q.data} />}
    </section>
  )
}
