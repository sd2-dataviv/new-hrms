import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, FileText, Gavel, Loader2, Lock, Paperclip } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { downloadFile } from '../components/taxCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { useI18n } from '../i18n'

/* Roadmap 43 B: My Cases. The person's side of a disciplinary case: the letters (in their language), the
 * evidence HR shared, their reply, the hearings, the decision and their appeal. Only they and HR see it. */

const ACCEPT = '.pdf,.jpg,.jpeg,.png,.webp'
const STAGE_TONE = {
  show_cause: 'bg-amber-50 text-amber-800', decision: 'bg-amber-50 text-amber-800', inquiry: 'bg-violet-50 text-violet-800',
  penalty: 'bg-red-50 text-red-700', appeal: 'bg-blue-50 text-blue-800', closed: 'bg-emerald-50 text-emerald-800',
}

export default function MyCases() {
  const { t } = useI18n()
  const q = useQuery({ queryKey: ['discipline-mine'], queryFn: () => api.get('/api/discipline/mine').then((r) => r.data) })
  return (
    <div className="space-y-5 max-w-3xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">{t('cases.title')}</h1>
        <p className="mt-1 text-sm text-slate-500">{t('cases.subtitle')}</p>
        <p className="mt-1 inline-flex items-center gap-1 text-xs text-slate-500"><Lock size={12} aria-hidden="true" /> {t('cases.private')}</p>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} fallback={t('cases.error')} />
        : !q.data.length ? <div className="card"><EmptyState icon={Gavel} title={t('cases.none')} text={t('cases.none_text')} testid="my-cases-empty" /></div>
          : q.data.map((c) => <CaseCard key={c.id} c={c} />)}
    </div>
  )
}

