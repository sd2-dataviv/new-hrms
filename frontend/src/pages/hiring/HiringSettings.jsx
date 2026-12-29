import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, ImageUp, Loader2, PenLine, Plus, Save, Trash2 } from 'lucide-react'
import { errorText, fieldErrors } from '../../services/errors'
import { checkForm, focusFirstError } from '../../services/validate'
import toast from 'react-hot-toast'
import api from '../../services/api'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'
import { errProps, FieldError, usePeople } from '../../components/journeyCommon'
import { splitErrors, FormError } from '../../components/expenseCommon'
import { Field, Switch, SYSTEM_REASONS } from '../../components/hiringCommon'
import SignaturePad from '../../components/SignaturePad'
import { useAuth } from '../../context/AuthContext'

// [key, label, hint, min, max, step]
const NUMBERS = [
  ['pool_months', 'Keep talent-pool people for (months)', 'after their last activity, when they agreed to the pool', 1, 120, 1],
  ['application_months', 'Keep other applicants for (months)', 'a one-off application, no pool consent', 1, 120, 1],
  ['deletion_notice_hours', 'Deletion notice (hours before)', 'they get a keep / delete link', 1, 720, 1],
  ['referral_wait_days', 'Referral bonus due after (days)', 'from the joiner’s first day', 0, 730, 1],
  ['low_confidence', 'Low-confidence resume reading', '0 to 1: below this, the resume goes to HR', 0, 1, 0.05],
  ['chat_per_hour', 'Chat messages per hour', 'per web chat or phone, against abuse', 1, 10000, 1],
]
// §70: the manager's and the panel's steps
const STEPS = [
  ['shortlist_sla_days', "Working Days for the Manager's Shortlist", 'from the day HR sends the applicants; then a reminder, then HR is told', 1, 10, 1],
  ['booking_notice_hours', "Minimum Notice for a Candidate's Booking", 'in hours: candidates book at least this far ahead', 0, 336, 1],
  ['offer_reply_days', 'Working Days to Answer an Offer', 'the default on each new offer', 1, 30, 1],
]
// §80 D2: the interview follow-ups (0 turns one off)
const FOLLOW = [
  ['panel_confirm_days', "Days Before for the Panel's Reply", 'each panel member says yes or no by then; then they and the recruiter get a reminder', 0, 14, 1],
  ['candidate_confirm_days', 'Days Before to Remind an Unconfirmed Candidate', 'a reminder with the confirm link', 0, 14, 1],
  ['form_due_days', 'Days After Booking for the Application Form', 'the form is due then; then a reminder', 0, 14, 1],
]
const HIRE = [['four_levels', 'Four Levels', 'Strong Yes, Yes, No, Strong No'], ['yes_no', 'Yes or No', 'as on the SOP rating sheet']]
const KINDS = { newspaper: 'Newspaper', job_board: 'Job Board', intranet: 'Intranet', other: 'Other' }
const SWITCHES = [
  ['advert_approval', 'The Hiring Manager Approves Each Advert', 'Before a job opens, its hiring manager (or the person standing in for them) approves the advert. A change to a live advert needs a new approval.'],
  ['offer_attach_jd', 'Attach the Job Description to Offers', 'The approved job description goes with the offer letter as its last page.'],
  ['panel_sees_pay', 'Panel Sees Expected Pay', "Off: interviewers see the candidate's answers and resume, not the pay they asked for."],
]
const KEYS = [...NUMBERS, ...STEPS, ...FOLLOW].map((n) => n[0]).concat(['assistant_name', 'consent_version', 'meera_knockout', ...SWITCHES.map((x) => x[0]), 'internal_tell_manager', 'hire_question'])
// routers/recruit.py SettingsIn: every field optional (empty keeps the saved value)
const RULES = {
  ...Object.fromEntries([...NUMBERS, ...STEPS, ...FOLLOW].map(([k, , , min, max, step]) => [k, { number: true, integer: step === 1, minNum: min, maxNum: max }])),
  assistant_name: { max: 40 },
  consent_version: { max: 20 },
}

let seq = 0
const rowKey = () => `r${++seq}`
const daysText = (h) => { const n = Number(h); if (!Number.isFinite(n) || n <= 0) return 'no notice: any open time'; if (n < 24) return `${n} hour${n === 1 ? '' : 's'}`; const d = Math.round((n / 24) * 10) / 10; return `about ${d} day${d === 1 ? '' : 's'}` }

