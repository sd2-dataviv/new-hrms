import { useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Camera, Upload, Trash2, Loader2, ZoomIn, SwitchCamera } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { seedPhoto } from '../services/photos'
import { useI18n } from '../i18n'
import { useAuth } from '../context/AuthContext'
import { Avatar } from './profileCommon'
import { Modal } from './salaryCommon'
import { FormError } from './expenseCommon'

/* My profile photo. "Take a Photo" opens the camera in the page on every device (front lens first; a phone can
 * switch). Only without that (no https, an old browser, blocked) a phone falls back to its camera app. Then the
 * photo is fitted into a circle here, so what is sent is a small square JPEG. */

const BOX = 256
const OUT = 512
const isPhone = () => typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches

const canStream = () => typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia

function useCamera(on) {
  const videoRef = useRef(null)
  const [error, setError] = useState(null)
  const [ready, setReady] = useState(false)
  const [facing, setFacing] = useState('user')
  const [many, setMany] = useState(false)            // more than one camera: offer the switch
  useEffect(() => { if (!on) setFacing('user') }, [on])
  useEffect(() => {
    if (!on) return undefined
    let live = true
    let stream = null
    setError(null)
    setReady(false)
    if (!canStream()) {
      setError(window.isSecureContext ? 'photo.cam_none' : 'photo.cam_https')
      return undefined
    }
    navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: facing }, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false })
      .then((s) => {
        if (!live) { s.getTracks().forEach((tr) => tr.stop()); return }
        stream = s
        const v = videoRef.current
        if (v) { v.srcObject = s; v.play().catch(() => {}) }
        navigator.mediaDevices.enumerateDevices?.()
          .then((d) => { if (live) setMany(d.filter((x) => x.kind === 'videoinput').length > 1) }).catch(() => {})
      })
      .catch((e) => { if (live) setError(e?.name === 'NotAllowedError' ? 'photo.cam_blocked' : 'photo.cam_failed') })
    return () => { live = false; stream?.getTracks().forEach((tr) => tr.stop()) }
  }, [on, facing])
  const mirror = facing === 'user'
  const capture = () => new Promise((resolve) => {
    const v = videoRef.current
    if (!v?.videoWidth) return resolve(null)
    const c = document.createElement('canvas')
    c.width = v.videoWidth
    c.height = v.videoHeight
    const ctx = c.getContext('2d')
    if (mirror) { ctx.translate(c.width, 0); ctx.scale(-1, 1) }      // the front lens: as seen in the preview
    ctx.drawImage(v, 0, 0)
    return c.toBlob((b) => resolve(b), 'image/jpeg', 0.92)
  })
  const flip = () => setFacing((f) => (f === 'user' ? 'environment' : 'user'))
  return { videoRef, error, ready, setReady, capture, mirror, many, flip }
}

