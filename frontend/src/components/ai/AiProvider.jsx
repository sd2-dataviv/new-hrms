import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext'
import { useI18n } from '../../i18n'
import { useNavSpace } from '../navSpace'
import { useAiAccess } from './access'
import { chatPath, useWide, writePref } from './common'
import { otherDialogOpen } from './focus'
import { ASSISTANT, pageFor, sentPath, whoAsks } from './pages'
import { useChat } from './useChat'

/* Plan G: AI help on pages. One chat for the whole signed-in app, kept above the pages: the panel a page opens
 * from the top bar's sparkle icon and the AI Assistant page show the same one, and it stays while the person
 * moves between pages. */

const RecordCtx = createContext(() => {})
const PanelCtx = createContext(null)
const ChatCtx = createContext(null)

export const useAiPanel = () => useContext(PanelCtx)
export const useAiChat = () => useContext(ChatCtx)

/* A page says what is open on it (an employee, a payroll month, a policy): the panel shows it and a question
 * asked from the page carries it. kind: employee | payroll_month | policy | vacancy | applicant | leave_request. */
export function useAiRecord(record) {
  const set = useContext(RecordCtx)
  const kind = record?.kind || null
  const id = record?.id == null || record.id === '' ? null : String(record.id)
  const label = record?.label ? String(record.label).slice(0, 80) : ''
  useEffect(() => {
    if (!kind || !id) return undefined
    const mine = { kind, id, ...(label ? { label } : {}) }
    set(mine)
    return () => set((now) => (now === mine ? null : now))
  }, [set, kind, id, label])
}

// The payroll month in hand: id YYYY-MM, named as the person reads it ("March 2026"). No month: nothing is said.
export function useAiMonth(year, month) {
  const { fmtDate } = useI18n()
  const y = Number(year)
  const m = Number(month)
  const ok = Number.isInteger(y) && y >= 2000 && y <= 2100 && Number.isInteger(m) && m >= 1 && m <= 12
  useAiRecord(ok ? { kind: 'payroll_month', id: `${y}-${String(m).padStart(2, '0')}`,
    label: fmtDate(new Date(y, m - 1, 1), { month: 'long', year: 'numeric' }) } : null)
}

export default function AiProvider({ children }) {
  const { user, can } = useAuth()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const access = useAiAccess()
  const chat = useChat({ features: access.features, limits: access.attach })
  const space = useNavSpace()            // 'me' | 'manage', or null for people with one space
  const beside = useWide('(min-width: 1280px)')
  const roomy = useWide('(min-width: 640px)')
  const mode = beside ? 'docked' : roomy ? 'drawer' : 'sheet'
  const [wanted, setWanted] = useState(false)
  const [record, setRecord] = useState(null)
  const [dropped, setDropped] = useState(null)       // the chat (its `born`) that does not use the page
  const askBtn = useRef(null)
  const panelEl = useRef(null)

  // The last answer is kept in this browser, so the icon and the chat's parts are there at once on the next load
  const { model, allowed, waiting } = access
  useEffect(() => {
    if (!model || waiting) return
    writePref('setup', user?.id, JSON.stringify({ features: model.features || null, attach: model.attach || null, allowed }))
  }, [model, allowed, waiting, user?.id])

  const page = pageFor(pathname)                     // the listed page here, or null
  const onAssistant = pathname === ASSISTANT
  const open = wanted && !onAssistant
  const canAsk = !!page && allowed && access.available
  const who = whoAsks(space, can)
  const usesPage = !!page && dropped !== chat.born
  // What a question asked here tells the server about the page
  const asked = useMemo(() => (usesPage
    ? { path: sentPath(page, pathname), ...(space ? { space } : {}), ...(record ? { record } : {}) }
    : null), [usesPage, page, pathname, space, record])

  // Over the page (drawer, sheet) the panel closes when the page changes; docked beside it, it stays open
  const arrived = useRef(false)
  useLayoutEffect(() => {
    if (!arrived.current) { arrived.current = true; return }
    if (onAssistant || mode !== 'docked') setWanted(false)
  }, [pathname])   // eslint-disable-line react-hooks/exhaustive-deps

  const now = useRef(null)
  now.current = { open, canAsk, mode, asked }
  const { fresh, setNotice, id: chatId, inputRef, born } = chat
  // 61: a page's card asks a question: a new chat in the panel, sent once the chat is empty
  const [question, setQuestion] = useState(null)
  const ask = useCallback((q) => {
    if (!now.current.canAsk || !q) return
    fresh()
    setWanted(true)
    setQuestion(q)
  }, [fresh])
  useEffect(() => {
    if (!question || chat.loading || chat.messages.length) return
    setQuestion(null)
    chat.send(question, { page: now.current.asked })
  }, [question, chat.loading, chat.messages.length])   // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = useCallback(() => setWanted((w) => !w), [])
  const close = useCallback((refocus = true) => {
    setWanted(false)
    if (refocus) askBtn.current?.focus()
  }, [])
  const newChat = useCallback(() => {
    setNotice('')
    fresh()
    if (now.current.mode !== 'sheet') inputRef.current?.focus()      // on a phone the keyboard would cover the suggestions
  }, [fresh, setNotice, inputRef])
  const openFull = useCallback(() => navigate(chatPath(chatId())), [navigate, chatId])
  const dropPage = useCallback(() => setDropped(born), [born])
  const keepPage = useCallback(() => setDropped(null), [])

  // Alt+A opens and closes the panel; Esc closes it. Another dialog on top has the keys first.
  useEffect(() => {
    const onKey = (e) => {
      const s = now.current
      if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.code === 'KeyA' && !e.getModifierState?.('AltGraph')) {
        if (!(s.open || s.canAsk) || otherDialogOpen(panelEl.current)) return
        e.preventDefault()
        if (e.repeat) return
        if (s.open) close()
        else setWanted(true)
        return
      }
      if (e.key !== 'Escape' || !s.open || e.defaultPrevented || e.isComposing || otherDialogOpen(panelEl.current)) return
      const voice = chat.voice.current
      if (voice?.listening || voice?.asking) return                  // Esc stops the microphone first
      // Beside the page, Esc belongs to the panel only while the person is in it
      if (s.mode === 'docked' && !panelEl.current?.contains(document.activeElement)) return
      close()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [close])   // eslint-disable-line react-hooks/exhaustive-deps

  const panel = useMemo(() => ({
    access, open, mode, canAsk, page, pathname, record, who, usesPage, asked,
    toggle, close, newChat, openFull, dropPage, keepPage, ask, askBtn, panelEl,
  }), [access, open, mode, canAsk, page, pathname, record, who, usesPage, asked, toggle, close, newChat, openFull, dropPage, keepPage, ask])

  return (
    <RecordCtx.Provider value={setRecord}>
      <PanelCtx.Provider value={panel}>
        <ChatCtx.Provider value={chat}>{children}</ChatCtx.Provider>
      </PanelCtx.Provider>
    </RecordCtx.Provider>
  )
}
