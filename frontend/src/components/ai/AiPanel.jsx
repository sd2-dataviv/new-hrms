import { Component, Suspense, lazy, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { AlertTriangle, Maximize2, Sparkles, SquarePen, X } from 'lucide-react'
import { useI18n } from '../../i18n'
import { say } from '../../services/errors'
import { useAiPanel } from './AiProvider'
import ChatSkeleton from './ChatSkeleton'
import { keepTabInside, otherDialogOpen } from './focus'

/* Plan G: the AI panel a page opens from the top bar. From 1280 px it is a column of its own beside the page,
 * which stays in use; below that a drawer over the page; on a phone a sheet above the tab bar.
 * The chat inside (AiPanelBody) is loaded when the panel is first opened. */

const loadBody = () => import('./AiPanelBody')
const FirstBody = lazy(loadBody)
// The icon asks for the chat's code a moment early (a pointer over it, the keyboard on it)
export const loadPanel = () => { loadBody().catch(() => {}) }

const FRAME = {
  docked: 'sticky top-0 z-[45] h-dvh w-[clamp(20rem,25vw,24rem)] shrink-0 border-s border-slate-200',
  drawer: 'fixed inset-y-0 end-0 z-50 w-[min(26rem,calc(100vw-3rem))] pb-[env(safe-area-inset-bottom)] shadow-pop',
  sheet: 'fixed inset-x-0 top-0 z-50 pt-[env(safe-area-inset-top)]',
}
const HEAD_BTN = 'inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-slate-500 transition-colors '
  + 'hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 sm:h-9 sm:w-9'

// The chat's code did not arrive (offline, a new version): say so, with a way to try again
class Guard extends Component {
  constructor(props) {
    super(props)
    this.state = { failed: false }
  }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error) {
    console.error('[HRMS] AI panel:', error)
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}

// How much of the bottom the phone's tab bar takes (it stays in reach under the sheet)
function useTabBar(on) {
  const [height, setHeight] = useState(0)
  useLayoutEffect(() => {
    const bar = on ? document.querySelector('[data-testid="mobile-tabbar"]') : null
    if (!bar) { setHeight(0); return undefined }
    const read = () => setHeight(bar.getBoundingClientRect().height)
    read()
    if (typeof ResizeObserver === 'undefined') return undefined
    const watch = new ResizeObserver(read)
    watch.observe(bar)
    return () => watch.disconnect()
  }, [on])
  return height
}

function Shell({ panel }) {
  const { t } = useI18n()
  const { mode, panelEl, close } = panel
  const over = mode !== 'docked'                     // over the page: a dialog
  const title = useRef(null)
  const [Body, setBody] = useState(() => FirstBody)
  const [tries, setTries] = useState(0)
  const tabBar = useTabBar(mode === 'sheet')

  // Opened: the keys go into the panel. Its heading first (before the chat's own effect); the message box takes them once it is there.
  useLayoutEffect(() => { title.current?.focus({ preventScroll: true }) }, [])

  // It comes in from its side; not for people who asked for less motion
  useLayoutEffect(() => {
    const el = panelEl.current
    if (!over || !el?.animate || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    const from = mode === 'sheet' ? 'translateY(1rem)' : `translateX(${getComputedStyle(el).direction === 'rtl' ? '-' : ''}1.5rem)`
    el.animate([{ transform: from, opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 180, easing: 'cubic-bezier(0.2, 0, 0, 1)' })
  }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  // A dialog: Tab stays inside (unless another dialog is open on top), and a tap on the tab bar puts the sheet away
  useEffect(() => {
    if (!over) return undefined
    const onKey = (e) => { if (e.key === 'Tab' && !otherDialogOpen(panelEl.current)) keepTabInside(e, panelEl.current) }
    const onTap = (e) => { if (e.target.closest?.('[data-testid="mobile-tabbar"]')) close(false) }
    document.addEventListener('keydown', onKey)
    document.addEventListener('click', onTap, true)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('click', onTap, true)
    }
  }, [over, panelEl, close])

  const again = () => { setBody(() => lazy(loadBody)); setTries((n) => n + 1) }
  const failed = (
    <div role="alert" data-testid="ai-panel-error" className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
      <AlertTriangle size={22} className="text-amber-500" aria-hidden="true" />
      <p className="text-sm text-slate-700">{t('aih.failed')}</p>
      <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={again}>{say('err.try_again', 'Try again')}</button>
    </div>
  )

  return (
    <>
      {/* a node of its own, so the page behind is held still as soon as the panel covers it (PageScroll) */}
      {over && (
        <div aria-hidden="true" onMouseDown={(e) => { e.preventDefault(); close() }} data-testid="ai-panel-backdrop"
          className={mode === 'drawer' ? 'fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px]' : 'hidden'} />
      )}
      <section ref={panelEl} id="ai-panel" data-testid="ai-panel" data-mode={mode} aria-labelledby="ai-panel-title"
        role={over ? 'dialog' : 'complementary'} aria-modal={over ? 'true' : undefined}
        style={mode === 'sheet' ? { bottom: tabBar } : undefined}
        className={`flex flex-col bg-white ${FRAME[mode]}`}>
        <header className="flex h-16 shrink-0 items-center gap-1 border-b border-slate-200 pe-2 ps-4">
          <span aria-hidden="true" className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-brand-500 to-brand-700">
            <Sparkles size={14} className="text-white" />
          </span>
          <h2 id="ai-panel-title" ref={title} tabIndex={-1} className="min-w-0 flex-1 truncate ps-1.5 text-sm font-semibold text-slate-900 focus:outline-none">
            {t('nav.llm-query')}
          </h2>
          <button type="button" className={HEAD_BTN} onClick={panel.newChat} data-testid="ai-panel-new" aria-label={t('ai.newChat')} title={t('ai.newChat')}>
            <SquarePen size={17} aria-hidden="true" />
          </button>
          <button type="button" className={HEAD_BTN} onClick={panel.openFull} data-testid="ai-panel-full" aria-label={t('aih.full')} title={t('aih.full')}>
            <Maximize2 size={16} aria-hidden="true" />
          </button>
          <button type="button" className={HEAD_BTN} onClick={() => close()} data-testid="ai-panel-close" aria-label={t('ai.close')} title={t('ai.close')}>
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <Guard key={tries} fallback={failed}>
          <Suspense fallback={<div className="min-h-0 flex-1 px-3 py-4"><ChatSkeleton label={t('aih.loading')} compact testid="ai-panel-loading" /></div>}>
            <Body titleEl={title} />
          </Suspense>
        </Guard>
      </section>
    </>
  )
}

export default function AiPanel() {
  const panel = useAiPanel()
  return panel?.open ? <Shell panel={panel} /> : null
}
