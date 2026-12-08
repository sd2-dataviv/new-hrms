import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { Search, Loader2, Send, CheckCircle2, AlertTriangle, Users } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { checkForm, focusFirstError } from '../../services/validate'
import { errProps, fmtDay } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Badge, Field, Empty, CHANNELS, csv, numOrNull, useVacancyList } from '../../components/hiringCommon'

// routers/recruit.py PoolSearchIn
const RULES = { q: { max: 500 }, location: { max: 100 }, min_experience: { number: true, minNum: 0, maxNum: 60 } }

function ScoreBar({ value }) {
  const v = Math.max(0, Math.min(100, Math.round(value || 0)))
  return (
    <div className="flex items-center gap-2 w-28">
      <div className="h-1.5 flex-1 rounded-full bg-slate-100 overflow-hidden" role="meter" aria-valuenow={v} aria-valuemin={0} aria-valuemax={100} aria-label="Match">
        <div className={`h-full rounded-full ${v >= 70 ? 'bg-emerald-500' : v >= 40 ? 'bg-amber-500' : 'bg-slate-400'}`} style={{ width: `${v}%` }} />
      </div>
      <span className="text-xs tabular-nums text-slate-700 w-7 text-end">{v}</span>
    </div>
  )
}

/* Past applicants like a vacancy (or words, skills); invite those who agreed to be contacted. */
export default function TalentPool() {
  const vacancies = useVacancyList({})
  const all = vacancies.data || []
  const [v, setV] = useState({ vacancy_id: '', q: '', location: '', min_experience: '', skills: '', consent_only: false })
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [picked, setPicked] = useState(new Set())
  const [inviteTo, setInviteTo] = useState('')
  const [sent, setSent] = useState(null)
  const set = (k) => (e) => { const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV((x) => ({ ...x, [k]: val })); setErrs({}); setFormErr('') }
  const search = useMutation({
    mutationFn: () => api.post('/api/recruit/pool/search', {
      vacancy_id: v.vacancy_id ? Number(v.vacancy_id) : null, q: v.q.trim() || null, location: v.location.trim() || null,
      min_experience: numOrNull(v.min_experience), skills: csv(v.skills), consent_only: v.consent_only, limit: 100,
    }).then((r) => r.data),
    onSuccess: () => { setPicked(new Set()); setSent(null); setInviteTo((x) => x || v.vacancy_id) },
    onError: (e) => { const x = splitErrors(e, ['q', 'vacancy_id', 'location', 'min_experience', 'skills'], 'Could not search the talent pool'); setErrs(x.fields); setFormErr(x.text); toast.error(x.toast); focusFirstError() },
  })
  const invite = useMutation({
    mutationFn: () => api.post('/api/recruit/pool/invite', { vacancy_id: Number(inviteTo), applicant_ids: [...picked] }).then((r) => r.data),
    onSuccess: (out) => { setSent(out); setPicked(new Set()); toast.success(`${out.sent.length} invited${out.skipped.length ? `, ${out.skipped.length} skipped` : ''}`) },
    onError: (e) => toast.error(errorText(e, 'Could not send the invitations')),
  })
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, RULES)
    if (!local.q && !v.vacancy_id && !v.q.trim() && !csv(v.skills).length) local.q = 'Pick a vacancy, or type what you look for'
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    search.mutate()
  }
  const res = search.data
  const items = res?.items || []
  const selectable = (r) => r.pool_consent && !(r.already_applied && String(res?.vacancy_id) === inviteTo)
  const names = Object.fromEntries(items.map((r) => [r.id, r.name]))
  const openVacs = all.filter((x) => x.status === 'open')
  const toggle = (id) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const allPickable = items.filter(selectable).map((r) => r.id)
  return (
    <div className="space-y-4">
      <form onSubmit={submit} noValidate className="card p-4 space-y-3" data-testid="pool-search">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field id="tp-vacancy" label="People like this vacancy" className="sm:col-span-3">
            <select id="tp-vacancy" className="input" value={v.vacancy_id} onChange={set('vacancy_id')} data-testid="pool-vacancy">
              <option value="">No vacancy: search by words and skills</option>
              {all.map((x) => <option key={x.id} value={x.id}>{x.code} · {x.title}{x.location ? ` · ${x.location}` : ''} ({x.status})</option>)}
            </select>
          </Field>
          <Field id="tp-q" label="Words" hint="e.g. TIG welding stainless" error={errs.q} className="sm:col-span-2">
            <input id="tp-q" className="input" maxLength={500} value={v.q} onChange={set('q')} {...errProps('tp-q', errs.q)} data-testid="pool-q" />
          </Field>
          <Field id="tp-location" label="City" error={errs.location}>
            <input id="tp-location" className="input" maxLength={100} value={v.location} onChange={set('location')} {...errProps('tp-location', errs.location)} />
          </Field>
          <Field id="tp-skills" label="Must have skills" hint="commas between" error={errs.skills} className="sm:col-span-2">
            <input id="tp-skills" className="input" value={v.skills} onChange={set('skills')} {...errProps('tp-skills', errs.skills)} />
          </Field>
          <Field id="tp-exp" label="Experience (years, at least)" error={errs.min_experience}>
            <input id="tp-exp" type="number" min="0" max="60" step="0.5" inputMode="decimal" className="input" value={v.min_experience} onChange={set('min_experience')} {...errProps('tp-exp', errs.min_experience)} />
          </Field>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.consent_only} onChange={set('consent_only')} /> Only people who agreed to be contacted</label>
          <span className="me-auto" />
          <FormError text={formErr} />
          <button type="submit" className="btn-primary" disabled={search.isPending} data-testid="pool-search-go">
            {search.isPending ? <Loader2 size={15} className="animate-spin" /> : <Search size={15} />} {search.isPending ? 'Searching…' : 'Search'}
          </button>
        </div>
      </form>

      {res && (
        <section className="space-y-3" aria-labelledby="tp-res-h">
          <div className="flex flex-wrap items-center gap-2">
            <h3 id="tp-res-h" className="text-sm font-semibold text-slate-900 me-auto">
              {res.total} found{res.total > items.length ? ` (best ${items.length} shown)` : ''}
              <span className="ms-2 font-normal text-slate-500">{res.method === 'embeddings' ? 'ranked by profile similarity (AI) and keywords' : 'ranked by keywords (the AI model did not answer)'}</span>
            </h3>
          </div>
          {items.length === 0 ? <Empty icon={Users} title="Nobody Matches" text={`Try fewer words or skills, or another vacancy${v.consent_only ? ', or include people who did not agree to be contacted' : ''}.`} /> : (
            <>
              <div className="card p-3 flex flex-wrap items-end gap-2" data-testid="pool-invite-bar">
                <label className="flex items-center gap-2 text-sm min-h-10 me-2">
                  <input type="checkbox" checked={allPickable.length > 0 && allPickable.every((id) => picked.has(id))} disabled={!allPickable.length}
                    onChange={(e) => setPicked(e.target.checked ? new Set(allPickable) : new Set())} /> Select all who agreed
                </label>
                <div className="flex-1 min-w-[14rem]">
                  <label className="label" htmlFor="tp-invite-to">Invite to (an open vacancy)</label>
                  <select id="tp-invite-to" className="input" value={inviteTo} onChange={(e) => setInviteTo(e.target.value)} data-testid="pool-invite-to">
                    <option value="">Choose…</option>
                    {openVacs.map((x) => <option key={x.id} value={x.id}>{x.code} · {x.title}</option>)}
                  </select>
                </div>
                <button type="button" className="btn-primary" disabled={!picked.size || !inviteTo || invite.isPending} onClick={() => invite.mutate()} data-testid="pool-invite">
                  {invite.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />} Invite {picked.size || ''}
                </button>
              </div>
              {sent && (
                <div className="card p-3 text-sm space-y-1" role="status" data-testid="pool-invite-result">
                  <p className="flex items-center gap-1.5 text-emerald-700"><CheckCircle2 size={14} aria-hidden="true" /> Sent to {sent.sent.length}: {sent.sent.map((id) => names[id] || `#${id}`).join(', ') || 'nobody'}</p>
                  {sent.skipped.length > 0 && (
                    <div className="text-amber-800">
                      <p className="flex items-center gap-1.5"><AlertTriangle size={14} aria-hidden="true" /> Skipped {sent.skipped.length}:</p>
                      <ul className="ms-6 list-disc">{sent.skipped.map((x) => <li key={x.id}>{names[x.id] || `#${x.id}`}: {x.reason}</li>)}</ul>
                    </div>
                  )}
                </div>
              )}
              <ul className="space-y-2">
                {items.map((r) => {
                  const can = selectable(r)
                  return (
                    <li key={r.id} className="card p-3 flex items-start gap-3" data-testid="pool-result">
                      <input type="checkbox" className="mt-1" checked={picked.has(r.id)} disabled={!can} onChange={() => toggle(r.id)}
                        aria-label={can ? `Select ${r.name}` : `${r.name} can't be invited`} title={can ? '' : r.pool_consent ? 'Already applied to this vacancy' : 'Did not agree to be contacted about other jobs'} />
                      <div className="flex-1 min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Link to={`/hiring/applicants/${r.id}`} className="font-medium text-slate-900 hover:text-brand-700 min-w-0 [overflow-wrap:anywhere]">{r.name}</Link>
                          {r.pool_consent ? <Badge tone="green" testid="pool-consent">Agreed to contact</Badge> : <Badge testid="pool-consent">No consent</Badge>}
                          {r.already_applied && <Badge tone="blue">Already applied</Badge>}
                          {r.former_employee && <Badge tone="amber">Worked here before</Badge>}
                          <span className="me-auto" />
                          <ScoreBar value={r.score} />
                        </div>
                        <p className="text-xs text-slate-500">{[r.city, r.experience_years !== null && r.experience_years !== undefined ? `${r.experience_years} years` : null, CHANNELS[r.source] || r.source,
                          r.last_activity_at ? `active ${fmtDay(r.last_activity_at)}` : null].filter(Boolean).join(' · ')}</p>
                        {r.skills?.length > 0 && <p className="text-xs text-slate-600 truncate" title={r.skills.join(', ')}>{r.skills.join(', ')}</p>}
                        {r.why?.length > 0 && <p className="text-xs text-slate-700"><span className="text-slate-500">Why:</span> {r.why.join('; ')}</p>}
                      </div>
                    </li>
                  )
                })}
              </ul>
            </>
          )}
        </section>
      )}
    </div>
  )
}
