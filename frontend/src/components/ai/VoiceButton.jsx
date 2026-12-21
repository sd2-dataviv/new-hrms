import { useEffect, useRef, useState } from 'react'
import { AlertCircle, Mic } from 'lucide-react'
import { LANGS, useI18n } from '../../i18n'
import { GHOST_BTN, ICON_BTN, readPref, writePref } from './common'

/* 51: voice typing. The browser's own speech service turns the voice into text; nothing is sent by itself. */

// The app's languages as the speech service names them
const VOICE_LANG = { en: 'en-IN', hi: 'hi-IN', ar: 'ar-SA', mr: 'mr-IN', ta: 'ta-IN', te: 'te-IN', kn: 'kn-IN', bn: 'bn-IN', ml: 'ml-IN', ur: 'ur-IN' }
const CODES = Object.values(VOICE_LANG)
// null: stopped on purpose, nothing to say
const ERRORS = {
  'not-allowed': 'ai.voiceBlocked', 'service-not-allowed': 'ai.voiceBlocked', 'no-speech': 'ai.voiceNoSpeech',
  'audio-capture': 'ai.voiceNoMic', network: 'ai.voiceNetwork', 'language-not-supported': 'ai.voiceLangMissing', aborted: null,
}
const MAX = 4000
// Android repeats words in continuous mode: there it listens to one sentence at a time
const ONE_SENTENCE = typeof navigator !== 'undefined' && /Android/i.test(navigator.userAgent || '')

const speechClass = () => (typeof window === 'undefined' ? null : window.SpeechRecognition || window.webkitSpeechRecognition || null)

// What was in the box, then the spoken words
function join(base, said) {
  const words = said.replace(/\s+/g, ' ')
  if (!words.trim()) return base
  if (!base) return words.trimStart().slice(0, MAX)
  const gap = /\s$/.test(base) || /^\s/.test(words) ? '' : ' '
  return (base + gap + words).slice(0, MAX)
}

/* read() gives the text in the message box and write(text) sets it; the page calls typed(text) when the person types. */
export function useVoice({ enabled, userId, read, write }) {
  const { t, lang } = useI18n()
  const [phase, setPhase] = useState('idle')          // idle | ask (the first-use notice) | on
  const [error, setError] = useState('')
  const [picked, setPicked] = useState(() => readPref('voice-lang', userId))
  const speech = CODES.includes(picked) ? picked : VOICE_LANG[lang] || 'en-IN'
  const rec = useRef(null)
  const base = useRef('')        // the text the spoken words are added to
  const from = useRef(0)         // results before this one are already part of it
  const seen = useRef(0)
  const button = useRef(null)
  const io = useRef({ read, write })
  io.current = { read, write }
  const now = useRef(speech)
  now.current = speech

  const quiet = (r) => { r.onresult = null; r.onerror = null; r.onend = null }

  const start = (code = now.current) => {
    const Speech = speechClass()
    setError('')
    let r
    try {
      r = new Speech()
      r.lang = code
      r.continuous = !ONE_SENTENCE
      r.interimResults = true
      r.maxAlternatives = 1
    } catch {
      setPhase('idle'); setError(t('ai.voiceError')); return
    }
    base.current = io.current.read() || ''
    from.current = 0
    seen.current = 0
    r.onresult = (e) => {
      if (rec.current !== r) return
      let said = ''
      for (let i = from.current; i < e.results.length; i += 1) said += e.results[i]?.[0]?.transcript || ''
      seen.current = e.results.length
      io.current.write(join(base.current, said))
    }
    r.onerror = (e) => {
      if (rec.current !== r) return
      const key = e.error in ERRORS ? ERRORS[e.error] : 'ai.voiceError'
      if (key) setError(t(key))
    }
    r.onend = () => {
      if (rec.current !== r) return
      rec.current = null
      setPhase('idle')
    }
    rec.current = r
    try {
      r.start()
      setPhase('on')
    } catch {
      rec.current = null
      setPhase('idle')
      setError(t('ai.voiceError'))
    }
  }

  // keep: the words still on their way are kept (a click on the mic, Esc). Without it they are dropped (the question was sent).
  const stop = (keep = true) => {
    const r = rec.current
    setPhase((p) => (p === 'on' ? 'idle' : p))
    if (!r) return
    if (keep) {
      try { r.stop() } catch { /* already ended */ }
      // a browser that never says "ended" must not keep writing into the box
      setTimeout(() => { if (rec.current === r) { quiet(r); rec.current = null; try { r.abort() } catch { /* ended */ } } }, 2000)
      return
    }
    quiet(r)
    rec.current = null
    try { r.abort() } catch { /* already ended */ }
  }

  const cancel = () => { setPhase('idle'); button.current?.focus() }
  const agree = () => { writePref('voice-ok', userId, '1'); button.current?.focus(); start() }

  const toggle = () => {
    if (phase === 'on') { stop(); return }
    if (phase === 'ask') { cancel(); return }
    if (!speechClass()) { setError(t('ai.voiceUnsupported')); return }
    if (window.isSecureContext === false) { setError(t('ai.voiceInsecure')); return }
    if (readPref('voice-ok', userId) !== '1') { setError(''); setPhase('ask'); return }
    start()
  }

  // Another language: listening goes on (or starts) in it
  const setSpeech = (code) => {
    if (!CODES.includes(code)) return
    writePref('voice-lang', userId, code)
    setPicked(code)
    const r = rec.current
    if (!r) { start(code); return }
    r.onresult = null
    r.onerror = null
    r.onend = () => { if (rec.current === r) { rec.current = null; start(code) } }
    try { r.abort() } catch { rec.current = null; start(code) }
  }

  // The person typed: later words are added to what is in the box now, and an old problem line goes
  const typed = (text) => { base.current = text; from.current = seen.current; setError('') }

  useEffect(() => {
    if (phase === 'idle') return undefined
    const onKey = (e) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return
      if (phase === 'ask') cancel()
      else stop()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [phase])   // eslint-disable-line react-hooks/exhaustive-deps

  // Switched off by HR, or the page was left: the microphone is let go
  useEffect(() => { if (!enabled) { stop(false); setPhase('idle'); setError('') } }, [enabled])   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => {
    const r = rec.current
    if (!r) return
    quiet(r)
    rec.current = null
    try { r.abort() } catch { /* already ended */ }
  }, [])

  return {
    supported: !!speechClass(), listening: phase === 'on', asking: phase === 'ask', error, speech, button,
    toggle, agree, cancel, stop, typed, setSpeech, clear: () => setError(''),
  }
}

