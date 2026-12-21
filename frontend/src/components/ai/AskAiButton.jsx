import { Sparkles } from 'lucide-react'
import { useI18n } from '../../i18n'
import { loadPanel } from './AiPanel'
import { useAiPanel } from './AiProvider'

/* Plan G: the one thing a page shows of the AI, a sparkle in the top bar before the bell. It opens the panel
 * (Alt+A does too). Only on pages with AI help, and only for people who may use the assistant. */
export default function AskAiButton() {
  const { t } = useI18n()
  const panel = useAiPanel()
  if (!panel?.canAsk) return null
  const { open } = panel
  return (
    // 36 px like the bell beside it; the ring around it makes the touch target 44 px
    <button ref={panel.askBtn} type="button" onClick={panel.toggle} onPointerEnter={loadPanel} onFocus={loadPanel}
      data-testid="ai-ask" aria-label={t('aih.ask')} title={t('aih.askKey')} aria-keyshortcuts="Alt+A"
      aria-expanded={open} aria-controls={open ? 'ai-panel' : undefined}
      className={`relative inline-flex shrink-0 items-center justify-center rounded-lg p-2 transition-colors after:absolute after:-inset-1 after:content-[''] ${
        open ? 'bg-brand-50 text-brand-700' : 'text-slate-600 hover:bg-slate-100'}`}>
      <Sparkles size={20} aria-hidden="true" />
    </button>
  )
}
