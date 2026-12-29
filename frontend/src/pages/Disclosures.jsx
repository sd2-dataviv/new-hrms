import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ClipboardPen, Loader2, Send, Plus, Trash2, CheckCircle2, AlertTriangle, Eye, CalendarClock, Info } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import { Modal } from '../components/salaryCommon'
import { errorText, fieldErrors } from '../services/errors'
import { useI18n } from '../i18n'
import { AnswerList } from '../components/disclosureCommon'

/* §80 D7: My Space → Disclosures (phone first, 10 languages). The forms HR asks me to fill (on joining, every year,
 * or when HR asks): yes / no, text, and tables of rows. Sending is final; HR's own words stay as HR wrote them. */

const shown = (q, answers) => !q.when_yes || answers[q.when_yes] === true
const blankRow = (q) => (q.columns || []).map(() => '')

function check(questions, answers, t) {
  const errs = {}
  for (const q of questions) {
    if (!shown(q, answers) || q.required === false) continue
    const v = answers[q.key]
    if (q.kind === 'yes_no' && v !== true && v !== false) errs[q.key] = t('disc.choose')
    if (q.kind === 'text' && !String(v || '').trim()) errs[q.key] = t('disc.write')
    if (q.kind === 'table' && !(v || []).some((row) => row.some((c) => String(c || '').trim()))) errs[q.key] = t('disc.one_row')
  }
  return errs
}

function KindChip({ kind }) {
  const { t } = useI18n()
  if (!kind) return null
  return <span className="chip bg-slate-100 text-slate-700">{t(`disc.kind_${kind}`)}</span>
}

function YesNo({ q, value, onChange, error, disabled }) {
  const { t } = useI18n()
  const id = `p14-onb-q-${q.key}`
  return (
    <div role="radiogroup" aria-labelledby={`${id}-label`} aria-describedby={error ? `${id}-error` : undefined} className="grid grid-cols-2 gap-2 sm:w-72">
      {[[true, t('disc.yes')], [false, t('disc.no')]].map(([v, label]) => {
        const on = value === v
        return (
          <label key={String(v)} className={`flex items-center justify-center gap-2 rounded-lg border px-3 min-h-11 text-sm font-medium cursor-pointer select-none
            ${on ? 'border-brand-600 bg-brand-50 text-brand-800' : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'}`}>
            <input type="radio" name={id} className="text-brand-600" checked={on} onChange={() => onChange(v)} disabled={disabled}
              data-testid={`${id}-${v ? 'yes' : 'no'}`} />
            {label}
          </label>
        )
      })}
    </div>
  )
}

function Table({ q, value, onChange, disabled }) {
  const { t } = useI18n()
  const rows = value || []
  const id = `p14-onb-q-${q.key}`
  const set = (i, j, v) => onChange(rows.map((r, k) => (k === i ? r.map((c, m) => (m === j ? v : c)) : r)))
  return (
    <div className="space-y-2" data-testid={`${id}-table`}>
      {!rows.length && <p className="text-sm text-slate-500">{t('disc.no_rows')}</p>}
      {rows.map((row, i) => (
        <fieldset key={i} className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid={`${id}-row-${i}`}>
          <div className="flex items-center gap-2">
            <legend className="text-xs font-medium text-slate-600 me-auto">{t('disc.row', { n: i + 1 })}</legend>
            <button type="button" className="btn-icon text-slate-500 hover:text-red-700 hover:bg-slate-100" disabled={disabled}
              onClick={() => onChange(rows.filter((_, k) => k !== i))} aria-label={t('disc.remove_row', { n: i + 1 })} title={t('disc.remove_row', { n: i + 1 })}
              data-testid={`${id}-row-${i}-remove`}>
              <Trash2 size={15} aria-hidden="true" />
            </button>
          </div>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {(q.columns || []).map((col, j) => (
              <div key={j} className="min-w-0">
                <label htmlFor={`${id}-${i}-${j}`} className="label"><bdi>{col}</bdi></label>
                <input id={`${id}-${i}-${j}`} className="input min-h-11 sm:min-h-0" maxLength={300} value={row[j] || ''} disabled={disabled}
                  onChange={(e) => set(i, j, e.target.value)} data-testid={`${id}-cell-${i}-${j}`} />
              </div>
            ))}
          </div>
        </fieldset>
      ))}
      {rows.length < 50 && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={disabled}
          onClick={() => onChange([...rows, blankRow(q)])} data-testid={`${id}-add-row`}>
          <Plus size={15} aria-hidden="true" /> {t('disc.add_row')}
        </button>
      )}
    </div>
  )
}

