import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Ellipsis, MessagesSquare, PanelLeftClose, Pencil, Search, SquarePen, Trash2, X } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../../services/api'
import { errorText } from '../../services/errors'
import { useI18n } from '../../i18n'
import EmptyState from '../EmptyState'
import LoadError from '../LoadError'
import { ConfirmDialog, useDebounced } from '../hiringCommon'
import { CHATS, chatPath, refreshChats } from './common'
import { keepTabInside } from './focus'

/* 51: the person's saved chats. A card beside the chat from lg up ("rail"), a dialog from the side below that ("drawer").
 *   GET /api/llm/conversations?q&limit&offset   PATCH /{id} {title}   DELETE /{id} */

const PAGE = 30
const DAY = 86_400_000
const GROUPS = ['today', 'yesterday', 'last7', 'earlier']
const RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40'
// shown on hover and keyboard focus; always on touch screens
const REVEAL = 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus:opacity-100 [@media(hover:none)]:opacity-100'
const MENU_ROW = 'flex w-full min-h-10 items-center gap-2.5 rounded-lg px-3 text-start text-sm focus-visible:outline-none'

// Every cached list (each search keeps its own): its pages changed in place
const editChats = (qc, change) =>
  qc.setQueriesData({ queryKey: CHATS }, (d) => (d?.pages ? { ...d, pages: d.pages.map(change) } : d))

function groupOf(iso, dayStart) {
  const at = new Date(iso).getTime()
  if (Number.isNaN(at)) return 'earlier'
  if (at >= dayStart) return 'today'
  if (at >= dayStart - DAY) return 'yesterday'
  if (at >= dayStart - 7 * DAY) return 'last7'
  return 'earlier'
}

/* Rename and Delete for one chat, opened from its More button. */
function RowMenu({ t, title, anchor, onClose, onRename, onDelete }) {
  const ref = useRef(null)
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    ref.current?.querySelector('[role="menuitem"]')?.focus()
    const away = (e) => { if (!ref.current?.contains(e.target) && !anchor.current?.contains(e.target)) close.current(false) }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [anchor])
  // Near the bottom the list itself scrolls to show the menu (scrollIntoView would move the window too)
  useLayoutEffect(() => {
    const list = ref.current?.closest('[data-scroll]')
    if (!list) return
    const over = ref.current.getBoundingClientRect().bottom - list.getBoundingClientRect().bottom
    if (over > 0) list.scrollTop += over + 8
  }, [])
  const keys = (e) => {
    const items = [...ref.current.querySelectorAll('[role="menuitem"]')]
    const at = items.indexOf(document.activeElement)
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onClose(true) }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      items[(at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus()
    } else if (e.key === 'Tab') onClose(false)
  }
  return (
    <div ref={ref} role="menu" aria-label={title} onKeyDown={keys} data-testid="ai-history-menu"
      className="absolute end-1 top-full z-10 mt-1 w-44 rounded-xl border border-slate-200 bg-white p-1.5 shadow-pop">
      <button type="button" role="menuitem" onClick={onRename} data-testid="ai-history-rename"
        className={`${MENU_ROW} text-slate-700 hover:bg-slate-100 hover:text-slate-900 focus-visible:bg-slate-100`}>
        <Pencil size={15} className="text-slate-500" aria-hidden="true" /> {t('ai.rename')}
      </button>
      <button type="button" role="menuitem" onClick={onDelete} data-testid="ai-history-delete"
        className={`${MENU_ROW} text-rose-700 hover:bg-rose-50 focus-visible:bg-rose-50`}>
        <Trash2 size={15} aria-hidden="true" /> {t('ai.delete')}
      </button>
    </div>
  )
}

