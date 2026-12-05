import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Landmark, Loader2, Pencil, Plus, Trash2, FileText, BadgeCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { errorText, fieldErrors } from '../services/errors'

const FIELDS = [
  ['uan', 'UAN (PF)', '12 digits'], ['pf_number', 'PF member no.', ''], ['esic_ip', 'ESIC IP number', '10 digits'],
  ['pan', 'PAN', 'ABCDE1234F'], ['bank_name', 'Bank', ''], ['bank_account', 'Account number', ''],
  ['bank_ifsc', 'IFSC', 'HDFC0001234'],
  // Phase 6 C (Gulf WPS / Mudad)
  ['wps_person_id', 'Labour card no. / Iqama / QID / Civil ID / CPR', 'UAE: MOHRE no.; KSA: Iqama; QA: QID; KW, OM: Civil ID; BH: CPR'], ['iban', 'IBAN', 'AE07 0331 …'],
  ['bank_routing_code', 'Bank routing / bank code', 'UAE: 9 digits; Qatar, Oman: the bank code'],
]

/* India statutory and bank details (Phase 6 B): the PF ECR, ESIC file and bulk
 * NEFT file use them. HR edits; the employee sees theirs, masked. */
export default function StatutoryDetails({ employeeId }) {
  const { user, can } = useAuth()
  const isHR = user?.role === 'admin'
  return (
    <>
      <StatutoryCard employeeId={employeeId} isHR={isHR} />
      {isHR && can('payroll.compute') && <PtExemptions employeeId={employeeId} />}
    </>
  )
}

