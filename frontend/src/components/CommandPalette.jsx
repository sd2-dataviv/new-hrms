import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Search, Loader2, User, MapPin, CalendarClock, Factory, CornerDownLeft, UserPlus } from 'lucide-react'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { errorText } from '../services/errors'
import { visiblePages, navLabel, useMenuShown } from './Sidebar'

/* Phase 10 B: Ctrl K (Cmd K on a Mac) or the header's Search button.
 * Pages (the menu this person has), People and Places (sites, shifts, lines) from /api/search.
 * Up / Down move, Enter opens, Esc closes. */

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '')
const PLACE_ICON = { site: MapPin, shift: CalendarClock, line: Factory, joiner: UserPlus }
const PLACE_LABEL = { site: 'Site', shift: 'Shift', line: 'Production line', joiner: 'Joiner' }

function useDebounced(value, ms) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

function Palette({ onClose }) {
  const navigate = useNavigate()
  const { can, user } = useAuth()
  const { plan, shown } = useMenuShown(user)   // 34 D: the plan's modules; My Cases, Group HR pages
  const { t } = useI18n()
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const inputRef = useRef(null)
  const listRef = useRef(null)
  const term = q.trim()
  const debounced = useDebounced(term, 250)

  useEffect(() => { inputRef.current?.focus() }, [])
  // Esc closes even when the focus left the input (a click on the box's padding)
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape' && !e.defaultPrevented) onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const pages = useMemo(() => {
    const all = visiblePages(can, plan, shown).map((i) => ({ ...i, name: navLabel(t, i) }))
    const s = term.toLowerCase()
    return s ? all.filter((p) => p.name.toLowerCase().includes(s) || p.label.toLowerCase().includes(s)) : all
  }, [can, plan, shown.cases, shown.ai, t, term])   // eslint-disable-line react-hooks/exhaustive-deps

  const { data, isFetching, isError, error } = useQuery({
    queryKey: ['search', debounced],
    queryFn: ({ signal }) => api.get('/api/search', { params: { q: debounced }, signal }).then((r) => r.data),
    enabled: debounced.length >= 2,
    staleTime: 30_000,
  })
  const ready = debounced.length >= 2 && debounced === term
  const people = ready ? data?.employees || [] : []
  const places = ready ? data?.places || [] : []

  // One flat list for the keyboard; sections only group it on screen
  const results = useMemo(() => [
    ...pages.map((p) => ({ id: `page-${p.to}`, section: 'Pages', to: p.to, title: p.name, sub: t(`nav.group.${p.group}`), icon: p.icon })),
    ...people.map((e) => ({ id: `person-${e.id}`, section: 'People', to: e.link || null, title: e.name,
      code: e.employee_code, sub: [e.designation, e.department].filter(Boolean).join(' · '), icon: User })),
    ...places.map((p) => ({ id: `place-${p.kind}-${p.id}`, section: 'Places', to: p.link || null, title: p.name,
      sub: PLACE_LABEL[p.kind] || p.kind, icon: PLACE_ICON[p.kind] || MapPin })),
  ], [pages, people, places, t])

  useEffect(() => { setActive(0) }, [term, people.length, places.length])
  useEffect(() => {
    listRef.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView?.({ block: 'nearest' })
  }, [active])

  const open = (r) => {
    if (!r?.to) return
    onClose()
    navigate(r.to)
  }

  const onKeyDown = (e) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onClose() }
    else if (e.key === 'ArrowDown') { e.preventDefault(); if (results.length) setActive((a) => (a + 1) % results.length) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); if (results.length) setActive((a) => (a - 1 + results.length) % results.length) }
    else if (e.key === 'Enter') { e.preventDefault(); open(results[active]) }
    else if (e.key === 'Tab') e.preventDefault()          // focus stays in the box
  }

  let index = -1
  const section = (name) => {
    const rows = results.filter((r) => r.section === name)
    if (!rows.length) return null
    return (
      <div role="group" aria-labelledby={`cp-head-${name}`} key={name}>
        <p id={`cp-head-${name}`} className="px-4 pt-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">{name}</p>
        {rows.map((r) => {
          index += 1
          const i = index
          const Icon = r.icon
          const on = i === active
          return (
            <div key={r.id} id={`cp-opt-${i}`} role="option" aria-selected={on} aria-disabled={!r.to || undefined}
              data-testid="cp-item" data-index={i} data-to={r.to || ''}
              onMouseMove={() => setActive(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => open(r)}
              className={`mx-2 flex items-center gap-3 rounded-lg px-3 py-2 text-sm ${r.to ? 'cursor-pointer' : 'cursor-default opacity-70'} ${on ? 'bg-brand-50 text-brand-900' : 'text-slate-700'}`}>
              {Icon && <Icon size={16} className={on ? 'text-brand-600' : 'text-slate-400'} />}
              <span className="min-w-0 flex-1">
                <span className="font-medium">{r.title}</span>
                {r.code && <span className="ms-1.5 font-mono text-xs text-slate-400" dir="ltr">#{r.code}</span>}
                {r.sub && <span className="block truncate text-xs text-slate-500">{r.sub}</span>}
              </span>
              {on && r.to && <CornerDownLeft size={14} className="text-slate-400 rtl:-scale-x-100" aria-hidden="true" />}
            </div>
          )
        })}
      </div>
    )
  }

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-slate-900/40 backdrop-blur-[2px] px-4 pt-[12vh]"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label="Search" data-testid="command-palette" onKeyDown={onKeyDown}
        className="w-full max-w-xl overflow-hidden rounded-2xl bg-white shadow-pop ring-1 ring-slate-200">
        <div className="flex items-center gap-3 border-b border-slate-100 px-4">
          <Search size={18} className="text-slate-400 shrink-0" />
          <input ref={inputRef} value={q} onChange={(e) => setQ(e.target.value)}
            aria-label="Search people and pages" placeholder="Search people, pages, sites…"
            role="combobox" aria-expanded="true" aria-controls="cp-results" aria-autocomplete="list"
            aria-activedescendant={results.length ? `cp-opt-${active}` : undefined}
            className="h-12 flex-1 bg-transparent text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none" />
          {isFetching && <Loader2 size={16} className="animate-spin text-slate-400" aria-label="Searching" />}
          <kbd className="hidden sm:inline rounded border border-slate-200 px-1.5 py-0.5 text-[11px] text-slate-400">Esc</kbd>
        </div>
        <div id="cp-results" ref={listRef} role="listbox" aria-label="Results" className="max-h-[60vh] overflow-y-auto scroll-thin pb-2">
          {section('Pages')}
          {section('People')}
          {section('Places')}
          {term.length === 1 && <p className="px-4 pt-3 text-xs text-slate-400">Type at least 2 letters to search people and places.</p>}
          {isError && ready && <p className="px-4 pt-3 text-xs text-red-600" role="alert">{errorText(error, 'Search is not available right now')}</p>}
          {ready && !isFetching && !isError && results.length === 0 && (
            <p className="px-4 py-6 text-center text-sm text-slate-500" data-testid="cp-empty">Nothing found for “{term}”</p>
          )}
        </div>
        <div className="flex items-center gap-4 border-t border-slate-100 bg-slate-50/70 px-4 py-2 text-[11px] text-slate-400">
          <span>↑ ↓ to move</span><span>Enter to open</span><span>Esc to close</span>
        </div>
      </div>
    </div>
  )
}

