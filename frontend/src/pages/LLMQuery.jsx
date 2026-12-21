import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { MessagesSquare, Settings2, Sparkles, SquarePen } from 'lucide-react'
import { useI18n } from '../i18n'
import { useAuth } from '../context/AuthContext'
import AISettingsModal from '../components/AISettingsModal'
import { useNavSpace } from '../components/navSpace'
import { useAiChat, useAiPanel } from '../components/ai/AiProvider'
import ChatHistory from '../components/ai/ChatHistory'
import ChatPane from '../components/ai/ChatPane'
import { chatPath, readPref, useWide, writePref } from '../components/ai/common'
import { ASSISTANT, homeQuestions, whoAsks } from '../components/ai/pages'

/* The AI Assistant page: the chat in full width, with the person's saved chats beside it. The chat itself is kept
 * above the pages (components/ai/AiProvider), so it is the one the panel on a page shows too. */
export default function LLMQuery() {
  const { user, can } = useAuth()
  const { t } = useI18n()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const urlId = params.get('c') || null          // the saved chat in the address: /llm-query?c=<id>
  const wide = useWide()
  const chat = useAiChat()
  const { access } = useAiPanel()
  const who = whoAsks(useNavSpace(), can)        // whose questions and words the page shows
  const admin = user?.role === 'admin'
  const [showSettings, setShowSettings] = useState(false)
  // Which model answers and what the company has switched on (AI Settings)
  const { model, features, denied } = access
  const canSave = !!features?.history && !denied && !access.waiting
  // The server names the model (or why it is down) only to people with ai.query
  const named = admin && !!model && !!(model.available ? model.model : model.error)
  const [railOpen, setRailOpen] = useState(() => {
    const saved = readPref('rail', user?.id)
    return saved ? saved === 'open' : window.innerWidth >= 1280
  })
  const [railFocus, setRailFocus] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const chatsBtn = useRef(null)
  const toChatsBtn = useRef(false)
  const urlNow = useRef(urlId)
  urlNow.current = urlId

  // While this page is open the address follows the chat: one that begins is put in it, one that is gone is taken out
  useLayoutEffect(() => {
    chat.address.current = {
      saved: (id) => { if (urlNow.current !== id) navigate(chatPath(id), { replace: true }) },
      gone: () => navigate(ASSISTANT, { replace: true }),
    }
    return () => { chat.address.current = null }
  }, [chat.address, navigate])

  // The address decides the chat: ?c=<id> opens that one, no id is a new chat (Back and Forward move between them).
  // Arriving with a chat in hand (begun in the panel on a page) keeps it. Before the paint, so no welcome screen first.
  const landed = useRef(true)
  useLayoutEffect(() => {
    if (denied) return
    const mine = chat.id()
    if (urlId === mine) { landed.current = false; return }      // set by the answer that is streaming, or already here
    if (urlId) { landed.current = false; chat.open(urlId); return }
    if (landed.current && mine) { navigate(chatPath(mine), { replace: true }); return }
    landed.current = false
    chat.fresh()
  }, [urlId, denied])   // eslint-disable-line react-hooks/exhaustive-deps

  const newChat = () => {
    chat.setNotice('')
    setDrawer(false)
    chat.fresh()
    if (urlNow.current) navigate(ASSISTANT)
    if (wide) chat.inputRef.current?.focus()
  }

  const onDeleted = (id) => {
    if (id !== chat.id()) return
    chat.fresh()
    navigate(ASSISTANT, { replace: true })
  }

  // The chat list: a card beside the chat on wide screens (it can be put away), a drawer below that
  const showRail = canSave && wide && railOpen
  const showDrawer = canSave && !wide && drawer
  const setRail = (open) => { setRailOpen(open); writePref('rail', user?.id, open ? 'open' : 'closed') }
  const openChats = () => {
    if (wide) { setRailFocus(true); setRail(true) } else setDrawer(true)
  }
  useEffect(() => { if (wide) setDrawer(false) }, [wide])
  useEffect(() => {
    if (showRail || !toChatsBtn.current) return
    toChatsBtn.current = false
    chatsBtn.current?.focus()
  }, [showRail])

  const blank = chat.messages.length === 0 && !chat.opening && !chat.openError

  // An empty chat: four things this person is likely to ask (HR's, a manager's, an employee's own)
  const welcome = (
    <div className="flex min-h-full flex-col items-center justify-center text-center">
      <div className="h-12 w-12 rounded-2xl bg-gradient-to-br from-brand-500 to-brand-700 flex items-center justify-center shadow-sm">
        <Sparkles size={22} className="text-white" aria-hidden="true" />
      </div>
      <h2 className="mt-4 text-lg font-semibold text-slate-900">{t('ai.welcome')}</h2>
      <p className="mt-1 text-sm text-slate-500 max-w-md">{t(who === 'hr' ? 'ai.welcomeText' : 'ai.welcomeTextMe')}</p>
      <div className="mt-8 grid w-full max-w-2xl grid-cols-1 sm:grid-cols-2 gap-3" data-testid="ai-suggestions" data-who={who}>
        {homeQuestions(who).map((s) => (
          <button key={s.title} type="button" onClick={() => chat.send(t(s.q))}
            className="text-start rounded-xl border border-slate-200 bg-white px-4 py-3 hover:border-brand-300 hover:bg-brand-50/40 transition-colors">
            <p className="text-sm font-medium text-slate-900">{t(s.title)}</p>
            <p className="mt-0.5 text-xs text-slate-500">{t(s.q)}</p>
          </button>
        ))}
      </div>
    </div>
  )

  return (
    // Fills what is left under the banners (Layout's fill mode); a short screen scrolls the page area instead
    <div className="flex flex-1 flex-col min-h-[26rem]" data-testid="ai-page">
      <div className="flex flex-wrap items-end justify-between gap-3 mb-4">
        <div className="min-w-0">
          <h1 className="page-title">{t('nav.llm-query')}</h1>
          <p className="page-subtitle">
            {t(who === 'hr' ? 'ai.subtitle' : 'ai.subtitleMe')}
            {named && (
              <span className="ms-1 text-slate-400" data-testid="ai-model">
                {model.available ? t(model.auto ? 'ai.modelAuto' : 'ai.model', { model: model.model }) : t('ai.unavailableWhy', { error: model.error })}
              </span>
            )}
            {!named && !denied && model?.available === false && (
              <span className="ms-1 font-medium text-amber-700" data-testid="ai-unavailable">{t('ai.unavailable')}</span>
            )}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canSave && !showRail && (
            <button ref={chatsBtn} type="button" onClick={openChats} className="btn-secondary" data-testid="ai-history-open"
              aria-haspopup={wide ? undefined : 'dialog'}>
              <MessagesSquare size={15} aria-hidden="true" /> {t('ai.chats')}
            </button>
          )}
          {admin && (
            <button type="button" onClick={() => setShowSettings(true)} className="btn-secondary">
              <Settings2 size={15} aria-hidden="true" /> {t('ai.settings')}
            </button>
          )}
          {!blank && !showRail && !denied && (
            <button type="button" onClick={newChat} className="btn-secondary" data-testid="ai-new-chat-top">
              <SquarePen size={15} aria-hidden="true" /> {t('ai.newChat')}
            </button>
          )}
        </div>
      </div>
      {showSettings && <AISettingsModal onClose={() => setShowSettings(false)} />}

      <div className="flex min-h-0 flex-1 gap-4">
        {showRail && (
          <ChatHistory mode="rail" activeId={urlId} autoFocus={railFocus} onNew={newChat} onDeleted={onDeleted}
            onClose={() => { toChatsBtn.current = true; setRail(false) }} />
        )}
        <ChatPane className="card" empty={welcome} placeholder={t(who === 'hr' ? 'ai.placeholder' : 'ai.placeholderMe')}
          foot={<p className="mt-2 text-center text-[11px] text-slate-400">{t('ai.keys')} · {t('ai.verify')}</p>} />
      </div>

      {showDrawer && (
        <ChatHistory mode="drawer" activeId={urlId} onNew={newChat} onPick={() => setDrawer(false)} onDeleted={onDeleted}
          onClose={() => setDrawer(false)} />
      )}
    </div>
  )
}
