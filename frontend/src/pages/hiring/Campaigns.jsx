import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Flag, Loader2, Pencil, Plus, Trash2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { money } from '../../services/money'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import EmptyState from '../../components/EmptyState'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../../services/validate'
import { Modal } from '../../components/salaryCommon'
import { fmtDay, todayIso } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Badge, CHANNELS, Field, Switch, cap, numOrNull, useVacancyList } from '../../components/hiringCommon'
import EmployeePick from '../../components/EmployeePick'
import { useEntities } from './channelsCommon'
import { req } from './interviewCommon'

/* §78 K: recruitment campaigns (HR). GET/POST /api/recruit/campaigns, GET/PUT /api/recruit/campaigns/{id} */

export const CAMPAIGN_STATUS = { planned: ['Planned', 'blue'], running: ['Running', 'green'], ended: ['Ended', 'slate'], cancelled: ['Cancelled', 'slate'] }
export function CampaignBadge({ status, testid }) {
  const [label, tone] = CAMPAIGN_STATUS[status] || [cap(status), 'slate']
  return <Badge tone={tone} testid={testid}>{label}</Badge>
}
export const CAMPAIGN_KEYS = [['hiring', 'campaigns'], ['hiring', 'campaign']]
const FIELDS = ['entity_id', 'name', 'purpose', 'starts_on', 'ends_on', 'budget', 'channel_budget', 'owner_id', 'vacancy_ids', 'date_reason', 'close_posts']

