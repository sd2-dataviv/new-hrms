import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { BellRing, BellOff, Loader2, Send, Smartphone } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { useI18n } from '../i18n'
import { currentSubscription, isIos, isStandalone, pushSupported, turnOff, turnOn } from '../services/push'

/* Roadmap 34 E1: my phone (web push) notifications, on / off for this device */
export default function PhoneNotifications({ installLink = true }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['push-me'], queryFn: () => api.get('/api/push/me').then((r) => r.data) })
  const [hasSub, setHasSub] = useState(false)
  const [busy, setBusy] = useState('')
  useEffect(() => {
    currentSubscription().then((s) => setHasSub(!!s)).catch(() => setHasSub(false))
  }, [q.data])

  const supported = pushSupported()
  const iosInstall = isIos() && !isStandalone()
  const permission = supported ? Notification.permission : 'default'
  const on = !!q.data?.enabled && hasSub && permission === 'granted'

  const run = (name, fn) => async () => {
    setBusy(name)
    try { await fn() } finally { setBusy('') }
  }
  const enable = run('on', async () => {
    try {
      const d = await turnOn(q.data.public_key)
      qc.setQueryData(['push-me'], d)
      setHasSub(true)
      toast.success(t('app.push.turned_on'))
    } catch (e) {
      toast.error(e?.message === 'denied' ? t('app.push.denied') : e?.response ? errorText(e, t('app.push.failed')) : t('app.push.failed'))
    }
  })
  const disable = run('off', async () => {
    try {
      await turnOff()
      setHasSub(false)
      qc.invalidateQueries({ queryKey: ['push-me'] })
      toast.success(t('app.push.turned_off'))
    } catch (e) { toast.error(errorText(e, t('app.push.failed'))) }
  })
  const test = run('test', async () => {
    try {
      await api.post('/api/push/test')
      toast.success(t('app.push.test_sent'))
    } catch (e) { toast.error(errorText(e, t('app.push.failed'))) }
  })

  let note = null
  if (iosInstall) note = t('app.push.ios_install')
  else if (!supported) note = t('app.push.unsupported')
  else if (permission === 'denied') note = t('app.push.denied')
  else if (q.data && !q.data.available) note = t('app.push.not_ready')

  return (
    <div className="card p-4" data-testid="push-card">
      <div className="flex items-start gap-3">
        <BellRing size={18} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
        <div className="min-w-0">
          <h2 className="font-medium text-slate-900">{t('app.push.title')}</h2>
          <p className="text-xs text-slate-500">{t('app.push.intro')}</p>
        </div>
      </div>
      {q.isLoading ? <p className="mt-3 text-sm text-slate-400"><Loader2 size={14} className="inline animate-spin" aria-hidden="true" /></p>
        : q.isError ? <p className="mt-3 text-sm text-red-600" data-testid="push-load-error">{errorText(q.error, t('app.push.failed'))}</p>
          : (
            <div className="mt-3 space-y-2">
              {note && <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2" data-testid="push-note">{note}</p>}
              <p className="text-sm text-slate-700" data-testid="push-state">
                {on ? t('app.push.on') : t('app.push.off')}
                {q.data.devices.length > 0 && <span className="ms-2 text-xs text-slate-500">{t('app.push.devices', { n: q.data.devices.length })}</span>}
              </p>
              <div className="flex flex-wrap gap-2">
                {!on && supported && !iosInstall && permission !== 'denied' && q.data.available && (
                  <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={enable} disabled={!!busy} data-testid="push-turn-on">
                    {busy === 'on' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <BellRing size={15} aria-hidden="true" />} {t('app.push.turn_on')}
                  </button>
                )}
                {on && (
                  <>
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={test} disabled={!!busy} data-testid="push-test">
                      {busy === 'test' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Send size={15} aria-hidden="true" />} {t('app.push.test')}
                    </button>
                    <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={disable} disabled={!!busy} data-testid="push-turn-off">
                      {busy === 'off' ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <BellOff size={15} aria-hidden="true" />} {t('app.push.turn_off')}
                    </button>
                  </>
                )}
                {installLink && <Link to="/install-app" className="btn-secondary min-h-11 sm:min-h-0" data-testid="push-install-link">
                  <Smartphone size={15} aria-hidden="true" /> {t('app.push.how_install')}
                </Link>}
              </div>
            </div>
          )}
    </div>
  )
}
