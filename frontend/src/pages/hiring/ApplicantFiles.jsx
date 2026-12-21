import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Download, FileText, Loader2, RefreshCw, Upload } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { blobError } from '../../components/expenseCommon'
import { fmtWhen } from '../../components/journeyCommon'
import { cap } from '../../components/hiringCommon'
import EmptyState from '../../components/EmptyState'
import { focusFirstError, invalidProps } from '../../services/validate'

const KINDS = { resume: 'Resume', certificate: 'Certificate', id: 'ID', other: 'Other' }
const MAX_FILE = 10 * 1024 * 1024
const size = (n) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round((n || 0) / 1024))} KB`)

// The file through the API (it needs the sign-in), as an object URL
function useFileUrl(aid, file) {
  const [state, setState] = useState({ url: null, error: '', loading: false })
  useEffect(() => {
    if (!file) { setState({ url: null, error: '', loading: false }); return undefined }
    let url = null
    let live = true
    setState({ url: null, error: '', loading: true })
    api.get(`/api/recruit/applicants/${aid}/files/${file.id}`, { responseType: 'blob' })
      .then((r) => { url = URL.createObjectURL(r.data); if (live) setState({ url, error: '', loading: false }) })
      .catch(async (e) => { if (live) setState({ url: null, error: await blobError(e, 'Could not open the file'), loading: false }) })
    return () => { live = false; if (url) URL.revokeObjectURL(url) }
  }, [aid, file?.id])
  return state
}

/* The resume (preview + download), other files, upload and re-read. */
export default function ApplicantFiles({ applicant, hr }) {
  const qc = useQueryClient()
  const files = applicant.files || []
  const [chosen, setChosen] = useState(() => applicant.parsed?.file_id || files[0]?.id || null)
  const file = files.find((f) => f.id === chosen) || files[0] || null
  const { url, error, loading } = useFileUrl(applicant.id, file)
  const [upload, setUpload] = useState(null)
  const [kind, setKind] = useState('resume')
  const [upErr, setUpErr] = useState('')
  const done = () => qc.invalidateQueries({ queryKey: ['hiring'] })
  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('file', upload)
      fd.append('kind', kind)
      return api.post(`/api/recruit/applicants/${applicant.id}/files`, fd).then((r) => r.data)
    },
    onSuccess: (out) => {
      done()
      setUpload(null)
      setChosen(out.file.id)
      const p = out.parse
      if (!p) toast.success('File added')
      else if (p.status === 'failed') toast.error(`Added, but it could not be read: ${p.note || 'no text found'}`)
      else if (p.status === 'pending') toast.success('Added: the AI is reading the photo (a minute or two)')
      else toast.success(`Resume read${p.method === 'ai' ? ' by the AI' : ''}: check the fields`)
    },
    onError: (e) => { setUpErr(errorText(e, 'Could not upload the file')); focusFirstError() },
  })
  const reparse = useMutation({
    mutationFn: () => api.post(`/api/recruit/applicants/${applicant.id}/parse`, null, { params: file ? { file_id: file.id } : {} }).then((r) => r.data),
    onSuccess: (out) => { done(); const p = out.parse; (p.status === 'failed' ? toast.error : toast.success)(p.status === 'pending' ? 'The AI is reading the photo (a minute or two)' : p.note || (p.status === 'failed' ? 'Could not read it' : 'Read again: check the fields')) },
    onError: (e) => toast.error(errorText(e, 'Could not read the resume')),
  })
  const isPdf = (file?.mime || '').includes('pdf')
  const isImg = (file?.mime || '').startsWith('image/')
  return (
    <section className="card p-4 space-y-3" aria-labelledby="ap-files-h" data-testid="applicant-files">
      <div className="flex flex-wrap items-center gap-2">
        <h3 id="ap-files-h" className="text-sm font-semibold text-slate-900 me-auto">Resume and Files</h3>
        {hr && file && file.kind === 'resume' && !applicant.erased && (
          <button type="button" className="btn-secondary text-xs py-1" onClick={() => reparse.mutate()} disabled={reparse.isPending} data-testid="applicant-reparse">
            {reparse.isPending ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} Read Again
          </button>
        )}
        {file && url && (
          <a href={url} download={file.filename} className="btn-secondary text-xs py-1" data-testid="applicant-file-download"><Download size={13} /> Download</a>
        )}
      </div>
      {files.length > 1 && (
        <div>
          <label className="label" htmlFor="ap-file-pick">File</label>
          <select id="ap-file-pick" className="input" value={file?.id || ''} onChange={(e) => setChosen(Number(e.target.value))}>
            {files.map((f) => <option key={f.id} value={f.id}>{KINDS[f.kind] || cap(f.kind)}: {f.filename} ({size(f.size)}, {fmtWhen(f.uploaded_at)})</option>)}
          </select>
        </div>
      )}
      {!file ? (
        <EmptyState compact icon={FileText} title="No Resume Yet" text={hr && !applicant.erased ? 'Upload one below: it is read and fills in the details.' : 'HR adds it when they have one.'} />
      ) : (
        <div className="rounded-lg border border-slate-200 bg-slate-50 overflow-hidden" data-testid="applicant-file-preview">
          <p className="px-3 py-1.5 text-xs text-slate-500 border-b border-slate-200 flex items-center gap-1.5 bg-white min-w-0"><FileText size={12} className="shrink-0" aria-hidden="true" />
            <span className="truncate min-w-0" title={file.filename}>{file.filename}</span> <span className="shrink-0">· {size(file.size)}</span></p>
          {loading ? <p className="p-6 text-sm text-slate-500 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Opening…</p>
            : error ? <p className="p-4 text-sm text-red-700" role="alert">{error}</p>
              : isPdf && url ? <iframe src={url} title={`Resume of ${applicant.name}`} className="w-full h-[70vh] bg-white" />
                : isImg && url ? <img src={url} alt={`Resume of ${applicant.name}`} className="max-h-[70vh] mx-auto" />
                  : applicant.resume_text ? <pre className="relative p-3 text-xs whitespace-pre-wrap max-h-[70vh] overflow-auto font-sans text-slate-700">{applicant.resume_text}</pre>
                    : <p className="p-4 text-sm text-slate-500">No preview for this file: download it.</p>}
          {applicant.parsed?.ocr && applicant.parsed?.file_id === file.id && applicant.resume_text && (
            <details className="border-t border-slate-200 bg-white" data-testid="applicant-ocr-text">
              <summary className="px-3 py-1.5 text-xs text-slate-600 cursor-pointer">Text the AI read from this {isPdf ? 'scan' : 'photo'} ({applicant.parsed.ocr.model}, {applicant.parsed.ocr.pages} page{applicant.parsed.ocr.pages === 1 ? '' : 's'})</summary>
              <pre dir="auto" className="relative p-3 text-xs whitespace-pre-wrap max-h-[50vh] overflow-auto font-sans text-slate-700">{applicant.resume_text}</pre>
            </details>
          )}
        </div>
      )}
      {hr && !applicant.erased && (
        <form className="flex flex-wrap items-end gap-2" noValidate onSubmit={(e) => {
          e.preventDefault()
          const why = !upload ? 'Choose a file' : !upload.size ? 'The file is empty' : upload.size > MAX_FILE ? 'Up to 10 MB' : ''
          if (why) { setUpErr(why); focusFirstError(); return }
          send.mutate()
        }}>
          <div className="flex-1 min-w-[12rem]">
            <label className="label" htmlFor="ap-upload">Upload a file <span className="font-normal text-slate-400">(PDF, Word, text, or a photo: JPG, PNG, WebP; 10 MB)</span></label>
            <input id="ap-upload" type="file" accept=".pdf,.docx,.doc,.txt,.jpg,.jpeg,.png,.webp" className="block w-full min-w-0 text-sm" onChange={(e) => { setUpload(e.target.files?.[0] || null); setUpErr('') }}
              {...invalidProps('ap-upload', upErr)} data-testid="applicant-upload-file" />
            {upErr && <p id="ap-upload-error" className="field-error" role="alert">{upErr}</p>}
          </div>
          <div>
            <label className="label" htmlFor="ap-upload-kind">Kind</label>
            <select id="ap-upload-kind" className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
              {Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
          <button type="submit" className="btn-secondary" disabled={!upload || send.isPending} data-testid="applicant-upload">
            {send.isPending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />} {send.isPending ? 'Uploading…' : 'Upload'}
          </button>
        </form>
      )}
    </section>
  )
}
