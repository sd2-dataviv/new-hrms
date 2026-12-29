import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ClipboardPen, Plus, Pencil, Save, Loader2, X, Send, Trash2, ArrowUp, ArrowDown, Users, CalendarClock, BellRing,
  Eye, EyeOff, ListChecks, AlertTriangle, CheckCircle2, Clock, ArrowLeft, FileText,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'
import Tabs from '../components/Tabs'
import { Modal } from '../components/salaryCommon'
import { Field, useConfirm } from '../components/hiringCommon'
import { splitErrors, FormError } from '../components/expenseCommon'
import { FieldError, errProps, fmtDay } from '../components/journeyCommon'
import { PersonPicker } from '../components/okrCommon'
import { AnswerList } from '../components/disclosureCommon'
import { checkField, confirmDiscard } from '../services/validate'
import { useAuth } from '../context/AuthContext'

/* §80 D7: HR's Disclosures (restricted: full HR, or a custom HR role with the Disclosures area).
 *   Forms    title, introduction, questions (yes / no, text, a table with named columns, "only after a yes"), who
 *            (everyone, a grade level and above, named people; one company or all), when (on joining, every year on a
 *            date or the first business day of a month), days to answer and reminders; Ask Now
 *   Rounds   each asking with asked / sent / pending / overdue; a round's people, overdue first; Remind; each person's
 *            answers (every view is audited) */

const KINDS = { yes_no: 'Yes / No', text: 'Text', table: 'Table' }
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const ROUND_KIND = { joining: 'On Joining', yearly: 'Yearly', request: 'Asked Now' }
const YES_NO = { yes: 'Yes', no: 'No', none: 'Not answered' }

// The SOP's two yearly disclosures, as starting points (HR edits them before saving)
const TEMPLATES = [
  {
    id: 'related', title: 'Related-Party Transactions Disclosure',
    intro: 'Each year, and when you join, tell us about any business between the company and you, your close family or businesses you are connected with. Tell HR at once if something changes during the year.',
    questions: [
      { key: 'rp_any', kind: 'yes_no', text: 'Do you, or a close family member, have any business dealings with the company (as a supplier, customer, contractor or landlord)?' },
      { key: 'rp_list', kind: 'table', text: 'List each dealing', columns: ['Related person or business', 'Relationship to you', 'Nature of the transaction', 'Approximate value'], when_yes: 'rp_any' },
      { key: 'rp_director', kind: 'yes_no', text: 'Are you, or a close family member, a director or partner of a business that deals with the company?' },
      { key: 'rp_dir_list', kind: 'table', text: 'List those businesses', columns: ['Business', 'Position held', 'Since'], when_yes: 'rp_director' },
      { key: 'rp_other', kind: 'text', text: 'Anything else you should disclose', required: false },
    ],
  },
  {
    id: 'connected', title: 'Stock Exchange Connected Party Disclosure',
    intro: 'The stock exchange rules ask us to keep a list of connected parties and their dealings in the company\'s shares. Connected parties are your spouse, children, parents, brothers and sisters, and companies you control.',
    questions: [
      { key: 'cp_shares', kind: 'yes_no', text: 'Do you or your connected parties hold shares in the company?' },
      { key: 'cp_list', kind: 'table', text: 'List the holdings', columns: ['Name', 'Relationship to you', 'Number of shares', 'Held through (broker or account)'], when_yes: 'cp_shares' },
      { key: 'cp_trades', kind: 'yes_no', text: 'Did you or your connected parties buy or sell the company\'s shares in the last 12 months?' },
      { key: 'cp_trade_list', kind: 'table', text: 'List the trades', columns: ['Name', 'Date', 'Bought or sold', 'Number of shares'], when_yes: 'cp_trades' },
      { key: 'cp_other', kind: 'text', text: 'Anything else you should disclose', required: false },
    ],
  },
]

let seq = 0
const uid = () => { seq += 1; return `dq${seq}` }
const toQuestion = (q) => ({ _k: uid(), key: q.key || '', kind: q.kind || 'yes_no', text: q.text || '', help: q.help || '', required: q.required !== false,
  columnsText: (q.columns || []).join(', '), when_yes: q.when_yes || '' })
const freeKey = (qs) => { for (let n = 1; ; n += 1) if (!qs.some((q) => q.key === `q${n}`)) return `q${n}` }
const cols = (text) => String(text || '').split(',').map((c) => c.trim()).filter(Boolean)

function startOf(f, tpl) {
  const src = f || tpl || {}
  return {
    title: src.title || '', intro: src.intro || '', entity_id: f?.entity_id ? String(f.entity_id) : '',
    audience: f?.audience || 'everyone', min_level: f?.min_level != null ? String(f.min_level) : '',
    people: f?.people_view || [], on_joining: f ? !!f.on_joining : !!tpl,
    yearly: f?.yearly || (tpl ? 'first_business_day' : 'none'), yearly_month: String(f?.yearly_month || 1), yearly_day: f?.yearly_day ? String(f.yearly_day) : '',
    due_days: String(f?.due_days ?? 14), remind_days: String(f?.remind_days ?? 3),
    questions: (src.questions || [{ kind: 'yes_no', text: '' }]).reduce((acc, q) => [...acc, toQuestion({ ...q, key: q.key || freeKey(acc) })], []),
  }
}

