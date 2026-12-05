import { useQuery } from '@tanstack/react-query'
import { Shield, User, Clock } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'

const ACTION_COLORS = {
  login:               'bg-green-100 text-green-700',
  document_generated:  'bg-blue-100 text-blue-700',
  default:             'bg-slate-100 text-slate-700',
}

export default function AuditLogs() {
  const { data, isLoading } = useQuery({
    queryKey: ['audit-logs'],
    queryFn: () => api.get('/api/audit/logs?limit=100').then((r) => r.data),
  })

  if (isLoading) return <LoadingSpinner />

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-2">
        <Shield size={22} className="text-brand-600" />
        <h1 className="page-title">Audit Logs</h1>
        <span className="ml-2 text-sm text-slate-400">({data?.total || 0} total)</span>
      </div>

      <div className="card overflow-x-auto">
        <table className="w-full text-sm min-w-[640px]">
          <thead className="table-head">
            <tr>
              {['Timestamp', 'Action', 'Performed By', 'Details'].map((h) => (
                <th key={h} className="px-4 py-3 text-left font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-50">
            {(data?.logs || []).map((log) => (
              <tr key={log.id} className="hover:bg-slate-50">
                <td className="px-4 py-3 text-slate-500 flex items-center gap-1.5">
                  <Clock size={13} className="shrink-0" />
                  {new Date(log.timestamp).toLocaleString()}
                </td>
                <td className="px-4 py-3">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${ACTION_COLORS[log.action] || ACTION_COLORS.default}`}>
                    {log.action.replace(/_/g, ' ')}
                  </span>
                </td>
                <td className="px-4 py-3 text-slate-700 flex items-center gap-1.5">
                  <User size={13} className="shrink-0" />
                  {log.performed_by}
                </td>
                <td className="px-4 py-3 text-slate-500 text-xs font-mono">
                  {log.details && Object.keys(log.details).length > 0
                    ? JSON.stringify(log.details)
                    : '—'}
                </td>
              </tr>
            ))}
            {(data?.logs || []).length === 0 && (
              <tr><td colSpan={4} className="text-center py-12 text-slate-400">No audit logs yet</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
