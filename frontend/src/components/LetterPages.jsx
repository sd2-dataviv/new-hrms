import { useEffect, useState } from 'react'
import { Loader2, Lock, RotateCw } from 'lucide-react'
import api from '../services/api'
import { useI18n } from '../i18n'
import { PUBLIC } from './linkCommon'

// 28 O: the letter as watermarked page images, view only; onLinkError(e) returns true when it handled e
const stop = (e) => e.preventDefault()
const NO_COPY = { WebkitTouchCallout: 'none', WebkitUserSelect: 'none', userSelect: 'none' }

// One page image as a blob URL; auth: the signed-in user's token instead of a link session
export function usePageImage(src, i, { session, auth = false, onLinkError, bump = 0 } = {}) {
  const [url, setUrl] = useState('')
  const [failed, setFailed] = useState(false)
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let alive = true
    let made = ''
    setFailed(false)
    api.get(`${src}/${i}`, { ...(auth ? {} : PUBLIC), headers: session ? { 'X-Link-Session': session } : {}, responseType: 'blob' })
      .then((r) => {
        if (!alive) return
        made = URL.createObjectURL(r.data)
        setUrl(made)
      })
      .catch((e) => { if (alive && !onLinkError?.(e)) setFailed(true) })
    return () => { alive = false; if (made) URL.revokeObjectURL(made) }
  }, [src, session, i, tries, auth, bump]) // eslint-disable-line react-hooks/exhaustive-deps
  return { url, failed, retry: () => setTries((n) => n + 1) }
}

function Page({ src, session, i, total, onLinkError, auth }) {
  const { t } = useI18n()
  const { url, failed, retry } = usePageImage(src, i, { session, auth, onLinkError })
  const caption = t('letter.pageOf', { n: i + 1, total })
  return (
    <figure className="space-y-1">
      <figcaption className="text-xs text-slate-500" data-testid="letter-page-count">{caption}</figcaption>
      {url ? (
        <img src={url} alt={caption} draggable={false} onContextMenu={stop} onDragStart={stop}
          className="block w-full h-auto rounded-xl border border-slate-200 bg-white shadow-sm select-none pointer-events-none" style={NO_COPY} />
      ) : (
        <div className="w-full rounded-xl border border-slate-200 bg-white flex flex-col items-center justify-center gap-2 p-4 text-slate-500" style={{ aspectRatio: '1 / 1.414' }}>
          {failed ? (
            <>
              <p className="text-base text-red-700" role="alert">{t('letter.pageError', { n: i + 1 })}</p>
              <button type="button" className="btn-secondary min-h-11 text-base" onClick={retry}>
                <RotateCw size={16} aria-hidden="true" /> {t('letter.retry')}
              </button>
            </>
          ) : (
            <p className="flex items-center gap-2 text-sm" role="status"><Loader2 size={16} className="animate-spin" aria-hidden="true" /> {t('letter.pageLoading', { n: i + 1 })}</p>
          )}
        </div>
      )}
    </figure>
  )
}

export default function LetterPages({ src, session, pages, testid, onLinkError, auth = false, note }) {
  const { t } = useI18n()
  const total = Math.max(0, Number(pages) || 0)
  const noPrint = `@media print { [data-letter] { display: none !important } body::after { content: ${JSON.stringify(t('letter.noPrint'))}; display: block; padding: 2rem; font-size: 1.25rem } }`
  return (
    <div className="space-y-2">
      <style>{noPrint}</style>
      <div data-letter="" data-testid={testid} className="space-y-3 select-none" style={NO_COPY}
        onContextMenu={stop} onDragStart={stop} onCopy={stop}>
        {Array.from({ length: total }, (_, i) => (
          <Page key={`${session}-${i}`} src={src} session={session} i={i} total={total} onLinkError={onLinkError} auth={auth} />
        ))}
      </div>
      <p className="flex items-start gap-2 text-sm text-slate-600" data-testid="letter-view-only">
        <Lock size={16} className="mt-0.5 shrink-0" aria-hidden="true" /> <span>{note || t('letter.viewOnly')}</span>
      </p>
    </div>
  )
}
