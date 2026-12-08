import { useEffect, useId, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, Check, Loader2, LogOut, Languages } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { dirOf } from '../i18n/langs'
import { splitErrors, FormError } from './expenseCommon'

/* Phase 17 C: the privacy notice (DPDP Act 2023). Wraps the signed-in pages: when HR has published a notice
 * that I haven't agreed to yet, a full-screen dialog in my language lists what is collected and why, with the
 * optional choices, and "I agree". Otherwise (no notice in force, already agreed, or the check failed) it
 * just renders the page. Keyboard: focus stays in the dialog (Tab / Shift+Tab), the heading is read first. */

const UI = {
  en: { needed: 'Needed for your work', optional: 'Optional: your choice', agree: 'I agree', saving: 'Saving…',
        signOut: 'Sign out', language: 'Language', version: 'Version', title: 'Privacy notice',
        more: 'You can download your data or withdraw an optional choice later from Privacy.', done: 'Thank you. Your answer is saved.' },
  hi: { needed: 'आपके काम के लिए ज़रूरी', optional: 'वैकल्पिक: आपकी मर्ज़ी', agree: 'मैं सहमत हूँ', saving: 'सहेजा जा रहा है…',
        signOut: 'साइन आउट', language: 'भाषा', version: 'संस्करण', title: 'गोपनीयता सूचना',
        more: 'आप बाद में "गोपनीयता" से अपना डेटा डाउनलोड कर सकते हैं या कोई वैकल्पिक सहमति वापस ले सकते हैं।', done: 'धन्यवाद। आपका उत्तर सहेज लिया गया।' },
  ar: { needed: 'مطلوب لعملك', optional: 'اختياري: حسب رغبتك', agree: 'أوافق', saving: 'جارٍ الحفظ…',
        signOut: 'تسجيل الخروج', language: 'اللغة', version: 'الإصدار', title: 'إشعار الخصوصية',
        more: 'يمكنك لاحقاً تنزيل بياناتك أو سحب أي اختيار اختياري من صفحة الخصوصية.', done: 'شكراً. تم حفظ إجابتك.' },
}
const LANG_NAMES = [['en', 'English'], ['hi', 'हिन्दी'], ['ar', 'العربية']]
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

export function useConsentStatus(lang) {
  return useQuery({
    queryKey: ['privacy-me', lang || ''],
    queryFn: () => api.get('/api/privacy/me', { params: lang ? { lang } : undefined }).then((r) => r.data),
    staleTime: 5 * 60 * 1000,
    retry: false,
    placeholderData: (prev) => prev,          // switching the language keeps the dialog up while it loads
  })
}

