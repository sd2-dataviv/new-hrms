import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Loader2, Save, Send, Sparkles, UserPlus, Search, X, Check, EyeOff, MessageSquare, ThumbsUp, ThumbsDown, LifeBuoy,
  ClipboardList, Target, ShieldAlert, Grid3x3, CheckCircle2, Hourglass, Info, History, Stamp, Undo2, Circle,
  GitCompareArrows,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay, fmtWhen, dueText } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { confirmDiscard } from '../services/validate'
import {
  BackLink, FormStatus, RatingBadge, RatingPicker, ChoicePicker, DataPanel, POTENTIAL_LABEL, labelOf, scoreOf, firstName,
  usePerfRefresh, focusFirst,
} from '../components/performanceCommon'
import { Modal } from '../components/salaryCommon'

/* Phase 15 B: one review form. The server says who is looking (role) and what they may do (can):
 *   self     the self review (phone first: big rating buttons), the facts of the period, choosing peers; after the
 *            release: the final rating, the manager's comments, acknowledge (or "I disagree": a ticket to HR)
 *   peer     only their own answer about a colleague (anonymous to the person)
 *   manager  the self review, the peer answers (with names), the facts; ratings, comments (an AI first draft),
 *            a proposed rating and the potential; an improvement plan for a low rating
 *   hr / skip / head / approver   the same, read only unless they may write it
 * §78: the template's approval stages (approve or send back; HR may step in) and the saved versions (compare two). */

const errKey = (k) => `ratings.${k}`

/* ─────────────────────────────────────────────────────────────── a peer's answer */

function PeerForm({ d }) {
  const refresh = usePerfRefresh()
  const navigate = useNavigate()
  const t = d.template
  const mine = d.my_peer_request
  const [ratings, setRatings] = useState(mine?.ratings || {})
  const [comment, setComment] = useState(mine?.comment || '')
  const [errors, setErrors] = useState({})
  const send = useMutation({
    mutationFn: () => api.put(`/api/performance/peers/${mine.id}`, { ratings, comment: comment.trim() || null }).then((r) => r.data),
    onSuccess: () => { toast.success(`Thank you. ${firstName(d.employee.name)} won't see your name.`); refresh(); navigate('/performance') },
    onError: (e) => {
      const r = splitErrors(e, (k) => k.startsWith('ratings.'), 'Could not send it')
      setErrors({ ...r.fields, _: r.text })
      toast.error(r.toast)
      focusFirst(t.competencies.filter((c) => r.fields[errKey(c.key)]).map((c) => `peer-r-${c.key}-1`))
    },
  })
  const decline = useMutation({
    mutationFn: () => api.post(`/api/performance/peers/${mine.id}/decline`).then((r) => r.data),
    onSuccess: () => { toast.success('Declined'); refresh(); navigate('/performance') },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not decline').toast),
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    for (const c of t.competencies) if (ratings[c.key] == null) errs[errKey(c.key)] = `Rate ${c.name.toLowerCase()}`
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirst(t.competencies.filter((c) => errs[errKey(c.key)]).map((c) => `peer-r-${c.key}-1`)); return }
    send.mutate()
  }
  if (!mine) return null
  if (!mine.can_answer) {
    return (
      <div className="card p-5 text-center" data-testid="peer-done">
        <CheckCircle2 size={26} className="mx-auto text-emerald-500" aria-hidden="true" />
        <p className="mt-2 font-medium">{mine.status === 'answered' ? 'You sent your feedback. Thank you.' : `This request is ${mine.status}.`}</p>
      </div>
    )
  }
  return (
    <form className="space-y-3" onSubmit={submit} noValidate data-testid="peer-form">
      <p className="card p-3 text-sm text-slate-700 flex items-start gap-2"><EyeOff size={15} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
        {firstName(d.employee.name)} sees the answers only after the review is released, grouped and without names, if 3 or more colleagues answered; not who answered. Their manager sees who said what.</p>
      {t.competencies.map((c) => (
        <div key={c.key} className="card p-3 space-y-2">
          <div><p className="font-medium text-slate-900">{c.name}</p>{c.description && <p className="text-xs text-slate-500">{c.description}</p>}</div>
          <RatingPicker id={`peer-r-${c.key}`} name={c.name} scale={t.scale} value={ratings[c.key]} disabled={send.isPending}
            onChange={(v) => { setRatings((o) => ({ ...o, [c.key]: v })); setErrors((x) => ({ ...x, [errKey(c.key)]: undefined })) }} error={errors[errKey(c.key)]} />
          <FieldError id={`peer-r-${c.key}-error`} text={errors[errKey(c.key)]} />
        </div>
      ))}
      <div className="card p-3">
        <label htmlFor="peer-comment" className="label">Anything to add? (optional)</label>
        <textarea id="peer-comment" rows={3} className="input" maxLength={2000} value={comment} onChange={(e) => setComment(e.target.value)} disabled={send.isPending} />
      </div>
      <FormError text={errors._} testid="peer-error" />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => decline.mutate()} disabled={send.isPending || decline.isPending} data-testid="peer-decline">
          <X size={15} aria-hidden="true" /> I Can't Say
        </button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={send.isPending} data-testid="peer-send">
          {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? 'Sending…' : 'Send'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── the self review */

function SelfForm({ d }) {
  const refresh = usePerfRefresh()
  const t = d.template
  const goals = d.data?.goals || []
  const [ratings, setRatings] = useState(d.self?.ratings || {})
  const [goalRatings, setGoalRatings] = useState(d.self?.goal_ratings || {})
  const [answers, setAnswers] = useState(d.self?.answers || {})
  const [errors, setErrors] = useState({})
  const save = useMutation({
    mutationFn: (submit) => api.put(`/api/performance/forms/${d.id}/self`, { ratings, goal_ratings: goalRatings, answers, submit }).then((r) => r.data),
    onSuccess: (_, submit) => { toast.success(submit ? 'Sent to your manager' : 'Saved. Send it when you are ready.'); refresh() },
    onError: (e) => {
      const r = splitErrors(e, (k) => k.startsWith('ratings.'), 'Could not save your review')
      setErrors({ ...r.fields, _: r.text })
      toast.error(r.toast)
      focusFirst(t.competencies.filter((c) => r.fields[errKey(c.key)]).map((c) => `self-r-${c.key}-1`))
    },
  })
  const send = (e) => {
    e.preventDefault()
    const errs = {}
    for (const c of t.competencies) if (ratings[c.key] == null) errs[errKey(c.key)] = `Rate ${c.name.toLowerCase()}`
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirst(t.competencies.filter((c) => errs[errKey(c.key)]).map((c) => `self-r-${c.key}-1`)); return }
    save.mutate(true)
  }
  const busy = save.isPending
  return (
    <form className="space-y-3" onSubmit={send} noValidate data-testid="self-form" aria-labelledby="self-title">
      <div>
        <h2 id="self-title" className="section-title mb-0 flex items-center gap-1.5"><ClipboardList size={15} className="text-brand-600" aria-hidden="true" /> Your Self Review</h2>
        <p className="text-xs text-slate-500">Rate yourself honestly. Your manager reads this before writing theirs. {d.cycle.self_due ? `Due ${fmtDay(d.cycle.self_due)} (${dueText(d.cycle.self_due)}).` : ''}</p>
      </div>
      {t.competencies.map((c) => (
        <div key={c.key} className="card p-3 space-y-2" data-testid={`self-comp-${c.key}`}>
          <div><p className="font-medium text-slate-900">{c.name}</p>{c.description && <p className="text-xs text-slate-500">{c.description}</p>}</div>
          <RatingPicker id={`self-r-${c.key}`} name={c.name} scale={t.scale} value={ratings[c.key]} disabled={busy}
            onChange={(v) => { setRatings((o) => ({ ...o, [c.key]: v })); setErrors((x) => ({ ...x, [errKey(c.key)]: undefined })) }} error={errors[errKey(c.key)]} />
          <FieldError id={`self-r-${c.key}-error`} text={errors[errKey(c.key)]} />
        </div>
      ))}
      {!d.worker && goals.length > 0 && (
        <div className="card p-3 space-y-3">
          <p className="font-medium text-slate-900 flex items-center gap-1.5"><Target size={15} className="text-brand-600" aria-hidden="true" /> Your Goals (optional)</p>
          {goals.map((g) => (
            <div key={g.id} className="space-y-1.5">
              <p className="text-sm text-slate-800" dir="auto">{g.title} <span className="text-xs text-slate-500">· {g.progress}% done</span></p>
              <RatingPicker id={`self-g-${g.id}`} name={g.title} scale={t.scale} value={goalRatings[String(g.id)]} disabled={busy}
                onChange={(v) => setGoalRatings((o) => ({ ...o, [String(g.id)]: v }))} />
            </div>
          ))}
        </div>
      )}
      {t.questions.map((q) => (
        <div key={q.key} className="card p-3">
          <label htmlFor={`self-q-${q.key}`} className="label text-sm text-slate-800">{q.text}</label>
          <textarea id={`self-q-${q.key}`} rows={3} className="input" maxLength={3000} value={answers[q.key] || ''} disabled={busy}
            onChange={(e) => setAnswers((o) => ({ ...o, [q.key]: e.target.value }))} data-testid={`self-q-${q.key}`} />
        </div>
      ))}
      <FormError text={errors._} testid="self-error" />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => save.mutate(false)} disabled={busy} data-testid="self-save">
          <Save size={15} aria-hidden="true" /> {busy && save.variables === false ? 'Saving…' : 'Save Draft'}
        </button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="self-send">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {busy && save.variables ? 'Sending…' : 'Send to Manager'}
        </button>
      </div>
    </form>
  )
}

