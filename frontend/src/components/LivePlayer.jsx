import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Loader2, Maximize2, RotateCcw, VideoOff } from 'lucide-react'
import api from '../services/api'
import { errorText } from '../services/errors'
import CameraSnapshot, { CameraPicture } from './CameraSnapshot'

/* §78 L: how live camera video reaches the browser: relay (through the HRMS), gateway (the site's video gateway) or off */
export const useLiveMode = () => useQuery({
  queryKey: ['face-live'], queryFn: () => api.get('/api/face/live').then((r) => r.data), staleTime: 60_000,
})

const ICE_WAIT_MS = 3000            // the offer goes with the candidates gathered by then (no trickle)
const VIDEO_WAIT_MS = 15000         // no picture by then: this browser can't reach the gateway
const UNREACHABLE = "No video arrived. This browser must reach the site's video gateway directly (the site network or a VPN): ask IT."
const LOST = 'The video connection dropped.'

const gathered = (pc) => new Promise((resolve) => {
  if (pc.iceGatheringState === 'complete') { resolve(); return }
  const done = () => { clearTimeout(timer); pc.removeEventListener('icegatheringstatechange', check); resolve() }
  const check = () => { if (pc.iceGatheringState === 'complete') done() }
  const timer = setTimeout(done, ICE_WAIT_MS)
  pc.addEventListener('icegatheringstatechange', check)
})

/* One camera's live video from the site gateway (WHEP): the offer and answer go through the HRMS, which checks the
   viewer and records the view; the video comes straight from the gateway. Hangs up when closed. */
export default function LivePlayer({ camera, onOpen, fill = false }) {
  const videoRef = useRef(null)
  const timerRef = useRef(null)
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState({ phase: 'connecting', text: '' })

  useEffect(() => {
    if (typeof window.RTCPeerConnection === 'undefined') {
      setState({ phase: 'failed', text: "This browser can't play live video." })
      return undefined
    }
    let alive = true
    let handle = null
    const pc = new RTCPeerConnection()
    const stream = new MediaStream()
    const hangUp = () => {
      if (!handle) return
      const h = handle
      handle = null
      api.delete('/api/face/live/session', { headers: { 'X-Live-Session': h }, __noRetry: true }).catch(() => {})
    }
    const stop = () => { clearTimeout(timerRef.current); pc.close(); hangUp() }
    const fail = (text) => { if (!alive) return; setState({ phase: 'failed', text }); stop() }
    setState({ phase: 'connecting', text: '' })
    pc.addTransceiver('video', { direction: 'recvonly' })
    pc.addTransceiver('audio', { direction: 'recvonly' })
    pc.ontrack = (e) => {
      stream.addTrack(e.track)
      const v = videoRef.current
      if (v && v.srcObject !== stream) { v.srcObject = stream; v.play().catch(() => {}) }
    }
    pc.onconnectionstatechange = () => { if (pc.connectionState === 'failed') fail(LOST) }
    const start = async () => {
      try {
        await pc.setLocalDescription(await pc.createOffer())
        await gathered(pc)
      } catch {
        fail('The video could not start in this browser.')
        return
      }
      if (!alive) return
      let r
      try {
        r = await api.post(`/api/face/live/${camera.id}/whep`, pc.localDescription.sdp,
          { headers: { 'Content-Type': 'application/sdp' }, __noRetry: true, timeout: 30_000 })
      } catch (e) {
        fail(errorText(e, "Could not ask the site's video gateway for this camera."))
        return
      }
      handle = r.headers['x-live-session'] || null
      if (!alive) { hangUp(); return }                       // closed while asking
      try {
        await pc.setRemoteDescription({ type: 'answer', sdp: String(r.data) })
      } catch {
        fail("The video gateway's answer does not fit this browser: ask IT to check the gateway.")
        return
      }
      timerRef.current = setTimeout(() => fail(UNREACHABLE), VIDEO_WAIT_MS)
    }
    start()
    return () => { alive = false; stop() }
  }, [camera.id, attempt])

  const playing = () => { clearTimeout(timerRef.current); setState({ phase: 'playing', text: '' }) }
  const box = fill ? 'h-full w-full' : 'aspect-video rounded-lg'
  return (
    <div className={`relative ${box} bg-slate-900 flex items-center justify-center overflow-hidden`} data-testid={`live-player-${camera.id}`}
      data-state={state.phase}>
      <video ref={videoRef} muted autoPlay playsInline onPlaying={playing} aria-label={`${camera.name}, live video`}
        className={`h-full w-full object-contain ${state.phase === 'playing' ? '' : 'invisible'}`} />
      {state.phase === 'connecting' && (
        <p className="absolute inset-x-4 flex items-center justify-center gap-2 text-sm text-slate-200" role="status">
          <Loader2 size={16} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> Connecting to the camera…
        </p>
      )}
      {state.phase === 'failed' && (
        <div className="absolute inset-x-4 space-y-2 text-center text-sm text-slate-200" role="alert">
          <p className="flex items-start justify-center gap-2 [overflow-wrap:anywhere]"><VideoOff size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> {state.text}</p>
          <button type="button" className="btn-secondary text-xs min-h-11 sm:min-h-0" onClick={() => setAttempt((n) => n + 1)}>
            <RotateCcw size={13} aria-hidden="true" /> Retry</button>
        </div>
      )}
      {state.phase === 'playing' && (
        <span className="absolute start-2 top-2 flex items-center gap-1 rounded bg-black/60 px-1.5 py-0.5 text-[11px] text-white">
          <span className="h-1.5 w-1.5 rounded-full bg-red-500" aria-hidden="true" /> Live</span>
      )}
      {state.phase === 'playing' && onOpen && (
        <button type="button" className="absolute end-2 bottom-2 rounded bg-black/60 p-1 text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
          aria-label="Open the big view" title="Open the big view" onClick={onOpen}><Maximize2 size={14} aria-hidden="true" /></button>
      )}
    </div>
  )
}

/* A camera's picture on Devices, by the mode: polled through the HRMS (relay), the gateway's video, or one when asked (off) */
export function LivePicture({ camera, mode, onOpen }) {
  if (mode === 'relay') return <CameraSnapshot id={camera.id} every={1000} onOpen={onOpen} />
  if (mode === 'off') return <CameraPicture id={camera.id} />
  if (mode === 'gateway' && camera.live_path) return <LivePlayer camera={camera} onOpen={onOpen} />
  return (
    <div className="aspect-video rounded-lg bg-slate-900 flex items-center justify-center p-4 text-center text-xs text-slate-300"
      data-testid={`live-none-${camera.id}`}>
      {mode === 'gateway' ? 'No stream name on the video gateway yet: add it with Edit.' : 'Loading…'}
    </div>
  )
}
