// 53 S1: the setup checklist's question cards and its Review (preview of the three menus)
import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Check, ChevronDown, Loader2, Pencil, Search } from 'lucide-react'
import sys from '../../services/systemApi'
import { FieldError } from '../../components/journeyCommon'
import LoadError from '../../components/LoadError'
import { KIND_ICON, Switch, modulePages } from './Companies'

const YES_NO = [{ value: true, label: 'Yes' }, { value: false, label: 'No' }]

// The options of a question; states and languages come from the catalog's own lists
export function optionsOf(q, cat, profile) {
  if (q.type === 'bool') return q.options?.length ? q.options : YES_NO
  if (q.key === 'states' && !q.options?.length) return (cat.states || []).map((s) => ({ value: s.code, label: s.name }))
  if (q.key === 'languages' && !q.options?.length) return (cat.languages || []).map((l) => ({ value: l.code, label: l.name }))
  if (q.key === 'language') {
    const all = q.options?.length ? q.options : (cat.languages || []).map((l) => ({ value: l.code, label: l.name }))
    const offered = profile?.languages?.length ? profile.languages : ['en']
    return all.filter((o) => o.value === 'en' || offered.includes(o.value))
  }
  return q.options || []
}

export function answerText(q, value, cat, profile) {
  const opts = optionsOf(q, cat, profile)
  const name = (v) => opts.find((o) => o.value === v)?.label ?? String(v)
  if (q.type === 'bool') return value ? 'Yes' : 'No'
  if (Array.isArray(value)) return value.length ? value.map(name).join(', ') : 'None'
  return value == null || value === '' ? 'Not answered' : name(value)
}

// One answer card; the real radio / checkbox stays in the page for the keyboard and screen readers
function OptionCard({ type, name, checked, onChange, label, help, icon: Icon, disabled, testid, invalid, describedBy }) {
  return (
    <label className={`relative block ${disabled ? 'cursor-not-allowed' : 'cursor-pointer'}`}>
      <input type={type} name={name} checked={checked} onChange={onChange} disabled={disabled} className="peer sr-only"
        data-testid={testid} aria-invalid={invalid || undefined} aria-describedby={describedBy} />
      <span className="flex h-full min-h-11 items-start gap-2.5 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm hover:border-slate-300 peer-checked:border-brand-600 peer-checked:bg-brand-50 peer-checked:ring-1 peer-checked:ring-brand-600 peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500 peer-disabled:opacity-80">
        <span aria-hidden="true" className={`mt-0.5 grid h-4 w-4 shrink-0 place-items-center border ${type === 'radio' ? 'rounded-full' : 'rounded'} ${checked ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300 bg-white'}`}>
          {checked && <Check size={11} strokeWidth={3} />}
        </span>
        <span className="min-w-0">
          <span className="flex items-center gap-1.5 font-medium text-slate-900">{Icon && <Icon size={15} className="shrink-0 text-brand-600" aria-hidden="true" />}<span className="[overflow-wrap:anywhere]">{label}</span></span>
          {help && <span className="mt-0.5 block text-xs text-slate-500">{help}</span>}
        </span>
      </span>
    </label>
  )
}

