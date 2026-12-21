import { useEffect, useMemo, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import api from '../../services/api'
import { useI18n } from '../../i18n'
import { AI_MODEL, MODEL_FRESH, loadModel } from './access'
import { MAX_QUESTION, NO_FILES, closeStep, failText, finishTurn, fromServer, openStep, openStream, snapTurn, startTurn,
  toolFromText } from './chatCore'
import { refreshChats } from './common'
import { useAttachments } from './useAttachments'

/* The chat itself, kept above the pages (AiProvider): the AI Assistant page and the panel on a page show the
 * same one, and an answer goes on while the person moves between pages.
 *   POST /api/llm/query/stream   POST /api/llm/actions/{id}/approve|decline   GET /api/llm/conversations/{id} */
export function useChat({ features, limits }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [opening, setOpening] = useState(null)       // the saved chat being loaded
  const [openError, setOpenError] = useState(null)
  const [notice, setNotice] = useState('')
  const [followed, setFollowed] = useState(0)        // goes up when the thread must show its newest line
  const [born, setBorn] = useState(0)                // goes up with every chat begun or opened
  const abortRef = useRef(null)
  const openCtl = useRef(null)
  const chatId = useRef(null)        // the saved chat in hand
  const unsaved = useRef(false)      // this chat began without saving and stays so
  const run = useRef(0)              // a newer answer, or leaving the chat, makes older events void
  const known = useRef(features)
  known.current = features
  const typedNow = useRef(input)
  typedNow.current = input
  const address = useRef(null)       // the AI Assistant page while it is open: { saved(id), gone() }
  const voice = useRef(null)         // voice typing of the message box on screen
  const inputRef = useRef(null)
  const paneRef = useRef(null)
  const canAttach = !!features?.files
  const files = useAttachments({ enabled: canAttach, limits })

  const follow = () => setFollowed((n) => n + 1)

  // Signing out: nothing of this chat may arrive later (and a remount opens the address again)
  useEffect(() => () => {
    run.current += 1
    abortRef.current?.abort()
    openCtl.current?.abort()
    chatId.current = null
  }, [])

  const updateLast = (fn) =>
    setMessages((prev) => {
      const i = prev.length - 1
      if (i < 0 || prev[i].role !== 'ai') return prev
      return [...prev.slice(0, i), fn(prev[i])]
    })

  // The chat in hand is left: its answer stops and what still arrives from it is ignored
  const leave = () => {
    run.current += 1
    if (abortRef.current) refreshChats(qc)       // a chat that had just begun is in the list
    abortRef.current?.abort()
    abortRef.current = null
    openCtl.current?.abort()
    openCtl.current = null
    setLoading(false)
  }

  const fresh = () => {
    leave()
    chatId.current = null
    unsaved.current = false
    setOpening(null)
    setOpenError(null)
    setMessages([])
    setBorn((n) => n + 1)
    follow()
  }

  const open = async (id) => {
    leave()
    const mine = run.current
    chatId.current = id
    unsaved.current = false
    setNotice('')
    setOpenError(null)
    setOpening(id)
    setMessages([])
    setBorn((n) => n + 1)
    follow()
    const ctl = new AbortController()
    openCtl.current = ctl
    try {
      const { data } = await api.get(`/api/llm/conversations/${encodeURIComponent(id)}`, { signal: ctl.signal })
      if (run.current !== mine) return
      setMessages(fromServer(data?.messages))
      setOpening(null)
    } catch (e) {
      if (run.current !== mine) return
      if (e?.response?.status === 404) {
        // deleted, or past the days chats are kept
        fresh()
        setNotice(t('ai.chatGone'))
        address.current?.gone()
        refreshChats(qc)
      } else {
        setOpening(null)
        setOpenError({ id, error: e })
      }
    }
  }

  // One answer at a time
  const begin = () => {
    run.current += 1
    const mine = run.current
    const controller = new AbortController()
    abortRef.current = controller
    setLoading(true)
    return { controller, live: () => run.current === mine }
  }
  const settle = () => {
    abortRef.current = null
    setLoading(false)
    if (chatId.current) refreshChats(qc)
  }

  // What is switched on, asked once more (briefly) when it is not known yet
  const featuresNow = () => {
    if (known.current) return known.current
    const ask = qc.ensureQueryData({ queryKey: AI_MODEL, queryFn: loadModel, staleTime: MODEL_FRESH }).then((d) => d?.features || null, () => null)
    return Promise.race([ask, new Promise((done) => { setTimeout(() => done(null), 1500) })])
  }

  // After an answer the message box has the keys again: not on a touch screen (its keyboard would cover the
  // answer), and not while the person is busy elsewhere on the page
  const refocus = () => {
    if (window.matchMedia?.('(pointer: coarse)').matches) return
    const at = document.activeElement
    if (!at || at === document.body || paneRef.current?.contains(at)) inputRef.current?.focus()
  }

  // AI-1: events of one answer (a question, or after Approve / Decline on a change card). True: the server keeps the chat.
  const readStream = async (response, turn, live) => {
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let saved = false

    while (true) {
      const { done, value } = await reader.read()
      if (!live()) { reader.cancel().catch(() => {}); return saved }
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        const raw = line.slice(6).trim()
        if (!raw) continue
        let event
        try { event = JSON.parse(raw) } catch { continue }

        if (event.type === 'conversation') {
          // The chat this answer is saved in. chatId first: the address change then leaves the stream alone.
          if (!event.id) continue
          saved = true
          chatId.current = event.id
          address.current?.saved(event.id)
          refreshChats(qc)
        } else if (event.type === 'trace') {
          updateLast((m) => ({ ...m, trace: event.id }))
        } else if (event.type === 'text') {
          if (turn.open?.kind !== 'write') { closeStep(turn); openStep(turn, 'write') }
          const s = snapTurn(turn)
          updateLast((m) => ({ ...m, text: m.text + event.text, ...s }))
        } else if (event.type === 'status') {
          const name = event.tool || toolFromText(event.text)
          if (name || event.label) {
            closeStep(turn)
            openStep(turn, 'tool', { name, label: event.label })
            const s = snapTurn(turn)
            updateLast((m) => ({ ...m, ...s }))
          }
        } else if (event.type === 'document') {
          // Show the generated document above the answer that is still streaming.
          setMessages((prev) => {
            const last = prev[prev.length - 1]
            return last?.role === 'ai'
              ? [...prev.slice(0, -1), { role: 'document', doc: event }, last]
              : [...prev, { role: 'document', doc: event }]
          })
        } else if (event.type === 'tool') {
          const done = { ok: event.ok !== false, ...(event.ms != null && { ms: event.ms }) }
          if (turn.open?.kind === 'tool') {
            closeStep(turn, { name: event.name || turn.open.name, label: event.label || turn.open.label, ...done })
          } else {
            // finished without a start event: time it from the server's ms
            closeStep(turn)
            const ms = event.ms ?? 0
            turn.steps.push({ kind: 'tool', name: event.name, label: event.label, at: Date.now() - ms, start: performance.now() - ms, ms, ...done })
          }
          openStep(turn, 'think')
          const s = snapTurn(turn)
          updateLast((m) => ({ ...m, ...s }))
        } else if (event.type === 'confirm') {
          // A change the assistant wants to make: the person approves or declines it
          closeStep(turn)
          turn.steps.push({ kind: 'confirm', title: event.title, at: Date.now(), start: performance.now(), ms: 0 })
          finishTurn(turn)
          const s = snapTurn(turn)
          setMessages((prev) => {
            const last = prev[prev.length - 1]
            const card = { role: 'confirm', action: event, state: 'pending' }
            if (last?.role !== 'ai') return [...prev, card]
            return [...prev.slice(0, -1), { ...last, streaming: false, ...s }, card]
          })
        } else if (event.type === 'links') {
          // Pages the answer names: chips under this answer (a card may follow it)
          const pages = Array.isArray(event.pages) ? event.pages : []
          setMessages((prev) => {
            for (let i = prev.length - 1; i >= 0 && prev[i].role !== 'user'; i -= 1) {
              if (prev[i].role === 'ai') return [...prev.slice(0, i), { ...prev[i], links: pages }, ...prev.slice(i + 1)]
            }
            return prev
          })
        } else if (event.type === 'done') {
          finishTurn(turn)
          const s = snapTurn(turn)
          updateLast((m) => ({ ...m, streaming: false, ...s }))
        }
      }
    }
    finishTurn(turn)
    const s = snapTurn(turn)
    updateLast((m) => ({ ...m, streaming: false, ...s }))
    return saved
  }

  const failed = (e, turn) => {
    if (e.name === 'AbortError') {
      finishTurn(turn)
      const s = snapTurn(turn)
      updateLast((m) => ({ ...m, streaming: false, stopped: true, ...s }))
    } else {
      updateLast(() => ({ role: 'ai', error: true, text: failText(e) }))
    }
  }

  // `page`: where the question is asked from (the panel on a page); the AI Assistant page sends none
  const send = async (question, { page = null } = {}) => {
    const q = (question ?? input).trim().slice(0, MAX_QUESTION)
    if (!q || loading || opening || openError) return
    if (files.busy) { files.say(t('ai.waitUpload')); return }
    voice.current?.stop(false)
    voice.current?.clear()
    setNotice('')
    setInput('')

    const history = messages
      .filter((m) => (m.role === 'user' || m.role === 'ai') && m.text && !m.error)
      .map((m) => ({ role: m.role === 'user' ? 'user' : 'assistant', content: m.text }))
    const sent = canAttach ? files.take() : NO_FILES

    const turn = startTurn()
    follow()
    setMessages((prev) => [
      ...prev,
      { role: 'user', text: q, files: sent.shown },
      { role: 'ai', text: '', streaming: true, ...snapTurn(turn) },
    ])
    const { controller, live } = begin()
    let opened = false
    let asked = null

    try {
      const on = await featuresNow()
      if (!live()) { files.restore(sent.back); return }
      // Saved: the server keeps the chat and reads its history itself. Else the history is sent, as before.
      const saving = !!on?.history && !unsaved.current
      if (!saving) unsaved.current = true
      asked = saving ? chatId.current : null
      const body = {
        question: q,
        ...(saving ? { save: true, ...(asked ? { conversation_id: asked } : {}) } : { history }),
        ...(sent.ids.length ? { attachment_ids: sent.ids } : {}),
        ...(page ? { page } : {}),
      }
      const response = await openStream(body, controller.signal)
      opened = true
      const saved = await readStream(response, turn, live)
      if (live() && saving && !saved) {
        // Not kept (switched off meanwhile): the history is sent from here on
        unsaved.current = true
        qc.invalidateQueries({ queryKey: AI_MODEL })
      }
    } catch (e) {
      if (!live()) return
      // The question never arrived: the files are still there to send again
      if (!opened && e.name !== 'AbortError' && ![403, 404, 422].includes(e.status)) files.restore(sent.back)
      if (!opened && e.status === 404 && asked && asked === chatId.current) {
        // the chat was deleted elsewhere: the next question starts a new one
        chatId.current = null
        address.current?.gone()
        refreshChats(qc)
      }
      // switched off for this person meanwhile: the icon and the menu item go
      if (!opened && e.status === 403) qc.invalidateQueries({ queryKey: AI_MODEL })
      failed(e, turn)
    } finally {
      if (live()) {
        settle()
        refocus()
      }
    }
  }

  const decide = async (action, decision) => {
    if (loading) return
    const turn = startTurn()
    follow()
    setMessages((prev) => [
      ...prev.map((m) => (m.role === 'confirm' && m.action.id === action.id ? { ...m, state: decision === 'approve' ? 'approved' : 'declined' } : m)),
      { role: 'ai', text: '', streaming: true, ...snapTurn(turn) },
    ])
    const { controller, live } = begin()
    try {
      const response = await openStream({}, controller.signal, `/api/llm/actions/${action.id}/${decision}`)
      await readStream(response, turn, live)
    } catch (e) {
      if (live()) failed(e, turn)
    } finally {
      if (live()) settle()
    }
  }

  const stop = () => abortRef.current?.abort()

  // The same functions for as long as the chat lives; each call runs the newest one
  const latest = useRef(null)
  latest.current = { send, decide, stop, open, fresh }
  const act = useMemo(() => ({
    send: (...a) => latest.current.send(...a),
    decide: (...a) => latest.current.decide(...a),
    stop: () => latest.current.stop(),
    open: (id) => latest.current.open(id),
    fresh: () => latest.current.fresh(),
    setInput,
    setNotice,
    id: () => chatId.current,            // the saved chat in hand, or null
    typed: () => typedNow.current,       // what is in the message box now
    address, voice, inputRef, paneRef,
  }), [])

  return { ...act, messages, input, loading, opening, openError, notice, followed, born, files }
}
