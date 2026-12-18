import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import api from '../services/api'
import common from './messages/common'
import nav from './messages/nav'
import punch from './messages/punch'
import kiosk from './messages/kiosk'
import login from './messages/login'
import worker from './messages/worker'
import payslip from './messages/payslip'
import offer from './messages/offer'
import join from './messages/join'
import setpassword from './messages/setpassword'   // roadmap 20
import ai from './messages/ai'
import sign from './messages/sign'             // roadmap 28 R
import advance from './messages/advance'       // roadmap 28 I: the worker's salary advance
import dashboard from './messages/dashboard'   // roadmap 29 A: the worker's own screens
import documents from './messages/documents'
import help from './messages/help'
import notify from './messages/notify'
import careers from './messages/careers'     // roadmap 29 D/E: the candidate's public pages
import referrals from './messages/referrals' // roadmap 29 F: Jobs & referrals
import gate from './messages/gate'           // roadmap 33: gate passes, visitors, the gate desk
import leaves from './messages/leaves'       // the Leaves page
import app from './messages/app'             // roadmap 34 E1: phone notifications, installing the app
import learning from './messages/learning'   // roadmap 34 J: my courses, the course player, the certificate check
import access from './messages/access'       // roadmap 34 K: the manager's access review
import field from './messages/field'         // roadmap 34 I1: field visits
import leaderboard from './messages/leaderboard'   // roadmap 43 C: My Rank
import cases from './messages/cases'             // roadmap 43 B: My Cases
import photo from './messages/photo'             // my profile photo
import profile from './messages/profile'         // My Profile and its cards
import { ALL_LANGS, LANGS } from './langs'

export { LANGS }

/* Phase 7 C: the workers' screens in English, Hindi and Arabic (right to left).
 *
 * Messages live in ./messages/<area>.js as { en: {key: text}, hi: {...}, ar: {...} },
 * keys "area.thing". t('punch.title') looks the key up in the current language,
 * then English, then shows the key itself. {name} in a text is filled from the
 * second argument: t('punch.hello', { name: 'Ravi' }).
 *
 * The language: the signed-in employee's own (saved on their account), else this
 * browser's last choice (localStorage "lang"), else the browser's language.
 */
const AREAS = [common, nav, punch, kiosk, login, worker, payslip, offer, join, setpassword, ai, sign, advance,
  dashboard, documents, help, notify, careers, referrals, gate, leaves, app, learning, access, field, leaderboard, cases, photo, profile]
const MESSAGES = Object.fromEntries(ALL_LANGS.map(({ code }) => [code, Object.assign({}, ...AREAS.map((a) => a[code] || {}))]))
// A candidate's own pages (offer / pre-boarding links) keep their language apart from the HR
// app's, so a candidate's choice on a shared computer never switches an HR tab (and back)
const isPublicPage = () => typeof window !== 'undefined' && /^\/(offer|join|sign|careers|interview|hiring\/agency)\//.test(window.location.pathname)
const KEY = isPublicPage() ? 'link-lang' : 'lang'

function initial() {
  try {
    const saved = localStorage.getItem(KEY)
    if (LANGS.some((l) => l.code === saved)) return saved
  } catch { /* private mode */ }
  const nav = (navigator.language || 'en').slice(0, 2)
  return LANGS.some((l) => l.code === nav) ? nav : 'en'
}

export function translate(lang, key, vars) {
  let text = MESSAGES[lang]?.[key] ?? MESSAGES.en[key] ?? key
  if (vars) for (const [k, v] of Object.entries(vars)) text = text.split(`{${k}}`).join(String(v ?? ''))
  return text
}

const I18nContext = createContext(null)

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(initial)
  const meta = LANGS.find((l) => l.code === lang) || LANGS[0]

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = meta.dir
  }, [lang, meta.dir])

  // Signed in: the employee's saved language wins over this browser's
  useEffect(() => {
    if (isPublicPage() || !localStorage.getItem('token')) return
    api.get('/api/auth/me').then(({ data }) => {
      if (data?.language && data.language !== lang && LANGS.some((l) => l.code === data.language)) {
        setLangState(data.language)
        try { localStorage.setItem(KEY, data.language) } catch { /* ignore */ }
      }
    }).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const setLang = useCallback((code, { save = true } = {}) => {
    if (!LANGS.some((l) => l.code === code)) return
    setLangState(code)
    try { localStorage.setItem(KEY, code) } catch { /* ignore */ }
    if (!save) return
    // Saved on the account when signed in (an employee may change their own)
    try {
      const user = JSON.parse(localStorage.getItem('user') || 'null')
      const id = user?.employee_id ?? user?.id
      if (id && localStorage.getItem('token')) api.put(`/api/employees/${id}`, { language: code }).catch(() => {})
    } catch { /* ignore */ }
  }, [])

  const value = useMemo(() => {
    const t = (key, vars) => translate(lang, key, vars)
    const fmtTime = (d) => new Date(d).toLocaleTimeString(meta.locale, { hour: '2-digit', minute: '2-digit', hour12: false })
    const fmtDate = (d, opts = { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) =>
      new Date(typeof d === 'string' && d.length === 10 ? `${d}T12:00:00` : d).toLocaleDateString(meta.locale, opts)
    const fmtNumber = (n, opts) => Number(n).toLocaleString(meta.locale, opts)
    return { lang, setLang, t, dir: meta.dir, locale: meta.locale, fmtTime, fmtDate, fmtNumber }
  }, [lang, meta, setLang])

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useI18n() {
  const ctx = useContext(I18nContext)
  if (ctx) return ctx
  // Outside the provider (tests, a stray component): English
  return { lang: 'en', setLang: () => {}, t: (k, v) => translate('en', k, v), dir: 'ltr', locale: 'en-IN',
    fmtTime: (d) => new Date(d).toLocaleTimeString(), fmtDate: (d) => new Date(d).toLocaleDateString(),
    fmtNumber: (n) => Number(n).toLocaleString() }
}

/* A small language switch: <LanguagePicker /> (compact = just the select; tiny = a code like EN on phones) */
export function LanguagePicker({ className = '', compact = false, save = true, tiny = false }) {
  const { lang, setLang, t } = useI18n()
  return (
    <label className={`inline-flex items-center gap-1.5 text-sm ${tiny ? 'relative shrink-0 rounded-lg focus-within:ring-2 focus-within:ring-brand-500' : ''} ${className}`}>
      {!compact && <span className="text-slate-500">{t('common.language')}</span>}
      {tiny && (
        <span aria-hidden="true" className="sm:hidden inline-flex items-center justify-center min-h-11 min-w-11 rounded-lg border border-slate-200 bg-white text-sm font-medium uppercase text-slate-700">{lang}</span>
      )}
      <select aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value, { save })}
        className={`rounded-md border border-slate-200 bg-white px-2 py-1 min-h-11 sm:min-h-0 text-sm text-slate-700 max-w-[7rem] sm:max-w-[11rem] ${tiny ? 'max-sm:absolute max-sm:inset-0 max-sm:w-full max-sm:opacity-0' : ''}`}>
        {LANGS.map((l) => <option key={l.code} value={l.code}>{l.name}{l.beta ? ' (beta)' : ''}</option>)}
      </select>
    </label>
  )
}