// recruit_core.clean_rating_sheet: 1-20 traits; bands cover every total from traits x 1 to traits x 5, no gap or overlap
function sheetErrors(traits, bands) {
  const out = {}
  const seen = new Set()
  traits.forEach((t, i) => {
    const l = t.label.trim().toLowerCase()
    if (l.length < 2) out[`rating_sheet.traits.${i}`] = 'Name each trait'
    else if (seen.has(l)) out[`rating_sheet.traits.${i}`] = 'Each trait once'
    seen.add(l)
  })
  if (traits.length < 1 || traits.length > 20) out['rating_sheet.traits'] = '1 to 20 traits'
  bands.forEach((b, i) => {
    const lo = Number(b.min)
    const hi = Number(b.max)
    if (!b.label.trim() || String(b.min).trim() === '' || String(b.max).trim() === '' || !Number.isInteger(lo) || !Number.isInteger(hi) || lo > hi) out[`rating_sheet.bands.${i}`] = 'A name, and the lowest total not above the highest'
  })
  if (bands.length < 1 || bands.length > 10) out['rating_sheet.bands'] = '1 to 10 bands'
  else if (!Object.keys(out).some((k) => k.startsWith('rating_sheet.bands.')) && !cover(traits.length, bands)) out['rating_sheet.bands'] = `Bands from ${traits.length} to ${5 * traits.length} with no gap or overlap`
  return out
}
function cover(n, bands) {
  const s = [...bands].map((b) => ({ min: Number(b.min), max: Number(b.max) })).sort((a, b) => a.min - b.min)
  return s.length > 0 && s[0].min === n && s[s.length - 1].max === 5 * n && s.every((b, i) => i === 0 || s[i - 1].max + 1 === b.min)
}

function RatingSheetEditor({ traits, bands, setTraits, setBands, errs, busy }) {
  const n = traits.length
  const ok = n >= 1 && cover(n, bands)
  const upd = (list, set, i, patch) => set(list.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  return (
    <fieldset className="space-y-4 rounded-lg border border-slate-200 p-3" data-testid="hs-rating-sheet" disabled={busy}>
      <legend className="px-1 text-sm font-semibold text-slate-900">Joint Rating Sheet</legend>
      <p className="text-xs text-slate-500">For rounds rated on one joint sheet: each trait is rated 1 to 5 by the panel together; the total gives the band. A sheet already started keeps the traits it began with.</p>
      <div className="space-y-2">
        <p className="label !mb-0">Traits ({n})</p>
        <FieldError id="hs-traits-error" text={errs['rating_sheet.traits']} />
        <ol className="grid gap-2 sm:grid-cols-2">
          {traits.map((t, i) => {
            const err = errs[`rating_sheet.traits.${i}`]
            return (
              <li key={t._k} className="flex items-start gap-1.5" data-testid={`hs-trait-${i}`}>
                <span className="text-xs text-slate-500 pt-2.5 w-5 shrink-0 tabular-nums">{i + 1}.</span>
                <div className="flex-1 min-w-0">
                  <label className="sr-only" htmlFor={`hs-trait-${i}`}>Trait {i + 1}</label>
                  <input id={`hs-trait-${i}`} className="input" maxLength={80} value={t.label} onChange={(e) => upd(traits, setTraits, i, { label: e.target.value })} {...errProps(`hs-trait-${i}`, err)} />
                  <FieldError id={`hs-trait-${i}-error`} text={err} />
                </div>
                <button type="button" className="btn-icon text-slate-500 hover:text-red-600 hover:bg-slate-100" disabled={n <= 1} onClick={() => setTraits(traits.filter((_, j) => j !== i))}
                  aria-label={`Remove trait ${i + 1}: ${t.label || 'unnamed'}`} title="Remove the trait"><Trash2 size={14} /></button>
              </li>
            )
          })}
        </ol>
        {n < 20 && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setTraits([...traits, { _k: rowKey(), key: '', label: '' }])} data-testid="hs-trait-add"><Plus size={14} /> Add a Trait</button>}
      </div>
      <div className="space-y-2">
        <p className="label !mb-0">Bands</p>
        <p className={`text-xs flex items-center gap-1.5 ${ok ? 'text-emerald-700' : 'text-amber-800'}`} data-testid="hs-bands-cover">
          {ok ? <CheckCircle2 size={13} aria-hidden="true" /> : <AlertTriangle size={13} aria-hidden="true" />}
          Totals run from {n} to {5 * n}: {ok ? 'the bands cover every total.' : 'the bands must cover every total, with no gap or overlap.'}
        </p>
        <FieldError id="hs-bands-error" text={errs['rating_sheet.bands']} />
        <ul className="space-y-2">
          {bands.map((b, i) => {
            const err = errs[`rating_sheet.bands.${i}`]
            const id = `hs-band-${i}`
            return (
              <li key={b._k} className="flex items-start gap-1.5" data-testid={`hs-band-${i}`}>
                <div className="flex-1 min-w-0 grid gap-2 grid-cols-2 sm:grid-cols-[1fr_6rem_6rem]">
                  <div className="col-span-2 sm:col-span-1 min-w-0">
                    <label className="label" htmlFor={`${id}-label`}>Band {i + 1}</label>
                    <input id={`${id}-label`} className="input" maxLength={40} value={b.label} onChange={(e) => upd(bands, setBands, i, { label: e.target.value })} {...errProps(id, err)} />
                  </div>
                  <div>
                    <label className="label" htmlFor={`${id}-min`}>From</label>
                    <input id={`${id}-min`} type="number" inputMode="numeric" step="1" className="input" value={b.min} onChange={(e) => upd(bands, setBands, i, { min: e.target.value })} {...errProps(id, err)} />
                  </div>
                  <div>
                    <label className="label" htmlFor={`${id}-max`}>To</label>
                    <input id={`${id}-max`} type="number" inputMode="numeric" step="1" className="input" value={b.max} onChange={(e) => upd(bands, setBands, i, { max: e.target.value })} {...errProps(id, err)} />
                  </div>
                  <div className="col-span-2 sm:col-span-3 empty:hidden"><FieldError id={`${id}-error`} text={err} /></div>
                </div>
                <button type="button" className="btn-icon text-slate-500 hover:text-red-600 hover:bg-slate-100 mt-6" disabled={bands.length <= 1}
                  onClick={() => setBands(bands.filter((_, j) => j !== i))} aria-label={`Remove band ${i + 1}: ${b.label || 'unnamed'}`} title="Remove the band"><Trash2 size={14} /></button>
              </li>
            )
          })}
        </ul>
        {bands.length < 10 && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setBands([...bands, { _k: rowKey(), label: '', min: '', max: '' }])} data-testid="hs-band-add"><Plus size={14} /> Add a Band</button>}
      </div>
    </fieldset>
  )
}