function Question({ q, n, value, onChange, error, disabled }) {
  const { t } = useI18n()
  const id = `p14-onb-q-${q.key}`
  return (
    <li className="space-y-2" data-testid={id}>
      <p id={`${id}-label`} className={`text-sm font-medium text-slate-900 [overflow-wrap:anywhere] ${q.required !== false ? 'label-req' : ''}`}>
        <span className="text-slate-500 me-1">{n}.</span> <bdi>{q.text}</bdi>
        {q.required === false && <span className="ms-1 font-normal text-slate-500">{t('disc.optional')}</span>}
      </p>
      {q.help && <p className="text-xs text-slate-500 [overflow-wrap:anywhere]"><bdi>{q.help}</bdi></p>}
      {q.kind === 'yes_no' && <YesNo q={q} value={value} onChange={onChange} error={error} disabled={disabled} />}
      {q.kind === 'text' && (
        <textarea id={`${id}-text`} aria-labelledby={`${id}-label`} className="input min-h-[5.5rem]" rows={3} maxLength={2000} value={value || ''} disabled={disabled}
          onChange={(e) => onChange(e.target.value)} data-testid={`${id}-text`}
          {...(error ? { 'aria-invalid': true, 'aria-describedby': `${id}-error` } : {})} />
      )}
      {q.kind === 'table' && <Table q={q} value={value} onChange={onChange} disabled={disabled} />}
      {error && <p id={`${id}-error`} className="field-error" role="alert">{error}</p>}
    </li>
  )
}

function FillForm({ item, onDone, onCancel }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const start = () => Object.fromEntries((item.questions || []).filter((q) => q.kind === 'table').map((q) => [q.key, [blankRow(q)]]))
  const [answers, setAnswers] = useState(start)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [confirming, setConfirming] = useState(false)
  const questions = item.questions || []
  const send = useMutation({
    mutationFn: () => {
      const body = {}
      for (const q of questions) {
        if (!shown(q, answers) || answers[q.key] === undefined) continue
        body[q.key] = q.kind === 'table' ? answers[q.key].filter((r) => r.some((c) => String(c || '').trim())) : answers[q.key]
      }
      return api.post(`/api/disclosures/mine/${item.id}`, { answers: body }).then((r) => r.data)
    },
    onSuccess: () => {
      setConfirming(false)
      toast.success(t('disc.sent_ok'))
      qc.invalidateQueries({ queryKey: ['disclosures-mine'] })
      qc.invalidateQueries({ queryKey: ['disclosures-count'] })
      qc.invalidateQueries({ queryKey: ['inbox-count'] })
      onDone()
    },
    onError: (e) => {
      setConfirming(false)
      const f = fieldErrors(e)
      const mine = {}
      for (const q of questions) {
        if (f[`answers.${q.key}`]) mine[q.key] = q.kind === 'yes_no' ? t('disc.choose') : q.kind === 'text' ? t('disc.write') : t('disc.one_row')
      }
      setErrs(mine)
      setFormErr(Object.keys(mine).length ? t('disc.fix') : errorText(e, t('disc.send_failed')))
    },
  })
  const set = (k) => (v) => { setAnswers((a) => ({ ...a, [k]: v })); setErrs((x) => ({ ...x, [k]: '' })); setFormErr('') }
  const submit = (e) => {
    e.preventDefault()
    const local = check(questions, answers, t)
    setErrs(local)
    if (Object.keys(local).length) {
      setFormErr(t('disc.fix'))
      const first = questions.find((q) => local[q.key])
      setTimeout(() => document.querySelector(`[data-testid="p14-onb-q-${first.key}"] input, [data-testid="p14-onb-q-${first.key}"] textarea`)?.focus(), 0)
      return
    }
    setConfirming(true)
  }
  const visible = questions.filter((q) => shown(q, answers))
  const busy = send.isPending
  return (
    <form onSubmit={submit} noValidate className="space-y-4 border-t border-slate-100 pt-4" data-testid={`p14-onb-fill-${item.id}`}>
      {item.intro && <p className="text-sm text-slate-700 whitespace-pre-line [overflow-wrap:anywhere]"><bdi>{item.intro}</bdi></p>}
      {item.note && (
        <p className="text-sm text-slate-700 rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 [overflow-wrap:anywhere]">
          <span className="font-medium">{t('disc.note')}:</span> <bdi>{item.note}</bdi>
        </p>
      )}
      <ol className="space-y-5">
        {visible.map((q) => (
          <Question key={q.key} q={q} n={questions.indexOf(q) + 1} value={answers[q.key]} onChange={set(q.key)} error={errs[q.key]} disabled={busy} />
        ))}
      </ol>
      {formErr && (
        <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid="p14-onb-fill-error">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0">{formErr}</span>
        </p>
      )}
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onCancel} disabled={busy}>{t('disc.back')}</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="p14-onb-fill-send">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {busy ? t('disc.sending') : t('disc.send')}
        </button>
      </div>
      {confirming && (
        <Modal title={t('disc.confirm_title')} onClose={() => setConfirming(false)} closeLabel={t('disc.close')} testid="p14-onb-confirm">
          <div className="space-y-4">
            <p className="text-sm text-slate-700">{t('disc.confirm_text')}</p>
            <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setConfirming(false)}>{t('disc.back')}</button>
              <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => send.mutate()} disabled={busy} data-testid="p14-onb-confirm-ok">
                {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {busy ? t('disc.sending') : t('disc.send')}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </form>
  )
}