function whoText(f, entities = []) {
  const who = f.audience === 'level' ? `Grade level ${f.min_level} and above` : f.audience === 'people' ? `${(f.people || []).length} named ${(f.people || []).length === 1 ? 'person' : 'people'}` : 'Everyone'
  const ent = f.entity_id ? entities.find((e) => e.id === f.entity_id)?.name || 'One company' : 'All companies'
  return `${who} · ${ent}`
}

function whenText(f) {
  const parts = []
  if (f.on_joining) parts.push('On joining')
  if (f.yearly === 'date') parts.push(`Yearly on ${f.yearly_day} ${MONTHS[(f.yearly_month || 1) - 1]}`)
  if (f.yearly === 'first_business_day') parts.push(`Yearly on the first business day of ${MONTHS[(f.yearly_month || 1) - 1]}`)
  return parts.length ? parts.join(' · ') : 'Only when HR asks'
}

function check(v) {
  const e = {}
  const t = checkField(v.title, { required: true, min: 3, max: 160, requiredText: 'A title, e.g. Related-Party Transactions Disclosure' })
  if (t) e.title = t
  if (v.audience === 'level' && v.min_level === '') e.min_level = 'Pick the grade level'
  if (v.audience === 'people' && !v.people.length) e.people = 'Pick the people'
  if (v.yearly === 'date' && !(Number(v.yearly_day) >= 1 && Number(v.yearly_day) <= 31)) e.yearly_day = 'A day from 1 to 31'
  if (!(Number(v.due_days) >= 1 && Number(v.due_days) <= 90)) e.due_days = '1 to 90 days'
  if (!(Number(v.remind_days) >= 1 && Number(v.remind_days) <= 30)) e.remind_days = 'Every 1 to 30 days'
  if (!v.questions.length) e.questions = 'Add at least one question'
  v.questions.forEach((q, i) => {
    const m = checkField(q.text, { required: true, min: 3, max: 500, requiredText: 'Write the question' })
    if (m) e[`questions.${i}.text`] = m
    if (q.kind === 'table' && (!cols(q.columnsText).length || cols(q.columnsText).length > 8)) e[`questions.${i}.columns`] = 'Name 1 to 8 columns, separated by commas'
  })
  return e
}