function useRefresh() {
  const qc = useQueryClient()
  return () => ['discipline-mine', 'discipline-mine-count', 'inbox', 'inbox-count'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
}

function CaseCard({ c }) {
  const { t, fmtDate, fmtTime, fmtNumber } = useI18n()
  const refresh = useRefresh()
  const [writing, setWriting] = useState(null)       // 'reply' | 'appeal'
  const day = (v) => (v ? fmtDate(v, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
  const when = (v) => (v ? `${day(v)}, ${fmtTime(v)}` : '')
  const open = async (url, name) => { const err = await downloadFile(url, undefined, name, t('cases.open_failed')); if (err) toast.error(err) }
  const ack = useMutation({
    mutationFn: (eid) => api.post(`/api/discipline/mine/${c.id}/ack/${eid}`),
    onSuccess: refresh,
    onError: (e) => toast.error(splitErrors(e, [], t('cases.send_failed')).toast),
  })
  const stage = c.stage === 'closed' && c.outcome ? t(`cases.outcome.${c.outcome}`) : t(`cases.stage.${c.stage}`)
  return (
    <article className="card p-4 space-y-4" data-testid={`my-case-${c.id}`} aria-labelledby={`my-case-${c.id}-title`}>
      <header className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id={`my-case-${c.id}-title`} className="text-base font-semibold text-slate-900">{t('cases.case', { number: c.number })}</h2>
          <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STAGE_TONE[c.stage] || STAGE_TONE.decision}`} data-testid="my-case-stage">{stage}</span>
        </div>
        <p className="text-xs text-slate-500">{t('cases.opened', { date: day(c.opened) })}</p>
        {c.can_reply && c.reply_due && <p className="text-sm font-medium text-amber-800">{t('cases.reply_by', { date: day(c.reply_due) })}</p>}
        {c.can_appeal && c.appeal_due && <p className="text-sm font-medium text-amber-800">{t('cases.appeal_by', { date: day(c.appeal_due) })}</p>}
        {c.suspended_from && !c.suspended_to && <p className="text-sm text-red-700">{t('cases.suspended', { date: day(c.suspended_from) })}</p>}
        {c.inquiry_officer && <p className="text-sm text-slate-700" dir="auto">{t('cases.officer', { name: c.inquiry_officer })}</p>}
        {c.co_worker && <p className="text-sm text-slate-700" dir="auto">{t('cases.co_worker', { name: c.co_worker })}</p>}
      </header>

      {(c.can_reply || c.can_appeal) && !writing && (
        <div className="flex flex-wrap gap-2">
          {c.can_reply && <button type="button" className="btn-primary" onClick={() => setWriting('reply')} data-testid="my-case-reply">{t('cases.reply')}</button>}
          {c.can_appeal && <button type="button" className="btn-primary" onClick={() => setWriting('appeal')} data-testid="my-case-appeal">{t('cases.appeal')}</button>}
        </div>
      )}
      {writing && <Write c={c} kind={writing} onDone={() => setWriting(null)} />}

      {c.penalties.length > 0 && (
        <section aria-labelledby={`my-case-${c.id}-p`} className="space-y-1">
          <h3 id={`my-case-${c.id}-p`} className="text-sm font-semibold text-slate-900">{t('cases.penalties')}</h3>
          <ul className="space-y-1 text-sm">
            {c.penalties.map((p) => (
              <li key={p.id} data-testid={`my-case-penalty-${p.kind}`}>
                <span className="font-medium">{t(`cases.p.${p.kind}`)}</span>
                <span className="text-slate-600">{[
                  p.amount != null && t('cases.p.amount', { amount: fmtNumber(p.amount, { maximumFractionDigits: 2 }) }),
                  p.days != null && t('cases.p.days', { n: p.days }), p.starts_on && t('cases.p.from', { date: day(p.starts_on) }),
                  p.expires_on && t('cases.p.until', { date: day(p.expires_on) }),
                ].filter(Boolean).map((x) => ` · ${x}`).join('')}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {c.evidence.length > 0 && (
        <section aria-labelledby={`my-case-${c.id}-e`} className="space-y-1">
          <h3 id={`my-case-${c.id}-e`} className="text-sm font-semibold text-slate-900">{t('cases.evidence')}</h3>
          <ul className="flex flex-wrap gap-2">
            {c.evidence.map((f) => (
              <li key={f.index}>
                <button type="button" onClick={() => open(`/api/discipline/mine/${c.id}/files/case/${f.index}`, f.name)}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50 min-h-11 sm:min-h-8">
                  <Paperclip size={12} aria-hidden="true" /> <span dir="auto">{f.name}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby={`my-case-${c.id}-t`} className="space-y-2">
        <h3 id={`my-case-${c.id}-t`} className="text-sm font-semibold text-slate-900">{t('cases.timeline')}</h3>
        <ol className="space-y-3 border-s border-slate-200 ps-4">
          {[...c.events].reverse().map((e) => (
            <li key={e.id} className="relative" data-testid={`my-case-event-${e.kind}`}>
              <span className="absolute -start-[21px] top-1.5 h-2.5 w-2.5 rounded-full bg-slate-300 ring-2 ring-white" aria-hidden="true" />
              <p className="text-sm"><span className="font-medium text-slate-900">{t(`cases.ev.${e.kind}`)}</span>
                <span className="text-xs text-slate-500"> · {when(e.at)}</span></p>
              {e.hearing_at && <p className="text-sm text-slate-700">{t('cases.hearing_on', { when: when(e.hearing_at) })}</p>}
              {e.data?.where && <p className="text-sm text-slate-700" dir="auto">{t('cases.where', { where: e.data.where })}</p>}
              {e.data?.proved && <p className="text-sm text-slate-700">{t(`cases.proved.${e.data.proved}`)}</p>}
              {e.data?.result && <p className="text-sm text-slate-700">{t(`cases.result.${e.data.result}`)}</p>}
              {['reply', 'appeal', 'statement', 'findings', 'minutes'].includes(e.kind) && e.text && (
                <p className="whitespace-pre-wrap text-sm text-slate-700" dir="auto">{e.text}</p>
              )}
              {e.document && (
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <button type="button" className="btn-secondary text-sm" onClick={() => open(`/api/documents/download/${e.document}`, e.document)} data-testid={`my-case-letter-${e.id}`}>
                    <FileText size={14} aria-hidden="true" /> {t('cases.letter')}
                  </button>
                  {e.acknowledged_at ? (
                    <span className="inline-flex items-center gap-1 text-xs text-emerald-700"><CheckCircle2 size={13} aria-hidden="true" /> {t('cases.acked', { date: day(e.acknowledged_at) })}</span>
                  ) : (
                    <button type="button" className="btn-secondary text-sm" disabled={ack.isPending} onClick={() => ack.mutate(e.id)} data-testid={`my-case-ack-${e.id}`}>
                      <CheckCircle2 size={14} aria-hidden="true" /> {t('cases.ack')}
                    </button>
                  )}
                </div>
              )}
              {e.files?.length > 0 && (
                <ul className="mt-1 flex flex-wrap gap-2">
                  {e.files.map((f, i) => (
                    <li key={i}>
                      <button type="button" onClick={() => open(`/api/discipline/mine/${c.id}/files/${e.id}/${i}`, f.name)}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50 min-h-11 sm:min-h-8">
                        <Paperclip size={12} aria-hidden="true" /> <span dir="auto">{f.name}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ol>
      </section>
    </article>
  )
}

function Write({ c, kind, onDone }) {
  const { t } = useI18n()
  const refresh = useRefresh()
  const [text, setText] = useState('')
  const [files, setFiles] = useState([])
  const [err, setErr] = useState({ fields: {}, text: '' })
  const id = `my-case-${c.id}-${kind}`
  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('data', JSON.stringify({ text }))
      files.forEach((f) => fd.append('files', f))
      return api.post(`/api/discipline/mine/${c.id}/${kind}`, fd)
    },
    onSuccess: () => { toast.success(t(kind === 'reply' ? 'cases.replied' : 'cases.appealed')); refresh(); onDone() },
    onError: (e) => { const s = splitErrors(e, ['text'], t('cases.send_failed')); setErr(s); if (s.text) toast.error(s.text) },
  })
  return (
    <form className="space-y-3 rounded-lg border border-slate-200 p-3" noValidate onSubmit={(e) => { e.preventDefault(); send.mutate() }} data-testid={`my-case-${kind}-form`}>
      <label htmlFor={id} className="block text-sm font-medium text-slate-900">{t(kind === 'reply' ? 'cases.reply' : 'cases.appeal')}</label>
      <p className="text-xs text-slate-500">{t(kind === 'reply' ? 'cases.reply_help' : 'cases.appeal_help')}
        {kind === 'appeal' && c.appeal_authority ? ` ${t('cases.appeal_to', { name: c.appeal_authority })}` : ''}</p>
      <textarea id={id} className="input min-h-[120px]" dir="auto" maxLength={5000} value={text} onChange={(e) => setText(e.target.value)}
        placeholder={t('cases.text_ph')} aria-invalid={!!err.fields.text} aria-describedby={err.fields.text ? `${id}-err` : undefined} data-testid={`${id}-text`} />
      {err.fields.text && <span id={`${id}-err`} className="block text-xs text-red-700">{err.fields.text}</span>}
      <label className="block text-sm">
        <span className="text-slate-700">{t('cases.files')}</span>
        <input type="file" multiple accept={ACCEPT} className="mt-1 block w-full text-sm" onChange={(e) => setFiles([...e.target.files].slice(0, 5))} />
      </label>
      <FormError text={err.text} />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={onDone}>{t('cases.cancel')}</button>
        <button type="submit" className="btn-primary" disabled={send.isPending} data-testid={`${id}-send`}>
          {send.isPending && <Loader2 size={16} className="animate-spin" aria-hidden="true" />} {t(kind === 'reply' ? 'cases.reply_send' : 'cases.appeal_send')}
        </button>
      </div>
    </form>
  )
}
