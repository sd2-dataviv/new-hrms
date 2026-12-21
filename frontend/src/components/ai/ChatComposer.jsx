import { useEffect } from 'react'
import { ArrowUp, Square } from 'lucide-react'
import { useI18n } from '../../i18n'
import { AttachButton, FileChips } from './Attachments'
import { VoiceButton, VoiceLine, useVoice } from './VoiceButton'
import { MAX_QUESTION } from './chatCore'
import { ICON_BTN } from './common'

// One tap with a file attached: the label, and the question it sends
const QUICK = [['ai.quick1', 'ai.quick1q'], ['ai.quick2', 'ai.quick2q'], ['ai.quick3', 'ai.quick3q']]

/* The message box: text, files, voice typing, Send / Stop. `page`: where the question is asked from (the panel). */
export default function ChatComposer({ chat, features, userId, compact = false, placeholder, page = null, foot = null }) {
  const { t } = useI18n()
  const { files, input, loading, inputRef } = chat
  const canAttach = !!features?.files
  const canVoice = !!features?.voice
  const voice = useVoice({ enabled: canVoice, userId, read: chat.typed, write: chat.setInput })
  // The chat stops the microphone when a question is sent from anywhere (a suggested question too)
  useEffect(() => { chat.voice.current = voice })
  useEffect(() => () => { chat.voice.current = null }, [chat.voice])

  // Auto-grow the message box up to a sensible height.
  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [input, inputRef])

  const ask = (question) => chat.send(question, { page })
  const blocked = !!chat.opening || !!chat.openError

  const onKeyDown = (e) => {
    // Enter while a word is still being composed (Hindi, Bengali … keyboards) only picks the word
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      ask()
    }
  }

  // A copied photo or file goes in as an attachment; copied text is pasted as text
  const onPaste = (e) => {
    const got = [...(e.clipboardData?.files || [])]
    if (!canAttach || !got.length || e.clipboardData.getData('text/plain')) return
    e.preventDefault()
    files.add(got)
  }

  // One helper at a time: the one-tap questions make way for the voice lines
  const quick = canAttach && !loading && !blocked && !input.trim() && files.ready.length > 0 && !files.busy
    && !voice.asking && !voice.listening

  return (
    // Never taller than its place: on a small phone it scrolls, so Send stays in reach
    <div className={`relative min-h-0 overflow-x-hidden overflow-y-auto border-t border-slate-200 bg-slate-50/60 p-3 ${compact ? '' : 'sm:p-4'}`}>
      <div className="mx-auto max-w-3xl">
        <div className="rounded-xl border border-slate-300 bg-white shadow-sm focus-within:border-brand-500 focus-within:ring-4 focus-within:ring-brand-500/15 transition">
          {canVoice && <VoiceLine voice={voice} />}
          {canAttach && <FileChips files={files} />}
          {quick && (
            <div role="group" aria-label={t('ai.quickLead')} className="flex flex-wrap gap-1.5 px-2 pt-2" data-testid="ai-quick">
              {QUICK.map(([label, question]) => (
                <button key={label} type="button" onClick={() => ask(t(question))}
                  className="inline-flex min-h-9 items-center rounded-full border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 transition-colors hover:border-brand-300 hover:bg-brand-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40">
                  {t(label)}
                </button>
              ))}
            </div>
          )}
          <div className="flex items-end gap-1.5 p-2">
            {canAttach && <AttachButton files={files} />}
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => { chat.setInput(e.target.value); voice.typed(e.target.value) }}
              onKeyDown={onKeyDown}
              onPaste={onPaste}
              placeholder={placeholder}
              rows={1}
              maxLength={MAX_QUESTION}
              className="min-w-0 flex-1 resize-none bg-transparent px-2 py-2 sm:py-1.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
              aria-label={t('ai.message')}
            />
            {canVoice && <VoiceButton voice={voice} />}
            {loading ? (
              <button type="button" onClick={chat.stop} className={`${ICON_BTN} bg-slate-900 text-white hover:bg-slate-700`} aria-label={t('ai.stop')}>
                <Square size={13} fill="currentColor" aria-hidden="true" />
              </button>
            ) : (
              <button
                type="button"
                onClick={() => ask()}
                disabled={!input.trim() || files.busy || blocked}
                title={files.busy ? t('ai.waitUpload') : undefined}
                className={`${ICON_BTN} bg-brand-600 text-white hover:bg-brand-700 disabled:bg-slate-200 disabled:text-slate-400`}
                aria-label={t('ai.send')}
              >
                <ArrowUp size={17} aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
        {foot}
      </div>
    </div>
  )
}
