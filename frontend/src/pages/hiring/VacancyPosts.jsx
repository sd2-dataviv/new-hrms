import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, Download, ExternalLink, Loader2, Megaphone, Pencil, QrCode, RefreshCw, Send, XCircle, AlertTriangle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import EmptyState from '../../components/EmptyState'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { Modal } from '../../components/salaryCommon'
import { FormError, splitErrors } from '../../components/expenseCommon'
import { FieldError, errProps, fmtDay } from '../../components/journeyCommon'
import { Badge, CHANNELS, ConfirmDialog, cap, money, numOrNull } from '../../components/hiringCommon'
import { CopyButton, LinkBox, POST_STATUS } from './channelsCommon'
import { ALL_LANGS, dirOf } from '../../i18n/langs'

/* Roadmap 29 F: where a vacancy is posted (portals, Google, manual channels, agency links), on the vacancy page.
 *   GET /api/recruit/channels/vacancies/{id}/posts   POST .../post {channels, names}   PUT /posts/{id}   POST /posts/{id}/close
 *   GET /posts/{id}/kit   POST /posts/{id}/fetch   POST /vacancies/{id}/agency-link {agency_id, fee} */

const BASE = '/api/recruit/channels'
const LANG_NAME = Object.fromEntries(ALL_LANGS.map((l) => [l.code, l.english]))
const PORTALS = ['naukri', 'naukrigulf', 'indeed', 'linkedin', 'bayt']
const NOTE = {
  google: 'Google for Jobs reads the careers page: live while the vacancy is public and open.',
  whatsapp: 'A message with a tracked link for WhatsApp groups.', qr: 'A poster QR for the gate or notice board.',
}

const KIND = { newspaper: 'Newspaper', job_board: 'Job Board', intranet: 'Intranet', other: 'Other' }
// §80 D1: a named channel's name, else the channel's label
const postLabel = (p) => p.channel_name || CHANNELS[p.channel] || cap(p.channel)

function PostStatus({ status }) {
  const [label, tone] = POST_STATUS[status] || [cap(status), 'slate']
  return <Badge tone={tone}>{label}</Badge>
}

/* ─────────────────────────────────────────────── the kit for manual channels */

export function KitDialog({ kit, onClose }) {
  return (
    <Modal title={`Post by Hand: ${postLabel(kit)}`} titleId="kit-title" onClose={onClose} wide testid="kit-dialog">
      <div className="space-y-4 text-sm">
        <div>
          <p className="label">Tracked apply link (applicants from it count for {postLabel(kit)})</p>
          <LinkBox url={kit.link} label="Tracked apply link" testid="kit-link" />
        </div>
        <div className="grid gap-4 md:grid-cols-[1fr_auto]">
          <ul className="space-y-3 min-w-0">
            {kit.texts.map((x) => {
              const full = `${x.title}\n\n${x.description ? `${x.description}\n\n` : ''}${x.share}`
              return (
                <li key={x.lang} className="rounded-lg border border-slate-200 p-3 space-y-2" lang={x.lang} data-testid={`kit-text-${x.lang}`}>
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-medium text-slate-900 flex-1 min-w-0">{LANG_NAME[x.lang] || x.lang}</p>
                    <CopyButton text={x.share} label="Copy Short Message" />
                    <CopyButton text={full} label="Copy Full Text" />
                  </div>
                  <div dir={dirOf(x.lang)} className="space-y-1">
                    <p className="font-medium break-words">{x.title}</p>
                    {x.description && <p className="relative whitespace-pre-wrap break-words text-slate-700 max-h-40 overflow-y-auto">{x.description}</p>}
                    <p className="text-slate-600 break-words bg-slate-50 rounded p-2">{x.share}</p>
                  </div>
                </li>
              )
            })}
          </ul>
          {kit.qr_png && (
            <figure className="flex flex-col items-center gap-2">
              <img src={`data:image/png;base64,${kit.qr_png}`} alt={`QR code for ${kit.link}`} className="w-44 h-44 border border-slate-200 rounded" data-testid="kit-qr" />
              <a className="btn-secondary text-xs" href={`data:image/png;base64,${kit.qr_png}`} download={`${kit.code}-${kit.channel}-qr.png`}><Download size={14} /> Download QR</a>
              <figcaption className="text-xs text-slate-500 text-center max-w-[11rem]">For posters and notice boards</figcaption>
            </figure>
          )}
        </div>
        <p className="text-xs text-slate-500">After posting, put the post's address and what it cost on the post (Edit), so reports show the cost per hire.</p>
      </div>
    </Modal>
  )
}

