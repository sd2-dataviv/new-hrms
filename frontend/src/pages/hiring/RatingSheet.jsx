/* §70 (REC-08): the panel's one joint rating sheet for a round: every trait 1-5, a total and its band, comments and a
 * recommendation; final when every panel member has signed the same content.
 *   GET/PUT /api/recruit/interviews/{id}/sheet {ratings, comments, recommendation, version}   POST .../sheet/sign {version} */
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowLeft, BadgeCheck, Check, Clock, Loader2, Lock, Plus, Save, Signature } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorCode, errorText } from '../../services/errors'
import { focusFirstError, invalidProps } from '../../services/validate'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { fmtWhen } from '../../components/journeyCommon'
import { Badge } from '../../components/hiringCommon'
import { RECS, ScoreRadios } from './interviewCommon'

const SHEET_RECS = Object.fromEntries(Object.entries(RECS).map(([k, [l, t]]) => [k, [l.replace(/\b\w/g, (c) => c.toUpperCase()), t]]))
const CHANGED = 'Someone saved this sheet just now: check it and save again.'
const bandOf = (bands, total) => (bands || []).find((b) => b.min <= total && total <= b.max)?.label || null

function Row({ t, i, row, onChange, disabled, error }) {
  const [noting, setNoting] = useState(!!row.note)
  const name = `sheet-${t.key}`
  return (
    <li className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto] items-start border-b border-slate-100 pb-3" data-testid={`sheet-row-${i}`}>
      <div className="space-y-1.5 min-w-0">
        <p className="text-sm font-medium text-slate-800 [overflow-wrap:anywhere]" id={`${name}-label`}>{i + 1}. {t.label}</p>
        {noting ? (
          <>
            <label className="sr-only" htmlFor={`${name}-note`}>Note on {t.label}</label>
            <input id={`${name}-note`} className="input text-sm" placeholder="Note (optional)" maxLength={500} value={row.note} disabled={disabled}
              onChange={(e) => onChange({ note: e.target.value })} {...invalidProps(name, error)} />
          </>
        ) : !disabled && (
          <button type="button" className="text-xs text-brand-700 hover:underline inline-flex items-center gap-1 min-h-11 sm:min-h-0" onClick={() => setNoting(true)} aria-label={`Add a note on ${t.label}`}>
            <Plus size={12} aria-hidden="true" /> Add a Note
          </button>
        )}
        {error && <p id={`${name}-error`} className="field-error" role="alert">{error}</p>}
      </div>
      <ScoreRadios name={name} legend={`${t.label} score`} value={row.score} onChange={(n) => onChange({ score: n })} disabled={disabled} testid={`sheet-score-${i}`} error={error} />
    </li>
  )
}

