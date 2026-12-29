import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ClipboardCheck, Loader2, Lock, Save, Send, Check, X, FolderOpen, Signature, CalendarCheck2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { useAuth } from '../../context/AuthContext'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { Modal } from '../../components/salaryCommon'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { fmtDay, fmtWhen } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Badge, Field, FileList, QUESTION_CATEGORIES, PRESCREEN, money } from '../../components/hiringCommon'
import { IvStatusBadge, ModeText, PanelStatus, RECS, RecBadge, ScoreRadios, nameList, sheetText } from './interviewCommon'

function CardView({ card, title }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid="scorecard-other">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <b className="text-slate-900">{title}</b>
        {card.overall && <Badge tone="brand">Overall {card.overall}/5</Badge>}
        <RecBadge value={card.recommendation} />
        <span className="text-xs text-slate-500 ms-auto">{card.submitted_at ? `Submitted ${fmtWhen(card.submitted_at)}` : 'Draft'}</span>
      </div>
      {(card.ratings || []).length > 0 && (
        <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[1fr_auto]">
          {card.ratings.map((r) => (
            <div key={r.criterion} className="contents">
              <dt className="text-slate-600">{r.criterion}{r.note && <span className="block text-xs text-slate-500">{r.note}</span>}</dt>
              <dd className="font-medium tabular-nums">{r.score ?? '—'}</dd>
            </div>
          ))}
        </dl>
      )}
      {card.note && <p className="text-sm text-slate-700 whitespace-pre-wrap">{card.note}</p>}
    </div>
  )
}

// Others' submitted scorecards (HR and the hiring manager)
function Others({ cards }) {
  if (!cards.length) return null
  return (
    <section className="card p-4 space-y-2" aria-labelledby="sc-others-h">
      <h3 id="sc-others-h" className="text-sm font-semibold text-slate-900">Other Interviewers' Scorecards <span className="font-normal text-slate-400">(read-only)</span></h3>
      {cards.map((c) => <CardView key={c.id} card={c} title={c.interviewer || `#${c.interviewer_id}`} />)}
    </section>
  )
}

function Header({ iv, back, full }) {
  return (
    <div className="card p-4 flex flex-wrap items-start gap-3" data-testid="scorecard-header">
      <Link to={back} className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10 inline-flex items-center justify-center" aria-label="Back to interviews"><ArrowLeft size={18} className="rtl:rotate-180" /></Link>
      <div className="flex-1 min-w-0 space-y-0.5">
        <h2 className="text-lg font-semibold text-slate-900 [overflow-wrap:anywhere]">{iv.applicant.name} <span className="font-normal text-slate-500">· {iv.round_no}. {iv.round_name}</span></h2>
        <p className="text-sm text-slate-600">{iv.vacancy.title} <span className="font-mono text-xs" dir="ltr">{iv.vacancy.code}</span> · {iv.label} <span className="text-slate-500">({iv.timezone})</span> · {iv.minutes} min</p>
        <p className="text-sm flex flex-wrap gap-x-3"><ModeText mode={iv.mode} place={iv.place} />{!(full && iv.status === 'scheduled') && <span className="text-slate-600">{nameList(iv.interviewers) || 'No interviewer set'}</span>}</p>
        {full?.reception?.length > 0 && <p className="text-xs text-slate-500">Reception: {nameList(full.reception)}</p>}
        {full && iv.status === 'scheduled' && <div className="pt-1"><PanelStatus iv={full} testid="scorecard-panel-status" /></div>}
      </div>
      <IvStatusBadge status={iv.status} result={iv.result} testid="scorecard-status" />
    </div>
  )
}

