import { Navigate, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import api from '../../services/api'
import LoadingSpinner from '../../components/LoadingSpinner'
import LoadError from '../../components/LoadError'

/* /hiring/applications/:id (Inbox links): the applicant's page, opened on that application. */
export default function ApplicationRedirect() {
  const { id } = useParams()
  const q = useQuery({
    queryKey: ['hiring', 'application', Number(id)],
    queryFn: () => api.get(`/api/recruit/applications/${id}`).then((r) => r.data),
  })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  return <Navigate to={`/hiring/applicants/${q.data.applicant.id}?application=${id}`} replace />
}