function ConsentDialog({ status, lang, setLang }) {
  const qc = useQueryClient()
  const { logout } = useAuth()
  const notice = status.notice
  const ui = UI[lang] || UI.en
  const dir = dirOf(lang)
  const ids = useId()
  const titleId = `${ids}-title`
  const bodyId = `${ids}-body`
  const box = useRef(null)
  const heading = useRef(null)
  const optional = notice.purposes.filter((p) => !p.required)
  const [chosen, setChosen] = useState(() => {
    const prev = new Set(status.record?.purposes || [])
    return Object.fromEntries(optional.map((p) => [p.key, prev.has(p.key) || !!status.current?.[p.key]]))
  })
  const [error, setError] = useState('')

  useEffect(() => {
    const before = document.activeElement
    heading.current?.focus()
    const html = document.documentElement
    const prevOverflow = html.style.overflow
    html.style.overflow = 'hidden'
    return () => {
      html.style.overflow = prevOverflow
      if (before && typeof before.focus === 'function') before.focus()
    }
  }, [])

  const onKeyDown = (e) => {
    if (e.key !== 'Tab' || !box.current) return
    const items = [...box.current.querySelectorAll(FOCUSABLE)].filter((el) => el.offsetParent !== null || el === document.activeElement)
    if (!items.length) return
    const first = items[0]
    const last = items[items.length - 1]
    if (e.shiftKey && (document.activeElement === first || document.activeElement === heading.current)) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault()
      first.focus()
    }
  }

  const agree = useMutation({
    mutationFn: () => api.post('/api/privacy/me/accept', {
      version: notice.version, purposes: Object.entries(chosen).filter(([, v]) => v).map(([k]) => k),
    }).then((r) => r.data),
    onSuccess: () => {
      toast.success(ui.done)
      qc.invalidateQueries({ queryKey: ['privacy-me'] })
      qc.invalidateQueries({ queryKey: ['profile-me'] })
    },
    onError: (e) => {
      const r = splitErrors(e, [], 'Could not save your answer')
      setError(r.toast)
      if (e?.response?.status === 422) qc.invalidateQueries({ queryKey: ['privacy-me'] })   // the notice changed
    },
  })

  return (
    <div className="fixed inset-0 z-[100] bg-slate-900/60 flex items-stretch sm:items-center justify-center sm:p-4"
      data-testid="consent-gate">
      <div ref={box} role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={bodyId} dir={dir} lang={lang}
        onKeyDown={onKeyDown}
        className="bg-white w-full sm:max-w-xl sm:rounded-xl shadow-xl flex flex-col max-h-full sm:max-h-[90dvh]">
        <div className="px-4 pt-4 pb-3 border-b border-slate-100 flex items-start gap-3">
          <ShieldCheck size={22} className="mt-0.5 text-brand-600 shrink-0" aria-hidden="true" />
          <div className="min-w-0 flex-1">
            <p className="text-xs font-medium text-slate-500">{ui.title} · {ui.version} {notice.version}</p>
            <h2 id={titleId} ref={heading} tabIndex={-1} className="text-lg font-semibold text-slate-900 break-words outline-none"
              data-testid="consent-title">
              {notice.title}
            </h2>
          </div>
          <label className="inline-flex items-center gap-1 text-sm shrink-0">
            <Languages size={15} className="text-slate-500" aria-hidden="true" />
            <span className="sr-only">{ui.language}</span>
            <select value={lang} onChange={(e) => setLang(e.target.value)} data-testid="consent-lang"
              className="rounded-md border border-slate-200 bg-white px-2 py-1 min-h-11 sm:min-h-0 text-sm">
              {LANG_NAMES.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </select>
          </label>
        </div>
        <div className="px-4 py-3 overflow-y-auto flex-1 space-y-3">
          <p id={bodyId} className="text-sm text-slate-700 whitespace-pre-line break-words" data-testid="consent-body">{notice.body}</p>
          <ul className="space-y-2" data-testid="consent-purposes">
            {notice.purposes.map((p) => (
              <li key={p.key} className="rounded-lg border border-slate-200 p-3" data-testid={`consent-purpose-${p.key}`}>
                {p.required ? (
                  <div className="flex items-start gap-2">
                    <Check size={18} className="mt-0.5 text-emerald-600 shrink-0" aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="text-sm text-slate-900 break-words">{p.label}</p>
                      <p className="text-xs text-slate-500">{ui.needed}</p>
                    </div>
                  </div>
                ) : (
                  <label className="flex items-start gap-2 cursor-pointer min-h-11 sm:min-h-0">
                    <input type="checkbox" className="mt-1 h-5 w-5 shrink-0" checked={!!chosen[p.key]}
                      onChange={(e) => setChosen({ ...chosen, [p.key]: e.target.checked })}
                      data-testid={`consent-opt-${p.key}`} />
                    <span className="min-w-0">
                      <span className="block text-sm text-slate-900 break-words">{p.label}</span>
                      <span className="block text-xs text-slate-500">{ui.optional}</span>
                    </span>
                  </label>
                )}
              </li>
            ))}
          </ul>
          <p className="text-xs text-slate-500">{ui.more}</p>
          <FormError text={error} testid="consent-error" />
        </div>
        <div className="px-4 py-3 border-t border-slate-100 flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
          <button type="button" className="btn-secondary min-h-11 sm:min-h-0" onClick={() => logout?.()} data-testid="consent-signout">
            <LogOut size={15} aria-hidden="true" /> {ui.signOut}
          </button>
          <button type="button" className="btn-primary min-h-11 sm:min-h-0" onClick={() => { setError(''); agree.mutate() }}
            disabled={agree.isPending} data-testid="consent-agree">
            {agree.isPending ? <Loader2 size={15} className="animate-spin" aria-hidden="true" /> : <Check size={15} aria-hidden="true" />}
            {agree.isPending ? ui.saving : ui.agree}
          </button>
        </div>
      </div>
    </div>
  )
}

export default function ConsentGate({ children }) {
  const { lang: appLang } = useI18n()
  const [lang, setLang] = useState(null)
  const shown = lang || (['en', 'hi', 'ar'].includes(appLang) ? appLang : 'en')
  const q = useConsentStatus(lang)
  // Until it answers (or if it fails) the page shows: the gate never locks anyone out by mistake
  if (!q.data?.required || !q.data?.notice) return children ?? null
  return <ConsentDialog key={q.data.notice.version} status={q.data} lang={lang || q.data.language || shown} setLang={setLang} />
}