// A question from the catalog: one (radio cards), many (checkbox cards) or bool (Yes / No)
export function Question({ q, cat, profile, value, onChange, err, locked = [] }) {
  const id = `q-${q.key}`
  const opts = optionsOf(q, cat, profile)
  const long = opts.length > 12
  const [filter, setFilter] = useState('')
  const shown = long && filter.trim() ? opts.filter((o) => o.label.toLowerCase().includes(filter.trim().toLowerCase()) || (value || []).includes(o.value)) : opts
  const described = [q.help && `${id}-help`, err && `${id}-error`].filter(Boolean).join(' ') || undefined
  const many = q.type === 'many'
  const list = many ? (value || []) : null
  const flip = (v) => onChange(list.includes(v) ? list.filter((x) => x !== v) : [...list, v])
  return (
    <fieldset className="space-y-2" data-testid={`sys-q-${q.key}`}>
      <legend className="text-sm font-semibold text-slate-900">{q.label}</legend>
      {q.help && <p id={`${id}-help`} className="text-xs text-slate-500">{q.help}</p>}
      {long && <FieldError id={`${id}-error`} text={err} />}
      {long && (
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-0 flex-1 sm:max-w-xs">
            <Search size={15} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input type="search" className="input ps-9" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Find…"
              onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }}
              aria-label={`Find in ${q.label}`} data-testid={`sys-q-${q.key}-find`} />
          </div>
          {many && <p className="text-xs text-slate-500" role="status">{list.length} chosen</p>}
        </div>
      )}
      <div className={`grid gap-2 ${long || q.key === 'languages' ? 'grid-cols-2 sm:grid-cols-3' : 'sm:grid-cols-2'}`}>
        {shown.map((o, i) => {
          const key = String(o.value)
          const checked = many ? list.includes(o.value) : value === o.value
          return (
            <OptionCard key={key} type={many ? 'checkbox' : 'radio'} name={id} checked={checked}
              onChange={() => (many ? flip(o.value) : onChange(o.value))} label={o.label} help={long ? null : o.help}
              icon={q.key === 'kind' ? KIND_ICON[o.value] : null} disabled={locked.includes(o.value)}
              testid={`sys-q-${q.key}-${q.type === 'bool' ? (o.value ? 'yes' : 'no') : key}`}
              invalid={!!err && i === 0} describedBy={described} />
          )
        })}
      </div>
      {long && !shown.length && <p className="text-sm text-slate-500">Nothing matches “{filter}”.</p>}
      {!long && <FieldError id={`${id}-error`} text={err} />}
    </fieldset>
  )
}

const ROLES = [['hr', 'HR'], ['manager', 'Manager'], ['employee', 'Employee']]