function ReasonsEditor({ rows, setRows, errs, busy }) {
  return (
    <fieldset className="space-y-2 rounded-lg border border-slate-200 p-3" data-testid="hs-reasons" disabled={busy}>
      <legend className="px-1 text-sm font-semibold text-slate-900">Reasons for Not Going Ahead</legend>
      <p className="text-xs text-slate-500">Every rejection needs one. They stay inside HR: the regret letter never says the reason. Rename them freely; a reason already given, or one the system uses, can't be removed.</p>
      <FieldError id="hs-reasons-error" text={errs.reason_codes} />
      <ul className="space-y-2">
        {rows.map((r, i) => {
          const err = errs[`reason_codes.${i}`]
          const system = SYSTEM_REASONS.includes(r.code)
          return (
            <li key={r._k} className="flex items-start gap-1.5" data-testid={`hs-reason-${i}`}>
              <div className="flex-1 min-w-0">
                <label className="sr-only" htmlFor={`hs-reason-${i}`}>Reason {i + 1}</label>
                <input id={`hs-reason-${i}`} className="input" maxLength={60} value={r.label} placeholder="e.g. Salary expectation too high"
                  onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} {...errProps(`hs-reason-${i}`, err)} />
                <FieldError id={`hs-reason-${i}-error`} text={err} />
              </div>
              <button type="button" className="btn-icon text-slate-500 hover:text-red-600 hover:bg-slate-100" disabled={system} onClick={() => setRows(rows.filter((_, j) => j !== i))}
                aria-label={`Remove reason: ${r.label || 'unnamed'}`} title={system ? 'Used by the system: it stays' : 'Remove the reason'}><Trash2 size={14} /></button>
            </li>
          )
        })}
      </ul>
      {rows.length < 30 && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setRows([...rows, { _k: rowKey(), code: '', label: '' }])} data-testid="hs-reason-add"><Plus size={14} /> Add a Reason</button>}
    </fieldset>
  )
}

