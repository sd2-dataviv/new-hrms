import { useEffect } from 'react'
import { AlertCircle, ArrowUp, Sparkles, X } from 'lucide-react'
import { useI18n } from '../../i18n'
import { say } from '../../services/errors'
import { itemForPath, navLabel } from '../Sidebar'
import { useAiChat, useAiPanel } from './AiProvider'
import ChatPane from './ChatPane'
import { questionsFor } from './pages'

const RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40'

/* What the AI panel holds under its header: the page it is used on, then the same chat as the AI Assistant page
 * in a narrow width. An empty chat offers the page's own questions; one tap asks. */
export default function AiPanelBody({ titleEl }) {
  const { t } = useI18n()
  const panel = useAiPanel()
  const chat = useAiChat()
  const { access, page, record, who, usesPage, asked, mode } = panel
  const item = page ? itemForPath(page.path) : null
  const pageName = item ? navLabel(t, item) : ''
  const questions = usesPage ? questionsFor(page, who, record) : []

  // Opened with the message box there: it takes the keys. Not on a phone, where its keyboard would cover the questions.
  useEffect(() => {
    if (mode !== 'sheet' && document.activeElement === titleEl.current) chat.inputRef.current?.focus()
  }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const empty = (
    <div className="flex min-h-full flex-col justify-center">
      <div className="flex flex-col items-center px-2 text-center">
        <span aria-hidden="true" className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 to-brand-700 shadow-sm">
          <Sparkles size={18} className="text-white" />
        </span>
        <h3 className="mt-3 text-base font-semibold text-slate-900">{t('ai.welcome')}</h3>
        <p className="mt-1 text-sm text-slate-500">{t(usesPage ? 'aih.hello' : 'aih.helloAny')}</p>
      </div>
      {questions.length > 0 && (
        <div role="group" aria-labelledby="ai-panel-asks-title" data-testid="ai-panel-asks" className="mt-6">
          <p id="ai-panel-asks-title" className="px-1 pb-2 text-xs font-semibold text-slate-500">{t('aih.suggested')}</p>
          <ul className="space-y-2">
            {questions.map((key) => (
              <li key={key}>
                <button type="button" onClick={() => chat.send(t(key), { page: asked })} data-testid="ai-panel-ask"
                  className={`group flex min-h-11 w-full items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-start text-sm text-slate-700 transition-colors hover:border-brand-300 hover:bg-brand-50/40 hover:text-slate-900 ${RING}`}>
                  <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{t(key)}</span>
                  <ArrowUp size={14} className="shrink-0 text-slate-400 group-hover:text-brand-600" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )

  return (
    <>
      {page && (
        <div data-testid="ai-panel-context" className="flex min-h-11 shrink-0 items-center gap-1 border-b border-slate-200 bg-slate-50 pe-1 ps-4 text-xs sm:min-h-9">
          {usesPage ? (
            <>
              <p className="min-w-0 flex-1 truncate text-slate-600">
                {t('aih.on', { page: pageName })}{record?.label && <> · <bdi>{record.label}</bdi></>}
              </p>
              <button type="button" onClick={panel.dropPage} data-testid="ai-panel-drop" aria-label={t('aih.drop')} title={t('aih.drop')}
                className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-200 hover:text-slate-900 sm:h-8 sm:w-8 ${RING}`}>
                <X size={14} aria-hidden="true" />
              </button>
            </>
          ) : (
            <>
              <p className="min-w-0 flex-1 truncate text-slate-500">{t('aih.notUsed')}</p>
              <button type="button" onClick={panel.keepPage} data-testid="ai-panel-use"
                className={`inline-flex min-h-11 shrink-0 items-center rounded-lg px-2 font-medium text-brand-700 transition-colors hover:bg-brand-50 sm:min-h-8 ${RING}`}>
                {t('aih.use')}
              </button>
            </>
          )}
        </div>
      )}
      {!access.available && (
        <div role="status" data-testid="ai-panel-unavailable" className="flex shrink-0 items-center gap-2 border-b border-amber-200 bg-amber-50 py-1 pe-2 ps-4 text-xs text-slate-700">
          <AlertCircle size={14} className="shrink-0 text-amber-600" aria-hidden="true" />
          <p className="min-w-0 flex-1 py-1">{t('ai.unavailable')}</p>
          <button type="button" onClick={() => access.refetch()}
            className={`inline-flex min-h-11 shrink-0 items-center rounded-lg px-2 font-medium text-brand-700 transition-colors hover:bg-amber-100 sm:min-h-8 ${RING}`}>
            {say('err.try_again', 'Try again')}
          </button>
        </div>
      )}
      <ChatPane compact empty={empty} page={asked}
        placeholder={t(usesPage ? 'aih.placeholder' : who === 'hr' ? 'ai.placeholder' : 'ai.placeholderMe')}
        foot={<p data-testid="ai-panel-foot" className="mt-2 text-center text-[11px] leading-snug text-slate-400">{t('aih.foot')} {t('ai.verify')}</p>} />
    </>
  )
}