/* §70 (REC-07): a panel member says they can come, or can't (HR is told) */
function CantCome({ iv, onClose }) {
  const qc = useQueryClient()
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const send = useMutation({
    mutationFn: () => api.post(`/api/recruit/interviews/${iv.id}/reply`, { reply: 'no', note: note.trim() || null }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('HR is told you can’t come'); onClose() },
    onError: (e) => { const x = splitErrors(e, ['note'], 'Could not send your answer'); setErr(x.fields.note || x.text); toast.error(x.toast) },
  })
  return (
    <Modal title="I Can't Come" titleId="cant-come-title" onClose={() => confirmDiscard(!!note.trim()) && onClose()} testid="panel-cant-dialog">
      <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); if (note.trim().length > 300) { setErr('Keep it to 300 characters'); return } send.mutate() }}>
        <p className="text-sm text-slate-600">HR is told at once, so they can find someone else or move the time.</p>
        <Field id="cant-note" label="Why, or a time that suits you" hint="optional" error={err}>
          <textarea id="cant-note" className="input" rows={2} maxLength={300} value={note} onChange={(e) => { setNote(e.target.value); setErr('') }}
            placeholder="e.g. On leave that day; after 3 pm works" data-testid="panel-cant-note" {...invalidProps('cant-note', err)} />
        </Field>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={() => confirmDiscard(!!note.trim()) && onClose()}>Back</button>
          <button type="submit" className="btn-primary" disabled={send.isPending} data-testid="panel-cant-send">{send.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {send.isPending ? 'Sending…' : 'Tell HR'}</button>
        </div>
      </form>
    </Modal>
  )
}

function PanelReply({ iv, me }) {
  const qc = useQueryClient()
  const [cant, setCant] = useState(false)
  const mine = (iv.panel_replies || {})[String(me)]
  const yes = useMutation({
    mutationFn: () => api.post(`/api/recruit/interviews/${iv.id}/reply`, { reply: 'yes' }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring'] }); toast.success('Thank you: you confirmed you can come') },
    onError: (e) => { qc.invalidateQueries({ queryKey: ['hiring', 'interview', iv.id] }); toast.error(errorText(e, 'Could not send your answer')) },
  })
  return (
    <section className={`card p-4 space-y-3 ${mine?.reply === 'yes' ? 'border-emerald-200' : mine?.reply === 'no' ? 'border-red-200' : 'border-amber-200 bg-amber-50/40'}`} aria-labelledby="panel-reply-h" data-testid="panel-reply">
      <h3 id="panel-reply-h" className="text-sm font-semibold text-slate-900 flex items-center gap-2"><CalendarCheck2 size={16} className="text-brand-600" aria-hidden="true" /> Can You Come?</h3>
      <p className="text-sm text-slate-700" role="status" data-testid="panel-reply-now">
        {mine?.reply === 'yes' ? `You confirmed you can come${mine.at ? ` (${fmtWhen(mine.at)})` : ''}.`
          : mine?.reply === 'no' ? `You said you can't come${mine.note ? `: “${mine.note}”` : ''}. HR knows.`
            : `You are on the panel for ${iv.label}. Please tell HR if you can come.`}
      </p>
      <div className="flex flex-wrap gap-2">
        {mine?.reply !== 'yes' && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => yes.mutate()} disabled={yes.isPending} data-testid="panel-confirm">
            {yes.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} Confirm I Can Come
          </button>
        )}
        {mine?.reply !== 'no' && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setCant(true)} disabled={yes.isPending} data-testid="panel-cant">
            <X size={15} aria-hidden="true" /> I Can't Come
          </button>
        )}
      </div>
      {cant && <CantCome iv={iv} onClose={() => setCant(false)} />}
    </section>
  )
}

const answerText = (x) => (x === true || x === 'yes' ? 'Yes' : x === false || x === 'no' ? 'No' : x === null || x === undefined || x === '' ? '—' : String(x))

function Sub({ title, children, open = false, testid }) {
  return (
    <details className="rounded-lg border border-slate-200 bg-white" open={open} data-testid={testid}>
      <summary className="cursor-pointer px-3 min-h-11 sm:min-h-10 flex items-center text-sm font-medium text-slate-800">{title}</summary>
      <div className="px-3 pb-3 text-sm text-slate-700 space-y-2 [overflow-wrap:anywhere]">{children}</div>
    </details>
  )
}

