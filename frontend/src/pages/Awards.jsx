import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Trophy, Plus, Loader2, Send, X, Ban, Medal, Clock, CheckCircle2, Trash2, Newspaper, FileText } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { FieldError, errProps, fmtDay } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { Avatar } from '../components/profileCommon'
import EmptyState from '../components/EmptyState'
import { checkForm, checkField, confirmDiscard } from '../services/validate'

/* Phase 16 B: awards. HR sets one up ("Employee of the month" for a site and a month); managers nominate their
 * direct reports at that site with a reason; HR picks the winner: it is posted to the site's feed and a
 * certificate PDF goes to the person's documents. No points. */

const KEYS = [['awards'], ['feed'], ['feed-card'], ['inbox'], ['inbox-count']]
function useRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of KEYS) qc.invalidateQueries({ queryKey: key }) }
}
const focusLater = (id) => setTimeout(() => document.getElementById(id)?.focus(), 0)
const monthFrom = (n) => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }
const thisMonth = () => monthFrom(0)

const STATUS = {
  open: ['Open for nominations', Clock, 'bg-sky-50 text-sky-800'],
  decided: ['Winner chosen', CheckCircle2, 'bg-emerald-50 text-emerald-800'],
  cancelled: ['Cancelled', Ban, 'bg-slate-100 text-slate-600'],
}
function StatusBadge({ status, testid }) {
  const [label, Icon, tone] = STATUS[status] || STATUS.open
  return <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${tone}`} data-testid={testid}><Icon size={12} aria-hidden="true" /> {label}</span>
}

function NewAward({ onDone }) {
  const refresh = useRefresh()
  const meta = useQuery({ queryKey: ['feed-meta'], queryFn: () => api.get('/api/feed/meta').then((r) => r.data), staleTime: 300_000 })
  const [name, setName] = useState('Employee of the month')
  const [site, setSite] = useState('')
  const [period, setPeriod] = useState(thisMonth())
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const order = ['name', 'location_id', 'period']
  const idOf = (k) => `aw-new-${k}`
  const save = useMutation({
    mutationFn: () => api.post('/api/awards', { name: name.trim(), location_id: site ? Number(site) : null, period }).then((r) => r.data),
    onSuccess: (a) => { toast.success(`${a.name} is open: managers at ${a.location?.name || 'the site'} can nominate`); refresh(); onDone() },
    onError: (e) => {
      const x = splitErrors(e, order, 'Could not set it up')
      setErrors(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      const k = order.find((f) => x.fields[f])
      if (k) focusLater(idOf(k))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ name, location_id: site }, {
      name: { required: true, min: 3, max: 100, requiredText: 'Name the award' },
      location_id: { required: true, requiredText: 'Choose the site' },
    })
    if (!/^\d{4}-\d{2}$/.test(period)) errs.period = 'Choose the month'
    else if (period < monthFrom(-1) || period > monthFrom(1)) errs.period = 'Last month, this month or next month'
    if (Object.keys(errs).length) { setErrors(errs); focusLater(idOf(order.find((k) => errs[k]))); return }
    setErrors({})
    setFormErr('')
    save.mutate()
  }
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate data-testid="aw-new" aria-label="Set up an award">
      <h2 className="font-semibold text-slate-900 flex items-center gap-2"><Plus size={16} className="text-brand-600" aria-hidden="true" /> Set Up an Award</h2>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label htmlFor={idOf('name')} className="label label-req">Award</label>
          <input id={idOf('name')} className="input min-h-11" maxLength={100} dir="auto" value={name} onChange={(e) => { setName(e.target.value); setErrors((x) => ({ ...x, name: undefined })) }}
            data-testid="aw-new-name" {...errProps(idOf('name'), errors.name)} />
          <FieldError id={`${idOf('name')}-error`} text={errors.name} />
        </div>
        <div>
          <label htmlFor={idOf('location_id')} className="label label-req">Site</label>
          <select id={idOf('location_id')} className="input min-h-11" value={site} onChange={(e) => { setSite(e.target.value); setErrors((x) => ({ ...x, location_id: undefined })) }}
            data-testid="aw-new-site" {...errProps(idOf('location_id'), errors.location_id)}>
            <option value="">Choose…</option>
            {(meta.data?.locations || []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
          <FieldError id={`${idOf('location_id')}-error`} text={errors.location_id} />
        </div>
        <div>
          <label htmlFor={idOf('period')} className="label label-req">Month</label>
          <input id={idOf('period')} type="month" className="input min-h-11" value={period} min={monthFrom(-1)} max={monthFrom(1)}
            onChange={(e) => { setPeriod(e.target.value); setErrors((x) => ({ ...x, period: undefined })) }}
            data-testid="aw-new-period" {...errProps(idOf('period'), errors.period)} />
          <FieldError id={`${idOf('period')}-error`} text={errors.period} />
          {!errors.period && <p className="text-xs text-slate-500 mt-1">Last month, this month or next month.</p>}
        </div>
      </div>
      <FormError text={formErr} />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending}
          onClick={() => { if (confirmDiscard(name !== 'Employee of the month' || !!site || period !== thisMonth())) onDone() }}><X size={15} aria-hidden="true" /> Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={save.isPending} data-testid="aw-new-save">
          {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Plus size={15} aria-hidden="true" />} {save.isPending ? 'Saving…' : 'Open for Nominations'}
        </button>
      </div>
    </form>
  )
}

function Nominate({ award }) {
  const refresh = useRefresh()
  const people = useQuery({ queryKey: ['awards', 'eligible', award.id], queryFn: () => api.get(`/api/awards/${award.id}/eligible`).then((r) => r.data) })
  const [who, setWho] = useState('')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState({})
  const [formErr, setFormErr] = useState('')
  const order = ['nominee_id', 'reason']
  const idOf = (k) => `aw-${award.id}-${k}`
  const send = useMutation({
    mutationFn: () => api.post(`/api/awards/${award.id}/nominations`, { nominee_id: who ? Number(who) : null, reason: reason.trim() }).then((r) => r.data),
    onSuccess: () => { toast.success('Nominated: HR will choose the winner'); setWho(''); setReason(''); refresh() },
    onError: (e) => {
      const x = splitErrors(e, order, 'Could not nominate')
      setErrors(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
      const k = order.find((f) => x.fields[f])
      if (k) focusLater(idOf(k))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ nominee_id: who, reason }, {
      nominee_id: { required: true, requiredText: 'Choose who you nominate' },
      reason: { required: true, min: 10, max: 1000, requiredText: 'Say what they did, in a sentence or two' },
    })
    if (Object.keys(errs).length) { setErrors(errs); focusLater(idOf(order.find((k) => errs[k]))); return }
    setErrors({})
    setFormErr('')
    send.mutate()
  }
  return (
    <form className="rounded-lg border border-slate-200 p-3 space-y-3" onSubmit={submit} noValidate data-testid={`aw-nominate-${award.id}`}>
      <h3 className="text-sm font-semibold text-slate-900">Nominate Someone from Your Team</h3>
      <div>
        <label htmlFor={idOf('nominee_id')} className="label label-req">Who</label>
        <select id={idOf('nominee_id')} className="input min-h-11" value={who} onChange={(e) => { setWho(e.target.value); setErrors((x) => ({ ...x, nominee_id: undefined })) }}
          data-testid={`aw-nominee-${award.id}`} {...errProps(idOf('nominee_id'), errors.nominee_id)}>
          <option value="">{people.isLoading ? 'Loading…' : 'Choose…'}</option>
          {(people.data || []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.designation ? ` · ${p.designation}` : ''}</option>)}
        </select>
        <FieldError id={`${idOf('nominee_id')}-error`} text={errors.nominee_id} />
      </div>
      <div>
        <label htmlFor={idOf('reason')} className="label label-req">Why they deserve it</label>
        <textarea id={idOf('reason')} className="input" rows={3} maxLength={1000} dir="auto" value={reason} onChange={(e) => { setReason(e.target.value); setErrors((x) => ({ ...x, reason: undefined })) }}
          placeholder="e.g. Fixed the press during the night shift and kept line 3 running" data-testid={`aw-reason-${award.id}`}
          {...errProps(idOf('reason'), errors.reason)} />
        <FieldError id={`${idOf('reason')}-error`} text={errors.reason} />
      </div>
      <FormError text={formErr} />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={send.isPending} data-testid={`aw-send-${award.id}`}>
        {send.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {send.isPending ? 'Sending…' : 'Nominate'}
      </button>
    </form>
  )
}

function Nomination({ n, award, hr, me }) {
  const refresh = useRefresh()
  const [citation, setCitation] = useState('')
  const [picking, setPicking] = useState(false)
  const [citeErr, setCiteErr] = useState('')
  const pick = useMutation({
    mutationFn: () => api.post(`/api/awards/${award.id}/winner`, { nominee_id: n.nominee.id, citation: citation.trim() || null }).then((r) => r.data),
    onSuccess: (a) => {
      toast.success(`${a.winner?.name} is ${a.name}: posted to the feed${a.document_id ? ', certificate in their documents' : ''}`)
      refresh()
    },
    onError: (e) => { const x = splitErrors(e, ['citation'], 'Could not choose the winner'); setCiteErr(x.fields.citation || ''); toast.error(x.toast) },
  })
  const withdraw = useMutation({
    mutationFn: () => api.delete(`/api/awards/nominations/${n.id}`),
    onSuccess: () => { toast.success('Nomination withdrawn'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not withdraw it').toast),
  })
  const cid = `aw-citation-${n.id}`
  return (
    <li className="rounded-lg bg-slate-50 p-3 space-y-2" data-testid={`aw-nom-${n.id}`}>
      <div className="flex items-start gap-2">
        <Avatar name={n.nominee?.name} id={n.nominee?.id} photo={n.nominee?.photo} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-slate-900">{n.nominee?.name}</p>
          <p className="text-xs text-slate-500">{[n.nominee_designation, n.nominee_department].filter(Boolean).join(' · ')}
            {n.nominated_by && <> · nominated by {n.nominated_by.id === me ? 'you' : n.nominated_by.name}</>}</p>
        </div>
      </div>
      <p className="text-sm text-slate-800 whitespace-pre-line break-words" dir="auto">{n.reason}</p>
      <div className="flex flex-wrap gap-2">
        {award.status === 'open' && n.nominated_by?.id === me && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs text-red-700" disabled={withdraw.isPending}
            onClick={() => withdraw.mutate()} data-testid={`aw-withdraw-${n.id}`}><Trash2 size={14} aria-hidden="true" /> Withdraw</button>
        )}
        {hr && award.can_decide && !picking && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 px-3 py-1.5 text-xs" onClick={() => { setPicking(true); focusLater(cid) }}
            data-testid={`aw-pick-${n.id}`}><Medal size={14} aria-hidden="true" /> Choose as Winner</button>
        )}
      </div>
      {picking && (
        <form className="space-y-2" noValidate onSubmit={(e) => {
          e.preventDefault()
          const m = checkField(citation, { max: 1000 })
          setCiteErr(m)
          if (m) { focusLater(cid); return }
          pick.mutate()
        }}>
          <label htmlFor={cid} className="label">Why they won <span className="text-slate-400 font-normal">(optional: the nomination's words are used)</span></label>
          <textarea id={cid} className="input" rows={2} maxLength={1000} dir="auto" value={citation} onChange={(e) => { setCitation(e.target.value); setCiteErr('') }}
            {...errProps(cid, citeErr)} />
          <FieldError id={`${cid}-error`} text={citeErr} />
          <div className="flex flex-col-reverse sm:flex-row gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setPicking(false)}><X size={14} aria-hidden="true" /> Cancel</button>
            <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={pick.isPending} data-testid={`aw-confirm-${n.id}`}>
              {pick.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Trophy size={14} aria-hidden="true" />} {n.nominee?.name} wins
            </button>
          </div>
        </form>
      )}
    </li>
  )
}

function AwardCard({ a, hr, me }) {
  const refresh = useRefresh()
  const cancel = useMutation({
    mutationFn: () => api.post(`/api/awards/${a.id}/cancel`).then((r) => r.data),
    onSuccess: () => { toast.success('Award cancelled'); refresh() },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not cancel it').toast),
  })
  return (
    <li className="card p-4 space-y-3" data-testid={`aw-${a.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="font-semibold text-slate-900 flex items-center gap-2 break-words"><Trophy size={16} className="text-yellow-600 shrink-0" aria-hidden="true" /> {a.name}</h2>
          <p className="text-xs text-slate-500">{a.location?.name || 'All sites'} · {a.period_label}</p>
        </div>
        <StatusBadge status={a.status} testid={`aw-status-${a.id}`} />
      </div>
      {a.status === 'decided' && a.winner && (
        <div className="rounded-lg bg-yellow-50 p-3 space-y-1" data-testid={`aw-winner-${a.id}`}>
          <p className="text-sm font-semibold text-yellow-900 flex items-center gap-1.5"><Medal size={15} aria-hidden="true" /> {a.winner.name}</p>
          {a.citation && <p className="text-sm text-yellow-900/90 whitespace-pre-line break-words" dir="auto">{a.citation}</p>}
          <div className="flex flex-wrap gap-3 pt-1">
            {a.post_id && <Link to={`/feed?post=${a.post_id}`} className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0"><Newspaper size={14} aria-hidden="true" /> In the Feed</Link>}
            {a.document_id && a.winner.id === me && <Link to="/my-documents" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline min-h-11 sm:min-h-0"><FileText size={14} aria-hidden="true" /> My Certificate</Link>}
            {hr && a.decided_at && <span className="text-xs text-slate-500 self-center">Decided {fmtDay(a.decided_at)}</span>}
          </div>
        </div>
      )}
      {a.can_nominate && <Nominate award={a} />}
      {(a.nominations || []).length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">{hr ? `Nominations (${a.nomination_count ?? a.nominations.length})` : 'Your Nominations'}</h3>
          <ul className="space-y-2">{a.nominations.map((n) => <Nomination key={n.id} n={n} award={a} hr={hr} me={me} />)}</ul>
        </div>
      )}
      {hr && a.status === 'open' && !(a.nominations || []).length && <p className="text-sm text-slate-500">No nominations yet. Managers at this site have it in their Inbox.</p>}
      {hr && a.status === 'open' && (
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-red-700" onClick={() => cancel.mutate()} disabled={cancel.isPending} data-testid={`aw-cancel-${a.id}`}>
          <Ban size={14} aria-hidden="true" /> Cancel This Award
        </button>
      )}
    </li>
  )
}

export default function Awards() {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const [adding, setAdding] = useState(false)
  const q = useQuery({ queryKey: ['awards'], queryFn: () => api.get('/api/awards').then((r) => r.data) })
  return (
    <div className="space-y-4 max-w-3xl" data-testid="awards-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><Trophy size={22} className="text-brand-600" aria-hidden="true" /> Awards</h1>
          <p className="text-sm text-slate-500 mt-0.5">{hr ? 'Set up an award for a site and a month; managers nominate, you choose the winner.'
            : 'Managers nominate their team; HR chooses the winner, who gets a certificate.'}</p>
        </div>
        {hr && !adding && (
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setAdding(true)} data-testid="aw-add">
            <Plus size={15} aria-hidden="true" /> Set Up an Award
          </button>
        )}
      </div>
      {adding && <NewAward onDone={() => setAdding(false)} />}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the awards" testId="aw-error" />
      ) : !q.data.length ? (
        <div className="card"><EmptyState icon={Trophy} title="No Awards Yet" testid="aw-empty"
          text={hr ? 'Set up an award for a site and a month; managers then nominate.' : 'When HR sets up an award, it shows here.'}
          action={hr && !adding ? <button type="button" className="btn-primary" onClick={() => setAdding(true)}><Plus size={15} aria-hidden="true" /> Set Up an Award</button> : null} /></div>
      ) : (
        <ul className="space-y-3" data-testid="aw-list">{q.data.map((a) => <AwardCard key={a.id} a={a} hr={hr} me={user?.id} />)}</ul>
      )}
    </div>
  )
}
