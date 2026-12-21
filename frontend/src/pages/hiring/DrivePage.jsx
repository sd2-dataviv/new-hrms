import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Loader2, Pencil, Plus, ScanLine, Ticket, ExternalLink, ClipboardList, Search, Trash2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../../services/validate'
import { Modal } from '../../components/salaryCommon'
import { fmtDay, fmtWhen } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Badge, Field, StatusBadge, cap, useDebounced } from '../../components/hiringCommon'
import { DriveBadge, DriveDialog } from './Drives'
import { req } from './interviewCommon'
import { LANGS } from '../../i18n/langs'

const TOKEN_STATUS = { issued: ['Issued', 'slate'], checked_in: ['Checked in', 'blue'], tested: ['Tested', 'amber'], done: ['Done', 'green'], no_show: ['No-show', 'red'] }
const tokenPath = (code) => `/interview/token/${encodeURIComponent(code)}`
// A scanner types the QR's text: the whole link or the bare code
const codeOf = (text) => {
  const s = String(text || '').trim().split(/[?#]/)[0]
  return s.includes('/') ? decodeURIComponent(s.split('/').filter(Boolean).pop() || '') : s
}
const marksText = (m) => Object.entries(m || {}).map(([k, v]) => `${k}: ${v}`).join(' · ')

function CheckIn({ driveId, disabled }) {
  const qc = useQueryClient()
  const ref = useRef(null)
  const [code, setCode] = useState('')
  const [last, setLast] = useState(null)
  const [err, setErr] = useState('')
  const go = useMutation({
    mutationFn: (c) => api.post(`/api/recruit/interviews/drives/${driveId}/checkin`, { code: c }).then((r) => r.data),
    onSuccess: (t) => {
      qc.invalidateQueries({ queryKey: ['hiring', 'drive', driveId] })
      setLast(t); setErr(''); setCode('')
      if (t.already) toast(`Token ${t.number}: already ${TOKEN_STATUS[t.status]?.[0].toLowerCase() || t.status}`); else toast.success(`Token ${t.number} checked in`)
      ref.current?.focus()
    },
    onError: (e) => { const x = splitErrors(e, [], 'Could not check in'); setErr(x.toast); setLast(null); setCode(''); ref.current?.focus() },
  })
  // CheckinIn: 4 to 64 characters
  const submit = (e) => {
    e.preventDefault()
    const c = codeOf(code)
    if (c.length < 4) setErr('Type or scan the token code')
    else if (c.length > 64) setErr('A token code is at most 64 characters')
    else go.mutate(c)
  }
  return (
    <form className="card p-4 space-y-2" noValidate onSubmit={submit} aria-labelledby="ci-h" data-testid="drive-checkin">
      <h3 id="ci-h" className="text-sm font-semibold text-slate-900 flex items-center gap-2"><ScanLine size={16} aria-hidden="true" /> Gate Check-in</h3>
      <div className="flex flex-wrap gap-2">
        <label className="sr-only" htmlFor="ci-code">Token code</label>
        <input id="ci-code" ref={ref} className="input font-mono flex-1 min-w-[12rem]" autoFocus autoComplete="off" spellCheck={false} placeholder="Scan the QR or type the code, then Enter"
          value={code} onChange={(e) => { setCode(e.target.value); setErr('') }} disabled={disabled} data-testid="drive-checkin-code" {...invalidProps('ci-code', err)} />
        <button type="submit" className="btn-primary" disabled={disabled || go.isPending || !code.trim()} data-testid="drive-checkin-go">{go.isPending && <Loader2 size={15} className="animate-spin" />} Check In</button>
      </div>
      {err && <p id="ci-code-error" className="field-error" role="alert" data-testid="drive-checkin-error">{err}</p>}
      {last && (
        <p className="text-sm rounded-md bg-emerald-50 text-emerald-800 px-3 py-2 [overflow-wrap:anywhere]" role="status" data-testid="drive-checkin-result">
          <b className="text-lg tabular-nums me-2">#{last.number}</b> {last.name || '—'}{last.vacancy ? ` · ${last.vacancy}` : ''} · {last.already ? `already ${TOKEN_STATUS[last.status]?.[0].toLowerCase() || last.status}` : 'checked in'}
        </p>
      )}
      {disabled && <p className="text-xs text-slate-500">This drive is closed.</p>}
    </form>
  )
}

function IssueDialog({ drive, vacancies, onClose }) {
  const qc = useQueryClient()
  const [way, setWay] = useState('applicant')
  const [q, setQ] = useState('')
  const [pick, setPick] = useState(null)
  const [v, setV] = useState({ name: '', phone: '', language: 'en', consent: false, vacancy_id: vacancies.length === 1 ? String(vacancies[0].id) : '', notify: true })
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const [made, setMade] = useState(null)
  const words = useDebounced(q.trim())
  const found = useQuery({
    queryKey: ['hiring', 'applicants', { q: words, limit: 20 }],
    queryFn: () => api.get('/api/recruit/applicants', { params: { q: words, limit: 20 } }).then((r) => r.data),
    enabled: way === 'applicant' && words.length >= 2,
  })
  const set = (k) => (e) => { const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV((x) => ({ ...x, [k]: val })); setErrs((x) => ({ ...x, [k]: '' })); setErr('') }
  const close = () => (made || confirmDiscard(!!(q.trim() || pick || v.name.trim() || v.phone.trim()))) && onClose()
  // TokenIn: a picked applicant, or name 2-120 + phone 6-20 + consent
  const submit = (e) => {
    e.preventDefault()
    const es = way === 'applicant'
      ? (pick ? {} : { applicant_id: 'Pick the applicant (or give a new walk-in token)' })
      : checkForm(v, { name: { required: true, label: 'Name', min: 2, max: 120 }, phone: { required: true, label: 'Phone', min: 6, max: 20, pattern: 'phone' } })
    if (way === 'new' && !v.consent) es.consent = 'The person must agree to us keeping their details'
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    give.mutate()
  }
  const give = useMutation({
    mutationFn: () => api.post(`/api/recruit/interviews/drives/${drive.id}/tokens`, {
      ...(way === 'applicant' ? { applicant_id: pick?.id } : { name: v.name.trim(), phone: v.phone.trim(), language: v.language, consent: v.consent }),
      vacancy_id: v.vacancy_id ? Number(v.vacancy_id) : null, notify: v.notify,
    }).then((r) => r.data),
    onSuccess: (t) => { qc.invalidateQueries({ queryKey: ['hiring', 'drive', drive.id] }); qc.invalidateQueries({ queryKey: ['hiring', 'drives'] }); toast.success(`Token ${t.number} for ${t.name}`); setMade(t) },
    onError: (e) => { const x = splitErrors(e, ['name', 'phone', 'consent', 'vacancy_id', 'applicant_id'], 'Could not give a token'); setErrs(x.fields); setErr(x.text); if (x.text) toast.error(x.toast); focusFirstError() },
  })
  return (
    <Modal title={`Give a Token: ${drive.title}`} titleId="issue-title" onClose={close} testid="token-dialog">
      {made ? (
        <div className="space-y-3 text-center" data-testid="token-made">
          <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">Token for {made.name}</p>
          <p className="text-5xl font-bold tabular-nums text-brand-700">#{made.number}</p>
          <p className="text-xs text-slate-500">Code <span className="font-mono break-all" dir="ltr">{made.code}</span></p>
          <div className="flex flex-wrap justify-center gap-2">
            <a href={tokenPath(made.code)} target="_blank" rel="noopener noreferrer" className="btn-secondary"><ExternalLink size={15} /> Token Page</a>
            <button type="button" className="btn-secondary" onClick={() => { setMade(null); setPick(null); setQ(''); setV((x) => ({ ...x, name: '', phone: '', consent: false })) }}>Another</button>
            <button type="button" className="btn-primary" onClick={onClose}>Done</button>
          </div>
        </div>
      ) : (
        <form className="space-y-3" noValidate onSubmit={submit}>
          <fieldset>
            <legend className="label">Who</legend>
            <div className="flex flex-wrap gap-2">
              {[['applicant', 'An applicant on file'], ['new', 'A new walk-in']].map(([k, l]) => (
                <label key={k} className={`flex items-center gap-2 rounded-md border px-3 min-h-10 text-sm cursor-pointer ${way === k ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                  <input type="radio" name="token-way" value={k} checked={way === k} onChange={() => { setWay(k); setErr(''); setErrs({}) }} data-testid={`token-way-${k}`} /> {l}
                </label>
              ))}
            </div>
          </fieldset>
          {way === 'applicant' ? (
            <div className="space-y-2">
              <Field id="tk-q" label={req('Find the applicant')} hint="name, phone or e-mail" error={errs.applicant_id}>
                <div className="relative">
                  <Search size={15} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
                  <input id="tk-q" className="input ps-9" value={q} onChange={(e) => { setQ(e.target.value); setPick(null) }} data-testid="token-search" {...invalidProps('tk-q', errs.applicant_id)} />
                </div>
              </Field>
              {words.length >= 2 && (found.isLoading ? <p className="text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Searching…</p> : (
                <fieldset>
                  <legend className="sr-only">Applicants found</legend>
                  {(found.data?.items || []).length === 0 ? <p className="text-sm text-slate-500">Nobody found: give a new walk-in token instead.</p> : (
                    <ul className="relative max-h-52 overflow-y-auto scroll-thin space-y-1">
                      {found.data.items.map((a) => (
                        <li key={a.id}>
                          <label className={`flex items-center gap-2 rounded-md border px-2.5 min-h-10 text-sm cursor-pointer ${pick?.id === a.id ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                            <input type="radio" name="token-applicant" checked={pick?.id === a.id} onChange={() => { setPick(a); setErrs((x) => ({ ...x, applicant_id: '' })) }} data-testid="token-applicant" />
                            <span className="font-medium min-w-0 [overflow-wrap:anywhere]">{a.name}</span> <span className="text-xs text-slate-500" dir="ltr">{a.phone}</span>{a.city && <span className="text-xs text-slate-500">· {a.city}</span>}
                          </label>
                        </li>
                      ))}
                    </ul>
                  )}
                </fieldset>
              ))}
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              <Field id="tk-name" label={req('Name')} error={errs.name}><input id="tk-name" className="input" minLength={2} maxLength={120} autoComplete="off" value={v.name} onChange={set('name')} data-testid="token-name" {...invalidProps('tk-name', errs.name)} /></Field>
              <Field id="tk-phone" label={req('Phone')} error={errs.phone}><input id="tk-phone" type="tel" inputMode="tel" className="input" dir="ltr" minLength={6} maxLength={20} autoComplete="off" value={v.phone} onChange={set('phone')} data-testid="token-phone" {...invalidProps('tk-phone', errs.phone)} /></Field>
              <Field id="tk-lang" label="Language for messages">
                <select id="tk-lang" className="input" value={v.language} onChange={set('language')}>
                  {LANGS.map((l) => <option key={l.code} value={l.code}>{l.english}</option>)}
                </select>
              </Field>
              <div className="sm:col-span-2">
                <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5" checked={v.consent} onChange={set('consent')} data-testid="token-consent" {...invalidProps('tk-consent', errs.consent)} />
                  <span className="label-req">They agree that we keep their details for this hiring</span></label>
                {errs.consent && <p id="tk-consent-error" className="field-error" role="alert">{errs.consent}</p>}
              </div>
            </div>
          )}
          <Field id="tk-vac" label="For the job" hint={vacancies.length > 1 ? 'optional' : undefined} error={errs.vacancy_id}>
            <select id="tk-vac" className="input" value={v.vacancy_id} onChange={set('vacancy_id')} data-testid="token-vacancy" {...invalidProps('tk-vac', errs.vacancy_id)}>
              <option value="">Not yet</option>
              {vacancies.map((x) => <option key={x.id} value={x.id}>{x.title} ({x.code})</option>)}
            </select>
          </Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.notify} onChange={set('notify')} /> Send them the token by WhatsApp / SMS</label>
          <FormError text={err} />
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={give.isPending} data-testid="token-save">{give.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : <><Ticket size={15} /> Give the Token</>}</button>
          </div>
        </form>
      )}
    </Modal>
  )
}

