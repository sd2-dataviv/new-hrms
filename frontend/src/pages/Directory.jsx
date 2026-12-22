import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useInfiniteQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { Contact, Search, Phone, Mail, GitFork, UserCog, ChevronDown, Loader2, ImageOff } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { Avatar } from '../components/profileCommon'
import EmptyState from '../components/EmptyState'
import { useAuth } from '../context/AuthContext'
import { errorText } from '../services/errors'

/* Phase 14 F: the people directory (everyone). Name, job, department and manager; a phone only when the
 * person allows it (My profile), HR sees every phone. Active people only. */

const PAGE_SIZE = 60

// HR takes down a wrong profile photo (the person is told and may set another)
function RemovePhoto({ p }) {
  const qc = useQueryClient()
  const go = useMutation({
    mutationFn: () => api.delete(`/api/profile/photo/${p.id}`),
    onSuccess: () => { toast.success(`Photo of ${p.name} removed. They are told.`); qc.invalidateQueries({ queryKey: ['directory'] }); qc.invalidateQueries({ queryKey: ['org-chart'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not remove the photo')),
  })
  return (
    <button type="button" className="inline-flex items-center gap-1.5 text-xs text-red-700 hover:underline min-h-11 sm:min-h-0 self-start"
      onClick={() => go.mutate()} disabled={go.isPending} data-testid={`dir-photo-remove-${p.id}`} aria-label={`Remove the photo of ${p.name}`}>
      {go.isPending ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <ImageOff size={13} aria-hidden="true" />} Remove Photo
    </button>
  )
}

export default function Directory() {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [dept, setDept] = useState('')
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 250); return () => clearTimeout(t) }, [text])
  // Stage 4: a page at a time from the server (search and filter there too), "Load more" for the next
  const res = useInfiniteQuery({
    queryKey: ['directory', 'paged', q, dept],
    queryFn: ({ pageParam }) => api.get('/api/directory', {
      params: { q: q || undefined, department: dept || undefined, page: pageParam, page_size: PAGE_SIZE },
    }).then((r) => r.data),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.has_more ? last.page + 1 : undefined),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })
  const [departments, setDepartments] = useState([])
  const firstPage = res.data?.pages?.[0]
  useEffect(() => { if (firstPage?.departments) setDepartments(firstPage.departments) }, [firstPage])   // every active department
  const rows = res.data ? res.data.pages.flatMap((p) => p.items) : undefined
  const total = firstPage?.total ?? 0
  const loading = res.isLoading
  const error = res
  return (
    <div className="space-y-4 max-w-5xl" data-testid="directory-page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="page-title flex items-center gap-2"><Contact size={22} className="text-brand-600" aria-hidden="true" /> Directory</h1>
          <p className="text-sm text-slate-500 mt-0.5">Find a colleague. A phone shows only if they chose to share it.</p>
        </div>
        <div className="flex flex-wrap gap-2 text-sm">
          <Link to="/org-chart" className="btn-secondary min-h-11 sm:min-h-0"><GitFork size={15} aria-hidden="true" /> Org Chart</Link>
          <Link to="/my-profile" className="btn-secondary min-h-11 sm:min-h-0"><UserCog size={15} aria-hidden="true" /> My Profile</Link>
        </div>
      </div>
      <div className="flex flex-col sm:flex-row gap-2">
        <div className="relative flex-1">
          <label htmlFor="dir-q" className="sr-only">Search by name, job, department or site</label>
          <Search size={16} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" aria-hidden="true" />
          <input id="dir-q" type="search" className="input ps-9 min-h-11 sm:min-h-0" placeholder="Search by name, job, department or site" value={text}
            onChange={(e) => setText(e.target.value)} data-testid="dir-q" />
        </div>
        <label htmlFor="dir-dept" className="sr-only">Department</label>
        <select id="dir-dept" className="input sm:w-56 min-h-11 sm:min-h-0" value={dept} onChange={(e) => setDept(e.target.value)} data-testid="dir-dept">
          <option value="">All Departments</option>
          {departments.map((d) => <option key={d} value={d}>{d}</option>)}
        </select>
      </div>
      {loading ? <LoadingSpinner /> : error.isError ? (
        <LoadError error={error.error} onRetry={error.refetch} retrying={error.isFetching} fallback="Could not load the directory" testId="dir-load-error" />
      ) : !rows?.length ? (
        <div className="card"><EmptyState icon={Search} title="No One Found" testid="dir-empty"
          text={q || dept ? 'Try part of the name, or another department.' : 'Nobody is in the directory yet.'}
          action={q || dept ? <button type="button" className="btn-secondary" onClick={() => { setText(''); setQ(''); setDept('') }}>Clear the Search</button> : null} /></div>
      ) : (
        <>
          <p className="text-sm text-slate-600" data-testid="dir-count" aria-live="polite">{total === 1 ? '1 person' : `${total.toLocaleString()} people`}</p>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="dir-list">
            {rows.map((p) => (
              <li key={p.id} className="card p-4 flex gap-3 min-w-0" data-testid={`dir-card-${p.id}`}>
                <Avatar name={p.name} id={p.id} photo={p.photo} />
                <div className="min-w-0 flex-1 space-y-0.5">
                  <p className="font-semibold text-slate-900 [overflow-wrap:anywhere]">{p.name}</p>
                  <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">{[p.designation, p.department].filter(Boolean).join(' · ') || '—'}</p>
                  {p.site && <p className="text-xs text-slate-500 break-words">{p.site}</p>}
                  {p.manager && <p className="text-xs text-slate-500 break-words">Reports to {p.manager.name}</p>}
                  <div className="flex flex-col gap-1 pt-1 text-sm">
                    {p.phone && (
                      <a href={`tel:${p.phone}`} className="inline-flex items-center gap-1.5 text-brand-700 hover:underline min-h-11 sm:min-h-0" dir="ltr"
                        data-testid={`dir-phone-${p.id}`}>
                        <Phone size={14} aria-hidden="true" /> <span dir="ltr">{p.phone}</span>
                      </a>
                    )}
                    {p.email && (
                      <a href={`mailto:${p.email}`} className="inline-flex items-center gap-1.5 text-brand-700 hover:underline min-w-0 min-h-11 sm:min-h-0" dir="ltr" title={p.email}>
                        <Mail size={14} className="shrink-0" aria-hidden="true" /> <span className="min-w-0 [overflow-wrap:anywhere]">{p.email}</span>
                      </a>
                    )}
                    {hr && p.photo && p.id !== user?.id && <RemovePhoto p={p} />}
                  </div>
                </div>
              </li>
            ))}
          </ul>
          {res.hasNextPage && (
            <div className="flex flex-col items-center gap-1 pt-1">
              <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => res.fetchNextPage()}
                disabled={res.isFetchingNextPage} data-testid="dir-more">
                {res.isFetchingNextPage ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />} Load More
              </button>
              <p className="text-xs text-slate-500">Showing {rows.length.toLocaleString()} of {total.toLocaleString()}</p>
            </div>
          )}
        </>
      )}
    </div>
  )
}