/* §80 D1: channels HR posts on by hand (a newspaper, the intranet, a job board), each with its usual run */
function ChannelsEditor({ rows, setRows, errs, busy }) {
  const upd = (i, patch) => setRows(rows.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  return (
    <fieldset className="space-y-2 rounded-lg border border-slate-200 p-3" data-testid="p14-rec-channels" disabled={busy}>
      <legend className="px-1 text-sm font-semibold text-slate-900">Posting Channels by Name</legend>
      <p className="text-xs text-slate-500">Channels you post on by hand, such as a newspaper, the intranet or a job board. A vacancy can go on several; each post runs this many days from the day it is posted (extend it on the post), and its own link and QR count its applicants.</p>
      <FieldError id="hs-channels-error" text={errs.posting_channels} />
      {rows.length > 0 && (
        <ul className="space-y-2">
          {rows.map((r, i) => {
            const id = `hs-ch-${i}`
            const nameErr = errs[`posting_channels.${i}.name`]
            const kindErr = errs[`posting_channels.${i}.kind`]
            const daysErr = errs[`posting_channels.${i}.run_days`]
            return (
              <li key={r._k} className="flex items-start gap-1.5" data-testid={`p14-rec-channel-${i}`}>
                <div className="flex-1 min-w-0 grid gap-2 grid-cols-2 sm:grid-cols-[1fr_9rem_7rem]">
                  <div className="col-span-2 sm:col-span-1 min-w-0">
                    <label className="label" htmlFor={`${id}-name`}>Channel {i + 1}</label>
                    <input id={`${id}-name`} className="input" maxLength={80} value={r.name} placeholder="e.g. Sunday Gleaner" onChange={(e) => upd(i, { name: e.target.value })}
                      data-testid={`p14-rec-channel-name-${i}`} {...errProps(`${id}-name`, nameErr)} />
                    <FieldError id={`${id}-name-error`} text={nameErr} />
                  </div>
                  <div>
                    <label className="label" htmlFor={`${id}-kind`}>Kind</label>
                    <select id={`${id}-kind`} className="input" value={r.kind} onChange={(e) => upd(i, { kind: e.target.value })} data-testid={`p14-rec-channel-kind-${i}`} {...errProps(`${id}-kind`, kindErr)}>
                      {Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    </select>
                    <FieldError id={`${id}-kind-error`} text={kindErr} />
                  </div>
                  <div>
                    <label className="label" htmlFor={`${id}-days`}>Run (Days)</label>
                    <input id={`${id}-days`} type="number" min="1" max="365" step="1" inputMode="numeric" className="input" value={r.run_days} onChange={(e) => upd(i, { run_days: e.target.value })}
                      data-testid={`p14-rec-channel-days-${i}`} {...errProps(`${id}-days`, daysErr)} />
                    <FieldError id={`${id}-days-error`} text={daysErr} />
                  </div>
                </div>
                <button type="button" className="btn-icon text-slate-500 hover:text-red-600 hover:bg-slate-100 mt-6" onClick={() => setRows(rows.filter((_, j) => j !== i))}
                  aria-label={`Remove channel: ${r.name || 'unnamed'}`} title="Remove the channel"><Trash2 size={14} /></button>
              </li>
            )
          })}
        </ul>
      )}
      {rows.length < 30 && <button type="button" className="btn-secondary text-xs py-1" onClick={() => setRows([...rows, { _k: rowKey(), name: '', kind: 'newspaper', run_days: '7' }])} data-testid="p14-rec-channel-add"><Plus size={14} /> Add a Channel</button>}
    </fieldset>
  )
}

/* §80 D4: the named signatory saves their own signature here; it goes on every regret letter */
function RegretSignature({ view, busy }) {
  const qc = useQueryClient()
  const { user } = useAuth()
  const pad = useRef(null)
  const [drawing, setDrawing] = useState('')
  const [err, setErr] = useState('')
  const done = (out, text) => { qc.setQueryData(['hiring', 'settings'], (d) => (d ? { ...d, regret_signatory: out } : d)); toast.success(text) }
  const save = useMutation({
    mutationFn: () => api.put('/api/recruit/regret-signature', { drawing }).then((r) => r.data),
    onSuccess: (out) => { pad.current?.clear(); setDrawing(''); done(out, 'Signature saved') },
    onError: (e) => setErr(fieldErrors(e).drawing || errorText(e, 'Could not save the signature')),
  })
  const remove = useMutation({
    mutationFn: () => api.delete('/api/recruit/regret-signature').then((r) => r.data),
    onSuccess: (out) => done(out, 'Signature removed'),
    onError: (e) => toast.error(errorText(e, 'Could not remove the signature')),
  })
  if (!view) return null
  const mine = view.person_id === user?.id
  return (
    <div className="space-y-2 rounded-lg bg-slate-50 p-3" data-testid="p14-rec-signature">
      <p className="text-sm text-slate-700" data-testid="p14-rec-signature-status">
        {view.has_signature ? <><CheckCircle2 size={14} className="inline me-1 text-emerald-700" aria-hidden="true" />Signature saved{view.signed_at ? ` on ${view.signed_at.slice(0, 10)}` : ''}: letters carry it.</>
          : mine ? 'Draw your signature to put it on regret letters.' : `Waiting for ${view.name || 'the signatory'} to save their signature (here, or in their My Profile); until then letters carry their name and title only.`}
        {!view.active && <span className="block text-amber-800">They no longer work here: letters are signed by the person rejecting, or Human Resources.</span>}
      </p>
      {mine && (
        <div className="space-y-2">
          <SignaturePad ref={pad} id="p14-rec-signature-pad" label="Your Signature" testid="p14-rec-signature-pad" error={err} disabled={save.isPending || busy}
            describedBy={err ? 'p14-rec-signature-pad-error' : undefined} onChange={(d) => { setDrawing(d); setErr('') }} />
          <FieldError id="p14-rec-signature-pad-error" text={err} />
          <button type="button" className="btn-secondary text-sm" disabled={save.isPending || busy} data-testid="p14-rec-signature-save"
            onClick={() => { if (!drawing) { setErr('Sign in the box'); return } save.mutate() }}>
            {save.isPending ? <Loader2 size={14} className="animate-spin" /> : <PenLine size={14} />} {save.isPending ? 'Saving…' : 'Save My Signature'}</button>
        </div>
      )}
      {view.has_signature && <button type="button" className="btn-secondary text-xs py-1" disabled={remove.isPending || busy} onClick={() => remove.mutate()} data-testid="p14-rec-signature-remove"><Trash2 size={13} /> Remove the Signature</button>}
    </div>
  )
}

const sheetOf = (traits, bands) => ({ traits: traits.map((t) => ({ ...(t.key ? { key: t.key } : {}), label: t.label.trim() })),
  bands: bands.map((b) => ({ label: b.label.trim(), min: Number(b.min), max: Number(b.max) })) })
const reasonsOf = (rows) => rows.map((r) => ({ ...(r.code ? { code: r.code } : {}), label: r.label.trim() }))
const channelsOf = (rows) => rows.map((r) => ({ name: r.name.trim(), kind: r.kind, run_days: String(r.run_days).trim() === '' ? null : Number(r.run_days) }))
const signerOf = (x) => ({ person_id: x?.person_id ? Number(x.person_id) : null, title: (x?.title || '').trim() })

function Form({ data }) {
  const qc = useQueryClient()
  const [v, setV] = useState(() => Object.fromEntries(KEYS.map((k) => [k, typeof data[k] === 'boolean' ? data[k] : String(data[k] ?? '')])))
  const [traits, setTraits] = useState(() => (data.rating_sheet?.traits || []).map((t) => ({ _k: rowKey(), key: t.key, label: t.label })))
  const [bands, setBands] = useState(() => (data.rating_sheet?.bands || []).map((b) => ({ _k: rowKey(), label: b.label, min: String(b.min), max: String(b.max) })))
  const [reasons, setReasons] = useState(() => (data.reason_codes || []).map((r) => ({ _k: rowKey(), code: r.code, label: r.label })))
  const [channels, setChannels] = useState(() => (data.posting_channels || []).map((c) => ({ _k: rowKey(), name: c.name, kind: c.kind, run_days: String(c.run_days ?? '') })))
  const [signer, setSigner] = useState(() => ({ person_id: data.regret_signatory?.person_id ? String(data.regret_signatory.person_id) : '', title: data.regret_signatory?.title || '' }))
  const people = usePeople()
  const hrPeople = (people.data || []).filter((p) => p.is_active !== false)            // §81: anyone working here, an SVP too
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const set = (k) => (e) => { const val = e.target.type === 'checkbox' ? e.target.checked : e.target.value; setV((x) => ({ ...x, [k]: val })); setErrs((x) => ({ ...x, [k]: '' })); setFormErr('') }
  const sheetChanged = JSON.stringify(sheetOf(traits, bands)) !== JSON.stringify(sheetOf(data.rating_sheet?.traits || [], (data.rating_sheet?.bands || []).map((b) => ({ ...b, min: String(b.min), max: String(b.max) }))))
  const reasonsChanged = JSON.stringify(reasonsOf(reasons)) !== JSON.stringify(reasonsOf(data.reason_codes || []))
  const channelsChanged = JSON.stringify(channelsOf(channels)) !== JSON.stringify(channelsOf((data.posting_channels || []).map((c) => ({ ...c, run_days: String(c.run_days ?? '') }))))
  const signerChanged = JSON.stringify(signerOf(signer)) !== JSON.stringify(signerOf(data.regret_signatory))
  const save = useMutation({
    mutationFn: () => api.put('/api/recruit/settings', {
      ...Object.fromEntries([...NUMBERS, ...STEPS, ...FOLLOW].map(([k]) => [k, v[k] === '' ? null : Number(v[k])])),
      assistant_name: v.assistant_name.trim() || null, consent_version: v.consent_version.trim() || null, meera_knockout: v.meera_knockout,
      ...Object.fromEntries(SWITCHES.map(([k]) => [k, !!v[k]])),
      internal_tell_manager: !!v.internal_tell_manager,
      hire_question: v.hire_question || null,
      ...(sheetChanged ? { rating_sheet: sheetOf(traits, bands) } : {}),
      ...(reasonsChanged ? { reason_codes: reasonsOf(reasons) } : {}),
      ...(channelsChanged ? { posting_channels: channelsOf(channels) } : {}),
      ...(signerChanged ? { regret_signatory: signerOf(signer) } : {}),
    }).then((r) => r.data),
    onSuccess: (out) => { qc.setQueryData(['hiring', 'settings'], out); qc.invalidateQueries({ queryKey: ['hiring', 'lookups'] }); toast.success('Hiring settings saved') },
    onError: (e) => {
      const x = splitErrors(e, (k) => KEYS.includes(k) || ['rating_sheet', 'reason_codes', 'posting_channels', 'regret_signatory'].some((p) => k.startsWith(p)), 'Could not save the settings')
      setErrs(x.fields); setFormErr(x.text); toast.error(x.toast); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = { ...checkForm(v, RULES), ...(sheetChanged ? sheetErrors(traits, bands) : {}) }
    if (reasonsChanged) reasons.forEach((r, i) => { if (r.label.trim().length < 2) local[`reason_codes.${i}`] = 'Name each reason' })
    if (channelsChanged) {
      const seen = new Set()
      channels.forEach((c, i) => {
        const n = c.name.trim().toLowerCase()
        const d = Number(c.run_days)
        if (n.length < 2) local[`posting_channels.${i}.name`] = 'Name the channel'
        else if (seen.has(n)) local[`posting_channels.${i}.name`] = 'Each channel once'
        seen.add(n)
        if (String(c.run_days).trim() !== '' && (!Number.isInteger(d) || d < 1 || d > 365)) local[`posting_channels.${i}.run_days`] = '1 to 365 days'
      })
    }
    if (signerChanged && signer.person_id && signer.title.trim().length < 2) local['regret_signatory.title'] = 'Their title, as printed on the letter'
    if (Object.keys(local).length) { setErrs(local); setFormErr(''); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  const listErrs = (prefix) => Object.fromEntries(Object.entries(errs).filter(([k]) => k.startsWith(prefix)))
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4 max-w-3xl" data-testid="hiring-settings">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="hs-assistant_name" label="Candidate assistant's name" hint="what candidates see in the chat" error={errs.assistant_name}>
          <input id="hs-assistant_name" className="input" maxLength={40} value={v.assistant_name} onChange={set('assistant_name')} disabled={busy} {...errProps('hs-assistant_name', errs.assistant_name)} />
        </Field>
        <Field id="hs-consent_version" label="Consent text version" hint="change it when the consent wording changes" error={errs.consent_version}>
          <input id="hs-consent_version" className="input" maxLength={20} value={v.consent_version} onChange={set('consent_version')} disabled={busy} {...errProps('hs-consent_version', errs.consent_version)} />
        </Field>
        {NUMBERS.map(([k, label, hint, min, max, step]) => (
          <Field key={k} id={`hs-${k}`} label={label} hint={hint} error={errs[k]}>
            <input id={`hs-${k}`} type="number" min={min} max={max} step={step} inputMode={step === 1 ? 'numeric' : 'decimal'} className="input" value={v[k]} onChange={set(k)} disabled={busy} {...errProps(`hs-${k}`, errs[k])} />
          </Field>
        ))}
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5" checked={v.meera_knockout} onChange={set('meera_knockout')} disabled={busy} data-testid="hs-meera-knockout" />
        <span>The assistant may end screening on a knock-out answer <span className="text-slate-500">(politely; the person stays in the pool if they agreed). Off: a knock-out goes to HR instead.</span></span>
      </label>

      <section className="space-y-4 pt-4 border-t border-slate-100" aria-labelledby="hs-steps-h" data-testid="hs-steps">
        <h2 id="hs-steps-h" className="text-sm font-semibold text-slate-900">Manager and Panel Steps</h2>
        <div className="space-y-4">
          {SWITCHES.map(([k, label, hint]) => (
            <Switch key={k} id={`hs-${k}`} label={label} hint={hint} checked={!!v[k]} disabled={busy} testid={`hs-${k.replace(/_/g, '-')}`}
              onChange={(on) => { setV((x) => ({ ...x, [k]: on })); setFormErr('') }} />
          ))}
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {STEPS.map(([k, label, hint, min, max]) => (
            <Field key={k} id={`hs-${k}`} label={label} error={errs[k]}>
              <input id={`hs-${k}`} type="number" min={min} max={max} step={1} inputMode="numeric" className="input" value={v[k]} onChange={set(k)} disabled={busy}
                aria-describedby={`hs-${k}-hint${errs[k] ? ` hs-${k}-error` : ''}`} aria-invalid={errs[k] ? true : undefined} data-testid={`hs-${k.replace(/_/g, '-')}`} />
              <p id={`hs-${k}-hint`} className="text-xs text-slate-500 mt-1">{k === 'booking_notice_hours' ? `${daysText(v[k])}; ${hint}` : hint}</p>
            </Field>
          ))}
        </div>
        <RatingSheetEditor traits={traits} bands={bands} errs={listErrs('rating_sheet')} busy={busy}
          setTraits={(x) => { setTraits(x); setErrs((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith('rating_sheet.traits') && k !== 'rating_sheet.bands'))) }}
          setBands={(x) => { setBands(x); setErrs((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith('rating_sheet.bands')))) }} />
        <ReasonsEditor rows={reasons} errs={listErrs('reason_codes')} busy={busy}
          setRows={(x) => { setReasons(x); setErrs((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith('reason_codes')))) }} />
      </section>

      <section className="space-y-4 pt-4 border-t border-slate-100" aria-labelledby="hs-follow-h" data-testid="p14-rec-follow">
        <h2 id="hs-follow-h" className="text-sm font-semibold text-slate-900">Interview Follow-ups</h2>
        <p className="text-xs text-slate-500">Reminders from the hiring job, once per interview time; 0 turns one off. When HR schedules inside the minimum notice above, they are warned and can go ahead with a reason (kept in the audit log).</p>
        <div className="grid gap-3 sm:grid-cols-3">
          {FOLLOW.map(([k, label, hint, min, max]) => (
            <Field key={k} id={`hs-${k}`} label={label} error={errs[k]}>
              <input id={`hs-${k}`} type="number" min={min} max={max} step={1} inputMode="numeric" className="input" value={v[k]} onChange={set(k)} disabled={busy}
                aria-describedby={`hs-${k}-hint${errs[k] ? ` hs-${k}-error` : ''}`} aria-invalid={errs[k] ? true : undefined} data-testid={`p14-rec-${k.replace(/_/g, '-')}`} />
              <p id={`hs-${k}-hint`} className="text-xs text-slate-500 mt-1">{hint}</p>
            </Field>
          ))}
        </div>
        <fieldset className="space-y-1.5" data-testid="p14-rec-hire-question" disabled={busy}>
          <legend className="label">"Would You Hire?" on Rating Sheets and Scorecards</legend>
          <div className="flex flex-wrap gap-2">
            {HIRE.map(([k, label, hint]) => (
              <label key={k} className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-sm cursor-pointer ${v.hire_question === k ? 'border-brand-600 bg-brand-50' : 'border-slate-200 hover:bg-slate-50'}`}>
                <input type="radio" name="hs-hire" className="mt-0.5" value={k} checked={v.hire_question === k} onChange={set('hire_question')} data-testid={`p14-rec-hire-${k}`} />
                <span><span className="font-medium">{label}</span><span className="block text-xs text-slate-500">{hint}</span></span>
              </label>
            ))}
          </div>
        </fieldset>
      </section>

      <section className="space-y-3 pt-4 border-t border-slate-100" aria-labelledby="hs-posting-h">
        <h2 id="hs-posting-h" className="sr-only">Posting Channels</h2>
        <ChannelsEditor rows={channels} errs={listErrs('posting_channels')} busy={busy}
          setRows={(x) => { setChannels(x); setErrs((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith('posting_channels')))) }} />
      </section>

      <section className="space-y-3 pt-4 border-t border-slate-100" aria-labelledby="hs-regret-h" data-testid="p14-rec-regret">
        <h2 id="hs-regret-h" className="text-sm font-semibold text-slate-900">Regret Letters</h2>
        <p className="text-xs text-slate-500">Who signs every regret letter: their name, the title below and their own saved signature. None chosen: the person rejecting signs, or Human Resources.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="hs-signer" label="Signed By" hint="anyone working here; they save their signature in My Profile" error={errs['regret_signatory.person_id']}>
            <select id="hs-signer" className="input" value={signer.person_id} disabled={busy || people.isLoading} data-testid="p14-rec-signer"
              onChange={(e) => { const p = hrPeople.find((x) => String(x.id) === e.target.value); setSigner({ person_id: e.target.value, title: e.target.value ? (p?.designation || signer.title) : '' }); setErrs((x) => ({ ...x, 'regret_signatory.person_id': '', 'regret_signatory.title': '' })) }}
              {...errProps('hs-signer', errs['regret_signatory.person_id'])}>
              <option value="">No one: today's rule</option>
              {signer.person_id && !hrPeople.some((p) => String(p.id) === signer.person_id) && <option value={signer.person_id}>{data.regret_signatory?.name || `#${signer.person_id}`}</option>}
              {hrPeople.map((p) => <option key={p.id} value={p.id}>{p.name}{p.designation ? ` (${p.designation})` : ''}</option>)}
            </select>
          </Field>
          <Field id="hs-signer-title" label="Title on the Letter" error={errs['regret_signatory.title']}>
            <input id="hs-signer-title" className="input" maxLength={100} value={signer.title} disabled={busy || !signer.person_id} placeholder="e.g. HR Manager" data-testid="p14-rec-signer-title"
              onChange={(e) => { setSigner((x) => ({ ...x, title: e.target.value })); setErrs((x) => ({ ...x, 'regret_signatory.title': '' })) }} {...errProps('hs-signer-title', errs['regret_signatory.title'])} />
          </Field>
        </div>
        {!signerChanged && <RegretSignature view={data.regret_signatory} busy={busy} />}
      </section>

      <section className="space-y-3 pt-4 border-t border-slate-100" aria-labelledby="hs-internal-h" data-testid="p11-hs-internal">
        <h2 id="hs-internal-h" className="text-sm font-semibold text-slate-900">Internal Applications</h2>
        <Switch id="hs-internal_tell_manager" label="Tell an Internal Applicant's Manager" checked={!!v.internal_tell_manager} disabled={busy} testid="p11-hs-internal-tell-manager"
          hint="When an employee applies for a job inside the company, their manager gets a notification. Off: only the job's recruiter is told."
          onChange={(on) => { setV((x) => ({ ...x, internal_tell_manager: on })); setFormErr('') }} />
      </section>

      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
        <div className="me-auto min-w-0"><FormError text={formErr} testid="hs-error" /></div>
        <button type="submit" className="btn-primary" disabled={busy} data-testid="hs-save">{busy ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} {busy ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  )
}

// a saved signature does not reset the form (only who signs and their title count)
const formKey = (d) => JSON.stringify({ ...d, regret_signatory: d.regret_signatory ? signerOf(d.regret_signatory) : null })

export default function HiringSettings() {
  const q = useQuery({ queryKey: ['hiring', 'settings'], queryFn: () => api.get('/api/recruit/settings').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">How long applicants' data is kept, how the candidate assistant behaves, and the hiring manager's and panel's steps. Only full HR can change these.</p>
      <Form key={formKey(q.data)} data={q.data} />
      <Logos />
    </div>
  )
}

// the logo on each company's careers page
function Logos() {
  const ents = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const [stamp, setStamp] = useState(Date.now())
  const up = useMutation({
    mutationFn: ({ id, file }) => { const f = new FormData(); f.append('file', file); return api.post(`/api/recruit/branding/${id}/logo`, f) },
    onSuccess: () => { toast.success('Logo saved'); setStamp(Date.now()) },
    onError: (e) => toast.error(errorText(e, 'Could not save the logo')),
  })
  const list = Array.isArray(ents.data) ? ents.data : (ents.data?.entities || [])
  if (!list.length) return null
  return (
    <section className="card p-4 space-y-3" data-testid="hs-logos">
      <h2 className="font-semibold">Careers Page Logo</h2>
      <p className="text-sm text-slate-500">PNG, JPG or WebP, up to 2 MB. Shown on the company's careers page.</p>
      {list.map((e) => (
        <div key={e.id} className="flex flex-wrap items-center gap-3">
          <img src={`/api/public/careers/${e.id}/logo?t=${stamp}`} alt="" className="h-10 w-auto max-w-[160px] object-contain"
            onError={(ev) => { ev.currentTarget.style.display = 'none' }} onLoad={(ev) => { ev.currentTarget.style.display = '' }} />
          <span className="text-sm me-auto min-w-0 [overflow-wrap:anywhere]">{e.name}</span>
          <label className="btn-secondary text-sm cursor-pointer">
            {up.isPending && up.variables?.id === e.id ? <Loader2 size={14} className="animate-spin" /> : <ImageUp size={14} />} Upload Logo
            <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" data-testid={`hs-logo-${e.id}`}
              onChange={(ev) => {
                const file = ev.target.files?.[0]
                ev.target.value = ''
                if (file && file.size > 2 * 1024 * 1024) toast.error('A PNG, JPG or WebP image up to 2 MB, please')
                else if (file) up.mutate({ id: e.id, file })
              }} />
          </label>
        </div>
      ))}
    </section>
  )
}
