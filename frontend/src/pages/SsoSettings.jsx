import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  KeyRound, Plus, Pencil, Trash2, Loader2, CheckCircle2, XCircle, Copy, Users, ShieldCheck, PlugZap, Info, Lock, X, Save,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, errAt, fmtWhen } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { confirmDiscard } from '../services/validate'
import { errorText } from '../services/errors'
import EmptyState from '../components/EmptyState'
import ScopeRows from '../components/ScopeRows'
import { ConfirmDialog } from '../components/hiringCommon'
import { Modal } from '../components/salaryCommon'

/* Phase 17 B: single sign-on (OIDC: Microsoft Entra ID, Google Workspace, Okta or any OIDC provider) and
 * SCIM provisioning. HR adds a provider (the client secret is stored encrypted and never shown again: only
 * "set" / "not set"), tests it (discovery + signing keys), and sees who the identity provider blocked. */

const KINDS = {
  entra: { label: 'Microsoft Entra ID', issuer: 'https://login.microsoftonline.com/<tenant-id>/v2.0',
    help: 'Entra admin centre → App registrations → New registration. The issuer uses the Directory (tenant) ID. Add the redirect address below as a "Web" redirect URI, then create a client secret.' },
  google: { label: 'Google Workspace', issuer: 'https://accounts.google.com',
    help: 'Google Cloud console → APIs & Services → Credentials → Create OAuth client ID (Web application). Add the redirect address below as an authorised redirect URI. Put your Workspace domain in "Only these email domains".' },
  okta: { label: 'Okta', issuer: 'https://<your-org>.okta.com',
    help: 'Okta admin → Applications → Create App Integration → OIDC, Web Application. Add the redirect address below as a sign-in redirect URI.' },
  generic: { label: 'Other OIDC provider', issuer: 'https://idp.example.com',
    help: 'Any OpenID Connect provider with the authorization code flow. The issuer is the address before /.well-known/openid-configuration.' },
}
const FIELDS = ['name', 'kind', 'protocol', 'issuer', 'client_id', 'client_secret', 'scopes', 'saml_metadata_url', 'saml_metadata_xml',
  'saml_entity_id', 'saml_sso_url', 'saml_certs', 'allowed_domains', 'password_off', 'is_active']
const EMPTY = { name: '', kind: 'entra', protocol: 'oidc', issuer: '', client_id: '', client_secret: '', clear_secret: false,
  scopes: 'openid email profile', domains: '', password_off: false, is_active: true,
  saml_metadata_url: '', saml_metadata_xml: '', saml_entity_id: '', saml_sso_url: '', saml_cert: '' }
// §66 phase 6: SAML 2.0 next to OpenID Connect
const SAML_HELP = 'SAML 2.0: add an enterprise application for "SAML" in your identity provider, give it the Service Provider metadata address shown on this option after you save, and paste its federation metadata address (or XML) here.'
const HTTPS = /^https:\/\/\S+|^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?\//i

const fid = (f) => `sso-${f}`
const focusFirst = (errors) => {
  const first = FIELDS.find((f) => errAt(errors, f))
  if (first) setTimeout(() => document.getElementById(fid(first))?.focus(), 0)
}

function useRefresh() {
  const qc = useQueryClient()
  return () => {
    qc.invalidateQueries({ queryKey: ['sso-admin'] })
    qc.invalidateQueries({ queryKey: ['sso-providers-public'] })
  }
}

function CopyField({ label, value, testid }) {
  const copy = async () => {
    try { await navigator.clipboard.writeText(value); toast.success('Copied') } catch { toast.error('Could not copy: select it and copy by hand') }
  }
  return (
    <div className="min-w-0">
      <p className="label">{label}</p>
      <div className="flex items-stretch gap-2">
        <code className="flex-1 min-w-0 [overflow-wrap:anywhere] rounded-lg bg-slate-100 px-2.5 py-2 font-mono text-xs text-slate-800" dir="ltr" data-testid={testid}>{value}</code>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 shrink-0" onClick={copy} aria-label={`Copy ${label}`}>
          <Copy size={14} aria-hidden="true" /> Copy
        </button>
      </div>
    </div>
  )
}

