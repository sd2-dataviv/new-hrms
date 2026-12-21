import { useEffect, useLayoutEffect } from 'react'
import { useLocation, useNavigationType } from 'react-router-dom'

const DIALOG = '.modal-backdrop, [aria-modal="true"]'

// The window's scroll for every page: a new page opens at its top (Back / Forward and #links keep
// their place), and while a dialog is open the page behind it stays still.
export default function PageScroll() {
  const { pathname, hash } = useLocation()
  const nav = useNavigationType()
  useLayoutEffect(() => {
    if (nav !== 'POP' && !hash) window.scrollTo(0, 0)
  }, [pathname]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const root = document.documentElement
    let frame = 0
    const check = () => {
      frame = 0
      const open = [...document.querySelectorAll(DIALOG)].some((el) => el.getClientRects().length > 0)
      if (open === root.hasAttribute('data-dialog-open')) return
      if (open) {
        const bar = window.innerWidth - root.clientWidth   // the scrollbar that goes away (0 on phones)
        root.setAttribute('data-dialog-open', '')
        root.style.overflow = 'hidden'
        if (bar > 0) root.style.paddingInlineEnd = `${bar}px`
      } else {
        root.removeAttribute('data-dialog-open')
        root.style.overflow = ''
        root.style.paddingInlineEnd = ''
      }
    }
    const watch = new MutationObserver(() => { if (!frame) frame = requestAnimationFrame(check) })
    watch.observe(document.body, { childList: true, subtree: true })
    check()
    return () => { watch.disconnect(); cancelAnimationFrame(frame) }
  }, [])
  return null
}

// A tab in a sideways-scrolling strip comes into sight; the page itself does not move (scrollIntoView would)
export function showInStrip(strip, el) {
  if (!strip || !el) return
  const s = strip.getBoundingClientRect()
  const r = el.getBoundingClientRect()
  if (r.left < s.left) strip.scrollBy({ left: r.left - s.left - 16 })
  else if (r.right > s.right) strip.scrollBy({ left: r.right - s.right + 16 })
}
