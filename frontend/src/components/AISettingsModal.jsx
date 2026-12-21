import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { X, Loader2, RefreshCw, PlugZap, Check, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { splitErrors, FormError } from './expenseCommon'
import { focusFirstError, invalidProps, confirmDiscard } from '../services/validate'
import LoadingSpinner from './LoadingSpinner'
import { useI18n } from '../i18n'

// 51, plan G: who gets the AI Assistant and what it offers; each can be switched off for the company
const FEATURES = ['everyone', 'history', 'files', 'voice']
// before: a larger area to tap than the switch itself
const SWITCH = "relative mt-0.5 inline-flex h-7 w-12 shrink-0 items-center rounded-full transition before:absolute before:-inset-2 before:content-[''] "
  + 'focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30 disabled:opacity-60'

/* Which AI server and model the HRMS uses (HR Head). The model list comes
 * live from the server; "Auto" uses the largest model that can chat and use
 * tools. Changes apply at once. */
export default function AISettingsModal({ onClose }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [refresh, setRefresh] = useState(0)
  const { data, isLoading, isFetching } = useQuery({
    queryKey: ['ai-settings', refresh],
    queryFn: () => api.get(`/api/ai/settings${refresh ? '?refresh=true' : ''}`).then((r) => r.data),
  })
  const [url, setUrl] = useState(null)        // null = untouched
  const [key, setKey] = useState('')
  const [test, setTest] = useState(null)
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const dirty = url !== null || !!key
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') close() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })

  const save = useMutation({
    mutationFn: (body) => api.put('/api/ai/settings', body).then((r) => r.data),
    onSuccess: (d, body) => {
      qc.setQueryData(['ai-settings', refresh], d)
      qc.invalidateQueries({ queryKey: ['ai-model'] })
      // a switch: what is typed above stays
      if (body && FEATURES.some((k) => k in body)) { toast.success(t('ai.set.saved')); return }
      setUrl(null); setKey(''); setTest(null); setErrors({}); setFormErr('')
      if (body && 'ocr_model' in body) { toast.success(`Saved: photos are read by ${d.ocr?.active || 'no model'}`); return }
      toast.success(d.error ? 'Saved, but the server has a problem' : `Saved: using ${d.active?.model}`)
    },
    onError: (e, body) => {
      const r = splitErrors(e, ['url', 'api_key'], 'Could not save the AI settings')
      // the server's address check comes back as plain text
      const fields = body && 'url' in body && /address/i.test(r.toast) && !Object.keys(r.fields).length ? { url: r.toast } : r.fields
      setErrors(fields)
      setFormErr(fields.url || fields.api_key ? '' : r.text)
      toast.error(r.toast)
      focusFirstError()
    },
  })
  const runTest = useMutation({
    mutationFn: () => api.post('/api/ai/test').then((r) => r.data),
    onSuccess: setTest,
    onError: (e) => setTest({ ok: false, error: errorText(e, 'Could not test the connection') }),
  })

  const models = data?.models || []
  const pinned = data?.pinned_model || ''

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[90dvh] flex flex-col" role="dialog" aria-modal="true" aria-labelledby="ai-settings-title" data-testid="ai-settings">
        <div className="flex items-start justify-between gap-4 px-4 sm:px-6 pt-5 pb-4 border-b border-slate-100">
          <div className="min-w-0">
            <h2 id="ai-settings-title" className="text-base font-semibold text-slate-900">AI Settings</h2>
            <p className="text-sm text-slate-500 mt-0.5">
              The AI Assistant, performance reviews and the TimeGuard summary use this Ollama server.
            </p>
          </div>
          <button type="button" onClick={close} className="p-2 -me-2 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 shrink-0" aria-label="Close">
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <div className="overflow-y-auto px-4 sm:px-6 py-4 space-y-4">
          {isLoading ? <LoadingSpinner size="sm" /> : (
            <>
              <form className="grid grid-cols-1 sm:grid-cols-[1fr_12rem_auto] gap-2 items-start" noValidate
                onSubmit={(e) => {
                  e.preventDefault()
                  const u = url === null ? null : url.trim()
                  if (u && !/^https?:\/\//i.test(u)) {
                    setErrors({ url: 'The address must start with http:// or https://' }); setFormErr(''); focusFirstError(); return
                  }
                  setErrors({}); setFormErr('')
                  save.mutate({ ...(url !== null ? { url } : {}), ...(key ? { api_key: key } : {}) })
                }}>
                <div className="min-w-0">
                  <label className="label" htmlFor="ai-url">Server address</label>
                  <input id="ai-url" className="input" dir="ltr" inputMode="url" value={url ?? data.url}
                    onChange={(e) => { setUrl(e.target.value); setErrors((x) => ({ ...x, url: undefined })) }}
                    placeholder={data.env_url || 'https://ollama.example.com'} {...invalidProps('ai-url', errors.url)} />
                  {errors.url && <p id="ai-url-error" className="field-error" role="alert">{errors.url}</p>}
                </div>
                <div className="min-w-0">
                  <label className="label" htmlFor="ai-key">API key {data.api_key_set && <span className="text-slate-400">({data.api_key_hint})</span>}</label>
                  <input id="ai-key" type="password" autoComplete="new-password" className="input" value={key}
                    onChange={(e) => { setKey(e.target.value); setErrors((x) => ({ ...x, api_key: undefined })) }}
                    placeholder={data.api_key_set ? 'Keep current' : 'None'} {...invalidProps('ai-key', errors.api_key)} />
                  {errors.api_key && <p id="ai-key-error" className="field-error" role="alert">{errors.api_key}</p>}
                </div>
                <button type="submit" disabled={save.isPending || (url === null && !key)} className="btn-primary justify-center sm:mt-6">
                  {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
                </button>
                <div className="sm:col-span-3"><FormError text={formErr} /></div>
              </form>

              {data.error ? (
                <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" data-testid="ai-error">
                  <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 [overflow-wrap:anywhere]">{data.error}</span>
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="ai-active">
                  <span className="text-slate-500">In use:</span>
                  <span className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{data.active?.model}</span>
                  <span className="px-2 py-0.5 rounded-full text-xs bg-brand-50 text-brand-700">{data.active?.source === 'env' ? 'Default' : data.active?.auto ? 'Auto' : 'Chosen'}</span>
                  {data.warning && <span className="text-xs text-amber-700">{data.warning}</span>}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3">
                <h3 className="text-sm font-semibold text-slate-700">Models on the Server</h3>
                <button type="button" onClick={() => setRefresh((n) => n + 1)} className="btn-secondary text-xs" disabled={isFetching}>
                  <RefreshCw size={14} className={isFetching ? 'animate-spin' : ''} aria-hidden="true" /> Refresh
                </button>
              </div>
              <div className="rounded-lg border border-slate-200 divide-y divide-slate-100" role="radiogroup" aria-label="AI model">
                <label className="flex items-center gap-3 px-3 py-2 text-sm cursor-pointer hover:bg-slate-50">
                  <input type="radio" name="ai-model" checked={pinned === ''} disabled={save.isPending}
                    onChange={() => save.mutate({ model: '' })} />
                  <span className="font-medium text-slate-900">Auto</span>
                  <span className="text-slate-500">{data.env_model ? `the server's default, ${data.env_model} (OLLAMA_MODEL)` : 'the largest model that can chat and use tools'}</span>
                </label>
                {models.map((m) => (
                  <label key={m.name} className={`flex flex-wrap items-center gap-3 px-3 py-2 text-sm ${m.usable ? 'cursor-pointer hover:bg-slate-50' : 'opacity-50'}`}>
                    <input type="radio" name="ai-model" aria-label={m.name} checked={pinned === m.name}
                      disabled={!m.usable || save.isPending} onChange={() => save.mutate({ model: m.name })} />
                    <span className="font-medium text-slate-900 w-full sm:w-48 truncate" title={m.name}>{m.name}</span>
                    <span className="text-slate-500 tabular-nums w-16">{m.parameter_size || '—'}</span>
                    <span className="text-slate-400 text-xs">{m.context_length ? `${Math.round(m.context_length / 1024)}k context` : ''}</span>
                    <span className="flex-1" />
                    <span className="text-xs text-slate-500">{(m.capabilities || []).join(', ') || 'unknown'}</span>
                    {!m.usable && <span className="text-xs text-slate-400">(can't use tools)</span>}
                  </label>
                ))}
              </div>

              <div className="space-y-1.5 border-t border-slate-100 pt-3" data-testid="ai-ocr">
                <label className="label" htmlFor="ai-ocr-model">Model that reads photos (OCR)</label>
                <p className="text-xs text-slate-500">Reads photo and scanned resumes on this server. Larger models read more exactly but take longer.</p>
                {data.ocr?.error ? (
                  <p className="text-sm text-amber-700 flex items-start gap-1.5" data-testid="ai-ocr-error"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {data.ocr.error}</p>
                ) : (
                  <div className="flex flex-wrap items-center gap-2">
                    <select id="ai-ocr-model" className="input w-full sm:w-auto sm:min-w-[16rem]" value={data.ocr?.pinned_model || ''} disabled={save.isPending}
                      onChange={(e) => save.mutate({ ocr_model: e.target.value })}>
                      <option value="">Auto{data.ocr?.active && !data.ocr?.pinned_model ? ` (${data.ocr.active})` : ''}</option>
                      {(data.ocr?.models || []).map((m) => <option key={m.name} value={m.name}>{m.name}{m.parameter_size ? ` · ${m.parameter_size}` : ''}</option>)}
                    </select>
                    {data.ocr?.warning && <span className="text-xs text-amber-700">{data.ocr.warning}</span>}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3">
                <button type="button" onClick={() => runTest.mutate()} disabled={runTest.isPending} className="btn-secondary">
                  {runTest.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <PlugZap size={15} aria-hidden="true" />} Test Connection
                </button>
                {test && (
                  <span className={`text-sm min-w-0 [overflow-wrap:anywhere] ${test.ok ? 'text-green-700' : 'text-red-700'}`} data-testid="ai-test">
                    {test.ok ? `${test.model} answered "${test.reply}" in ${test.seconds}s` : test.error}
                  </span>
                )}
              </div>

              {data.features && (
                <div className="space-y-2 border-t border-slate-100 pt-3" data-testid="ai-features">
                  <h3 className="text-sm font-semibold text-slate-700">{t('ai.set.title')}</h3>
                  <ul className="rounded-lg border border-slate-200 divide-y divide-slate-100">
                    {FEATURES.filter((key) => key in data.features).map((key) => {
                      const on = !!data.features[key]
                      return (
                        <li key={key} className="flex items-start gap-4 px-3 py-3">
                          <div className="min-w-0 flex-1">
                            <p id={`ai-feature-${key}-name`} className="text-sm font-medium text-slate-900">{t(`ai.set.${key}`)}</p>
                            <p id={`ai-feature-${key}-hint`} className="mt-0.5 text-xs text-slate-500">
                              {t(`ai.set.${key}Hint`)}
                              {key === 'history' && data.chat_days > 0 && ` ${t('ai.set.historyDays', { days: data.chat_days })}`}
                            </p>
                          </div>
                          <button type="button" role="switch" aria-checked={on} aria-labelledby={`ai-feature-${key}-name`} aria-describedby={`ai-feature-${key}-hint`}
                            disabled={save.isPending} onClick={() => save.mutate({ [key]: !on })} data-testid={`ai-feature-${key}`}
                            className={`${SWITCH} ${on ? 'bg-brand-600' : 'bg-slate-300'}`}>
                            <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition ${on ? 'translate-x-6 rtl:-translate-x-6' : 'translate-x-1 rtl:-translate-x-1'}`} />
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