/* The title typed in the row: Enter (or leaving the box) saves, Esc cancels. */
function RenameBox({ chat, label, onSave, onCancel }) {
  const [value, setValue] = useState(chat.title || '')
  const input = useRef(null)
  const done = useRef(false)
  useEffect(() => { input.current?.focus(); input.current?.select() }, [])
  const finish = (keep, refocus) => {
    if (done.current) return
    done.current = true
    const title = value.replace(/\s+/g, ' ').trim()
    if (keep && title && title !== chat.title) onSave(title, refocus)
    else onCancel(refocus)
  }
  return (
    <form className="w-full p-0.5" noValidate onSubmit={(e) => { e.preventDefault(); finish(true, true) }}>
      <input ref={input} className="input !py-1.5" value={value} maxLength={120} aria-label={label} dir="auto"
        data-testid="ai-history-title" onChange={(e) => setValue(e.target.value)} onBlur={() => finish(true, false)}
        onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(false, true) } }} />
    </form>
  )
}

function ChatRow({ chat, active, open, editing, t, onPick, onMenu, onEdit, onTitle, onCancel, onDelete }) {
  const more = useRef(null)
  const title = chat.title || t('ai.newChat')
  if (editing) {
    return (
      <li className="flex min-h-10 items-center" data-testid="ai-history-item" data-id={chat.id}>
        <RenameBox chat={chat} label={t('ai.renameLabel')} onSave={onTitle} onCancel={onCancel} />
      </li>
    )
  }
  return (
    <li className="group relative" data-testid="ai-history-item" data-id={chat.id}>
      <Link to={chatPath(chat.id)} onClick={onPick} aria-current={active ? 'page' : undefined} title={title}
        className={`flex min-h-10 items-center rounded-lg ps-3 pe-11 text-sm transition-colors ${RING} ${
          active ? 'bg-brand-50 font-medium text-brand-700' : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900'}`}>
        <span id={`ai-chat-${chat.id}`} className="truncate" dir="auto">{title}</span>
      </Link>
      {/* the title describes it: a label never carries the person's own words */}
      <button ref={more} type="button" aria-haspopup="menu" aria-expanded={open} aria-label={t('ai.more')} aria-describedby={`ai-chat-${chat.id}`}
        data-testid="ai-history-more" onClick={() => onMenu(!open)}
        className={`absolute end-0.5 top-0.5 inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-500 hover:bg-slate-200 hover:text-slate-900 ${RING} ${open || active ? '' : REVEAL}`}>
        <Ellipsis size={16} aria-hidden="true" />
      </button>
      {open && (
        <RowMenu t={t} title={title} anchor={more}
          onClose={(refocus) => { onMenu(false); if (refocus) more.current?.focus() }}
          onRename={onEdit}
          onDelete={() => { more.current?.focus(); onDelete() }} />
      )}
    </li>
  )
}

