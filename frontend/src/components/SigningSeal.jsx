import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, FileSearch, Loader2, ShieldCheck, Upload, X, XCircle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import { errorText, fieldErrors } from '../services/errors'
import { focusFirstError } from '../services/validate'
import { FieldError, errProps, fmtDay, fmtWhen } from './journeyCommon'

// 28 O: the company's seal on signed letters, and checking a signed PDF that comes back

function Problem({ text, testid }) {
  if (!text) return null
  return (
    <p className="flex items-start gap-1.5 text-sm text-red-700" role="alert" data-testid={testid}>
      <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" /> <span className="min-w-0 break-words">{text}</span>
    </p>
  )
}

function SealUpload({ entity, onSaved }) {
  const fileRef = useRef(null)
  const [file, setFile] = useState(null)
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState({})
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('file', file)
      if (password) fd.append('password', password)
      if (entity) fd.append('entity_id', entity)
      return api.post('/api/hiring/seal', fd).then((r) => r.data)
    },
    onSuccess: (d) => {
      setFile(null)
      setPassword('')
      setErrors({})
      setErr('')
      if (fileRef.current) fileRef.current.value = ''
      onSaved()
      toast.success(`Seal saved: ${d?.subject || 'certificate'}`)
    },
    onError: (e) => {
      const fe = fieldErrors(e)
      if (fe.file || fe.password) { setErrors({ file: fe.file, password: fe.password }); setErr(''); focusFirstError(); return }
      setErr(errorText(e, 'Could not save the certificate'))
    },
  })
  const submit = (e) => {
    e.preventDefault()
    if (!file) { setErrors({ file: 'Choose a .pfx or .p12 file' }); fileRef.current?.focus(); return }
    setErrors({})
    setErr('')
    save.mutate()
  }
  return (
    <form className="space-y-3" onSubmit={submit} noValidate data-testid="seal-upload">
      <h3 className="text-sm font-semibold text-slate-900">Use Your Own Certificate</h3>
      <p className="text-xs text-slate-500">A document-signing certificate from a trusted provider (.pfx / .p12, up to 200 KB). Letters signed from now on carry it.</p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="seal-file" className="label label-req">Certificate file</label>
          <input id="seal-file" ref={fileRef} type="file" accept=".pfx,.p12,application/x-pkcs12" className="block w-full text-sm min-h-11 sm:min-h-0"
            onChange={(e) => { setFile(e.target.files?.[0] || null); if (errors.file) setErrors((x) => ({ ...x, file: undefined })) }}
            {...errProps('seal-file', errors.file)} />
          <FieldError id="seal-file-error" text={errors.file} />
        </div>
        <div>
          <label htmlFor="seal-password" className="label">Password</label>
          <input id="seal-password" type="password" className="input min-h-11 sm:min-h-0" autoComplete="off" value={password}
            onChange={(e) => { setPassword(e.target.value); if (errors.password) setErrors((x) => ({ ...x, password: undefined })) }}
            {...errProps('seal-password', errors.password)} />
          <FieldError id="seal-password-error" text={errors.password} />
        </div>
      </div>
      <Problem text={err} testid="seal-upload-error" />
      <button type="submit" className="btn-primary min-h-11 sm:min-h-0 w-full sm:w-auto justify-center" disabled={save.isPending} data-testid="seal-upload-save">
        {save.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Upload size={15} aria-hidden="true" />} Upload Certificate
      </button>
    </form>
  )
}