/* §70 (REC-07): what the panel reads before the interview; files open through this interview (logged) */
function Pack({ iv }) {
  const p = iv.pack
  const a = p.applicant || {}
  const facts = [a.city, a.experience_years !== null && a.experience_years !== undefined ? `${a.experience_years} years' experience` : null,
    a.current_employer ? `now at ${a.current_employer}` : null, a.notice_days !== null && a.notice_days !== undefined ? `notice ${a.notice_days} days` : null].filter(Boolean)
  const groups = Object.keys(QUESTION_CATEGORIES).map((k) => [k, (p.questions || []).filter((q) => (q.category || 'job') === k)]).filter(([, qs]) => qs.length)
  return (
    <section className="card p-4 space-y-3" aria-labelledby="pack-h" data-testid="candidate-pack">
      <h3 id="pack-h" className="text-sm font-semibold text-slate-900 flex items-center gap-2"><FolderOpen size={16} className="text-brand-600" aria-hidden="true" /> Candidate Pack</h3>
      <div className="space-y-1">
        <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{a.name}</p>
        {facts.length > 0 && <p className="text-sm text-slate-600">{facts.join(' · ')}</p>}
        {(a.skills || []).length > 0 && <ul className="flex flex-wrap gap-1" aria-label="Skills">{a.skills.map((s) => <li key={s}><Badge>{s}</Badge></li>)}</ul>}
      </div>
      <div>
        <p className="label">Resume and Files</p>
        <FileList files={p.files || []} pathOf={(f) => `/api/recruit/interviews/${iv.id}/files/${f.id}`} testid="pack-files" />
      </div>
      {p.pay_visible && (p.summary || p.expected_pay) && (
        <div className="rounded-lg bg-slate-50 p-3 text-sm space-y-1" data-testid="pack-pay">
          {p.expected_pay ? <p><span className="text-slate-500">Expects:</span> {money(p.expected_pay, p.currency || 'INR')}</p> : null}
          {p.summary && <p className="text-slate-700">{p.summary}</p>}
        </div>
      )}
      {groups.length > 0 && (
        <Sub title={`Interview Questions (${(p.questions || []).length})`} open testid="pack-questions">
          {groups.map(([k, qs]) => (
            <div key={k}>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{QUESTION_CATEGORIES[k]}</p>
              <ol className="list-decimal ps-5 space-y-0.5">{qs.map((q, i) => <li key={i}>{q.text}</li>)}</ol>
            </div>
          ))}
        </Sub>
      )}
      <Sub title={`Screening Answers (${(p.answers || []).length})`} testid="pack-answers">
        {(p.answers || []).length === 0 ? <p className="text-slate-500">No answers.</p> : (
          <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[1fr_auto]">
            {p.answers.map((x, i) => <div key={i} className="contents"><dt className="text-slate-600">{x.question}</dt><dd className="font-medium text-slate-900">{answerText(x.answer)}</dd></div>)}
          </dl>
        )}
      </Sub>
      {p.prescreen && (
        <Sub title="HR's Phone Pre-screen" testid="pack-prescreen">
          <p><Badge tone={PRESCREEN[p.prescreen.outcome]?.[1]}>{PRESCREEN[p.prescreen.outcome]?.[0] || p.prescreen.outcome}</Badge> {p.prescreen.by_name ? `by ${p.prescreen.by_name}` : ''}{p.prescreen.at ? `, ${fmtWhen(p.prescreen.at)}` : ''}</p>
          {p.prescreen.notes && <p className="whitespace-pre-wrap">{p.prescreen.notes}</p>}
        </Sub>
      )}
      <Sub title={p.form_submitted_at ? `Application Form (filled ${fmtDay(p.form_submitted_at)})` : 'Application Form (not filled yet)'} testid="pack-form">
        {!p.form ? <p className="text-slate-500">The candidate has a link to fill it before the interview.</p> : (
          <>
            {(p.form.references || []).length > 0 ? (
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">References</p>
                <ul className="space-y-0.5">{p.form.references.map((r, i) => <li key={i}>{r.name}{r.relation ? ` (${r.relation})` : ''}{r.phone ? <> · <span dir="ltr">{r.phone}</span></> : ''}</li>)}</ul>
              </div>
            ) : <p className="text-slate-500">No references given.</p>}
            {p.form.declaration_at && <p className="text-xs text-slate-500">Declared true and signed “{p.form.typed_name}” on {fmtWhen(p.form.declaration_at)}</p>}
          </>
        )}
      </Sub>
      {((a.education || []).length > 0 || (a.employers || []).length > 0) && (
        <Sub title="Education and Past Employers" testid="pack-history">
          {(a.education || []).length > 0 && (
            <ul className="space-y-0.5">{a.education.map((e, i) => <li key={i}>{[e.degree, e.institute, e.year].filter(Boolean).join(' · ') || (typeof e === 'string' ? e : '—')}</li>)}</ul>
          )}
          {(a.employers || []).length > 0 && (
            <ul className="space-y-0.5">{a.employers.map((e, i) => <li key={i}>{typeof e === 'string' ? e : [e.name, e.title, [e.from, e.to].filter(Boolean).join(' to ')].filter(Boolean).join(' · ')}</li>)}</ul>
          )}
        </Sub>
      )}
      <Sub title="Job Description" testid="pack-jd">
        {p.job_description ? <p className="whitespace-pre-wrap" dir="auto">{p.job_description}</p> : <p className="text-slate-500">No job description.</p>}
      </Sub>
    </section>
  )
}