/* ─────────────────────────────────────────────── post on channels */

function PostDialog({ vacancyId, info, onClose, onKit }) {
  const qc = useQueryClient()
  const live = (info.posts || []).filter((p) => ['live', 'manual'].includes(p.status))
  const have = new Set(live.filter((p) => !p.channel_name).map((p) => p.channel))
  const haveNamed = new Set(live.filter((p) => p.channel_name).map((p) => p.channel_name.toLowerCase()))
  const named = info.named_channels || []
  const [picked, setPicked] = useState([])
  const [names, setNames] = useState([])
  const [result, setResult] = useState(null)
  const [err, setErr] = useState({ fields: {}, text: '' })
  const post = useMutation({
    mutationFn: () => api.post(`${BASE}/vacancies/${vacancyId}/post`, { channels: picked, names }).then((r) => r.data),
    onSuccess: (r) => { setResult(r.posts); qc.invalidateQueries({ queryKey: ['hiring', 'posts', vacancyId] }) },
    onError: (e) => { setErr(splitErrors(e, ['channels', 'names'], 'Could not post the vacancy')); focusFirstError() },
  })
  const toggle = (c) => { setPicked(picked.includes(c) ? picked.filter((x) => x !== c) : [...picked, c]); setErr({ fields: {}, text: '' }) }
  const toggleName = (n) => { setNames(names.includes(n) ? names.filter((x) => x !== n) : [...names, n]); setErr({ fields: {}, text: '' }) }
  const close = () => (result || confirmDiscard(picked.length + names.length > 0)) && onClose()
  return (
    <Modal title="Post This Vacancy" titleId="post-title" onClose={close} testid="post-dialog">
      {result ? (
        <div className="space-y-3">
          <ul className="space-y-2">
            {result.map((p) => (
              <li key={p.id} className="rounded-lg border border-slate-200 p-2.5 text-sm space-y-1" data-testid="post-result">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium flex-1 min-w-0 [overflow-wrap:anywhere]">{postLabel(p)}</span>
                  {p.runs_to && p.channel_name && <span className="text-xs text-slate-600" data-testid="p14-rec-post-result-run">until {fmtDay(p.runs_to)}</span>}
                  <PostStatus status={p.status} />
                  {p.kit && <button type="button" className="btn-secondary text-xs" onClick={() => onKit(p.kit)} data-testid="post-result-kit"><QrCode size={14} /> Kit</button>}
                </div>
                {(p.message || p.error) && <p className={`text-xs [overflow-wrap:anywhere] ${p.error ? 'text-red-700' : 'text-slate-500'}`}>{p.error || p.message}</p>}
              </li>
            ))}
          </ul>
          <div className="flex justify-end"><button type="button" className="btn-primary" onClick={onClose}>Done</button></div>
        </div>
      ) : (
        <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); if (!picked.length && !names.length) { setErr({ fields: { channels: 'Tick at least one channel' }, text: '' }); focusFirstError(); return } post.mutate() }}>
          {named.length > 0 && (
            <fieldset className="space-y-1.5" data-testid="p14-rec-post-named">
              <legend className="text-sm text-slate-600 mb-1">Your channels <span className="text-slate-500">(Hiring Settings)</span></legend>
              {named.map((c, i) => (
                <label key={c.name} className="flex items-start gap-2 text-sm rounded-lg border border-slate-200 px-3 py-2 hover:bg-slate-50 cursor-pointer">
                  <input type="checkbox" className="mt-0.5" checked={names.includes(c.name)} onChange={() => toggleName(c.name)} data-testid={`p14-rec-post-name-${i}`} />
                  <span className="flex-1 min-w-0">
                    <span className="font-medium [overflow-wrap:anywhere]">{c.name}</span>
                    {haveNamed.has(c.name.toLowerCase()) && <span className="text-xs text-emerald-700"> · posted</span>}
                    <span className="block text-xs text-slate-500">{KIND[c.kind] || cap(c.kind)} · runs {c.run_days} day{c.run_days === 1 ? '' : 's'} from today; you get a kit with its own link and QR</span>
                  </span>
                </label>
              ))}
            </fieldset>
          )}
          <fieldset id="post-channels" tabIndex={-1} className="space-y-1.5" {...errProps('post-channels', err.fields.channels)}>
            <legend className="text-sm text-slate-600 mb-1">Where to post it</legend>
            {(info.channels || []).map((c) => {
              const portal = PORTALS.includes(c)
              const connected = (info.connected || []).includes(c)
              return (
                <label key={c} className="flex items-start gap-2 text-sm rounded-lg border border-slate-200 px-3 py-2 hover:bg-slate-50 cursor-pointer">
                  <input type="checkbox" className="mt-0.5" checked={picked.includes(c)} onChange={() => toggle(c)} data-testid={`post-channel-${c}`} />
                  <span className="flex-1 min-w-0">
                    <span className="font-medium">{CHANNELS[c] || cap(c)}</span>
                    {have.has(c) && <span className="text-xs text-emerald-700"> · posted</span>}
                    <span className="block text-xs text-slate-500">{portal ? (connected ? 'Connected: posted through their API' : 'No account: you get a kit to post by hand') : NOTE[c] || 'You get a kit to post by hand'}</span>
                  </span>
                </label>
              )
            })}
          </fieldset>
          <FieldError id="post-channels-error" text={err.fields.channels} />
          <FormError text={err.text} />
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={post.isPending} data-testid="post-submit">
              {post.isPending ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />} {post.isPending ? 'Posting…' : 'Post'}
            </button>
          </div>
        </form>
      )}
    </Modal>
  )
}

