import { useEffect, useState } from 'react'
import { Download } from 'lucide-react'
import { useI18n } from '../i18n'

/* "Install app": shown when the browser offers to install the HRMS as an app
 * (Chrome/Edge/Android fire beforeinstallprompt). Hidden once installed, and
 * when already running as the installed app. iPhone users install from
 * Safari's Share menu > "Add to Home Screen" instead; there is no prompt event. */
export default function InstallAppButton() {
  const { t } = useI18n()
  const [prompt, setPrompt] = useState(null)

  useEffect(() => {
    const offer = (e) => { e.preventDefault(); setPrompt(e) }
    const done = () => setPrompt(null)
    window.addEventListener('beforeinstallprompt', offer)
    window.addEventListener('appinstalled', done)
    return () => {
      window.removeEventListener('beforeinstallprompt', offer)
      window.removeEventListener('appinstalled', done)
    }
  }, [])

  if (!prompt) return null
  return (
    <button type="button" data-testid="install-app"
      onClick={async () => { prompt.prompt(); await prompt.userChoice.catch(() => {}); setPrompt(null) }}
      className="flex items-center gap-1.5 rounded-lg border border-brand-200 bg-brand-50 px-3 py-1.5 text-sm font-medium text-brand-700 hover:bg-brand-100">
      <Download size={15} /> <span className="hidden sm:inline">{t('app.install.button')}</span>
    </button>
  )
}