function QuestionRow({ q, i, all, errors, onChange, onMove, onRemove, busy }) {
  const id = (f) => `dq-${i}-${f}`
  const earlierYesNo = all.slice(0, i).filter((x) => x.kind === 'yes_no')
  return (
    <li className="rounded-lg border border-slate-200 p-3 space-y-3" data-testid={`p14-onb-q-row-${i}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-slate-500 me-auto">Question {i + 1}</span>
        <button type="button" className="btn-icon text-slate-500 hover:bg-slate-100" onClick={() => onMove(i, -1)} disabled={busy || i === 0} aria-label={`Move question ${i + 1} up`} title="Move up"><ArrowUp size={15} /></button>
        <button type="button" className="btn-icon text-slate-500 hover:bg-slate-100" onClick={() => onMove(i, 1)} disabled={busy || i === all.length - 1} aria-label={`Move question ${i + 1} down`} title="Move down"><ArrowDown size={15} /></button>
        <button type="button" className="btn-icon text-slate-500 hover:text-red-700 hover:bg-slate-100" onClick={() => onRemove(i)} disabled={busy || all.length === 1} aria-label={`Remove question ${i + 1}`} title="Remove the question"><Trash2 size={15} /></button>
      </div>
      <div className="grid gap-3 sm:grid-cols-[10rem_1fr]">
        <Field id={id('kind')} label="Answer" error={errors[`questions.${i}.kind`]}>
          <select id={id('kind')} className="input min-h-11 sm:min-h-0" value={q.kind} disabled={busy} onChange={(e) => onChange(i, { kind: e.target.value })} data-testid={`p14-onb-q-kind-${i}`}>
            {Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <Field id={id('text')} label="Question" required error={errors[`questions.${i}.text`]}>
          <input id={id('text')} className="input min-h-11 sm:min-h-0" maxLength={500} value={q.text} disabled={busy} onChange={(e) => onChange(i, { text: e.target.value })}
            data-testid={`p14-onb-q-text-${i}`} {...errProps(id('text'), errors[`questions.${i}.text`])} />
        </Field>
      </div>
      {q.kind === 'table' && (
        <Field id={id('columns')} label="Columns" hint="separated by commas" required error={errors[`questions.${i}.columns`]}>
          <input id={id('columns')} className="input min-h-11 sm:min-h-0" value={q.columnsText} disabled={busy} placeholder="e.g. Name, Relationship, Value"
            onChange={(e) => onChange(i, { columnsText: e.target.value })} data-testid={`p14-onb-q-columns-${i}`} {...errProps(id('columns'), errors[`questions.${i}.columns`])} />
        </Field>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id={id('help')} label="Help" hint="optional" error={errors[`questions.${i}.help`]}>
          <input id={id('help')} className="input min-h-11 sm:min-h-0" maxLength={300} value={q.help} disabled={busy} onChange={(e) => onChange(i, { help: e.target.value })} />
        </Field>
        {earlierYesNo.length > 0 && (
          <Field id={id('when')} label="Ask Only After a Yes To" hint="optional" error={errors[`questions.${i}.when_yes`]}>
            <select id={id('when')} className="input min-h-11 sm:min-h-0" value={q.when_yes} disabled={busy} onChange={(e) => onChange(i, { when_yes: e.target.value })} data-testid={`p14-onb-q-when-${i}`}>
              <option value="">Always ask</option>
              {earlierYesNo.map((x) => <option key={x._k} value={x.key}>Question {all.indexOf(x) + 1}: {x.text.slice(0, 60) || '(no text yet)'}</option>)}
            </select>
          </Field>
        )}
      </div>
      <label className="inline-flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
        <input type="checkbox" checked={q.required} disabled={busy} onChange={(e) => onChange(i, { required: e.target.checked })} /> An answer is required
      </label>
    </li>
  )
}

function FormEditor({ form, template, meta, onDone }) {
  const qc = useQueryClient()
  const [v, setV] = useState(() => startOf(form, template))
  const [first] = useState(v)
  const [errs, setErrs] = useState({})
  const [formErr, setFormErr] = useState('')
  const dirty = JSON.stringify(first) !== JSON.stringify(v)
  const close = () => { if (confirmDiscard(dirty)) onDone() }
  const set = (patch) => { setV((x) => ({ ...x, ...patch })); setFormErr('') }
  const setQ = (i, patch) => set({ questions: v.questions.map((q, k) => (k === i ? { ...q, ...patch } : q)) })
  const move = (i, d) => { const qs = [...v.questions]; [qs[i], qs[i + d]] = [qs[i + d], qs[i]]; set({ questions: qs }) }
  const remove = (i) => {
    const gone = v.questions[i].key
    set({ questions: v.questions.filter((_, k) => k !== i).map((q) => (gone && q.when_yes === gone ? { ...q, when_yes: '' } : q)) })
  }
  const add = () => set({ questions: [...v.questions, toQuestion({ key: freeKey(v.questions), kind: 'yes_no' })] })
  const save = useMutation({
    mutationFn: () => {
      const keyed = v.questions.reduce((acc, q) => [...acc, { ...q, key: q.key || freeKey(acc) }], [])
      const body = {
        title: v.title.trim(), intro: v.intro.trim() || null, entity_id: v.entity_id ? Number(v.entity_id) : null,
        audience: v.audience, min_level: v.audience === 'level' ? Number(v.min_level) : null,
        people: v.audience === 'people' ? v.people.map((p) => p.id) : [], on_joining: v.on_joining,
        yearly: v.yearly, yearly_month: v.yearly === 'none' ? null : Number(v.yearly_month), yearly_day: v.yearly === 'date' ? Number(v.yearly_day) : null,
        due_days: Number(v.due_days), remind_days: Number(v.remind_days),
        questions: keyed.map((q) => ({ key: q.key, kind: q.kind, text: q.text.trim(), help: q.help.trim() || null, required: q.required,
          columns: q.kind === 'table' ? cols(q.columnsText) : [], when_yes: q.when_yes || null })),
      }
      return (form ? api.put(`/api/disclosures/forms/${form.id}`, body) : api.post('/api/disclosures/forms', body)).then((r) => r.data)
    },
    onSuccess: (f) => {
      toast.success(`${f.title} saved`)
      qc.invalidateQueries({ queryKey: ['disclosure-forms'] })
      onDone()
    },
    onError: (e) => {
      const x = splitErrors(e, (k) => /^(title|intro|entity_id|audience|min_level|people|yearly|yearly_month|yearly_day|due_days|remind_days|questions)(\.|$)/.test(k), 'Could not save the form')
      setErrs(x.fields)
      setFormErr(x.text)
      toast.error(x.toast)
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const local = check(v)
    setErrs(local)
    if (Object.keys(local).length) {
      setFormErr('Some fields need a look: see the marked ones.')
      const k = Object.keys(local)[0].replace(/^questions\.(\d+)\.(\w+)$/, 'dq-$1-$2')
      setTimeout(() => document.getElementById(k.startsWith('dq-') ? k : `df-${k}`)?.focus(), 0)
      return
    }
    save.mutate()
  }
  const busy = save.isPending
  const levels = meta?.levels || []
  return (
    <form onSubmit={submit} noValidate className="card p-4 space-y-4" data-testid={`p14-onb-form-editor-${form?.id || 'new'}`}>
      <div className="flex items-center gap-2">
        <h2 className="section-title me-auto min-w-0 [overflow-wrap:anywhere]">{form ? `Edit ${form.title}` : 'New Disclosure Form'}</h2>
        <button type="button" onClick={close} className="btn-icon text-slate-500 hover:bg-slate-100" aria-label="Close the form" title="Close"><X size={18} /></button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="df-title" label="Title" required error={errs.title} className="sm:col-span-2">
          <input id="df-title" className="input min-h-11 sm:min-h-0" maxLength={160} value={v.title} disabled={busy} onChange={(e) => set({ title: e.target.value })}
            data-testid="p14-onb-form-title" {...errProps('df-title', errs.title)} />
        </Field>
        <Field id="df-intro" label="Introduction" hint="optional: what it is for, shown above the questions" error={errs.intro} className="sm:col-span-2">
          <textarea id="df-intro" className="input" rows={3} maxLength={4000} value={v.intro} disabled={busy} onChange={(e) => set({ intro: e.target.value })} />
        </Field>
        <Field id="df-entity_id" label="Company" error={errs.entity_id}>
          <select id="df-entity_id" className="input min-h-11 sm:min-h-0" value={v.entity_id} disabled={busy} onChange={(e) => set({ entity_id: e.target.value })}>
            {!meta?.scoped && <option value="">All companies</option>}
            {(meta?.entities || []).map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </select>
        </Field>
      </div>

      <fieldset className="space-y-3" data-testid="p14-onb-form-who">
        <legend className="label">Who Fills It</legend>
        <div className="flex flex-wrap gap-2">
          {[['everyone', 'Everyone'], ['level', 'Grade Level and Above'], ['people', 'Named People']].map(([k, l]) => (
            <label key={k} className={`inline-flex items-center gap-2 rounded-full border px-3 min-h-11 sm:min-h-9 text-sm cursor-pointer ${v.audience === k ? 'border-brand-600 bg-brand-50 text-brand-800' : 'border-slate-200 text-slate-700'}`}>
              <input type="radio" name="df-audience" checked={v.audience === k} disabled={busy} onChange={() => set({ audience: k })} data-testid={`p14-onb-audience-${k}`} /> {l}
            </label>
          ))}
        </div>
        {v.audience === 'level' && (
          <Field id="df-min_level" label="From Grade Level" required error={errs.min_level} className="sm:max-w-md">
            <select id="df-min_level" className="input min-h-11 sm:min-h-0" value={v.min_level} disabled={busy} onChange={(e) => set({ min_level: e.target.value })}
              data-testid="p14-onb-form-level" {...errProps('df-min_level', errs.min_level)}>
              <option value="">Pick a level…</option>
              {levels.map((l) => <option key={l.level} value={l.level}>Level {l.level} ({l.grades.join(', ')}) and above</option>)}
              {v.min_level !== '' && !levels.some((l) => String(l.level) === v.min_level) && <option value={v.min_level}>Level {v.min_level} and above</option>}
            </select>
            {!levels.length && <p className="text-xs text-slate-500 mt-1">No grade has a level yet: set levels under Pay Grades (higher = more senior).</p>}
          </Field>
        )}
        {v.audience === 'people' && (
          <div className="space-y-2 sm:max-w-md">
            {v.people.length > 0 && (
              <ul className="flex flex-wrap gap-1.5" aria-label="Chosen people" data-testid="p14-onb-form-people">
                {v.people.map((p) => (
                  <li key={p.id} className="inline-flex items-center gap-1 rounded-full bg-brand-50 text-brand-700 text-xs ps-2.5 pe-1 py-0.5">
                    <bdi>{p.name}</bdi>
                    <button type="button" className="p-1 rounded-full hover:bg-brand-100" disabled={busy} aria-label={`Remove ${p.name}`}
                      onClick={() => set({ people: v.people.filter((x) => x.id !== p.id) })}><X size={12} aria-hidden="true" /></button>
                  </li>
                ))}
              </ul>
            )}
            <PersonPicker id="df-people" label="Add a Person" value={null} testid="p14-onb-form-person" error={errs.people}
              onChange={(p) => p && !v.people.some((x) => x.id === p.id) && set({ people: [...v.people, { id: p.id, name: p.name }] })} />
          </div>
        )}
      </fieldset>

      <fieldset className="space-y-3" data-testid="p14-onb-form-when">
        <legend className="label">When It Is Asked</legend>
        <label className="inline-flex items-center gap-2 text-sm text-slate-700 min-h-11 sm:min-h-0">
          <input type="checkbox" checked={v.on_joining} disabled={busy} onChange={(e) => set({ on_joining: e.target.checked })} data-testid="p14-onb-form-joining" /> On joining (new employees, from Day 1)
        </label>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field id="df-yearly" label="Every Year" error={errs.yearly}>
            <select id="df-yearly" className="input min-h-11 sm:min-h-0" value={v.yearly} disabled={busy} onChange={(e) => set({ yearly: e.target.value })} data-testid="p14-onb-form-yearly">
              <option value="none">Not yearly</option>
              <option value="first_business_day">First business day of a month</option>
              <option value="date">On a date</option>
            </select>
          </Field>
          {v.yearly !== 'none' && (
            <Field id="df-yearly_month" label="Month" error={errs.yearly_month}>
              <select id="df-yearly_month" className="input min-h-11 sm:min-h-0" value={v.yearly_month} disabled={busy} onChange={(e) => set({ yearly_month: e.target.value })} data-testid="p14-onb-form-month">
                {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
              </select>
            </Field>
          )}
          {v.yearly === 'date' && (
            <Field id="df-yearly_day" label="Day" required error={errs.yearly_day}>
              <input id="df-yearly_day" className="input min-h-11 sm:min-h-0" type="number" inputMode="numeric" min={1} max={31} dir="ltr" value={v.yearly_day} disabled={busy}
                onChange={(e) => set({ yearly_day: e.target.value })} {...errProps('df-yearly_day', errs.yearly_day)} />
            </Field>
          )}
        </div>
        <p className="text-xs text-slate-500">A business day skips the company&apos;s weekend days and its company-wide holidays. HR can also ask at any time with Ask Now.</p>
        <div className="grid gap-3 grid-cols-2 sm:max-w-md">
          <Field id="df-due_days" label="Days to Answer" required error={errs.due_days}>
            <input id="df-due_days" className="input min-h-11 sm:min-h-0" type="number" inputMode="numeric" min={1} max={90} dir="ltr" value={v.due_days} disabled={busy}
              onChange={(e) => set({ due_days: e.target.value })} {...errProps('df-due_days', errs.due_days)} />
          </Field>
          <Field id="df-remind_days" label="Remind Every (Days)" required error={errs.remind_days}>
            <input id="df-remind_days" className="input min-h-11 sm:min-h-0" type="number" inputMode="numeric" min={1} max={30} dir="ltr" value={v.remind_days} disabled={busy}
              onChange={(e) => set({ remind_days: e.target.value })} {...errProps('df-remind_days', errs.remind_days)} />
          </Field>
        </div>
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="label">Questions <span className="font-normal text-slate-400">({v.questions.length})</span></legend>
        <FieldError id="df-questions-error" text={errs.questions} />
        <ol className="space-y-3">
          {v.questions.map((q, i) => (
            <QuestionRow key={q._k} q={q} i={i} all={v.questions} errors={errs} onChange={setQ} onMove={move} onRemove={remove} busy={busy} />
          ))}
        </ol>
        {v.questions.length < 40 && (
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={add} disabled={busy} data-testid="p14-onb-q-add">
            <Plus size={15} aria-hidden="true" /> Add a Question
          </button>
        )}
      </fieldset>

      <FormError text={formErr} testid="p14-onb-form-error" />
      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={close} disabled={busy}>Back</button>
        <button type="submit" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={busy} data-testid="p14-onb-form-save">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Save size={15} aria-hidden="true" />} {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

function AskDialog({ form, onClose }) {
  const qc = useQueryClient()
  const [some, setSome] = useState(false)
  const [people, setPeople] = useState([])
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const ask = useMutation({
    mutationFn: () => api.post(`/api/disclosures/forms/${form.id}/ask`, { employee_ids: some ? people.map((p) => p.id) : null, note: note.trim() || null }).then((r) => r.data),
    onSuccess: (d) => {
      toast.success(`Asked ${d.asked} ${d.asked === 1 ? 'person' : 'people'}`)
      qc.invalidateQueries({ queryKey: ['disclosure-forms'] })
      qc.invalidateQueries({ queryKey: ['disclosure-rounds'] })
      onClose()
    },
    onError: (e) => setErr(splitErrors(e, [], 'Could not ask').text),
  })
  const go = () => {
    if (some && !people.length) { setErr('Pick at least one person'); return }
    ask.mutate()
  }
  return (
    <Modal title={`Ask Now: ${form.title}`} onClose={onClose} testid="p14-onb-ask">
      <div className="space-y-4">
        <fieldset className="space-y-2">
          <legend className="label">Who</legend>
          <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
            <input type="radio" name="ask-who" checked={!some} onChange={() => setSome(false)} data-testid="p14-onb-ask-all" />
            Everyone the form asks ({form.in_scope} {form.in_scope === 1 ? 'person' : 'people'})
          </label>
          <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
            <input type="radio" name="ask-who" checked={some} onChange={() => setSome(true)} data-testid="p14-onb-ask-some" /> Only some of them
          </label>
        </fieldset>
        {some && (
          <div className="space-y-2">
            {people.length > 0 && (
              <ul className="flex flex-wrap gap-1.5" aria-label="Chosen people">
                {people.map((p) => (
                  <li key={p.id} className="inline-flex items-center gap-1 rounded-full bg-brand-50 text-brand-700 text-xs ps-2.5 pe-1 py-0.5">
                    <bdi>{p.name}</bdi>
                    <button type="button" className="p-1 rounded-full hover:bg-brand-100" aria-label={`Remove ${p.name}`} onClick={() => setPeople(people.filter((x) => x.id !== p.id))}><X size={12} aria-hidden="true" /></button>
                  </li>
                ))}
              </ul>
            )}
            <PersonPicker id="ask-person" label="Add a Person" value={null} testid="p14-onb-ask-person"
              onChange={(p) => p && !people.some((x) => x.id === p.id) && setPeople([...people, { id: p.id, name: p.name }])} />
          </div>
        )}
        <Field id="ask-note" label="Note to Them" hint="optional, e.g. why you ask now">
          <textarea id="ask-note" className="input" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} data-testid="p14-onb-ask-note" />
        </Field>
        <p className="text-xs text-slate-500">They get a notification and an Inbox item, with a reminder every {form.remind_days} days until they answer. Due in {form.due_days} days.</p>
        <FormError text={err} testid="p14-onb-ask-error" />
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onClose}>Back</button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={go} disabled={ask.isPending} data-testid="p14-onb-ask-ok">
            {ask.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} Ask Now
          </button>
        </div>
      </div>
    </Modal>
  )
}

function FormsTab({ canChange, meta, onRounds }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)          // {form} | {template} | {}
  const [asking, setAsking] = useState(null)
  const [picking, setPicking] = useState(false)
  const q = useQuery({ queryKey: ['disclosure-forms'], queryFn: () => api.get('/api/disclosures/forms').then((r) => r.data) })
  const toggle = useMutation({
    mutationFn: (f) => api.put(`/api/disclosures/forms/${f.id}`, { is_active: !f.is_active }).then((r) => r.data),
    onSuccess: (f) => { toast.success(f.is_active ? `${f.title} is on` : `${f.title} is off: nobody is asked or reminded`); qc.invalidateQueries({ queryKey: ['disclosure-forms'] }) },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not change it').toast),
  })
  const ents = meta?.entities || []
  if (editing) return <FormEditor form={editing.form} template={editing.template} meta={meta} onDone={() => setEditing(null)} />
  return (
    <div className="space-y-3">
      {canChange && (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => setPicking(true)} data-testid="p14-onb-form-new">
            <Plus size={16} aria-hidden="true" /> New Form
          </button>
        </div>
      )}
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the disclosure forms" testId="p14-onb-forms-error" />
      ) : !q.data.length ? (
        <div className="card">
          <EmptyState icon={ClipboardPen} title="No disclosure forms yet" testid="p14-onb-forms-empty"
            text="Make one for each disclosure people give, e.g. related-party transactions or stock exchange connected parties." />
        </div>
      ) : (
        <ul className="grid gap-3 lg:grid-cols-2" data-testid="p14-onb-forms">
          {q.data.map((f) => (
            <li key={f.id} className={`card p-4 space-y-2 ${f.is_active ? '' : 'is-off'}`} data-testid={`p14-onb-form-${f.id}`}>
              <div className="flex flex-wrap items-start gap-2">
                <p className="font-semibold text-slate-900 me-auto min-w-0 [overflow-wrap:anywhere]"><bdi>{f.title}</bdi></p>
                {!f.is_active && <span className="chip bg-slate-100 text-slate-700">Off</span>}
              </div>
              <p className="text-sm text-slate-600 flex items-start gap-1.5"><Users size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" /> {whoText(f, ents)} · {f.in_scope} {f.in_scope === 1 ? 'person' : 'people'} now</p>
              <p className="text-sm text-slate-600 flex items-start gap-1.5"><CalendarClock size={14} className="mt-0.5 shrink-0 text-slate-400" aria-hidden="true" />
                <span>{whenText(f)}{f.next_yearly && <> · next {fmtDay(f.next_yearly)}</>}</span></p>
              <p className="text-xs text-slate-500">{f.questions.length} {f.questions.length === 1 ? 'question' : 'questions'} · {f.pending} waiting for an answer · {f.rounds} {f.rounds === 1 ? 'round' : 'rounds'}</p>
              <div className="flex flex-wrap gap-2 pt-1">
                {canChange && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setEditing({ form: f })} data-testid={`p14-onb-form-edit-${f.id}`}><Pencil size={14} aria-hidden="true" /> Edit</button>}
                {canChange && f.is_active && <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setAsking(f)} data-testid={`p14-onb-form-ask-${f.id}`}><Send size={14} aria-hidden="true" /> Ask Now</button>}
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => onRounds(f.id)} data-testid={`p14-onb-form-rounds-${f.id}`}><ListChecks size={14} aria-hidden="true" /> Rounds</button>
                {canChange && (
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => toggle.mutate(f)} disabled={toggle.isPending} data-testid={`p14-onb-form-toggle-${f.id}`}>
                    {f.is_active ? <EyeOff size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />} {f.is_active ? 'Switch Off' : 'Switch On'}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {asking && <AskDialog form={asking} onClose={() => setAsking(null)} />}
      {picking && (
        <Modal title="New Disclosure Form" onClose={() => setPicking(false)} testid="p14-onb-template">
          <div className="space-y-2">
            <p className="text-sm text-slate-600">Start from the SOP&apos;s form and change it, or write your own.</p>
            {TEMPLATES.map((t) => (
              <button key={t.id} type="button" className="w-full text-start rounded-lg border border-slate-200 p-3 hover:bg-slate-50 min-h-11 flex items-start gap-2"
                onClick={() => { setPicking(false); setEditing({ template: t }) }} data-testid={`p14-onb-template-${t.id}`}>
                <FileText size={16} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
                <span className="min-w-0"><span className="block text-sm font-medium text-slate-900">{t.title}</span>
                  <span className="block text-xs text-slate-500">{t.questions.length} questions · on joining and yearly on the first business day of January</span></span>
              </button>
            ))}
            <button type="button" className="w-full text-start rounded-lg border border-slate-200 p-3 hover:bg-slate-50 min-h-11 flex items-start gap-2"
              onClick={() => { setPicking(false); setEditing({}) }} data-testid="p14-onb-template-blank">
              <Plus size={16} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" />
              <span className="text-sm font-medium text-slate-900">A Blank Form</span>
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}

function Counts({ r }) {
  return (
    <p className="text-xs text-slate-600 flex flex-wrap gap-x-3 gap-y-1">
      <span>{r.asked} asked</span>
      <span className="text-emerald-800 inline-flex items-center gap-1"><CheckCircle2 size={12} aria-hidden="true" /> {r.submitted} sent</span>
      <span className="inline-flex items-center gap-1"><Clock size={12} aria-hidden="true" /> {r.pending} to answer</span>
      {r.overdue > 0 && <span className="text-amber-800 inline-flex items-center gap-1"><AlertTriangle size={12} aria-hidden="true" /> {r.overdue} overdue</span>}
    </p>
  )
}

function AnswerModal({ answerId, onClose }) {
  const q = useQuery({ queryKey: ['disclosure-answer', answerId], queryFn: () => api.get(`/api/disclosures/answers/${answerId}`).then((r) => r.data), staleTime: 0, gcTime: 0 })
  const d = q.data
  return (
    <Modal title={d ? d.employee.name : 'Answers'} subtitle={d ? `${d.round.title} · sent ${fmtDay(d.submitted_at)}` : undefined} onClose={onClose} testid="p14-onb-answer">
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the answers" />
        : <AnswerList questions={d.questions} answers={d.answers} labels={YES_NO} />}
      <p className="text-xs text-slate-500 mt-4">Restricted. Opening these answers is recorded in the audit log.</p>
    </Modal>
  )
}

function RoundDetail({ id, canChange, onBack }) {
  const qc = useQueryClient()
  const [filter, setFilter] = useState('all')
  const [opened, setOpened] = useState(null)
  const [ask, dialog] = useConfirm()
  const q = useQuery({ queryKey: ['disclosure-round', id], queryFn: () => api.get(`/api/disclosures/rounds/${id}`).then((r) => r.data) })
  const remind = useMutation({
    mutationFn: () => api.post(`/api/disclosures/rounds/${id}/remind`).then((r) => r.data),
    onSuccess: (d) => { toast.success(`Reminded ${d.reminded} ${d.reminded === 1 ? 'person' : 'people'}`); qc.invalidateQueries({ queryKey: ['disclosure-round', id] }) },
    onError: (e) => toast.error(splitErrors(e, [], 'Could not send the reminders').toast),
  })
  const r = q.data
  const rows = useMemo(() => (r?.people || []).filter((p) => filter === 'all' || (filter === 'overdue' ? p.overdue : filter === 'pending' ? p.status === 'pending' : p.status === 'submitted')), [r, filter])
  return (
    <div className="space-y-3" data-testid="p14-onb-round">
      <button type="button" className="inline-flex items-center gap-1 min-h-11 sm:min-h-0 text-sm text-slate-500 hover:text-slate-800" onClick={onBack} data-testid="p14-onb-round-back">
        <ArrowLeft size={15} className="rtl:rotate-180" aria-hidden="true" /> All Rounds
      </button>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} fallback="Could not load the round" testId="p14-onb-round-error" /> : (
        <>
          <div className="card p-4 space-y-2">
            <div className="flex flex-wrap items-start gap-2">
              <div className="min-w-0 me-auto">
                <h2 className="section-title [overflow-wrap:anywhere]"><bdi>{r.title}</bdi></h2>
                <p className="text-xs text-slate-500">{ROUND_KIND[r.kind]} · opened {fmtDay(r.opened_on)}{r.due_on && <> · due {fmtDay(r.due_on)}</>}</p>
                {r.note && <p className="text-sm text-slate-600 mt-1">Note: <bdi>{r.note}</bdi></p>}
              </div>
              {canChange && r.pending > 0 && (
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0" disabled={remind.isPending} data-testid="p14-onb-round-remind"
                  onClick={async () => { if (await ask({ title: 'Remind Them Now?', text: `${r.pending} ${r.pending === 1 ? 'person gets' : 'people get'} a reminder now.`, confirmLabel: 'Send Reminders' })) remind.mutate() }}>
                  {remind.isPending ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <BellRing size={14} aria-hidden="true" />} Remind Everyone Still to Answer
                </button>
              )}
            </div>
            <Counts r={r} />
          </div>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Show">
            {[['all', `All (${r.asked})`], ['overdue', `Overdue (${r.overdue})`], ['pending', `To Answer (${r.pending})`], ['submitted', `Sent (${r.submitted})`]].map(([k, l]) => (
              <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)} data-testid={`p14-onb-round-filter-${k}`}
                className={`rounded-full border px-3 min-h-11 sm:min-h-8 text-sm ${filter === k ? 'border-brand-600 bg-brand-50 text-brand-800' : 'border-slate-200 text-slate-700 hover:bg-slate-50'}`}>{l}</button>
            ))}
          </div>
          {!rows.length ? <div className="card"><EmptyState icon={Users} title="Nobody here" text="No one matches this filter." compact testid="p14-onb-round-empty" /></div> : (
            <ul className="card divide-y divide-slate-100" data-testid="p14-onb-round-people">
              {rows.map((p) => (
                <li key={p.answer_id} className="flex flex-wrap items-center gap-2 p-3" data-testid={`p14-onb-person-${p.employee.id}`}>
                  <div className="min-w-0 me-auto">
                    <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]"><bdi>{p.employee.name}</bdi>
                      {p.employee.employee_code && <span className="ms-1.5 font-mono text-xs text-slate-500" dir="ltr">#{p.employee.employee_code}</span>}
                      {!p.employee.is_active && <span className="ms-1.5 text-xs text-slate-500">(left)</span>}</p>
                    <p className={`text-xs ${p.overdue ? 'text-amber-800' : 'text-slate-500'}`}>
                      {p.status === 'submitted' ? `Sent ${fmtDay(p.submitted_at)}${p.late ? ' (late)' : ''}`
                        : `${p.overdue ? 'Overdue: due' : 'Due'} ${fmtDay(p.due_on)}${p.reminders ? ` · ${p.reminders} ${p.reminders === 1 ? 'reminder' : 'reminders'}` : ''}`}
                    </p>
                  </div>
                  {p.status === 'submitted' ? (
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => setOpened(p.answer_id)} data-testid={`p14-onb-person-view-${p.employee.id}`}>
                      <Eye size={14} aria-hidden="true" /> View Answers
                    </button>
                  ) : (
                    <span className={`chip ${p.overdue ? 'bg-amber-50 text-amber-800' : 'bg-slate-100 text-slate-700'}`}>{p.overdue ? 'Overdue' : 'To Answer'}</span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {opened && <AnswerModal answerId={opened} onClose={() => setOpened(null)} />}
      {dialog}
    </div>
  )
}

function RoundsTab({ formId, setFormId, roundId, setRoundId, canChange, forms }) {
  const q = useQuery({ queryKey: ['disclosure-rounds', formId || 'all'], queryFn: () => api.get('/api/disclosures/rounds', { params: formId ? { form_id: formId } : {} }).then((r) => r.data), enabled: !roundId })
  if (roundId) return <RoundDetail id={roundId} canChange={canChange} onBack={() => setRoundId(null)} />
  return (
    <div className="space-y-3">
      <div className="sm:max-w-sm">
        <label htmlFor="p14-onb-rounds-form" className="label">Form</label>
        <select id="p14-onb-rounds-form" className="input min-h-11 sm:min-h-0" value={formId || ''} onChange={(e) => setFormId(e.target.value ? Number(e.target.value) : null)} data-testid="p14-onb-rounds-form">
          <option value="">All forms</option>
          {(forms || []).map((f) => <option key={f.id} value={f.id}>{f.title}</option>)}
        </select>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the rounds" testId="p14-onb-rounds-error" />
      ) : !q.data.length ? (
        <div className="card"><EmptyState icon={ListChecks} title="No rounds yet" text="A round starts on a form's yearly day, with each new joiner, or when you press Ask Now." testid="p14-onb-rounds-empty" /></div>
      ) : (
        <ul className="grid gap-3 lg:grid-cols-2" data-testid="p14-onb-rounds">
          {q.data.map((r) => (
            <li key={r.id}>
              <button type="button" className={`card w-full text-start p-4 space-y-1.5 hover:bg-slate-50 ${r.overdue ? 'border-amber-300' : ''}`} onClick={() => setRoundId(r.id)} data-testid={`p14-onb-round-${r.id}`}>
                <span className="block font-semibold text-slate-900 [overflow-wrap:anywhere]"><bdi>{r.title}</bdi></span>
                <span className="block text-xs text-slate-500">{ROUND_KIND[r.kind]} · opened {fmtDay(r.opened_on)}{r.due_on && <> · due {fmtDay(r.due_on)}</>}</span>
                <Counts r={r} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function DisclosuresAdmin() {
  const { can } = useAuth()
  const canChange = can('hr.full') || can('area.disclosures.change')
  const [params, setParams] = useSearchParams()
  const roundId = params.get('round') ? Number(params.get('round')) : null
  const tab = roundId ? 'rounds' : params.get('tab') || 'forms'
  const formId = params.get('form') ? Number(params.get('form')) : null
  const go = (patch) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) if (v == null || v === '') next.delete(k); else next.set(k, String(v))
    setParams(next, { replace: false })
  }
  const allowed = can('disclosures.manage')
  const meta = useQuery({ queryKey: ['disclosure-meta'], queryFn: () => api.get('/api/disclosures/meta').then((r) => r.data), staleTime: 300_000, enabled: allowed })
  const forms = useQuery({ queryKey: ['disclosure-forms'], queryFn: () => api.get('/api/disclosures/forms').then((r) => r.data), enabled: allowed })
  if (!allowed) {
    return <div className="card"><EmptyState icon={ClipboardPen} title="Disclosures are restricted" text="Only HR with the Disclosures access sees the forms and the answers. Ask an HR Head." testid="p14-onb-no-access" /></div>
  }
  return (
    <div className="space-y-4 max-w-5xl" data-testid="p14-onb-admin-page">
      <div className="min-w-0">
        <h1 className="page-title flex items-center gap-2"><ClipboardPen size={22} className="text-brand-600" aria-hidden="true" /> Disclosures</h1>
        <p className="page-subtitle">Yearly and on-joining disclosures (related parties, connected parties, conflicts of interest): who is asked, who is overdue, and the answers. Restricted to HR with the Disclosures access.</p>
      </div>
      <Tabs label="Disclosures" idBase="p14-onb" value={tab} onChange={(id) => go({ tab: id, round: null })}
        tabs={[{ id: 'forms', label: 'Forms', testid: 'p14-onb-tab-forms' }, { id: 'rounds', label: 'Rounds', testid: 'p14-onb-tab-rounds' }]} />
      {tab === 'forms'
        ? <FormsTab canChange={canChange} meta={meta.data} onRounds={(id) => go({ tab: 'rounds', form: id, round: null })} />
        : <RoundsTab formId={formId} setFormId={(id) => go({ form: id })} roundId={roundId} setRoundId={(id) => go({ round: id, tab: 'rounds' })} canChange={canChange} forms={forms.data} />}
    </div>
  )
}
