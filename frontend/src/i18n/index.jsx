import { useQuery } from '@tanstack/react-query'
import { Fragment, createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import api from '../services/api'
import { ALL_LANGS, LANGS } from './langs'
import en from 'virtual:messages/en'          // 49 C3: English is in the main script; the other languages load on demand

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
const LOADERS = {
  hi: () => import('virtual:messages/hi'), ar: () => import('virtual:messages/ar'), mr: () => import('virtual:messages/mr'),
  ta: () => import('virtual:messages/ta'), te: () => import('virtual:messages/te'), kn: () => import('virtual:messages/kn'),
  bn: () => import('virtual:messages/bn'), ml: () => import('virtual:messages/ml'), ur: () => import('virtual:messages/ur'),
}
const MESSAGES = { en }
// the texts of one language, loaded once; when it can't be loaded (offline) English shows
export function loadLang(code) {
  if (MESSAGES[code] || !LOADERS[code]) return Promise.resolve()
  return LOADERS[code]().then((m) => { MESSAGES[code] = m.default }, () => {})
}
// A candidate's own pages (offer / pre-boarding links) keep their language apart from the HR
// app's, so a candidate's choice on a shared computer never switches an HR tab (and back)
const isPublicPage = () => typeof window !== 'undefined' && /^\/(offer|join|sign|task|careers|interview|hiring\/agency)\//.test(window.location.pathname)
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

// A translated text with React nodes in its {placeholders}: fillParts(t('x.y'), { name: <bdi>{name}</bdi> })
export const fillParts = (text, vars) => String(text).split(/(\{\w+\})/).map((p, i) => {
  const k = /^\{(\w+)\}$/.exec(p)?.[1]
  return k && k in vars ? <Fragment key={i}>{vars[k]}</Fragment> : p
})

const I18nContext = createContext(null)

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(initial)
  const [ready, setReady] = useState(() => !!MESSAGES[lang])
  // a language is shown once its texts are here (no flash of English)
  const show = useCallback((code) => loadLang(code).then(() => setLangState(code)), [])
  useEffect(() => { loadLang(lang).then(() => setReady(true)) }, [])   // eslint-disable-line react-hooks/exhaustive-deps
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
        show(data.language)
        try { localStorage.setItem(KEY, data.language) } catch { /* ignore */ }
      }
    }).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const setLang = useCallback((code, { save = true } = {}) => {
    if (!LANGS.some((l) => l.code === code)) return
    show(code)
    try { localStorage.setItem(KEY, code) } catch { /* ignore */ }
    if (!save) return
    // Saved on the account when signed in (an employee may change their own)
    try {
      const user = JSON.parse(localStorage.getItem('user') || 'null')
      const id = user?.employee_id ?? user?.id
      if (id && localStorage.getItem('token')) api.put(`/api/employees/${id}`, { language: code }).catch(() => {})
    } catch { /* ignore */ }
  }, [show])

  const value = useMemo(() => {
    const t = (key, vars) => translate(lang, key, vars)
    const fmtTime = (d) => new Date(d).toLocaleTimeString(meta.locale, { hour: '2-digit', minute: '2-digit', hour12: false })
    const fmtDate = (d, opts = { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) =>
      new Date(typeof d === 'string' && d.length === 10 ? `${d}T12:00:00` : d).toLocaleDateString(meta.locale, opts)
    const fmtNumber = (n, opts) => Number(n).toLocaleString(meta.locale, opts)
    return { lang, setLang, t, dir: meta.dir, locale: meta.locale, fmtTime, fmtDate, fmtNumber }
  }, [lang, meta, setLang])

  return ready ? <I18nContext.Provider value={value}>{children}</I18nContext.Provider> : null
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
  // 53: signed in, only the languages the company offers (the menu's /api/plan; read here, never fetched)
  const { data: plan } = useQuery({ queryKey: ['plan'], queryFn: () => null, enabled: false })
  const offered = save && Array.isArray(plan?.languages) ? plan.languages : null
  const shown = offered ? LANGS.filter((l) => offered.includes(l.code) || l.code === lang) : LANGS
  return (
    <label className={`inline-flex items-center gap-1.5 text-sm ${tiny ? 'relative shrink-0 rounded-lg focus-within:ring-2 focus-within:ring-brand-500' : ''} ${className}`}>
      {!compact && <span className="text-slate-500">{t('common.language')}</span>}
      {tiny && (
        <span aria-hidden="true" className="sm:hidden inline-flex items-center justify-center min-h-11 min-w-11 rounded-lg border border-slate-200 bg-white text-sm font-medium uppercase text-slate-700">{lang}</span>
      )}
      <select aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value, { save })}
        className={`rounded-md border border-slate-200 bg-white px-2 py-1 min-h-11 sm:min-h-0 text-sm text-slate-700 max-w-[7rem] sm:max-w-[11rem] ${tiny ? 'max-sm:absolute max-sm:inset-0 max-sm:w-full max-sm:opacity-0' : ''}`}>
        {shown.map((l) => <option key={l.code} value={l.code}>{l.name}{l.beta ? ' (beta)' : ''}</option>)}
      </select>
    </label>
  )
}
