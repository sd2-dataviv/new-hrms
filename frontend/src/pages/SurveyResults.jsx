import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  BarChart3, Users, Download, Loader2, Lock, Eye, EyeOff, MessageSquareText, Sparkles, Save, Share2, XCircle, TrendingUp,
  Pencil, CalendarClock, Repeat, FileEdit, Gauge,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay, ProgressBar } from '../components/journeyCommon'
import { splitErrors, FormError, blobError } from '../components/expenseCommon'
import { BackLink, downloadFile } from '../components/performanceCommon'
import {
  AnonBadge, FEWER, HiddenNote, KIND_LABEL, REPEAT_LABEL, SpreadBar, SurveyStatus, enpsTone, enpsWords, useSurveyRefresh,
} from '../components/surveyCommon'
import { checkField, checkForm, focusFirstError, todayISO } from '../services/validate'

/* Phase 16 A: one survey's results (/surveys/admin/:id), for HR.
 *   The response rate; each question's spread; the eNPS (% of 9-10 minus % of 0-6) and its trend over the rounds;
 *   each rating / eNPS question by department, site and worker type; the comments; an AI summary of the comments
 *   (HR edits it before saving); a short post to the feed; the Excel export.
 * An anonymous survey: the server holds back the whole survey, any group and any value with fewer than 5 answers
 * ("Fewer than 5 answers") and never sends who wrote what. A named survey (it says so) lists each person's answers. */

const DIMS = [['department', 'Department'], ['location', 'Site'], ['worker_type', 'Worker Type']]

function Stat({ label, value, sub, testid }) {
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2 min-w-0">
      <p className="text-[11px] font-semibold uppercase text-slate-500">{label}</p>
      <p className="text-lg font-semibold text-slate-900 tabular-nums" data-testid={testid}>{value}</p>
      {sub && <p className="text-xs text-slate-500">{sub}</p>}
    </div>
  )
}