/* ─────────────────────────────────────────────── edit a post (address, cost, status) */

// routers/recruit_channels.py PostUpdate
const POST_RULES = {
  url: { max: 500 },
  cost: { number: true, minNum: 0, maxNum: 100_000_000 },
  currency: { max: 3 },
  external_id: { max: 120 },
}

function EditPost({ post, onClose }) {
  const qc = useQueryClient()
  const [start] = useState(() => ({ status: post.status, url: post.url || '', cost: post.cost ?? '', currency: post.currency || '', external_id: post.external_id || '',
    runs_from: post.runs_from || '', runs_to: post.runs_to || '' }))
  const [f, setF] = useState(start)
  const [err, setErr] = useState({ fields: {}, text: '' })
  const dirty = Object.keys(start).some((k) => String(f[k]) !== String(start[k]))
  const close = () => confirmDiscard(dirty) && onClose()
  const save = useMutation({
    mutationFn: () => api.put(`${BASE}/posts/${post.id}`, { status: f.status, url: f.url.trim(), cost: numOrNull(f.cost) ?? 0, currency: f.currency.trim() || null, external_id: f.external_id.trim(),
      runs_from: f.runs_from || null, runs_to: f.runs_to || null }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['hiring', 'posts', post.vacancy_id] }); toast.success('Post saved'); onClose() },
    onError: (e) => { setErr(splitErrors(e, ['status', 'url', 'cost', 'currency', 'external_id', 'runs_from', 'runs_to'], 'Could not save the post')); focusFirstError() },
  })
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setErr((x) => ({ fields: { ...x.fields, [k]: '' }, text: '' })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(f, POST_RULES)
    if (!errs.url && f.url.trim() && !/^https?:\/\//i.test(f.url.trim())) errs.url = "The post's full address, starting with https://"
    if (f.runs_from && f.runs_to && f.runs_to < f.runs_from) errs.runs_to = 'The run ends on or after the day it starts'
    if (Object.keys(errs).length) { setErr({ fields: errs, text: '' }); focusFirstError(); return }
    save.mutate()
  }
  return (
    <Modal title={`${postLabel(post)} Post`} titleId="post-edit-title" onClose={close} testid="post-edit-dialog">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <div>
          <label className="label" htmlFor="pe-status">Status</label>
          <select id="pe-status" className="input" value={f.status} onChange={set('status')} {...errProps('pe-status', err.fields.status)}>
            {Object.entries(POST_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <FieldError id="pe-status-error" text={err.fields.status} />
        </div>
        <div>
          <label className="label" htmlFor="pe-url">Post address <span className="font-normal text-slate-400">(https://…)</span></label>
          <input id="pe-url" type="url" inputMode="url" maxLength={500} className="input" dir="ltr" value={f.url} onChange={set('url')} {...errProps('pe-url', err.fields.url)} />
          <FieldError id="pe-url-error" text={err.fields.url} />
        </div>
        <div className="grid gap-3 grid-cols-[1fr_6rem]">
          <div>
            <label className="label" htmlFor="pe-cost">What it cost</label>
            <input id="pe-cost" type="number" min="0" max="100000000" step="any" inputMode="decimal" className="input" value={f.cost} onChange={set('cost')} {...errProps('pe-cost', err.fields.cost)} data-testid="post-cost" />
            <FieldError id="pe-cost-error" text={err.fields.cost} />
          </div>
          <div>
            <label className="label" htmlFor="pe-cur">Currency</label>
            <input id="pe-cur" className="input uppercase" maxLength={3} value={f.currency} onChange={set('currency')} {...invalidProps('pe-cur', err.fields.currency)} />
            <FieldError id="pe-cur-error" text={err.fields.currency} />
          </div>
        </div>
        <div>
          <label className="label" htmlFor="pe-ext">The portal's id for it <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="pe-ext" className="input" dir="ltr" maxLength={120} value={f.external_id} onChange={set('external_id')} {...errProps('pe-ext', err.fields.external_id)} />
          <FieldError id="pe-ext-error" text={err.fields.external_id} />
        </div>
        <fieldset className="space-y-1">
          <legend className="label">Run on this channel <span className="font-normal text-slate-500">(optional: the post closes after the last day, or on the job's closing date)</span></legend>
          <div className="grid gap-3 grid-cols-2">
            <div>
              <label className="label" htmlFor="pe-from">From</label>
              <input id="pe-from" type="date" className="input" value={f.runs_from} max={f.runs_to || undefined} onChange={set('runs_from')} {...errProps('pe-from', err.fields.runs_from)} data-testid="post-runs-from" />
              <FieldError id="pe-from-error" text={err.fields.runs_from} />
            </div>
            <div>
              <label className="label" htmlFor="pe-to">To</label>
              <input id="pe-to" type="date" className="input" value={f.runs_to} min={f.runs_from || undefined} onChange={set('runs_to')} {...errProps('pe-to', err.fields.runs_to)} data-testid="post-runs-to" />
              <FieldError id="pe-to-error" text={err.fields.runs_to} />
            </div>
          </div>
        </fieldset>
        <FormError text={err.text} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="post-edit-save">{save.isPending && <Loader2 size={16} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

/* ─────────────────────────────────────────────── agency link */

function AgencyLinkDialog({ vacancyId, onClose }) {
  const qc = useQueryClient()
  const agencies = useQuery({ queryKey: ['agencies'], queryFn: () => api.get('/api/agencies').then((r) => r.data), staleTime: 60_000 })
  const [agency, setAgency] = useState('')
  const [fee, setFee] = useState('')
  const [made, setMade] = useState(null)
  const [err, setErr] = useState({ fields: {}, text: '' })
  const close = () => (made || confirmDiscard(!!(agency || fee))) && onClose()
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ agency, fee }, { agency: { required: true, requiredText: 'Choose an agency' }, fee: { number: true, minNum: 0, maxNum: 100_000_000 } })
    if (Object.keys(errs).length) { setErr({ fields: { agency_id: errs.agency, fee: errs.fee }, text: '' }); focusFirstError(); return }
    go.mutate()
  }
  const go = useMutation({
    mutationFn: () => api.post(`${BASE}/vacancies/${vacancyId}/agency-link`, { agency_id: Number(agency), fee: numOrNull(fee) }).then((r) => r.data),
    onSuccess: (r) => { setMade(r); qc.invalidateQueries({ queryKey: ['hiring', 'posts', vacancyId] }) },
    onError: (e) => { setErr(splitErrors(e, ['agency_id', 'fee'], 'Could not make the link')); focusFirstError() },
  })
  const active = (agencies.data || []).filter((a) => a.is_active)
  return (
    <Modal title="A Link for an Agency" titleId="agency-link-title" onClose={close} testid="agency-link-dialog">
      {made ? (
        <div className="space-y-3 text-sm">
          <p>Send this link to the agency. They see the vacancy, submit candidates and follow only their own submissions.</p>
          <LinkBox url={made.url} label="Agency link" testid="agency-link-url" />
          <p className="text-xs text-amber-800">Copy it now: it is shown only this once. A new link for the same agency stops the old one.{made.expires_at ? ` It works until ${fmtDay(made.expires_at.slice(0, 10))}.` : ''}</p>
          <div className="flex justify-end"><button type="button" className="btn-primary" onClick={onClose}>Done</button></div>
        </div>
      ) : agencies.isLoading ? <LoadingSpinner /> : agencies.isError ? <LoadError error={agencies.error} onRetry={agencies.refetch} compact /> : (
        <form className="space-y-3" noValidate onSubmit={submit}>
          {active.length === 0 && <p className="text-sm text-slate-500">No active agencies. Add one under Workforce → Agencies.</p>}
          <div>
            <label className="label label-req" htmlFor="al-agency">Agency</label>
            <select id="al-agency" className="input" value={agency} onChange={(e) => { setAgency(e.target.value); setErr({ fields: {}, text: '' }) }} {...errProps('al-agency', err.fields.agency_id)} data-testid="agency-link-agency">
              <option value="">Choose…</option>
              {active.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
            <FieldError id="al-agency-error" text={err.fields.agency_id} />
          </div>
          <div>
            <label className="label" htmlFor="al-fee">Fee per hire <span className="font-normal text-slate-400">(optional, for cost per hire)</span></label>
            <input id="al-fee" type="number" min="0" max="100000000" step="any" inputMode="decimal" className="input" value={fee} onChange={(e) => { setFee(e.target.value); setErr({ fields: {}, text: '' }) }} {...errProps('al-fee', err.fields.fee)} />
            <FieldError id="al-fee-error" text={err.fields.fee} />
          </div>
          <FormError text={err.text} />
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={go.isPending || !active.length} data-testid="agency-link-make">{go.isPending && <Loader2 size={16} className="animate-spin" />} {go.isPending ? 'Making…' : 'Make the Link'}</button>
          </div>
        </form>
      )}
    </Modal>
  )
}

/* ─────────────────────────────────────────────── the section */

export default function VacancyPosts({ vacancy }) {
  const qc = useQueryClient()
  const id = vacancy.id
  const [posting, setPosting] = useState(false)
  const [kit, setKit] = useState(null)
  const [editing, setEditing] = useState(null)
  const [closing, setClosing] = useState(null)
  const [agencyOpen, setAgencyOpen] = useState(false)
  const q = useQuery({ queryKey: ['hiring', 'posts', id], queryFn: () => api.get(`${BASE}/vacancies/${id}/posts`).then((r) => r.data) })
  const done = () => qc.invalidateQueries({ queryKey: ['hiring', 'posts', id] })
  const close = useMutation({
    mutationFn: (p) => api.post(`${BASE}/posts/${p.id}/close`, {}).then((r) => r.data),
    onSuccess: (p) => { done(); setClosing(null); toast[p.error ? 'error' : 'success'](p.error ? `Closed here; the portal said: ${p.error}` : 'Post closed') },
    onError: (e) => { setClosing(null); toast.error(errorText(e, 'Could not close the post')) },
  })
  const openKit = useMutation({
    mutationFn: (p) => api.get(`${BASE}/posts/${p.id}/kit`).then((r) => r.data),
    onSuccess: setKit,
    onError: (e) => toast.error(errorText(e, 'Could not load the kit')),
  })
  const fetchApps = useMutation({
    mutationFn: (p) => api.post(`${BASE}/posts/${p.id}/fetch`, {}).then((r) => r.data),
    onSuccess: (r) => {
      done(); qc.invalidateQueries({ queryKey: ['hiring', 'pipeline', id] })
      if (r.status === 'ok') toast.success(`${r.seen} on the portal; ${r.made} new application${r.made === 1 ? '' : 's'}`)
      else toast.error(r.message || 'The portal gave nothing')
    },
    onError: (e) => toast.error(errorText(e, 'Could not fetch applicants')),
  })
  const open = vacancy.status === 'open'
  const posts = q.data?.posts || []
  return (
    <section className="card p-4 space-y-3" aria-labelledby="posts-title" data-testid="vacancy-posts">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="posts-title" className="font-semibold text-slate-900 flex items-center gap-2 flex-1 min-w-0"><Megaphone size={16} className="text-brand-600" aria-hidden="true" /> Where It Is Posted</h3>
        <button type="button" className="btn-secondary text-sm" onClick={() => setAgencyOpen(true)} data-testid="agency-link-open"><Building2 size={15} /> Agency Link</button>
        <button type="button" className="btn-primary text-sm" onClick={() => setPosting(true)} disabled={!open || !q.data} data-testid="vacancy-post"
          title={open ? undefined : 'Open the vacancy first'}><Send size={15} /> Post</button>
      </div>
      {!open && <p className="text-xs text-slate-500">Only an open vacancy can be posted. Pausing or closing it closes its posts.</p>}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} compact /> : posts.length === 0 ? (
        <EmptyState compact icon={Megaphone} title="Not Posted Anywhere Yet" testid="posts-empty"
          text={open ? 'The careers page shows it while it is open and public. Post it to job portals and other channels with Post.' : 'The careers page shows it while it is open and public.'} />
      ) : (
        <div className="overflow-x-auto -mx-4">
          <table className="w-full text-sm min-w-[760px]">
            <thead className="table-head"><tr>
              {['Channel', 'Status', 'Applicants', 'Post', 'Cost', ''].map((h, i) => <th key={i} scope="col" className="px-4 py-2 text-start font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {posts.map((p) => {
                const portal = PORTALS.includes(p.channel)
                const links = p.channel === 'agency' ? (p.meta?.links || []) : []
                return (
                  <tr key={p.id} data-testid="post-row" data-channel={p.channel} data-name={p.channel_name || undefined} className="align-top">
                    <td className="px-4 py-2">
                      <span className="font-medium [overflow-wrap:anywhere]">{postLabel(p)}</span>
                      {p.channel_name && p.meta?.kind && <span className="block text-xs text-slate-500" data-testid="p14-rec-post-kind">{KIND[p.meta.kind] || cap(p.meta.kind)}</span>}
                      {p.posted_at && <span className="block text-xs text-slate-500">since {fmtDay(p.posted_at)}</span>}
                      {(p.runs_from || p.runs_to) && <span className="block text-xs text-slate-600" data-testid="post-run">Runs {p.runs_from ? fmtDay(p.runs_from) : 'now'} to {p.runs_to ? fmtDay(p.runs_to) : 'the closing date'}</span>}
                      {p.external_id && <span className="block text-xs text-slate-500 font-mono max-w-[14rem] truncate" dir="ltr" title={p.external_id}>id {p.external_id}</span>}
                      {links.length > 0 && (
                        <ul className="mt-1 space-y-0.5 text-xs text-slate-600">
                          {links.map((l, i) => (
                            <li key={i} className={l.revoked ? 'line-through text-slate-400' : ''}>{l.agency}{l.fee ? ` · fee ${money(l.fee, p.currency || vacancy.currency)}` : ''}{l.revoked ? ' (replaced)' : ''}</li>
                          ))}
                        </ul>
                      )}
                    </td>
                    <td className="px-4 py-2"><PostStatus status={p.status} />{p.error && <p className="text-xs text-red-700 mt-1 flex items-start gap-1 max-w-xs"><AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden="true" /> {p.error}</p>}</td>
                    <td className="px-4 py-2 tabular-nums">{p.applicants ?? 0}</td>
                    <td className="px-4 py-2">{p.url ? <a href={p.url} target="_blank" rel="noopener noreferrer" className="text-brand-700 underline inline-flex items-center gap-1">Open <ExternalLink size={12} aria-hidden="true" /></a> : <span className="text-slate-400">—</span>}</td>
                    <td className="px-4 py-2 tabular-nums" data-testid="post-cost-cell">{p.cost ? money(p.cost, p.currency || vacancy.currency) : '—'}</td>
                    <td className="px-4 py-2">
                      <div className="flex flex-wrap justify-end gap-1.5">
                        {p.channel !== 'agency' && p.channel !== 'google' && (portal ? p.status !== 'live' : true) && p.status !== 'closed' && (
                          <button type="button" className="btn-secondary text-xs" onClick={() => openKit.mutate(p)} disabled={openKit.isPending} data-testid="post-kit"><QrCode size={14} /> Kit</button>
                        )}
                        {portal && p.status === 'live' && p.connected && (
                          <button type="button" className="btn-secondary text-xs" onClick={() => fetchApps.mutate(p)} disabled={fetchApps.isPending} data-testid="post-fetch">
                            {fetchApps.isPending && fetchApps.variables?.id === p.id ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />} Fetch Applicants
                          </button>
                        )}
                        <button type="button" className="btn-secondary text-xs" onClick={() => setEditing(p)} data-testid="post-edit"><Pencil size={14} /> Edit</button>
                        {p.status !== 'closed' && <button type="button" className="btn-secondary text-xs" onClick={() => setClosing(p)} data-testid="post-close"><XCircle size={14} /> Close</button>}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {posting && q.data && <PostDialog vacancyId={id} info={q.data} onClose={() => setPosting(false)} onKit={setKit} />}
      {kit && <KitDialog kit={kit} onClose={() => setKit(null)} />}
      {editing && <EditPost post={editing} onClose={() => setEditing(null)} />}
      {agencyOpen && <AgencyLinkDialog vacancyId={id} onClose={() => setAgencyOpen(false)} />}
      {closing && (
        <ConfirmDialog title={`Close the ${postLabel(closing)} post?`} confirmLabel="Close It" danger busy={close.isPending}
          onConfirm={() => close.mutate(closing)} onClose={() => setClosing(null)} testid="post-close-confirm">
          <p>{PORTALS.includes(closing.channel) && closing.status === 'live' && closing.connected
            ? 'It is taken down on the portal through its API.'
            : closing.channel === 'agency' ? 'Agency links for this vacancy stop taking submissions.' : 'It is marked closed here; take it down on the channel by hand if you posted it there.'}</p>
        </ConfirmDialog>
      )}
      {openKit.isPending && <span className="sr-only" role="status">Loading the kit</span>}
    </section>
  )
}
