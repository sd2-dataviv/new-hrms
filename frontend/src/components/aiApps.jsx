import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Copy, Loader2, Unplug, ShieldCheck, ShieldOff } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { translate, useI18n } from '../i18n'
import LoadError from './LoadError'
import EmptyState from './EmptyState'

/* AI-3: outside AI apps (Claude, ChatGPT, Cursor ...) connected to this HRMS's /mcp with OAuth. */

const when = (t, locale) => (t ? new Date(t.endsWith?.('Z') ? t : `${t}Z`).toLocaleString(locale) : '—')
// My Profile passes its t; the HR screens below stay in English
const en = (k, v) => translate('en', k, v)

export function ScopeChips({ scopes, t = en }) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      <span className="px-2 py-0.5 rounded-full text-xs bg-slate-100 text-slate-700">{t('profile.ai.read')}</span>
      {scopes.includes('mcp:write') && <span className="px-2 py-0.5 rounded-full text-xs bg-amber-100 text-amber-800">{t('profile.ai.changes')}</span>}
    </span>
  )
}

export function CopyUrl({ url, testid, t = en }) {
  const copy = async () => {
    try { await navigator.clipboard.writeText(url); toast.success(t('profile.copied')) } catch { toast.error(t('profile.ai.copy_by_hand')) }
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <code className="text-xs bg-slate-100 rounded px-2 py-1 break-all" dir="ltr" data-testid={testid}>{url}</code>
      <button type="button" className="btn-secondary !py-1 min-h-11 sm:min-h-0" onClick={copy}><Copy size={14} aria-hidden="true" /> {t('profile.copy')}</button>
    </div>
  )
}

function SureButton({ onConfirm, busy, label, sure, testid, className = 'btn-secondary', t = en }) {
  const [ask, setAsk] = useState(false)
  return ask ? (
    <span className="inline-flex flex-wrap gap-1">
      <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 !py-1 min-h-11 sm:min-h-0" disabled={busy} data-testid={`${testid}-yes`}
        onClick={() => { setAsk(false); onConfirm() }}>{busy ? <Loader2 size={14} className="animate-spin" /> : (sure || t('profile.ai.sure'))}</button>
      <button type="button" className="btn-secondary !py-1 min-h-11 sm:min-h-0" onClick={() => setAsk(false)}>{t('profile.cancel')}</button>
    </span>
  ) : (
    <button type="button" className={`${className} !py-1 min-h-11 sm:min-h-0`} data-testid={testid} onClick={() => setAsk(true)}>{label}</button>
  )
}

