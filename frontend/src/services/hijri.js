import { useQuery } from '@tanstack/react-query'
import api from './api'

/* Hijri (Umm al-Qura) dates next to Gregorian ones (Phase 6 C), from the
 * browser's own calendar support: no library. On when the signed-in person's
 * entity has "Show Hijri dates" ticked. */
const FMT = (() => {
  try { return new Intl.DateTimeFormat('en-u-ca-islamic-umalqura', { day: 'numeric', month: 'short', year: 'numeric' }) }
  catch { return null }
})()

export function hijri(isoDate) {
  if (!FMT || !isoDate) return ''
  const d = new Date(`${String(isoDate).slice(0, 10)}T12:00:00`)
  return Number.isNaN(d.getTime()) ? '' : FMT.format(d)
}

export function useHijri() {
  const { data } = useQuery({ queryKey: ['org-scope'], queryFn: () => api.get('/api/org/scope').then((r) => r.data), staleTime: 300000 })
  return !!data?.hijri
}
