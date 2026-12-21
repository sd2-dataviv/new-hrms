import { useState, useRef, useEffect } from 'react'
import { FileText, Download, X, Loader2, RotateCcw, Edit2, Check } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { blobError } from './expenseCommon'
import { confirmDiscard } from '../services/validate'

const DOC_LABELS = {
  offer_letter:   'Offer Letter',
  payslip:        'Payslip',
  warning_letter: 'Warning Letter',
}

// Stage 3 security: the letter HTML is shown with innerHTML (preview and the editor), so
// anything that could run is removed first: script-type elements, on* handlers and
// javascript: links. Letters made before the server escaped names could carry them.
const DROP = 'script,iframe,frame,object,embed,link,meta,base,form,input,button,textarea,select'
export function sanitizeLetterHtml(html) {
  try {
    const doc = new DOMParser().parseFromString(String(html || ''), 'text/html')   // inert: nothing runs or loads
    doc.querySelectorAll(DROP).forEach((n) => n.remove())
    doc.querySelectorAll('*').forEach((el) => {
      for (const a of [...el.attributes]) {
        const name = a.name.toLowerCase()
        const v = a.value.replace(/[\s\u0000-\u001f]+/g, '').toLowerCase()
        if (name.startsWith('on') || name === 'srcdoc' ||
            (/(^|:)(href|src|action|formaction|xlink:href)$/.test(name) && /^(javascript|vbscript|data:text\/html)/.test(v))) {
          el.removeAttribute(a.name)
        }
      }
    })
    return doc.head.innerHTML + doc.body.innerHTML      // the head keeps the letter's <style>
  } catch {
    return ''
  }
}

const PAPER_STYLE = {
  fontFamily: 'Georgia, "Times New Roman", serif',
  fontSize: '14px',
  lineHeight: '1.9',
  color: '#1a1a1a',
}