/* My profile: the AI apps I connected, and how to connect one. */
export function ConnectedApps() {
  const { t, lang, locale } = useI18n()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['oauth-connected'], queryFn: () => api.get('/api/oauth/connected').then((r) => r.data) })
  const drop = useMutation({
    mutationFn: (id) => api.delete(`/api/oauth/connected/${id}`),
    onSuccess: () => { toast.success(t('profile.ai.disconnected')); qc.invalidateQueries({ queryKey: ['oauth-connected'] }) },
    onError: (e) => toast.error(errorText(e, t('profile.ai.disconnect_failed'))),
  })
  if (q.isLoading || q.isError) return null
  const { apps, mcp_url: url, may_connect: may } = q.data
  if (!may && !apps.length) return null
  return (
    <div className="card p-4 space-y-3" data-testid="connected-apps">
      <h2 className="font-medium text-slate-900 flex items-center gap-1.5"><Bot size={16} className="text-brand-600" aria-hidden="true" /> {t('profile.ai.title')}</h2>
      {may && (
        <div className="text-sm text-slate-600 space-y-1">
          <p>{t('profile.ai.how')}</p>
          <CopyUrl url={url} testid="mcp-url" t={t} />
        </div>
      )}
      {apps.length === 0 ? <p className="text-sm text-slate-500" data-testid="connected-none">{t('profile.ai.none')}</p> : (
        <ul className="divide-y divide-slate-100">
          {apps.map((a) => (
            <li key={a.id} className="py-2 flex flex-wrap items-center gap-2 text-sm" data-testid={`connected-${a.id}`}>
              <span className="font-medium break-words min-w-0">{a.app.name}</span>
              <ScopeChips scopes={a.scopes} t={t} />
              <span className="text-xs text-slate-500">{t('profile.ai.last_used', { when: when(a.last_used_at, lang === 'en' ? undefined : locale) })}</span>
              <span className="ms-auto"><SureButton label={<><Unplug size={14} aria-hidden="true" /> {t('profile.ai.disconnect')}</>} testid={`disconnect-${a.id}`}
                busy={drop.isPending} onConfirm={() => drop.mutate(a.id)} t={t} /></span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const STATUS = { pending: ['Waiting for approval', 'bg-amber-100 text-amber-800'], approved: ['Approved', 'bg-emerald-100 text-emerald-800'],
  blocked: ['Blocked', 'bg-red-100 text-red-800'] }

/* Integrations → AI apps (HR): which apps registered, approve / block, allow changes, who may connect. */
export function AiAppsAdmin() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['oauth-apps'], queryFn: () => api.get('/api/oauth/apps').then((r) => r.data) })
  const done = (msg) => () => { toast.success(msg); qc.invalidateQueries({ queryKey: ['oauth-apps'] }) }
  const fail = (e) => toast.error(errorText(e, 'Could not save'))
  const change = useMutation({ mutationFn: ({ id, ...body }) => api.put(`/api/oauth/apps/${id}`, body), onSuccess: done('Saved'), onError: fail })
  const settings = useMutation({ mutationFn: (body) => api.put('/api/oauth/settings', body), onSuccess: done('Saved'), onError: fail })
  const drop = useMutation({ mutationFn: (id) => api.delete(`/api/oauth/connected/${id}`), onSuccess: done('Disconnected'), onError: fail })
  const all = useMutation({ mutationFn: () => api.post('/api/oauth/disconnect-all'), onSuccess: done('Everyone disconnected'), onError: fail })
  if (q.isLoading) return <div className="card p-6 text-center"><Loader2 className="animate-spin inline" /></div>
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} fallback="Could not load the AI apps" testId="aiapps-error" />
  const { apps, connections, settings: s, mcp_url: url } = q.data
  return (
    <div className="space-y-4" data-testid="ai-apps">
      <div className="card p-4 space-y-3">
        <p className="text-sm text-slate-600">Outside AI apps reach the HRMS at this address. Each person signs in and allows the app; it then works with that person's permissions. Apps may only read unless you allow changes; deleting is never possible from an app.</p>
        <CopyUrl url={url} testid="aiapps-url" />
        <div className="flex flex-wrap gap-4 text-sm">
          <label className="flex flex-wrap items-center gap-2">
            Who can connect
            <select className="input !w-auto" value={s.who_can_connect} data-testid="aiapps-who"
              onChange={(e) => settings.mutate({ who_can_connect: e.target.value })}>
              <option value="hr">HR only</option>
              <option value="everyone">Everyone (their own permissions)</option>
            </select>
          </label>
          <label className="flex items-center gap-2 min-h-11 sm:min-h-0">
            <input type="checkbox" checked={!!s.registration_open} data-testid="aiapps-register"
              onChange={(e) => settings.mutate({ registration_open: e.target.checked })} />
            New apps may register
          </label>
        </div>
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full min-w-full sm:min-w-[760px] text-sm" data-testid="aiapps-table">
          <thead className="table-head"><tr>{['App', 'Returns to', 'Status', 'Changes', 'People', 'Last Used', ''].map((h, i) => <th key={i} className="px-4 py-3 text-start font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {apps.length === 0 && <tr><td colSpan={7}><EmptyState compact icon={Bot} title="No App Has Registered Yet" text="An AI app shows here once someone adds the address above to it." /></td></tr>}
            {apps.map((a) => {
              const [label, cls] = STATUS[a.status] || [a.status, 'bg-slate-100']
              return (
                <tr key={a.id} data-testid={`aiapp-${a.id}`}>
                  <td className="px-4 py-2 font-medium [overflow-wrap:anywhere]">{a.name}<div className="text-xs text-slate-500 font-mono" dir="ltr">{a.id.slice(0, 8)}…</div></td>
                  <td className="px-4 py-2 text-xs max-w-[14rem] truncate" dir="ltr" title={a.redirect_hosts.join(', ')}>{a.redirect_hosts.join(', ')}</td>
                  <td className="px-4 py-2"><span className={`px-2 py-0.5 rounded-full text-xs ${cls}`}>{label}</span></td>
                  <td className="px-4 py-2">
                    <label className="flex items-center gap-1.5 min-h-11 sm:min-h-0">
                      <input type="checkbox" checked={a.allow_write} data-testid={`aiapp-write-${a.id}`}
                        onChange={(e) => change.mutate({ id: a.id, allow_write: e.target.checked })} /> Allowed
                    </label>
                  </td>
                  <td className="px-4 py-2 tabular-nums">{a.connected_people}</td>
                  <td className="px-4 py-2 text-xs">{when(a.last_used_at)}</td>
                  <td className="px-4 py-2 text-end whitespace-nowrap">
                    {a.status !== 'approved' && (
                      <button type="button" className="btn-secondary !py-1 min-h-11 sm:min-h-0" data-testid={`aiapp-approve-${a.id}`}
                        onClick={() => change.mutate({ id: a.id, status: 'approved' })}><ShieldCheck size={14} aria-hidden="true" /> Approve</button>
                    )}
                    {a.status !== 'blocked' && (
                      <SureButton label={<><ShieldOff size={14} aria-hidden="true" /> Block</>} sure="Block" testid={`aiapp-block-${a.id}`}
                        busy={change.isPending} onConfirm={() => change.mutate({ id: a.id, status: 'blocked' })} />
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="card p-4 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-medium text-slate-900">Connected People ({connections.length})</h3>
          {connections.length > 0 && (
            <span className="ms-auto"><SureButton label="Disconnect Everyone" sure="Disconnect All" testid="aiapps-disconnect-all"
              busy={all.isPending} onConfirm={() => all.mutate()} /></span>
          )}
        </div>
        {connections.length === 0 ? <p className="text-sm text-slate-500">Nobody is connected.</p> : (
          <ul className="divide-y divide-slate-100">
            {connections.map((g) => (
              <li key={g.id} className="py-2 flex flex-wrap items-center gap-2 text-sm" data-testid={`aiconn-${g.id}`}>
                <span className="font-medium min-w-0 [overflow-wrap:anywhere]">{g.employee.name}</span>
                <span className="text-slate-500 min-w-0 [overflow-wrap:anywhere]">via {g.app.name}</span>
                <ScopeChips scopes={g.scopes} />
                <span className="text-xs text-slate-500">Last used {when(g.last_used_at)}</span>
                <span className="ms-auto"><SureButton label={<><Unplug size={14} aria-hidden="true" /> Disconnect</>} testid={`aiconn-drop-${g.id}`}
                  busy={drop.isPending} onConfirm={() => drop.mutate(g.id)} /></span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