// a joint round: the panel rates on one sheet instead of their own scorecards
function SheetCard({ iv, my }) {
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sheet-card-h" data-testid="scorecard-joint">
      <h3 id="sheet-card-h" className="text-sm font-semibold text-slate-900 flex items-center gap-2"><Signature size={16} className="text-brand-600" aria-hidden="true" /> One Joint Rating Sheet</h3>
      <p className="text-sm text-slate-700">This round is rated by the whole panel together on one sheet, and every panel member signs it.</p>
      <p className="text-sm font-medium text-slate-900" data-testid="scorecard-joint-summary">{sheetText(iv.sheet)}</p>
      <Link to={`${my ? '/my-interviews' : '/hiring/interviews'}/${iv.id}/sheet`} className="btn-primary w-full sm:w-auto justify-center" data-testid="open-rating-sheet">
        <Signature size={15} aria-hidden="true" /> Open the Rating Sheet
      </Link>
    </section>
  )
}

const notStarted = (iv) => !!iv?.starts_at && new Date(iv.starts_at) > new Date()

function Form({ data, readOnly }) {
  const qc = useQueryClient()
  const iv = data.interview
  const sc = data.scorecard
  const byName = Object.fromEntries((sc?.ratings || []).map((r) => [r.criterion.toLowerCase(), r]))
  const [rows, setRows] = useState(() => data.criteria.map((c) => ({ criterion: c, score: byName[c.toLowerCase()]?.score ?? null, note: byName[c.toLowerCase()]?.note || '' })))
  const [overall, setOverall] = useState(sc?.overall ?? null)
  const allowed = data.recommendations || Object.keys(RECS)              // §80 D3: yes / no, or the four levels
  const [rec, setRec] = useState(allowed.includes(sc?.recommendation) ? sc.recommendation : '')
  const [note, setNote] = useState(sc?.note || '')
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const upd = (i, patch) => { setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x))); setErr('') }
  // Submitting needs the overall mark and a recommendation (as the server checks)
  const send = (submit) => {
    const es = checkForm({ overall, rec, note }, {
      ...(submit ? { overall: { required: true, requiredText: 'Give the overall mark to submit' }, rec: { required: true, requiredText: 'Pick a recommendation to submit' } } : {}),
      note: { max: 4000 },
    })
    if (Object.keys(es).length) { setErrs({ ...(es.rec ? { recommendation: es.rec } : {}), ...(es.overall ? { overall: es.overall } : {}), ...(es.note ? { note: es.note } : {}) }); focusFirstError(); return }
    save.mutate(submit)
  }
  const save = useMutation({
    mutationFn: (submit) => api.put(`/api/recruit/interviews/${iv.id}/scorecard`, {
      ratings: rows.map((r) => ({ criterion: r.criterion, score: r.score, note: r.note.trim() || null })),
      overall, recommendation: rec || null, note: note.trim() || null, submit,
    }).then((r) => r.data),
    onSuccess: (_, submit) => { qc.invalidateQueries({ queryKey: ['hiring'] }); setErrs({}); toast.success(submit ? 'Scorecard submitted' : 'Saved') },
    onError: (e) => { const x = splitErrors(e, (k) => k === 'overall' || k === 'recommendation' || k === 'note' || k.startsWith('ratings'), 'Could not save the scorecard'); setErrs(x.fields); setErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const submitted = sc?.submitted_at
  return (
    <form className="card p-4 space-y-4" noValidate onSubmit={(e) => { e.preventDefault(); send(true) }} data-testid="scorecard-form">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-slate-900 me-auto">My Scorecard</h3>
        {readOnly && <Badge testid="scorecard-readonly"><Lock size={11} aria-hidden="true" /> Read-only</Badge>}
        {submitted && <Badge tone="green" testid="scorecard-submitted">Submitted {fmtWhen(submitted)}</Badge>}
      </div>
      {!submitted && notStarted(iv) && <p className="text-sm text-slate-600" role="status" data-testid="scorecard-not-started">The scorecard opens when the interview starts ({iv.label}).</p>}
      {rows.length === 0 ? <p className="text-sm text-slate-500">This round has no criteria: give the overall mark and your recommendation.</p> : (
        <ol className="space-y-3">
          {rows.map((r, i) => (
            <li key={r.criterion} className="grid gap-2 sm:grid-cols-[1fr_auto] items-start border-b border-slate-100 pb-3" data-testid={`scorecard-row-${i}`}>
              <div className="space-y-1.5">
                <p className="text-sm font-medium text-slate-800" id={`sc-c-${i}`}>{r.criterion}</p>
                <label className="sr-only" htmlFor={`sc-note-${i}`}>Note on {r.criterion}</label>
                <input id={`sc-note-${i}`} className="input text-sm" placeholder="Note (optional)" maxLength={500} value={r.note} onChange={(e) => upd(i, { note: e.target.value })} disabled={readOnly} {...invalidProps(`sc-note-${i}`, errs[`ratings.${i}.note`])} />
                {(errs[`ratings.${i}.score`] || errs[`ratings.${i}.criterion`] || errs[`ratings.${i}.note`]) && <p id={`sc-note-${i}-error`} className="field-error" role="alert">{errs[`ratings.${i}.score`] || errs[`ratings.${i}.criterion`] || errs[`ratings.${i}.note`]}</p>}
              </div>
              <ScoreRadios name={`sc-score-${i}`} legend={`${r.criterion} score`} value={r.score} onChange={(n) => upd(i, { score: n })} disabled={readOnly} testid={`scorecard-score-${i}`} />
            </li>
          ))}
        </ol>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <p className="label label-req" aria-hidden="true">Overall</p>
          <ScoreRadios name="sc-overall" legend="Overall" value={overall} onChange={(n) => { setOverall(n); setErrs((x) => ({ ...x, overall: '' })) }} disabled={readOnly} testid="scorecard-overall" error={errs.overall} />
          {errs.overall && <p id="sc-overall-error" className="field-error" role="alert">{errs.overall}</p>}
        </div>
        <fieldset disabled={readOnly}>
          <legend className="label label-req">Recommendation</legend>
          <div className="flex flex-wrap gap-1.5" data-testid="scorecard-recommendation" data-choices={allowed.join(' ')}>
            {Object.entries(RECS).filter(([k]) => allowed.includes(k)).map(([k, [l]]) => (
              <label key={k} className={`flex items-center gap-1.5 rounded-md border px-2.5 min-h-10 text-sm cursor-pointer ${rec === k ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                <input type="radio" name="sc-rec" value={k} checked={rec === k} onChange={() => { setRec(k); setErrs((x) => ({ ...x, recommendation: '' })) }} {...invalidProps('sc-rec', errs.recommendation)} /> {l}
              </label>
            ))}
          </div>
          {errs.recommendation && <p id="sc-rec-error" className="field-error" role="alert">{errs.recommendation}</p>}
        </fieldset>
      </div>
      <div>
        <label className="label" htmlFor="sc-note">Note</label>
        <textarea id="sc-note" className="input" rows={3} maxLength={4000} value={note} onChange={(e) => { setNote(e.target.value); setErrs((x) => ({ ...x, note: '' })) }} disabled={readOnly} data-testid="scorecard-note" {...invalidProps('sc-note', errs.note)} />
        {errs.note && <p id="sc-note-error" className="field-error" role="alert">{errs.note}</p>}
      </div>
      <FormError text={err} />
      {!readOnly && (
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={() => send(false)} disabled={save.isPending} data-testid="scorecard-save">
            {save.isPending && save.variables === false ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : <><Save size={15} /> {submitted ? 'Save Changes' : 'Save Draft'}</>}
          </button>
          {!submitted && (
            <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="scorecard-submit">
              {save.isPending && save.variables === true ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : <><Send size={15} /> Submit</>}
            </button>
          )}
        </div>
      )}
    </form>
  )
}

// my: opened from /my-interviews (any signed-in interviewer)
export default function Scorecard({ my = false }) {
  const { id } = useParams()
  const { user } = useAuth()
  const q = useQuery({ queryKey: ['hiring', 'scorecard', Number(id)], queryFn: () => api.get(`/api/recruit/interviews/${id}/scorecard`).then((r) => r.data), retry: false })
  // §70: the pack, the joint sheet's summary, reception and the panel's replies
  const full = useQuery({ queryKey: ['hiring', 'interview', Number(id)], queryFn: () => api.get(`/api/recruit/interviews/${id}`).then((r) => r.data), retry: false })
  if (q.isLoading || full.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="scorecard-error" />
  const d = q.data
  const iv = full.data
  const joint = !!iv?.sheet
  const others = (d.scorecards || []).filter((c) => c.id !== d.scorecard?.id)
  const onPanel = !!iv && (iv.interviewer_ids || []).map(Number).includes(user?.id)
  const canReply = onPanel && iv.status === 'scheduled' && new Date(iv.starts_at) > new Date()
  return (
    <div className="space-y-4" data-testid="scorecard-page">
      <Header iv={d.interview} back={my ? '/my-interviews' : '/hiring/interviews'} full={iv} />
      {canReply && <PanelReply iv={iv} me={user.id} />}
      <div className={`grid gap-4 items-start ${iv?.pack ? 'lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]' : ''}`}>
        <div className="space-y-4 min-w-0 lg:order-2">
          {iv?.pack && <Pack iv={iv} />}
          {full.isError && full.error?.response?.status !== 403 && <LoadError error={full.error} onRetry={full.refetch} retrying={full.isFetching} compact fallback="Could not load the candidate pack" />}
        </div>
        <div className="space-y-4 min-w-0 lg:order-1">
          {joint ? <SheetCard iv={iv} my={my} /> : d.read_only ? (
            <p className="card p-4 text-sm text-slate-600 flex items-center gap-2" role="status" data-testid="scorecard-readonly-note"><Lock size={15} aria-hidden="true" /> Read-only: only the interviewers on this interview (or HR) fill its scorecard.</p>
          ) : <Form key={d.scorecard?.id ?? 'new'} data={d} readOnly={d.interview.status === 'cancelled' || !!d.scorecard?.submitted_at || notStarted(d.interview)} />}
          {!joint && <Others cards={others} />}
          {!joint && d.read_only && !others.length && <div className="card"><EmptyState icon={ClipboardCheck} testid="scorecard-none" title="No Scorecards Yet" text="No scorecard is submitted yet. They show here once the interviewers send them." /></div>}
        </div>
      </div>
    </div>
  )
}