export default function CommandPalette() {
  const [open, setOpen] = useState(false)
  const openRef = useRef(false)
  const lastFocus = useRef(null)

  const show = () => { lastFocus.current = document.activeElement; openRef.current = true; setOpen(true) }
  const close = () => {
    openRef.current = false
    setOpen(false)
    const el = lastFocus.current           // back to where they were
    if (el && typeof el.focus === 'function' && document.body.contains(el)) setTimeout(() => el.focus(), 0)
  }

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault()
        if (openRef.current) close()
        else show()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return (
    <>
      <button type="button" onClick={show} aria-label="Search" aria-keyshortcuts={isMac ? 'Meta+K' : 'Control+K'}
        data-testid="cp-open"
        className="inline-flex items-center justify-center gap-2 min-h-11 min-w-11 sm:min-h-0 sm:min-w-0 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm text-slate-500 hover:border-slate-300 hover:text-slate-700">
        <Search size={16} />
        <span className="hidden md:inline">Search</span>
        <kbd className="hidden md:inline rounded border border-slate-200 bg-slate-50 px-1.5 text-[11px] font-sans text-slate-600">{isMac ? '⌘ K' : 'Ctrl K'}</kbd>
      </button>
      {open && createPortal(<Palette onClose={close} />, document.body)}
    </>
  )
}