function ProviderForm({ initial, onDone }) {
  const refresh = useRefresh()
  const editing = !!initial
  const [form, setForm] = useState(() => (initial ? {
    ...EMPTY, ...initial, client_secret: '', clear_secret: false, domains: (initial.allowed_domains || []).join(', '),
    issuer: initial.issuer || '', client_id: initial.client_id || '', protocol: initial.protocol || 'oidc',
    saml_metadata_url: initial.saml_metadata_url || '', saml_metadata_xml: '', saml_entity_id: initial.saml_entity_id || '',
    saml_sso_url: initial.saml_sso_url || '', saml_cert: '', saml_certs: undefined, sp_entity_id: undefined, sp_acs_url: undefined,
  } : EMPTY))
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [first] = useState(form)
  const dirty = JSON.stringify(form) !== JSON.stringify(first)
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })); setFormError('') }
  const kind = KINDS[form.kind] || KINDS.generic

  const save = useMutation({
    mutationFn: (body) => (editing ? api.put(`/api/sso/admin/providers/${initial.id}`, body) : api.post('/api/sso/admin/providers', body)).then((r) => r.data),
    onSuccess: (p) => { toast.success(editing ? `${p.name} saved` : `${p.name} added. Use Test to check it.`); refresh(); onDone(p) },
    onError: (e) => {
      const x = splitErrors(e, (k) => FIELDS.some((f) => k === f || k.startsWith(`${f}.`)), 'Could not save the sign-in option')
      setErrors(x.fields)
      setFormError(x.text)
      toast.error(x.toast)
      focusFirst(x.fields)
    },
  })

  const saml = form.protocol === 'saml'
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (form.name.trim().length < 2) errs.name = 'Give it a name people recognise, e.g. "Acme Microsoft"'
    else if (/^\s*[=+\-@]/.test(form.name)) errs.name = "Can't start with = + - @"
    if (saml) {
      const url = form.saml_metadata_url.trim()
      if (url && !HTTPS.test(url)) errs.saml_metadata_url = 'The metadata address is an https:// address'
      const byHand = form.saml_entity_id.trim() || form.saml_sso_url.trim() || form.saml_cert.trim()
      if (!url && !form.saml_metadata_xml.trim() && !byHand && !editing) errs.saml_metadata_url = 'Give the metadata address, paste its XML, or enter the details by hand'
      if (form.saml_sso_url.trim() && !HTTPS.test(form.saml_sso_url.trim())) errs.saml_sso_url = 'An https:// address'
    } else {
      if (!/^https:\/\/\S+/i.test(form.issuer.trim()) && !/^http:\/\/(localhost|127\.0\.0\.1)/i.test(form.issuer.trim())) errs.issuer = 'The issuer is an https:// address'
      else if (/[<{]/.test(form.issuer)) errs.issuer = 'Put your own tenant / organisation in the address'
      if (!form.client_id.trim()) errs.client_id = 'Copy the client (application) id from the provider'
      if (!form.scopes.split(/[\s,]+/).includes('openid')) errs.scopes = 'The scopes must include openid'
    }
    if (Object.keys(errs).length) { setErrors(errs); focusFirst(errs); return }
    const common = { name: form.name.trim(), kind: form.kind, protocol: form.protocol,
      allowed_domains: form.domains.split(/[\s,;]+/).map((d) => d.trim()).filter(Boolean),
      password_off: !!form.password_off, is_active: !!form.is_active }
    save.mutate(saml ? {
      ...common, saml_metadata_url: form.saml_metadata_url.trim() || null, saml_metadata_xml: form.saml_metadata_xml.trim() || null,
      saml_entity_id: form.saml_entity_id.trim() || null, saml_sso_url: form.saml_sso_url.trim() || null,
      ...(form.saml_cert.trim() ? { saml_certs: [form.saml_cert.trim()] } : {}),
    } : {
      ...common, issuer: form.issuer.trim(), client_id: form.client_id.trim(),
      client_secret: form.client_secret || null, clear_secret: !!form.clear_secret, scopes: form.scopes.trim(),
    })
  }
  const readFile = async (e) => {
    const f = e.target.files?.[0]
    if (!f) return
    if (f.size > 500_000) { setErrors((x) => ({ ...x, saml_metadata_xml: 'The file is larger than 500 KB' })); return }
    set('saml_metadata_xml', await f.text())
  }

  const err = (f) => errAt(errors, f)
  const input = (f, props = {}) => (
    <>
      <input id={fid(f)} className="input min-h-11 sm:min-h-0" value={form[f]} disabled={save.isPending}
        onChange={(e) => set(f, e.target.value)} {...errProps(fid(f), err(f))} {...props} />
      <FieldError id={`${fid(f)}-error`} text={err(f)} />
    </>
  )

  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid="sso-form">
      <h2 className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{editing ? `Edit ${initial.name}` : 'Add a Sign-in Option'}</h2>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor={fid('kind')} className="label label-req">Provider</label>
          <select id={fid('kind')} className="input min-h-11 sm:min-h-0" value={form.kind} disabled={save.isPending}
            onChange={(e) => { const k = e.target.value; set('kind', k); if (k === 'google' && !form.issuer) set('issuer', KINDS.google.issuer) }}
            {...errProps(fid('kind'), err('kind'))}>
            {Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
          <FieldError id={`${fid('kind')}-error`} text={err('kind')} />
        </div>
        <div>
          <label htmlFor={fid('name')} className="label label-req">Button name <span className="text-slate-400 font-normal">("Sign in with …")</span></label>
          {input('name', { maxLength: 80, placeholder: 'e.g. Microsoft', autoFocus: !editing })}
        </div>
      </div>
      <fieldset>
        <legend className="label label-req">Protocol</legend>
        <div className="flex flex-wrap gap-4 text-sm">
          {[['oidc', 'OpenID Connect'], ['saml', 'SAML 2.0']].map(([k, l]) => (
            <label key={k} htmlFor={fid(`protocol-${k}`)} className="flex items-center gap-2 min-h-11 sm:min-h-0">
              <input id={fid(`protocol-${k}`)} type="radio" name="sso-protocol" checked={form.protocol === k} disabled={save.isPending || editing}
                onChange={() => set('protocol', k)} /> {l}
            </label>
          ))}
        </div>
      </fieldset>
      <p className="flex items-start gap-1.5 text-xs text-slate-600 rounded-lg bg-slate-50 p-2.5" data-testid="sso-kind-help">
        <Info size={14} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" /> <span>{saml ? SAML_HELP : kind.help}</span>
      </p>
      {saml ? (
        <div className="space-y-4" data-testid="sso-saml-fields">
          <div>
            <label htmlFor={fid('saml_metadata_url')} className="label">Identity provider's metadata address</label>
            {input('saml_metadata_url', { maxLength: 500, dir: 'ltr', inputMode: 'url', autoCapitalize: 'none', spellCheck: false,
              placeholder: 'https://login.microsoftonline.com/<tenant-id>/federationmetadata/2007-06/federationmetadata.xml' })}
          </div>
          <div>
            <label htmlFor={fid('saml_metadata_xml')} className="label">Or its metadata XML</label>
            <textarea id={fid('saml_metadata_xml')} className="input font-mono text-xs min-h-[5rem]" dir="ltr" value={form.saml_metadata_xml}
              disabled={save.isPending} maxLength={500000} spellCheck={false} placeholder="<EntityDescriptor …>"
              onChange={(e) => set('saml_metadata_xml', e.target.value)} {...errProps(fid('saml_metadata_xml'), err('saml_metadata_xml'))} />
            <FieldError id={`${fid('saml_metadata_xml')}-error`} text={err('saml_metadata_xml')} />
            <label className="mt-1 inline-flex items-center gap-2 rounded text-xs text-brand-700 cursor-pointer focus-within:ring-2 focus-within:ring-brand-500/40" htmlFor={fid('saml_file')}>
              <input id={fid('saml_file')} type="file" accept=".xml,application/xml,text/xml" className="sr-only" onChange={readFile} /> Load From a File
            </label>
          </div>
          <details className="rounded-lg border border-slate-200 p-3" open={!!(editing && !initial.saml_metadata_url)}>
            <summary className="cursor-pointer text-sm font-medium text-slate-700">Enter the details by hand</summary>
            <div className="mt-3 grid gap-4 sm:grid-cols-2">
              <div><label htmlFor={fid('saml_entity_id')} className="label">Entity ID (issuer)</label>
                {input('saml_entity_id', { maxLength: 300, dir: 'ltr', autoCapitalize: 'none', spellCheck: false })}</div>
              <div><label htmlFor={fid('saml_sso_url')} className="label">Sign-in address (HTTP-Redirect)</label>
                {input('saml_sso_url', { maxLength: 500, dir: 'ltr', inputMode: 'url', autoCapitalize: 'none', spellCheck: false })}</div>
              <div className="sm:col-span-2"><label htmlFor={fid('saml_certs')} className="label">Signing certificate (PEM or base64)
                {editing && initial.saml_certs?.length > 0 && <span className="text-slate-400 font-normal"> (empty keeps the one stored)</span>}</label>
                <textarea id={fid('saml_certs')} className="input font-mono text-xs min-h-[5rem]" dir="ltr" value={form.saml_cert} disabled={save.isPending}
                  spellCheck={false} placeholder="-----BEGIN CERTIFICATE-----" onChange={(e) => set('saml_cert', e.target.value)}
                  {...errProps(fid('saml_certs'), err('saml_certs'))} />
                <FieldError id={`${fid('saml_certs')}-error`} text={err('saml_certs')} /></div>
            </div>
          </details>
        </div>
      ) : (<>
      <div>
        <label htmlFor={fid('issuer')} className="label label-req">Issuer</label>
        {input('issuer', { maxLength: 300, placeholder: kind.issuer, dir: 'ltr', inputMode: 'url', autoCapitalize: 'none', spellCheck: false })}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor={fid('client_id')} className="label label-req">Client ID</label>
          {input('client_id', { maxLength: 300, dir: 'ltr', autoCapitalize: 'none', spellCheck: false })}
        </div>
        <div>
          <label htmlFor={fid('client_secret')} className="label flex items-center gap-1.5">
            <Lock size={13} aria-hidden="true" /> Client secret
            {editing && <span className="text-slate-400 font-normal" data-testid="sso-secret-state">({initial.client_secret})</span>}
          </label>
          {input('client_secret', { type: 'password', maxLength: 1000, dir: 'ltr', autoComplete: 'new-password',
            placeholder: editing && initial.client_secret === 'set' ? 'Leave empty to keep the one stored' : 'Paste the secret value' })}
          {editing && initial.client_secret === 'set' && (
            <label htmlFor={fid('clear_secret')} className="mt-1 flex items-center gap-2 text-xs text-slate-600">
              <input id={fid('clear_secret')} type="checkbox" checked={!!form.clear_secret} onChange={(e) => set('clear_secret', e.target.checked)} /> Remove the stored secret
            </label>
          )}
        </div>
      </div>
      </>)}
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor={fid('allowed_domains')} className="label">Only these email domains <span className="text-slate-400 font-normal">(empty = any)</span></label>
          <input id={fid('allowed_domains')} className="input min-h-11 sm:min-h-0" value={form.domains} disabled={save.isPending} dir="ltr"
            placeholder="company.com, company.ae" autoCapitalize="none" spellCheck={false}
            onChange={(e) => { setForm((f) => ({ ...f, domains: e.target.value })); setErrors((x) => ({ ...x, allowed_domains: undefined })) }}
            {...errProps(fid('allowed_domains'), err('allowed_domains'))} />
          <FieldError id={`${fid('allowed_domains')}-error`} text={err('allowed_domains')} />
        </div>
        {!saml && (
          <div>
            <label htmlFor={fid('scopes')} className="label label-req">Scopes</label>
            {input('scopes', { maxLength: 300, dir: 'ltr', autoCapitalize: 'none', spellCheck: false })}
          </div>
        )}
      </div>
      <fieldset className="space-y-2">
        <legend className="sr-only">Options</legend>
        <label htmlFor={fid('password_off')} className="flex items-start gap-2 text-sm text-slate-700">
          <input id={fid('password_off')} type="checkbox" className="mt-1" checked={!!form.password_off} onChange={(e) => set('password_off', e.target.checked)} />
          <span><span className="font-medium">Password sign-in off for SSO users</span>
            <span className="block text-xs text-slate-500">People with one of the domains above (or who signed in with this provider before) must use single sign-on. The first HR account can always sign in with its password, so you are never locked out.</span></span>
        </label>
        <label htmlFor={fid('is_active')} className="flex items-center gap-2 text-sm text-slate-700">
          <input id={fid('is_active')} type="checkbox" checked={!!form.is_active} onChange={(e) => set('is_active', e.target.checked)} />
          <span className="font-medium">Show on the sign-in page</span>
        </label>
      </fieldset>
      <FormError text={formError} testid="sso-form-error" />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => { if (confirmDiscard(dirty)) onDone(null) }} disabled={save.isPending}>
          <X size={15} aria-hidden="true" /> Cancel
        </button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="sso-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function TestResult({ r }) {
  if (!r) return null
  return (
    <div role="status" data-testid="sso-test-result"
      className={`rounded-lg p-2.5 text-sm flex items-start gap-1.5 ${r.ok ? 'bg-emerald-50 text-emerald-800' : 'bg-red-50 text-red-700'}`}>
      {r.ok ? <CheckCircle2 size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> : <XCircle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />}
      <div className="min-w-0 break-words">
        <p>{r.ok ? 'Works: ' : 'Problem: '}{r.message}</p>
        {r.ok && r.protocol !== 'saml' && r.signing_algorithms && (
          <p className="text-xs mt-0.5 opacity-80" dir="ltr">
            {(r.signing_algorithms || []).join(', ')}{r.pkce?.length ? ` · PKCE ${r.pkce.join(', ')}` : ''} · secret {r.client_secret}
          </p>
        )}
      </div>
    </div>
  )
}

