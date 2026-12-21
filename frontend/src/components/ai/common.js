import { useEffect, useState } from 'react'

/* What the AI Assistant's pieces share (51). */

// Small choices kept in this browser, per person: hr.ai.<name>.<id>
const key = (name, id) => `hr.ai.${name}.${id ?? 'anon'}`
export function readPref(name, id) {
  try { return localStorage.getItem(key(name, id)) } catch { return null }
}
export function writePref(name, id, value) {
  try { localStorage.setItem(key(name, id), value) } catch { /* private mode: not kept */ }
}

// true from Tailwind's lg up (the chat list sits beside the chat), false below (it is a drawer)
export function useWide(query = '(min-width: 1024px)') {
  const get = () => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(query).matches : true)
  const [wide, setWide] = useState(get)
  useEffect(() => {
    if (!window.matchMedia) return undefined
    const m = window.matchMedia(query)
    const on = () => setWide(m.matches)
    on()
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [query])
  return wide
}

// The round buttons of the message box: 40 px on phones, 36 px from sm up
export const ICON_BTN = 'inline-flex h-10 w-10 sm:h-9 sm:w-9 shrink-0 items-center justify-center rounded-lg transition-colors '
  + 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40'
export const GHOST_BTN = `${ICON_BTN} text-slate-500 hover:bg-slate-100 hover:text-slate-900`

// The address of a saved chat: the id is in ?c= (the path stays /llm-query)
export const chatPath = (id) => (id ? `/llm-query?c=${encodeURIComponent(id)}` : '/llm-query')

// The saved chats' lists (each search keeps its own under this key)
export const CHATS = ['ai-chats']
export const refreshChats = (qc) => qc.invalidateQueries({ queryKey: CHATS })