function Cropper({ src, busy, onSave, onBack, onBad }) {
  const { t } = useI18n()
  const [img, setImg] = useState(null)
  const [zoom, setZoom] = useState(1)
  const [pos, setPos] = useState({ x: 0, y: 0 })
  const drag = useRef(null)
  useEffect(() => {
    const i = new Image()
    i.onload = () => { setImg(i); setZoom(1); setPos({ x: 0, y: 0 }) }
    i.onerror = () => onBad()
    i.src = src
  }, [src])
  const base = img ? Math.max(BOX / img.naturalWidth, BOX / img.naturalHeight) : 1
  const size = (z) => (img ? [img.naturalWidth * base * z, img.naturalHeight * base * z] : [BOX, BOX])
  const clamp = (p, z = zoom) => {
    const [w, h] = size(z)
    const mx = (w - BOX) / 2
    const my = (h - BOX) / 2
    return { x: Math.max(-mx, Math.min(mx, p.x)), y: Math.max(-my, Math.min(my, p.y)) }
  }
  const zoomTo = (z) => {
    const nz = Math.max(1, Math.min(3, Math.round(z * 100) / 100))
    setZoom(nz)
    setPos((p) => clamp(p, nz))
  }
  const [w, h] = size(zoom)
  const left = (BOX - w) / 2 + pos.x
  const top = (BOX - h) / 2 + pos.y
  const onKey = (e) => {
    const m = { ArrowLeft: [-8, 0], ArrowRight: [8, 0], ArrowUp: [0, -8], ArrowDown: [0, 8] }[e.key]
    if (m) { e.preventDefault(); setPos((p) => clamp({ x: p.x + m[0], y: p.y + m[1] })) }
    else if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomTo(zoom + 0.1) }
    else if (e.key === '-') { e.preventDefault(); zoomTo(zoom - 0.1) }
  }
  const save = () => {
    const c = document.createElement('canvas')
    c.width = OUT
    c.height = OUT
    const ctx = c.getContext('2d')
    const k = OUT / BOX
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, OUT, OUT)
    ctx.drawImage(img, left * k, top * k, w * k, h * k)
    c.toBlob((b) => b && onSave(b), 'image/jpeg', 0.9)
  }
  return (
    <div className="space-y-3">
      <div className="relative mx-auto overflow-hidden rounded-xl bg-slate-900 touch-none select-none cursor-grab active:cursor-grabbing
        focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600"
        style={{ width: BOX, height: BOX }} tabIndex={0} role="group" aria-label={t('photo.crop_area')} aria-describedby="pf-photo-move"
        onKeyDown={onKey} data-testid="pf-photo-crop"
        onPointerDown={(e) => { if (!img) return; drag.current = { x: e.clientX, y: e.clientY, p: pos }; e.currentTarget.setPointerCapture?.(e.pointerId) }}
        onPointerMove={(e) => { const d = drag.current; if (d) setPos(clamp({ x: d.p.x + e.clientX - d.x, y: d.p.y + e.clientY - d.y })) }}
        onPointerUp={() => { drag.current = null }} onPointerCancel={() => { drag.current = null }}>
        {img ? (
          <img src={src} alt="" draggable={false} className="absolute max-w-none pointer-events-none"
            style={{ left, top, width: w, height: h }} />
        ) : <Loader2 size={20} className="absolute inset-0 m-auto animate-spin text-white" aria-hidden="true" />}
        <div className="pointer-events-none absolute inset-0 rounded-full ring-2 ring-white/90" style={{ boxShadow: '0 0 0 9999px rgba(15,23,42,0.55)' }} aria-hidden="true" />
      </div>
      <p id="pf-photo-move" className="text-xs text-slate-500 text-center">{t('photo.move')}</p>
      <label className="flex items-center gap-2 text-sm text-slate-700 max-w-xs mx-auto" htmlFor="pf-photo-zoom">
        <ZoomIn size={15} aria-hidden="true" /> <span className="shrink-0">{t('photo.zoom')}</span>
        <input id="pf-photo-zoom" type="range" min="1" max="3" step="0.05" value={zoom} disabled={!img || busy}
          onChange={(e) => zoomTo(Number(e.target.value))} className="w-full accent-brand-600" data-testid="pf-photo-zoom" />
      </label>
      <div className="grid grid-cols-2 gap-2">
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={onBack} disabled={busy} data-testid="pf-photo-again">
          {t('photo.again')}
        </button>
        <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={save} disabled={!img || busy} data-testid="pf-photo-save">
          {busy && <Loader2 size={15} className="animate-spin" aria-hidden="true" />} {t('photo.save')}
        </button>
      </div>
    </div>
  )
}

