import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  MessageSquare, ThumbsUp, Lightbulb, Globe, Lock, Send, Loader2, Inbox as InboxIcon, Tag, Trash2, Ban, CheckCircle2,
  Clock, Plus, Save, X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { Avatar } from '../components/profileCommon'
import EmptyState from '../components/EmptyState'
import { checkField, invalidProps } from '../services/validate'
import { FeedbackKind, PersonPicker, useRefresh, focusFirst } from '../components/okrCommon'

/* Phase 15 C: continuous feedback. Praise shows in the feed for everyone (unless the sender keeps it private);
 * a suggestion is private: only the person, their manager and HR see it. Ask someone for feedback about
 * yourself (or one of your objectives); it lands in their Inbox. */

function useValues() {
  return useQuery({ queryKey: ['feedback-settings'], queryFn: () => api.get('/api/feedback/settings').then((r) => r.data), staleTime: 300_000 })
}

function GiveForm({ request, onDone, prefix = 'fb' }) {
  const refresh = useRefresh('feedback')
  const values = useValues()
  const [to, setTo] = useState(null)
  const [kind, setKind] = useState('praise')
  const [text, setText] = useState('')
  const [tag, setTag] = useState('')
  const [pub, setPub] = useState(true)
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const idOf = (k) => `${prefix}-${k}`
  const order = ['to_id', 'kind', 'value_tag', 'text']
  const save = useMutation({
    mutationFn: (body) => (request ? api.post(`/api/feedback/requests/${request.id}/answer`, body) : api.post('/api/feedback', body)).then((r) => r.data),
    onSuccess: (f) => {
      toast.success(f.kind === 'praise' ? (f.is_public ? 'Praise sent: it is in the feed' : 'Praise sent, privately') : 'Suggestion sent, privately')
      setText(''); setTag(''); setTo(null); refresh(); onDone?.(f)
    },
    onError: (e) => {
      const x = splitErrors(e, order, 'Could not send it')
      setErrors(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      focusFirst(x.fields, order, idOf)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!request && !to) errs.to_id = 'Who is it for?'
    const t = checkField(text, { required: true, min: 3, max: 2000, requiredText: 'Say what they did, in a few words' })
    if (t) errs.text = t
    if (Object.keys(errs).length) { setErrors(errs); focusFirst(errs, order, idOf); return }
    setFormErr('')
    save.mutate({ ...(request ? {} : { to_id: to.id }), kind, text: text.trim(), value_tag: tag || null, is_public: kind === 'praise' ? pub : false })
  }
  return (
    <form onSubmit={submit} noValidate className="space-y-4" data-testid={`${prefix}-form`}>
      {!request && <PersonPicker id={idOf('to_id')} value={to} onChange={(p) => { setTo(p); setErrors((x) => ({ ...x, to_id: undefined })) }}
        error={errors.to_id} label="For" testid={`${prefix}-to`} required />}
      <fieldset>
        <legend className="label">What kind</legend>
        <div className="grid grid-cols-2 gap-2">
          {[['praise', ThumbsUp, 'Praise', 'border-emerald-500 bg-emerald-50 text-emerald-800'],
            ['suggestion', Lightbulb, 'Suggestion', 'border-amber-500 bg-amber-50 text-amber-900']].map(([k, Icon, label, on]) => (
            <label key={k} htmlFor={idOf(`kind-${k}`)}
              className={`flex items-center gap-2 rounded-lg border-2 px-3 min-h-11 cursor-pointer text-sm font-medium ${kind === k ? on : 'border-slate-200 text-slate-700'}`}>
              <input type="radio" id={idOf(`kind-${k}`)} name={idOf('kind')} className="sr-only" checked={kind === k} onChange={() => setKind(k)}
                data-testid={`${prefix}-kind-${k}`} />
              <Icon size={16} aria-hidden="true" /> {label}
              {kind === k && <CheckCircle2 size={14} className="ms-auto" aria-label="chosen" />}
            </label>
          ))}
        </div>
      </fieldset>
      {(values.data?.values || []).length > 0 && (
        <div>
          <label htmlFor={idOf('value_tag')} className="label">Company value <span className="text-slate-400 font-normal">(optional)</span></label>
          <select id={idOf('value_tag')} className="input min-h-11" value={tag} onChange={(e) => { setTag(e.target.value); setErrors((x) => ({ ...x, value_tag: undefined })) }}
            data-testid={`${prefix}-tag`} {...errProps(idOf('value_tag'), errors.value_tag)}>
            <option value="">None</option>
            {values.data.values.map((v) => <option key={v} value={v}>{v}</option>)}
          </select>
          <FieldError id={`${idOf('value_tag')}-error`} text={errors.value_tag} />
        </div>
      )}
      <div>
        <label htmlFor={idOf('text')} className="label label-req">{kind === 'praise' ? 'What did they do well?' : 'What could they do better?'}</label>
        <textarea id={idOf('text')} className="input" rows={3} value={text} maxLength={2000} dir="auto" data-testid={`${prefix}-text`}
          onChange={(e) => { setText(e.target.value); setErrors((x) => ({ ...x, text: undefined })) }}
          placeholder={kind === 'praise' ? 'e.g. Spotted the gauge fault before the batch went out' : 'e.g. Log the downtime as it happens'}
          {...errProps(idOf('text'), errors.text)} />
        <FieldError id={`${idOf('text')}-error`} text={errors.text} />
      </div>
      {kind === 'praise' ? (
        <label className="flex items-start gap-2 text-sm text-slate-700 min-h-11">
          <input type="checkbox" className="h-5 w-5 mt-0.5 rounded border-slate-300" checked={pub} onChange={(e) => setPub(e.target.checked)} data-testid={`${prefix}-public`} />
          <span>{pub ? <><Globe size={14} className="inline me-1" aria-hidden="true" />Show it in the praise feed for everyone</>
            : <><Lock size={14} className="inline me-1" aria-hidden="true" />Private: only they, their manager and HR see it</>}</span>
        </label>
      ) : (
        <p className="text-sm text-slate-600 flex items-start gap-1.5"><Lock size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> Suggestions are private: only they, their manager and HR see it.</p>
      )}
      <FormError text={formErr} testid={`${prefix}-error`} />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 w-full sm:w-auto justify-center" disabled={save.isPending} data-testid={`${prefix}-send`}>
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} className="rtl:-scale-x-100" aria-hidden="true" />} {save.isPending ? 'Sending…' : 'Send'}
        </button>
      </div>
    </form>
  )
}

