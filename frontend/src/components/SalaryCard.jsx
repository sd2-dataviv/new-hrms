import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Calculator, Loader2, Save, Send, Pencil } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { FieldError, errProps, fmtDay, todayIso } from './journeyCommon'
import { splitErrors, FormError } from './expenseCommon'
import { monthLabel, thisMonth } from './jobCommon'
import { checkForm, focusFirstError, confirmDiscard, isoDaysFromToday } from '../services/validate'
import { BreakupTable, TakeHome, Modal, WarnBox, useStructures, useSalaryRefresh, TODAYS_RULE } from './salaryCommon'

const BACK = '__today'

function AssignForm({ employeeId, view, onClose }) {
  const refresh = useSalaryRefresh()
  const list = useStructures(false)
  const cur = view.currency || 'INR'
  const onOne = !!view.structure
  const [v, setV] = useState(() => ({
    structure_id: onOne ? String(view.structure.id) : '', from_month: thisMonth(), ctc_annual: '', note: '',
    overrides: Object.fromEntries(Object.entries(view.overrides || {}).map(([k, x]) => [k, String(x)])),
  }))
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const back = v.structure_id === BACK
  const chosen = (list.data || []).find((s) => String(s.id) === v.structure_id)
  const settable = (chosen?.components || []).filter((c) => !['balance', 'statutory'].includes(c.calc))
  const todayGross = onOne ? view.monthly_salary : view.today_rule?.gross
  const save = useMutation({
    mutationFn: () => {
      const body = back ? { structure_id: null, from_month: v.from_month, note: v.note.trim() || null } : {
        structure_id: Number(v.structure_id), from_month: v.from_month, note: v.note.trim() || null,
        ...(v.ctc_annual !== '' ? { ctc_annual: Number(v.ctc_annual) } : {}),
        overrides: Object.fromEntries(settable.filter((c) => v.overrides[c.code] !== undefined && v.overrides[c.code] !== '')
          .map((c) => [c.code, Number(v.overrides[c.code])])),
      }
      return api.put(`/api/salary/employees/${employeeId}/structure`, body).then((r) => r.data)
    },
    // 39 BUG-01: a later month is scheduled, so the reply still shows today's pay: name what was chosen
    onSuccess: () => {
      toast.success(back ? `Back on today's rule from ${monthLabel(v.from_month)}`
        : `On ${chosen?.name || 'the structure'} from ${monthLabel(v.from_month)}${v.from_month > thisMonth() ? ' (scheduled)' : ''}`)
      refresh(); onClose()
    },
    onError: (e) => {
      const x = splitErrors(e, (k) => ['structure_id', 'ctc_annual', 'from_month', 'note'].includes(k) || k.startsWith('overrides.'), 'Could not save it')
      setErrs(x.fields)
      setFormErr(x.text)
      focusFirstError()
    },
  })
  const set = (f) => (e) => { setDirty(true); setV((x) => ({ ...x, [f]: e.target.value })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }
  const setOv = (code) => (e) => {
    const val = e.target.value
    setDirty(true)
    setV((x) => ({ ...x, overrides: { ...x.overrides, [code]: val } }))
    setErrs((x) => ({ ...x, [`overrides.${code}`]: '' }))
  }
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, {
      structure_id: { required: true, requiredText: 'Choose a structure' },
      from_month: { required: true, requiredText: 'A month', minDate: '2000-01', maxDate: '2100-12', minDateText: 'A month', maxDateText: 'A month' },
      ...(back ? {} : { ctc_annual: { number: true, minNum: 0 } }),
      note: { max: 300 },
    })
    if (!local.from_month && !/^\d{4}-\d{2}$/.test(v.from_month)) local.from_month = 'A month'
    if (!back) for (const c of settable) {
      const x = v.overrides[c.code]
      if (x !== undefined && x !== '' && !(Number(x) >= 0)) local[`overrides.${c.code}`] = '0 or more'
    }
    if (Object.keys(local).length) { setErrs(local); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  return (
    <Modal title={onOne ? 'Change the Salary Structure' : 'Put on a Salary Structure'} titleId="sc-assign-title" onClose={close} testid="sc-assign">
      <form onSubmit={submit} noValidate className="space-y-3">
        <div>
          <label htmlFor="sc-structure" className="label label-req">Structure</label>
          <select id="sc-structure" className="input" value={v.structure_id} onChange={set('structure_id')} disabled={busy || list.isLoading} {...errProps('sc-structure', errs.structure_id)}>
            <option value="">{list.isLoading ? 'Loading…' : 'Choose a structure'}</option>
            {(list.data || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            {onOne && list.data && !list.data.some((s) => s.id === view.structure.id) && <option value={view.structure.id}>{view.structure.name}</option>}
            {onOne && <option value={BACK}>Back to {TODAYS_RULE.toLowerCase()}</option>}
          </select>
          <FieldError id="sc-structure-error" text={errs.structure_id} />
          {list.isError && <LoadError compact error={list.error} onRetry={list.refetch} fallback="Could not load the structures" />}
        </div>
        <div>
          <label htmlFor="sc-from" className="label label-req">From month</label>
          <input id="sc-from" type="month" min="2000-01" max="2100-12" className="input" value={v.from_month} onChange={set('from_month')} disabled={busy} {...errProps('sc-from', errs.from_month)} />
          <FieldError id="sc-from-error" text={errs.from_month} />
        </div>
        {!back && (
          <>
            <div>
              <label htmlFor="sc-ctc" className="label">CTC a year <span className="font-normal text-slate-400">(optional)</span></label>
              <input id="sc-ctc" type="number" inputMode="decimal" min="0" step="any" dir="ltr" className="input" value={v.ctc_annual} onChange={set('ctc_annual')} disabled={busy}
                aria-describedby={errs.ctc_annual ? 'sc-ctc-error' : 'sc-ctc-hint'} aria-invalid={errs.ctc_annual ? true : undefined} />
              <p id="sc-ctc-hint" className="text-xs text-slate-400 mt-1">Leave blank to keep today's gross ({money(todayGross, cur)} a month).</p>
              <FieldError id="sc-ctc-error" text={errs.ctc_annual} />
            </div>
            {settable.length > 0 && (
              <fieldset className="space-y-2">
                <legend className="label">Set a line by hand <span className="font-normal text-slate-400">(optional, a month)</span></legend>
                <div className="grid gap-2 sm:grid-cols-2">
                  {settable.map((c) => (
                    <div key={c.code}>
                      <label htmlFor={`sc-ov-${c.code}`} className="text-xs text-slate-600">{c.label}</label>
                      <input id={`sc-ov-${c.code}`} type="number" inputMode="decimal" min="0" step="any" dir="ltr" className="input" placeholder="As the structure says"
                        value={v.overrides[c.code] ?? ''} onChange={setOv(c.code)} disabled={busy} {...errProps(`sc-ov-${c.code}`, errs[`overrides.${c.code}`])} />
                      <FieldError id={`sc-ov-${c.code}-error`} text={errs[`overrides.${c.code}`]} />
                    </div>
                  ))}
                </div>
                <FieldError id="sc-ov-error" text={errs.overrides} />
              </fieldset>
            )}
          </>
        )}
        <div>
          <label htmlFor="sc-note" className="label">Note <span className="font-normal text-slate-400">(optional)</span></label>
          <input id="sc-note" className="input" maxLength={300} value={v.note} onChange={set('note')} disabled={busy} {...errProps('sc-note', errs.note)} />
          <FieldError id="sc-note-error" text={errs.note} />
        </div>
        <FormError text={formErr} testid="sc-assign-error" />
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="sc-assign-save">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function NewCtcForm({ employeeId, onClose }) {
  const refresh = useSalaryRefresh()
  const [v, setV] = useState({ ctc_annual: '', effective_date: todayIso(), reason: '' })
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  const save = useMutation({
    mutationFn: () => api.post(`/api/salary/employees/${employeeId}/ctc`, {
      ctc_annual: Number(v.ctc_annual), effective_date: v.effective_date, reason: v.reason.trim() || null,
    }).then((r) => r.data),
    onSuccess: () => {
      toast.success(<span>Pay change sent to Job changes for approval. <Link to="/job-changes" className="underline font-medium">Open Job changes</Link></span>, { duration: 6000 })
      refresh()
      onClose()
    },
    onError: (e) => {
      const x = splitErrors(e, ['ctc_annual', 'effective_date', 'reason'], 'Could not send the pay change')
      setErrs(x.fields)
      setFormErr(x.text)
      focusFirstError()
    },
  })
  const set = (f) => (e) => { setDirty(true); setV((x) => ({ ...x, [f]: e.target.value })); setErrs((x) => ({ ...x, [f]: '' })); setFormErr('') }
  const minDay = isoDaysFromToday(-366)
  const maxDay = isoDaysFromToday(366)
  const submit = (e) => {
    e.preventDefault()
    const local = checkForm(v, {
      effective_date: { required: true, requiredText: 'From which day?', minDate: minDay, maxDate: maxDay, minDateText: 'Within a year of today', maxDateText: 'Within a year of today' },
      reason: { max: 500 },
    })
    if (!(Number(v.ctc_annual) > 0)) local.ctc_annual = 'The new CTC a year'
    if (Object.keys(local).length) { setErrs(local); focusFirstError(); return }
    save.mutate()
  }
  const busy = save.isPending
  return (
    <Modal title="New CTC" titleId="sc-ctc-title" onClose={close} testid="sc-newctc">
      <form onSubmit={submit} noValidate className="space-y-3">
        <p className="text-sm text-slate-600">A pay change with the matching monthly gross goes to Job changes; it applies once HR approves it.</p>
        <div>
          <label htmlFor="sc-newctc-amount" className="label label-req">CTC a year</label>
          <input id="sc-newctc-amount" type="number" inputMode="decimal" min="0" step="any" dir="ltr" className="input" value={v.ctc_annual} onChange={set('ctc_annual')} disabled={busy}
            {...errProps('sc-newctc-amount', errs.ctc_annual)} />
          <FieldError id="sc-newctc-amount-error" text={errs.ctc_annual} />
        </div>
        <div>
          <label htmlFor="sc-newctc-date" className="label label-req">Effective from</label>
          <input id="sc-newctc-date" type="date" min={minDay} max={maxDay} className="input" value={v.effective_date} onChange={set('effective_date')} disabled={busy} {...errProps('sc-newctc-date', errs.effective_date)} />
          <FieldError id="sc-newctc-date-error" text={errs.effective_date} />
        </div>
        <div>
          <label htmlFor="sc-newctc-reason" className="label">Reason <span className="font-normal text-slate-400">(optional)</span></label>
          <textarea id="sc-newctc-reason" className="input min-h-[3.5rem]" rows={2} maxLength={500} value={v.reason} onChange={set('reason')} disabled={busy}
            {...errProps('sc-newctc-reason', errs.reason)} />
          <FieldError id="sc-newctc-reason-error" text={errs.reason} />
        </div>
        <FormError text={formErr} testid="sc-newctc-error" />
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={close} disabled={busy}>Cancel</button>
          <button type="submit" className="btn-primary min-h-11 sm:min-h-0" disabled={busy} data-testid="sc-newctc-save">
            {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {busy ? 'Sending…' : 'Send for Approval'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export default function SalaryCard({ employeeId }) {
  const [open, setOpen] = useState(null)        // 'assign' | 'ctc'
  const q = useQuery({
    queryKey: ['salary-employee', employeeId],
    queryFn: () => api.get(`/api/salary/employees/${employeeId}`).then((r) => r.data),
    enabled: !!employeeId,
  })
  const d = q.data
  const cur = d?.currency || 'INR'
  return (
    <section className="card p-4 space-y-3" aria-labelledby="sc-title" data-testid="salary-card">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="sc-title" className="font-semibold text-slate-900 flex items-center gap-2 me-auto">
          <Calculator size={17} className="text-brand-600" aria-hidden="true" /> Salary Structure
        </h2>
        {d?.can_use && (
          <>
            <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpen('assign')} data-testid="sc-assign-open">
              <Pencil size={14} aria-hidden="true" /> {d.structure ? 'Assign / Change Structure' : 'Put on a Structure'}
            </button>
            {d.structure && (
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpen('ctc')} data-testid="sc-newctc-open">
                <Send size={14} aria-hidden="true" /> New CTC
              </button>
            )}
          </>
        )}
      </div>
      {q.isLoading ? <LoadingSpinner size="sm" /> : q.isError ? (
        <LoadError compact error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the salary structure" testId="sc-error" />
      ) : !d.can_use ? (
        <p className="text-sm text-slate-600" data-testid="sc-why-not">{d.why_not || 'Salary structures are not used for this person.'}</p>
      ) : (
        <>
          {d.structure ? (
            <div className="space-y-3">
              <p className="text-sm text-slate-700" data-testid="sc-current">
                <span className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{d.structure.name}</span>{d.from ? ` from ${monthLabel(d.from)}` : ''}
                {d.breakup && <> · CTC <b dir="ltr">{money(d.breakup.ctc_annual, cur)}</b> a year</>}
              </p>
              <div className="grid gap-4 lg:grid-cols-2">
                <BreakupTable b={d.breakup} currency={cur} />
                <TakeHome th={d.take_home} currency={cur} />
              </div>
              <WarnBox items={d.breakup?.warnings} testid="sc-warnings" />
              {d.band?.text ? <WarnBox items={[d.band.text]} testid="sc-band" />
                : d.band?.compa_ratio != null ? <p className="text-xs text-slate-500" data-testid="sc-band">Compa-ratio {Number(d.band.compa_ratio).toFixed(2)}</p> : null}
            </div>
          ) : d.today_rule ? (
            <div className="space-y-2" data-testid="sc-today-rule">
              <p className="text-sm text-slate-600">Not on a structure: {TODAYS_RULE.toLowerCase()}.</p>
              <dl className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-sm">
                {[['Basic', d.today_rule.basic], ['HRA 40 %', d.today_rule.hra], ['Gross', d.today_rule.gross]].map(([k, x]) => (
                  <div key={k} className="rounded-lg bg-slate-50 px-3 py-2 min-w-0">
                    <dt className="text-xs text-slate-500">{k}</dt><dd className="font-semibold text-slate-900" dir="ltr">{money(x, cur)}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ) : null}
          {d.history?.length > 0 && (
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-1">History</p>
              <ol className="space-y-1 text-sm" data-testid="sc-history">
                {d.history.map((h, i) => (
                  <li key={`${h.from}-${i}`} className="text-slate-700 [overflow-wrap:anywhere]">
                    <span className="font-medium text-slate-900">{monthLabel(h.from)}</span>: {h.structure}
                    {h.from > thisMonth() && <span className="text-xs font-medium text-sky-700" data-testid="sc-history-scheduled"> · scheduled</span>}
                    {h.note ? <span className="text-slate-500"> · {h.note}</span> : null}
                    {(h.by || h.at) && <span className="text-xs text-slate-400"> · {h.by || ''}{h.by && h.at ? ', ' : ''}{h.at ? fmtDay(h.at.slice(0, 10)) : ''}</span>}
                  </li>
                ))}
              </ol>
            </div>
          )}
        </>
      )}
      {open === 'assign' && d && <AssignForm employeeId={employeeId} view={d} onClose={() => setOpen(null)} />}
      {open === 'ctc' && <NewCtcForm employeeId={employeeId} onClose={() => setOpen(null)} />}
    </section>
  )
}
