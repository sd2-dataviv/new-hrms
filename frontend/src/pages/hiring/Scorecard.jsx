import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ClipboardCheck, Loader2, Lock, Save, Send } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { checkForm, focusFirstError, invalidProps } from '../../services/validate'
import { fmtWhen } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Badge } from '../../components/hiringCommon'
import { IvStatusBadge, ModeText, RECS, RecBadge, nameList } from './interviewCommon'

const SCORE_TEXT = { 1: 'Poor', 2: 'Below the bar', 3: 'Meets the bar', 4: 'Good', 5: 'Excellent' }

function ScoreRadios({ name, legend, value, onChange, disabled, testid, error }) {
  return (
    <fieldset disabled={disabled} data-testid={testid}>
      <legend className="sr-only">{legend}</legend>
      <div className="flex gap-1">
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n} title={SCORE_TEXT[n]} className={`relative inline-flex items-center justify-center min-h-10 min-w-10 rounded-md border text-sm font-medium cursor-pointer
            has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand-500 has-[:disabled]:cursor-default
            ${value === n ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}>
            <input type="radio" className="sr-only" name={name} value={n} checked={value === n} onChange={() => onChange(n)} aria-label={`${n}: ${SCORE_TEXT[n]}`} {...invalidProps(name, error)} />
            {n}
          </label>
        ))}
        {value && !disabled && <button type="button" className="text-xs text-slate-500 hover:text-slate-800 px-2" onClick={() => onChange(null)} aria-label={`Clear ${legend}`}>Clear</button>}
      </div>
    </fieldset>
  )
}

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

function Header({ iv, back }) {
  return (
    <div className="card p-4 flex flex-wrap items-start gap-3" data-testid="scorecard-header">
      <Link to={back} className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10 inline-flex items-center justify-center" aria-label="Back to interviews"><ArrowLeft size={18} /></Link>
      <div className="flex-1 min-w-0 space-y-0.5">
        <h2 className="text-lg font-semibold text-slate-900 [overflow-wrap:anywhere]">{iv.applicant.name} <span className="font-normal text-slate-500">· {iv.round_no}. {iv.round_name}</span></h2>
        <p className="text-sm text-slate-600">{iv.vacancy.title} <span className="font-mono text-xs" dir="ltr">{iv.vacancy.code}</span> · {iv.label} <span className="text-slate-400">({iv.timezone})</span> · {iv.minutes} min</p>
        <p className="text-sm flex flex-wrap gap-x-3"><ModeText mode={iv.mode} place={iv.place} /><span className="text-slate-600">{nameList(iv.interviewers) || 'No interviewer set'}</span></p>
      </div>
      <IvStatusBadge status={iv.status} result={iv.result} testid="scorecard-status" />
    </div>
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
  const [rec, setRec] = useState(sc?.recommendation || '')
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
          <div className="flex flex-wrap gap-1.5" data-testid="scorecard-recommendation">
            {Object.entries(RECS).map(([k, [l]]) => (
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
  const q = useQuery({ queryKey: ['hiring', 'scorecard', Number(id)], queryFn: () => api.get(`/api/recruit/interviews/${id}/scorecard`).then((r) => r.data), retry: false })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="scorecard-error" />
  const d = q.data
  const others = (d.scorecards || []).filter((c) => c.id !== d.scorecard?.id)
  return (
    <div className="space-y-4" data-testid="scorecard-page">
      <Header iv={d.interview} back={my ? '/my-interviews' : '/hiring/interviews'} />
      {d.read_only ? (
        <p className="card p-4 text-sm text-slate-600 flex items-center gap-2" role="status" data-testid="scorecard-readonly-note"><Lock size={15} aria-hidden="true" /> Read-only: only the interviewers on this interview (or HR) fill its scorecard.</p>
      ) : <Form key={d.scorecard?.id ?? 'new'} data={d} readOnly={d.interview.status === 'cancelled' || !!d.scorecard?.submitted_at || notStarted(d.interview)} />}
      <Others cards={others} />
      {d.read_only && !others.length && <div className="card"><EmptyState icon={ClipboardCheck} testid="scorecard-none" title="No Scorecards Yet" text="No scorecard is submitted yet. They show here once the interviewers send them." /></div>}
    </div>
  )
}