function FeedbackItem({ f, showTo = true, showFrom = true, canToggle = false }) {
  const refresh = useRefresh('feedback')
  const toggle = useMutation({
    mutationFn: () => api.put(`/api/feedback/${f.id}/visibility`, { is_public: !f.is_public }).then((r) => r.data),
    onSuccess: (x) => { toast.success(x.is_public ? 'Now in the feed' : 'Now private'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change it').toast),
  })
  return (
    <li className="card p-4 space-y-2" data-testid={`fb-item-${f.id}`}>
      <div className="flex items-start gap-3">
        <Avatar name={showFrom ? f.from?.name : f.to?.name} id={showFrom ? f.from?.id : f.to?.id} photo={showFrom ? f.from?.photo : f.to?.photo} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="text-sm text-slate-900 break-words">
            {showFrom && <span className="font-semibold">{f.from?.name}</span>}
            {showFrom && showTo && <span className="text-slate-500"> to </span>}
            {showTo && <span className="font-semibold">{f.to?.name}</span>}
          </p>
          <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
            <FeedbackKind kind={f.kind} />
            {f.value_tag && <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-indigo-50 text-indigo-700"><Tag size={11} aria-hidden="true" /> {f.value_tag}</span>}
            {f.is_public ? <span className="inline-flex items-center gap-1 text-[11px] text-slate-500"><Globe size={11} aria-hidden="true" /> In the feed</span>
              : <span className="inline-flex items-center gap-1 text-[11px] text-slate-500"><Lock size={11} aria-hidden="true" /> Private</span>}
            <span className="text-[11px] text-slate-500">· {fmtDay(f.created_at)}</span>
          </div>
        </div>
      </div>
      <p className="text-sm text-slate-700 whitespace-pre-line break-words" dir="auto" data-testid={`fb-text-${f.id}`}>{f.text}</p>
      {f.objective && <p className="text-xs text-slate-500">About <Link to={`/okrs/${f.objective.id}`} className="text-brand-700 hover:underline">{f.objective.title}</Link></p>}
      {canToggle && f.kind === 'praise' && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => toggle.mutate()} disabled={toggle.isPending} data-testid={`fb-toggle-${f.id}`}>
          {f.is_public ? <><Lock size={14} aria-hidden="true" /> Make Private</> : <><Globe size={14} aria-hidden="true" /> Show in the Feed</>}
        </button>
      )}
    </li>
  )
}

function List({ q, empty, testid, ...rest }) {
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the feedback" />
  if (!q.data.length) return <div className="card"><EmptyState icon={MessageSquare} title={empty[0]} text={empty[1]} action={empty[2]} testid={`${testid}-empty`} /></div>
  return <ul className="space-y-3" data-testid={testid}>{q.data.map((f) => <FeedbackItem key={f.id} f={f} {...rest} />)}</ul>
}

function ValuesEditor() {
  const values = useValues()
  const [rows, setRows] = useState(null)
  const [err, setErr] = useState('')
  const [bad, setBad] = useState({})
  useEffect(() => { if (values.data && rows === null) setRows(values.data.values) }, [values.data, rows])
  const submit = () => {
    const errs = {}
    rows.forEach((v, i) => { const m = checkField(v, { max: 40 }); if (m) errs[i] = m })
    setBad(errs)
    setErr('')
    if (Object.keys(errs).length) { document.getElementById(`fb-value-${Object.keys(errs)[0]}`)?.focus(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => api.put('/api/feedback/settings', { values: rows.filter((v) => v.trim()) }).then((r) => r.data),
    onSuccess: (d) => { toast.success('Company values saved'); setRows(d.values); values.refetch() },
    onError: (e) => {
      const x = splitErrors(e, (k) => /^values\.\d+$/.test(k), 'Could not save the values')
      setBad(Object.fromEntries(Object.entries(x.fields).map(([k, v]) => [k.split('.')[1], v])))
      setErr(x.text)
      toast.error(x.toast)
    },
  })
  if (!rows) return null
  return (
    <details className="card p-4" data-testid="fb-values">
      <summary className="font-semibold text-slate-900 cursor-pointer min-h-11 flex items-center gap-2"><Tag size={15} aria-hidden="true" /> Company Values (HR)</summary>
      <p className="text-xs text-slate-500 mt-1">People can tag praise with one of these. Up to 12.</p>
      <ul className="mt-3 space-y-2">
        {rows.map((v, i) => (
          <li key={i}>
            <div className="flex gap-2">
              <label htmlFor={`fb-value-${i}`} className="sr-only">Value {i + 1}</label>
              <input id={`fb-value-${i}`} className="input min-h-11" value={v} maxLength={40} dir="auto" {...invalidProps(`fb-value-${i}`, bad[i])}
                onChange={(e) => { setRows((x) => x.map((y, j) => (j === i ? e.target.value : y))); setBad((b) => ({ ...b, [i]: undefined })) }} />
              <button type="button" className="btn-secondary min-h-11 min-w-11 justify-center text-red-700" aria-label={`Remove ${v || `value ${i + 1}`}`}
                onClick={() => { setRows((x) => x.filter((_, j) => j !== i)); setBad({}) }}><Trash2 size={14} aria-hidden="true" /></button>
            </div>
            <FieldError id={`fb-value-${i}-error`} text={bad[i]} />
          </li>
        ))}
      </ul>
      <FormError text={err} />
      <div className="mt-3 flex flex-wrap gap-2">
        {rows.length < 12 && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setRows((x) => [...x, ''])}><Plus size={14} aria-hidden="true" /> Add a Value</button>}
        <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={submit} disabled={save.isPending}>
          {save.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Save Values'}
        </button>
      </div>
    </details>
  )
}

function AskForm({ objectiveId }) {
  const refresh = useRefresh('feedback')
  const mine = useQuery({ queryKey: ['okrs', 'mine', 'all'], queryFn: () => api.get('/api/okrs', { params: { scope: 'mine', period: 'all' } }).then((r) => r.data) })
  const [asked, setAsked] = useState(null)
  const [objective, setObjective] = useState(objectiveId || '')
  const [message, setMessage] = useState('')
  const [errors, setErrors] = useState({})
  const order = ['asked_id', 'objective_id', 'message']
  const idOf = (k) => `fb-ask-${k}`
  useEffect(() => { if (objectiveId) setObjective(objectiveId) }, [objectiveId])
  const save = useMutation({
    mutationFn: (body) => api.post('/api/feedback/requests', body).then((r) => r.data),
    onSuccess: (r) => { toast.success(`Asked ${r.asked?.name || 'them'}`); setAsked(null); setMessage(''); refresh() },
    onError: (e) => {
      const x = splitErrors(e, order, 'Could not send the request')
      setErrors({ ...x.fields, _form: x.text })
      toast.error(x.toast)
      focusFirst(x.fields, order, idOf)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!asked) errs.asked_id = 'Who do you want to ask?'
    const m = checkField(message, { max: 300 })
    if (m) errs.message = m
    if (Object.keys(errs).length) { setErrors(errs); focusFirst(errs, order, idOf); return }
    save.mutate({ asked_id: asked.id, objective_id: objective ? Number(objective) : null, message: message.trim() || null })
  }
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-3" data-testid="fb-ask-form">
      <h2 className="font-semibold text-slate-900 flex items-center gap-2"><MessageSquare size={16} className="text-brand-600" aria-hidden="true" /> Ask for Feedback About You</h2>
      <PersonPicker id={idOf('asked_id')} value={asked} onChange={(p) => { setAsked(p); setErrors({}) }} error={errors.asked_id} label="Ask" testid="fb-ask-to" required />
      <div>
        <label htmlFor={idOf('objective_id')} className="label">About <span className="text-slate-400 font-normal">(optional)</span></label>
        <select id={idOf('objective_id')} className="input min-h-11" value={objective} onChange={(e) => setObjective(e.target.value)}
          data-testid="fb-ask-objective" {...errProps(idOf('objective_id'), errors.objective_id)}>
          <option value="">My work in general</option>
          {(mine.data || []).map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}
        </select>
        <FieldError id={`${idOf('objective_id')}-error`} text={errors.objective_id} />
      </div>
      <div>
        <label htmlFor={idOf('message')} className="label">Your question <span className="text-slate-400 font-normal">(optional)</span></label>
        <input id={idOf('message')} className="input min-h-11" value={message} maxLength={300} dir="auto" onChange={(e) => { setMessage(e.target.value); setErrors((x) => ({ ...x, message: undefined })) }}
          placeholder="e.g. How did the night shift handover go?" {...errProps(idOf('message'), errors.message)} />
        <FieldError id={`${idOf('message')}-error`} text={errors.message} />
      </div>
      <FormError text={errors._form} />
      <div className="flex justify-end">
        <button type="submit" className="btn-primary min-h-11 w-full sm:w-auto justify-center" disabled={save.isPending} data-testid="fb-ask-send">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} className="rtl:-scale-x-100" aria-hidden="true" />} {save.isPending ? 'Sending…' : 'Ask'}
        </button>
      </div>
    </form>
  )
}