// Review: what each person will see, what is hidden, single-module switches and the answers
export function SetupReview({ company, cat, profile, on, off, onToggle, onReset, steps, goTo, questions }) {
  const q = useQuery({
    queryKey: ['sys', 'profile-preview', company.id, profile, on, off],
    queryFn: () => sys.post(`/api/system/companies/${company.id}/profile/preview`, { profile, on, off }).then((r) => r.data),
    placeholderData: keepPreviousData,
    staleTime: 0,
  })
  const pv = q.data
  const finalOff = pv?.modules_off || []
  const isOn = (k) => (on.includes(k) ? true : off.includes(k) ? false : !finalOff.includes(k))
  const changed = on.length + off.length
  const preset = cat.presets?.find((p) => p.key === profile.preset)
  return (
    <div className="space-y-5">
      {q.isError && !pv ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not work out the menus" testId="sys-setup-preview-error" compact /> : (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-brand-50 px-4 py-3" aria-busy={q.isFetching}>
          <p className="text-base font-semibold text-brand-800" role="status" data-testid="sys-setup-counts">
            {pv ? `HR ${pv.pages?.hr ?? 0} pages · Manager ${pv.pages?.manager ?? 0} · Employee ${pv.pages?.employee ?? 0}` : 'Working out the menus…'}
          </p>
          {q.isFetching && <Loader2 size={15} className="animate-spin text-brand-700" aria-hidden="true" />}
          {q.isError && pv && <p className="w-full text-xs text-red-700" role="alert">Could not update the preview. <button type="button" className="font-medium underline" onClick={() => q.refetch()}>Try Again</button></p>}
        </div>
      )}

      {pv && (
        <section className="space-y-2" aria-labelledby="sys-setup-menus-h">
          <h3 id="sys-setup-menus-h" className="text-sm font-semibold text-slate-900">The Three Menus</h3>
          {ROLES.map(([role, label]) => (
            <details key={role} className="group rounded-lg border border-slate-200" data-testid={`sys-setup-menu-${role}`}>
              <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-3 text-sm font-medium text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 rounded-lg [&::-webkit-details-marker]:hidden">
                <ChevronDown size={16} className="shrink-0 text-slate-500 transition group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
                <span className="flex-1">{label} Menu</span><span className="text-xs font-normal text-slate-500">{pv.pages?.[role] ?? 0} pages</span>
              </summary>
              <div className="grid gap-3 border-t border-slate-100 p-3 sm:grid-cols-2 lg:grid-cols-3">
                {(pv.menu?.[role] || []).map(([group, labels]) => (
                  <div key={group} className="min-w-0">
                    <p className="text-xs font-semibold text-slate-500">{group}</p>
                    <ul className="mt-1 space-y-0.5 text-sm text-slate-700">{labels.map((l) => <li key={l} className="[overflow-wrap:anywhere]">{l}</li>)}</ul>
                  </div>
                ))}
              </div>
            </details>
          ))}
        </section>
      )}

      {pv && (
        <section aria-labelledby="sys-setup-hidden-h" data-testid="sys-setup-hidden">
          <h3 id="sys-setup-hidden-h" className="text-sm font-semibold text-slate-900">Hidden For This Company</h3>
          {pv.hidden?.length ? (
            <>
              <ul className="mt-2 flex flex-wrap gap-1.5">{pv.hidden.map((h) => <li key={h.key} className="chip bg-slate-100 text-slate-700">{h.label}</li>)}</ul>
              <p className="mt-1 text-xs text-slate-500">Hidden is not deleted: their data stays, and switching one on brings it back.</p>
            </>
          ) : <p className="mt-1 text-sm text-slate-600">Nothing is hidden: every module is on.</p>}
        </section>
      )}

      <details className="group rounded-lg border border-slate-200" open={changed > 0} data-testid="sys-setup-modules">
        <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-3 text-sm font-medium text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 rounded-lg [&::-webkit-details-marker]:hidden">
          <ChevronDown size={16} className="shrink-0 text-slate-500 transition group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
          <span className="flex-1">Switch Single Modules</span>
          {changed > 0 && <span className="chip bg-amber-100 text-amber-800">{changed} changed</span>}
        </summary>
        <div className="border-t border-slate-100 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="min-w-0 flex-1 text-xs text-slate-500">The answers set these. Switch one here only when this company differs.</p>
            {changed > 0 && <button type="button" className="min-h-11 text-xs font-medium text-brand-700 hover:underline" onClick={onReset} data-testid="sys-setup-modules-reset">Use the Answers</button>}
          </div>
          <ul className="divide-y divide-slate-100">
            {(cat.modules || []).map((m) => {
              const pages = modulePages(m.key)
              const own = on.includes(m.key) || off.includes(m.key)
              return (
                <li key={m.key} className="flex items-center gap-3 py-1.5">
                  <div className="min-w-0 flex-1">
                    <p id={`sys-setup-mod-${m.key}-l`} className="text-sm font-medium text-slate-900">{m.label}
                      {own && <span className="ms-2 chip bg-amber-100 text-amber-800" data-testid={`sys-setup-mod-changed-${m.key}`}>Changed</span>}</p>
                    {pages.length > 0 && <p id={`sys-setup-mod-${m.key}-p`} className="text-xs text-slate-500 [overflow-wrap:anywhere]">{pages.join(' · ')}</p>}
                  </div>
                  <Switch on={isOn(m.key)} labelledBy={`sys-setup-mod-${m.key}-l`} describedBy={pages.length ? `sys-setup-mod-${m.key}-p` : undefined}
                    onClick={() => onToggle(m.key, isOn(m.key))} testid={`sys-setup-mod-${m.key}`} />
                </li>
              )
            })}
          </ul>
        </div>
      </details>

      <section aria-labelledby="sys-setup-answers-h" className="space-y-2" data-testid="sys-setup-answers">
        <h3 id="sys-setup-answers-h" className="text-sm font-semibold text-slate-900">Your Answers</h3>
        <div className="grid gap-2 sm:grid-cols-2">
          <AnswerBox title="Start" onChange={() => goTo(0)} testid="sys-setup-change-start">
            <Row label="Starting Point" text={preset?.label || profile.preset || 'Not chosen'} />
          </AnswerBox>
          {steps.map((s, i) => s.questions && (
            <AnswerBox key={s.key} title={s.title} onChange={() => goTo(i)} testid={`sys-setup-change-${s.key}`}>
              {s.questions.map((k) => <Row key={k} label={questions[k].label} text={answerText(questions[k], profile[k], cat, profile)} />)}
            </AnswerBox>
          ))}
        </div>
      </section>
    </div>
  )
}

function AnswerBox({ title, onChange, testid, children }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-semibold text-slate-900">{title}</p>
        <button type="button" className="inline-flex min-h-11 items-center gap-1 px-2 text-xs font-medium text-brand-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 rounded"
          onClick={onChange} data-testid={testid} aria-label={`Change ${title}`}><Pencil size={13} aria-hidden="true" /> Change</button>
      </div>
      <dl className="mt-1 space-y-1 text-sm">{children}</dl>
    </div>
  )
}

const Row = ({ label, text }) => (
  <div className="flex flex-wrap gap-x-2">
    <dt className="text-slate-500">{`${label}: `}</dt><dd className="min-w-0 text-slate-800 [overflow-wrap:anywhere]">{text}</dd>
  </div>
)