function ProviderCard({ p, onEdit, base }) {
  const refresh = useRefresh()
  const [result, setResult] = useState(null)
  const [confirming, setConfirming] = useState(false)
  const test = useMutation({
    mutationFn: () => api.post(`/api/sso/admin/providers/${p.id}/test`).then((r) => r.data),
    onSuccess: (r) => { setResult(r); refresh(); (r.ok ? toast.success : toast.error)(r.ok ? `${p.name} answered` : `${p.name}: ${r.message}`) },
    onError: (e) => { const t = splitErrors(e, [], 'Could not test the sign-in option').toast; setResult({ ok: false, message: t }); toast.error(t) },
  })
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/sso/admin/providers/${p.id}`),
    onSuccess: () => { toast.success(`${p.name} removed`); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not remove the sign-in option').toast),
  })
  const shown = result || (p.last_test_at ? { ok: p.last_test_ok, message: p.last_test_message || '' } : null)
  return (
    <li className="card p-4 space-y-3" data-testid={`sso-provider-${p.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 me-auto">
          <p className="font-semibold text-slate-900 flex items-center gap-1.5 [overflow-wrap:anywhere]"><KeyRound size={15} className="text-brand-600" aria-hidden="true" /> {p.name}</p>
          <p className="text-xs text-slate-500">{p.protocol === 'saml' ? 'SAML 2.0' : (KINDS[p.kind] || KINDS.generic).label}</p>
        </div>
        <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${p.is_active ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'}`}>
          {p.is_active ? 'On the sign-in page' : 'Off'}
        </span>
        {p.password_off && <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-800">Password off for SSO users</span>}
      </div>
      {p.protocol === 'saml' ? (
        <>
          <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr]" data-testid={`sso-saml-${p.id}`}>
            <dt className="text-slate-500">Protocol</dt><dd>SAML 2.0</dd>
            <dt className="text-slate-500">Entity ID</dt><dd className="font-mono text-xs break-all" dir="ltr">{p.saml_entity_id || '—'}</dd>
            <dt className="text-slate-500">Sign-in address</dt><dd className="font-mono text-xs break-all" dir="ltr">{p.saml_sso_url || '—'}</dd>
            <dt className="text-slate-500">Certificates</dt>
            <dd className="space-y-0.5">{(p.saml_certs || []).length ? p.saml_certs.map((c, i) => (
              <span key={i} className="block text-xs"><span className="font-mono break-all" dir="ltr">{c.fingerprint || c.subject}</span>{c.valid_until ? ` · until ${c.valid_until}` : ''}</span>
            )) : <span className="text-amber-700">None</span>}</dd>
            <dt className="text-slate-500">Email domains</dt><dd className="[overflow-wrap:anywhere]" dir="ltr">{p.allowed_domains.length ? p.allowed_domains.join(', ') : 'Any'}</dd>
            {p.last_test_at && <><dt className="text-slate-500">Last test</dt><dd>{fmtWhen(p.last_test_at)}</dd></>}
          </dl>
          <div className="grid gap-3 sm:grid-cols-2">
            <CopyField label="Service Provider metadata (entity ID)" value={`${base}/api/sso/saml/${p.id}/metadata`} testid={`sso-sp-entity-${p.id}`} />
            <CopyField label="Reply URL (assertion consumer service)" value={`${base}/api/sso/saml/${p.id}/acs`} testid={`sso-sp-acs-${p.id}`} />
          </div>
        </>
      ) : (
      <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
        <dt className="text-slate-500">Issuer</dt><dd className="font-mono text-xs break-all" dir="ltr">{p.issuer}</dd>
        <dt className="text-slate-500">Client ID</dt><dd className="font-mono text-xs break-all" dir="ltr">{p.client_id}</dd>
        <dt className="text-slate-500">Client secret</dt>
        <dd data-testid={`sso-secret-${p.id}`} className={p.client_secret === 'set' ? 'text-emerald-700' : 'text-amber-700'}>{p.client_secret === 'set' ? 'Set' : 'Not set'}</dd>
        <dt className="text-slate-500">Email domains</dt><dd className="[overflow-wrap:anywhere]" dir="ltr">{p.allowed_domains.length ? p.allowed_domains.join(', ') : 'Any'}</dd>
        {p.last_test_at && <><dt className="text-slate-500">Last test</dt><dd>{fmtWhen(p.last_test_at)}</dd></>}
      </dl>
      )}
      <TestResult r={shown} />
      <div className="grid grid-cols-3 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => test.mutate()} disabled={test.isPending} data-testid={`sso-test-${p.id}`}>
          {test.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <PlugZap size={14} aria-hidden="true" />} Test
        </button>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => onEdit(p)} data-testid={`sso-edit-${p.id}`}>
          <Pencil size={14} aria-hidden="true" /> Edit
        </button>
        {confirming ? (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-red-600" onClick={() => remove.mutate()} disabled={remove.isPending}
            data-testid={`sso-delete-yes-${p.id}`}>
            {remove.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />} Yes, Remove
          </button>
        ) : (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setConfirming(true)} data-testid={`sso-delete-${p.id}`}>
            <Trash2 size={14} aria-hidden="true" /> Remove
          </button>
        )}
      </div>
      {confirming && !remove.isPending && (
        <p className="text-xs text-slate-600">People can no longer use this button. Their HR records stay. <button type="button" className="underline" onClick={() => setConfirming(false)}>Keep it</button></p>
      )}
    </li>
  )
}