function StatutoryCard({ employeeId, isHR }) {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState({})
  const { data, isLoading } = useQuery({
    queryKey: ['statutory', employeeId],
    queryFn: () => api.get(`/api/compliance/employees/${employeeId}/statutory`).then((r) => r.data),
  })
  useEffect(() => { if (data) setForm(data) }, [data])
  const save = useMutation({
    mutationFn: (body) => api.put(`/api/compliance/employees/${employeeId}/statutory`, body).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['statutory', employeeId], d); setEditing(false); toast.success('Statutory details saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  const submit = (e) => {
    e.preventDefault()
    const body = Object.fromEntries(FIELDS.map(([k]) => [k, (form[k] || '').trim() || null]))
    save.mutate({ ...body, payment_mode: form.payment_mode || 'bank' })
  }
  return (
    <div className="card p-5 space-y-3" data-testid="statutory-details">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold text-slate-800 flex items-center gap-2"><Landmark size={17} className="text-brand-600" /> Statutory & bank</h2>
        {isHR && !editing && <button className="btn-secondary text-xs" onClick={() => setEditing(true)}><Pencil size={13} /> Edit</button>}
      </div>
      {isLoading ? <Loader2 className="animate-spin text-slate-400" size={18} /> : editing ? (
        <form onSubmit={submit} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {FIELDS.map(([k, label, ph]) => (
            <div key={k}><label className="label" htmlFor={`st-${k}`}>{label}</label>
              <input id={`st-${k}`} className="input font-mono" placeholder={ph} value={form[k] || ''}
                onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></div>
          ))}
          <div><label className="label" htmlFor="st-mode">Salary paid by</label>
            <select id="st-mode" className="input" value={form.payment_mode || 'bank'} onChange={(e) => setForm({ ...form, payment_mode: e.target.value })}>
              <option value="bank">Bank transfer (NEFT file)</option><option value="cash">Cash (cash register)</option>
            </select></div>
          <div className="sm:col-span-2 flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => { setForm(data); setEditing(false) }}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" />} Save</button>
          </div>
        </form>
      ) : (
        <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
          {FIELDS.map(([k, label]) => (
            <div key={k}><dt className="text-xs text-slate-500">{label}</dt><dd className="font-mono text-slate-800">{data?.[k] || '—'}</dd></div>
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
    onError: (e) => { const f = fieldErrors(e); setErrs(Object.keys(f).length ? { fields: f, text: '' } : { fields: {}, text: errorText(e, 'Could not add the exemption') }) },
  })
  const del = useMutation({
    mutationFn: (id) => api.delete(`/api/compliance/pt-exemptions/${id}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: key }); setSure(null); toast.success('Exemption removed') },
    onError: (e) => toast.error(errorText(e, 'Could not remove it')),
  })
  const download = (d) => api.get(`/api/documents/download/${d.filename}`, { responseType: 'blob' })
    .then(({ data: blob }) => { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = d.filename; a.click(); URL.revokeObjectURL(a.href) })
    .catch(() => toast.error('Download failed'))
  const err = (k) => errs.fields[k] && <p id={`ptx-${k}-error`} className="text-xs text-red-600 mt-1" role="alert">{errs.fields[k]}</p>
  const aria = (k) => (errs.fields[k] ? { 'aria-invalid': true, 'aria-describedby': `ptx-${k}-error` } : {})
  return (
    <div className="card p-5 space-y-3" data-testid="pt-exemptions">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold text-slate-800 flex items-center gap-2"><BadgeCheck size={17} className="text-brand-600" /> Professional tax exemptions</h2>
        {!adding && <button type="button" className="btn-secondary text-xs" onClick={() => { setErrs({ fields: {}, text: '' }); setAdding(true) }}><Plus size={13} /> Add exemption</button>}
      </div>
      {isLoading ? <Loader2 className="animate-spin text-slate-400" size={18} /> : rows.length === 0 ? <p className="text-sm text-slate-400">None: professional tax follows the state's rules.</p> : (
        <ul className="divide-y divide-slate-100 text-sm">
          {rows.map((x) => {
            const d = x.document_id ? docOf(x.document_id) : null
            return (
              <li key={x.id} className="py-2 flex flex-wrap items-start gap-3">
                <div className="flex-1 min-w-0">
                  <p className="font-medium text-slate-800 first-letter:uppercase">{x.label}</p>
                  <p className="text-xs text-slate-500">{x.valid_from} – {x.valid_to || 'open'}{x.note ? ` · ${x.note}` : ''}</p>
                  {x.document_id && (d
                    ? <button type="button" className="text-xs text-brand-700 hover:underline inline-flex items-center gap-1" onClick={() => download(d)}><FileText size={12} /> {d.document_type} ({d.filename})</button>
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
          onSubmit={(e) => { e.preventDefault(); setErrs({ fields: {}, text: '' }); add.mutate() }}>
          <div><label className="label" htmlFor="ptx-reason">Reason</label>
            <select id="ptx-reason" className="input" value={form.reason} onChange={(e) => set('reason', e.target.value)} {...aria('reason')}>{REASONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>{err('reason')}</div>
          <div><label className="label" htmlFor="ptx-doc">Document</label>
            <select id="ptx-doc" className="input" value={form.document_id} onChange={(e) => set('document_id', e.target.value)} disabled={docs.isLoading} {...aria('document_id')}>
              <option value="">— None —</option>{docList.map((d) => <option key={d.id} value={d.id}>{d.document_type} ({d.filename})</option>)}
            </select>{err('document_id')}</div>
          <div><label className="label" htmlFor="ptx-from">From</label>
            <input id="ptx-from" type="date" className="input" required value={form.valid_from} onChange={(e) => set('valid_from', e.target.value)} {...aria('valid_from')} />{err('valid_from')}</div>
          <div><label className="label" htmlFor="ptx-to">To <span className="font-normal text-slate-400">(optional)</span></label>
            <input id="ptx-to" type="date" className="input" value={form.valid_to} onChange={(e) => set('valid_to', e.target.value)} {...aria('valid_to')} />{err('valid_to')}</div>
          <div className="sm:col-span-2"><label className="label" htmlFor="ptx-note">Note</label>
            <input id="ptx-note" className="input" maxLength={300} value={form.note} onChange={(e) => set('note', e.target.value)} {...aria('note')} />{err('note')}</div>
          {errs.text && <p className="sm:col-span-2 text-sm text-red-600" role="alert">{errs.text}</p>}
          <div className="sm:col-span-2 flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => { setAdding(false); setForm(blank); setErrs({ fields: {}, text: '' }) }}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={add.isPending}>{add.isPending && <Loader2 size={15} className="animate-spin" />} Add</button>
          </div>
        </form>
      )}
    </div>
  )
}