function SheetForm({ data, onSaved, onChanged }) {
  const qc = useQueryClient()
  const id = data.interview_id
  const start = () => Object.fromEntries(data.traits.map((t) => {
    const r = (data.ratings || []).find((x) => x.trait === t.key)
    return [t.key, { score: r?.score ?? null, note: r?.note || '' }]
  }))
  const [rows, setRows] = useState(start)
  const [comments, setComments] = useState(data.comments || '')
  const allowed = data.recommendations || Object.keys(SHEET_RECS)        // §80 D3: yes / no, or the four levels
  const [rec, setRec] = useState(allowed.includes(data.recommendation) ? data.recommendation : '')
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const readOnly = !data.can_edit
  const first = start()
  const dirty = comments !== (data.comments || '') || rec !== (data.recommendation || '')
    || data.traits.some((t) => rows[t.key].score !== first[t.key].score || rows[t.key].note.trim() !== first[t.key].note.trim())
  const scores = data.traits.map((t) => rows[t.key].score).filter(Boolean)
  const total = scores.reduce((a, b) => a + b, 0)
  const max = data.max_total || data.traits.length * 5
  const all = scores.length === data.traits.length
  const band = all ? bandOf(data.bands, total) : null
  const failed = (e, fallback) => {
    if (errorCode(e) === 'sheet_changed') { onChanged(); toast.error(CHANGED); return }
    const x = splitErrors(e, (k) => k === 'comments' || k === 'recommendation' || k.startsWith('ratings'), fallback)
    setErrs(x.fields); setErr(x.text); toast.error(x.toast); focusFirstError()
  }
  const save = useMutation({
    mutationFn: () => api.put(`/api/recruit/interviews/${id}/sheet`, {
      ratings: data.traits.map((t) => ({ trait: t.key, score: rows[t.key].score ?? null, note: rows[t.key].note.trim() || null })),
      comments: comments.trim() || null, recommendation: rec || null, version: data.version,
    }).then((r) => r.data),
    onSuccess: (x) => { qc.setQueryData(['hiring', 'sheet', id], x); qc.invalidateQueries({ queryKey: ['hiring'] }); onSaved(); toast.success(x.signatures?.length ? 'Sheet saved' : data.signatures?.length ? 'Sheet saved: the signatures were cleared, everyone signs again' : 'Sheet saved') },
    onError: (e) => failed(e, 'Could not save the sheet'),
  })
  const sign = useMutation({
    mutationFn: () => api.post(`/api/recruit/interviews/${id}/sheet/sign`, { version: data.version }).then((r) => r.data),
    onSuccess: (x) => { qc.setQueryData(['hiring', 'sheet', id], x); qc.invalidateQueries({ queryKey: ['hiring'] }); onSaved(); toast.success(x.status === 'final' ? 'Signed: the sheet is final' : 'Signed') },
    onError: (e) => failed(e, 'Could not sign the sheet'),
  })
  const busy = save.isPending || sign.isPending
  const set = (key) => (patch) => { setRows((r) => ({ ...r, [key]: { ...r[key], ...patch } })); setErr('') }
  const signed = data.panel.filter((p) => p.signed).length
  return (
    <form className="space-y-4" noValidate onSubmit={(e) => { e.preventDefault(); if (!readOnly && dirty) save.mutate() }} data-testid="sheet-form">
      <section className="card p-4 space-y-3" aria-labelledby="sheet-traits-h">
        <div className="flex flex-wrap items-center gap-2">
          <h3 id="sheet-traits-h" className="text-sm font-semibold text-slate-900 me-auto">Traits <span className="font-normal text-slate-500">(1 Poor to 5 Excellent)</span></h3>
          {readOnly && <Badge testid="sheet-readonly"><Lock size={11} aria-hidden="true" /> Read-only</Badge>}
        </div>
        <ol className="space-y-3">
          {data.traits.map((t, i) => (
            <Row key={t.key} t={t} i={i} row={rows[t.key]} onChange={set(t.key)} disabled={readOnly || busy}
              error={errs[`ratings.${i}.score`] || errs[`ratings.${i}.note`] || errs[`ratings.${i}.trait`]} />
          ))}
        </ol>
      </section>
      <section className="card p-4 space-y-4" aria-label="Comments and recommendation">
        <fieldset disabled={readOnly || busy}>
          <legend className="label label-req">Recommendation</legend>
          <div className="flex flex-wrap gap-1.5" data-testid="sheet-recommendation" data-choices={allowed.join(' ')}>
            {Object.entries(SHEET_RECS).filter(([k]) => allowed.includes(k)).map(([k, [l]]) => (
              <label key={k} className={`flex items-center gap-1.5 rounded-md border px-3 min-h-11 sm:min-h-10 text-sm cursor-pointer has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand-500/40 ${rec === k ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                <input type="radio" name="sheet-rec" value={k} checked={rec === k} onChange={() => { setRec(k); setErrs((x) => ({ ...x, recommendation: '' })) }} {...invalidProps('sheet-rec', errs.recommendation)} /> {l}
              </label>
            ))}
          </div>
          {errs.recommendation && <p id="sheet-rec-error" className="field-error" role="alert">{errs.recommendation}</p>}
        </fieldset>
        <div>
          <label className="label" htmlFor="sheet-comments">Comments</label>
          <textarea id="sheet-comments" className="input" rows={4} maxLength={4000} value={comments} disabled={readOnly || busy}
            onChange={(e) => { setComments(e.target.value); setErrs((x) => ({ ...x, comments: '' })) }} data-testid="sheet-comments" {...invalidProps('sheet-comments', errs.comments)} />
          {errs.comments && <p id="sheet-comments-error" className="field-error" role="alert">{errs.comments}</p>}
        </div>
      </section>
      <div className="sticky bottom-14 lg:bottom-0 z-10 -mx-1 px-1 py-3 bg-slate-50/95 backdrop-blur border-t border-slate-200 space-y-2" data-testid="sheet-bar">
        <p className="text-sm text-slate-800 flex flex-wrap items-center gap-x-3 gap-y-1" aria-live="polite" data-testid="sheet-total">
          <span>Total <b className="tabular-nums text-base">{total} of {max}</b></span>
          <span>{band ? <Badge tone="brand" testid="sheet-band">{band}</Badge> : all ? 'No band for this total' : `${scores.length} of ${data.traits.length} rated: rate every trait to see the band`}</span>
          <span className="text-slate-600">Signed by {signed} of {data.panel.length}</span>
        </p>
        <FormError text={err} testid="sheet-error" />
        {!readOnly || data.can_sign ? (
          <div className="flex flex-wrap items-center justify-end gap-2">
            {data.can_sign && dirty && <span className="text-xs text-slate-600 me-auto">Save your changes, then sign.</span>}
            {!readOnly && (
              <button type="submit" className="btn-secondary" disabled={busy || !dirty} data-testid="sheet-save">
                {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save'}
              </button>
            )}
            {data.can_sign && (
              <button type="button" className="btn-primary" disabled={busy || dirty} onClick={() => sign.mutate()} data-testid="sheet-sign">
                {sign.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Signature size={15} aria-hidden="true" />} {sign.isPending ? 'Signing…' : 'Sign'}
              </button>
            )}
          </div>
        ) : null}
      </div>
    </form>
  )
}

// my: /my-interviews/:id/sheet (any panel member); else /hiring/interviews/:id/sheet
export default function RatingSheet({ my = false }) {
  const { id } = useParams()
  const [changed, setChanged] = useState(false)
  const q = useQuery({ queryKey: ['hiring', 'sheet', Number(id)], queryFn: () => api.get(`/api/recruit/interviews/${id}/sheet`).then((r) => r.data), retry: false })
  const back = `${my ? '/my-interviews' : '/hiring/interviews'}/${id}`
  const backLink = (
    <Link to={back} className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center shrink-0" aria-label="Back to the interview">
      <ArrowLeft size={18} className="rtl:rotate-180" />
    </Link>
  )
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) {
    if (q.error?.response?.status === 409) {
      return (
        <div className="space-y-4" data-testid="sheet-page">
          <div className="card"><EmptyState icon={Signature} testid="sheet-individual" title="No Joint Sheet for This Round" text={`${errorText(q.error, 'This round uses individual scorecards')}.`}
            action={<Link to={back} className="btn-primary">Open the Interview</Link>} /></div>
        </div>
      )
    }
    return <div className="space-y-4">{backLink}<LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} testId="sheet-error-load" /></div>
  }
  const d = q.data
  const final = d.status === 'final'
  const signedAt = Object.fromEntries((d.signatures || []).map((s) => [s.id, s.at]))
  return (
    <div className="space-y-4" data-testid="sheet-page">
      <div className="card p-4 flex flex-wrap items-start gap-3">
        {backLink}
        <div className="flex-1 min-w-0 space-y-0.5">
          <h2 className="text-lg font-semibold text-slate-900 [overflow-wrap:anywhere]">Rating Sheet: {d.applicant} <span className="font-normal text-slate-500">· {d.round_name}</span></h2>
          <p className="text-sm text-slate-600">{d.vacancy?.title} <span className="font-mono text-xs" dir="ltr">{d.vacancy?.code}</span></p>
          <p className="text-xs text-slate-500">Every panel member signs. A change after a signature clears the signatures.</p>
        </div>
        <Badge tone={final ? 'green' : 'amber'} testid="sheet-status">{final ? 'Final' : 'Draft'}</Badge>
      </div>
      {changed && (
        <p className="card p-3 flex items-start gap-2 border-amber-200 bg-amber-50 text-sm text-amber-900" role="alert" data-testid="sheet-changed">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> {CHANGED}
        </p>
      )}
      {final && (
        <p className="card p-3 flex items-start gap-2 border-emerald-200 bg-emerald-50 text-sm text-emerald-900" role="status" data-testid="sheet-final">
          <BadgeCheck size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> Final: every panel member signed. {d.total} of {d.max_total}{d.band ? ` · ${d.band}` : ''}.
        </p>
      )}
      {!final && !d.started && <p className="card p-3 text-sm text-slate-700 flex items-center gap-2" role="status" data-testid="sheet-not-started"><Clock size={15} aria-hidden="true" /> The rating sheet opens when the interview starts.</p>}
      {!final && d.started && !d.panel.length && <p className="card p-3 text-sm text-amber-900 bg-amber-50 border-amber-200" role="status" data-testid="sheet-no-panel">Add the panel first: HR sets the interviewers on the interview.</p>}
      <section className="card p-4 space-y-2" aria-labelledby="sheet-panel-h" data-testid="sheet-panel">
        <h3 id="sheet-panel-h" className="text-sm font-semibold text-slate-900">Panel</h3>
        {d.panel.length === 0 ? <p className="text-sm text-slate-500">No panel members yet.</p> : (
          <ul className="flex flex-wrap gap-1.5">
            {d.panel.map((p) => (
              <li key={p.id}>
                {p.signed
                  ? <Badge tone="green" testid="sheet-signed" title={signedAt[p.id] ? `Signed ${fmtWhen(signedAt[p.id])}` : undefined}><Check size={11} aria-hidden="true" /> {p.name || `#${p.id}`}: Signed{signedAt[p.id] ? ` ${fmtWhen(signedAt[p.id])}` : ''}</Badge>
                  : <Badge testid="sheet-unsigned"><Clock size={11} aria-hidden="true" /> {p.name || `#${p.id}`}: Not signed</Badge>}
              </li>
            ))}
          </ul>
        )}
      </section>
      <SheetForm key={d.version} data={d} onSaved={() => setChanged(false)} onChanged={() => { setChanged(true); q.refetch() }} />
    </div>
  )
}
