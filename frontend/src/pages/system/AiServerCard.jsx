import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { AlertTriangle, Bot, Check, Loader2, PlugZap, RefreshCw } from 'lucide-react'
import sys from '../../services/systemApi'
import { focusFirstError, invalidProps } from '../../services/validate'
import { FormError } from '../../components/expenseCommon'
import { FieldError } from '../../components/journeyCommon'
import { Chip } from '../../components/SystemHealth'
import { msg, split } from '../../components/system/sysCommon'
import { SecretInput, SettingsCard, TestResult, ownPassword, settingsKey, useSetting } from './SettingsParts'

/* 57 (moved from HR's AI Settings): the Ollama server, its key and models for the whole install. The model list
 * comes live from the server; "Auto" uses the largest model that can chat and use tools. HR keeps the chat features. */
const PATH = '/api/system/settings/ai'

function ServerForm({ d, onSaved }) {
  const ref = useRef(null)
  const [url, setUrl] = useState(null)          // null = untouched
  const [key, setKey] = useState('')
  const [clearing, setClearing] = useState(false)
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const save = useMutation({
    mutationFn: (body) => sys.put(PATH, body).then((r) => r.data),
    onSuccess: (v) => {
      onSaved(v)
      setUrl(null); setKey(''); setClearing(false); setErrors({}); setFormErr('')
      toast.success(v.error ? 'Saved, but the server has a problem' : `Saved: using ${v.active?.model}`)
    },
    onError: (e, body) => {
      const x = split(e, ['url', 'api_key'], 'Could not save the AI server')
      // the address check comes back as plain words
      const fields = ownPassword(e, { "AI server's API key": 'api_key' })
        || ('url' in body && !Object.keys(x.fields).length && /address/i.test(x.text) ? { url: x.text } : x.fields)
      setErrors(fields)
      setFormErr(fields.url || fields.api_key ? '' : x.text)
      toast.error(msg(e, 'Could not save the AI server'))
      focusFirstError(ref.current)
    },
  })
  const typed = url === null ? d.url : url
  const newAddress = url !== null && url.trim().replace(/\/+$/, '') !== (d.url || '').replace(/\/+$/, '')
  const changed = url !== null || !!key || clearing
  const submit = (e) => {
    e.preventDefault()
    const u = url === null ? null : url.trim()
    if (u && !/^https?:\/\//i.test(u)) {
      setErrors({ url: 'The address must start with http:// or https://' }); setFormErr(''); focusFirstError(ref.current); return
    }
    setErrors({}); setFormErr('')
    save.mutate({ ...(url !== null ? { url: u } : {}), ...(key ? { api_key: key } : clearing ? { api_key: '' } : {}) })
  }
  return (
    <form ref={ref} className="space-y-3" noValidate onSubmit={submit} data-testid="set-ai-form">
      <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_minmax(0,16rem)]">
        <div className="min-w-0">
          <label className="label" htmlFor="set-ai-url">Server Address</label>
          <input id="set-ai-url" className="input min-h-11 font-mono text-xs sm:min-h-0" dir="ltr" inputMode="url" maxLength={300} value={typed}
            onChange={(e) => { setUrl(e.target.value); setErrors((x) => ({ ...x, url: undefined })) }}
            placeholder={d.env_url || 'https://ollama.example.com'} data-testid="set-ai-url" {...invalidProps('set-ai-url', errors.url)} />
          <p className="mt-1 text-xs text-slate-500 [overflow-wrap:anywhere]">Empty: the address in .env{d.env_url ? <> (<span dir="ltr" className="font-mono">{d.env_url}</span>)</> : ''}.</p>
          <FieldError id="set-ai-url-error" text={errors.url} />
        </div>
        <SecretInput id="set-ai-key" label="API Key" saved={d.api_key_set && !newAddress} hint={d.api_key_hint} value={key} testid="set-ai-key"
          onChange={(v) => { setKey(v); setErrors((x) => ({ ...x, api_key: undefined })) }} err={errors.api_key}
          clearing={clearing} onClear={() => { setClearing(!clearing); setKey('') }} />
      </div>
      {newAddress && d.api_key_set && !key && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800" data-testid="set-ai-key-dropped">A new address clears the saved key: type the key again if that server needs one.</p>
      )}
      <FormError text={formErr} testid="set-ai-error" />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending || !changed} data-testid="set-ai-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