/* Make or change a campaign: dates, budget in all and per channel, its vacancies and its owner */
export function CampaignDialog({ campaign, onClose, onSaved }) {
  const qc = useQueryClient()
  const entities = useEntities()
  const vacs = useVacancyList({})
  const [start] = useState(() => (campaign
    ? { entity_id: String(campaign.entity_id), name: campaign.name, purpose: campaign.purpose || '', starts_on: campaign.starts_on, ends_on: campaign.ends_on,
      budget: campaign.budget ?? '', channels: Object.entries(campaign.channel_budget || {}).map(([channel, amount]) => ({ channel, amount: String(amount) })),
      owner_id: campaign.owner_id ? String(campaign.owner_id) : '', vacancy_ids: campaign.vacancy_ids || [], close_posts: campaign.close_posts, date_reason: '' }
    : { entity_id: '', name: '', purpose: '', starts_on: todayIso(), ends_on: '', budget: '', channels: [], owner_id: '', vacancy_ids: [], close_posts: true, date_reason: '' }))
  const [v, setV] = useState(start)
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const set = (k) => (e) => { const val = e?.target ? e.target.value : e; setV((x) => ({ ...x, [k]: val })); setErrs((x) => ({ ...x, [k]: '' })); setErr('') }
  const companies = (entities.data || []).filter((x) => x.is_active)
  const entityId = campaign ? campaign.entity_id : Number(v.entity_id) || (companies.find((x) => x.is_default) || companies[0])?.id
  const currency = campaign?.currency || companies.find((x) => x.id === entityId)?.currency || 'INR'
  const choices = (vacs.data || []).filter((x) => (!entityId || x.entity_id === entityId) && (!['closed', 'filled'].includes(x.status) || v.vacancy_ids.includes(x.id)))
  const toggle = (id) => setV((x) => ({ ...x, vacancy_ids: x.vacancy_ids.includes(id) ? x.vacancy_ids.filter((y) => y !== id) : [...x.vacancy_ids, id] }))
  const later = campaign?.status === 'running' && v.ends_on && v.ends_on > campaign.ends_on
  const used = new Set(v.channels.map((c) => c.channel))
  const settings = useQuery({ queryKey: ['hiring', 'settings'], queryFn: () => api.get('/api/recruit/settings').then((r) => r.data), staleTime: 60_000 })
  const options = [...Object.entries(CHANNELS), ...(settings.data?.posting_channels || []).map((c) => [c.name, c.name])]     // §80 D1: by name too
  const setRow = (i, k, val) => { setV((x) => ({ ...x, channels: x.channels.map((c, j) => (j === i ? { ...c, [k]: val } : c)) })); setErrs((x) => ({ ...x, channel_budget: '' })) }
  const close = () => confirmDiscard(JSON.stringify(v) !== JSON.stringify(start)) && onClose()
  const save = useMutation({
    mutationFn: () => {
      const body = {
        name: v.name.trim(), purpose: v.purpose.trim() || null, starts_on: v.starts_on, ends_on: v.ends_on, budget: numOrNull(v.budget),
        channel_budget: Object.fromEntries(v.channels.filter((c) => c.channel && c.amount !== '').map((c) => [c.channel, Number(c.amount)])),
        vacancy_ids: v.vacancy_ids, close_posts: v.close_posts, ...(v.owner_id ? { owner_id: Number(v.owner_id) } : {}),
        ...(later ? { date_reason: v.date_reason.trim() } : {}),
      }
      return (campaign ? api.put(`/api/recruit/campaigns/${campaign.id}`, body)
        : api.post('/api/recruit/campaigns', { ...body, ...(v.entity_id ? { entity_id: Number(v.entity_id) } : {}) })).then((r) => r.data)
    },
    onSuccess: (c) => { CAMPAIGN_KEYS.forEach((k) => qc.invalidateQueries({ queryKey: k })); toast.success(campaign ? 'Campaign saved' : 'Campaign made'); onSaved?.(c); onClose() },
    onError: (e) => { const x = splitErrors(e, FIELDS, 'Could not save the campaign'); setErrs(x.fields); setErr(x.text); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const es = checkForm(v, {
      name: { required: true, requiredText: 'Name the campaign', min: 2, max: 120 },
      purpose: { max: 1000 },
      starts_on: { required: true, requiredText: 'The day it starts' },
      ends_on: { required: true, requiredText: 'The day it ends', ...(campaign ? {} : { minDate: todayIso(), minDateText: 'Today or later' }) },
      budget: { number: true, minNum: 0, maxNum: 1_000_000_000 },
      ...(later ? { date_reason: { required: true, requiredText: 'Say why the end date moves', min: 3, max: 300 } } : {}),
    })
    if (!es.ends_on && v.starts_on && v.ends_on && v.ends_on < v.starts_on) es.ends_on = 'On or after the day it starts'
    const bad = v.channels.find((c) => !c.channel || c.amount === '' || !(Number(c.amount) >= 0))
    if (bad) es.channel_budget = 'Pick each channel and give its budget (0 or more)'
    if (Object.keys(es).length) { setErrs(es); focusFirstError(); return }
    save.mutate()
  }
  const f = (k, label, input, hint, required) => <Field id={`cp-${k}`} label={label} hint={hint} error={errs[k]} required={required}>{input}</Field>
  return (
    <Modal title={campaign ? `Edit ${campaign.name}` : 'New Campaign'} titleId="campaign-title" onClose={close} testid="campaign-dialog" wide>
      <form className="space-y-4" noValidate onSubmit={submit}>
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
          {!campaign && companies.length > 1 && f('entity_id', 'Company', (
            <select id="cp-entity_id" className="input" value={v.entity_id} onChange={(e) => { set('entity_id')(e); setV((x) => ({ ...x, vacancy_ids: [] })) }} {...invalidProps('cp-entity_id', errs.entity_id)}>
              <option value="">The main company</option>
              {companies.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          ))}
          <div className={!campaign && companies.length > 1 ? 'lg:col-span-3' : 'sm:col-span-2 lg:col-span-4'}>{f('name', req('Name'), (
            <input id="cp-name" className="input" maxLength={120} value={v.name} onChange={set('name')} placeholder="Diwali hiring" data-testid="campaign-name" {...invalidProps('cp-name', errs.name)} />
          ))}</div>
          <div className="sm:col-span-2 lg:col-span-4">{f('purpose', 'Purpose', (
            <textarea id="cp-purpose" className="input" rows={2} maxLength={1000} value={v.purpose} onChange={set('purpose')} placeholder="Forty operators before the season" data-testid="campaign-purpose" {...invalidProps('cp-purpose', errs.purpose)} />
          ), 'optional')}</div>
          {f('starts_on', req('Starts'), <input id="cp-starts_on" type="date" className="input" value={v.starts_on} onChange={set('starts_on')} data-testid="campaign-starts" {...invalidProps('cp-starts_on', errs.starts_on)} />)}
          {f('ends_on', req('Ends'), <input id="cp-ends_on" type="date" className="input" min={v.starts_on || undefined} value={v.ends_on} onChange={set('ends_on')} data-testid="campaign-ends" {...invalidProps('cp-ends_on', errs.ends_on)} />)}
          {f('budget', `Budget (${currency})`, (
            <input id="cp-budget" type="number" min="0" step="any" inputMode="decimal" className="input" value={v.budget} onChange={set('budget')} data-testid="campaign-budget" {...invalidProps('cp-budget', errs.budget)} />
          ), 'in all, optional')}
          {f('owner_id', 'Owner', (
            <EmployeePick id="cp-owner_id" value={v.owner_id} onChange={(e) => set('owner_id')(e.target.value)} roles="admin" placeholder={campaign ? 'Choose…' : 'Me'} testid="campaign-owner"
              searchLabel="Search HR people" {...invalidProps('cp-owner_id', errs.owner_id)} />
          ), 'told when it ends')}
          {later && (
            <div className="sm:col-span-2 lg:col-span-4">{f('date_reason', req('Why the End Date Moves'), (
              <input id="cp-date_reason" className="input" maxLength={300} value={v.date_reason} onChange={set('date_reason')} placeholder="Few applicants so far" data-testid="campaign-date-reason" {...invalidProps('cp-date_reason', errs.date_reason)} />
            ), 'kept in its history')}</div>
          )}
        </div>
        <fieldset className="space-y-2">
          <legend className="label">Budget per Channel <span className="font-normal text-slate-400">(optional)</span></legend>
          {v.channels.length > 0 && (
            <ul className="space-y-2" data-testid="campaign-channels">
              {v.channels.map((c, i) => (
                <li key={i} className="flex flex-wrap items-center gap-2">
                  <label className="sr-only" htmlFor={`cp-ch-${i}`}>Channel {i + 1}</label>
                  <select id={`cp-ch-${i}`} className="input w-auto min-w-[10rem]" value={c.channel} onChange={(e) => setRow(i, 'channel', e.target.value)} data-testid="campaign-channel">
                    <option value="">Choose…</option>
                    {c.channel && !options.some(([k]) => k === c.channel) && <option value={c.channel}>{c.channel}</option>}
                    {options.filter(([k]) => k === c.channel || !used.has(k)).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                  <label className="sr-only" htmlFor={`cp-amt-${i}`}>Budget for channel {i + 1}</label>
                  <input id={`cp-amt-${i}`} type="number" min="0" step="any" inputMode="decimal" className="input w-36" value={c.amount} placeholder={currency}
                    onChange={(e) => setRow(i, 'amount', e.target.value)} data-testid="campaign-channel-amount" />
                  <button type="button" className="btn-icon text-slate-500 hover:bg-slate-100" aria-label={`Remove channel ${i + 1}`} title="Remove"
                    onClick={() => setV((x) => ({ ...x, channels: x.channels.filter((_, j) => j !== i) }))}><Trash2 size={15} aria-hidden="true" /></button>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="btn-secondary text-sm" onClick={() => setV((x) => ({ ...x, channels: [...x.channels, { channel: '', amount: '' }] }))} data-testid="campaign-channel-add">
            <Plus size={14} aria-hidden="true" /> Add Channel</button>
          {errs.channel_budget && <p className="field-error" role="alert">{errs.channel_budget}</p>}
        </fieldset>
        <fieldset>
          <legend className="label">Vacancies</legend>
          {vacs.isLoading ? <LoadingSpinner /> : choices.length === 0 ? <p className="text-sm text-slate-500">No open vacancies in this company yet: a campaign with none shows zeros.</p> : (
            <ul className="relative grid gap-1 sm:grid-cols-2 max-h-48 overflow-y-auto scroll-thin" data-testid="campaign-vacancies">
              {choices.map((x) => (
                <li key={x.id}>
                  <label className="flex items-center gap-2 rounded-md border border-slate-200 px-2.5 min-h-10 text-sm cursor-pointer">
                    <input type="checkbox" checked={v.vacancy_ids.includes(x.id)} onChange={() => toggle(x.id)} /> <span className="min-w-0 [overflow-wrap:anywhere]">{x.title} <span className="font-mono text-xs text-slate-500" dir="ltr">{x.code}</span></span>
                  </label>
                </li>
              ))}
            </ul>
          )}
          {errs.vacancy_ids && <p className="field-error" role="alert">{errs.vacancy_ids}</p>}
        </fieldset>
        <Switch id="cp-close-posts" label="Close Its Live Posts at the End" checked={v.close_posts} onChange={(x) => setV((y) => ({ ...y, close_posts: x }))} testid="campaign-close-posts"
          hint="A vacancy that is also in another running campaign keeps its posts." />
        <FormError text={err} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="campaign-save">{save.isPending ? <><Loader2 size={15} className="animate-spin" aria-hidden="true" /> Saving…</> : 'Save'}</button>
        </div>
      </form>
    </Modal>
  )
}

export default function Campaigns() {
  const navigate = useNavigate()
  const [status, setStatus] = useState('')
  const [editing, setEditing] = useState(null)
  const params = status ? { status } : {}
  const q = useQuery({ queryKey: ['hiring', 'campaigns', params], queryFn: () => api.get('/api/recruit/campaigns', { params }).then((r) => r.data) })
  const rows = q.data || []
  return (
    <div className="space-y-4" data-testid="campaigns-page">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="cp-f-status">Status</label>
          <select id="cp-f-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="campaigns-status">
            <option value="">All</option>
            {Object.entries(CAMPAIGN_STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        <button type="button" className="btn-primary ms-auto" onClick={() => setEditing('new')} data-testid="campaign-new"><Plus size={16} aria-hidden="true" /> New Campaign</button>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : rows.length === 0 ? (
        <div className="card"><EmptyState icon={Flag} testid="campaigns-empty" title={status ? 'No Campaigns With This Status' : 'No Campaigns Yet'}
          text="A campaign is a push for some vacancies over some dates, with a budget per channel: its applications, spend and hires are counted together."
          action={<button type="button" className="btn-secondary" onClick={() => setEditing('new')}><Plus size={16} aria-hidden="true" /> New Campaign</button>} /></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[900px] text-sm" data-testid="campaigns-table">
            <thead className="table-head"><tr>
              {['Campaign', 'Dates', 'Status'].map((h) => <th key={h} scope="col" className="px-4 py-3 text-start font-medium">{h}</th>)}
              {['Budget', 'Spend', 'Applications', 'Hired', 'Per Hire'].map((h) => <th key={h} scope="col" className="px-4 py-3 text-end font-medium">{h}</th>)}
              <th scope="col" className="px-4 py-3"><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50 cursor-pointer" onClick={() => navigate(`/hiring/campaigns/${c.id}`)} data-testid="campaign-row">
                  <td className="px-4 py-3">
                    <Link to={`/hiring/campaigns/${c.id}`} className="font-medium text-slate-900 hover:text-brand-700 [overflow-wrap:anywhere]" onClick={(e) => e.stopPropagation()}>{c.name}</Link>
                    <div className="text-xs text-slate-500">{c.vacancy_ids.length} vacanc{c.vacancy_ids.length === 1 ? 'y' : 'ies'}{c.owner_name ? ` · ${c.owner_name}` : ''}</div>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">{fmtDay(c.starts_on)} – {fmtDay(c.ends_on)}</td>
                  <td className="px-4 py-3"><CampaignBadge status={c.status} /></td>
                  <td className="px-4 py-3 text-end tabular-nums whitespace-nowrap">{c.summary.budget == null ? '—' : money(c.summary.budget, c.currency)}</td>
                  <td className={`px-4 py-3 text-end tabular-nums whitespace-nowrap ${c.summary.budget != null && c.summary.spend > c.summary.budget ? 'font-medium text-red-700' : ''}`}>{money(c.summary.spend, c.currency)}</td>
                  <td className="px-4 py-3 text-end tabular-nums">{c.summary.applications}</td>
                  <td className="px-4 py-3 text-end tabular-nums">{c.summary.hired}</td>
                  <td className="px-4 py-3 text-end tabular-nums whitespace-nowrap">{c.summary.cost_per_hire == null ? '—' : money(c.summary.cost_per_hire, c.currency)}</td>
                  <td className="px-4 py-3 text-end">
                    {['planned', 'running'].includes(c.status) && (
                      <button type="button" className="btn-icon text-slate-500 hover:bg-slate-100" aria-label={`Edit ${c.name}`} title="Edit"
                        onClick={(e) => { e.stopPropagation(); setEditing(c) }} data-testid="campaign-edit"><Pencil size={15} aria-hidden="true" /></button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && <CampaignDialog campaign={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onSaved={(c) => editing === 'new' && navigate(`/hiring/campaigns/${c.id}`)} />}
    </div>
  )
}