function RequestToAnswer({ r, highlight }) {
  const refresh = useRefresh('feedback')
  const [open, setOpen] = useState(highlight)
  const decline = useMutation({
    mutationFn: () => api.post(`/api/feedback/requests/${r.id}/decline`).then((x) => x.data),
    onSuccess: () => { toast.success('Declined'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not decline it').toast),
  })
  return (
    <li className={`card p-4 space-y-3 ${highlight ? 'ring-2 ring-brand-300' : ''}`} data-testid={`fb-req-${r.id}`}>
      <div className="flex items-start gap-3">
        <Avatar name={r.requester?.name} id={r.requester?.id} photo={r.requester?.photo} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-slate-900">{r.requester?.name} asks for your feedback</p>
          <p className="text-xs text-slate-500">{r.objective ? <>About “{r.objective.title}”</> : 'About their work'} · {fmtDay(r.created_at)}</p>
          {r.message && <p className="text-sm text-slate-700 mt-1 break-words" dir="auto">{r.message}</p>}
        </div>
      </div>
      {open ? (
        <div className="border-t border-slate-100 pt-3">
          <GiveForm request={r} prefix={`fb-ans-${r.id}`} onDone={() => setOpen(false)} />
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 mt-2" onClick={() => setOpen(false)}><X size={14} aria-hidden="true" /> Not Now</button>
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:flex sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => decline.mutate()} disabled={decline.isPending}
            data-testid={`fb-req-decline-${r.id}`}><Ban size={14} aria-hidden="true" /> Decline</button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={() => setOpen(true)} data-testid={`fb-req-answer-${r.id}`}>
            <Send size={14} className="rtl:-scale-x-100" aria-hidden="true" /> Answer
          </button>
        </div>
      )}
    </li>
  )
}

const REQ_STATUS = { pending: [Clock, 'Waiting'], answered: [CheckCircle2, 'Answered'], declined: [Ban, 'Declined'] }

function RequestsTab({ params }) {
  const refresh = useRefresh('feedback')
  const q = useQuery({ queryKey: ['feedback-requests'], queryFn: () => api.get('/api/feedback/requests').then((r) => r.data) })
  const withdraw = useMutation({
    mutationFn: (id) => api.delete(`/api/feedback/requests/${id}`).then((r) => r.data),
    onSuccess: () => { toast.success('Request withdrawn'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not withdraw it').toast),
  })
  const highlight = Number(params.get('request')) || null
  return (
    <div className="space-y-5">
      <section aria-labelledby="fb-to-answer-h" className="space-y-2">
        <h2 id="fb-to-answer-h" className="font-semibold text-slate-900 flex items-center gap-2"><InboxIcon size={16} aria-hidden="true" /> Asked of You</h2>
        {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the requests" />
          : q.data.to_answer.length ? <ul className="space-y-3" data-testid="fb-to-answer">{q.data.to_answer.map((r) => <RequestToAnswer key={r.id} r={r} highlight={r.id === highlight} />)}</ul>
            : <div className="card"><EmptyState compact icon={InboxIcon} title="Nothing to Answer" text="Nobody is waiting for your feedback." testid="fb-to-answer-empty" /></div>}
      </section>
      <AskForm objectiveId={params.get('objective') || ''} />
      {q.data?.asked?.length > 0 && (
        <section aria-labelledby="fb-asked-h" className="space-y-2">
          <h2 id="fb-asked-h" className="font-semibold text-slate-900">You Asked</h2>
          <ul className="card divide-y divide-slate-100" data-testid="fb-asked">
            {q.data.asked.map((r) => {
              const [Icon, label] = REQ_STATUS[r.status] || REQ_STATUS.pending
              return (
                <li key={r.id} className="p-3 flex flex-wrap items-center gap-2 text-sm" data-testid={`fb-asked-${r.id}`}>
                  <span className="font-medium text-slate-900 me-auto min-w-0 break-words">{r.asked?.name}{r.objective ? <span className="text-slate-500 font-normal"> · {r.objective.title}</span> : null}</span>
                  <span className="inline-flex items-center gap-1 text-xs text-slate-600"><Icon size={13} aria-hidden="true" /> {label}</span>
                  {r.status === 'pending' && (
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" onClick={() => withdraw.mutate(r.id)} disabled={withdraw.isPending}
                      aria-label={`Withdraw the request to ${r.asked?.name}`}><X size={14} aria-hidden="true" /> Withdraw</button>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      )}
    </div>
  )
}

const TABS = [['feed', 'Praise Feed'], ['give', 'Give Feedback'], ['requests', 'Requests'], ['received', 'Received']]

export default function Feedback() {
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'feed'
  const feed = useQuery({ queryKey: ['feedback-feed'], queryFn: () => api.get('/api/feedback/feed').then((r) => r.data), enabled: tab === 'feed' })
  const received = useQuery({ queryKey: ['feedback-received'], queryFn: () => api.get('/api/feedback/received').then((r) => r.data), enabled: tab === 'received' })
  const given = useQuery({ queryKey: ['feedback-given'], queryFn: () => api.get('/api/feedback/given').then((r) => r.data), enabled: tab === 'received' })
  const go = (key) => setParams(key === 'feed' ? {} : { tab: key }, { replace: true })
  return (
    <div className="space-y-4 max-w-3xl" data-testid="feedback-page">
      <div>
        <h1 className="page-title flex items-center gap-2"><MessageSquare size={22} className="text-brand-600" aria-hidden="true" /> Feedback</h1>
        <p className="text-sm text-slate-500 mt-0.5">Thank people when they do good work, and help them grow. Praise goes to the feed; suggestions stay private.</p>
      </div>
      <div className="flex border-b border-slate-200 overflow-x-auto whitespace-nowrap max-w-full" role="tablist" aria-label="Feedback">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`fb-tab-${key}`} onClick={() => go(key)}
            className={`px-4 py-2.5 min-h-11 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'feed' && (
        <div className="space-y-3">
          <button type="button" className="btn-primary min-h-11 w-full sm:w-auto justify-center" onClick={() => go('give')} data-testid="fb-give-praise">
            <ThumbsUp size={15} aria-hidden="true" /> Give Praise
          </button>
          <List q={feed} testid="fb-feed" empty={['No Praise Yet', 'Be the first to thank someone.']} />
          {user?.role === 'admin' && <ValuesEditor />}
        </div>
      )}
      {tab === 'give' && <div className="card p-4"><GiveForm onDone={(f) => go(f.is_public ? 'feed' : 'received')} /></div>}
      {tab === 'requests' && <RequestsTab params={params} />}
      {tab === 'received' && (
        <div className="space-y-5">
          <section aria-labelledby="fb-recv-h" className="space-y-2">
            <h2 id="fb-recv-h" className="font-semibold text-slate-900">For You</h2>
            <List q={received} testid="fb-received" showTo={false} empty={['No Feedback Yet', 'You can ask people for feedback in Requests.']} />
          </section>
          <section aria-labelledby="fb-sent-h" className="space-y-2">
            <h2 id="fb-sent-h" className="font-semibold text-slate-900">You Sent</h2>
            <List q={given} testid="fb-given" showFrom={false} canToggle empty={['Nothing Sent Yet', 'You have not sent feedback yet.']} />
          </section>
        </div>
      )}
    </div>
  )
}
