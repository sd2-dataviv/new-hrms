import { useEffect, useRef } from 'react'
import { showInStrip } from './PageScroll'

/* One tab row for every page (UI-040): role tablist/tab, arrow keys, Home/End, sideways scroll on a phone
   (index.css shades the edge where more tabs hide), and the open tab kept in sight.
   tabs: [{ id, label, icon?, badge?, testid?, title?, hidden?, disabled? }]; dense: less padding, for a long row */
export default function Tabs({ tabs, value, onChange, label, testid, idBase, className = '', fit = false, dense = false }) {
  const strip = useRef(null)
  const shown = tabs.filter((x) => x && !x.hidden)

  useEffect(() => {
    const el = strip.current
    showInStrip(el, el?.querySelector('[aria-selected="true"]'))
  }, [value, shown.length])

  const onKeyDown = (e) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return
    const items = [...strip.current.querySelectorAll('[role="tab"]:not([disabled])')]
    const at = items.indexOf(document.activeElement)
    if (at < 0) return
    const rtl = getComputedStyle(strip.current).direction === 'rtl'
    const step = (e.key === 'ArrowRight') !== rtl ? 1 : -1
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1 : (at + step + items.length) % items.length
    e.preventDefault()
    items[next].focus()
    items[next].click()
  }

  const known = shown.some((y) => y.id === value)
  return (
    <div className={`border-b border-slate-200 ${fit ? 'w-fit max-w-full' : ''} ${className}`}>
      <div ref={strip} role="tablist" aria-label={label} data-testid={testid} onKeyDown={onKeyDown}
        className="flex gap-1 overflow-x-auto scroll-thin whitespace-nowrap -mb-px">
        {shown.map((x, i) => {
          const on = x.id === value
          const Icon = x.icon
          return (
            <button key={x.id} type="button" role="tab" aria-selected={on} tabIndex={on || (!known && i === 0) ? 0 : -1}
              id={idBase ? `${idBase}-tab-${x.id}` : undefined} title={x.title} disabled={x.disabled}
              data-testid={x.testid} onClick={() => !on && onChange(x.id)}
              className={`shrink-0 inline-flex items-center gap-1.5 ${dense ? 'px-3' : 'px-3 sm:px-4'} min-h-11 sm:min-h-10 text-sm font-medium border-b-2 rounded-t-md transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-500/40 disabled:opacity-50 ${
                on ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-600 hover:text-slate-900 hover:border-slate-300'}`}>
              {Icon && <Icon size={14} aria-hidden="true" />}
              {x.label}
              {x.badge}
            </button>
          )
        })}
      </div>
    </div>
  )
}
