import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertCircle, File as FileIcon, FileSpreadsheet, FileText, Image as ImageIcon, Loader2, Paperclip, Upload, X } from 'lucide-react'
import toast from 'react-hot-toast'
import { useI18n } from '../../i18n'
import { blobError, ReceiptViewer } from '../expenseCommon'
import { fetchFile } from '../vaultCommon'
import { sizeText } from '../helpCommon'
import { GHOST_BTN } from './common'
import { ATTACHMENTS } from './useAttachments'

/* 51: what is seen of the files of a question; the files themselves are kept by useAttachments.js. */

const ICONS = { pdf: FileText, docx: FileText, txt: FileText, csv: FileSpreadsheet, xlsx: FileSpreadsheet, image: ImageIcon }
const STATUS_TEXT = { uploading: 'ai.fileUploading', ready: 'ai.fileReady', pending: 'ai.filePending', held: 'ai.fileHeld', failed: 'ai.fileFailed' }
const RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40'

/* The paperclip: opens the file picker (photos, PDFs, Word, Excel, CSV, text). */
export function AttachButton({ files }) {
  const { t } = useI18n()
  const input = useRef(null)
  const { max_files: n, max_mb: mb, accept } = files.limits
  return (
    <>
      <input ref={input} type="file" hidden multiple accept={accept || undefined} tabIndex={-1} data-testid="ai-file-input"
        onChange={(e) => { files.add(e.target.files); e.target.value = '' }} />
      <button type="button" className={GHOST_BTN} data-testid="ai-attach" aria-label={t('ai.attach')}
        title={t('ai.attachHint', { n, mb })}
        onClick={() => (files.full ? files.say(t('ai.tooMany', { n })) : input.current?.click())}>
        <Paperclip size={17} aria-hidden="true" />
      </button>
    </>
  )
}

function statusLine(f, t) {
  if (f.status === 'failed') return f.note || t('ai.fileFailed')
  const word = t(STATUS_TEXT[f.status] || 'ai.fileReady')
  if (f.status === 'uploading') return f.pct ? `${word} ${f.pct}%` : word
  return [sizeText(f.size), word].filter(Boolean).join(' · ')
}

