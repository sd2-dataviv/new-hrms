import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Download, ExternalLink, FileCheck2, Link2, Loader2, Plus, RefreshCw, Unlink, Upload, UserCheck } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from './LoadingSpinner'
import LoadError from './LoadError'
import EmptyState from './EmptyState'
import { errorText } from '../services/errors'
import { FieldError } from './journeyCommon'
import { FormError } from './expenseCommon'
import { invalidProps } from '../services/validate'
import { Modal } from './salaryCommon'
import { ConfirmDialog } from './hiringCommon'
import { usePick, useDebounced } from './EmployeePick'
import { MANDATORY_CATEGORIES } from './LearningNudges'

/* §75 (§66 phase 9): Learning Admin → Outside LMS (HR, English). The system admin connects the LMS (System Console →
 * Settings → Outside LMS); here HR sees the sync state, the catalogue (Create Course / Link / Unlink / Apply Change),
 * the completions that could not be applied (Try Again / Pick a Person with a note), and imports the LMS's files
 * (Check, then Import with a note). Changing anything is for HR of all companies: the LMS is shared. */

const when = (iso) => (iso ? `${iso.slice(0, 16).replace('T', ' ')} UTC` : '—')
const STATUS = { applied: 'Applied', already_passed: 'Passed already', no_person: 'No such person', not_mapped: 'Course not linked', ignored: 'Ignored' }
const isSafeUrl = (u) => /^https?:\/\//i.test(String(u || ''))

function download(url, name) {
  return api.get(url, { responseType: 'blob' }).then((r) => {
    const href = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = href
    a.download = name
    a.click()
    setTimeout(() => URL.revokeObjectURL(href), 1000)
  })
}

function StateCard({ s, onSynced }) {
  const sync = useMutation({
    mutationFn: () => api.post('/api/learning/admin/lms/sync').then((r) => r.data),
    onSuccess: () => { toast.success('Sync started'); onSynced() },
    onError: (e) => toast.error(errorText(e, 'Could not start the sync')),
  })
  const run = s.last_run
  return (
    <div className="card p-4 space-y-2 text-sm" data-testid="lms-state">
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-semibold me-auto [overflow-wrap:anywhere]">{s.name} <span className="chip text-[11px] ms-1">{s.mode === 'rest' ? 'Connected by API' : 'File Import Only'}</span></p>
        {s.group_hr && s.mode === 'rest' && (
          <button type="button" className="btn-secondary text-sm" onClick={() => sync.mutate()} disabled={sync.isPending || s.running} data-testid="lms-sync-now">
            {sync.isPending || s.running ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />} {s.running ? 'Syncing…' : 'Sync Now'}
          </button>
        )}
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-1 text-xs">
        {s.mode === 'rest' && <div><dt className="text-slate-500">Last good sync</dt><dd data-testid="lms-last-ok">{when(s.last_ok_at)}</dd></div>}
        {s.mode === 'rest' && <div><dt className="text-slate-500">Next sync</dt><dd>{s.running ? 'Running now' : when(s.next_try_at)}{s.partial ? ' (continues a long read)' : ''}</dd></div>}
        <div><dt className="text-slate-500">Courses</dt><dd>{s.counts.courses} in the LMS, {s.counts.mapped} linked{s.counts.changed ? `, ${s.counts.changed} changed` : ''}</dd></div>
        <div><dt className="text-slate-500">Waiting completions</dt><dd>{s.counts.unmatched}</dd></div>
        <div><dt className="text-slate-500">People matched by</dt><dd>{s.match_by === 'employee_code' ? 'Employee code' : 'E-mail'}</dd></div>
        {run && <div><dt className="text-slate-500">Last run</dt><dd>{run.trigger}, {when(run.started_at)}: {run.ok ? `${run.counts.applied || 0} applied, ${run.counts.unmatched || 0} waiting` : 'failed'}</dd></div>}
      </dl>
      {s.last_error && <p className="text-xs text-red-700 [overflow-wrap:anywhere]" role="alert" data-testid="lms-error">The last sync failed{s.fails > 1 ? ` (${s.fails} times)` : ''}: {s.last_error}. It tries again by itself; nothing is lost.</p>}
      {!s.group_hr && <p className="text-xs text-slate-500">The LMS is shared by every company: HR for all companies syncs, links courses and imports files.</p>}
    </div>
  )
}

