import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Maximize2, Minus, Plus, X } from 'lucide-react'
import api from '../services/api'

const hms = (d) => d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })

/* A camera's latest picture (Devices -> Cameras id, names drawn by the model), refreshed while shown;
   paused while the browser tab is hidden. */
function useSnapshot(id, every) {
  const [shot, setShot] = useState({ src: null, at: null })
  useEffect(() => {
    let url, timer, alive = true
    const load = () => {
      if (document.hidden) { timer = setTimeout(load, every); return }
      api.get(`/api/devices/cameras/${id}/snapshot`, { responseType: 'blob' })
        .then((r) => { if (!alive) return; if (url) URL.revokeObjectURL(url); url = URL.createObjectURL(r.data); setShot({ src: url, at: new Date() }) })
        .catch(() => alive && setShot((s) => (s.src ? s : { src: '', at: null })))
        .finally(() => { if (alive) timer = setTimeout(load, every) })
    }
    load()
    return () => { alive = false; clearTimeout(timer); if (url) URL.revokeObjectURL(url) }
  }, [id, every])
  return shot
}

export default function CameraSnapshot({ id, every = 3000, onOpen }) {
  const { src, at } = useSnapshot(id, every)
  return (
    <div className="relative aspect-video bg-slate-900 rounded-lg flex items-center justify-center overflow-hidden">
      {src ? <img src={src} alt="Camera snapshot" className="w-full h-full object-contain" />
        : <p className="text-xs text-slate-300">{src === '' ? 'No picture from this camera yet.' : 'Loading…'}</p>}
      {src && at && <span className="absolute start-2 top-2 flex items-center gap-1 rounded bg-black/60 px-1.5 py-0.5 text-[11px] text-white">
        <span className="h-1.5 w-1.5 rounded-full bg-red-500" aria-hidden="true" /> Live · {hms(at)}</span>}
      {src && onOpen && (
        <button type="button" className="absolute inset-0 flex items-end justify-end p-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
          aria-label="Open the big view" title="Open the big view" onClick={onOpen}>
          <span className="rounded bg-black/60 p-1 text-white"><Maximize2 size={14} /></span>
        </button>
      )}
    </div>
  )
}

const ZOOMS = [1, 1.5, 2, 3]

/* The big view of one camera: live, with zoom (scroll to move around a zoomed picture). */
export function CameraViewer({ camera, onClose, every = 1000 }) {
  const { src, at } = useSnapshot(camera.id, every)
  const [zoom, setZoom] = useState(1)
  const closeRef = useRef(null)
  const paneRef = useRef(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose
  useEffect(() => {
    const back = document.activeElement
    closeRef.current?.focus()
    const key = (e) => {
      if (e.key === 'Escape') onCloseRef.current()
      if (e.key === '+' || e.key === '=') setZoom((z) => ZOOMS[Math.min(ZOOMS.indexOf(z) + 1, ZOOMS.length - 1)])
      if (e.key === '-') setZoom((z) => ZOOMS[Math.max(ZOOMS.indexOf(z) - 1, 0)])
    }
    window.addEventListener('keydown', key)
    return () => { window.removeEventListener('keydown', key); back?.focus?.() }
  }, [])
  useEffect(() => {
    // a new zoom starts from the middle of the picture
    const el = paneRef.current
    if (el) { el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2; el.scrollTop = (el.scrollHeight - el.clientHeight) / 2 }
  }, [zoom])
  const step = (d) => setZoom((z) => ZOOMS[Math.min(Math.max(ZOOMS.indexOf(z) + d, 0), ZOOMS.length - 1)])
  // on <body>: a parent with a transform would otherwise hold the fixed view inside it
  return createPortal(
    <div className="fixed inset-0 z-50 flex flex-col bg-slate-950" role="dialog" aria-modal="true" aria-label={`${camera.name}: big view`} data-testid="camera-viewer">
      <div className="flex flex-wrap items-center gap-2 px-4 py-2 text-white">
        <div className="flex-1 min-w-0">
          <p className="font-semibold [overflow-wrap:anywhere]">{camera.name}</p>
          <p className="text-xs text-slate-300 [overflow-wrap:anywhere]">{[camera.location, camera.direction_label, at && `Live · ${hms(at)}`].filter(Boolean).join(' · ')}</p>
        </div>
        <div className="flex items-center gap-1" role="group" aria-label="Zoom">
          <button type="button" className="rounded bg-white/10 p-1.5 hover:bg-white/20 disabled:opacity-40" aria-label="Zoom out" disabled={zoom === ZOOMS[0]} onClick={() => step(-1)}><Minus size={16} /></button>
          <span className="w-12 text-center text-sm tabular-nums" aria-live="polite">{zoom}×</span>
          <button type="button" className="rounded bg-white/10 p-1.5 hover:bg-white/20 disabled:opacity-40" aria-label="Zoom in" disabled={zoom === ZOOMS[ZOOMS.length - 1]} onClick={() => step(1)}><Plus size={16} /></button>
        </div>
        <button ref={closeRef} type="button" className="rounded bg-white/10 p-1.5 hover:bg-white/20" aria-label="Close the big view" onClick={onClose}><X size={18} /></button>
      </div>
      <div ref={paneRef} className="flex-1 min-h-0 overflow-auto overscroll-contain">
        <div className="flex h-full min-w-full items-center justify-center" style={{ width: `${zoom * 100}%`, height: `${zoom * 100}%` }}>
          {src ? <img src={src} alt={`${camera.name}, live`} className="h-full w-full max-w-none object-contain" />
            : <p className="text-sm text-slate-300">{src === '' ? 'No picture from this camera yet.' : 'Loading…'}</p>}
        </div>
      </div>
    </div>,
    document.body,
  )
}
