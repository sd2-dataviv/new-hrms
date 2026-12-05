import { Fragment, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Headset, ListChecks, BookOpen, Tags, Settings2, ShieldCheck, BarChart3, Plus, Pencil, Trash2, Loader2, Save, X, CheckCircle2, LifeBuoy,
  UserPlus, UserMinus, Eye, ThumbsUp, ThumbsDown,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'
import { FieldError, errProps, fmtDay, usePeople, personText, todayIso } from '../components/journeyCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import {
  useHelpCategories, useQueueProbe, TicketCard, sortQueue, breached, isActive, CategoryIcon, ICON_CHOICES, DAY_NAMES,
} from '../components/helpCommon'

/* Phase 14 B: the helpdesk team's page, /helpdesk.
 *   Queue        everyone on the team (HR, managers, category owners, the grievance committee): the tickets
 *                they can handle, the ones past their time limit first
 *   Articles / Categories / Settings / Committee / Reports    HR only
 * The server decides who sees which ticket (a grievance: only the committee, not HR). */

const focusSoon = (id) => setTimeout(() => document.getElementById(id)?.focus(), 30)

function Empty({ text, sub, testid }) {
  return (
    <div className="card p-8 text-center" data-testid={testid}>
      <CheckCircle2 size={28} className="mx-auto text-emerald-500" aria-hidden="true" />
      <p className="mt-2 font-medium text-slate-900">{text}</p>
      {sub && <p className="text-sm text-slate-500">{sub}</p>}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── queue */

const STATUS_FILTERS = [
  ['open,in_progress,waiting', 'Not solved yet'], ['open', 'Open'], ['in_progress', 'In progress'], ['waiting', 'Waiting for the person'],
  ['resolved', 'Solved'], ['closed', 'Closed'], ['', 'Every status'],
]
const ASSIGNED = [['any', 'Everyone’s'], ['me', 'Assigned to me'], ['unassigned', 'Not assigned']]

function Queue({ cats }) {
  const [assigned, setAssigned] = useState('any')
  const [status, setStatus] = useState(STATUS_FILTERS[0][0])
  const [category, setCategory] = useState('')
  const [breaching, setBreaching] = useState(false)
  const q = useQuery({
    queryKey: ['help-tickets', { scope: 'queue', assigned, status, category, breaching }],
    queryFn: () => api.get('/api/help/tickets', {
      params: { scope: 'queue', assigned, status: status || undefined, category_id: category || undefined, breaching: breaching ? 1 : undefined },
    }).then((r) => r.data),
    placeholderData: (prev) => prev,
    refetchInterval: 60_000,
  })
  const rows = useMemo(() => sortQueue(q.data), [q.data])
  const late = rows.filter((t) => breached(t) && isActive(t)).length
  const filtered = assigned !== 'any' || status !== STATUS_FILTERS[0][0] || category || breaching
  return (
    <div className="space-y-3">
      <div className="card p-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end">
        <div>
          <label htmlFor="hd-assigned" className="label">Whose</label>
          <select id="hd-assigned" className="input min-h-11 sm:min-h-0" value={assigned} onChange={(e) => setAssigned(e.target.value)} data-testid="hd-assigned">
            {ASSIGNED.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="hd-status" className="label">Status</label>
          <select id="hd-status" className="input min-h-11 sm:min-h-0" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="hd-status">
            {STATUS_FILTERS.map(([k, l]) => <option key={k || 'all'} value={k}>{l}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="hd-category" className="label">Kind</label>
          <select id="hd-category" className="input min-h-11 sm:min-h-0" value={category} onChange={(e) => setCategory(e.target.value)} data-testid="hd-category">
            <option value="">Every kind</option>
            {(cats || []).map((c) => <option key={c.id} value={String(c.id)}>{c.name}</option>)}
          </select>
        </div>
        <label className="flex items-center gap-2.5 cursor-pointer min-h-11">
          <input type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600" checked={breaching} onChange={(e) => setBreaching(e.target.checked)}
            data-testid="hd-breaching" />
          <span className="text-sm text-slate-800">Only late or due soon</span>
        </label>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the queue" testId="hd-queue-error" />
      ) : !rows.length ? (
        <Empty text={filtered ? 'No tickets match' : 'Nothing waiting'} sub={filtered ? 'Try other filters.' : 'New tickets show up here and in your Inbox.'} testid="hd-queue-empty" />
      ) : (
        <>
          <p className="text-sm text-slate-600" data-testid="hd-queue-summary">
            {rows.length} ticket{rows.length === 1 ? '' : 's'}
            {late > 0 && <> · <span className="font-semibold text-red-700">{late} past the time limit</span></>}
          </p>
          <ul className={`grid grid-cols-1 lg:grid-cols-2 gap-2 ${q.isFetching ? 'opacity-70' : ''}`} data-testid="hd-queue">
            {rows.map((t) => <TicketCard key={t.id} t={t} team testid={`hd-row-${t.id}`} />)}
          </ul>
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── articles */

function ArticleForm({ article, cats, onClose }) {
  const qc = useQueryClient()
  const full = useQuery({
    queryKey: ['help-article', String(article?.id)],
    queryFn: () => api.get(`/api/help/articles/${article.id}`).then((r) => r.data),
    enabled: !!article?.id, staleTime: Infinity,
  })
  const [f, setF] = useState(article ? null : { title: '', body: '', category_id: '', status: 'draft' })
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => {
    if (full.data && !f) setF({ title: full.data.title, body: full.data.body || '', category_id: full.data.category_id ? String(full.data.category_id) : '', status: full.data.status })
  }, [full.data, f])
  useEffect(() => { if (f) focusSoon('ar-title') }, [!!f])            // eslint-disable-line react-hooks/exhaustive-deps
  const save = useMutation({
    mutationFn: (body) => (article ? api.put(`/api/help/articles/${article.id}`, body) : api.post('/api/help/articles', body)).then((r) => r.data),
    onSuccess: (data) => {
      for (const k of [['help-articles-admin'], ['help-articles'], ['help-article']]) qc.invalidateQueries({ queryKey: k })
      toast.success(data?.status === 'published' ? 'Published: people can find it now' : 'Saved as a draft')
      onClose()
    },
    onError: (e) => {
      const r = splitErrors(e, ['title', 'body', 'status', 'category_id'], 'Could not save the article')
      setErrors(r.fields); setError(r.text); toast.error(r.toast)
      const k = ['title', 'body', 'category_id', 'status'].find((x) => r.fields[x])
      if (k) document.getElementById({ title: 'ar-title', body: 'ar-body', category_id: 'ar-category', status: 'ar-status' }[k])?.focus()
    },
  })
  if (article && !f) {
    return full.isError ? <LoadError error={full.error} onRetry={full.refetch} fallback="Could not load the article" compact /> : <LoadingSpinner size="sm" />
  }
  const set = (k) => (e) => { const v = e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (f.title.trim().length < 3) errs.title = 'A clear title, like a question people ask'
    if (f.body.trim().length < 10) errs.body = 'The answer, in a few lines at least'
    setErrors(errs); setError('')
    if (errs.title) { document.getElementById('ar-title')?.focus(); return }
    if (errs.body) { document.getElementById('ar-body')?.focus(); return }
    save.mutate({ title: f.title.trim(), body: f.body.trim(), category_id: f.category_id ? Number(f.category_id) : null, status: f.status })
  }
  const busy = save.isPending
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate aria-labelledby="ar-form-title" data-testid="ar-form">
      <div className="flex items-start justify-between gap-2">
        <h2 id="ar-form-title" className="section-title mb-0">{article ? 'Edit the article' : 'New article'}</h2>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center" aria-label="Close the article form" onClick={onClose}><X size={16} /></button>
      </div>
      <div>
        <label htmlFor="ar-title" className="label">Title</label>
        <input id="ar-title" className="input min-h-11 sm:min-h-0" maxLength={150} value={f.title} onChange={set('title')} disabled={busy}
          placeholder="e.g. How do I download my payslip?" {...errProps('ar-title', errors.title)} />
        <FieldError id="ar-title-error" text={errors.title} />
      </div>
      <div>
        <label htmlFor="ar-body" className="label">The answer</label>
        <textarea id="ar-body" rows={9} className="input" maxLength={20000} value={f.body} onChange={set('body')} disabled={busy}
          aria-describedby={errors.body ? 'ar-body-error' : 'ar-body-hint'} aria-invalid={errors.body ? true : undefined} />
        <FieldError id="ar-body-error" text={errors.body} />
        <p id="ar-body-hint" className="text-xs text-slate-400 mt-1">Plain text in short lines. Start a line with “- ” for a list.</p>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="ar-category" className="label">Kind <span className="font-normal text-slate-400">(optional)</span></label>
          <select id="ar-category" className="input min-h-11 sm:min-h-0" value={f.category_id} onChange={set('category_id')} disabled={busy} {...errProps('ar-category', errors.category_id)}>
            <option value="">Any</option>
            {(cats || []).filter((c) => !c.confidential).map((c) => <option key={c.id} value={String(c.id)}>{c.name}</option>)}
          </select>
          <FieldError id="ar-category-error" text={errors.category_id} />
        </div>
        <div>
          <label htmlFor="ar-status" className="label">Who sees it</label>
          <select id="ar-status" className="input min-h-11 sm:min-h-0" value={f.status} onChange={set('status')} disabled={busy} {...errProps('ar-status', errors.status)}>
            <option value="draft">Draft: only HR</option>
            <option value="published">Published: everyone</option>
          </select>
          <FieldError id="ar-status-error" text={errors.status} />
        </div>
      </div>
      <FormError text={error} testid="ar-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="ar-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} Save
        </button>
      </div>
    </form>
  )
}

function ArticleRow({ a, cats, onEdit }) {
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState(false)
  const del = useMutation({
    mutationFn: () => api.delete(`/api/help/articles/${a.id}`),
    onSuccess: () => { for (const k of [['help-articles-admin'], ['help-articles']]) qc.invalidateQueries({ queryKey: k }); toast.success('Article deleted') },
    onError: (e) => { setConfirm(false); toast.error(errorText(e, 'Could not delete the article')) },
  })
  const cat = (cats || []).find((c) => c.id === a.category_id)
  return (
    <li className="p-3 space-y-2" data-testid={`ar-row-${a.id}`}>
      <div className="flex flex-col sm:flex-row sm:items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <Link to={`/help/articles/${a.id}`} className="font-medium text-slate-900 hover:text-brand-700 hover:underline break-words">{a.title}</Link>
            <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${a.status === 'published' ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'}`}>
              {a.status === 'published' ? 'Published' : 'Draft'}
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5">
            {cat && <span className="inline-flex items-center gap-1"><CategoryIcon icon={cat.icon} size={11} /> {cat.name}</span>}
            <span className="inline-flex items-center gap-1"><Eye size={11} aria-hidden="true" /> {a.views} view{a.views === 1 ? '' : 's'}</span>
            <span className="inline-flex items-center gap-1"><ThumbsUp size={11} aria-hidden="true" /> {a.helpful} helped</span>
            <span className="inline-flex items-center gap-1"><ThumbsDown size={11} aria-hidden="true" /> {a.not_helpful} didn’t</span>
            {a.updated_at && <span>Updated {fmtDay(a.updated_at)}</span>}
          </p>
        </div>
        {!confirm && (
          <div className="grid grid-cols-2 sm:flex gap-2 shrink-0">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" onClick={() => onEdit(a)} data-testid={`ar-edit-${a.id}`}
              aria-label={`Edit ${a.title}`}><Pencil size={14} aria-hidden="true" /> Edit</button>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm text-red-700" onClick={() => setConfirm(true)} data-testid={`ar-delete-${a.id}`}
              aria-label={`Delete ${a.title}`}><Trash2 size={14} aria-hidden="true" /> Delete</button>
          </div>
        )}
      </div>
      {confirm && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 space-y-2" role="alertdialog" aria-labelledby={`ar-del-q-${a.id}`}>
          <p id={`ar-del-q-${a.id}`} className="text-sm text-red-800">Delete “{a.title}”? People can't find it after this. A draft hides it without deleting.</p>
          <div className="flex flex-col-reverse sm:flex-row gap-2">
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setConfirm(false)} disabled={del.isPending}>Keep it</button>
            <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 border-red-600 min-h-11 sm:min-h-0 justify-center" onClick={() => del.mutate()}
              disabled={del.isPending} data-testid="ar-delete-yes">
              {del.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Trash2 size={15} aria-hidden="true" />} Yes, delete
            </button>
          </div>
        </div>
      )}
    </li>
  )
}

function Articles({ cats }) {
  const [editor, setEditor] = useState(null)          // { article | null, seq }
  const list = useQuery({ queryKey: ['help-articles-admin'], queryFn: () => api.get('/api/help/articles', { params: { all: 1 } }).then((r) => r.data) })
  const rows = list.data || []
  const open = (article) => setEditor((e) => ({ article, seq: (e?.seq || 0) + 1 }))
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500 max-w-2xl">Answers people find when they search, and see while they type a ticket. A good article saves a ticket.</p>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={() => open(null)} data-testid="ar-new">
          <Plus size={15} aria-hidden="true" /> New article
        </button>
      </div>
      {editor && <ArticleForm key={`${editor.article?.id || 'new'}-${editor.seq}`} article={editor.article} cats={cats} onClose={() => setEditor(null)} />}
      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the articles" testId="ar-load-error" />
      ) : !rows.length ? (
        <Empty text="No articles yet" sub="Write the answers to the questions people ask most." testid="ar-empty" />
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="ar-list">
          {rows.map((a) => <ArticleRow key={a.id} a={a} cats={cats} onEdit={open} />)}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── categories */

const toRows = (owners) => Object.entries(owners || {}).map(([site, ids]) => ({ site, ids: [...(ids || [])] }))
function toOwners(rows) {
  const out = {}
  for (const r of rows) if (r.ids.length) out[r.site] = [...new Set([...(out[r.site] || []), ...r.ids])]
  return out
}

function OwnersEditor({ rows, setRows, people, sites, error, disabled }) {
  const byId = useMemo(() => Object.fromEntries((people || []).map((p) => [p.id, p])), [people])
  const upd = (i, patch) => setRows(rows.map((r, k) => (k === i ? { ...r, ...patch } : r)))
  const used = new Set(rows.map((r) => r.site))
  const nextSite = used.has('all') ? String((sites.find((s) => !used.has(String(s.id))) || {}).id || 'all') : 'all'
  return (
    <fieldset className="space-y-2" aria-describedby={error ? 'cf-owners-error' : 'cf-owners-hint'}>
      <legend className="label">Who answers these tickets</legend>
      <p id="cf-owners-hint" className="text-xs text-slate-500">New tickets of this kind go to these people (by the site of the person asking). With nobody here, HR gets them.</p>
      {rows.length === 0 && <p className="text-sm text-slate-600">Nobody yet: HR answers.</p>}
      {rows.map((r, i) => (
        <div key={i} className="rounded-lg border border-slate-200 p-2.5 space-y-2" data-testid={`cf-owner-row-${i}`}>
          <div className="flex flex-col sm:flex-row sm:items-center gap-2">
            <label htmlFor={`cf-owner-site-${i}`} className="sr-only">Site</label>
            <select id={`cf-owner-site-${i}`} className="input min-h-11 sm:min-h-0 sm:w-56" value={r.site} disabled={disabled} onChange={(e) => upd(i, { site: e.target.value })}>
              <option value="all">Every site</option>
              {sites.map((s) => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
            </select>
            <label htmlFor={`cf-owner-add-${i}`} className="sr-only">Add a person</label>
            <select id={`cf-owner-add-${i}`} className="input min-h-11 sm:min-h-0 flex-1" value="" disabled={disabled}
              onChange={(e) => { const id = Number(e.target.value); if (id && !r.ids.includes(id)) upd(i, { ids: [...r.ids, id] }) }}>
              <option value="">Add a person…</option>
              {(people || []).filter((p) => !r.ids.includes(p.id)).map((p) => <option key={p.id} value={p.id}>{personText(p)}</option>)}
            </select>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" disabled={disabled}
              onClick={() => setRows(rows.filter((_, k) => k !== i))} aria-label="Remove this site's owners"><Trash2 size={14} aria-hidden="true" /></button>
          </div>
          {r.ids.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {r.ids.map((id) => (
                <li key={id} className="inline-flex items-center gap-1 rounded-full bg-slate-100 ps-2.5 text-sm text-slate-800 max-w-full">
                  <span className="truncate">{byId[id]?.name || `#${id}`}</span>
                  <button type="button" className="p-1.5 rounded-full hover:bg-slate-200 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center" disabled={disabled}
                    onClick={() => upd(i, { ids: r.ids.filter((x) => x !== id) })} aria-label={`Remove ${byId[id]?.name || 'this person'}`}><X size={12} /></button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" disabled={disabled}
        onClick={() => setRows([...rows, { site: nextSite, ids: [] }])} data-testid="cf-owner-add-row">
        <Plus size={14} aria-hidden="true" /> {rows.length ? 'Owners for another site' : 'Add owners'}
      </button>
      <FieldError id="cf-owners-error" text={error} />
    </fieldset>
  )
}

const CAT_IDS = { name: 'cf-name', description: 'cf-description', response_hours: 'cf-response', resolution_hours: 'cf-resolution', owners: 'cf-owner-add-row', icon: 'cf-icon' }

function CategoryForm({ cat, people, sites, onClose }) {
  const qc = useQueryClient()
  const [f, setF] = useState(() => ({
    name: cat?.name || '', description: cat?.description || '', icon: cat?.icon || 'help',
    response_hours: String(cat?.response_hours ?? 8), resolution_hours: String(cat?.resolution_hours ?? 27),
    is_active: cat ? cat.is_active : true, confidential: cat ? cat.confidential : false,
    hi_name: cat?.i18n?.hi?.name || '', hi_description: cat?.i18n?.hi?.description || '',
    ar_name: cat?.i18n?.ar?.name || '', ar_description: cat?.i18n?.ar?.description || '',
  }))
  const [rows, setRows] = useState(() => toRows(cat?.owners))
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => { focusSoon('cf-name') }, [])
  const save = useMutation({
    mutationFn: (body) => (cat ? api.put(`/api/help/admin/categories/${cat.id}`, body) : api.post('/api/help/admin/categories', body)).then((r) => r.data),
    onSuccess: () => {
      for (const k of [['help-admin-categories'], ['help-categories']]) qc.invalidateQueries({ queryKey: k })
      toast.success(cat ? 'Saved' : 'Category added'); onClose()
    },
    onError: (e) => {
      const r = splitErrors(e, Object.keys(CAT_IDS), 'Could not save the category')
      setErrors(r.fields); setError(r.text); toast.error(r.toast)
      const k = Object.keys(CAT_IDS).find((x) => r.fields[x])
      if (k) document.getElementById(CAT_IDS[k])?.focus()
    },
  })
  const set = (k) => (e) => { const v = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (f.name.trim().length < 2) errs.name = 'A name people understand'
    const resp = Number(f.response_hours)
    const reso = Number(f.resolution_hours)
    if (f.response_hours === '' || !Number.isFinite(resp) || resp < 0.5 || resp > 2000) errs.response_hours = 'Between 0.5 and 2,000 working hours'
    if (f.resolution_hours === '' || !Number.isFinite(reso) || reso < 0.5 || reso > 2000) errs.resolution_hours = 'Between 0.5 and 2,000 working hours'
    else if (!errs.response_hours && reso < resp) errs.resolution_hours = "The solution can't be due before the first reply"
    setErrors(errs); setError('')
    const k = Object.keys(CAT_IDS).find((x) => errs[x])
    if (k) { document.getElementById(CAT_IDS[k])?.focus(); return }
    save.mutate({
      name: f.name.trim(), description: f.description.trim(), icon: f.icon, response_hours: resp, resolution_hours: reso,
      is_active: !!f.is_active, ...(cat ? {} : { confidential: !!f.confidential }), ...(f.confidential ? {} : { owners: toOwners(rows) }),
      i18n: { hi: { name: f.hi_name.trim(), description: f.hi_description.trim() }, ar: { name: f.ar_name.trim(), description: f.ar_description.trim() } },
    })
  }
  const busy = save.isPending
  return (
    <form className="card p-4 space-y-3" onSubmit={submit} noValidate aria-labelledby="cf-title" data-testid="cf-form">
      <div className="flex items-start justify-between gap-2">
        <h2 id="cf-title" className="section-title mb-0">{cat ? `Edit: ${cat.name}` : 'Add a category'}</h2>
        <button type="button" className="p-2 rounded-md text-slate-500 hover:bg-slate-100 min-h-11 min-w-11 inline-flex items-center justify-center" aria-label="Close the category form" onClick={onClose}><X size={16} /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="cf-name" className="label">Name</label>
          <input id="cf-name" className="input min-h-11 sm:min-h-0" maxLength={60} value={f.name} onChange={set('name')} disabled={busy} {...errProps('cf-name', errors.name)} />
          <FieldError id="cf-name-error" text={errors.name} />
        </div>
        <div>
          <label htmlFor="cf-icon" className="label">Icon</label>
          <div className="flex items-center gap-2">
            <CategoryIcon icon={f.icon} size={18} className="text-brand-600 shrink-0" />
            <select id="cf-icon" className="input min-h-11 sm:min-h-0" value={f.icon} onChange={set('icon')} disabled={busy}>
              {ICON_CHOICES.map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
          </div>
        </div>
        <div className="sm:col-span-2">
          <label htmlFor="cf-description" className="label">What it covers <span className="font-normal text-slate-400">(people see this)</span></label>
          <input id="cf-description" className="input min-h-11 sm:min-h-0" maxLength={200} value={f.description} onChange={set('description')} disabled={busy}
            placeholder="e.g. Laptop, phone, email, the app" {...errProps('cf-description', errors.description)} />
          <FieldError id="cf-description-error" text={errors.description} />
        </div>
        {/* 29 A: what Hindi / Arabic speakers see (blank: the English) */}
        {[['hi', 'Hindi', 'ltr'], ['ar', 'Arabic', 'rtl']].map(([l, label, dir]) => (
          <Fragment key={l}>
            <div>
              <label htmlFor={`cf-${l}-name`} className="label">Name in {label} <span className="font-normal text-slate-400">(optional)</span></label>
              <input id={`cf-${l}-name`} className="input min-h-11 sm:min-h-0" maxLength={60} dir={dir} lang={l} value={f[`${l}_name`]} onChange={set(`${l}_name`)} disabled={busy} />
            </div>
            <div>
              <label htmlFor={`cf-${l}-description`} className="label">What it covers, in {label}</label>
              <input id={`cf-${l}-description`} className="input min-h-11 sm:min-h-0" maxLength={200} dir={dir} lang={l} value={f[`${l}_description`]} onChange={set(`${l}_description`)} disabled={busy} />
            </div>
          </Fragment>
        ))}
        <div>
          <label htmlFor="cf-response" className="label">First reply within (working hours)</label>
          <input id="cf-response" className="input min-h-11 sm:min-h-0" type="number" inputMode="decimal" min={0.5} max={2000} step="any" dir="ltr"
            value={f.response_hours} onChange={set('response_hours')} disabled={busy} {...errProps('cf-response', errors.response_hours)} />
          <FieldError id="cf-response-error" text={errors.response_hours} />
        </div>
        <div>
          <label htmlFor="cf-resolution" className="label">Solved within (working hours)</label>
          <input id="cf-resolution" className="input min-h-11 sm:min-h-0" type="number" inputMode="decimal" min={0.5} max={2000} step="any" dir="ltr"
            value={f.resolution_hours} onChange={set('resolution_hours')} disabled={busy} {...errProps('cf-resolution', errors.resolution_hours)} />
          <FieldError id="cf-resolution-error" text={errors.resolution_hours} />
        </div>
      </div>
      <p className="text-xs text-slate-500">Working hours follow the Settings tab (working days and times). The clock pauses while a ticket waits for the person.</p>
      <label className="flex items-center gap-2.5 cursor-pointer min-h-11 sm:min-h-0 w-fit">
        <input id="cf-active" type="checkbox" className="h-5 w-5 rounded border-slate-300 text-brand-600" checked={!!f.is_active} onChange={set('is_active')} disabled={busy}
          data-testid="cf-active" />
        <span className="text-sm text-slate-800">People can choose it</span>
      </label>
      {!cat && (
        <label className="flex items-start gap-2.5 cursor-pointer min-h-11 sm:min-h-0">
          <input id="cf-confidential" type="checkbox" className="mt-0.5 h-5 w-5 rounded border-slate-300 text-brand-600" checked={!!f.confidential} onChange={set('confidential')} disabled={busy} />
          <span className="text-sm text-slate-800">Confidential (like grievances): only the committee sees these tickets, never HR, and they are not sent to the AI</span>
        </label>
      )}
      {f.confidential ? (
        <p className="text-sm text-slate-600 rounded-lg bg-slate-50 p-3">The grievance committee answers these (the Committee tab).</p>
      ) : (
        <OwnersEditor rows={rows} setRows={(r) => { setRows(r); setErrors((x) => ({ ...x, owners: undefined })) }} people={people} sites={sites} error={errors.owners} disabled={busy} />
      )}
      <FormError text={error} testid="cf-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose} disabled={busy}>Cancel</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="cf-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} Save
        </button>
      </div>
    </form>
  )
}

const hrs = (n) => `${Number(n) % 1 ? Number(n).toFixed(1) : Number(n)} h`

function Categories() {
  const [editor, setEditor] = useState(null)        // { cat | null, seq }
  const list = useQuery({ queryKey: ['help-admin-categories'], queryFn: () => api.get('/api/help/admin/categories').then((r) => r.data) })
  const sitesQ = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const peopleQ = usePeople(true)
  const people = (peopleQ.data || []).filter((p) => p.is_active !== false)
  const sites = (sitesQ.data || []).filter((s) => s.is_active !== false)
  const names = useMemo(() => Object.fromEntries((peopleQ.data || []).map((p) => [p.id, p.name])), [peopleQ.data])
  const siteName = (k) => (k === 'all' ? 'Every site' : (sitesQ.data || []).find((s) => String(s.id) === String(k))?.name || `Site ${k}`)
  const open = (cat) => setEditor((e) => ({ cat, seq: (e?.seq || 0) + 1 }))
  const rows = list.data || []
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500 max-w-2xl">What people can ask about, who answers it at each site, and the time limits for the first reply and the solution.</p>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" onClick={() => open(null)} data-testid="cat-new">
          <Plus size={15} aria-hidden="true" /> Add a category
        </button>
      </div>
      {editor && <CategoryForm key={`${editor.cat?.id || 'new'}-${editor.seq}`} cat={editor.cat} people={people} sites={sites} onClose={() => setEditor(null)} />}
      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the categories" testId="cat-load-error" />
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="cat-list">
          {rows.map((c) => {
            const owners = Object.entries(c.owners || {})
            return (
              <li key={c.id} className="p-3 flex flex-col sm:flex-row sm:items-start gap-2" data-testid={`cat-${c.id}`}>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <CategoryIcon icon={c.icon} size={16} className="text-brand-600" />
                    <span className="font-medium text-slate-900 break-words">{c.name}</span>
                    {!c.is_active && <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-600">Hidden</span>}
                    {c.confidential && <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-200 text-slate-700">Confidential</span>}
                  </div>
                  {c.description && <p className="text-xs text-slate-500 mt-0.5 break-words">{c.description}</p>}
                  <p className="text-xs text-slate-700 mt-1">First reply within {hrs(c.response_hours)} · solved within {hrs(c.resolution_hours)} (working hours)</p>
                  <p className="text-xs text-slate-600 mt-0.5 break-words">
                    {c.confidential ? 'Answered by the grievance committee' : owners.length
                      ? owners.map(([k, ids]) => `${siteName(k)}: ${(ids || []).map((i) => names[i] || `#${i}`).join(', ')}`).join(' · ')
                      : 'No owners: HR answers'}
                  </p>
                </div>
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm shrink-0" onClick={() => open(c)} data-testid={`cat-edit-${c.id}`}
                  aria-label={`Edit ${c.name}`}><Pencil size={14} aria-hidden="true" /> Edit</button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── settings */

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/

function Settings() {
  const qc = useQueryClient()
  const s = useQuery({ queryKey: ['help-settings'], queryFn: () => api.get('/api/help/settings').then((r) => r.data) })
  const [f, setF] = useState(null)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  useEffect(() => { if (s.data && !f) setF({ ...s.data, close_after_days: String(s.data.close_after_days) }) }, [s.data, f])
  const save = useMutation({
    mutationFn: (body) => api.put('/api/help/settings', body).then((r) => r.data),
    onSuccess: (data) => { qc.setQueryData(['help-settings'], data); setF({ ...data, close_after_days: String(data.close_after_days) }); setErrors({}); setError(''); toast.success('Saved') },
    onError: (e) => {
      const r = splitErrors(e, ['days', 'start', 'end', 'close_after_days'], 'Could not save')
      setErrors(r.fields); setError(r.text); toast.error(r.toast)
      const k = ['days', 'start', 'end', 'close_after_days'].find((x) => r.fields[x])
      if (k) document.getElementById({ days: 'hs-day-0', start: 'hs-start', end: 'hs-end', close_after_days: 'hs-close' }[k])?.focus()
    },
  })
  if (s.isLoading || !f) return s.isError ? <LoadError error={s.error} onRetry={s.refetch} fallback="Could not load the settings" testId="hs-load-error" /> : <LoadingSpinner />
  const toggle = (d) => { setF((o) => ({ ...o, days: o.days.includes(d) ? o.days.filter((x) => x !== d) : [...o.days, d].sort() })); setErrors((x) => ({ ...x, days: undefined })) }
  const set = (k) => (e) => { const v = e.target.value; setF((o) => ({ ...o, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = {}
    if (!f.days.length) errs.days = 'At least one working day'
    if (!HHMM.test(f.start || '')) errs.start = 'As HH:MM, e.g. 09:30'
    if (!HHMM.test(f.end || '')) errs.end = 'As HH:MM, e.g. 18:30'
    else if (!errs.start && f.end <= f.start) errs.end = 'The day ends after it starts'
    const n = Number(f.close_after_days)
    if (!Number.isInteger(n) || n < 1 || n > 60) errs.close_after_days = '1 to 60 days'
    setErrors(errs); setError('')
    const k = ['days', 'start', 'end', 'close_after_days'].find((x) => errs[x])
    if (k) { document.getElementById({ days: 'hs-day-0', start: 'hs-start', end: 'hs-end', close_after_days: 'hs-close' }[k])?.focus(); return }
    save.mutate({ days: f.days, start: f.start, end: f.end, close_after_days: n })
  }
  return (
    <form className="card p-4 space-y-4 max-w-xl" onSubmit={submit} noValidate data-testid="hs-form">
      <fieldset aria-describedby={errors.days ? 'hs-days-error' : 'hs-days-hint'}>
        <legend className="label">Working days</legend>
        <p id="hs-days-hint" className="text-xs text-slate-500 mb-1.5">Time limits count only these days and hours.</p>
        <div className="grid grid-cols-4 sm:grid-cols-7 gap-1.5">
          {DAY_NAMES.map((name, d) => (
            <label key={d} className={`flex items-center justify-center gap-1.5 rounded-lg border px-2 py-1.5 min-h-11 cursor-pointer text-sm ${f.days.includes(d) ? 'border-brand-600 bg-brand-50 text-brand-800 font-medium' : 'border-slate-200 text-slate-600'}`}>
              <input id={`hs-day-${d}`} type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={f.days.includes(d)} onChange={() => toggle(d)}
                data-testid={`hs-day-${d}`} aria-invalid={errors.days ? true : undefined} />
              {name}
            </label>
          ))}
        </div>
        <FieldError id="hs-days-error" text={errors.days} />
      </fieldset>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor="hs-start" className="label">Day starts</label>
          <input id="hs-start" type="time" className="input min-h-11 sm:min-h-0" value={f.start} onChange={set('start')} dir="ltr" {...errProps('hs-start', errors.start)} />
          <FieldError id="hs-start-error" text={errors.start} />
        </div>
        <div>
          <label htmlFor="hs-end" className="label">Day ends</label>
          <input id="hs-end" type="time" className="input min-h-11 sm:min-h-0" value={f.end} onChange={set('end')} dir="ltr" {...errProps('hs-end', errors.end)} />
          <FieldError id="hs-end-error" text={errors.end} />
        </div>
      </div>
      <div>
        <label htmlFor="hs-close" className="label">A solved ticket closes by itself after (days)</label>
        <input id="hs-close" type="number" inputMode="numeric" min={1} max={60} className="input min-h-11 sm:min-h-0 w-28" value={f.close_after_days} onChange={set('close_after_days')} dir="ltr"
          {...errProps('hs-close', errors.close_after_days)} />
        <FieldError id="hs-close-error" text={errors.close_after_days} />
        <p className="text-xs text-slate-500 mt-1">Until then the person can reopen it or rate it.</p>
      </div>
      <FormError text={error} testid="hs-error" />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto" disabled={save.isPending} data-testid="hs-save">
        {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} Save
      </button>
    </form>
  )
}

/* ─────────────────────────────────────────────────────────────── committee */

function Committee() {
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['help-committee'], queryFn: () => api.get('/api/help/committee').then((r) => r.data) })
  const peopleQ = usePeople(true)
  const [who, setWho] = useState('')
  const [err, setErr] = useState('')
  const [removing, setRemoving] = useState(null)
  const done = () => { qc.invalidateQueries({ queryKey: ['help-committee'] }); qc.invalidateQueries({ queryKey: ['help-tickets'] }) }
  const add = useMutation({
    mutationFn: (id) => api.post('/api/help/committee', { member_id: id }).then((r) => r.data),
    onSuccess: (data) => { done(); setWho(''); setErr(''); toast.success(`${data?.member?.name || 'They'} added to the committee`) },
    onError: (e) => { const r = splitErrors(e, ['member_id'], 'Could not add them'); setErr(r.fields.member_id || r.toast); toast.error(r.toast); document.getElementById('hc-person')?.focus() },
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/help/committee/${id}`),
    onSuccess: () => { done(); setRemoving(null); toast.success('Removed from the committee') },
    onError: (e) => { setRemoving(null); toast.error(errorText(e, 'Could not remove them')) },
  })
  const rows = list.data || []
  const onIt = new Set(rows.map((r) => r.member?.id))
  const people = (peopleQ.data || []).filter((p) => p.is_active !== false && !onIt.has(p.id))
  const submit = (e) => {
    e.preventDefault()
    if (!who) { setErr('Choose a person'); document.getElementById('hc-person')?.focus(); return }
    add.mutate(Number(who))
  }
  return (
    <div className="space-y-3 max-w-3xl">
      <p className="text-sm text-slate-600 flex items-start gap-1.5">
        <ShieldCheck size={16} className="mt-0.5 shrink-0 text-slate-500" aria-hidden="true" />
        <span>Only these people see grievances. HR does not, unless they are on the committee. Nobody handles a grievance they raised, and every look at one is logged.</span>
      </p>
      <form className="card p-3 flex flex-col sm:flex-row sm:items-end gap-2" onSubmit={submit} noValidate>
        <div className="flex-1 min-w-0">
          <label htmlFor="hc-person" className="label">Add a member</label>
          <select id="hc-person" className="input min-h-11 sm:min-h-0" value={who} disabled={add.isPending || peopleQ.isLoading}
            onChange={(e) => { setWho(e.target.value); setErr('') }} {...errProps('hc-person', err)}>
            <option value="">{peopleQ.isLoading ? 'Loading people…' : 'Choose a person'}</option>
            {people.map((p) => <option key={p.id} value={p.id}>{personText(p)}{p.designation ? `, ${p.designation}` : ''}</option>)}
          </select>
          <FieldError id="hc-person-error" text={err} />
        </div>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={add.isPending} data-testid="hc-add">
          {add.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <UserPlus size={15} aria-hidden="true" />} Add
        </button>
      </form>
      {list.isLoading ? <LoadingSpinner /> : list.isError ? (
        <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} fallback="Could not load the committee" testId="hc-load-error" />
      ) : !rows.length ? (
        <div className="card p-6 text-center text-sm text-slate-600" data-testid="hc-empty">
          No members yet. Until you add some, grievances wait unseen. Add at least two people, ideally with a woman as the lead (the POSH Act asks for it).
        </div>
      ) : (
        <ul className="card divide-y divide-slate-100" data-testid="hc-list">
          {rows.map((r) => (
            <li key={r.member?.id} className="p-3 flex flex-col sm:flex-row sm:items-center gap-2" data-testid={`hc-row-${r.member?.id}`}>
              <div className="min-w-0 flex-1">
                <p className="font-medium text-slate-900 break-words">{personText(r.member)}</p>
                <p className="text-xs text-slate-500">{[r.member?.department, r.added_at ? `Added ${fmtDay(r.added_at)}` : ''].filter(Boolean).join(' · ')}</p>
              </div>
              {removing === r.member?.id ? (
                <div className="flex flex-col-reverse sm:flex-row gap-2" role="group" aria-label={`Remove ${r.member?.name}?`}>
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm" onClick={() => setRemoving(null)} disabled={remove.isPending}>Keep</button>
                  <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 border-red-600 min-h-11 sm:min-h-0 justify-center text-sm"
                    onClick={() => remove.mutate(r.member.id)} disabled={remove.isPending} data-testid={`hc-remove-yes-${r.member?.id}`}>
                    {remove.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <UserMinus size={14} aria-hidden="true" />} Yes, remove
                  </button>
                </div>
              ) : (
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center text-sm text-red-700" onClick={() => setRemoving(r.member?.id)}
                  data-testid={`hc-remove-${r.member?.id}`} aria-label={`Remove ${r.member?.name} from the committee`}>
                  <UserMinus size={14} aria-hidden="true" /> Remove
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── reports */

const monthStart = () => `${todayIso().slice(0, 8)}01`
const pct = (n) => (n == null ? '–' : `${n}%`)

function Reports() {
  const [range, setRange] = useState({ start: monthStart(), end: todayIso() })
  const bad = !range.start || !range.end ? 'Pick both days' : range.end < range.start ? 'The last day is after the first' : ''
  const q = useQuery({
    queryKey: ['help-report', range],
    queryFn: () => api.get('/api/help/report', { params: range }).then((r) => r.data),
    enabled: !bad,
    placeholderData: (prev) => prev,
  })
  const d = q.data
  const fieldErr = bad
  return (
    <div className="space-y-3">
      <div className="card p-3 grid grid-cols-2 sm:flex sm:items-end gap-3">
        <div>
          <label htmlFor="hr-start" className="label">From</label>
          <input id="hr-start" type="date" className="input min-h-11 sm:min-h-0" value={range.start} max={range.end || undefined} dir="ltr"
            onChange={(e) => setRange((r) => ({ ...r, start: e.target.value }))} />
        </div>
        <div>
          <label htmlFor="hr-end" className="label">To</label>
          <input id="hr-end" type="date" className="input min-h-11 sm:min-h-0" value={range.end} min={range.start || undefined} dir="ltr"
            onChange={(e) => setRange((r) => ({ ...r, end: e.target.value }))} {...errProps('hr-end', fieldErr)} />
          <FieldError id="hr-end-error" text={fieldErr} />
        </div>
      </div>
      {bad ? null : q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the report" testId="hd-report-error" />
      ) : d && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2" data-testid="hd-report-summary">
            {[['Tickets raised', d.tickets], ['Answered by an article (no ticket)', d.answered_by_articles], ['Times articles were suggested', d.suggestions_shown]].map(([l, n]) => (
              <div key={l} className="card p-3">
                <p className="text-xs text-slate-500">{l}</p>
                <p className="text-xl font-semibold text-slate-900 tabular-nums">{n ?? 0}</p>
              </div>
            ))}
          </div>
          {!(d.rows || []).length ? (
            <Empty text="No tickets in these days" testid="hd-report-empty" />
          ) : (
            <div className="card overflow-x-auto" data-allow-scroll>
              <table className="w-full text-sm" data-testid="hd-report-table">
                <caption className="sr-only">Tickets by kind, {fmtDay(range.start)} to {fmtDay(range.end)}</caption>
                <thead className="bg-slate-50 text-xs text-slate-500">
                  <tr>
                    <th scope="col" className="text-start font-medium px-3 py-2">Kind</th>
                    <th scope="col" className="text-end font-medium px-3 py-2">Tickets</th>
                    <th scope="col" className="text-end font-medium px-3 py-2">Still open</th>
                    <th scope="col" className="text-end font-medium px-3 py-2">First reply in time</th>
                    <th scope="col" className="text-end font-medium px-3 py-2">Solved in time</th>
                    <th scope="col" className="text-end font-medium px-3 py-2">Average time to solve</th>
                    <th scope="col" className="text-end font-medium px-3 py-2">Rating</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {d.rows.map((r) => (
                    <tr key={r.category}>
                      <th scope="row" className="text-start font-medium text-slate-900 px-3 py-2 whitespace-nowrap">
                        {r.category}{r.confidential && <span className="ms-1.5 text-[11px] font-semibold rounded-full bg-slate-200 text-slate-700 px-1.5 py-0.5">Confidential</span>}
                      </th>
                      <td className="text-end tabular-nums px-3 py-2">{r.tickets}</td>
                      <td className="text-end tabular-nums px-3 py-2">{r.open}</td>
                      <td className="text-end tabular-nums px-3 py-2">{pct(r.response_met_pct)}</td>
                      <td className="text-end tabular-nums px-3 py-2">{pct(r.resolution_met_pct)}</td>
                      <td className="text-end tabular-nums px-3 py-2 whitespace-nowrap">{r.avg_resolution_hours == null ? '–' : `${r.avg_resolution_hours} working h`}</td>
                      <td className="text-end tabular-nums px-3 py-2 whitespace-nowrap">{r.avg_rating == null ? '–' : `${r.avg_rating} / 5 (${r.ratings})`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="text-xs text-slate-500">Grievances are counted, never shown here. Time limits count working hours only.</p>
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── the page */

export default function Helpdesk() {
  const { user } = useAuth()
  const isHR = user?.role === 'admin'
  const staff = isHR || user?.role === 'manager'
  const probe = useQueueProbe(!staff)
  const cats = useHelpCategories()
  const [params, setParams] = useSearchParams()
  const tabs = [
    ['queue', 'Queue', ListChecks],
    ...(isHR ? [['articles', 'Articles', BookOpen], ['categories', 'Categories', Tags], ['settings', 'Settings', Settings2],
      ['committee', 'Committee', ShieldCheck], ['reports', 'Reports', BarChart3]] : []),
  ]
  const asked = params.get('tab')
  const tab = tabs.some(([k]) => k === asked) ? asked : 'queue'
  const setTab = (k) => setParams(k === 'queue' ? {} : { tab: k })

  if (!staff) {
    if (probe.isLoading) return <LoadingSpinner />
    if (!(probe.data || []).length) {
      return (
        <div className="card p-8 text-center max-w-lg mx-auto" data-testid="helpdesk-denied">
          <Headset size={28} className="mx-auto text-slate-300" aria-hidden="true" />
          <p className="mt-2 font-medium text-slate-900">Only the helpdesk team</p>
          <p className="text-sm text-slate-500">This page is for the people who answer tickets. Need help yourself?</p>
          <Link to="/help" className="btn-primary min-h-11 sm:min-h-0 justify-center mt-3"><LifeBuoy size={15} aria-hidden="true" /> Go to Help</Link>
        </div>
      )
    }
  }

  return (
    <div className="space-y-4" data-testid="helpdesk-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><Headset size={22} className="text-brand-600" aria-hidden="true" /> Helpdesk</h1>
          <p className="text-sm text-slate-500 mt-0.5">Tickets you can answer, the late ones first.{isHR ? ' Grievances are only for the committee.' : ''}</p>
        </div>
        <Link to="/help" className="btn-secondary min-h-11 sm:min-h-0 justify-center w-full sm:w-auto"><LifeBuoy size={15} aria-hidden="true" /> My own help</Link>
      </div>
      {tabs.length > 1 && (
        <div className="flex sm:gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden" role="tablist" aria-label="Helpdesk">
          {tabs.map(([key, label, Icon]) => (
            <button key={key} type="button" role="tab" aria-selected={tab === key} data-testid={`hd-tab-${key}`} onClick={() => setTab(key)}
              className={`flex items-center gap-1.5 px-2.5 sm:px-4 py-2.5 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
              <Icon size={15} className="hidden sm:block" aria-hidden="true" /> {label}
            </button>
          ))}
        </div>
      )}
      {tab === 'queue' && <Queue cats={cats.data} />}
      {tab === 'articles' && isHR && <Articles cats={cats.data} />}
      {tab === 'categories' && isHR && <Categories />}
      {tab === 'settings' && isHR && <Settings />}
      {tab === 'committee' && isHR && <Committee />}
      {tab === 'reports' && isHR && <Reports />}
    </div>
  )
}