function Enps({ enps, trend }) {
  const rounds = (trend || []).filter((t) => t.status !== 'draft')
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sr-enps-title" data-testid="sr-enps">
      <h2 id="sr-enps-title" className="section-title mb-0 flex items-center gap-1.5"><Gauge size={15} className="text-brand-600" aria-hidden="true" /> eNPS</h2>
      {enps ? (
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <p className={`text-4xl font-bold tabular-nums ${enpsTone(enps.score)}`} data-testid="sr-enps-score">{enps.score > 0 ? `+${enps.score}` : enps.score}</p>
            <p className="text-xs text-slate-500">{enpsWords(enps.score)} · from {enps.n} answers</p>
          </div>
          <div className="flex-1 min-w-[12rem] space-y-1">
            <SpreadBar label="Promoters (9–10)" count={enps.promoters} pct={enps.promoters_pct} tone="bg-emerald-500" />
            <SpreadBar label="Passives (7–8)" count={enps.passives} pct={100 - enps.promoters_pct - enps.detractors_pct} tone="bg-slate-400" />
            <SpreadBar label="Detractors (0–6)" count={enps.detractors} pct={enps.detractors_pct} tone="bg-red-500" />
          </div>
        </div>
      ) : <HiddenNote testid="sr-enps-hidden" />}
      <p className="text-xs text-slate-500">eNPS = % of people answering 9–10 minus % answering 0–6 (from −100 to +100).</p>
      {rounds.length > 1 && (
        <div>
          <p className="text-xs font-semibold text-slate-600 flex items-center gap-1"><TrendingUp size={13} aria-hidden="true" /> Trend over the rounds</p>
          <ol className="mt-1 space-y-1" data-testid="sr-trend">
            {rounds.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center gap-2 text-sm">
                <Link to={`/surveys/admin/${t.id}`} className="text-brand-700 hover:underline min-w-[5.5rem]">Round {t.round_no}</Link>
                <span className="text-xs text-slate-500 min-w-[6rem]">{fmtDay(t.opens_on)}</span>
                {t.hidden || t.enps == null ? <HiddenNote compact text={t.hidden ? FEWER : 'No eNPS'} />
                  : <span className={`font-semibold tabular-nums ${enpsTone(t.enps)}`} data-testid={`sr-trend-${t.round_no}`}>{t.enps > 0 ? `+${t.enps}` : t.enps}</span>}
                <span className="text-xs text-slate-500 ms-auto">{t.rate != null ? `${t.rate}% answered` : ''}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  )
}

function QuestionResult({ q, n }) {
  return (
    <li className="card p-4 space-y-2" data-testid={`sr-q-${q.id}`}>
      <div className="flex flex-wrap items-start gap-2">
        <p className="font-medium text-slate-900 min-w-0 flex-1 break-words" dir="auto">{n}. {q.text}</p>
        <span className="text-xs text-slate-500">{q.kind_label}</span>
      </div>
      {q.hidden ? <HiddenNote testid={`sr-q-${q.id}-hidden`} /> : (
        <>
          <p className="text-xs text-slate-500">
            {q.answered} answer{q.answered === 1 ? '' : 's'}
            {q.average != null && <> · average <strong className="text-slate-800 tabular-nums">{q.average}</strong></>}
            {q.favourable_pct != null && <> · <strong className="text-slate-800">{q.favourable_pct}%</strong> agree</>}
            {q.enps && <> · eNPS <strong className={enpsTone(q.enps.score)}>{q.enps.score}</strong></>}
            {q.kind === 'text' && <> · {q.comment_count} comment{q.comment_count === 1 ? '' : 's'} (listed below)</>}
          </p>
          {(q.spread || []).length > 0 && (
            <div className="space-y-1">
              {q.spread.map((sp) => <SpreadBar key={sp.value} label={q.kind === 'rating' ? `${sp.value} · ${sp.label}` : sp.label} count={sp.count} pct={sp.pct} />)}
            </div>
          )}
        </>
      )}
    </li>
  )
}

function Slices({ slices, questions }) {
  const [dim, setDim] = useState('department')
  const numeric = (questions || []).filter((q) => q.kind === 'rating' || q.kind === 'enps')
  const groups = slices?.[dim] || []
  if (!numeric.length) return null
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sr-slices-title" data-testid="sr-slices">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="sr-slices-title" className="section-title mb-0 me-auto flex items-center gap-1.5"><Users size={15} className="text-brand-600" aria-hidden="true" /> By Group</h2>
        <div role="tablist" aria-label="Break down by" className="flex flex-wrap gap-1">
          {DIMS.map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={dim === k} onClick={() => setDim(k)} data-testid={`sr-dim-${k}`}
              className={`min-h-11 sm:min-h-8 px-3 rounded-lg text-sm font-medium ${dim === k ? 'bg-brand-600 text-white' : 'bg-slate-100 text-slate-700 hover:bg-slate-200'}`}>
              {l}
            </button>
          ))}
        </div>
      </div>
      <p className="text-xs text-slate-500">Average of each rating question (1–5) and the eNPS, per group. A group with fewer than 5 answers is hidden, and so is the next smallest if that would give it away.</p>
      <div className="overflow-x-auto scroll-thin -mx-1 px-1">
        <table className="min-w-full text-sm">
          <thead>
            <tr className="text-start text-xs text-slate-500">
              <th scope="col" className="text-start font-semibold py-1.5 pe-3">Group</th>
              <th scope="col" className="text-end font-semibold py-1.5 pe-3">Answers</th>
              {numeric.map((q, i) => (
                <th key={q.id} scope="col" className="text-end font-semibold py-1.5 pe-3 whitespace-nowrap" title={q.text}>
                  Q{(questions.indexOf(q) ?? i) + 1}{q.kind === 'enps' ? ' eNPS' : ''}
                </th>
              ))}
            </tr>
          </thead>
          <tbody data-testid={`sr-slice-${dim}`}>
            {groups.map((g) => (
              <tr key={g.label} className="border-t border-slate-100">
                <th scope="row" className="text-start font-medium text-slate-800 py-1.5 pe-3 max-w-[12rem] truncate" dir="auto" title={g.label}>{g.label}</th>
                {g.hidden ? (
                  <td colSpan={numeric.length + 1} className="py-1.5 pe-3"><HiddenNote compact /></td>
                ) : (
                  <>
                    <td className="text-end tabular-nums py-1.5 pe-3">{g.count}</td>
                    {numeric.map((q) => {
                      const v = g.values?.[String(q.id)]
                      return <td key={q.id} className="text-end tabular-nums py-1.5 pe-3">{v == null ? <span className="text-slate-400" title={FEWER}>—</span> : v}</td>
                    })}
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Comments({ comments, anonymous }) {
  if (!comments.length) return null
  const byQ = []
  for (const c of comments) {
    let g = byQ.find((x) => x.id === c.question_id)
    if (!g) byQ.push((g = { id: c.question_id, question: c.question, items: [] }))
    g.items.push(c)
  }
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sr-comments-title" data-testid="sr-comments">
      <h2 id="sr-comments-title" className="section-title mb-0 flex items-center gap-1.5">
        <MessageSquareText size={15} className="text-brand-600" aria-hidden="true" /> Comments ({comments.length})
        {anonymous && <span className="text-xs font-normal text-slate-500 inline-flex items-center gap-1"><Lock size={11} aria-hidden="true" /> without names</span>}
      </h2>
      {byQ.map((g) => (
        <div key={g.id} className="space-y-1.5">
          <p className="text-xs font-semibold text-slate-600" dir="auto">{g.question}</p>
          <ul className="space-y-1.5">
            {g.items.map((c, i) => (
              <li key={i} className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-800 whitespace-pre-line break-words" dir="auto">
                {c.person && <span className="block text-xs font-semibold text-slate-600">{c.person.name}</span>}
                {c.text}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  )
}

function Summary({ r, sid }) {
  const refresh = useSurveyRefresh()
  const [text, setText] = useState(r.summary || '')
  const [err, setErr] = useState('')
  useEffect(() => { setText(r.summary || '') }, [r.summary])
  const draft = useMutation({
    mutationFn: () => api.post(`/api/surveys/admin/${sid}/ai-summary`).then((x) => x.data),
    onSuccess: (d) => { setText(d.text); setErr(''); toast.success('A draft from the AI: check and edit it, then save') },
    onError: (e) => { const m = splitErrors(e, [], 'The AI could not summarise the comments'); setErr(m.text || m.toast); toast.error(m.toast) },
  })
  const save = useMutation({
    mutationFn: () => api.put(`/api/surveys/admin/${sid}/summary`, { text }).then((x) => x.data),
    onSuccess: () => { toast.success('Summary saved'); setErr(''); refresh() },
    onError: (e) => { const m = splitErrors(e, ['text'], 'Could not save the summary'); setErr(m.fields.text || m.text); toast.error(m.toast) },
  })
  return (
    <section className="card p-4 space-y-2" aria-labelledby="sr-summary-title" data-testid="sr-summary">
      <h2 id="sr-summary-title" className="section-title mb-0 flex items-center gap-1.5"><Sparkles size={15} className="text-brand-600" aria-hidden="true" /> Summary of the Comments</h2>
      <p className="text-xs text-slate-500">The AI reads the comments only (never who wrote them) and drafts the themes and the tone. Edit it before you save or share it.</p>
      <label htmlFor="sr-summary-text" className="sr-only">Summary</label>
      <textarea id="sr-summary-text" className="input w-full min-h-32" rows={7} maxLength={4000} value={text} onChange={(e) => { setText(e.target.value); setErr('') }}
        {...errProps('sr-summary-text', err)} data-testid="sr-summary-text" placeholder="Themes: …  Tone: …" />
      <FieldError id="sr-summary-text-error" text={err} />
      <div className="grid grid-cols-1 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => draft.mutate()} disabled={draft.isPending} data-testid="sr-ai">
          {draft.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Sparkles size={15} aria-hidden="true" />} Draft with AI
        </button>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => { const m = checkField(text, { max: 4000 }); if (m) { setErr(m); document.getElementById('sr-summary-text')?.focus(); return } save.mutate() }} disabled={save.isPending} data-testid="sr-summary-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Summary'}
        </button>
      </div>
      {r.summary_at && <p className="text-[11px] text-slate-500">Saved {fmtDay(r.summary_at)}</p>}
    </section>
  )
}

function Share({ r, sid }) {
  const refresh = useSurveyRefresh()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const base = `${r.survey.title}: thank you! ${r.answered} of ${r.invited} answered (${r.rate ?? 0}%).${r.enps ? ` Our eNPS is ${r.enps.score}.` : ''}${r.summary ? `\n\n${r.summary}` : ''}`
  const share = useMutation({
    mutationFn: () => api.post(`/api/surveys/admin/${sid}/share`, { text: text.trim() || null }).then((x) => x.data),
    onSuccess: () => { toast.success('Posted to the feed'); setOpen(false); refresh() },
    onError: (e) => { const m = splitErrors(e, ['text'], 'Could not post it'); setErr(m.fields.text || m.text); toast.error(m.toast) },
  })
  return (
    <section className="card p-4 space-y-2" aria-labelledby="sr-share-title" data-testid="sr-share">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="sr-share-title" className="section-title mb-0 me-auto flex items-center gap-1.5"><Share2 size={15} className="text-brand-600" aria-hidden="true" /> Share with Everyone</h2>
        {r.shared_at && <span className="text-xs text-emerald-700">Posted {fmtDay(r.shared_at)}</span>}
        {!open && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => { setText(base); setOpen(true) }} data-testid="sr-share-open">
            <Share2 size={15} aria-hidden="true" /> Post to the Feed…
          </button>
        )}
      </div>
      {open && (
        <div className="space-y-2">
          <label htmlFor="sr-share-text" className="label">The post (no names, no small groups)</label>
          <textarea id="sr-share-text" className="input w-full min-h-28" rows={5} maxLength={4000} value={text} onChange={(e) => { setText(e.target.value); setErr('') }}
            {...errProps('sr-share-text', err)} data-testid="sr-share-text" />
          <FieldError id="sr-share-text-error" text={err} />
          <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpen(false)} disabled={share.isPending}>Back</button>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => { const m = checkField(text, { max: 4000 }); if (m) { setErr(m); document.getElementById('sr-share-text')?.focus(); return } share.mutate() }} disabled={share.isPending} data-testid="sr-share-yes">
              {share.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Share2 size={15} aria-hidden="true" />} {share.isPending ? 'Posting…' : 'Post'}
            </button>
          </div>
        </div>
      )}
    </section>
  )
}

function EditOpen({ s }) {
  const refresh = useSurveyRefresh()
  const [editing, setEditing] = useState(false)
  const [f, setF] = useState({ title: s.title, closes_on: s.closes_on || '', whatsapp: s.whatsapp })
  const [errors, setErrors] = useState({})
  const [closing, setClosing] = useState(false)
  const [stop, setStop] = useState(false)
  const save = useMutation({
    mutationFn: () => api.put(`/api/surveys/admin/${s.id}`, { title: f.title.trim(), closes_on: f.closes_on || null, whatsapp: f.whatsapp }).then((x) => x.data),
    onSuccess: () => { toast.success('Saved'); setEditing(false); setErrors({}); refresh() },
    onError: (e) => {
      const m = splitErrors(e, ['title', 'closes_on'], 'Could not save')
      setErrors({ ...m.fields, _: m.text })
      toast.error(m.toast)
      setTimeout(() => document.getElementById(m.fields.title ? 'sr-edit-title' : 'sr-edit-closes')?.focus(), 0)
    },
  })
  const close = useMutation({
    mutationFn: () => api.post(`/api/surveys/admin/${s.id}/close`, { stop_repeat: stop }).then((x) => x.data),
    onSuccess: (d) => { toast.success(d.next_round ? `Closed. Round ${d.next_round.round_no} opens ${fmtDay(d.next_round.opens_on)}` : 'Closed'); setClosing(false); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not close it').toast),
  })
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {!editing && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(true)} data-testid="sr-edit">
            <Pencil size={15} aria-hidden="true" /> Change Title or Last Day
          </button>
        )}
        {!closing && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" onClick={() => setClosing(true)} data-testid="sr-close">
            <XCircle size={15} aria-hidden="true" /> Close Now…
          </button>
        )}
      </div>
      {editing && (
        <form className="card p-3 space-y-2" noValidate onSubmit={(e) => {
          e.preventDefault()
          const errs = checkForm(f, {
            title: { required: true, min: 3, max: 160, requiredText: 'A title, e.g. Monthly pulse' },
            closes_on: { minDate: s.opens_on && s.opens_on > todayISO() ? s.opens_on : todayISO(), minDateText: 'The last day is today or later' },
          })
          setErrors(errs)
          if (Object.keys(errs).length) { focusFirstError(); return }
          save.mutate()
        }}>
          <div className="grid gap-2 sm:grid-cols-2">
            <div>
              <label htmlFor="sr-edit-title" className="label label-req">Title</label>
              <input id="sr-edit-title" className="input min-h-11 sm:min-h-0" value={f.title} maxLength={160} onChange={(e) => { setF({ ...f, title: e.target.value }); setErrors((x) => ({ ...x, title: undefined })) }} {...errProps('sr-edit-title', errors.title)} />
              <FieldError id="sr-edit-title-error" text={errors.title} />
            </div>
            <div>
              <label htmlFor="sr-edit-closes" className="label">Last day to answer</label>
              <input id="sr-edit-closes" type="date" className="input min-h-11 sm:min-h-0" value={f.closes_on} min={todayISO()} onChange={(e) => { setF({ ...f, closes_on: e.target.value }); setErrors((x) => ({ ...x, closes_on: undefined })) }} {...errProps('sr-edit-closes', errors.closes_on)} />
              <FieldError id="sr-edit-closes-error" text={errors.closes_on} />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
            <input type="checkbox" className="h-4 w-4" checked={f.whatsapp} onChange={(e) => setF({ ...f, whatsapp: e.target.checked })} /> Send reminders on WhatsApp too (to those who opted in)
          </label>
          <FormError text={errors._} />
          <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing(false)}>Back</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending}>
              {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
            </button>
          </div>
        </form>
      )}
      {closing && (
        <div className="rounded-lg bg-red-50 p-3 space-y-2" role="alertdialog" aria-labelledby="sr-close-text">
          <p id="sr-close-text" className="text-sm text-slate-800">Close it now? Nobody can answer after this.</p>
          {s.repeat !== 'none' && (
            <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
              <input type="checkbox" className="h-4 w-4" checked={stop} onChange={(e) => setStop(e.target.checked)} data-testid="sr-stop-repeat" />
              Stop repeating (no next round)
            </label>
          )}
          <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setClosing(false)} disabled={close.isPending}>Back</button>
            <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 min-h-11 sm:min-h-0" onClick={() => close.mutate()} disabled={close.isPending} data-testid="sr-close-yes">
              {close.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <XCircle size={15} aria-hidden="true" />} Close
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

export default function SurveyResults() {
  const { id } = useParams()
  const q = useQuery({ queryKey: ['survey-results', id], queryFn: () => api.get(`/api/surveys/admin/${id}/results`).then((r) => r.data) })
  const [downloading, setDownloading] = useState(false)
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the results" />
  const r = q.data
  const s = r.survey
  const excel = async () => {
    setDownloading(true)
    try { await downloadFile(`/api/surveys/admin/${id}/export`, 'survey_results.xlsx') } catch (e) { toast.error(await blobError(e, 'Could not download the Excel file')) } finally { setDownloading(false) }
  }
  const hasEnps = (s.questions || []).some((x) => x.kind === 'enps')
  return (
    <div className="space-y-4 max-w-5xl" data-testid="survey-results-page">
      <BackLink to="/surveys/admin">All Surveys</BackLink>
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 me-auto space-y-1">
          <h1 className="page-title break-words" dir="auto" data-testid="sr-title">{s.title}{s.round_no > 1 && <span className="text-slate-500 font-normal"> · round {s.round_no}</span>}</h1>
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
            <SurveyStatus status={s.status} testid="sr-status" />
            <AnonBadge anonymous={s.anonymous} />
            <span>{KIND_LABEL[s.kind] || s.kind}</span>
            {s.opens_on && <span className="inline-flex items-center gap-1">· <CalendarClock size={11} aria-hidden="true" /> {fmtDay(s.opens_on)} – {fmtDay(s.closes_on)}</span>}
            {s.repeat !== 'none' && <span className="inline-flex items-center gap-1">· <Repeat size={11} aria-hidden="true" /> {REPEAT_LABEL[s.repeat]}</span>}
          </div>
        </div>
        {s.status === 'draft' ? (
          <Link to={`/surveys/admin?edit=${s.id}`} className="btn-primary min-h-11 sm:min-h-0"><FileEdit size={15} aria-hidden="true" /> Edit the Draft</Link>
        ) : (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={excel} disabled={downloading} data-testid="sr-excel">
            {downloading ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Download size={15} aria-hidden="true" />} Excel
          </button>
        )}
      </div>
      {!s.anonymous && (
        <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 flex items-start gap-2" data-testid="sr-named">
          <Eye size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> A named survey: people were told HR sees their names with their answers.
        </p>
      )}
      {(s.status === 'open' || s.status === 'scheduled') && <EditOpen s={s} />}

      <section className="card p-4 space-y-3" aria-labelledby="sr-rate-title">
        <h2 id="sr-rate-title" className="section-title mb-0 flex items-center gap-1.5"><BarChart3 size={15} className="text-brand-600" aria-hidden="true" /> Response Rate</h2>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          <Stat label="Asked" value={r.invited} testid="sr-invited" />
          <Stat label="Answered" value={r.answered} testid="sr-answered" />
          <Stat label="Rate" value={r.rate == null ? '—' : `${r.rate}%`} testid="sr-rate" />
        </div>
        <ProgressBar value={r.rate || 0} label="Response rate" />
      </section>

      {r.hidden ? (
        <section className="card p-6 text-center space-y-1" data-testid="sr-hidden">
          <EyeOff size={28} className="mx-auto text-slate-400" aria-hidden="true" />
          <p className="font-semibold text-slate-900">{FEWER}</p>
          <p className="text-sm text-slate-600">To keep the answers anonymous, nothing is shown until at least {r.min_group} people have answered.</p>
        </section>
      ) : (
        <>
          {hasEnps && <Enps enps={r.enps} trend={r.trend} />}
          <section aria-labelledby="sr-qs-title" className="space-y-2">
            <h2 id="sr-qs-title" className="section-title mb-0">Each Question</h2>
            <ol className="space-y-2" data-testid="sr-questions">{r.questions.map((x, i) => <QuestionResult key={x.id} q={x} n={i + 1} />)}</ol>
          </section>
          <Slices slices={r.slices} questions={r.questions} />
          <Comments comments={r.comments} anonymous={s.anonymous} />
          {!s.anonymous && r.people.length > 0 && (
            <section className="card p-4 space-y-2" aria-labelledby="sr-people-title" data-testid="sr-people">
              <h2 id="sr-people-title" className="section-title mb-0 flex items-center gap-1.5"><Users size={15} className="text-brand-600" aria-hidden="true" /> Answers by Person</h2>
              <div className="overflow-x-auto scroll-thin">
                <table className="min-w-full text-sm">
                  <thead>
                    <tr className="text-xs text-slate-500">
                      <th scope="col" className="text-start font-semibold py-1.5 pe-3">Name</th>
                      {r.questions.map((x, i) => <th key={x.id} scope="col" className="text-start font-semibold py-1.5 pe-3" title={x.text}>Q{i + 1}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {r.people.map((p, k) => (
                      <tr key={p.person?.id ?? k} className="border-t border-slate-100 align-top">
                        <th scope="row" className="text-start font-medium py-1.5 pe-3 whitespace-nowrap">{p.person?.name || 'Former employee'}</th>
                        {r.questions.map((x) => <td key={x.id} className="py-1.5 pe-3 max-w-[16rem] break-words" dir="auto">{p.answers[String(x.id)] || '—'}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
          {r.comments.length > 0 && <Summary r={r} sid={id} />}
          {s.status !== 'draft' && <Share r={r} sid={id} />}
        </>
      )}
    </div>
  )
}