export default function DocumentCard({ doc }) {
  const [modalOpen, setModalOpen] = useState(false)
  const [mode, setMode]           = useState('preview')   // 'preview' | 'edit'
  const [confirmed, setConfirmed] = useState(false)
  const [originalHtml, setOriginalHtml] = useState('')
  const [confirmedHtml, setConfirmedHtml] = useState('')  // snapshot saved on Confirm
  const [loading, setLoading]     = useState(false)
  const [downloading, setDownloading] = useState(false)
  const editorRef = useRef(null)

  // ── load HTML from backend ────────────────────────────────────────────────
  const loadHtml = async () => {
    setLoading(true)
    try {
      const res = await api.get(`/api/documents/html/${doc.filename}`)
      setOriginalHtml(sanitizeLetterHtml(res.data.html))
    } catch (e) {
      toast.error(errorText(e, 'Could not load the document'))
      setModalOpen(false)
    } finally {
      setLoading(false)
    }
  }

  // populate editor whenever we enter edit mode (after render)
  useEffect(() => {
    if (mode === 'edit' && editorRef.current) {
      editorRef.current.innerHTML = confirmedHtml || originalHtml
      editorRef.current.focus()
    }
  }, [mode]) // intentionally omit confirmedHtml/originalHtml — only fires on mode change

  useEffect(() => {
    if (!modalOpen) return undefined
    const onKey = (e) => { if (e.key === 'Escape') closeModal() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })

  // ── handlers ──────────────────────────────────────────────────────────────
  const openModal = () => {
    setModalOpen(true)
    setMode('preview')
    if (!originalHtml) loadHtml()
  }

  const closeModal = () => {
    // edits typed but not confirmed are lost on close: ask first
    if (mode === 'edit' && editorRef.current && !confirmDiscard(editorRef.current.innerHTML !== (confirmedHtml || originalHtml))) return
    setModalOpen(false)
    setMode('preview')
  }

  const handleEdit = () => setMode('edit')

  const handleConfirm = () => {
    if (!editorRef.current) return
    const html = sanitizeLetterHtml(editorRef.current.innerHTML)
    setConfirmedHtml(html)
    setConfirmed(true)
    setMode('preview')
    toast.success('Edits confirmed: you can download it now')
  }

  const handleReset = () => {
    if (editorRef.current && originalHtml) {
      editorRef.current.innerHTML = originalHtml
      toast.success('Reset to original')
    }
  }

  const handleDownload = async () => {
    const html = confirmedHtml || originalHtml
    if (!html) return
    setDownloading(true)
    try {
      const res = await api.post(
        '/api/documents/from-html',
        { html },
        { responseType: 'blob' }
      )
      const url = URL.createObjectURL(res.data)
      const a   = document.createElement('a')
      a.href     = url
      a.download = doc.filename
      a.click()
      URL.revokeObjectURL(url)
      toast.success('Downloaded')
    } catch (e) {
      toast.error(await blobError(e, 'Could not download the PDF'))
    } finally {
      setDownloading(false)
    }
  }

  // the HTML to show in preview (confirmed edits take priority over original)
  const previewHtml = confirmedHtml || originalHtml

  return (
    <>
      {/* ── Chat card ── */}
      <div className="flex items-center gap-3 bg-white border border-slate-200 rounded-xl px-4 py-3 shadow-sm w-full max-w-64 hover:border-brand-200 transition-colors">
        <div className="w-10 h-10 bg-brand-50 rounded-lg flex items-center justify-center shrink-0">
          <FileText size={18} className="text-brand-600" aria-hidden="true" />
        </div>
        <div className="flex-1 min-w-0">
          <p className="font-semibold text-sm text-slate-800 truncate">
            {DOC_LABELS[doc.doc_type] || doc.doc_type}
          </p>
          <p className="text-xs text-slate-400 truncate" title={doc.employee}>{doc.employee}</p>
        </div>
        <button
          type="button"
          onClick={openModal}
          className="shrink-0 text-xs font-medium text-brand-600 hover:text-brand-700 bg-brand-50 hover:bg-brand-100 px-3 py-1.5 rounded-lg transition-colors"
        >
          Open
        </button>
      </div>

      {/* ── Full-screen modal ── */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex flex-col" style={{ background: 'rgb(var(--slate-200))' }} role="dialog" aria-modal="true" aria-label={DOC_LABELS[doc.doc_type] || doc.doc_type}>

          {/* Toolbar */}
          <div className="bg-white border-b border-slate-200 px-3 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3 shrink-0 shadow-sm">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-8 h-8 shrink-0 bg-brand-50 rounded-lg flex items-center justify-center">
                <FileText size={15} className="text-brand-600" aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <p className="font-semibold text-sm text-slate-900">
                  {DOC_LABELS[doc.doc_type] || doc.doc_type}
                </p>
                <p className="text-xs text-slate-400 [overflow-wrap:anywhere]">
                  {doc.employee}
                  {mode === 'edit'
                    ? ' · Edit mode — click anywhere to edit'
                    : confirmed
                      ? ' · Preview · Edits saved'
                      : ' · Preview'}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {mode === 'edit' ? (
                <>
                  <button
                    type="button"
                    onClick={handleReset}
                    className="flex items-center gap-1.5 text-sm px-3 py-2 border border-slate-300 text-slate-600 rounded-lg hover:bg-slate-50 transition-colors"
                  >
                    <RotateCcw size={13} />
                    Reset
                  </button>
                  <button
                    type="button"
                    onClick={handleConfirm}
                    className="flex items-center gap-2 text-sm px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-medium transition-colors"
                  >
                    <Check size={14} />
                    Confirm Edits
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={handleEdit}
                    disabled={loading}
                    className="flex items-center gap-1.5 text-sm px-3 py-2 border border-slate-300 text-slate-700 rounded-lg hover:bg-slate-50 transition-colors disabled:opacity-40"
                  >
                    <Edit2 size={13} />
                    Edit
                  </button>
                  <button
                    type="button"
                    onClick={handleDownload}
                    disabled={!confirmed || downloading || loading}
                    title={!confirmed ? 'Edit and confirm changes first' : 'Download PDF'}
                    className="flex items-center gap-2 text-sm px-4 py-2 bg-brand-600 hover:bg-brand-700 text-white rounded-lg font-medium disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    {downloading
                      ? <Loader2 size={14} className="animate-spin" />
                      : <Download size={14} />
                    }
                    {downloading ? 'Downloading…' : 'Download PDF'}
                  </button>
                </>
              )}

              <button
                type="button"
                onClick={closeModal}
                aria-label="Close"
                className="p-2 rounded-lg hover:bg-slate-100 text-slate-400 hover:text-slate-600 transition-colors"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>
          </div>

          {/* Document area */}
          <div className="flex-1 overflow-auto py-4 sm:py-10 px-2 sm:px-4">
            {loading ? (
              <div className="flex flex-col items-center justify-center h-full gap-3 text-slate-400">
                <Loader2 size={30} className="animate-spin text-brand-600" aria-hidden="true" />
                <p className="text-sm">Loading the document…</p>
              </div>
            ) : (
              <>
                {/* Preview: static read-only */}
                {mode === 'preview' && (
                  <div
                    className="bg-white shadow-[0_4px_24px_rgba(0,0,0,0.12)] mx-auto rounded-sm"
                    style={{
                      ...PAPER_STYLE,
                      width: '210mm',
                      maxWidth: '100%',
                      minHeight: '297mm',
                      padding: '20mm 22mm',
                      boxSizing: 'border-box',
                    }}
                    dangerouslySetInnerHTML={{ __html: previewHtml }}
                  />
                )}

                {/* Edit: contenteditable — same paper look */}
                {mode === 'edit' && (
                  <div
                    ref={editorRef}
                    contentEditable
                    suppressContentEditableWarning
                    spellCheck
                    className="bg-white shadow-[0_4px_24px_rgba(0,0,0,0.12)] mx-auto rounded-sm outline-none"
                    style={{
                      ...PAPER_STYLE,
                      width: '210mm',
                      maxWidth: '100%',
                      minHeight: '297mm',
                      padding: '20mm 22mm',
                      boxSizing: 'border-box',
                      caretColor: 'rgb(var(--brand-700))',
                    }}
                  />
                )}
              </>
            )}
          </div>
        </div>
      )}
    </>
  )
}
