import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { GitFork, ChevronRight, ChevronDown, Search, Contact, Crosshair } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { Avatar } from '../components/profileCommon'
import EmptyState from '../components/EmptyState'
import { useI18n } from '../i18n'

/* Phase 14 F: the org chart (everyone). Who reports to whom, as a tree you open level by level: it opens
 * at you (your managers above, your team below). Search jumps to anyone. Initials only, no photos. */

function useTree(people) {
  return useMemo(() => {
    const byId = new Map(people.map((p) => [p.id, p]))
    const kids = new Map()
    const roots = []
    for (const p of people) {
      if (p.manager_id && byId.has(p.manager_id) && p.manager_id !== p.id) {
        if (!kids.has(p.manager_id)) kids.set(p.manager_id, [])
        kids.get(p.manager_id).push(p)
      } else roots.push(p)
    }
    const byName = (a, b) => String(a.name).localeCompare(String(b.name))
    roots.sort(byName)
    for (const list of kids.values()) list.sort(byName)
    // the chain from the top down to someone (stops on a loop)
    const chain = (id) => {
      const out = []
      const seen = new Set()
      let p = byId.get(id)
      while (p && !seen.has(p.id)) { seen.add(p.id); out.unshift(p.id); p = byId.get(p.manager_id) }
      return out
    }
    // everyone under someone (for the "N people" count)
    const size = new Map()
    const count = (id, seen = new Set()) => {
      if (size.has(id)) return size.get(id)
      if (seen.has(id)) return 0
      seen.add(id)
      const n = (kids.get(id) || []).reduce((s, k) => s + 1 + count(k.id, seen), 0)
      size.set(id, n)
      return n
    }
    return { byId, kids, roots, chain, count }
  }, [people])
}

function Node({ p, tree, open, toggle, me, focus, depth }) {
  const { t } = useI18n()
  const children = tree.kids.get(p.id) || []
  const isOpen = open.has(p.id)
  const team = tree.count(p.id)
  return (
    <li>
      <div className={`flex items-center gap-2 rounded-lg p-2 ${p.id === focus ? 'bg-brand-50 ring-1 ring-brand-200' : ''}`}
        style={{ paddingInlineStart: `${Math.min(depth, 8) * 16 + 8}px` }} data-testid={`oc-node-${p.id}`}>
        {children.length ? (
          <button type="button" onClick={() => toggle(p.id)} aria-expanded={isOpen}
            aria-label={t(isOpen ? 'org.hide_team' : 'org.show_team', { n: children.length, name: p.name })}
            className="h-11 w-11 sm:h-7 sm:w-7 shrink-0 inline-flex items-center justify-center rounded-md hover:bg-slate-100 text-slate-500"
            data-testid={`oc-toggle-${p.id}`}>
            {isOpen ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} className="rtl:rotate-180" aria-hidden="true" />}
          </button>
        ) : <span className="h-11 w-11 sm:h-7 sm:w-7 shrink-0" aria-hidden="true" />}
        <Avatar name={p.name} id={p.id} photo={p.photo} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-slate-900 [overflow-wrap:anywhere]">
            {p.name}{p.id === me && <span className="ms-1.5 text-[11px] font-semibold text-brand-700">{t('org.you')}</span>}
          </p>
          <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">
            {[p.designation, p.department].filter(Boolean).join(' · ')}
            {team > 0 && <span> · {t('org.direct', { n: children.length })}{team > children.length ? `, ${t('org.in_all', { n: team })}` : ''}</span>}
          </p>
        </div>
      </div>
      {isOpen && children.length > 0 && (
        <ul>{children.map((k) => <Node key={k.id} p={k} tree={tree} open={open} toggle={toggle} me={me} focus={focus} depth={depth + 1} />)}</ul>
      )}
    </li>
  )
}

function Chart({ data }) {
  const { t } = useI18n()
  const tree = useTree(data.people)
  const [open, setOpen] = useState(() => new Set(tree.chain(data.me)))    // my managers, and my team
  const [focus, setFocus] = useState(data.me)
  const [text, setText] = useState('')
  const toggle = (id) => setOpen((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const jump = (id) => {
    const c = tree.chain(id)
    setOpen((s) => new Set([...s, ...c.slice(0, -1)]))
    setFocus(id)
    setText('')
    setTimeout(() => document.querySelector(`[data-testid="oc-node-${id}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 50)
  }
  const needle = text.trim().toLowerCase()
  const hits = needle ? data.people.filter((p) => `${p.name} ${p.designation || ''} ${p.department || ''}`.toLowerCase().includes(needle)).slice(0, 8) : []
  return (
    <div className="space-y-3">
      <div className="flex flex-col sm:flex-row gap-2">
        <div className="relative flex-1">
          <label htmlFor="oc-q" className="sr-only">{t('org.find')}</label>
          <Search size={16} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
          <input id="oc-q" type="search" className="input ps-9 min-h-11 sm:min-h-0" placeholder={t('org.find_ph')} value={text}
            onChange={(e) => setText(e.target.value)} data-testid="oc-q" autoComplete="off" />
          {hits.length > 0 && (
            <ul className="absolute z-10 mt-1 w-full card p-1 shadow-lg" data-testid="oc-hits">
              {hits.map((p) => (
                <li key={p.id}>
                  <button type="button" className="w-full text-start rounded-md px-3 py-2 min-h-11 sm:min-h-0 hover:bg-slate-50 text-sm truncate" onClick={() => jump(p.id)}
                    data-testid={`oc-hit-${p.id}`} title={p.name}>
                    <span className="font-medium">{p.name}</span>
                    <span className="text-slate-500">{p.designation ? ` · ${p.designation}` : ''}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {needle && !hits.length && <p className="mt-1 text-xs text-slate-500" role="status">{t('org.no_hit')}</p>}
        </div>
        <button type="button" className="btn-secondary min-h-11 sm:min-h-0 justify-center" onClick={() => jump(data.me)} data-testid="oc-me">
          <Crosshair size={15} aria-hidden="true" /> {t('org.show_me')}
        </button>
      </div>
      <p className="text-xs text-slate-500" data-testid="oc-count">{t('org.count', { n: data.people.length, top: tree.roots.length })}</p>
      {tree.roots.length ? (
        <ul className="card p-2 overflow-x-auto" data-testid="oc-tree" aria-label={t('org.aria')}>
          {tree.roots.map((p) => <Node key={p.id} p={p} tree={tree} open={open} toggle={toggle} me={data.me} focus={focus} depth={0} />)}
        </ul>
      ) : <div className="card"><EmptyState icon={GitFork} title={t('org.empty_title')} text={t('org.empty_text')} /></div>}
    </div>
  )
}

export default function OrgChart() {
  const { t } = useI18n()
  const q = useQuery({ queryKey: ['org-chart'], queryFn: () => api.get('/api/org-chart').then((r) => r.data), staleTime: 60_000 })
  return (
    <div className="space-y-4 max-w-4xl" data-testid="orgchart-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><GitFork size={22} className="text-brand-600" aria-hidden="true" /> {t('nav.org-chart')}</h1>
          <p className="text-sm text-slate-500 mt-0.5">{t('org.subtitle')}</p>
        </div>
        <Link to="/directory" className="btn-secondary min-h-11 sm:min-h-0"><Contact size={15} aria-hidden="true" /> {t('nav.directory')}</Link>
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? (
        <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback={t('org.load_error')} testId="oc-load-error" />
      ) : <Chart data={q.data} />}
    </div>
  )
}
