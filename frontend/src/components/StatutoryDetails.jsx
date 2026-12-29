import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Landmark, Loader2, Pencil, Plus, Trash2, FileText, BadgeCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { errorText, fieldErrors } from '../services/errors'
import EmptyState from '../components/EmptyState'
import { checkForm, focusFirstError, invalidProps, confirmDiscard } from '../services/validate'
import { splitErrors, FormError } from './expenseCommon'
import { ConfirmDialog } from './hiringCommon'
import RevealField from './RevealField'

const FIELDS = [
  ['uan', 'UAN (PF)', '12 digits'], ['pf_number', 'PF member no.', ''], ['esic_ip', 'ESIC IP number', '10 digits'],
  ['pan', 'PAN', 'ABCDE1234F'], ['bank_name', 'Bank', ''], ['bank_account', 'Account number', ''],
  ['bank_ifsc', 'IFSC', 'HDFC0001234'],
  // Phase 6 C (Gulf WPS / Mudad)
  ['wps_person_id', 'Labour card no. / Iqama / QID / Civil ID / CPR', 'UAE: MOHRE no.; KSA: Iqama; QA: QID; KW, OM: Civil ID; BH: CPR'], ['iban', 'IBAN', 'AE07 0331 …'],
  ['bank_routing_code', 'Bank routing / bank code', 'UAE: 9 digits; Qatar, Oman: the bank code'],
]
// §79: Jamaica's TRN and NIS number, first for a Jamaican company's people (or when one is saved)
const JM_FIELDS = [['trn', 'TRN', '123-456-789'], ['nis_number', 'NIS Number', 'A123456']]
// The server's formats (routers/compliance.py), checked without spaces and upper-cased as it does
const FORMATS = {
  uan: [/^\d{12}$/, 'UAN: 12 digits'], esic_ip: [/^\d{10}$/, 'ESIC IP number: 10 digits'], pan: [/^[A-Z]{5}\d{4}[A-Z]$/, 'PAN: e.g. ABCDE1234F'],
  bank_ifsc: [/^[A-Z]{4}0[A-Z0-9]{6}$/, 'IFSC: 11 characters, e.g. HDFC0001234'], bank_account: [/^\d{6,18}$/, 'Bank account: 6 to 18 digits'],
  iban: [/^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$/, 'IBAN: e.g. AE07 0331 2345 6789 0123 456'],
  bank_routing_code: [/^[A-Z0-9]{3,9}$/, 'Bank routing / bank code: 3 to 9 letters or digits (UAE: the 9-digit routing code)'],
  wps_person_id: [/^[A-Z0-9]{5,20}$/, 'Labour card / Iqama number: 5 to 20 letters or digits'],
  trn: [/^\d{9}$/, 'TRN: 9 digits, e.g. 123-456-789'], nis_number: [/^[A-Z0-9]{6,12}$/, 'NIS number: 6 to 12 letters or digits, e.g. A123456'],
}
const DASHES_OK = ['trn', 'nis_number']
const LIMITS = { pf_number: { max: 30 }, bank_name: { max: 100 } }
const MAXLEN = { uan: 16, esic_ip: 14, pan: 12, bank_ifsc: 14, bank_account: 24, bank_routing_code: 12, wps_person_id: 26, iban: 44, pf_number: 30, bank_name: 100, trn: 13, nis_number: 16 }   // room for spaces, which the server drops
const NUMERIC = ['uan', 'esic_ip', 'bank_account', 'trn']
const masked = (v) => typeof v === 'string' && v.includes('•')

/* India statutory and bank details (Phase 6 B): the PF ECR, ESIC file and bulk
 * NEFT file use them. HR edits; the employee sees theirs, masked. */
export default function StatutoryDetails({ employeeId, entityId, currency }) {
  const { user, can } = useAuth()
  const isHR = user?.role === 'admin'
  return (
    <>
      <StatutoryCard employeeId={employeeId} isHR={isHR} entityId={entityId} currency={currency} />
      {isHR && can('payroll.compute') && <PtExemptions employeeId={employeeId} />}
    </>
  )
}