/* The mic in the message box: one tap starts, one more stops. */
export function VoiceButton({ voice }) {
  const { t } = useI18n()
  const on = voice.listening
  return (
    <button ref={voice.button} type="button" onClick={voice.toggle} data-testid="ai-mic" aria-pressed={on} aria-label={t('ai.voice')}
      title={t(on ? 'ai.voiceStop' : voice.supported ? 'ai.voice' : 'ai.voiceUnsupported')}
      className={on ? `${ICON_BTN} relative bg-brand-50 text-brand-700 ring-2 ring-brand-500` : GHOST_BTN}>
      {on && <span aria-hidden="true" className="absolute -inset-1 rounded-xl ring-2 ring-brand-400/50 animate-pulse motion-reduce:hidden" />}
      <Mic size={17} aria-hidden="true" />
    </button>
  )
}

/* Above the text: the first-use notice, then "Listening…" with the language, or why it did not work. */
export function VoiceLine({ voice }) {
  const { t } = useI18n()
  const [picking, setPicking] = useState(false)
  const first = useRef(null)
  useEffect(() => { if (voice.asking) first.current?.focus() }, [voice.asking])

  if (voice.asking) {
    return (
      <div role="group" aria-labelledby="ai-voice-title" data-testid="ai-voice-notice" className="mx-2 mt-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
        <p id="ai-voice-title" className="text-sm font-semibold text-slate-900">{t('ai.voiceNoticeTitle')}</p>
        <p className="mt-1 text-xs leading-relaxed text-slate-600">{t('ai.voiceNotice')}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button ref={first} type="button" className="btn-primary" onClick={voice.agree} data-testid="ai-voice-start">{t('ai.voiceStart')}</button>
          <button type="button" className="btn-secondary" onClick={voice.cancel} data-testid="ai-voice-cancel">{t('ai.cancel')}</button>
        </div>
      </div>
    )
  }
  // The line stays while a language is being chosen, even if listening has just ended
  if (voice.listening || picking) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 pt-2" data-testid="ai-voice-line">
        <p role="status" className="flex min-h-9 items-center gap-2 text-xs font-medium text-brand-700">
          {voice.listening && (
            <span aria-hidden="true" className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full rounded-full bg-brand-400 opacity-75 animate-ping motion-reduce:hidden" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-brand-600" />
            </span>
          )}
          {voice.listening ? t('ai.listening') : t('ai.voiceLang')}
        </p>
        <select data-testid="ai-voice-lang" aria-label={t('ai.voiceLang')} title={t('ai.voiceLang')} value={voice.speech}
          onChange={(e) => voice.setSpeech(e.target.value)} onFocus={() => setPicking(true)} onBlur={() => setPicking(false)}
          className="min-h-9 max-w-[11rem] rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40">
          {LANGS.map((l) => <option key={l.code} value={VOICE_LANG[l.code] || l.code}>{l.name}</option>)}
        </select>
      </div>
    )
  }
  if (!voice.error) return null
  return (
    <p role="alert" data-testid="ai-voice-error" className="flex items-start gap-1.5 px-3 pt-2 text-xs text-slate-700">
      <AlertCircle size={14} className="mt-0.5 shrink-0 text-amber-600" aria-hidden="true" />
      <span className="min-w-0 [overflow-wrap:anywhere]">{voice.error}</span>
    </p>
  )
}
