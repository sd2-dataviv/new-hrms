import { WifiOff } from 'lucide-react'
import { useI18n } from '../i18n'

/* Roadmap 34 E1: shown over a saved copy read offline */
export default function SavedCopyNote({ at, testId = 'saved-copy-note' }) {
  const { t, locale } = useI18n()
  if (!at) return null
  const when = new Date(at).toLocaleString(locale, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
  return (
    <p role="status" data-testid={testId}
      className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
      <WifiOff size={15} className="shrink-0" aria-hidden="true" />
      <span>{t('app.saved_copy', { date: when })}</span>
    </p>
  )
}