/* The chosen files, inside the message box above the text; a problem with a file in one plain line. */
export function FileChips({ files }) {
  const { t } = useI18n()
  if (!files.items.length && !files.problem) return null
  return (
    <div className="px-2 pt-2">
      {files.items.length > 0 && (
        // relative: anything positioned inside stays in this strip
        <ul className="relative flex gap-2 overflow-x-auto scroll-thin pb-1" aria-label={t('ai.attached')}>
          {files.items.map((f) => {
            const Icon = ICONS[f.kind] || FileIcon
            const bad = f.status === 'failed'
            return (
              <li key={f.key} data-testid="ai-file-chip" data-status={f.status} title={f.name}
                className={`flex min-h-11 w-56 max-w-[78vw] shrink-0 items-center gap-2 rounded-lg border pe-0.5 ps-2 ${
                  bad ? 'border-rose-200 bg-rose-50' : 'border-slate-200 bg-slate-50'}`}>
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-white ring-1 ring-slate-200" aria-hidden="true">
                  {f.status === 'uploading'
                    ? <Loader2 size={14} className="animate-spin text-brand-600 motion-reduce:animate-none" />
                    : bad ? <AlertCircle size={14} className="text-rose-600" /> : <Icon size={14} className="text-slate-500" />}
                </span>
                <span className="min-w-0 flex-1 py-1 leading-tight">
                  <span className="block truncate text-xs font-medium text-slate-900" dir="auto">{f.name}</span>
                  <span role="status" className={`block text-[11px] ${bad ? 'line-clamp-2 text-rose-700 [overflow-wrap:anywhere]' : 'truncate text-slate-500'}`}
                    title={bad ? f.note : undefined}>
                    {statusLine(f, t)}
                  </span>
                </span>
                <button type="button" onClick={() => files.remove(f.key)} data-testid="ai-file-remove" aria-label={`${t('ai.remove')}: ${f.name}`}
                  className={`inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-500 hover:bg-slate-200 hover:text-slate-900 ${RING}`}>
                  <X size={14} aria-hidden="true" />
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {files.problem && (
        <p role="alert" data-testid="ai-file-problem" className="flex items-start gap-1.5 px-1 pb-1 pt-1 text-xs text-rose-700">
          <AlertCircle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 [overflow-wrap:anywhere]">{files.problem}</span>
        </p>
      )}
    </div>
  )
}

/* Dragging files over the chat: `over` while they are above it, `bind` for the element that takes the drop. */
const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes('Files')

export function useFileDrop(onFiles, enabled) {
  const [over, setOver] = useState(false)
  const depth = useRef(0)
  useEffect(() => {
    if (!enabled) return undefined
    // Beside the chat a file is not taken (the browser would open it in place of the page)
    const beside = (e) => {
      if (!hasFiles(e) || e.defaultPrevented) return
      e.preventDefault()
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'none'
    }
    const end = (e) => { if (hasFiles(e)) e.preventDefault(); depth.current = 0; setOver(false) }
    window.addEventListener('dragover', beside)
    window.addEventListener('drop', end)
    window.addEventListener('dragend', end)
    return () => {
      window.removeEventListener('dragover', beside)
      window.removeEventListener('drop', end)
      window.removeEventListener('dragend', end)
    }
  }, [enabled])
  if (!enabled) return { over: false, bind: {} }
  return {
    over,
    bind: {
      onDragEnter: (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth.current += 1; setOver(true) },
      onDragOver: (e) => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy' },
      onDragLeave: (e) => { if (!hasFiles(e)) return; depth.current = Math.max(0, depth.current - 1); if (!depth.current) setOver(false) },
      onDrop: (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth.current = 0; setOver(false); onFiles(e.dataTransfer.files) },
    },
  }
}

export function DropOverlay({ show, limits }) {
  const { t } = useI18n()
  if (!show) return null
  return (
    <div data-testid="ai-drop" aria-hidden="true"
      className="pointer-events-none absolute inset-0 z-20 flex flex-col items-center justify-center gap-2 rounded-[14px] border-2 border-dashed border-brand-400 bg-brand-50/95 p-6 text-center">
      <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white ring-1 ring-brand-200">
        <Upload size={22} className="text-brand-600" />
      </span>
      <p className="text-sm font-semibold text-brand-700">{t('ai.dropTitle')}</p>
      <p className="text-xs text-slate-600">{t('ai.attachHint', { n: limits.max_files, mb: limits.max_mb })}</p>
    </div>
  )
}

/* The files of a sent question, above its bubble. A click opens the person's own file (it needs the sign-in header). */
export function SentFiles({ files }) {
  const { t } = useI18n()
  const [view, setView] = useState(null)
  const [busy, setBusy] = useState(null)
  const close = useCallback(() => setView(null), [])
  if (!files?.length) return null
  const open = async (f) => {
    if (busy) return
    setBusy(f.id)
    try {
      const got = await fetchFile(`${ATTACHMENTS}/${f.id}/file`, f.name, f.name)
      if (/^(image\/|application\/pdf)/.test(got.type || '')) setView(got)
      else {                                   // Word, Excel, CSV, text: saved, to open in its own app
        const a = document.createElement('a')
        a.href = got.url
        a.download = got.name
        document.body.appendChild(a)
        a.click()
        a.remove()
        setTimeout(() => URL.revokeObjectURL(got.url), 30_000)
      }
    } catch (e) {
      const status = e?.response?.status
      toast.error(status === 404 ? t('ai.fileGone') : status === 409 ? t('ai.fileChecking') : await blobError(e, t('ai.fileOpenFailed')))
    } finally {
      setBusy(null)
    }
  }
  return (
    <>
      <ul className="flex flex-wrap justify-end gap-1.5" aria-label={t('ai.attached')}>
        {files.map((f) => {
          const Icon = ICONS[f.kind] || FileIcon
          return (
            <li key={f.id || f.name} className="min-w-0 max-w-full">
              <button type="button" onClick={() => open(f)} disabled={busy === f.id} data-testid="ai-sent-file" title={f.name}
                aria-label={t('ai.openFile', { name: f.name })}
                className={`inline-flex min-h-9 max-w-full items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-700 transition-colors hover:border-brand-300 hover:bg-brand-50 ${RING}`}>
                {busy === f.id
                  ? <Loader2 size={14} className="shrink-0 animate-spin text-brand-600 motion-reduce:animate-none" aria-hidden="true" />
                  : <Icon size={14} className="shrink-0 text-slate-500" aria-hidden="true" />}
                <span className="max-w-[12rem] truncate" dir="auto">{f.name}</span>
                {sizeText(f.size) && <span className="shrink-0 text-slate-500">{sizeText(f.size)}</span>}
              </button>
            </li>
          )
        })}
      </ul>
      {view && <ReceiptViewer view={view} onClose={close} />}
    </>
  )
}