function StatutoryCard({ employeeId, isHR, entityId, currency }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [asking, setAsking] = useState(false)
  const [opening, setOpening] = useState(false)
  const [form, setForm] = useState({})
  const [start, setStart] = useState({})
  const [kept, setKept] = useState([])
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const { data, isLoading } = useQuery({
    queryKey: ['statutory', employeeId],
    queryFn: () => api.get(`/api/compliance/employees/${employeeId}/statutory`).then((r) => r.data),
  })
  const ents = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), enabled: isHR && !!entityId, staleTime: 300_000 })
  const country = (ents.data || []).find((x) => x.id === entityId)?.country
  const jm = country ? country === 'JM' : currency === 'JMD'
  const fields = jm || data?.trn || data?.nis_number ? [...JM_FIELDS, ...FIELDS] : FIELDS
  useEffect(() => { if (data && !editing) setForm(data) }, [data, editing])
  // §66 phase 6: the full numbers come only through Show (each one logged)
  const reveal = (keys) => api.post(`/api/compliance/employees/${employeeId}/statutory/reveal`, { fields: keys }).then((r) => r.data)
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/compliance/employees/${employeeId}/statutory`, body).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['statutory', employeeId], d); setEditing(false); toast.success('Statutory details saved') },
    onError: (e) => { const r = splitErrors(e, fields.map(([k]) => k).concat('payment_mode'), 'Could not save the statutory details'); setErrors(r.fields); setError(r.text); focusFirstError() },
  })
  const openForm = (shown = {}) => {
    const f = { ...data, ...shown }
    const still = fields.map(([k]) => k).filter((k) => masked(f[k]))       // masked and not shown: left as they are
    still.forEach((k) => { f[k] = '' })
    setForm(f); setStart(f); setKept(still); setErrors({}); setError(''); setEditing(true)
  }
  const startEdit = () => { if (data?.can_reveal?.length) setAsking(true); else openForm() }
  const showAndEdit = async () => {
    setOpening(true)
    try { openForm(await reveal(data.can_reveal)); setAsking(false) } catch (e) { toast.error(errorText(e, 'Could not show the numbers')) } finally { setOpening(false) }
  }
  const dirty = editing && (fields.some(([k]) => (form[k] || '') !== (start[k] || '')) || (form.payment_mode || 'bank') !== (start.payment_mode || 'bank'))
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, LIMITS)
    for (const [k, [re, msg]] of Object.entries(FORMATS)) {
      const v = String(form[k] || '').replace(DASHES_OK.includes(k) ? /[\s-]/g : /\s/g, '').toUpperCase()
      if (v && (form[k] || '') !== (start[k] || '') && !re.test(v)) errs[k] = msg       // an unchanged value is the server's to judge
    }
    setErrors(errs)
    setError('')
    if (Object.keys(errs).length) { focusFirstError(); return }
    const body = Object.fromEntries(fields.filter(([k]) => !(kept.includes(k) && !form[k])).map(([k]) => [k, (form[k] || '').trim() || null]))
    save.mutate({ ...body, payment_mode: form.payment_mode || 'bank' })
  }
  const cancel = () => { if (confirmDiscard(dirty)) { setForm(data); setErrors({}); setError(''); setEditing(false) } }
  return (
    <div className="card p-5 space-y-3" data-testid="statutory-details">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-slate-800 flex items-center gap-2"><Landmark size={17} className="text-brand-600" /> Statutory & Bank</h2>
        {isHR && !editing && <button className="btn-secondary text-xs" onClick={startEdit} data-testid="statutory-edit"><Pencil size={13} /> Edit</button>}
      </div>
      {asking && (
        <ConfirmDialog title="Edit Statutory Details" confirmLabel="Show Numbers and Edit" busy={opening} testid="statutory-reveal-edit"
          onConfirm={showAndEdit} onClose={() => setAsking(false)}>
          <p>The form shows the full ID and account numbers. Opening it is logged in the audit log.</p>
        </ConfirmDialog>
      )}
      {isLoading ? <Loader2 className="animate-spin text-slate-400" size={18} /> : editing ? (
        <form onSubmit={submit} noValidate className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {fields.map(([k, label, ph]) => (
            <div key={k} className="min-w-0"><label className="label" htmlFor={`st-${k}`}>{label}</label>
              <input id={`st-${k}`} className={`input font-mono${['pan', 'bank_ifsc', 'iban', 'wps_person_id', 'nis_number'].includes(k) ? ' uppercase' : ''}`}
                placeholder={kept.includes(k) ? `${data?.[k]} (unchanged)` : ph} value={form[k] || ''}
                maxLength={MAXLEN[k]} inputMode={NUMERIC.includes(k) ? 'numeric' : undefined} {...invalidProps(`st-${k}`, errors[k])}
                onChange={(e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }} />
              {errors[k] && <p id={`st-${k}-error`} className="field-error" role="alert">{errors[k]}</p>}</div>
          ))}
          <div><label className="label" htmlFor="st-mode">Salary paid by</label>
            <select id="st-mode" className="input" value={form.payment_mode || 'bank'} onChange={(e) => setForm({ ...form, payment_mode: e.target.value })}>
              <option value="bank">{jm ? 'Bank transfer (bank file)' : 'Bank transfer (NEFT file)'}</option><option value="cash">Cash (cash register)</option>
            </select></div>
          <div className="sm:col-span-2"><FormError text={error} testid="statutory-error" /></div>
          <div className="sm:col-span-2 flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={cancel}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
          </div>
        </form>
      ) : (
        <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
          {fields.map(([k, label]) => (
            <div key={k} className="min-w-0"><dt className="text-xs text-slate-500">{label}</dt>
              <dd className="font-mono text-slate-800 [overflow-wrap:anywhere]">
                {masked(data?.[k])
                  ? <RevealField value={data[k]} canReveal={!!data.can_reveal?.includes(k)} onReveal={() => reveal([k]).then((r) => r[k])}
                    label={label} testid={`st-view-${k}`} />
                  : data?.[k] || '—'}
              </dd></div>
          ))}
          <div><dt className="text-xs text-slate-500">Paid by</dt><dd className="text-slate-800">{data?.payment_mode === 'cash' ? 'Cash' : 'Bank'}</dd></div>
        </dl>
      )}
    </div>
  )
}

const REASONS = [['disability', 'Disability'], ['senior_citizen', 'Senior citizen'], ['armed_forces', 'Armed forces'], ['parent_of_disabled', 'Parent of a disabled child'], ['other', 'Other']]
const today = () => new Date().toISOString().slice(0, 10)

/* Roadmap 28 J: professional tax not deducted for this person while an exemption is in force (pay HR) */
function PtExemptions({ employeeId }) {
  const qc = useQueryClient()
  const key = ['pt-exemptions', employeeId]
  const blank = { reason: 'disability', valid_from: today(), valid_to: '', document_id: '', note: '' }
  const [adding, setAdding] = useState(false)
  const [form, setForm] = useState(blank)
  const [errs, setErrs] = useState({ fields: {}, text: '' })
  const [sure, setSure] = useState(null)
  const { data: rows = [], isLoading } = useQuery({ queryKey: key, queryFn: () => api.get(`/api/compliance/pt-exemptions?employee_id=${employeeId}`).then((r) => r.data) })
  const docs = useQuery({ queryKey: ['emp-letters', employeeId], queryFn: () => api.get(`/api/documents/list/${employeeId}`).then((r) => r.data) })
  const docList = (docs.data || []).filter((d) => d.status !== 'revoked')
  const docOf = (id) => (docs.data || []).find((d) => d.id === id)
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrs((x) => ({ fields: { ...x.fields, [k]: undefined }, text: '' })) }
  const add = useMutation({
    mutationFn: () => api.post('/api/compliance/pt-exemptions', {
      employee_id: employeeId, reason: form.reason, valid_from: form.valid_from, valid_to: form.valid_to || null,
      document_id: form.document_id ? Number(form.document_id) : null, note: form.note.trim() || null,
    }).then((r) => r.data),
    onSuccess: (x) => { qc.invalidateQueries({ queryKey: key }); toast.success(`PT exemption added: ${x.label}`); setForm(blank); setAdding(false) },
    onError: (e) => { const f = fieldErrors(e); setErrs(Object.keys(f).length ? { fields: f, text: '' } : { fields: {}, text: errorText(e, 'Could not add the exemption') }); focusFirstError() },
  })
  const del = useMutation({
    mutationFn: (id) => api.delete(`/api/compliance/pt-exemptions/${id}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: key }); setSure(null); toast.success('Exemption removed') },
    onError: (e) => toast.error(errorText(e, 'Could not remove it')),
  })
  const download = (d) => api.get(`/api/documents/download/${d.filename}`, { responseType: 'blob' })
    .then(({ data: blob }) => { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = d.filename; a.click(); URL.revokeObjectURL(a.href) })
    .catch((e) => toast.error(errorText(e, 'Could not download the document')))
  const err = (k) => errs.fields[k] && <p id={`ptx-${k}-error`} className="text-xs text-red-600 mt-1" role="alert">{errs.fields[k]}</p>
  const aria = (k) => (errs.fields[k] ? { 'aria-invalid': true, 'aria-describedby': `ptx-${k}-error` } : {})
  return (
    <div className="card p-5 space-y-3" data-testid="pt-exemptions">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-semibold text-slate-800 flex items-center gap-2"><BadgeCheck size={17} className="text-brand-600" /> Professional Tax Exemptions</h2>
        {!adding && <button type="button" className="btn-secondary text-xs" onClick={() => { setErrs({ fields: {}, text: '' }); setAdding(true) }}><Plus size={13} /> Add Exemption</button>}
      </div>
      {isLoading ? <Loader2 className="animate-spin text-slate-400" size={18} /> : rows.length === 0 ? (!adding && <EmptyState icon={BadgeCheck} compact title="No Exemptions" text="None: professional tax follows the state's rules. Add one for disability, a senior citizen and the like." />) : (
        <ul className="divide-y divide-slate-100 text-sm">
          {rows.map((x) => {
            const d = x.document_id ? docOf(x.document_id) : null
            return (
              <li key={x.id} className="py-2 flex flex-wrap items-start gap-3">
                <div className="flex-1 min-w-0">
                  <p className="font-medium text-slate-800 first-letter:uppercase">{x.label}</p>
                  <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">{x.valid_from} – {x.valid_to || 'open'}{x.note ? ` · ${x.note}` : ''}</p>
                  {x.document_id && (d
                    ? <button type="button" className="text-xs text-brand-700 hover:underline inline-flex items-center gap-1 max-w-full min-w-0" title={d.filename} onClick={() => download(d)}><FileText size={12} className="shrink-0" /> <span className="truncate">{d.document_type} ({d.filename})</span></button>
                    : <p className="text-xs text-slate-400">Document no. {x.document_id}</p>)}
                </div>
                {sure === x.id ? (
                  <span className="inline-flex items-center gap-1 text-xs">Remove?
                    <button type="button" className="btn-secondary text-xs py-0.5" disabled={del.isPending} onClick={() => del.mutate(x.id)}>Yes</button>
                    <button type="button" className="btn-secondary text-xs py-0.5" onClick={() => setSure(null)}>No</button></span>
                ) : <button type="button" className="p-1 text-slate-400 hover:text-red-600" aria-label={`Remove the ${x.label} exemption from ${x.valid_from}`} onClick={() => setSure(x.id)}><Trash2 size={14} /></button>}
              </li>
            )
          })}
        </ul>
      )}
      {adding && (
        <form className="grid grid-cols-1 sm:grid-cols-2 gap-3 border-t border-slate-100 pt-3" noValidate aria-label="Add a professional tax exemption"
          onSubmit={(e) => {
            e.preventDefault()
            const f = checkForm(form, { valid_from: { required: true, label: 'From' }, valid_to: { minDate: form.valid_from || undefined, minDateText: 'On or after the start' }, note: { max: 300 } })
            setErrs({ fields: f, text: '' })
            if (Object.keys(f).length) { focusFirstError(); return }
            add.mutate()
          }}>
          <div><label className="label" htmlFor="ptx-reason">Reason</label>
            <select id="ptx-reason" className="input" value={form.reason} onChange={(e) => set('reason', e.target.value)} {...aria('reason')}>{REASONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>{err('reason')}</div>
          <div><label className="label" htmlFor="ptx-doc">Document</label>
            <select id="ptx-doc" className="input" value={form.document_id} onChange={(e) => set('document_id', e.target.value)} disabled={docs.isLoading} {...aria('document_id')}>
              <option value="">— None —</option>{docList.map((d) => <option key={d.id} value={d.id}>{d.document_type} ({d.filename})</option>)}
            </select>{err('document_id')}</div>
          <div><label className="label label-req" htmlFor="ptx-from">From</label>
            <input id="ptx-from" type="date" className="input" value={form.valid_from} onChange={(e) => set('valid_from', e.target.value)} {...aria('valid_from')} />{err('valid_from')}</div>
          <div><label className="label" htmlFor="ptx-to">To <span className="font-normal text-slate-400">(optional)</span></label>
            <input id="ptx-to" type="date" className="input" min={form.valid_from || undefined} value={form.valid_to} onChange={(e) => set('valid_to', e.target.value)} {...aria('valid_to')} />{err('valid_to')}</div>
          <div className="sm:col-span-2"><label className="label" htmlFor="ptx-note">Note</label>
            <input id="ptx-note" className="input" maxLength={300} value={form.note} onChange={(e) => set('note', e.target.value)} {...aria('note')} />{err('note')}</div>
          <div className="sm:col-span-2"><FormError text={errs.text} testid="ptx-error" /></div>
          <div className="sm:col-span-2 flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => { if (!confirmDiscard(JSON.stringify(form) !== JSON.stringify(blank))) return; setAdding(false); setForm(blank); setErrs({ fields: {}, text: '' }) }}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={add.isPending}>{add.isPending && <Loader2 size={15} className="animate-spin" />} {add.isPending ? 'Saving…' : 'Add'}</button>
          </div>
        </form>
      )}
    </div>
  )
}
