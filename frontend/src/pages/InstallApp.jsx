import { useEffect, useState } from 'react'
import { Apple, Building2, CheckCircle2, Download, Fingerprint, Monitor, QrCode, Smartphone, WifiOff } from 'lucide-react'
import { useI18n } from '../i18n'
import { useAuth } from '../context/AuthContext'
import { isIos, isStandalone } from '../services/push'
import PhoneNotifications from '../components/PhoneNotifications'
import { appVersion, biometry, changeCompany, companyUrl, isNative, lockOn, setLock, unlock } from '../native'

/* Roadmap 34 E1: how to install the app on each kind of phone or computer, then turn on notifications */
const STEPS = [
  ['android', Smartphone, 4],
  ['iphone', Apple, 4],
  ['desktop', Monitor, 2],
]

// 34 E2: inside the phone app: the company, the fingerprint lock, the version
function ThisApp() {
  const { t } = useI18n()
  const { logout } = useAuth()
  const [bio, setBio] = useState(null)
  const [lock, setLockState] = useState(lockOn())
  useEffect(() => { biometry().then(setBio) }, [])
  const toggle = async (on) => {
    if (on) {
      try { await unlock({ reason: t('app.lock.reason'), title: t('app.lock.title'), cancel: t('common.cancel') }) } catch { return }
    }
    setLock(on)
    setLockState(on)
  }
  const usable = bio && (bio.isAvailable || bio.deviceIsSecure)
  return (
    <div className="space-y-4 max-w-3xl" data-testid="install-app-native">
      <div className="card p-4 space-y-4">
        <h1 className="page-title">{t('app.native.title')}</h1>
        <div className="flex flex-wrap items-center gap-3">
          <Building2 size={18} className="text-brand-600" aria-hidden="true" />
          <div className="flex-1 min-w-0">
            <p className="text-xs text-slate-500">{t('app.native.company')}</p>
            <p className="text-sm font-medium text-slate-900 break-all" dir="ltr">{companyUrl()}</p>
          </div>
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={async () => { await logout(); changeCompany() }} data-testid="app-change-company">
            {t('app.native.change')}
          </button>
        </div>
        <label className="flex items-start gap-3">
          <input type="checkbox" className="mt-1 h-5 w-5" checked={lock} disabled={!usable} onChange={(e) => toggle(e.target.checked)}
            data-testid="app-lock-toggle" />
          <span>
            <span className="flex items-center gap-1.5 text-sm font-medium text-slate-900">
              <Fingerprint size={16} className="text-brand-600" aria-hidden="true" /> {t('app.native.lock')}
            </span>
            <span className="block text-xs text-slate-500">{usable ? t('app.native.lock_hint') : t('app.native.lock_none')}</span>
          </span>
        </label>
        <p className="text-xs text-slate-500">{t('app.native.version')}: <span dir="ltr">{appVersion() || '—'}</span></p>
      </div>
    </div>
  )
}

// 34 E2: on the web: the code the phone app scans to find this company
function GetTheApp() {
  const { t } = useI18n()
  const origin = window.location.origin
  return (
    <section className="card p-4 flex flex-wrap items-center gap-4" data-testid="install-app-qr">
      <img src={`/api/public/app/qr.png?origin=${encodeURIComponent(origin)}`} alt="" width="128" height="128"
        className="rounded border border-slate-200" />
      <div className="flex-1 min-w-[12rem]">
        <h2 className="font-medium text-slate-900 flex items-center gap-1.5">
          <QrCode size={16} className="text-brand-600" aria-hidden="true" /> {t('app.native.get')}
        </h2>
        <p className="mt-1 text-sm text-slate-600">{t('app.native.get_hint')}</p>
        <p className="mt-1 text-sm font-medium text-slate-900 break-all" dir="ltr">{origin}</p>
      </div>
    </section>
  )
}

export default function InstallApp() {
  if (isNative()) return <ThisApp />
  return <WebInstall />
}

function WebInstall() {
  const { t } = useI18n()
  const [prompt, setPrompt] = useState(null)
  const installed = isStandalone()
  useEffect(() => {
    const offer = (e) => { e.preventDefault(); setPrompt(e) }
    window.addEventListener('beforeinstallprompt', offer)
    return () => window.removeEventListener('beforeinstallprompt', offer)
  }, [])
  // this device's steps first
  const mine = isIos() ? 'iphone' : /android/i.test(navigator.userAgent || '') ? 'android' : 'desktop'
  const order = [...STEPS].sort((a, b) => (a[0] === mine ? -1 : b[0] === mine ? 1 : 0))
  return (
    <div className="space-y-4 max-w-3xl" data-testid="install-app-page">
      <div className="card p-4">
        <h1 className="page-title">{t('app.install.title')}</h1>
        <p className="mt-1 text-sm text-slate-600">{t('app.install.intro')}</p>
        {installed && (
          <p className="mt-3 flex items-center gap-1.5 text-sm font-medium text-green-700" data-testid="install-app-installed">
            <CheckCircle2 size={16} aria-hidden="true" /> {t('app.install.installed')}
          </p>
        )}
        {!installed && prompt && (
          <button type="button" className="btn-primary mt-3 min-h-11 sm:min-h-0" data-testid="install-app-now"
            onClick={async () => { prompt.prompt(); await prompt.userChoice.catch(() => {}); setPrompt(null) }}>
            <Download size={15} aria-hidden="true" /> {t('app.install.now')}
          </button>
        )}
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {order.map(([key, Icon, n]) => (
          <section key={key} className={`card p-4 ${key === mine ? 'ring-2 ring-brand-200' : ''}`} data-testid={`install-steps-${key}`}>
            <h2 className="font-medium text-slate-900 flex items-center gap-1.5">
              <Icon size={16} className="text-brand-600" aria-hidden="true" /> {t(`app.install.${key}`)}
            </h2>
            <ol className="mt-2 list-decimal ps-5 space-y-1.5 text-sm text-slate-700">
              {Array.from({ length: n }, (_, i) => <li key={i}>{t(`app.install.${key}_${i + 1}`)}</li>)}
            </ol>
          </section>
        ))}
      </div>
      <p className="flex items-start gap-1.5 text-sm text-slate-600">
        <WifiOff size={15} className="mt-0.5 shrink-0 text-brand-600" aria-hidden="true" /> {t('app.install.offline')}
      </p>
      <GetTheApp />
      <h2 className="font-medium text-slate-900">{t('app.install.then')}</h2>
      <PhoneNotifications installLink={false} />
    </div>
  )
}