function ScimPeople() {
  const q = useQuery({ queryKey: ['sso-admin', 'scim'], queryFn: () => api.get('/api/sso/admin/scim').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner size="sm" />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact fallback="Could not load the SCIM people" />
  const rows = q.data || []
  const blocked = rows.filter((r) => r.blocked_at)
  if (!rows.length) return <p className="text-sm text-slate-500" data-testid="scim-none">Nobody is managed by an identity provider yet.</p>
  return (
    <div className="space-y-2" data-testid="scim-people">
      <p className="text-sm text-slate-600">{rows.length} {rows.length === 1 ? 'person is' : 'people are'} managed by your identity provider; {blocked.length} blocked from signing in.</p>
      {blocked.length > 0 && (
        <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
          {blocked.map((r) => (
            <li key={r.employee_id} className="flex flex-wrap items-center gap-2 p-2.5 text-sm" data-testid={`scim-blocked-${r.employee_id}`}>
              <Link to={`/employees/${r.employee_id}`} className="font-medium text-brand-700 hover:underline me-auto min-w-0 [overflow-wrap:anywhere]">{r.name}</Link>
              <span className="text-xs text-slate-500 min-w-0 truncate" dir="ltr" title={r.email}>{r.email}</span>
              <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-red-50 text-red-700">Blocked {fmtWhen(r.blocked_at)}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-slate-500">A block never starts an exit: if the person left, start it on their page.</p>
    </div>
  )
}

// §66 phase 6: groups the identity provider pushes (SCIM) give an HR role and scope; never full Group HR
function GroupRoleDialog({ g, onClose }) {
  const qc = useQueryClient()
  const roles = useQuery({ queryKey: ['hr-role-options'], queryFn: () => api.get('/api/hr-access-roles/options').then((r) => r.data) })
  const ents = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const sites = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const deps = useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data.departments) })
  const r0 = g.role
  const [role, setRole] = useState(r0 ? (r0.hr_access_role_id ? `custom:${r0.hr_access_role_id}` : r0.hr_role) : 'assistant')
  const [priority, setPriority] = useState(String(r0?.priority ?? 100))
  const [rows, setRows] = useState(() => (r0?.scopes || []).map(({ entity_id, division_id, department_id, location_id }) => ({ entity_id, division_id, department_id, location_id })))
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.put(`/api/sso/admin/scim-groups/${g.id}/role`, {
      ...(role.startsWith('custom:') ? { hr_access_role_id: Number(role.slice(7)) } : { hr_role: role }),
      scopes: rows, priority: Number(priority) || 100,
    }).then((r) => r.data),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['sso-admin', 'scim-groups'] })
      const n = Object.values(r.results || {}).filter((x) => x === 'given' || x === 'changed').length
      toast.success(`${g.display_name}: role saved${n ? `, ${n} ${n === 1 ? 'person' : 'people'} updated` : ''}`)
      onClose()
    },
    onError: (e) => setErr(errorText(e, 'Could not save the role')),
  })
  const submit = () => {
    if (role === 'full' && !rows.length) { setErr('Full HR from a group needs a company, site or department: full Group HR is given only in the HRMS'); return }
    const n = Number(priority)
    if (!Number.isInteger(n) || n < 1 || n > 1000) { setErr('Priority: a whole number from 1 to 1000 (the lowest wins)'); return }
    setErr('')
    save.mutate()
  }
  return (
    <Modal title={`HR Role for ${g.display_name}`} size="md" testid="scim-group-role" onClose={onClose}
      subtitle="Members get this HR role. HR accounts made in the HRMS are never changed by a group."
      footer={(
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={submit} disabled={save.isPending} data-testid="scim-group-role-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      )}>
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-[2fr_1fr]">
          <div><label className="label label-req" htmlFor="sg-role">HR role</label>
            <select id="sg-role" className="input" value={role} onChange={(e) => { setRole(e.target.value); setErr('') }}>
              {(roles.data || []).map((o) => <option key={o.value} value={o.value}>{o.label}{o.value === 'full' ? ' (with a scope)' : ''}</option>)}
            </select></div>
          <div><label className="label label-req" htmlFor="sg-priority">Priority</label>
            <input id="sg-priority" className="input" inputMode="numeric" value={priority} onChange={(e) => { setPriority(e.target.value); setErr('') }} />
            <p className="text-xs text-slate-500 mt-1">In two mapped groups, the lower number wins.</p></div>
        </div>
        <ScopeRows rows={rows} setRows={setRows} entities={ents.data || []} sites={sites.data || []} departments={deps.data || []}
          idPrefix="sg-scope" title="What They See" help="No row: every company (not allowed for full HR). Each row is a company, narrowed by a site, department or division." />
        {err && <p className="field-error" role="alert" data-testid="scim-group-role-error">{err}</p>}
      </div>
    </Modal>
  )
}

function ScimGroups() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['sso-admin', 'scim-groups'], queryFn: () => api.get('/api/sso/admin/scim-groups').then((r) => r.data) })
  const [editing, setEditing] = useState(null)
  const [dropping, setDropping] = useState(null)
  const drop = useMutation({
    mutationFn: (g) => api.delete(`/api/sso/admin/scim-groups/${g.id}/role`).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['sso-admin', 'scim-groups'] }); toast.success('Role removed: members lose the HR role the group gave'); setDropping(null) },
    onError: (e) => toast.error(errorText(e, 'Could not remove the role')),
  })
  if (q.isLoading) return <LoadingSpinner size="sm" />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact fallback="Could not load the groups" />
  const groups = q.data || []
  if (!groups.length) return <p className="text-sm text-slate-500" data-testid="scim-groups-none">No groups yet: your identity provider sends them with provisioning (Groups).</p>
  const roleText = (r) => (r ? `${r.hr_access_role || { full: 'Full HR', assistant: 'HR assistant', payroll: 'Payroll officer', auditor: 'Auditor' }[r.hr_role] || r.hr_role}${r.scopes?.length ? ` · ${r.scopes.map((x) => x.label).join(', ')}` : ''}` : 'No HR role')
  return (
    <>
      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200" data-testid="scim-groups">
        {groups.map((g) => (
          <li key={g.id} className="flex flex-wrap items-center gap-2 p-2.5 text-sm" data-testid={`scim-group-${g.id}`}>
            <div className="min-w-0 me-auto">
              <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{g.display_name}</p>
              <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{g.members} {g.members === 1 ? 'member' : 'members'} · {roleText(g.role)}{g.role ? ` · priority ${g.role.priority}` : ''}</p>
            </div>
            <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => setEditing(g)} data-testid={`scim-group-edit-${g.id}`}>
              <ShieldCheck size={13} aria-hidden="true" /> {g.role ? 'Change Role' : 'Give a Role'}</button>
            {g.role && <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => setDropping(g)}><X size={13} aria-hidden="true" /> Remove Role</button>}
          </li>
        ))}
      </ul>
      {editing && <GroupRoleDialog g={editing} onClose={() => setEditing(null)} />}
      {dropping && (
        <ConfirmDialog title="Remove the Role" confirmLabel="Remove Role" danger busy={drop.isPending} onConfirm={() => drop.mutate(dropping)} onClose={() => setDropping(null)}>
          <p>Members of {dropping.display_name} lose the HR role this group gave them (back to manager or employee). HR made in the HRMS keeps theirs.</p>
        </ConfirmDialog>
      )}
    </>
  )
}