function MarksDialog({ token, onClose }) {
  const qc = useQueryClient()
  const start = Object.entries(token.test_marks || {})
  const [rows, setRows] = useState(start.length ? start.map(([k, val]) => ({ k, val: String(val ?? '') })) : [{ k: 'Trade test', val: '' }])
  const [err, setErr] = useState('')
  const [errs, setErrs] = useState({})
  const [dirty, setDirty] = useState(false)
  const upd = (i, patch) => { setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x))); setDirty(true); setErrs((x) => ({ ...x, [i]: '' })); setErr('') }
  const close = () => confirmDiscard(dirty) && onClose()
  // Numbers 0 to 1000 (services/recruit_interviews.update_token)
  const submit = (e) => {
    e.preventDefault()
    const es = {}
    rows.forEach((r, i) => {
      const n = r.val.trim() !== '' && !Number.isNaN(Number(r.val)) ? Number(r.val) : null
      if (r.k.trim() && n !== null && (n < 0 || n > 1000)) es[i] = 'Marks are 0 to 1000 (or a word)'
    })
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const save = useMutation({
    mutationFn: () => {
      const marks = {}
      for (const r of rows) if (r.k.trim()) marks[r.k.trim()] = r.val.trim() !== '' && !Number.isNaN(Number(r.val)) ? Number(r.val) : r.val.trim()
      return api.put(`/api/recruit/interviews/drive-tokens/${token.id}`, { test_marks: marks }).then((r) => r.data)
    },
    onSuccess: (t) => { qc.invalidateQueries({ queryKey: ['hiring', 'drive', token.drive_id] }); toast.success(`Marks saved for #${t.number}`); onClose() },
    onError: (e) => { const x = splitErrors(e, [], 'Could not save the marks'); setErr(x.toast); toast.error(x.toast) },
  })
  return (
    <Modal title={`Trade-test Marks: #${token.number} ${token.name || ''}`} titleId="marks-title" onClose={close} testid="marks-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-xs text-slate-500">One line per test or part. Numbers 0 to 1000, or a word (e.g. pass).</p>
        <ul className="space-y-2">
          {rows.map((r, i) => (
            <li key={i} className="flex flex-wrap items-end gap-2" data-testid={`marks-row-${i}`}>
              <div className="flex-1 min-w-[8rem]"><label className="label" htmlFor={`mk-k-${i}`}>Test</label><input id={`mk-k-${i}`} className="input" maxLength={60} value={r.k} onChange={(e) => upd(i, { k: e.target.value })} /></div>
              <div className="w-28"><label className="label" htmlFor={`mk-v-${i}`}>Marks</label><input id={`mk-v-${i}`} className="input tabular-nums" maxLength={40} value={r.val} onChange={(e) => upd(i, { val: e.target.value })} data-testid={`marks-value-${i}`} {...invalidProps(`mk-v-${i}`, errs[i])} /></div>
              <button type="button" className="p-2 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50 min-h-10 min-w-10 inline-flex items-center justify-center" onClick={() => { setRows((x) => x.filter((_, j) => j !== i)); setErrs({}); setDirty(true) }} aria-label={`Remove ${r.k || `line ${i + 1}`}`}><Trash2 size={15} /></button>
              {errs[i] && <p id={`mk-v-${i}-error`} className="field-error w-full" role="alert">{errs[i]}</p>}
            </li>
          ))}
        </ul>
        {rows.length < 20 && <button type="button" className="btn-secondary text-sm" onClick={() => setRows((x) => [...x, { k: '', val: '' }])}><Plus size={14} /> Add a Line</button>}
        <FormError text={err} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="marks-save">{save.isPending ? <><Loader2 size={15} className="animate-spin" /> Saving…</> : 'Save Marks'}</button>
        </div>
      </form>
    </Modal>
  )
}

