import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { X, Loader2, RefreshCw, PlugZap, Check, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'

/* Which AI server and model the HRMS uses (HR Head). The model list comes
 * live from the server; "Auto" uses the largest model that can chat and use
 * tools. Changes apply at once. */
export default function AISettingsModal({ onClose }) {
  const qc = useQueryClient()
  const [refresh, setRefresh] = useState(0)
  const { data, isLoading, isFetching } = useQuery({
    queryKey: ['ai-settings', refresh],
    queryFn: () => api.get(`/api/ai/settings${refresh ? '?refresh=true' : ''}`).then((r) => r.data),
  })
  const [url, setUrl] = useState(null)        // null = untouched
  const [key, setKey] = useState('')
  const [test, setTest] = useState(null)

  const save = useMutation({
    mutationFn: (body) => api.put('/api/ai/settings', body).then((r) => r.data),
    onSuccess: (d, body) => {
      qc.setQueryData(['ai-settings', refresh], d)
      qc.invalidateQueries({ queryKey: ['ai-model'] })
      setUrl(null); setKey(''); setTest(null)
      if (body && 'ocr_model' in body) { toast.success(`Saved: photos are read by ${d.ocr?.active || 'no model'}`); return }
      toast.success(d.error ? 'Saved, but the server has a problem' : `Saved: using ${d.active?.model}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const runTest = useMutation({
    mutationFn: () => api.post('/api/ai/test').then((r) => r.data),
    onSuccess: setTest,
    onError: (e) => setTest({ ok: false, error: errorText(e, 'Test failed') }),
  })

  const models = data?.models || []
  const pinned = data?.pinned_model || ''

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="bg-white rounded-2xl shadow-pop w-full max-w-2xl max-h-[92vh] flex flex-col" data-testid="ai-settings">
        <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-4 border-b border-slate-100">
          <div>
            <h2 className="text-base font-semibold text-slate-900">AI settings</h2>
            <p className="text-sm text-slate-500 mt-0.5">
              The AI Assistant, performance reviews and the TimeGuard summary use this Ollama server.
            </p>
          </div>
          <button onClick={onClose} className="p-1 -mr-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="overflow-y-auto px-6 py-4 space-y-4">
          {isLoading ? <p className="text-sm text-slate-400">Loading…</p> : (
            <>
              <form className="grid grid-cols-1 sm:grid-cols-[1fr_12rem_auto] gap-2 items-end"
                onSubmit={(e) => {
                  e.preventDefault()
                  save.mutate({ ...(url !== null ? { url } : {}), ...(key ? { api_key: key } : {}) })
                }}>
                <div>
                  <label className="label" htmlFor="ai-url">Server address</label>
                  <input id="ai-url" className="input" value={url ?? data.url} onChange={(e) => setUrl(e.target.value)}
                    placeholder={data.env_url || 'https://ollama.example.com'} />
                </div>
                <div>
                  <label className="label" htmlFor="ai-key">API key {data.api_key_set && <span className="text-slate-400">({data.api_key_hint})</span>}</label>
                  <input id="ai-key" type="password" autoComplete="new-password" className="input" value={key}
                    onChange={(e) => setKey(e.target.value)} placeholder={data.api_key_set ? 'Keep current' : 'None'} />
                </div>
                <button type="submit" disabled={save.isPending || (url === null && !key)} className="btn-primary">
                  {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Save
                </button>
              </form>

              {data.error ? (
                <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" data-testid="ai-error">
                  <AlertTriangle size={16} className="mt-0.5 shrink-0" /> {data.error}
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="ai-active">
                  <span className="text-slate-500">In use:</span>
                  <span className="font-semibold text-slate-900">{data.active?.model}</span>
                  <span className="px-2 py-0.5 rounded-full text-xs bg-brand-50 text-brand-700">{data.active?.source === 'env' ? 'Default' : data.active?.auto ? 'Auto' : 'Chosen'}</span>
                  {data.warning && <span className="text-xs text-amber-700">{data.warning}</span>}
                </div>
              )}

              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-700">Models on the server</h3>
                <button onClick={() => setRefresh((n) => n + 1)} className="btn-secondary text-xs" disabled={isFetching}>
                  <RefreshCw size={14} className={isFetching ? 'animate-spin' : ''} /> Refresh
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
                    <span className="font-medium text-slate-900 w-48 truncate">{m.name}</span>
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
                    <select id="ai-ocr-model" className="input w-auto min-w-[16rem]" value={data.ocr?.pinned_model || ''} disabled={save.isPending}
                      onChange={(e) => save.mutate({ ocr_model: e.target.value })}>
                      <option value="">Auto{data.ocr?.active && !data.ocr?.pinned_model ? ` (${data.ocr.active})` : ''}</option>
                      {(data.ocr?.models || []).map((m) => <option key={m.name} value={m.name}>{m.name}{m.parameter_size ? ` · ${m.parameter_size}` : ''}</option>)}
                    </select>
                    {data.ocr?.warning && <span className="text-xs text-amber-700">{data.ocr.warning}</span>}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3">
                <button onClick={() => runTest.mutate()} disabled={runTest.isPending} className="btn-secondary">
                  {runTest.isPending ? <Loader2 size={15} className="animate-spin" /> : <PlugZap size={15} />} Test connection
                </button>
                {test && (
                  <span className={`text-sm ${test.ok ? 'text-green-700' : 'text-red-700'}`} data-testid="ai-test">
                    {test.ok ? `${test.model} answered "${test.reply}" in ${test.seconds}s` : test.error}
                  </span>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
