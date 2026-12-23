import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, PlugZap, AlertTriangle, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { Modal } from './salaryCommon'
import { useI18n } from '../i18n'

// 51, plan G: who gets the AI Assistant and what it offers; each can be switched off for the company
const FEATURES = ['everyone', 'history', 'files', 'voice']
// before: a larger area to tap than the switch itself
const SWITCH = "relative mt-0.5 inline-flex h-7 w-12 shrink-0 items-center rounded-full transition before:absolute before:-inset-2 before:content-[''] "
  + 'focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30 disabled:opacity-60'

/* The AI for this company (HR Head): which model is in use and the chat features. The server, its key and the
 * models are the system admin's (roadmap 57: System Console → Settings); HR sees their state and can test them. */
export default function AISettingsModal({ onClose }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['ai-settings'], queryFn: () => api.get('/api/ai/settings').then((r) => r.data) })
  const data = q.data
  const [test, setTest] = useState(null)

  const save = useMutation({
    mutationFn: (body) => api.put('/api/ai/settings', body).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(['ai-settings'], d)
      qc.invalidateQueries({ queryKey: ['ai-model'] })
      toast.success(t('ai.set.saved'))
    },
    onError: (e) => toast.error(errorText(e, 'Could not save the AI settings')),
  })
  const runTest = useMutation({
    mutationFn: () => api.post('/api/ai/test').then((r) => r.data),
    onSuccess: setTest,
    onError: (e) => setTest({ ok: false, error: errorText(e, 'Could not test the connection') }),
  })

  return (
    <Modal title="AI Settings" titleId="ai-settings-title" size="2xl" testid="ai-settings" onClose={onClose}
      subtitle="The AI Assistant, performance reviews and the TimeGuard summary use this Ollama server.">
        <div className="space-y-4">
          {q.isLoading ? <LoadingSpinner size="sm" /> : !data ? (
            <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the AI settings" compact testId="ai-settings-error" />
          ) : (
            <>
              <p className="flex items-start gap-2 rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700" data-testid="ai-managed">
                <Info size={16} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" /> <span className="min-w-0">{t('common.set_by_root')}</span>
              </p>

              {data.error ? (
                <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" data-testid="ai-error">
                  <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 [overflow-wrap:anywhere]">{data.error}</span>
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="ai-active">
                  <span className="text-slate-500">In use:</span>
                  <span className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{data.active?.model}</span>
                  <span className="chip bg-brand-50 text-brand-700">{data.active?.source === 'env' ? 'Default' : data.active?.auto ? 'Auto' : 'Chosen'}</span>
                  {data.warning && <span className="text-xs text-amber-800">{data.warning}</span>}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="ai-ocr">
                <span className="text-slate-500">Model That Reads Photos (OCR):</span>
                {data.ocr?.error
                  ? <span className="flex items-start gap-1.5 text-amber-800" data-testid="ai-ocr-error"><AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> {data.ocr.error}</span>
                  : <><span className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{data.ocr?.active || '—'}</span>
                    <span className="chip bg-brand-50 text-brand-700">{data.ocr?.pinned_model ? 'Chosen' : 'Auto'}</span>
                    {data.ocr?.warning && <span className="text-xs text-amber-800">{data.ocr.warning}</span>}</>}
              </div>

              <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3">
                <button type="button" onClick={() => runTest.mutate()} disabled={runTest.isPending} className="btn-secondary min-h-11 sm:min-h-0">
                  {runTest.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <PlugZap size={15} aria-hidden="true" />} Test Connection
                </button>
                <span role="status" className={`text-sm min-w-0 [overflow-wrap:anywhere] ${test?.ok ? 'text-emerald-700' : 'text-red-700'}`} data-testid="ai-test">
                  {test ? (test.ok ? `${test.model} answered "${test.reply}" in ${test.seconds}s` : test.error) : ''}
                </span>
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
    </Modal>
  )
}