export default function ChatHistory({ mode = 'rail', activeId, autoFocus = false, onNew, onPick, onClose, onDeleted }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const drawer = mode === 'drawer'
  const [q, setQ] = useState('')
  const words = useDebounced(q.trim())
  const [menu, setMenu] = useState(null)             // the chat whose More menu is open
  const [renaming, setRenaming] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const panel = useRef(null)
  const box = useRef(null)
  const shut = useRef(null)
  const fresh = useRef(null)

  const list = useInfiniteQuery({
    queryKey: ['ai-chats', words],
    queryFn: ({ pageParam, signal }) => api.get('/api/llm/conversations', {
      params: { ...(words ? { q: words } : {}), limit: PAGE, offset: pageParam }, signal,
    }).then((r) => r.data),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const got = pages.reduce((n, p) => n + (p.items?.length || 0), 0)
      return last.items?.length && got < (last.total || 0) ? got : undefined
    },
    placeholderData: (prev) => prev,
    staleTime: 15_000,
  })
  const rows = list.data?.pages.flatMap((p) => p.items || []) || []
  const now = new Date()
  const dayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const groups = GROUPS.map((name) => [name, rows.filter((c) => groupOf(c.updated_at, dayStart) === name)]).filter(([, items]) => items.length)

  const focusRow = (id) => requestAnimationFrame(() => {
    [...(box.current?.querySelectorAll('[data-testid="ai-history-item"]') || [])].find((el) => el.dataset.id === id)?.querySelector('a')?.focus()
  })

  const rename = useMutation({
    mutationFn: ({ id, title }) => api.patch(`/api/llm/conversations/${id}`, { title }).then((r) => r.data),
    onMutate: ({ id, title }) => {
      const before = qc.getQueriesData({ queryKey: CHATS })
      editChats(qc, (p) => ({ ...p, items: (p.items || []).map((c) => (c.id === id ? { ...c, title } : c)) }))
      return { before }
    },
    onError: (e, _v, ctx) => {
      for (const [key, data] of ctx?.before || []) qc.setQueryData(key, data)
      toast.error(errorText(e, t('ai.renameFailed')))
    },
    onSettled: () => refreshChats(qc),
  })

  const remove = useMutation({
    // already gone is what was asked for
    mutationFn: (id) => api.delete(`/api/llm/conversations/${id}`).catch((e) => { if (e?.response?.status !== 404) throw e }),
    onSuccess: (_d, id) => {
      editChats(qc, (p) => ({ ...p, items: (p.items || []).filter((c) => c.id !== id), total: Math.max(0, (p.total || 0) - 1) }))
      setDeleting(null)
      toast.success(t('ai.deleted'))
      onDeleted?.(id)
      requestAnimationFrame(() => fresh.current?.focus())
    },
    onError: (e) => toast.error(errorText(e, t('ai.deleteFailed'))),
    onSettled: () => refreshChats(qc),
  })

  // The drawer is a dialog: focus goes in and comes back, Tab stays inside, Esc closes
  const closeFn = useRef(onClose)
  closeFn.current = onClose
  const paused = useRef(false)
  paused.current = !!deleting                        // the confirm dialog on top has the keys
  useEffect(() => {
    if (!drawer) { if (autoFocus) shut.current?.focus(); return undefined }
    const before = document.activeElement
    shut.current?.focus()
    const onKey = (e) => {
      if (paused.current) return
      if (e.key === 'Escape') { if (!e.defaultPrevented) closeFn.current?.(); return }
      keepTabInside(e, panel.current)
    }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); before?.focus?.() }
  }, [drawer]) // eslint-disable-line react-hooks/exhaustive-deps

  const content = (
    <>
      <div className="flex shrink-0 items-center justify-between gap-2 pe-2 ps-4 pt-2">
        <h2 id="ai-chats-title" className="text-sm font-semibold text-slate-900">{t('ai.chats')}</h2>
        <button ref={shut} type="button" onClick={onClose} data-testid="ai-history-close"
          aria-label={t(drawer ? 'ai.close' : 'ai.hideChats')} title={t(drawer ? 'ai.close' : 'ai.hideChats')}
          className={`inline-flex h-10 w-10 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-900 ${RING}`}>
          {drawer ? <X size={18} aria-hidden="true" /> : <PanelLeftClose size={17} className="rtl:-scale-x-100" aria-hidden="true" />}
        </button>
      </div>
      <div className="shrink-0 space-y-2 px-3 pb-2 pt-1">
        <button ref={fresh} type="button" onClick={onNew} className="btn-secondary w-full" data-testid="ai-new-chat">
          <SquarePen size={15} aria-hidden="true" /> {t('ai.newChat')}
        </button>
        <div className="relative">
          <Search size={15} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
          <input type="search" className="input ps-9" value={q} maxLength={100} onChange={(e) => setQ(e.target.value)}
            placeholder={t('ai.searchChats')} aria-label={t('ai.searchChats')} data-testid="ai-history-search" />
        </div>
      </div>
      {/* relative: what is positioned inside (the row menu) stays in this list */}
      <div ref={box} data-scroll aria-busy={list.isLoading}
        className={`relative min-h-0 flex-1 overflow-y-auto overscroll-contain scroll-thin px-2 pb-3 ${list.isPlaceholderData ? 'opacity-60' : ''}`}>
        {list.isLoading ? (
          <div className="space-y-2.5 px-3 pt-4" aria-hidden="true" data-testid="ai-history-loading">
            {[72, 54, 80, 62, 46, 68].map((w) => (
              <div key={w} className="h-4 animate-pulse rounded bg-slate-100 motion-reduce:animate-none" style={{ width: `${w}%` }} />
            ))}
          </div>
        ) : list.isError && !rows.length ? (
          <div className="px-1 pt-2">
            <LoadError error={list.error} onRetry={list.refetch} retrying={list.isFetching} compact
              fallback={t('ai.chatsError')} testId="ai-history-error" />
          </div>
        ) : !rows.length ? (
          words
            ? <EmptyState compact icon={Search} title={t('ai.noMatch')} text={t('ai.noMatchText')} testid="ai-history-empty" />
            : <EmptyState compact icon={MessagesSquare} title={t('ai.noChats')} text={t('ai.noChatsText')} testid="ai-history-empty" />
        ) : (
          <>
            {groups.map(([name, items]) => (
              <div key={name} role="group" aria-labelledby={`ai-chats-${name}`}>
                <h3 id={`ai-chats-${name}`} className="px-3 pb-1 pt-3 text-[11px] font-semibold text-slate-500">{t(`ai.${name}`)}</h3>
                <ul className="space-y-0.5">
                  {items.map((c) => (
                    <ChatRow key={c.id} chat={c} t={t} active={c.id === activeId} open={menu === c.id} editing={renaming === c.id}
                      onPick={onPick}
                      onMenu={(open) => setMenu(open ? c.id : null)}
                      onEdit={() => { setMenu(null); setRenaming(c.id) }}
                      onTitle={(title, refocus) => { setRenaming(null); rename.mutate({ id: c.id, title }); if (refocus) focusRow(c.id) }}
                      onCancel={(refocus) => { setRenaming(null); if (refocus) focusRow(c.id) }}
                      onDelete={() => { setMenu(null); setDeleting(c) }} />
                  ))}
                </ul>
              </div>
            ))}
            {list.hasNextPage && (
              <button type="button" className="btn-secondary mt-3 w-full text-xs" onClick={() => list.fetchNextPage()}
                disabled={list.isFetchingNextPage} data-testid="ai-history-more-chats">
                {t('ai.showMore')}
              </button>
            )}
          </>
        )}
      </div>
    </>
  )

  const confirm = deleting && (
    <ConfirmDialog title={t('ai.deleteTitle')} confirmLabel={t('ai.delete')} danger busy={remove.isPending} testid="ai-delete"
      onConfirm={() => remove.mutate(deleting.id)} onClose={() => setDeleting(null)}>
      <p className="[overflow-wrap:anywhere]">{t('ai.deleteText', { title: deleting.title || t('ai.newChat') })}</p>
    </ConfirmDialog>
  )

  if (drawer) {
    return (
      <div className="fixed inset-0 z-50 flex">
        <div className="absolute inset-0 bg-slate-900/40 backdrop-blur-[2px]" aria-hidden="true" onMouseDown={onClose} data-testid="ai-history-backdrop" />
        <div ref={panel} role="dialog" aria-modal="true" aria-labelledby="ai-chats-title" data-testid="ai-history"
          className="relative flex h-full w-[min(20rem,calc(100vw-3rem))] flex-col bg-white pb-[env(safe-area-inset-bottom)] shadow-pop">
          {content}
        </div>
        {confirm}
      </div>
    )
  }
  return (
    <>
      <nav aria-labelledby="ai-chats-title" data-testid="ai-history" className="card flex min-h-0 w-64 shrink-0 flex-col overflow-hidden">
        {content}
      </nav>
      {confirm}
    </>
  )
}