export default function SsoSettings() {
  const q = useQuery({ queryKey: ['sso-admin', 'providers'], queryFn: () => api.get('/api/sso/admin/providers').then((r) => r.data) })
  const [editing, setEditing] = useState(null)        // null: list; 'new'; or a provider
  const origin = typeof window !== 'undefined' ? window.location.origin : ''
  const d = q.data || {}
  const redirect = d.redirect_uri || `${origin}/sso/callback`
  const spBase = redirect.replace(/\/sso\/callback$/, '')       // §66 phase 6: SAML uses the same address
  const scimUrl = d.scim_base_url || `${origin}${d.scim_path || '/api/scim/v2'}`
  const providers = d.providers || []
  return (
    <div className="space-y-5 max-w-4xl" data-testid="sso-settings-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><ShieldCheck size={22} className="text-brand-600" aria-hidden="true" /> Single Sign-on</h1>
        <p className="text-sm text-slate-500 mt-0.5">People sign in with their company account (Microsoft Entra ID, Google Workspace, Okta, or any OpenID Connect or SAML 2.0 provider). They are matched by work email.</p>
      </div>

      <section className="card p-4 space-y-3" aria-labelledby="sso-addresses">
        <h2 id="sso-addresses" className="font-semibold text-slate-900">Give These to Your Identity Provider</h2>
        <CopyField label="Redirect URI (sign-in)" value={redirect} testid="sso-redirect-uri" />
        <CopyField label="SCIM base URL (provisioning)" value={scimUrl} testid="scim-base-url" />
        <p className="text-xs text-slate-500">
          The SCIM secret token is an API key with the <span className="font-medium">SCIM provisioning</span> permission: make one on{' '}
          <Link to="/integrations?tab=api-keys" className="text-brand-700 underline">Integrations → API keys</Link>
          {typeof d.scim_keys === 'number' ? ` (${d.scim_keys} active now)` : ''}. In Entra: Enterprise applications → your app → Provisioning → Automatic, Tenant URL = the SCIM base URL.
          In Okta: Provisioning → SCIM connector base URL, unique identifier userName, HTTP header (Bearer) authentication.
        </p>
      </section>

      <section className="space-y-3" aria-labelledby="sso-providers">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="sso-providers" className="font-semibold text-slate-900 me-auto">Sign-in Options</h2>
          {editing === null && (
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setEditing('new')} data-testid="sso-add">
              <Plus size={15} aria-hidden="true" /> Add a Provider
            </button>
          )}
        </div>
        {editing !== null && (
          <ProviderForm key={editing === 'new' ? 'new' : editing.id} initial={editing === 'new' ? null : editing} onDone={() => setEditing(null)} />
        )}
        {q.isLoading ? <LoadingSpinner /> : q.isError ? (
          <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the sign-in options" testId="sso-load-error" />
        ) : !providers.length ? (
          <div className="card">
            <EmptyState icon={KeyRound} title="No Single Sign-on Yet" testid="sso-empty"
              text="Everyone signs in with a password (and MFA where required). Add a provider to offer a company sign-in button." />
          </div>
        ) : (
          <ul className="space-y-3">{providers.map((p) => <ProviderCard key={p.id} p={p} base={spBase} onEdit={(x) => { setEditing(x); window.scrollTo({ top: 0, behavior: 'smooth' }) }} />)}</ul>
        )}
      </section>

      <section className="card p-4 space-y-2" aria-labelledby="scim-title">
        <h2 id="scim-title" className="font-semibold text-slate-900 flex items-center gap-1.5"><Users size={16} aria-hidden="true" /> Provisioning (SCIM)</h2>
        <p className="text-sm text-slate-600">Your identity provider adds people (HR is told), updates their name, email, phone, job title, department, manager and employee number, and can block sign-in. Pay, site, shift and documents stay with HR.</p>
        <ScimPeople />
      </section>

      <section className="card p-4 space-y-2" aria-labelledby="scim-groups-title">
        <h2 id="scim-groups-title" className="font-semibold text-slate-900 flex items-center gap-1.5"><Users size={16} aria-hidden="true" /> Groups and HR Roles</h2>
        <p className="text-sm text-slate-600">Give a group from your identity provider an HR role: its members get it (and lose it when they leave the group). Every change is logged and HR is told. Full Group HR is given only here in the HRMS.</p>
        <ScimGroups />
      </section>
    </div>
  )
}