function TokenStatus({ token }) {
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: (status) => api.put(`/api/recruit/interviews/drive-tokens/${token.id}`, { status }).then((r) => r.data),
    onSuccess: (t) => { qc.invalidateQueries({ queryKey: ['hiring', 'drive', token.drive_id] }); toast.success(`#${t.number}: ${TOKEN_STATUS[t.status]?.[0] || t.status}`) },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change it').toast),
  })
  return (
    <>
      <label className="sr-only" htmlFor={`tok-st-${token.id}`}>Status of token {token.number}</label>
      <select id={`tok-st-${token.id}`} className="input py-1 text-xs w-auto" value={token.status} onChange={(e) => save.mutate(e.target.value)} disabled={save.isPending} data-testid="token-status">
        {Object.entries(TOKEN_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
      </select>
    </>
  )
}

export default function DrivePage() {
  const { id } = useParams()
  const did = Number(id)
  const [editing, setEditing] = useState(false)
  const [issuing, setIssuing] = useState(false)
  const [marks, setMarks] = useState(null)
  const [show, setShow] = useState('')
  const q = useQuery({
    queryKey: ['hiring', 'drive', did, 'queue'],
    queryFn: () => api.get(`/api/recruit/interviews/drives/${did}/queue`).then((r) => r.data),
    refetchInterval: 15_000,
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const { drive: d, items, waiting, next } = q.data
  const closed = ['done', 'cancelled'].includes(d.status)
  const driveVacs = d.vacancies || []
  const rows = show ? items.filter((t) => t.status === show) : items
  return (
    <div className="space-y-4" data-testid="drive-page">
      <div className="card p-4 flex flex-wrap items-start gap-3">
        <Link to="/hiring/drives" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-10 min-w-10 inline-flex items-center justify-center" aria-label="Back to drives"><ArrowLeft size={18} /></Link>
        <div className="flex-1 min-w-0 space-y-1">
          <h2 className="text-lg font-semibold text-slate-900 break-words">{d.title}</h2>
          <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">{fmtDay(d.day)} · <span dir="ltr">{d.starts}–{d.ends}</span> ({d.timezone || 'site time'}) · {d.location || '—'}{d.venue ? ` · ${d.venue}` : ''}</p>
          <div className="flex flex-wrap gap-1.5">
            <DriveBadge status={d.status} testid="drive-status-badge" />
            <Badge>{d.tokens} / {d.capacity} tokens</Badge>
            {Object.entries(d.counts || {}).filter(([, n]) => n).map(([k, n]) => <Badge key={k} tone={TOKEN_STATUS[k]?.[1]}>{TOKEN_STATUS[k]?.[0] || cap(k)}: {n}</Badge>)}
            {driveVacs.map((x) => <Badge key={x.id} tone="brand">{x.title}</Badge>)}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary" onClick={() => setEditing(true)} data-testid="drive-page-edit"><Pencil size={15} /> Edit</button>
          {!closed && <button type="button" className="btn-primary" onClick={() => setIssuing(true)} data-testid="drive-issue"><Ticket size={15} /> Give a Token</button>}
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-[2fr_1fr] items-start">
        <CheckIn driveId={did} disabled={closed} />
        <div className="card p-4 text-center" aria-live="polite" data-testid="drive-next">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide">Next in the Queue</p>
          <p className="text-4xl font-bold tabular-nums text-brand-700">{next ? `#${next}` : '—'}</p>
          <p className="text-sm text-slate-600">{waiting} waiting</p>
        </div>
      </div>
      <section className="card overflow-hidden" aria-labelledby="queue-h" data-testid="drive-queue">
        <div className="p-4 flex flex-wrap items-end gap-3">
          <h3 id="queue-h" className="text-sm font-semibold text-slate-900 me-auto flex items-center gap-2"><ClipboardList size={16} aria-hidden="true" /> Queue ({items.length})</h3>
          <div>
            <label className="label" htmlFor="queue-show">Show</label>
            <select id="queue-show" className="input" value={show} onChange={(e) => setShow(e.target.value)} data-testid="drive-queue-filter">
              <option value="">Everyone</option>
              {Object.entries(TOKEN_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
        </div>
        {rows.length === 0 ? <EmptyState compact icon={Ticket} title={show ? 'No Tokens with This Status' : 'No Tokens Yet'} text={show ? 'Pick another status to see more.' : closed ? 'This drive gave no tokens.' : 'Give a token to each walk-in at the gate; the queue shows here.'} /> : (
          <div className="overflow-x-auto border-t border-slate-100">
            <table className="w-full text-sm min-w-[860px]">
              <thead className="table-head"><tr>
                {['Token', 'Name', 'Job', 'Status', `Checked in${d.timezone ? ` (${d.timezone})` : ''}`, 'Trade test', ''].map((h, i) => <th key={i} scope="col" className="px-4 py-2.5 text-start font-medium">{h}</th>)}
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((t) => (
                  <tr key={t.id} className={t.number === next ? 'bg-brand-50/50' : ''} data-testid="drive-token-row">
                    <td className="px-4 py-2 font-semibold tabular-nums">#{t.number}</td>
                    <td className="px-4 py-2 max-w-[14rem] [overflow-wrap:anywhere]">
                      {t.applicant_id ? <Link to={`/hiring/applicants/${t.applicant_id}${t.application_id ? `?application=${t.application_id}` : ''}`} className="font-medium text-slate-900 hover:text-brand-700">{t.name || '—'}</Link> : (t.name || '—')}
                    </td>
                    <td className="px-4 py-2 text-slate-600">{t.vacancy || '—'}{t.stage && <span className="ms-1"><StatusBadge status={t.stage} /></span>}</td>
                    <td className="px-4 py-2"><TokenStatus token={t} /></td>
                    <td className="px-4 py-2 text-slate-600 whitespace-nowrap">{t.checked_in_label || (t.checked_in_at ? fmtWhen(t.checked_in_at) : '—')}</td>
                    <td className="px-4 py-2 text-xs text-slate-700 max-w-[14rem]">{marksText(t.test_marks) || <span className="text-slate-400">—</span>}</td>
                    <td className="px-4 py-2 text-end whitespace-nowrap">
                      <button type="button" className="btn-secondary text-xs py-1" onClick={() => setMarks(t)} aria-label={`Marks for token ${t.number}`} data-testid="drive-token-marks">Marks…</button>
                      <a href={tokenPath(t.code)} target="_blank" rel="noopener noreferrer" className="ms-1 p-2 rounded-md text-slate-500 hover:bg-slate-100 inline-flex items-center justify-center min-h-9 min-w-9 align-middle"
                        aria-label={`Token page for ${t.number} (opens in a new tab)`} data-testid="drive-token-link"><ExternalLink size={14} /></a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {editing && <DriveDialog drive={d} onClose={() => setEditing(false)} />}
      {issuing && <IssueDialog drive={d} vacancies={driveVacs} onClose={() => setIssuing(false)} />}
      {marks && <MarksDialog token={marks} onClose={() => setMarks(null)} />}
    </div>
  )
}