export default function ProfilePhoto({ employee }) {
  const { t } = useI18n()
  const { setPhoto } = useAuth()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [step, setStep] = useState('menu')            // menu | camera | crop
  const [src, setSrc] = useState(null)
  const [error, setError] = useState('')
  const fileRef = useRef(null)
  const shootRef = useRef(null)
  const cam = useCamera(open && step === 'camera')
  const id = employee?.id
  const v = employee?.photo

  useEffect(() => () => { if (src) URL.revokeObjectURL(src) }, [src])

  const close = () => { setOpen(false); setStep('menu'); setSrc(null); setError('') }
  const toCrop = (blob) => { setError(''); setSrc(URL.createObjectURL(blob)); setStep('crop') }
  const picked = (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    if (f.type && !f.type.startsWith('image/')) { setStep('menu'); setError(t('photo.bad_file')); return }
    setOpen(true)
    toCrop(f)
  }
  const take = () => {
    setError('')
    if (!canStream() && isPhone()) shootRef.current?.click()     // no camera in the page: the phone's camera app
    else setStep('camera')
  }
  const changed = (photo) => {
    setPhoto(photo)
    qc.invalidateQueries({ queryKey: ['profile-me'] })
    qc.invalidateQueries({ queryKey: ['directory'] })
    qc.invalidateQueries({ queryKey: ['org-chart'] })
  }
  const save = useMutation({
    mutationFn: (blob) => {
      const fd = new FormData()
      fd.append('file', blob, 'photo.jpg')
      return api.post('/api/profile/photo', fd).then((r) => ({ photo: r.data.photo, blob }))
    },
    onSuccess: ({ photo, blob }) => { seedPhoto(id, photo, blob); changed(photo); toast.success(t('photo.saved')); close() },
    onError: (e) => setError(errorText(e, t('photo.save_failed'))),
  })
  const remove = useMutation({
    mutationFn: () => api.delete('/api/profile/photo').then((r) => r.data),
    onSuccess: () => { changed(null); toast.success(t('photo.removed')); close() },
    onError: (e) => setError(errorText(e, t('photo.remove_failed'))),
  })

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} aria-label={t('photo.change')} title={t('photo.change')}
        className="relative shrink-0 rounded-full focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600"
        data-testid="pf-photo-open">
        <Avatar name={employee?.name} id={id} photo={v} size="lg" />
        <span className="absolute -bottom-0.5 -end-0.5 h-7 w-7 rounded-full bg-brand-600 text-white ring-2 ring-white inline-flex items-center justify-center" aria-hidden="true">
          <Camera size={14} />
        </span>
      </button>
      <input ref={shootRef} type="file" accept="image/*" capture="user" className="hidden" onChange={picked} tabIndex={-1} data-testid="pf-photo-shoot-input" />
      <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={picked} tabIndex={-1} data-testid="pf-photo-file-input" />
      {open && (
        <Modal title={t('photo.title')} titleId="pf-photo-title" onClose={close} testid="pf-photo-dialog">
          {step === 'menu' && (
            <div className="space-y-4">
              <div className="flex justify-center"><Avatar name={employee?.name} id={id} photo={v} size="lg" /></div>
              <p className="text-sm text-slate-600 text-center">{t('photo.hint')}</p>
              <div className="grid gap-2 sm:grid-cols-2">
                <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" onClick={take} data-testid="pf-photo-take">
                  <Camera size={15} aria-hidden="true" /> {t('photo.take')}
                </button>
                <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => fileRef.current?.click()} data-testid="pf-photo-choose">
                  <Upload size={15} aria-hidden="true" /> {t('photo.choose')}
                </button>
              </div>
              {v && (
                <button type="button" className="btn-secondary text-red-700 w-full min-h-11 sm:min-h-0 justify-center" onClick={() => remove.mutate()}
                  disabled={remove.isPending} data-testid="pf-photo-remove">
                  {remove.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Trash2 size={15} aria-hidden="true" />} {t('photo.remove')}
                </button>
              )}
            </div>
          )}
          {step === 'camera' && (
            <div className="space-y-3">
              <div className="relative mx-auto aspect-square w-full max-w-xs overflow-hidden rounded-xl bg-slate-900">
                {!cam.error && (
                  <video ref={cam.videoRef} autoPlay playsInline muted onLoadedData={() => cam.setReady(true)} aria-label={t('photo.video')}
                    className={`absolute inset-0 h-full w-full object-cover ${cam.mirror ? '-scale-x-100' : ''}`} data-testid="pf-photo-video" />
                )}
                <div className="pointer-events-none absolute inset-6 rounded-full ring-2 ring-white/80" aria-hidden="true" />
                {!cam.error && (cam.many || isPhone()) && (
                  <button type="button" onClick={cam.flip} aria-label={t('photo.switch')} title={t('photo.switch')} data-testid="pf-photo-switch"
                    className="absolute bottom-2 end-2 h-11 w-11 rounded-full bg-black/55 text-white inline-flex items-center justify-center hover:bg-black/70
                      focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white">
                    <SwitchCamera size={18} aria-hidden="true" />
                  </button>
                )}
                {(!cam.ready || cam.error) && (
                  <p className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-white" role="status" data-testid="pf-photo-cam-status">
                    {cam.error ? t(cam.error) : t('photo.opening')}
                  </p>
                )}
              </div>
              {cam.error ? (
                <div className="grid gap-2 sm:grid-cols-2">
                  {isPhone() && (
                    <button type="button" className="btn-primary min-h-11 justify-center sm:col-span-2" onClick={() => shootRef.current?.click()} data-testid="pf-photo-camera-app">
                      <Camera size={15} aria-hidden="true" /> {t('photo.camera_app')}
                    </button>
                  )}
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setStep('menu')}>{t('photo.back')}</button>
                  <button type="button" className={`${isPhone() ? 'btn-secondary' : 'btn-primary'} min-h-11 sm:min-h-0 justify-center`} onClick={() => fileRef.current?.click()} data-testid="pf-photo-choose-instead">
                    <Upload size={15} aria-hidden="true" /> {t('photo.choose')}
                  </button>
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2">
                  <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => setStep('menu')}>{t('photo.cancel')}</button>
                  <button type="button" className="btn-primary min-h-11 sm:min-h-0 justify-center" disabled={!cam.ready}
                    onClick={async () => { const b = await cam.capture(); if (b) toCrop(b) }} data-testid="pf-photo-capture">
                    <Camera size={15} aria-hidden="true" /> {t('photo.capture')}
                  </button>
                </div>
              )}
            </div>
          )}
          {step === 'crop' && src && (
            <Cropper src={src} busy={save.isPending} onSave={(b) => save.mutate(b)}
              onBack={() => { setSrc(null); setStep('menu') }} onBad={() => { setSrc(null); setStep('menu'); setError(t('photo.bad_file')) }} />
          )}
          <div className="mt-3"><FormError text={error} testid="pf-photo-error" /></div>
        </Modal>
      )}
    </>
  )
}
