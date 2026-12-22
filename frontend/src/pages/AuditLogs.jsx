import { useQuery } from '@tanstack/react-query'
import { Shield, User, Clock } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import EmptyState from '../components/EmptyState'

const ACTION_COLORS = {
  login:               'bg-green-100 text-green-700',
  document_generated:  'bg-blue-100 text-blue-700',
  default:             'bg-slate-100 text-slate-700',
}

export default function AuditLogs() {
  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['audit-logs'],
    queryFn: () => api.get('/api/audit/logs?limit=100').then((r) => r.data),
  })

  if (isLoading) return <LoadingSpinner />
  if (error) return <LoadError error={error} onRetry={refetch} retrying={isFetching} fallback="Could not load the audit logs" />

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <Shield size={22} className="text-brand-600" />
        <h1 className="page-title">Audit Logs</h1>
        <span className="text-sm text-slate-400">({data?.total || 0} total)</span>
      </div>

      <div className="card overflow-x-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40" tabIndex={0} role="region" aria-label="Audit Log">
        <table className="min-w-full w-full text-sm min-w-[640px]">
          <thead className="table-head">
            <tr>
              {['Timestamp', 'Action', 'Performed by', 'Details'].map((h) => (
                <th key={h} className="px-4 py-3 text-start font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-50">
            {(data?.logs || []).map((log) => (
              <tr key={log.id} className="hover:bg-slate-50 align-top">
                <td className="px-4 py-3 text-slate-500 whitespace-nowrap">
                  <span className="inline-flex items-center gap-1.5"><Clock size={13} className="shrink-0" />
                    {new Date(log.timestamp).toLocaleString()}</span>
                </td>
                <td className="px-4 py-3">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ${ACTION_COLORS[log.action] || ACTION_COLORS.default}`}>
                    {log.action.replace(/_/g, ' ')}
                  </span>
                </td>
                <td className="px-4 py-3 text-slate-700 max-w-[14rem]">
                  <span className="flex items-center gap-1.5 min-w-0"><User size={13} className="shrink-0" />
                    <span className="truncate" title={log.performed_by}>{log.performed_by}</span></span>
                </td>
                <td className="px-4 py-3 text-slate-500 text-xs font-mono min-w-[16rem] [overflow-wrap:anywhere]">
                  {log.details && Object.keys(log.details).length > 0
                    ? JSON.stringify(log.details)
                    : '—'}
                </td>
              </tr>
            ))}
            {(data?.logs || []).length === 0 && (
              <tr><td colSpan={4}><EmptyState icon={Shield} title="No Audit Logs Yet" text="Sign-ins, changes and downloads are recorded here as they happen." /></td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
