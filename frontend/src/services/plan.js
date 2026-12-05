import { useQuery } from '@tanstack/react-query'
import api from './api'

// 34 D: menu paths of each module the cloud plan can switch off
export const MODULE_PATHS = {
  payroll: ['/payroll', '/pay-grades', '/salary-structures', '/pay-revisions', '/salary-benchmarks', '/tax'],
  hiring: ['/hiring', '/jobs', '/my-interviews'],
  learning: ['/learning'],
  gate: ['/gate'],
  field: ['/field'],
  ai: ['/llm-query', '/reviews', '/ai-insights'],
}

// {cloud: false} when standalone (nothing hidden)
export function usePlan(enabled = true) {
  return useQuery({
    queryKey: ['plan'],
    queryFn: () => api.get('/api/plan').then((r) => r.data),
    enabled,
    staleTime: 60_000,
    retry: false,
  })
}

export function hiddenByPlan(plan, to) {
  if (!plan?.cloud) return false
  return (plan.modules_off || []).some((m) =>
    (MODULE_PATHS[m] || []).some((p) => to === p || to.startsWith(`${p}/`)))
}