function MapDialog({ lc, mode, onClose, onDone }) {
  const courses = useQuery({ queryKey: ['learning-admin-courses'], queryFn: () => api.get('/api/learning/admin/courses').then((r) => r.data) })
  const meta = useQuery({ queryKey: ['learning-meta'], queryFn: () => api.get('/api/learning/admin/meta').then((r) => r.data) })
  const [course, setCourse] = useState('')
  const [category, setCategory] = useState('other')
  const [mandatory, setMandatory] = useState(null)
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.post(`/api/learning/admin/lms/courses/${lc.id}/map`, mode === 'create'
      ? { create: { category, mandatory: mandatory ?? MANDATORY_CATEGORIES.includes(category) } } : { course_id: Number(course) }).then((r) => r.data),
    onSuccess: (d) => { toast.success(d.applied ? `Linked; ${d.applied} waiting completions applied` : 'Linked'); onDone() },
    onError: (e) => setErr(errorText(e, 'Could not link the course')),
  })
  const submit = (e) => {
    e.preventDefault()
    if (mode === 'link' && !course) { setErr('Pick a course'); document.getElementById('lms-map-course')?.focus(); return }
    save.mutate()
  }
  return (
    <Modal title={mode === 'create' ? `Create a Course from “${lc.title}”` : `Link “${lc.title}” to a Course`} titleId="lms-map-title" onClose={onClose} testid="lms-map">
      <form className="space-y-3" noValidate onSubmit={submit}>
        {mode === 'create' ? (
          <>
            <p className="text-sm text-slate-600">A new course with one step: the link to this course in the LMS. It passes when the LMS reports a completion.</p>
            <div>
              <label className="label" htmlFor="lms-map-cat">Category</label>
              <select id="lms-map-cat" className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
                {(meta.data?.categories || []).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
              </select>
            </div>
            <label className="flex items-center gap-2 text-sm min-h-11 sm:min-h-0">
              <input type="checkbox" checked={mandatory ?? MANDATORY_CATEGORIES.includes(category)} onChange={(e) => setMandatory(e.target.checked)} data-testid="lms-map-mandatory" /> Mandatory (people can't turn its reminders off)
            </label>
          </>
        ) : (
          <div>
            <label className="label label-req" htmlFor="lms-map-course">Course</label>
            <select id="lms-map-course" className="input" value={course} onChange={(e) => { setCourse(e.target.value); setErr('') }} {...invalidProps('lms-map-course', err && !course ? err : '')}>
              <option value="">Choose a course</option>
              {(courses.data || []).filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </select>
            <p className="text-xs text-slate-500 mt-1">A course without a link step gets one. Its people pass when the LMS reports them.</p>
          </div>
        )}
        <FormError text={err} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="lms-map-save">{save.isPending && <Loader2 size={14} className="animate-spin" />} {mode === 'create' ? 'Create the Course' : 'Link'}</button>
        </div>
      </form>
    </Modal>
  )
}

function Catalogue({ group, refresh }) {
  const qc = useQueryClient()
  const [which, setWhich] = useState('')
  const q = useQuery({ queryKey: ['lms-courses', which], queryFn: () => api.get('/api/learning/admin/lms/courses', { params: { state: which || undefined } }).then((r) => r.data) })
  const [mapping, setMapping] = useState(null)
  const [unlinking, setUnlinking] = useState(null)
  const done = () => { setMapping(null); setUnlinking(null); qc.invalidateQueries({ queryKey: ['lms-courses'] }); qc.invalidateQueries({ queryKey: ['lms-completions'] }); qc.invalidateQueries({ queryKey: ['learning-admin-courses'] }); refresh() }
  const unlink = useMutation({ mutationFn: (id) => api.post(`/api/learning/admin/lms/courses/${id}/unmap`), onSuccess: () => { toast.success('Unlinked'); done() }, onError: (e) => toast.error(errorText(e, 'Could not unlink')) })
  const apply = useMutation({
    mutationFn: ([id, field]) => api.post(`/api/learning/admin/lms/courses/${id}/apply-change`, { field }).then((r) => r.data),
    onSuccess: () => { toast.success('Change applied'); done() }, onError: (e) => toast.error(errorText(e, 'Could not apply the change')),
  })
  return (
    <div className="space-y-2">
      <select className="input w-auto text-sm" aria-label="Show" value={which} onChange={(e) => setWhich(e.target.value)} data-testid="lms-courses-filter">
        <option value="">All courses</option><option value="unmapped">Not linked</option><option value="mapped">Linked</option><option value="changed">Changed in the LMS</option><option value="gone">No longer in the LMS</option>
      </select>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} /> : !q.data.length ? (
        <div className="card"><EmptyState compact title="No LMS Courses" text="They come with the next sync, or import the LMS's catalogue file below." /></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[42rem] text-sm">
            <thead className="bg-slate-50 text-slate-600 text-xs"><tr>
              <th className="text-start p-2">LMS Course</th><th className="text-start p-2">HRMS Course</th><th className="text-start p-2">Changes</th><th className="p-2" />
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.map((c) => (
                <tr key={c.id} className={c.active ? '' : 'is-off'} data-testid={`lms-course-${c.external_id}`}>
                  <td className="p-2 min-w-[12rem]">
                    <p className="font-medium [overflow-wrap:anywhere]">{c.title}</p>
                    <p className="text-xs text-slate-500">{c.external_id}{c.minutes ? ` · ${c.minutes} min` : ''}{!c.active ? ' · no longer in the LMS' : ''}{c.waiting ? ` · ${c.waiting} waiting` : ''}</p>
                    {c.url && isSafeUrl(c.url) && <a href={c.url} target="_blank" rel="noopener noreferrer" className="text-xs text-brand-700 hover:underline inline-flex items-center gap-1 [overflow-wrap:anywhere]"><ExternalLink size={12} /> Open</a>}
                  </td>
                  <td className="p-2">{c.course_id ? <Link to={`/learning/admin/courses/${c.course_id}`} className="text-brand-700 hover:underline [overflow-wrap:anywhere]">{c.course}</Link> : <span className="text-slate-500">Not linked</span>}</td>
                  <td className="p-2 text-xs space-y-1">
                    {c.changed.title && <p className="[overflow-wrap:anywhere]">Title now “{c.changed.title.to}” {group && <button type="button" className="text-brand-700 hover:underline" onClick={() => apply.mutate([c.id, 'title'])} data-testid={`lms-apply-title-${c.external_id}`}>Apply</button>}</p>}
                    {c.changed.url && <p className="[overflow-wrap:anywhere]">Link moved to another server: {c.changed.url.to} {group && <button type="button" className="text-brand-700 hover:underline" onClick={() => apply.mutate([c.id, 'url'])} data-testid={`lms-apply-url-${c.external_id}`}>Apply</button>}</p>}
                    {c.changed.gone && <p className="text-amber-700">Gone from the LMS: switch the course off if it is no longer used.</p>}
                  </td>
                  <td className="p-2 whitespace-nowrap">
                    {group && !c.course_id && c.active && (
                      <>
                        <button type="button" className="btn-secondary text-xs me-1" onClick={() => setMapping({ lc: c, mode: 'create' })} data-testid={`lms-create-${c.external_id}`}><Plus size={13} /> Create Course</button>
                        <button type="button" className="btn-secondary text-xs" onClick={() => setMapping({ lc: c, mode: 'link' })} data-testid={`lms-link-${c.external_id}`}><Link2 size={13} /> Link</button>
                      </>
                    )}
                    {group && c.course_id && <button type="button" className="btn-icon text-slate-500 hover:text-red-600" aria-label={`Unlink ${c.title}`} title="Unlink" onClick={() => setUnlinking(c)}><Unlink size={15} /></button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {mapping && <MapDialog lc={mapping.lc} mode={mapping.mode} onClose={() => setMapping(null)} onDone={done} />}
      {unlinking && (
        <ConfirmDialog title={`Unlink “${unlinking.title}”?`} danger busy={unlink.isPending} confirmLabel="Unlink" onClose={() => setUnlinking(null)} onConfirm={() => unlink.mutate(unlinking.id)} testid="lms-unlink">
          <p>Passes already recorded stay. New completions of this LMS course wait until it is linked again.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}

function PickDialog({ row, onClose, onDone }) {
  const [q, setQ] = useState('')
  const found = usePick({ q: useDebounced(q), enabled: q.length > 0, includeInactive: true })
  const [who, setWho] = useState(null)
  const [note, setNote] = useState('')
  const [errs, setErrs] = useState({})
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: () => api.post(`/api/learning/admin/lms/completions/${row.id}/apply`, { employee_id: who.id, note: note.trim() }).then((r) => r.data),
    onSuccess: (d) => { toast.success(d.status === 'applied' ? 'Applied' : STATUS[d.status] || d.status); onDone() },
    onError: (e) => setErr(errorText(e, 'Could not apply it')),
  })
  const submit = (e) => {
    e.preventDefault()
    const x = {}
    if (!who) x.who = 'Pick the person'
    if (note.trim().length < 3) x.note = 'Say why this completion belongs to this person'
    setErrs(x)
    if (Object.keys(x).length) { document.getElementById(x.who ? 'lms-pick-q' : 'lms-pick-note')?.focus(); return }
    save.mutate()
  }
  return (
    <Modal title="Pick the Person" titleId="lms-pick-title" onClose={onClose} testid="lms-pick">
      <form className="space-y-3" noValidate onSubmit={submit}>
        <p className="text-sm text-slate-600 [overflow-wrap:anywhere]">The LMS sent “{row.user}” for {row.course || row.external_course_id}, completed {row.completed_at?.slice(0, 10)}. Your note stays in the audit log.</p>
        <div>
          <label className="label label-req" htmlFor="lms-pick-q">Person</label>
          {who ? <p className="text-sm">{who.name}{who.employee_code ? ` (${who.employee_code})` : ''} <button type="button" className="text-brand-700 hover:underline ms-2" onClick={() => setWho(null)}>Change</button></p> : (
            <>
              <input id="lms-pick-q" type="search" className="input text-sm" placeholder="Type a name or code" value={q} onChange={(e) => { setQ(e.target.value); setErrs((x) => ({ ...x, who: undefined })) }} {...invalidProps('lms-pick-q', errs.who)} />
              {q && (found.data || []).length > 0 && (
                <ul className="max-h-40 overflow-auto rounded border border-slate-200 divide-y divide-slate-100 mt-1">
                  {(found.data || []).slice(0, 8).map((p) => <li key={p.id}><button type="button" className="w-full text-start px-2 py-1.5 text-sm hover:bg-slate-50 min-h-11 sm:min-h-0" onClick={() => { setWho(p); setQ('') }}>{p.name}{p.employee_code ? ` (${p.employee_code})` : ''}</button></li>)}
                </ul>
              )}
            </>
          )}
          <FieldError id="lms-pick-q-error" text={errs.who} />
        </div>
        <div>
          <label className="label label-req" htmlFor="lms-pick-note">Note</label>
          <textarea id="lms-pick-note" className="input" rows={2} maxLength={300} value={note} placeholder="e.g. Their old e-mail in the LMS" onChange={(e) => { setNote(e.target.value); setErrs((x) => ({ ...x, note: undefined })) }} {...invalidProps('lms-pick-note', errs.note)} />
          <FieldError id="lms-pick-note-error" text={errs.note} />
        </div>
        <FormError text={err} />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="lms-pick-save">{save.isPending && <Loader2 size={14} className="animate-spin" />} Apply</button>
        </div>
      </form>
    </Modal>
  )
}

function Completions({ group, refresh }) {
  const qc = useQueryClient()
  const [status, setStatus] = useState('unmatched')
  const q = useQuery({ queryKey: ['lms-completions', status], queryFn: () => api.get('/api/learning/admin/lms/completions', { params: { status: status || undefined } }).then((r) => r.data) })
  const [picking, setPicking] = useState(null)
  const done = () => { setPicking(null); qc.invalidateQueries({ queryKey: ['lms-completions'] }); refresh() }
  const retry = useMutation({
    mutationFn: (id) => api.post(`/api/learning/admin/lms/completions/${id}/apply`, {}).then((r) => r.data),
    onSuccess: (d) => { toast(d.status === 'applied' ? 'Applied' : `Still waiting: ${d.reason || STATUS[d.status]}`); done() },
    onError: (e) => toast.error(errorText(e, 'Could not apply it')),
  })
  return (
    <div className="space-y-2">
      <select className="input w-auto text-sm" aria-label="Show" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="lms-completions-filter">
        <option value="unmatched">Waiting (not applied)</option><option value="applied">Applied</option><option value="already_passed">Passed already</option><option value="">All</option>
      </select>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} /> : !q.data.length ? (
        <div className="card"><EmptyState compact icon={FileCheck2} title={status === 'unmatched' ? 'Nothing Waiting' : 'No Completions'} text={status === 'unmatched' ? 'Every completion from the LMS found its person and course.' : undefined} /></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[42rem] text-sm">
            <thead className="bg-slate-50 text-slate-600 text-xs"><tr>
              <th className="text-start p-2">Person</th><th className="text-start p-2">LMS Course</th><th className="p-2">Completed</th><th className="text-start p-2">Status</th><th className="p-2">From</th><th className="p-2" />
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.map((r) => (
                <tr key={r.id} data-testid={`lms-done-${r.id}`}>
                  <td className="p-2 [overflow-wrap:anywhere]">{r.name ? <>{r.name}{r.employee_code && <span className="text-xs text-slate-400"> {r.employee_code}</span>}</> : <span className="text-slate-600">{r.user || 'Removed'}</span>}</td>
                  <td className="p-2 [overflow-wrap:anywhere]">{r.course || r.external_course_id}</td>
                  <td className="p-2 text-center whitespace-nowrap">{r.completed_at?.slice(0, 10)}{r.score != null ? ` · ${Math.round(r.score)}%` : ''}</td>
                  <td className="p-2">{STATUS[r.status] || r.status}{r.reason && <span className="block text-xs text-slate-500">{r.reason}</span>}</td>
                  <td className="p-2 text-center text-xs">{r.source === 'file' ? 'File' : 'API'}</td>
                  <td className="p-2 whitespace-nowrap">
                    {group && ['no_person', 'not_mapped'].includes(r.status) && (
                      <>
                        <button type="button" className="text-xs text-brand-700 hover:underline me-2" onClick={() => retry.mutate(r.id)}>Try Again</button>
                        {r.status === 'no_person' && <button type="button" className="text-xs text-brand-700 hover:underline inline-flex items-center gap-1" onClick={() => setPicking(r)} data-testid={`lms-pick-${r.id}`}><UserCheck size={12} /> Pick a Person</button>}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {picking && <PickDialog row={picking} onClose={() => setPicking(null)} onDone={done} />}
    </div>
  )
}

function ImportFile({ refresh }) {
  const qc = useQueryClient()
  const [kind, setKind] = useState('completions')
  const [file, setFile] = useState(null)
  const [note, setNote] = useState('')
  const [noteErr, setNoteErr] = useState('')
  const [checked, setChecked] = useState(null)
  const [err, setErr] = useState('')
  const send = (check) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('note', note.trim())
    return api.post(`/api/learning/admin/lms/import?kind=${kind}&check=${check}`, fd).then((r) => r.data)
  }
  const doCheck = useMutation({ mutationFn: () => send(true), onSuccess: (d) => { setChecked(d); setErr('') }, onError: (e) => { setChecked(null); setErr(errorText(e, 'Could not read the file')) } })
  const doImport = useMutation({
    mutationFn: () => send(false),
    onSuccess: (d) => {
      toast.success(`Imported ${d.rows} ${d.rows === 1 ? 'row' : 'rows'}`)
      setChecked(null); setFile(null); setNote('')
      qc.invalidateQueries({ queryKey: ['lms-courses'] }); qc.invalidateQueries({ queryKey: ['lms-completions'] }); refresh()
    },
    onError: (e) => setErr(errorText(e, 'Could not import the file')),
  })
  const importIt = () => {
    if (note.trim().length < 3) { setNoteErr('Say where this file comes from'); document.getElementById('lms-imp-note')?.focus(); return }
    doImport.mutate()
  }
  return (
    <div className="card p-4 space-y-3" data-testid="lms-import">
      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label className="label" htmlFor="lms-imp-kind">File</label>
          <select id="lms-imp-kind" className="input w-auto" value={kind} onChange={(e) => { setKind(e.target.value); setChecked(null) }}>
            <option value="completions">Completions</option><option value="catalogue">Catalogue</option>
          </select>
        </div>
        <button type="button" className="btn-secondary text-sm" onClick={() => download(`/api/learning/admin/lms/template.xlsx?kind=${kind}`, `lms_${kind}_template.xlsx`).catch((e) => toast.error(errorText(e, 'Could not download the template')))}>
          <Download size={14} /> Template</button>
        <div className="min-w-0 basis-60 flex-1">
          <label className="label" htmlFor="lms-imp-file">Excel or CSV</label>
          <input id="lms-imp-file" type="file" accept=".xlsx,.csv" className="input text-sm" onChange={(e) => { setFile(e.target.files?.[0] || null); setChecked(null); setErr('') }} data-testid="lms-imp-file" />
        </div>
      </div>
      <div>
        <label className="label label-req" htmlFor="lms-imp-note">Where it comes from</label>
        <input id="lms-imp-note" className="input" maxLength={300} value={note} placeholder="e.g. SV University export of 20 December" onChange={(e) => { setNote(e.target.value); setNoteErr('') }} {...invalidProps('lms-imp-note', noteErr)} data-testid="lms-imp-note" />
        <FieldError id="lms-imp-note-error" text={noteErr} />
      </div>
      {checked && (
        <div className="space-y-2" role="status" data-testid="lms-imp-checked">
          <p className="text-sm">{checked.total} rows: {Object.entries(checked.counts).map(([k, v]) => `${v} ${STATUS[k]?.toLowerCase() || k.replace('_', ' ')}`).join(', ')}</p>
          <div className="overflow-x-auto max-h-64 scroll-thin">
            <table className="w-full min-w-[30rem] text-xs">
              <thead className="bg-slate-50 text-slate-600"><tr><th className="text-start p-1.5">Row</th><th className="text-start p-1.5">{kind === 'completions' ? 'Person' : 'Course'}</th><th className="text-start p-1.5">{kind === 'completions' ? 'Course' : 'Title'}</th><th className="text-start p-1.5">Result</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {checked.rows.map((r) => <tr key={r.row}><td className="p-1.5">{r.row}</td><td className="p-1.5 [overflow-wrap:anywhere]">{kind === 'completions' ? r.user : r.course}</td><td className="p-1.5 [overflow-wrap:anywhere]">{kind === 'completions' ? r.course : r.title}</td><td className="p-1.5">{STATUS[r.status] || r.status}{r.reason ? `: ${r.reason}` : ''}</td></tr>)}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <FormError text={err} />
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary" onClick={() => doCheck.mutate()} disabled={!file || doCheck.isPending} data-testid="lms-imp-check">{doCheck.isPending ? <Loader2 size={14} className="animate-spin" /> : <FileCheck2 size={14} />} Check</button>
        <button type="button" className="btn-primary" onClick={importIt} disabled={!checked || doImport.isPending} data-testid="lms-imp-go">{doImport.isPending ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />} Import</button>
      </div>
      <p className="text-xs text-slate-500">Check shows what would happen and saves nothing. Completions match people by the LMS's e-mail or employee code and courses by the LMS course id (or its exact title). A completion from a file counts as completed by the LMS.</p>
    </div>
  )
}

export function LmsTab() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['lms-state'], queryFn: () => api.get('/api/learning/admin/lms').then((r) => r.data),
    refetchInterval: (query) => (query.state.data?.running ? 3000 : false) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['lms-state'] })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const s = q.data
  if (!s.configured) {
    return <div className="card" data-testid="lms-off"><EmptyState title="The Outside LMS Is Not Set Up" text="Your system admin connects it (System Console → Settings → Outside LMS), by API or for file import only. Until then courses here are the HRMS's own." /></div>
  }
  return (
    <div className="space-y-6" data-testid="lms-tab">
      <StateCard s={s} onSynced={refresh} />
      <section className="space-y-2" aria-labelledby="lms-cat-h">
        <h2 id="lms-cat-h" className="section-title">Catalogue</h2>
        <Catalogue group={s.group_hr} refresh={refresh} />
      </section>
      <section className="space-y-2" aria-labelledby="lms-done-h">
        <h2 id="lms-done-h" className="section-title">Completions</h2>
        <Completions group={s.group_hr} refresh={refresh} />
      </section>
      {s.group_hr && (
        <section className="space-y-2" aria-labelledby="lms-imp-h">
          <h2 id="lms-imp-h" className="section-title">Import a File</h2>
          <ImportFile refresh={refresh} />
        </section>
      )}
    </div>
  )
}