export default function Disclosures() {
  const { t, fmtDate } = useI18n()
  const [open, setOpen] = useState(null)
  const [viewing, setViewing] = useState(null)
  const q = useQuery({ queryKey: ['disclosures-mine'], queryFn: () => api.get('/api/disclosures/mine').then((r) => r.data) })
  const day = (iso) => (iso ? fmtDate(String(iso).slice(0, 10), { day: 'numeric', month: 'short', year: 'numeric' }) : '')
  const pending = q.data?.pending || []
  const done = q.data?.done || []
  const count = (n) => (n === 1 ? t('disc.questions_one') : t('disc.questions', { n }))
  return (
    <div className="space-y-4 max-w-3xl" data-testid="p14-onb-disclosures-page">
      <div className="min-w-0">
        <h1 className="page-title flex items-center gap-2"><ClipboardPen size={22} className="text-brand-600" aria-hidden="true" /> {t('nav.disclosures')}</h1>
        <p className="page-subtitle">{t('disc.subtitle')}</p>
      </div>

      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('disc.load_error')} testId="p14-onb-load-error" />
      ) : !pending.length && !done.length ? (
        <div className="card"><EmptyState icon={ClipboardPen} title={t('disc.empty_title')} text={t('disc.empty_text')} testid="p14-onb-empty" /></div>
      ) : (
        <>
          {pending.length > 0 && (
            <section className="space-y-3" aria-labelledby="p14-onb-to-fill">
              <h2 id="p14-onb-to-fill" className="section-title">{t('disc.to_fill')}</h2>
              <ul className="space-y-3">
                {pending.map((d) => (
                  <li key={d.id} className={`card p-4 space-y-3 ${d.overdue ? 'border-amber-300' : ''}`} data-testid={`p14-onb-pending-${d.id}`}>
                    <div className="flex flex-wrap items-start gap-2">
                      <div className="min-w-0 me-auto">
                        <p className="font-semibold text-slate-900 [overflow-wrap:anywhere]"><bdi>{d.title}</bdi></p>
                        <p className={`text-xs mt-0.5 flex items-center gap-1 ${d.overdue ? 'text-amber-800' : 'text-slate-500'}`} data-testid={`p14-onb-due-${d.id}`}>
                          {d.overdue ? <AlertTriangle size={12} aria-hidden="true" /> : <CalendarClock size={12} aria-hidden="true" />}
                          {d.overdue ? t('disc.overdue', { date: day(d.due_on) }) : t('disc.due', { date: day(d.due_on) })} · {count((d.questions || []).length)}
                        </p>
                      </div>
                      <KindChip kind={d.kind} />
                    </div>
                    {open === d.id ? (
                      <FillForm item={d} onDone={() => setOpen(null)} onCancel={() => setOpen(null)} />
                    ) : (
                      <button type="button" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" onClick={() => setOpen(d.id)} data-testid={`p14-onb-open-${d.id}`}>
                        <ClipboardPen size={15} aria-hidden="true" /> {t('disc.fill')}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {done.length > 0 && (
            <section className="space-y-3" aria-labelledby="p14-onb-sent">
              <h2 id="p14-onb-sent" className="section-title">{t('disc.sent')}</h2>
              <ul className="card divide-y divide-slate-100">
                {done.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center gap-2 p-3" data-testid={`p14-onb-done-${d.id}`}>
                    <CheckCircle2 size={16} className="text-emerald-700 shrink-0" aria-hidden="true" />
                    <div className="min-w-0 me-auto">
                      <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]"><bdi>{d.title}</bdi></p>
                      <p className="text-xs text-slate-500">{t('disc.sent_on', { date: day(d.submitted_at) })}</p>
                    </div>
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setViewing(d)} data-testid={`p14-onb-view-${d.id}`}>
                      <Eye size={15} aria-hidden="true" /> {t('disc.view')}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
      <p className="text-xs text-slate-500 flex items-start gap-1.5"><Info size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> {t('disc.who_sees')}</p>

      {viewing && (
        <Modal title={viewing.title} subtitle={t('disc.sent_on', { date: day(viewing.submitted_at) })} onClose={() => setViewing(null)} closeLabel={t('disc.close')} testid="p14-onb-view">
          <AnswerList questions={viewing.questions} answers={viewing.answers}
            labels={{ yes: t('disc.yes'), no: t('disc.no'), none: t('disc.not_answered') }} />
        </Modal>
      )}
    </div>
  )
}