// url: the check route (28 R agreements use /api/agreements/check)
export function CheckPdf({ url = '/api/hiring/check-pdf', hint = 'Someone sent back a signed letter? Pick the PDF to see if it is one we signed and if anything in it changed.' }) {
  const fileRef = useRef(null)
  const [err, setErr] = useState('')
  const check = useMutation({
    mutationFn: (file) => {
      const fd = new FormData()
      fd.append('file', file)
      return api.post(url, fd).then((r) => r.data)
    },
    onSuccess: () => setErr(''),
    onError: (e) => setErr(errorText(e, 'Could not check the PDF')),
  })
  const r = check.data
  const pick = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    check.reset()
    check.mutate(f)
  }
  let verdict = null
  if (r && !check.isPending) {
    if (r.intact === true) verdict = <span className="inline-flex items-center gap-1 font-medium text-emerald-700" data-testid="check-pdf-intact"><CheckCircle2 size={15} aria-hidden="true" /> Seal intact</span>
    else if (r.intact === false) verdict = <span className="inline-flex items-center gap-1 font-medium text-red-700" data-testid="check-pdf-changed"><XCircle size={15} aria-hidden="true" /> Changed after signing</span>
    else verdict = <span className="font-medium text-slate-700" data-testid="check-pdf-no-seal">No seal</span>
  }
  return (
    <div className="space-y-3" data-testid="check-pdf">
      <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5"><FileSearch size={15} className="text-brand-600" aria-hidden="true" /> Check a Signed PDF</h3>
      <p className="text-xs text-slate-500">{hint}</p>
      <div>
        <label htmlFor="check-pdf-file" className="label">PDF file</label>
        <input id="check-pdf-file" ref={fileRef} type="file" accept="application/pdf,.pdf" className="block w-full text-sm min-h-11 sm:min-h-0"
          onChange={pick} disabled={check.isPending} />
      </div>
      {check.isPending && <p className="flex items-center gap-2 text-sm text-slate-500" role="status"><Loader2 size={15} className="animate-spin" aria-hidden="true" /> Checking…</p>}
      <Problem text={err} testid="check-pdf-error" />
      {r && !check.isPending && (
        <div className="rounded-lg border border-slate-200 p-3 space-y-2 text-sm" role="status" data-testid="check-pdf-result">
          <p className={r.ours ? 'text-emerald-800' : 'text-slate-800'} data-testid="check-pdf-ours">
            {r.ours ? <>This is a document we sealed: <b>{r.what}</b></> : 'Not a document we sealed'}
          </p>
          <p>{verdict}</p>
          {r.error && <p className="text-amber-800">{r.error}</p>}
          {(r.seals || []).length > 0 && (
            <ul className="space-y-1.5">
              {r.seals.map((s, i) => (
                <li key={`${s.field}-${i}`} className="rounded-md bg-slate-50 px-2 py-1.5 [overflow-wrap:anywhere]">
                  <span className={s.intact ? 'text-emerald-700' : 'text-red-700'}>{s.intact ? 'Intact' : 'Changed'}</span>
                  {' · '}{s.signer || 'Unknown signer'}{s.signed_at && <> · {fmtWhen(s.signed_at)}</>}
                  {s.ours && <span className="ms-1 text-emerald-700">(our seal)</span>}
                  {s.covers_whole_file === false && <span className="block text-xs text-amber-800">Something was added to the file after this seal.</span>}
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-slate-500 break-all" dir="ltr">SHA-256 {r.sha256}</p>
        </div>
      )}
    </div>
  )
}

export default function SigningSeal({ onClose }) {
  const qc = useQueryClient()
  const entities = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), staleTime: 300_000, retry: false })
  const list = Array.isArray(entities.data) ? entities.data : []
  const [entity, setEntity] = useState('')
  const seal = useQuery({
    queryKey: ['hiring-seal', entity || 'default'],
    queryFn: () => api.get('/api/hiring/seal', { params: { entity_id: entity || undefined } }).then((r) => r.data),
  })
  const s = seal.data
  return (
    <section className="card p-4 space-y-4 min-w-0" id="signing-seal" data-testid="signing-seal" aria-labelledby="signing-seal-title">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="signing-seal-title" className="text-base font-semibold text-slate-900 flex items-center gap-2"><ShieldCheck size={16} className="text-brand-600" aria-hidden="true" /> Signing & Seal</h2>
          <p className="text-xs text-slate-500 mt-0.5">Every signed offer and appointment letter is sealed with the company's certificate, so any change to the PDF shows.</p>
        </div>
        <button type="button" onClick={onClose} aria-label="Close signing and seal" data-testid="signing-seal-close"
          className="p-2 -m-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 inline-flex items-center justify-center shrink-0">
          <X size={18} />
        </button>
      </div>
      {list.length > 1 && (
        <div className="max-w-sm">
          <label htmlFor="seal-entity" className="label">Company</label>
          <select id="seal-entity" className="input min-h-11 sm:min-h-0" value={entity} onChange={(e) => setEntity(e.target.value)}>
            <option value="">Default company</option>
            {list.map((e) => <option key={e.id} value={String(e.id)}>{e.name}</option>)}
          </select>
        </div>
      )}
      {seal.isLoading ? <LoadingSpinner /> : seal.isError ? (
        <LoadError compact error={seal.error} onRetry={seal.refetch} retrying={seal.isFetching} fallback="Could not load the seal" testId="seal-error" />
      ) : (
        <dl className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm" data-testid="seal-info">
          <div><dt className="text-xs text-slate-500">Seal</dt><dd className="font-medium" data-testid="seal-source">{s?.source === 'uploaded' ? 'Your uploaded certificate' : 'Made by the app'}</dd></div>
          <div className="min-w-0"><dt className="text-xs text-slate-500">Issued to</dt><dd className="font-medium break-words">{s?.subject || '—'}</dd></div>
          <div><dt className="text-xs text-slate-500">Valid until</dt><dd className="font-medium">{s?.valid_to ? fmtDay(s.valid_to) : '—'}</dd></div>
          {s?.trusted_by_adobe
            ? <div className="sm:col-span-3 text-emerald-700 flex items-center gap-1.5"><CheckCircle2 size={15} aria-hidden="true" /> Adobe Reader shows the signer as trusted.</div>
            : s?.note && <div className="sm:col-span-3 flex items-start gap-1.5 rounded-md bg-amber-50 border border-amber-200 px-2 py-1.5 text-amber-900" data-testid="seal-note"><AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> {s.note}</div>}
        </dl>
      )}
      <hr className="border-slate-200" />
      <SealUpload entity={entity} onSaved={() => qc.invalidateQueries({ queryKey: ['hiring-seal'] })} />
      <hr className="border-slate-200" />
      <CheckPdf />
    </section>
  )
}
