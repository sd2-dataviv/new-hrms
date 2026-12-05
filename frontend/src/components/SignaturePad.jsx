import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { Eraser } from 'lucide-react'

// 28 O: a drawn signature; onChange gets '' while empty, else a transparent PNG data URL

const W = 300
const H = 120
const INK = '#0f172a'

const SignaturePad = forwardRef(function SignaturePad({
  id = 'signature-pad', onChange, label, labels = {}, error, disabled, describedBy, testid = 'signature-pad',
}, ref) {
  const L = { signHere: 'Sign here', clear: 'Clear', pad: 'Signature box: draw your signature', ...labels }
  const canvas = useRef(null)
  const down = useRef(false)
  const last = useRef(null)
  const [empty, setEmpty] = useState(true)
  const saved = useRef('')            // the drawing so far, to paint back if the browser drops the canvas

  useEffect(() => {
    const c = canvas.current
    const dpr = Math.min(Math.max(window.devicePixelRatio || 1, 1), 3)
    const prepare = () => {
      c.width = Math.round(W * dpr)
      c.height = Math.round(H * dpr)
      const g = c.getContext('2d')
      g.setTransform(dpr, 0, 0, dpr, 0, 0)
      g.lineCap = 'round'
      g.lineJoin = 'round'
      g.strokeStyle = INK
      g.fillStyle = INK
      g.lineWidth = 2.5
      return g
    }
    prepare()
    // Low on memory, Chrome may drop a canvas's pixels (context lost): repaint the signature when it comes back
    const restore = () => {
      const g = prepare()
      if (!saved.current) return
      const img = new Image()
      img.onload = () => g.drawImage(img, 0, 0, W, H)
      img.src = saved.current
    }
    c.addEventListener('contextrestored', restore)
    return () => c.removeEventListener('contextrestored', restore)
  }, [])

  const point = (e) => {
    const r = canvas.current.getBoundingClientRect()
    return { x: ((e.clientX - r.left) * W) / (r.width || W), y: ((e.clientY - r.top) * H) / (r.height || H) }
  }
  const exportPng = () => canvas.current.toDataURL('image/png')
  const clear = () => {
    canvas.current.getContext('2d').clearRect(0, 0, W, H)
    saved.current = ''
    setEmpty(true)
    onChange?.('')
  }
  useImperativeHandle(ref, () => ({ clear, isEmpty: () => empty, toDataURL: () => (empty ? '' : exportPng()) }))

  const start = (e) => {
    if (disabled || (e.pointerType === 'mouse' && e.button !== 0)) return
    e.preventDefault()
    try { canvas.current.setPointerCapture(e.pointerId) } catch { /* old browsers */ }
    down.current = true
    const p = point(e)
    last.current = p
    const g = canvas.current.getContext('2d')
    g.beginPath()
    g.arc(p.x, p.y, 1.25, 0, Math.PI * 2)
    g.fill()
  }
  const move = (e) => {
    if (!down.current) return
    e.preventDefault()
    const g = canvas.current.getContext('2d')
    const list = typeof e.nativeEvent.getCoalescedEvents === 'function' ? e.nativeEvent.getCoalescedEvents() : []
    for (const ev of list.length ? list : [e]) {
      const p = point(ev)
      g.beginPath()
      g.moveTo(last.current.x, last.current.y)
      g.lineTo(p.x, p.y)
      g.stroke()
      last.current = p
    }
  }
  const end = () => {
    if (!down.current) return
    down.current = false
    setEmpty(false)
    saved.current = exportPng()
    onChange?.(saved.current)
  }

  return (
    <div className="space-y-1.5" data-testid={testid} data-empty={empty ? 'true' : 'false'}>
      {label && <p className="text-base font-medium text-slate-800">{label}</p>}
      <div className="relative w-full select-none" style={{ maxWidth: `${W}px`, WebkitTouchCallout: 'none' }}>
        <canvas id={id} ref={canvas} role="img" aria-label={L.pad}
          aria-invalid={error ? true : undefined} aria-describedby={describedBy}
          className={`block w-full h-auto rounded-lg border bg-white ${error ? 'border-red-400' : 'border-slate-300'} ${disabled ? 'opacity-60' : 'cursor-crosshair'}`}
          style={{ touchAction: 'none', aspectRatio: `${W} / ${H}` }}
          onPointerDown={start} onPointerMove={move} onPointerUp={end} onPointerCancel={end} onLostPointerCapture={end}
          onContextMenu={(e) => e.preventDefault()} />
        <div className="pointer-events-none absolute inset-x-4 bottom-6 border-b border-dashed border-slate-300" aria-hidden="true" />
        {empty && <span className="pointer-events-none absolute start-4 bottom-7 text-sm text-slate-400" aria-hidden="true">{L.signHere}</span>}
      </div>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0 text-sm" onClick={clear} disabled={disabled || empty} data-testid={`${testid}-clear`}>
        <Eraser size={15} aria-hidden="true" /> {L.clear}
      </button>
    </div>
  )
})

export default SignaturePad