export default function AiServerCard() {
  const qc = useQueryClient()
  const q = useSetting('ai')
  const keep = (v) => qc.setQueryData(settingsKey('ai'), v)
  const [pickErr, setPickErr] = useState('')
  const [test, setTest] = useState(null)
  const check = useMutation({
    mutationFn: () => sys.get(PATH, { params: { refresh: true } }).then((r) => r.data),
    onSuccess: (v) => { keep(v); toast.success(v.error ? 'Checked: the server has a problem' : 'Checked: the model list is up to date') },
    onError: (e) => toast.error(msg(e, 'Could not check the AI server')),
  })
  const pick = useMutation({
    mutationFn: (body) => sys.put(PATH, body).then((r) => r.data),
    onSuccess: (v, body) => {
      keep(v); setPickErr('')
      toast.success('ocr_model' in body ? `Saved: photos are read by ${v.ocr?.active || 'no model'}` : `Saved: using ${v.active?.model}`)
    },
    onError: (e) => { const t = msg(e, 'Could not change the model'); setPickErr(t); toast.error(t) },
  })
  const runTest = useMutation({
    mutationFn: () => sys.post(`${PATH}/test`).then((r) => r.data),
    onSuccess: (r) => setTest({ ok: r.ok, text: r.ok ? `${r.model} answered "${r.reply}" in ${r.seconds}s` : r.error }),
    onError: (e) => setTest({ ok: false, text: msg(e, 'Could not test the connection') }),
  })
  const d = q.data
  return (
    <SettingsCard id="ai" icon={Bot} title="AI Server" q={q} fallback="Could not load the AI server"
      text="The AI Assistant, performance reviews, photo resumes and the TimeGuard summary use this Ollama server, for every company."
      status={d && <Chip status={d.error ? 'down' : 'ok'} label={d.error ? 'Not Answering' : 'Working'} />}>
      {(data) => {
        const models = data.models || []
        const pinned = data.pinned_model || ''
        const busy = pick.isPending
        return (
          <div className="space-y-4">
            <ServerForm d={data} onSaved={keep} />
            {data.error ? (
              <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert" data-testid="set-ai-problem">
                <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 [overflow-wrap:anywhere]">{data.error}</span>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="set-ai-active">
                <span className="text-slate-500">In use:</span>
                <span className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{data.active?.model}</span>
                <span className="chip bg-brand-50 text-brand-700">{data.active?.source === 'env' ? 'Default' : data.active?.auto ? 'Auto' : 'Chosen'}</span>
                {data.warning && <span className="text-xs text-amber-800">{data.warning}</span>}
              </div>
            )}

            <div className="space-y-2 border-t border-slate-100 pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 id="set-ai-models-h" className="text-sm font-semibold text-slate-700">Models on the Server</h3>
                <button type="button" onClick={() => check.mutate()} className="btn-secondary min-h-11 text-xs sm:min-h-0" disabled={check.isPending} data-testid="set-ai-check">
                  <RefreshCw size={14} className={check.isPending ? 'animate-spin motion-reduce:animate-none' : ''} aria-hidden="true" /> {check.isPending ? 'Checking…' : 'Check Server'}
                </button>
              </div>
              <div className="divide-y divide-slate-100 rounded-lg border border-slate-200" role="radiogroup" aria-labelledby="set-ai-models-h" data-testid="set-ai-models">
                <label className="flex min-h-11 cursor-pointer flex-wrap items-center gap-x-3 gap-y-0.5 px-3 py-2 text-sm hover:bg-slate-50">
                  <input type="radio" name="set-ai-model" checked={pinned === ''} disabled={busy} onChange={() => pick.mutate({ model: '' })} data-testid="set-ai-model-auto" />
                  <span className="font-medium text-slate-900">Auto</span>
                  <span className="min-w-0 text-slate-500 [overflow-wrap:anywhere]">{data.env_model ? `the server's default, ${data.env_model} (OLLAMA_MODEL)` : 'the largest model that can chat and use tools'}</span>
                </label>
                {models.map((m) => (
                  <label key={m.name} className={`flex min-h-11 flex-wrap items-center gap-x-3 gap-y-0.5 px-3 py-2 text-sm ${m.usable ? 'cursor-pointer hover:bg-slate-50' : 'text-slate-500'}`}>
                    <input type="radio" name="set-ai-model" aria-label={m.name} checked={pinned === m.name} disabled={!m.usable || busy}
                      onChange={() => pick.mutate({ model: m.name })} data-testid={`set-ai-model-${m.name}`} />
                    <span className={`w-full truncate font-medium sm:w-48 ${m.usable ? 'text-slate-900' : 'text-slate-500'}`} title={m.name}>{m.name}</span>
                    <span className="w-16 tabular-nums text-slate-500">{m.parameter_size || '—'}</span>
                    <span className="text-xs text-slate-500">{m.context_length ? `${Math.round(m.context_length / 1024)}k context` : ''}</span>
                    <span className="flex-1" />
                    <span className="text-xs text-slate-500">{(m.capabilities || []).join(', ') || 'unknown'}</span>
                    {!m.usable && <span className="text-xs text-slate-500">(can't use tools)</span>}
                  </label>
                ))}
              </div>
              <FormError text={pickErr} testid="set-ai-pick-error" />
            </div>

            <div className="space-y-1.5 border-t border-slate-100 pt-3" data-testid="set-ai-ocr">
              <label className="label" htmlFor="set-ai-ocr-model">Model That Reads Photos (OCR)</label>
              <p className="text-xs text-slate-500">Reads photo and scanned resumes on this server. Larger models read more exactly but take longer.</p>
              {data.ocr?.error ? (
                <p className="flex items-start gap-1.5 text-sm text-amber-800" data-testid="set-ai-ocr-error"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {data.ocr.error}</p>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <select id="set-ai-ocr-model" className="input min-h-11 w-full sm:min-h-0 sm:w-auto sm:min-w-[16rem]" value={data.ocr?.pinned_model || ''} disabled={busy}
                    onChange={(e) => pick.mutate({ ocr_model: e.target.value })} data-testid="set-ai-ocr-model">
                    <option value="">Auto{data.ocr?.active && !data.ocr?.pinned_model ? ` (${data.ocr.active})` : ''}</option>
                    {(data.ocr?.models || []).map((m) => <option key={m.name} value={m.name}>{m.name}{m.parameter_size ? ` · ${m.parameter_size}` : ''}</option>)}
                  </select>
                  {data.ocr?.warning && <span className="text-xs text-amber-800">{data.ocr.warning}</span>}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3">
              <button type="button" onClick={() => runTest.mutate()} disabled={runTest.isPending} className="btn-secondary min-h-11 sm:min-h-0" data-testid="set-ai-test-run">
                {runTest.isPending ? <Loader2 size={15} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <PlugZap size={15} aria-hidden="true" />} {runTest.isPending ? 'Testing…' : 'Test Connection'}
              </button>
              <TestResult r={test} testid="set-ai-test" />
            </div>
          </div>
        )
      }}
    </SettingsCard>
  )
}
