import { Info, Sparkles } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { useI18n } from '../../i18n'
import EmptyState from '../EmptyState'
import { DropOverlay, useFileDrop } from './Attachments'
import { useAiChat, useAiPanel } from './AiProvider'
import ChatComposer from './ChatComposer'
import ChatSkeleton from './ChatSkeleton'
import ChatThread from './ChatThread'

/* The chat as it is shown: the messages over the message box. The AI Assistant page and the panel on a page
 * show this same one (the chat itself is kept by AiProvider). compact: the panel's narrow width.
 * empty: what a chat with no message shows · page: what a question asked here tells the server about the page. */
export default function ChatPane({ compact = false, className = '', empty = null, placeholder, page = null, foot = null }) {
  const { t } = useI18n()
  const { user } = useAuth()
  const chat = useAiChat()
  const { access } = useAiPanel()
  const { features } = access
  const drop = useFileDrop(chat.files.add, !!features?.files && !access.denied && !access.waiting)
  const frame = `relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden ${className}`

  // HR keeps the assistant for HR only, and this person is not HR
  if (access.denied) {
    return (
      <div className={`${frame} justify-center`}>
        <EmptyState icon={Sparkles} title={t('ai.off.title')} text={t('ai.off.text')} testid="ai-off" compact={compact} />
      </div>
    )
  }
  if (access.waiting) {
    return (
      <div className={`${frame} ${compact ? 'px-3 py-4' : 'px-4 py-6 sm:px-8'}`}>
        <ChatSkeleton label={t('aih.loading')} compact={compact} testid="ai-wait" />
      </div>
    )
  }
  return (
    <div ref={chat.paneRef} className={frame} {...drop.bind}>
      {chat.notice && (
        <p role="status" data-testid="ai-notice"
          className={`flex shrink-0 items-center gap-2 border-b border-slate-200 bg-slate-50 py-2 text-xs text-slate-600 ${compact ? 'px-3' : 'px-4 sm:px-8'}`}>
          <Info size={14} className="shrink-0 text-slate-500" aria-hidden="true" /> <span className="min-w-0">{chat.notice}</span>
        </p>
      )}
      <ChatThread chat={chat} user={user} compact={compact} empty={empty} />
      <ChatComposer chat={chat} features={features} userId={user?.id} compact={compact} placeholder={placeholder} page={page} foot={foot} />
      <DropOverlay show={drop.over} limits={chat.files.limits} />
    </div>
  )
}
