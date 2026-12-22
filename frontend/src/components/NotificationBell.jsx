import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Bell, CalendarDays, ClipboardList, FileText, MapPin, Megaphone, Wallet } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { useI18n } from '../i18n'

const categoryIcon = {
  leave: CalendarDays,
  task: ClipboardList,
  document: FileText,
  payroll: Wallet,
  announcement: Megaphone,
  attendance: MapPin,
  general: Bell,
}

function timeAgo(iso, t) {
  if (!iso) return ''
  const secs = Math.floor((Date.now() - new Date(iso + 'Z').getTime()) / 1000)
  if (secs < 60) return t('bell.just_now')
  if (secs < 3600) return t('bell.min_ago', { n: Math.floor(secs / 60) })
  if (secs < 86400) return t('bell.hr_ago', { n: Math.floor(secs / 3600) })
  return t('bell.day_ago', { n: Math.floor(secs / 86400) })
}

export default function NotificationBell() {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const panelRef = useRef(null)
  const navigate = useNavigate()
  const qc = useQueryClient()

  // The badge polls the cheap count endpoint; the full feed is only fetched
  // when the panel is actually opened.
  const { data: countData } = useQuery({
    queryKey: ['notif-count'],
    queryFn: async () => (await api.get('/api/notifications/me/unread-count')).data,
    refetchInterval: 60000,
  })

  const { data: feed } = useQuery({
    queryKey: ['notif-feed'],
    queryFn: async () => (await api.get('/api/notifications/me?limit=15')).data,
    enabled: open,
  })

  // Round 3 tester: "Mark all read" looked dead until the server answered (a second click "worked").
  // The list and the badge change at once; on an error they come back and say so.
  const optimistic = (readOne) => async () => {
    await Promise.all([qc.cancelQueries({ queryKey: ['notif-count'] }), qc.cancelQueries({ queryKey: ['notif-feed'] })])
    const before = { count: qc.getQueryData(['notif-count']), feed: qc.getQueryData(['notif-feed']) }
    const hit = (n) => !n.is_read && (readOne == null || n.id === readOne)
    const gone = (before.feed?.notifications || []).filter(hit).length
    qc.setQueryData(['notif-feed'], (f) => f && { ...f, notifications: f.notifications.map((n) => (hit(n) ? { ...n, is_read: true } : n)) })
    qc.setQueryData(['notif-count'], (c) => c && { ...c, unread_count: readOne == null ? 0 : Math.max(0, c.unread_count - (gone || 1)) })
    return before
  }
  const settle = {
    onError: (e, _v, before) => {
      if (before) { qc.setQueryData(['notif-count'], before.count); qc.setQueryData(['notif-feed'], before.feed) }
      toast.error(errorText(e, t('common.error')))
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ['notif-count'] })
      qc.invalidateQueries({ queryKey: ['notif-feed'] })
    },
  }

  const markRead = useMutation({
    mutationFn: (id) => api.post(`/api/notifications/me/${id}/read`),
    onMutate: (id) => optimistic(id)(),
    ...settle,
  })

  const markAll = useMutation({
    mutationFn: () => api.post('/api/notifications/me/read-all'),
    onMutate: optimistic(null),
    ...settle,
  })

  // Close on outside click.
  useEffect(() => {
    if (!open) return
    const onClick = (e) => {
      if (panelRef.current && !panelRef.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [open])

  const unread = countData?.unread_count ?? 0

  // Go-live Stage 3: only a plain in-app path ("//host" and "/\host" open other sites)
  const safePath = (p) => typeof p === 'string' && p.startsWith('/') && !p.startsWith('//') && !/[\\\r\n\t]/.test(p)

  const openItem = (n) => {
    if (!n.is_read) markRead.mutate(n.id)
    if (safePath(n.link)) {
      setOpen(false)
      navigate(n.link)
    }
  }

  return (
    <div className="relative" ref={panelRef}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="relative p-2 rounded-lg text-slate-600 hover:bg-slate-100 transition-colors after:absolute after:-inset-1 after:content-['']"
        aria-label={unread ? t('bell.aria_unread', { n: unread }) : t('bell.aria')}
      >
        <Bell size={20} aria-hidden="true" />
        {unread > 0 && (
          <span dir="ltr" className="absolute -top-0.5 -end-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-rose-600 text-white text-[11px] font-medium flex items-center justify-center">
            {unread > 9 ? '9+' : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute end-0 mt-2 w-96 max-w-[90vw] card shadow-lg z-50 overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 border-b border-slate-100">
            <h3 className="text-sm font-semibold text-slate-800">{t('bell.title')}</h3>
            {unread > 0 && (
              <button
                type="button"
                onClick={() => markAll.mutate()}
                disabled={markAll.isPending}
                className="text-xs text-brand-600 hover:text-brand-700 font-medium disabled:opacity-60"
                data-testid="bell-mark-all"
              >
                {t('bell.mark_all')}
              </button>
            )}
          </div>

          <div className="relative max-h-96 overflow-y-auto">
            {!feed ? (
              <p className="px-4 py-6 text-sm text-slate-400 text-center">{t('common.loading')}</p>
            ) : feed.notifications.length === 0 ? (
              <p className="px-4 py-6 text-sm text-slate-400 text-center">{t('bell.empty')}</p>
            ) : (
              feed.notifications.map((n) => {
                const Icon = categoryIcon[n.category] || Bell
                return (
                  <button
                    key={n.id}
                    onClick={() => openItem(n)}
                    className={`w-full text-start flex gap-3 px-4 py-3 border-b border-slate-50 hover:bg-slate-50 transition-colors ${
                      n.is_read ? '' : 'bg-brand-50/40'
                    }`}
                  >
                    <div className={`mt-0.5 shrink-0 ${n.is_read ? 'text-slate-400' : 'text-brand-600'}`}>
                      <Icon size={16} />
                    </div>
                    <div className="min-w-0">
                      <p className={`text-sm truncate ${n.is_read ? 'text-slate-600' : 'text-slate-900 font-medium'}`}>
                        {n.title}
                      </p>
                      {n.message && <p className="text-xs text-slate-500 mt-0.5 line-clamp-2">{n.message}</p>}
                      <p className="text-[11px] text-slate-400 mt-1">{timeAgo(n.created_at, t)}</p>
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </div>
      )}
    </div>
  )
}