function Answers({ title, testid, template, part, goals }) {
  if (!part) return null
  const ratings = part.ratings || {}
  return (
    <section className="card p-4 space-y-2" data-testid={testid} aria-label={title}>
      <h2 className="section-title mb-0">{title}{part.submitted_at && <span className="ms-2 text-xs font-normal text-slate-500">sent {fmtWhen(part.submitted_at)}</span>}</h2>
      {Object.keys(ratings).length > 0 && (
        <ul className="divide-y divide-slate-100">
          {template.competencies.map((c) => (
            <li key={c.key} className="py-1.5 flex flex-wrap items-center gap-2 text-sm">
              <span className="me-auto text-slate-700">{c.name}</span><RatingBadge value={ratings[c.key]} scale={template.scale} />
            </li>
          ))}
        </ul>
      )}
      {goals && Object.keys(part.goal_ratings || {}).length > 0 && (
        <ul className="text-sm space-y-1">
          {goals.filter((g) => part.goal_ratings[String(g.id)]).map((g) => (
            <li key={g.id} className="flex flex-wrap gap-2"><span className="me-auto min-w-0 [overflow-wrap:anywhere]" dir="auto">{g.title}</span><RatingBadge value={part.goal_ratings[String(g.id)]} scale={template.scale} /></li>
          ))}
        </ul>
      )}
      {template.questions.filter((q) => part.answers?.[q.key]).map((q) => (
        <div key={q.key} className="text-sm"><p className="text-xs font-semibold text-slate-500">{q.text}</p><p className="whitespace-pre-wrap break-words" dir="auto">{part.answers[q.key]}</p></div>
      ))}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── peers */

function Nominate({ d }) {
  const refresh = usePerfRefresh()
  const [q, setQ] = useState('')
  const [chosen, setChosen] = useState([])
  const [err, setErr] = useState('')
  const taken = new Set((d.peers?.nominated || []).map((p) => p.peer?.id))
  const left = (d.peers?.max || 5) - (d.peers?.nominated || []).filter((p) => !['not approved', 'declined'].includes(p.status)).length
  const people = useQuery({
    queryKey: ['perf-people', q], enabled: q.trim().length >= 2,
    queryFn: () => api.get('/api/performance/people', { params: { q: q.trim() } }).then((r) => r.data),
  })
  const send = useMutation({
    mutationFn: () => api.post(`/api/performance/forms/${d.id}/peers`, { peer_ids: chosen.map((p) => p.id) }).then((r) => r.data),
    onSuccess: () => { toast.success('Sent to your manager to approve'); setChosen([]); setQ(''); refresh() },
    onError: (e) => { const r = splitErrors(e, ['peer_ids'], 'Could not add them'); setErr(r.fields.peer_ids || r.text); toast.error(r.toast); focusFirst(['nom-q']) },
  })
  if (left <= 0) return <p className="text-xs text-slate-500">You chose the most peers you can ({d.peers?.max}).</p>
  return (
    <div className="space-y-2" data-testid="nominate">
      <label htmlFor="nom-q" className="label">Ask colleagues for feedback (up to {left} more; your manager approves them)</label>
      <div className="relative">
        <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none" aria-hidden="true" />
        <input id="nom-q" className="input ps-9 min-h-11 sm:min-h-0" value={q} onChange={(e) => { setQ(e.target.value); setErr('') }} placeholder="Type a name"
          autoComplete="off" {...errProps('nom-q', err)} />
      </div>
      <FieldError id="nom-q-error" text={err} />
      {q.trim().length >= 2 && (
        <ul className="relative rounded-lg border border-slate-200 divide-y divide-slate-100 max-h-48 overflow-y-auto scroll-thin" data-testid="nom-results">
          {(people.data || []).filter((p) => !taken.has(p.id) && !chosen.some((c) => c.id === p.id)).map((p) => (
            <li key={p.id}>
              <button type="button" className="w-full text-start px-3 min-h-11 text-sm hover:bg-slate-50 flex items-center gap-2"
                onClick={() => chosen.length < left && setChosen((o) => [...o, p])} disabled={chosen.length >= left} data-testid={`nom-add-${p.id}`}>
                <UserPlus size={14} className="text-brand-600 shrink-0" aria-hidden="true" />
                <span className="truncate" title={p.name}>{p.name}</span><span className="text-xs text-slate-500 truncate">{p.designation || p.department || ''}</span>
              </button>
            </li>
          ))}
          {people.isFetching && <li className="px-3 py-2 text-xs text-slate-500">Looking…</li>}
        </ul>
      )}
      {chosen.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {chosen.map((p) => (
            <span key={p.id} className="inline-flex items-center gap-1 rounded-full bg-brand-50 text-brand-800 ps-3 text-sm min-w-0 [overflow-wrap:anywhere]">
              {p.name}
              <button type="button" className="min-h-9 min-w-9 inline-flex items-center justify-center" aria-label={`Remove ${p.name}`}
                onClick={() => setChosen((o) => o.filter((x) => x.id !== p.id))}><X size={13} aria-hidden="true" /></button>
            </span>
          ))}
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 ms-auto" onClick={() => send.mutate()} disabled={send.isPending} data-testid="nom-send">
            {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Ask {chosen.length}
          </button>
        </div>
      )}
    </div>
  )
}

function PeerDecide({ p }) {
  const refresh = usePerfRefresh()
  const act = useMutation({
    mutationFn: (yes) => api.post(`/api/performance/peers/${p.id}/${yes ? 'approve' : 'reject'}`, {}).then((r) => r.data),
    onSuccess: (_, yes) => { toast.success(yes ? `${p.peer?.name} is asked for feedback` : 'Not asked'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not decide').toast),
  })
  return (
    <span className="inline-flex gap-1.5 ms-auto">
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-3 text-sm" onClick={() => act.mutate(false)} disabled={act.isPending}
        aria-label={`Don't ask ${p.peer?.name}`} data-testid={`peer-reject-${p.id}`}><X size={14} aria-hidden="true" /> No</button>
      <button type="button" className="btn-primary min-h-11 sm:min-h-0 px-3 text-sm" onClick={() => act.mutate(true)} disabled={act.isPending}
        aria-label={`Ask ${p.peer?.name}`} data-testid={`peer-approve-${p.id}`}><Check size={14} aria-hidden="true" /> Approve</button>
    </span>
  )
}

function Peers({ d }) {
  const p = d.peers
  if (!p) return null
  const s = p.summary || {}
  const self = d.role === 'self'
  const comps = d.template.competencies
  return (
    <section className="card p-4 space-y-3" aria-labelledby="peers-title" data-testid="peers">
      <h2 id="peers-title" className="section-title mb-0 flex items-center gap-1.5"><MessageSquare size={15} className="text-brand-600" aria-hidden="true" /> Peer Feedback</h2>
      {(p.nominated || []).length > 0 && (
        <ul className="space-y-1.5 text-sm">
          {p.nominated.map((n) => (
            <li key={n.id} className="flex flex-wrap items-center gap-2" data-testid={`peer-row-${n.id}`}>
              <span className="me-auto">{n.peer?.name}</span>
              {!self && n.status === 'nominated' && d.can.approve_peers ? <PeerDecide p={n} />
                : <span className="text-xs text-slate-600 inline-flex items-center gap-1">{n.status === 'answered' ? <CheckCircle2 size={12} className="text-emerald-600" aria-hidden="true" /> : <Hourglass size={12} aria-hidden="true" />}{n.status === 'nominated' ? 'waiting for the manager' : n.status}</span>}
            </li>
          ))}
        </ul>
      )}
      {self && d.can.nominate && <Nominate d={d} />}
      {self ? (s.shown ? (
        <div className="space-y-2" data-testid="peers-summary">
          <p className="text-xs text-slate-500 flex items-center gap-1"><EyeOff size={12} aria-hidden="true" /> {s.answered} colleagues answered. Shown together, without names.</p>
          <ul className="divide-y divide-slate-100">
            {comps.filter((c) => s.averages?.[c.key] != null).map((c) => (
              <li key={c.key} className="py-1 flex items-center gap-2 text-sm"><span className="me-auto">{c.name}</span><span className="tabular-nums font-semibold">{s.averages[c.key]}</span></li>
            ))}
          </ul>
          {(s.comments || []).map((cm, i) => <p key={i} className="text-sm rounded-lg bg-slate-50 p-2 break-words" dir="auto">“{cm}”</p>)}
        </div>
      ) : (
        <p className="text-xs text-slate-500 flex items-center gap-1" data-testid="peers-hidden"><EyeOff size={12} aria-hidden="true" />
          {s.released === false
            ? 'The answers are shown after your review is released, together and without names, if 3 or more colleagues answered.'
            : `Answers are shown once 3 or more colleagues answered (${s.answered || 0} answered), so nobody can tell who said what.`}</p>
      )) : (
        <ul className="space-y-2" data-testid="peers-named">
          {(s.items || []).filter((i) => i.status === 'answered').map((i) => (
            <li key={i.id} className="rounded-lg bg-slate-50 p-2.5 text-sm space-y-1">
              <p className="font-medium">{i.peer?.name}</p>
              <p className="text-xs text-slate-600">{comps.map((c) => `${c.name} ${i.ratings?.[c.key] ?? '—'}`).join(' · ')}</p>
              {i.comment && <p className="break-words" dir="auto">{i.comment}</p>}
            </li>
          ))}
          {!(s.items || []).some((i) => i.status === 'answered') && <li className="text-xs text-slate-500">No answers yet.</li>}
        </ul>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── the manager's review */

function ManagerForm({ d }) {
  const refresh = usePerfRefresh()
  const t = d.template
  const m = d.manager || {}
  const [ratings, setRatings] = useState(m.ratings || {})
  const [comment, setComment] = useState(m.comment || '')
  const [proposed, setProposed] = useState(m.proposed_rating ?? null)
  const [potential, setPotential] = useState(m.potential || null)
  const [errors, setErrors] = useState({})
  const live = scoreOf(t, ratings, d.data?.goals_pct)
  const fields = [...t.competencies.map((c) => [errKey(c.key), `mgr-r-${c.key}-1`]), ['comment', 'mgr-comment'], ['proposed_rating', 'mgr-proposed-1'], ['potential', 'mgr-potential-1']]
  const save = useMutation({
    mutationFn: (submit) => api.put(`/api/performance/forms/${d.id}/manager`, {
      ratings, comment: comment.trim() || null, proposed_rating: proposed, potential, submit,
    }).then((r) => r.data),
    onSuccess: (x, submit) => {
      toast.success(!submit ? 'Saved' : x?.status === 'approval' ? 'Review sent for approval' : 'Review sent: HR calibrates and releases it')
      refresh()
    },
    onError: (e) => {
      const r = splitErrors(e, (k) => k.startsWith('ratings.') || ['comment', 'proposed_rating', 'potential'].includes(k), 'Could not save the review')
      setErrors({ ...r.fields, _: r.text })
      toast.error(r.toast)
      focusFirst(fields.filter(([k]) => r.fields[k]).map(([, id]) => id))
    },
  })
  const ai = useMutation({
    mutationFn: () => api.post(`/api/performance/forms/${d.id}/ai-draft`).then((r) => r.data),
    onSuccess: (x) => { setComment(x.text); toast.success('A first draft: read it and change it before sending'); setTimeout(() => document.getElementById('mgr-comment')?.focus(), 0) },
    onError: (e) => toast.error(splitErrors(e, [], 'The AI could not write a draft just now').toast),
  })
  const send = (e) => {
    e.preventDefault()
    const errs = {}
    for (const c of t.competencies) if (ratings[c.key] == null) errs[errKey(c.key)] = `Rate ${c.name.toLowerCase()}`
    if (comment.trim().length < 10) errs.comment = 'A few sentences on how the period went: they read this'
    if (proposed == null) errs.proposed_rating = 'Propose a rating'
    if (!potential) errs.potential = 'Their potential: low, medium or high'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirst(fields.filter(([k]) => errs[k]).map(([, id]) => id)); return }
    save.mutate(true)
  }
  const busy = save.isPending
  const clear = (k) => setErrors((x) => ({ ...x, [k]: undefined }))
  return (
    <form className="space-y-3" onSubmit={send} noValidate data-testid="mgr-form" aria-labelledby="mgr-title">
      <h2 id="mgr-title" className="section-title mb-0">Your Review of {firstName(d.employee?.name)}</h2>
      <SentBack approval={d.approval} />
      {t.competencies.map((c) => (
        <div key={c.key} className="card p-3 space-y-2">
          <div className="flex flex-wrap items-baseline gap-2">
            <p className="font-medium text-slate-900 me-auto">{c.name}</p>
            {d.self?.ratings?.[c.key] != null && <span className="text-xs text-slate-500">they said {d.self.ratings[c.key]}</span>}
          </div>
          <RatingPicker id={`mgr-r-${c.key}`} name={c.name} scale={t.scale} value={ratings[c.key]} disabled={busy}
            onChange={(v) => { setRatings((o) => ({ ...o, [c.key]: v })); clear(errKey(c.key)) }} error={errors[errKey(c.key)]} />
          <FieldError id={`mgr-r-${c.key}-error`} text={errors[errKey(c.key)]} />
        </div>
      ))}
      <div className="card p-3 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="mgr-comment" className="label label-req mb-0 me-auto text-sm text-slate-800">Comments (they read these after the release)</label>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => ai.mutate()} disabled={ai.isPending || busy} data-testid="mgr-ai">
            {ai.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Sparkles size={14} aria-hidden="true" />} {ai.isPending ? 'Drafting…' : 'AI First Draft'}
          </button>
        </div>
        <textarea id="mgr-comment" rows={6} className="input" maxLength={5000} value={comment} disabled={busy}
          onChange={(e) => { setComment(e.target.value); clear('comment') }} {...errProps('mgr-comment', errors.comment)} data-testid="mgr-comment" />
        <FieldError id="mgr-comment-error" text={errors.comment} />
      </div>
      <div className="card p-3 space-y-3">
        <p className="text-sm text-slate-700" data-testid="mgr-score">
          Overall from the weights ({live.gw}% goals, {live.cw}% competencies): <strong className="tabular-nums">{live.overall ?? '—'}</strong>
          {live.suggested != null && <> · suggests <strong>{live.suggested}</strong> ({labelOf(t.scale, live.suggested)})
            {proposed !== live.suggested && <button type="button" className="ms-2 text-brand-700 underline min-h-11 sm:min-h-0" onClick={() => { setProposed(live.suggested); clear('proposed_rating') }} data-testid="mgr-use-suggested">use it</button>}</>}
        </p>
        <div>
          <p className="label label-req">The rating you propose</p>
          <RatingPicker id="mgr-proposed" name="Proposed rating" scale={t.scale} value={proposed} disabled={busy}
            onChange={(v) => { setProposed(v); clear('proposed_rating') }} error={errors.proposed_rating} />
          <FieldError id="mgr-proposed-error" text={errors.proposed_rating} />
        </div>
        <div>
          <p className="label label-req">Potential (for the 9-box: how far they could grow)</p>
          <ChoicePicker id="mgr-potential" name="Potential" value={potential} disabled={busy} error={errors.potential}
            options={Object.entries(POTENTIAL_LABEL)} onChange={(v) => { setPotential(v); clear('potential') }} />
          <FieldError id="mgr-potential-error" text={errors.potential} />
        </div>
      </div>
      <FormError text={errors._} testid="mgr-error" />
      {d.status === 'self' && <p className="text-xs text-amber-800 flex items-center gap-1"><Info size={13} aria-hidden="true" /> Their self review isn't in yet. You can send yours once it is due ({fmtDay(d.cycle.self_due)}).</p>}
      {(t.stages || []).length > 0 && (
        <p className="text-xs text-slate-600 flex items-start gap-1" data-testid="mgr-stages-hint"><Stamp size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
          Once sent, it goes to {t.stages.map((s) => s.name).join(', then ')} for approval before HR calibrates it.</p>
      )}
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => save.mutate(false)} disabled={busy} data-testid="mgr-save"><Save size={15} aria-hidden="true" /> {busy && save.variables === false ? 'Saving…' : 'Save Draft'}</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="mgr-send">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {busy && save.variables ? 'Sending…' : 'Send Review'}
        </button>
      </div>
    </form>
  )
}

function ManagerView({ d }) {
  const m = d.manager
  if (!m || !m.submitted_at) return <p className="card p-4 text-sm text-slate-500" data-testid="mgr-pending">The manager's review isn't in yet{d.cycle.manager_due ? ` (due ${fmtDay(d.cycle.manager_due)})` : ''}.</p>
  return (
    <section className="card p-4 space-y-2" data-testid="mgr-view" aria-labelledby="mgrv-title">
      <h2 id="mgrv-title" className="section-title mb-0">The Manager's Review <span className="ms-1 text-xs font-normal text-slate-500">sent {fmtWhen(m.submitted_at)}</span></h2>
      <ul className="divide-y divide-slate-100">
        {d.template.competencies.map((c) => (
          <li key={c.key} className="py-1.5 flex flex-wrap items-center gap-2 text-sm"><span className="me-auto">{c.name}</span><RatingBadge value={m.ratings?.[c.key]} scale={d.template.scale} /></li>
        ))}
      </ul>
      {m.comment && <p className="text-sm whitespace-pre-wrap break-words" dir="auto">{m.comment}</p>}
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <span>Proposed: <RatingBadge value={m.proposed_rating} scale={d.template.scale} /></span>
        <span>Potential: {POTENTIAL_LABEL[m.potential] || '—'}</span>
        {d.scores?.overall != null && <span>Overall score: <strong className="tabular-nums">{d.scores.overall}</strong>{d.scores.goals_pct != null ? ` (goals ${d.scores.goals_pct}%)` : ''}</span>}
      </div>
      {(d.calibration || []).length > 0 && (
        <ul className="text-xs text-slate-600 space-y-0.5 border-t border-slate-100 pt-2" data-testid="mgr-calibration">
          {d.calibration.map((x, i) => <li key={i} className="break-words"><Grid3x3 size={11} className="inline -mt-0.5 me-1" aria-hidden="true" />Calibrated {x.from_rating} → {x.to_rating}: {x.reason} ({x.by}, {fmtDay(x.at)})</li>)}
        </ul>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── §78: approval stages */

const ACTION_TEXT = { submitted: 'Sent for approval', approved: 'Approved', returned: 'Sent back' }

// The latest send-back, for the manager rewriting the review
function SentBack({ approval }) {
  const last = (approval?.history || []).at(-1)
  if (!last || last.action !== 'returned') return null
  return (
    <div className="card p-3 border-amber-200 bg-amber-50/60 text-sm space-y-1" role="note" data-testid="mgr-sent-back">
      <p className="font-medium text-amber-900 flex items-center gap-1.5"><Undo2 size={14} aria-hidden="true" />
        Sent back by {last.by_name} ({last.stage}) {fmtWhen(last.at)}</p>
      {last.note && <p className="text-slate-800 whitespace-pre-wrap break-words" dir="auto">“{last.note}”</p>}
      <p className="text-xs text-slate-600">Change the review and send it again: the approval starts from the first stage.</p>
    </div>
  )
}

function stageState(d, i) {
  const a = d.approval
  if (d.status === 'approval') return i + 1 < a.step ? 'done' : i + 1 === a.step ? 'now' : 'next'
  const sent = (a.history || []).some((h) => h.action === 'submitted')
  return sent && ['ready', 'released', 'acknowledged'].includes(d.status) ? 'done' : 'next'
}

function ApprovalPanel({ d }) {
  const refresh = usePerfRefresh()
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const act = useMutation({
    mutationFn: (approve) => api.post(`/api/performance/forms/${d.id}/${approve ? 'approve' : 'return'}`, { note: note.trim() || null }).then((r) => r.data),
    onSuccess: (x, approve) => {
      toast.success(!approve ? 'Sent back to the manager' : x?.status === 'ready' ? 'Approved: ready for calibration' : 'Approved: on to the next stage')
      setNote('')
      refresh()
    },
    onError: (e) => { const r = splitErrors(e, ['note'], 'Could not save the decision'); setErr(r.fields.note || r.text); toast.error(r.toast); focusFirst(['appr-note']) },
  })
  const a = d.approval
  if (!a) return null
  const sendBack = () => {
    if (note.trim().length < 3) { setErr('Tell the manager what to change: they read this'); focusFirst(['appr-note']); return }
    act.mutate(false)
  }
  const rounds = new Set((a.history || []).map((h) => h.round)).size
  const busy = act.isPending
  return (
    <section className="card p-4 space-y-3" aria-labelledby="appr-title" data-testid="approval">
      <div>
        <h2 id="appr-title" className="section-title mb-0 flex items-center gap-1.5"><Stamp size={15} className="text-brand-600" aria-hidden="true" /> Approval Stages</h2>
        <p className="text-xs text-slate-500">After the manager's review and before HR calibrates it.</p>
      </div>
      <ol className="flex flex-wrap gap-2" data-testid="approval-stages">
        {a.stages.map((s, i) => {
          const st = stageState(d, i)
          const Icon = st === 'done' ? CheckCircle2 : st === 'now' ? Hourglass : Circle
          return (
            <li key={`${s.name}-${i}`} data-testid={`approval-stage-${i + 1}`} aria-current={st === 'now' ? 'step' : undefined}
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${st === 'now' ? 'bg-brand-50 text-brand-800 ring-1 ring-brand-200'
                : st === 'done' ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-100 text-slate-700'}`}>
              <Icon size={12} aria-hidden="true" />
              <span>{i + 1}. {s.name}</span>
              <span className="font-normal text-slate-600">· {s.who_label}{st === 'done' ? ' · done' : st === 'now' ? ' · now' : ''}</span>
            </li>
          )
        })}
      </ol>
      {a.current && (
        <p className="text-sm text-slate-700" data-testid="approval-current">
          Stage {a.step} of {a.stages.length}: <strong>{a.current.name}</strong>
          {a.current.people.length > 0 && <> · waiting for {a.current.people.slice(0, 5).map((p) => p.name).join(', ')}{a.current.people.length > 5 ? ` and ${a.current.people.length - 5} more` : ''}</>}
          {a.since && <span className="text-slate-500"> · since {fmtWhen(a.since)}</span>}
        </p>
      )}
      {d.can.approve && (
        <div className="rounded-lg border border-slate-200 p-3 space-y-2" data-testid="approval-decide">
          {d.can.approve_as === 'hr' && (
            <p className="text-xs text-amber-800 flex items-center gap-1" data-testid="approval-step-in"><Info size={13} aria-hidden="true" />
              This stage is not yours: you are stepping in as HR, and the history says so.</p>
          )}
          <label htmlFor="appr-note" className="label">Comment (needed to send it back; the manager reads it)</label>
          <textarea id="appr-note" rows={3} className="input" maxLength={500} value={note} disabled={busy}
            onChange={(e) => { setNote(e.target.value); setErr('') }} {...errProps('appr-note', err)} data-testid="approval-note" />
          <FieldError id="appr-note-error" text={err} />
          <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={sendBack} disabled={busy} data-testid="approval-return">
              <Undo2 size={15} aria-hidden="true" /> {busy && act.variables === false ? 'Sending…' : 'Send Back'}
            </button>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => act.mutate(true)} disabled={busy} data-testid="approval-approve">
              {busy && act.variables ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />} {busy && act.variables ? 'Approving…' : 'Approve'}
            </button>
          </div>
        </div>
      )}
      {(a.history || []).length > 0 && (
        <ul className="border-t border-slate-100 pt-2 space-y-1.5 text-sm" data-testid="approval-history">
          {a.history.map((h, i) => (
            <li key={i} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5" data-testid={`approval-history-${i}`}>
              {rounds > 1 && <span className="text-[11px] font-semibold uppercase text-slate-500">Round {h.round}</span>}
              <span className="font-medium text-slate-800">{h.stage ? `${h.stage}: ` : ''}{ACTION_TEXT[h.action] || h.action}</span>
              <span className="text-slate-600">by {h.by_name}{h.as === 'hr' ? ' (HR stepped in)' : ''}</span>
              <span className="text-xs text-slate-500">{fmtWhen(h.at)}</span>
              {h.note && <span className="w-full text-slate-700 whitespace-pre-wrap break-words" dir="auto">“{h.note}”</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/* ─────────────────────────────────────────────────────────────── §78: versions */

const PART_LABEL = { self: 'Self Review', manager: "Manager's Review" }
const VERSION_ACTION = { draft: 'Draft', submitted: 'Sent', returned: 'Sent back' }

function versionValue(d, key, v) {
  if (v == null || v === '') return '—'
  if (key.startsWith('ratings.') || key.startsWith('goal_ratings.') || key === 'proposed_rating') return `${v} · ${labelOf(d.template.scale, v)}`
  if (key === 'potential') return POTENTIAL_LABEL[v] || v
  return String(v)
}

function Versions({ d, onClose }) {
  const parts = d.can.versions || []
  const [part, setPart] = useState(parts[0])
  const [pick, setPick] = useState([])
  const [onlyChanged, setOnlyChanged] = useState(true)
  const q = useQuery({ queryKey: ['perf-versions', d.id], queryFn: () => api.get(`/api/performance/forms/${d.id}/versions`).then((r) => r.data) })
  const [a, b] = pick.length === 2 ? [...pick].sort((x, y) => x - y) : [pick[0], pick[0]]
  const cmp = useQuery({
    queryKey: ['perf-versions', d.id, part, a, b], enabled: pick.length > 0,
    queryFn: () => api.get(`/api/performance/forms/${d.id}/versions/compare`, { params: { part, a, b } }).then((r) => r.data),
  })
  const list = q.data?.parts?.[part] || []
  const toggle = (n) => setPick((p) => (p.includes(n) ? p.filter((x) => x !== n) : [...p, n].slice(-2)))
  const two = pick.length === 2
  const fields = (cmp.data?.fields || []).filter((f) => !two || !onlyChanged || f.changed)
  return (
    <Modal title="Version History" subtitle="Every save and send is kept. Tick one version to read it, or two to compare them." size="3xl" onClose={onClose} testid="versions-dialog">
      <div className="space-y-3">
        {parts.length > 1 && (
          <div className="flex rounded-lg border border-slate-300 overflow-hidden w-max max-w-full" role="group" aria-label="Part">
            {parts.map((p) => (
              <button key={p} type="button" aria-pressed={part === p} onClick={() => { setPart(p); setPick([]) }} data-testid={`versions-part-${p}`}
                className={`px-3 min-h-11 sm:min-h-9 text-sm ${part === p ? 'bg-brand-600 text-white' : 'bg-white text-slate-700'}`}>{PART_LABEL[p]}</button>
            ))}
          </div>
        )}
        {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : !list.length ? (
          <p className="text-sm text-slate-500" data-testid="versions-empty">Nothing saved yet.</p>
        ) : (
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200" data-testid="versions-list">
            {list.map((v) => (
              <li key={v.id}>
                <label className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 min-h-11 py-1.5 text-sm cursor-pointer hover:bg-slate-50">
                  <input type="checkbox" className="h-4 w-4" checked={pick.includes(v.number)} onChange={() => toggle(v.number)} data-testid={`versions-pick-${v.number}`} />
                  <span className="font-medium text-slate-900">Version {v.number}</span>
                  <span className={`chip ${v.action === 'returned' ? 'bg-amber-50 text-amber-800' : v.action === 'submitted' ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-100 text-slate-700'}`}>{VERSION_ACTION[v.action] || v.action}</span>
                  <span className="text-slate-600 me-auto">{v.by?.name || 'Someone'}</span>
                  <span className="text-xs text-slate-500">{fmtWhen(v.at)}</span>
                </label>
              </li>
            ))}
          </ul>
        )}
        {pick.length > 0 && (cmp.isLoading ? <LoadingSpinner size="sm" /> : cmp.isError ? <LoadError compact error={cmp.error} onRetry={cmp.refetch} retrying={cmp.isFetching} /> : cmp.data && (
          <section aria-labelledby="versions-cmp-title" className="space-y-2" data-testid="versions-compare">
            <div className="flex flex-wrap items-center gap-2">
              <h3 id="versions-cmp-title" className="text-sm font-semibold text-slate-900 me-auto flex items-center gap-1.5">
                <GitCompareArrows size={14} aria-hidden="true" /> {two ? `Version ${a} and Version ${b}: ${cmp.data.changed} changed` : `Version ${a}`}
              </h3>
              {two && (
                <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
                  <input type="checkbox" className="h-4 w-4" checked={onlyChanged} onChange={(e) => setOnlyChanged(e.target.checked)} data-testid="versions-only-changed" /> Only Changes
                </label>
              )}
            </div>
            <div className="overflow-x-auto rounded-lg border border-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Versions side by side">
              <table className="w-full text-sm" style={{ minWidth: two ? 560 : 360 }}>
                <thead className="table-head"><tr>
                  <th scope="col" className="px-3 py-2 text-start font-medium">Field</th>
                  <th scope="col" className="px-3 py-2 text-start font-medium">Version {a}</th>
                  {two && <th scope="col" className="px-3 py-2 text-start font-medium">Version {b}</th>}
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {fields.map((f) => (
                    <tr key={f.key} className={two && f.changed ? 'bg-amber-50/50' : ''} data-testid={`versions-row-${f.key}`}>
                      <th scope="row" className="px-3 py-2 text-start font-medium text-slate-700 align-top [overflow-wrap:anywhere]">
                        {f.label}{two && f.changed && <span className="block text-[11px] font-semibold text-amber-800">Changed</span>}
                      </th>
                      <td className="px-3 py-2 align-top whitespace-pre-wrap break-words" dir="auto">{versionValue(d, f.key, f.a)}</td>
                      {two && <td className="px-3 py-2 align-top whitespace-pre-wrap break-words" dir="auto">{versionValue(d, f.key, f.b)}</td>}
                    </tr>
                  ))}
                  {!fields.length && <tr><td colSpan={3} className="px-3 py-3 text-slate-500">No differences.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        ))}
      </div>
    </Modal>
  )
}

/* ─────────────────────────────────────────────────────────────── the result and the acknowledgement */

function Result({ d }) {
  const refresh = usePerfRefresh()
  const [comment, setComment] = useState('')
  const [err, setErr] = useState('')
  const ack = useMutation({
    mutationFn: (disagree) => api.post(`/api/performance/forms/${d.id}/acknowledge`, { comment: comment.trim() || null, disagree }).then((r) => r.data),
    onSuccess: (x, disagree) => { toast.success(disagree ? 'Sent to HR as a helpdesk ticket' : 'Thank you: acknowledged'); refresh() },
    onError: (e) => { const r = splitErrors(e, ['comment'], 'Could not send it'); setErr(r.fields.comment || r.text); toast.error(r.toast); focusFirst(['ack-comment']) },
  })
  const disagree = () => {
    if (comment.trim().length < 10) { setErr('Tell HR what you disagree with, so they can look at it'); focusFirst(['ack-comment']); return }
    ack.mutate(true)
  }
  const m = d.manager || {}
  return (
    <div className="space-y-3">
      <section className="card p-4 space-y-2 border-brand-200" data-testid="result" aria-labelledby="result-title">
        <h2 id="result-title" className="section-title mb-0">Your Final Rating</h2>
        <RatingBadge value={d.final_rating} scale={d.template.scale} size="lg" testid="result-rating" />
        {m.comment && (<><p className="text-xs font-semibold text-slate-500 pt-2">Your manager's comments</p>
          <p className="text-sm whitespace-pre-wrap break-words" dir="auto" data-testid="result-comment">{m.comment}</p></>)}
      </section>
      {d.can.acknowledge ? (
        <section className="card p-4 space-y-2" aria-labelledby="ack-title" data-testid="ack">
          <h2 id="ack-title" className="section-title mb-0">Acknowledge</h2>
          <p className="text-xs text-slate-500">Saying you read it is not saying you agree. If you disagree, HR gets a helpdesk ticket and talks to you.</p>
          <label htmlFor="ack-comment" className="label">Your comment (optional; needed if you disagree)</label>
          <textarea id="ack-comment" rows={3} className="input" maxLength={2000} value={comment} disabled={ack.isPending}
            onChange={(e) => { setComment(e.target.value); setErr('') }} {...errProps('ack-comment', err)} data-testid="ack-comment" />
          <FieldError id="ack-comment-error" text={err} />
          <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" onClick={disagree} disabled={ack.isPending} data-testid="ack-disagree">
              <ThumbsDown size={15} aria-hidden="true" /> I Disagree
            </button>
            <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => ack.mutate(false)} disabled={ack.isPending} data-testid="ack-yes">
              {ack.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ThumbsUp size={15} aria-hidden="true" />} {ack.isPending ? 'Sending…' : 'Acknowledge'}
            </button>
          </div>
        </section>
      ) : d.ack && <AckView ack={d.ack} />}
    </div>
  )
}

function AckView({ ack }) {
  return (
    <p className="card p-3 text-sm text-slate-700 flex flex-wrap items-center gap-2" data-testid="ack-view">
      <CheckCircle2 size={15} className="text-emerald-600" aria-hidden="true" /> Acknowledged {fmtWhen(ack.at)}
      {ack.disagreed && <span className="text-red-700">· disagrees</span>}
      {ack.comment && <span className="w-full text-slate-600 break-words" dir="auto">“{ack.comment}”</span>}
      {ack.ticket_id && <Link to={`/help/tickets/${ack.ticket_id}`} className="text-brand-700 hover:underline inline-flex items-center gap-1 min-h-11 sm:min-h-0"><LifeBuoy size={13} aria-hidden="true" /> The Ticket to HR</Link>}
    </p>
  )
}

/* ─────────────────────────────────────────────────────────────── an improvement plan */

function StartPip({ d, onCancel }) {
  const navigate = useNavigate()
  const refresh = usePerfRefresh()
  const [f, setF] = useState({ reason: '', goals: '', support: '', length_days: 60 })
  const [errors, setErrors] = useState({})
  const set = (k) => (e) => { setF((o) => ({ ...o, [k]: e?.target ? e.target.value : e })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const goals = f.goals.split('\n').map((s) => s.trim()).filter(Boolean)
  const ids = { reason: 'pip-reason', goals: 'pip-goals', length_days: 'pip-length-1' }
  const save = useMutation({
    mutationFn: () => api.post('/api/performance/pips', {
      employee_id: d.employee.id, form_id: d.id, reason: f.reason.trim(), goals: goals.map((text) => ({ text })),
      support: f.support.trim() || null, length_days: Number(f.length_days),
    }).then((r) => r.data),
    onSuccess: (p) => { toast.success(p.status === 'active' ? 'The plan has started' : 'Sent to HR to approve'); refresh(); navigate(`/performance/pips/${p.id}`) },
    onError: (e) => {
      const r = splitErrors(e, (k) => ['reason', 'goals', 'length_days'].includes(k.split('.')[0]), 'Could not start the plan')
      const fields = Object.fromEntries(Object.entries(r.fields).map(([k, v]) => [k.split('.')[0], v]))
      setErrors({ ...fields, _: r.text })
      toast.error(r.toast)
      focusFirst(Object.keys(ids).filter((k) => fields[k]).map((k) => ids[k]))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (f.reason.trim().length < 10) errs.reason = 'Why the plan is needed: they will read this'
    if (!goals.length) errs.goals = 'At least one goal to reach'
    else if (goals.length > 10) errs.goals = 'At most 10 goals'
    else if (goals.some((g) => g.length < 5)) errs.goals = 'Each goal: say what they need to reach (5 characters or more)'
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirst(Object.keys(ids).filter((k) => errs[k]).map((k) => ids[k])); return }
    save.mutate()
  }
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="pip-start" aria-labelledby="pip-start-title">
      <h2 id="pip-start-title" className="section-title mb-0">Start an Improvement Plan for {firstName(d.employee?.name)}</h2>
      <p className="text-xs text-slate-500">HR approves it before it starts. You meet them every 2 weeks; the outcome is yours, approved by HR.</p>
      <div>
        <label htmlFor="pip-reason" className="label label-req">Why</label>
        <textarea id="pip-reason" rows={3} className="input" maxLength={3000} value={f.reason} onChange={set('reason')} disabled={save.isPending} {...errProps('pip-reason', errors.reason)} />
        <FieldError id="pip-reason-error" text={errors.reason} />
      </div>
      <div>
        <label htmlFor="pip-goals" className="label label-req">Goals to reach (one per line, up to 10)</label>
        <textarea id="pip-goals" rows={3} className="input" value={f.goals} onChange={set('goals')} disabled={save.isPending}
          placeholder={'Rejects under 2% for 4 weeks\nOn time every shift'} {...errProps('pip-goals', errors.goals)} />
        <FieldError id="pip-goals-error" text={errors.goals} />
      </div>
      <div>
        <label htmlFor="pip-support" className="label">Support you will give (optional)</label>
        <input id="pip-support" className="input min-h-11 sm:min-h-0" maxLength={2000} value={f.support} onChange={set('support')} disabled={save.isPending} placeholder="e.g. A buddy on the line, training on machine 4" />
      </div>
      <div>
        <p className="label label-req">Length</p>
        <ChoicePicker id="pip-length" name="Length" value={Number(f.length_days)} onChange={set('length_days')} options={[[30, '30 days'], [60, '60 days'], [90, '90 days']]} error={errors.length_days} />
        <FieldError id="pip-length-error" text={errors.length_days} />
      </div>
      <FormError text={errors._} testid="pip-start-error" />
      <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => { if (confirmDiscard(!!(f.reason.trim() || f.goals.trim() || f.support.trim()))) onCancel() }} disabled={save.isPending}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={save.isPending} data-testid="pip-start-send">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {save.isPending ? 'Sending…' : 'Send to HR'}
        </button>
      </div>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function ReviewForm() {
  const { id } = useParams()
  const [pipOpen, setPipOpen] = useState(false)
  const [history, setHistory] = useState(false)
  const q = useQuery({ queryKey: ['perf-form', id], queryFn: () => api.get(`/api/performance/forms/${id}`).then((r) => r.data) })
  useEffect(() => { setPipOpen(false); setHistory(false) }, [id])
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <div className="max-w-3xl space-y-3"><BackLink to="/performance">Performance</BackLink><LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load this review" testId="rf-load-error" /></div>
  const d = q.data
  const self = d.role === 'self'
  const done = ['released', 'acknowledged'].includes(d.status)
  return (
    <div className="space-y-4 max-w-3xl" data-testid="reviewform-page">
      <BackLink to={self || d.role === 'peer' ? '/performance' : '/performance?tab=team'}>Performance</BackLink>
      <div className="flex flex-wrap items-start gap-2">
        <div className="me-auto min-w-0">
          <h1 className="page-title break-words" data-testid="rf-title">{d.role === 'peer' ? `Feedback for ${d.employee.name}` : self ? d.cycle.name : d.employee?.name}</h1>
          <p className="page-subtitle">{self || d.role === 'peer' ? `${fmtDay(d.cycle.period_start)} – ${fmtDay(d.cycle.period_end)}` : `${d.cycle.name} · ${d.employee?.designation || ''}${d.employee?.department ? ` · ${d.employee.department}` : ''}`}
            {d.worker ? ' · shop floor' : ''}</p>
        </div>
        {d.role !== 'peer' && <FormStatus status={d.status} testid="rf-status" />}
        {(d.can?.versions || []).length > 0 && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={() => setHistory(true)} data-testid="rf-versions">
            <History size={14} aria-hidden="true" /> Version History
          </button>
        )}
      </div>
      {history && <Versions d={d} onClose={() => setHistory(false)} />}
      {d.status === 'approval' && d.can?.approve && d.approval?.current && (
        <div className="card p-3 border-brand-200 bg-brand-50/50 flex flex-wrap items-center gap-2 text-sm" data-testid="rf-approval-banner">
          <Stamp size={15} className="text-brand-600 shrink-0" aria-hidden="true" />
          <p className="me-auto min-w-0">{d.can.approve_as === 'hr' ? 'You may step in on' : 'Waiting for your approval:'} <strong>{d.approval.current.name}</strong>. Read the review, then approve it or send it back.</p>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" data-testid="rf-approval-jump"
            onClick={() => { const el = document.getElementById('appr-note'); el?.scrollIntoView({ block: 'center', behavior: 'smooth' }); el?.focus({ preventScroll: true }) }}>
            Go to the Decision
          </button>
        </div>
      )}
      {d.role === 'peer' ? <PeerForm d={d} /> : self ? (
        <>
          {done && <Result d={d} />}
          {d.can.self_edit ? <SelfForm d={d} /> : (
            <>
              {!done && <p className="card p-3 text-sm text-slate-700 flex items-center gap-2" data-testid="rf-waiting"><Hourglass size={15} className="text-brand-600" aria-hidden="true" />
                {d.status === 'manager' ? 'Sent. Your manager reviews it next.' : 'Your manager has written their review. You see your rating once HR releases it.'}</p>}
              <Answers title="Your Self Review" testid="rf-self" template={d.template} part={d.self} goals={d.data?.goals} />
            </>
          )}
          <Peers d={d} />
          <DataPanel data={d.data} worker={d.worker} title="Your Facts for the Period" />
        </>
      ) : (
        <>
          {d.my_peer_request && d.my_peer_request.can_answer && <PeerForm d={d} />}
          <DataPanel data={d.data} worker={d.worker} />
          {d.self ? <Answers title={`${firstName(d.employee?.name)}'s Self Review`} testid="rf-self" template={d.template} part={d.self} goals={d.data?.goals} />
            : <p className="card p-3 text-sm text-slate-500" data-testid="rf-self-pending">The self review isn't in yet{d.cycle.self_due ? ` (due ${fmtDay(d.cycle.self_due)})` : ''}.</p>}
          <Peers d={d} />
          {d.can.manager_edit ? <ManagerForm d={d} /> : <ManagerView d={d} />}
          <ApprovalPanel d={d} />
          {d.final_rating != null && <p className="card p-3 text-sm flex flex-wrap items-center gap-2" data-testid="rf-final">Final rating: <RatingBadge value={d.final_rating} scale={d.template.scale} /></p>}
          {d.ack && <AckView ack={d.ack} />}
          {d.can.calibrate && (
            <Link to={`/performance/cycles/${d.cycle.id}?tab=calibration`} className="btn-secondary min-h-11 sm:min-h-0 w-full sm:w-auto" data-testid="rf-calibrate">
              <Grid3x3 size={15} aria-hidden="true" /> Calibrate in the Cycle
            </Link>
          )}
          {d.pip ? (
            <Link to={`/performance/pips/${d.pip.id}`} className="card p-3 text-sm text-brand-700 flex items-center gap-2 min-h-11" data-testid="rf-pip-link">
              <ShieldAlert size={15} aria-hidden="true" /> An improvement plan is in progress</Link>
          ) : d.can.start_pip && (pipOpen ? <StartPip d={d} onCancel={() => setPipOpen(false)} /> : (
            <div className="card p-3 flex flex-wrap items-center gap-2">
              <p className="text-sm text-slate-700 me-auto flex items-center gap-1.5"><ShieldAlert size={15} className="text-amber-600" aria-hidden="true" />
                {d.can.pip_suggested ? 'A rating of 1 or 2: an improvement plan is suggested.' : 'Need a structured plan to help them improve?'}</p>
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setPipOpen(true)} data-testid="rf-pip-open">Start an Improvement Plan</button>
            </div>
          ))}
        </>
      )}
    </div>
  )
}
