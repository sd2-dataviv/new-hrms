import { useQueryClient } from '@tanstack/react-query'
import { Lock, Eye, CheckCircle2, CalendarClock, Clock, FileEdit, EyeOff, CheckSquare, Square } from 'lucide-react'
import { useI18n } from '../i18n'

/* Phase 16 A: what the survey screens share (pages/Surveys.jsx, SurveyAnswer.jsx, SurveysAdmin.jsx, SurveyResults.jsx,
 * components/SurveyCard.jsx). The people answering are often shop-floor workers on a phone in Hindi or Arabic, so their
 * screens' words are here in three languages (the HR screens are English). The server keeps the rule of 5 and anonymity;
 * these only show what it sends. */

export const MIN_GROUP = 5
export const FEWER = 'Fewer than 5 answers'

const S = {
  en: {
    my_title: 'My Surveys', my_intro: 'Short surveys from HR. Your honest answers help make work better.',
    to_answer: 'To Answer', answered: 'Answered', missed: 'Closed Before You Answered', none_open: 'No Surveys to Answer Right Now',
    none_open_hint: 'When HR asks for your views, the survey shows up here and in your Inbox.',
    questions: '{n} questions', question_1: '1 question', closes: 'Closes {day}', closed: 'Closed',
    anonymous: 'Anonymous', named: 'Named',
    anon_banner: 'This survey is anonymous. Nobody, not even HR, can see what you answered. Results are only shown for groups of 5 or more.',
    named_banner: 'This survey is NOT anonymous: HR will see your name with your answers.',
    required: 'Required', optional: 'Optional', answer_this: 'Please answer this question',
    fix_above: 'Some questions need an answer. They are marked in red.',
    submit: 'Send My Answers', sending: 'Sending…', thanks: 'Thank you! Your answers have been sent.',
    thanks_anon: 'They are anonymous: nobody can see which answers are yours.',
    already: 'You have already answered this survey. Answers can’t be changed after sending.',
    closed_note: 'This survey is closed.', not_open: 'This survey hasn’t opened yet.',
    back: 'My Surveys', open_it: 'Answer Now',
    not_likely: 'Not at all likely', very_likely: 'Extremely likely',
    choose_one: 'Choose one', choose_any: 'Choose all that apply', type_here: 'Type your answer (optional)',
    type_here_req: 'Type your answer', chars_left: '{n} characters left',
    r1: 'Strongly disagree', r2: 'Disagree', r3: 'Neutral', r4: 'Agree', r5: 'Strongly agree',
    preview: 'Preview: you are not in this survey’s audience, so you can’t answer it.',
    card_one: 'A survey is waiting for your answers', card_many: '{n} surveys are waiting for your answers',
    could_not: 'Could not send your answers', progress: '{a} of {n} answered',
    answer_one: 'Answer at least one question',
  },
  hi: {
    my_title: 'मेरे सर्वे', my_intro: 'HR के छोटे सर्वे। आपके सच्चे जवाब काम को बेहतर बनाने में मदद करते हैं।',
    to_answer: 'जवाब देने हैं', answered: 'जवाब दिए', missed: 'आपके जवाब से पहले बंद हो गए', none_open: 'अभी कोई सर्वे नहीं है।',
    none_open_hint: 'जब HR आपकी राय पूछेगा, सर्वे यहाँ और आपके इनबॉक्स में दिखेगा।',
    questions: '{n} सवाल', question_1: '1 सवाल', closes: '{day} को बंद होगा', closed: 'बंद',
    anonymous: 'गुमनाम', named: 'नाम के साथ',
    anon_banner: 'यह सर्वे गुमनाम है। कोई भी, HR भी नहीं, देख सकता कि आपने क्या जवाब दिया। नतीजे सिर्फ़ 5 या ज़्यादा लोगों के समूह के दिखाए जाते हैं।',
    named_banner: 'यह सर्वे गुमनाम नहीं है: HR आपके जवाबों के साथ आपका नाम देखेगा।',
    required: 'ज़रूरी', optional: 'वैकल्पिक', answer_this: 'कृपया इस सवाल का जवाब दें',
    fix_above: 'कुछ सवालों के जवाब बाकी हैं। वे लाल रंग में दिखाए गए हैं।',
    submit: 'मेरे जवाब भेजें', sending: 'भेजा जा रहा है…', thanks: 'धन्यवाद! आपके जवाब भेज दिए गए हैं।',
    thanks_anon: 'जवाब गुमनाम हैं: कोई नहीं देख सकता कि कौन-से जवाब आपके हैं।',
    already: 'आप इस सर्वे का जवाब दे चुके हैं। भेजने के बाद जवाब बदले नहीं जा सकते।',
    closed_note: 'यह सर्वे बंद हो गया है।', not_open: 'यह सर्वे अभी शुरू नहीं हुआ है।',
    back: 'मेरे सर्वे', open_it: 'अभी जवाब दें',
    not_likely: 'बिल्कुल नहीं', very_likely: 'बहुत ज़्यादा',
    choose_one: 'एक चुनें', choose_any: 'जितने लागू हों, सब चुनें', type_here: 'अपना जवाब लिखें (वैकल्पिक)',
    type_here_req: 'अपना जवाब लिखें', chars_left: '{n} अक्षर बाकी',
    r1: 'पूरी तरह असहमत', r2: 'असहमत', r3: 'न सहमत न असहमत', r4: 'सहमत', r5: 'पूरी तरह सहमत',
    preview: 'झलक: आप इस सर्वे में शामिल नहीं हैं, इसलिए जवाब नहीं दे सकते।',
    card_one: 'एक सर्वे आपके जवाब का इंतज़ार कर रहा है', card_many: '{n} सर्वे आपके जवाब का इंतज़ार कर रहे हैं',
    could_not: 'आपके जवाब नहीं भेजे जा सके', progress: '{n} में से {a} के जवाब दिए',
  },
  ar: {
    my_title: 'استبياناتي', my_intro: 'استبيانات قصيرة من الموارد البشرية. إجاباتك الصادقة تساعد على تحسين العمل.',
    to_answer: 'بانتظار إجابتك', answered: 'تمت الإجابة', missed: 'أُغلقت قبل أن تجيب', none_open: 'لا توجد استبيانات الآن.',
    none_open_hint: 'عندما تطلب الموارد البشرية رأيك، يظهر الاستبيان هنا وفي صندوق الوارد.',
    questions: '{n} أسئلة', question_1: 'سؤال واحد', closes: 'يُغلق في {day}', closed: 'مُغلق',
    anonymous: 'مجهول الهوية', named: 'بالاسم',
    anon_banner: 'هذا الاستبيان مجهول الهوية. لا أحد، ولا حتى الموارد البشرية، يمكنه معرفة إجاباتك. تُعرض النتائج فقط للمجموعات المكوّنة من 5 أشخاص أو أكثر.',
    named_banner: 'هذا الاستبيان ليس مجهول الهوية: سترى الموارد البشرية اسمك مع إجاباتك.',
    required: 'مطلوب', optional: 'اختياري', answer_this: 'يرجى الإجابة على هذا السؤال',
    fix_above: 'بعض الأسئلة تحتاج إلى إجابة، وهي مميزة باللون الأحمر.',
    submit: 'أرسل إجاباتي', sending: 'جارٍ الإرسال…', thanks: 'شكرًا لك! تم إرسال إجاباتك.',
    thanks_anon: 'إجاباتك مجهولة الهوية: لا أحد يستطيع معرفة أي الإجابات لك.',
    already: 'لقد أجبت على هذا الاستبيان. لا يمكن تغيير الإجابات بعد الإرسال.',
    closed_note: 'هذا الاستبيان مُغلق.', not_open: 'لم يبدأ هذا الاستبيان بعد.',
    back: 'استبياناتي', open_it: 'أجب الآن',
    not_likely: 'غير محتمل إطلاقًا', very_likely: 'محتمل جدًا',
    choose_one: 'اختر واحدًا', choose_any: 'اختر كل ما ينطبق', type_here: 'اكتب إجابتك (اختياري)',
    type_here_req: 'اكتب إجابتك', chars_left: 'متبقٍ {n} حرفًا',
    r1: 'لا أوافق بشدة', r2: 'لا أوافق', r3: 'محايد', r4: 'أوافق', r5: 'أوافق بشدة',
    preview: 'معاينة: أنت لست ضمن جمهور هذا الاستبيان، لذا لا يمكنك الإجابة.',
    card_one: 'استبيان بانتظار إجاباتك', card_many: '{n} استبيانات بانتظار إجاباتك',
    could_not: 'تعذّر إرسال إجاباتك', progress: 'تمت الإجابة على {a} من {n}',
  },
}

// The survey screens' words in the person's language (English when a word is missing)
export function useSurveyT() {
  const { lang, dir } = useI18n()
  const st = (key, vars) => {
    let text = S[lang]?.[key] ?? S.en[key] ?? key
    if (vars) for (const [k, v] of Object.entries(vars)) text = text.split(`{${k}}`).join(String(v ?? ''))
    return text
  }
  return { st, lang, dir }
}

// A question's (or a choice's) text in this language, else English, else whatever there is
export function pickText(texts, lang) {
  if (typeof texts === 'string') return texts
  const t = texts || {}
  return (t[lang] || '').trim() || (t.en || '').trim() || Object.values(t).find((v) => String(v || '').trim()) || ''
}

export function dayText(iso, locale) {
  if (!iso) return ''
  const d = new Date(`${String(iso).slice(0, 10)}T12:00:00`)
  if (Number.isNaN(d.getTime())) return String(iso)
  return d.toLocaleDateString(locale || undefined, { day: 'numeric', month: 'short', ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) })
}

// After anything changed: every list and page that shows a survey refreshed
export const SURVEY_KEYS = [['surveys-me'], ['survey-count'], ['survey'], ['surveys-admin'], ['survey-admin'], ['survey-results'],
  ['inbox'], ['inbox-count']]
export function useSurveyRefresh() {
  const qc = useQueryClient()
  return () => { for (const key of SURVEY_KEYS) qc.invalidateQueries({ queryKey: key }) }
}

/* ─────────────────────────────────────────────────────────────── labels and badges (an icon and words, never colour alone) */

export const KIND_LABEL = { pulse: 'Pulse', enps: 'eNPS', engagement: 'Engagement', custom: 'Custom' }
export const QUESTION_KINDS = [['rating', 'Rating 1–5 (disagree → agree)'], ['enps', 'eNPS 0–10 (how likely to recommend)'],
  ['single', 'One choice'], ['multi', 'Several choices'], ['text', 'Text answer']]
export const REPEAT_LABEL = { none: 'Once', monthly: 'Every month', quarterly: 'Every quarter' }
export const WORKER_TYPES = [['all', 'Everyone'], ['worker', 'Shop floor only'], ['staff', 'Staff only']]

const STATUS = {
  draft: ['Draft', 'bg-slate-100 text-slate-700', FileEdit],
  scheduled: ['Scheduled', 'bg-violet-50 text-violet-800', CalendarClock],
  open: ['Open', 'bg-sky-50 text-sky-800', Clock],
  closed: ['Closed', 'bg-slate-100 text-slate-600', CheckCircle2],
}
export function SurveyStatus({ status, testid }) {
  const [label, tone, Icon] = STATUS[status] || [status, 'bg-slate-100 text-slate-700', Clock]
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${tone}`} data-testid={testid}>
      <Icon size={11} aria-hidden="true" /> {label}
    </span>
  )
}

export function AnonBadge({ anonymous, label }) {
  return anonymous ? (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap bg-emerald-50 text-emerald-800">
      <Lock size={11} aria-hidden="true" /> {label || 'Anonymous'}
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap bg-amber-50 text-amber-800">
      <Eye size={11} aria-hidden="true" /> {label || 'Named'}
    </span>
  )
}

// "Fewer than 5 answers": a group, a question or the whole survey held back to keep the answers anonymous
export function HiddenNote({ text = FEWER, testid, compact = false }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-slate-500 ${compact ? 'text-xs' : 'text-sm'}`} data-testid={testid}>
      <EyeOff size={compact ? 12 : 14} aria-hidden="true" /> {text}
    </span>
  )
}

/* ─────────────────────────────────────────────────────────────── the answer inputs (big buttons for phones) */

const btn = (on) => `min-h-11 rounded-lg border px-1 py-1.5 text-center leading-tight transition focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30 disabled:opacity-60 ${
  on ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`

// Rating 1-5: strongly disagree ... strongly agree; five buttons in a row with the words under the number
export function LikertScale({ id, name, value, onChange, disabled, error }) {
  const { st } = useSurveyT()
  return (
    <div role="radiogroup" aria-label={name} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined}
      className="grid grid-cols-5 gap-1.5" data-testid={id}>
      {[1, 2, 3, 4, 5].map((v) => {
        const on = Number(value) === v
        return (
          <button key={v} type="button" role="radio" aria-checked={on} disabled={disabled} id={v === 1 ? id : undefined}
            aria-label={`${v}: ${st(`r${v}`)}`} onClick={() => onChange(v)} data-testid={`${id}-${v}`} className={btn(on)}>
            <span className="block text-sm font-semibold tabular-nums">{v}</span>
            <span className="block text-[10px] sm:text-[11px] break-words">{st(`r${v}`)}</span>
          </button>
        )
      })}
    </div>
  )
}

// eNPS 0-10: two rows on a phone (0-5, 6-10), one row from the small breakpoint
export function EnpsScale({ id, name, value, onChange, disabled, error }) {
  const { st } = useSurveyT()
  return (
    <div>
      <div role="radiogroup" aria-label={name} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined}
        className="grid grid-cols-6 sm:grid-cols-11 gap-1.5" data-testid={id}>
        {Array.from({ length: 11 }, (_, v) => {
          const on = value !== '' && value != null && Number(value) === v
          return (
            <button key={v} type="button" role="radio" aria-checked={on} disabled={disabled} id={v === 0 ? id : undefined}
              aria-label={v === 0 ? `0: ${st('not_likely')}` : v === 10 ? `10: ${st('very_likely')}` : String(v)}
              onClick={() => onChange(v)} data-testid={`${id}-${v}`} className={`${btn(on)} text-base font-semibold tabular-nums`}>
              {v}
            </button>
          )
        })}
      </div>
      <div className="mt-1 flex justify-between gap-2 text-[11px] text-slate-500">
        <span>0 = {st('not_likely')}</span><span className="text-end">10 = {st('very_likely')}</span>
      </div>
    </div>
  )
}

// One or several choices: a full-width row each (easy to tap), a tick and the words
export function ChoiceList({ id, name, options, value, onChange, multi, disabled, error, lang }) {
  const chosen = new Set(multi ? (value || []) : value ? [value] : [])
  const Icon = multi ? CheckSquare : CheckCircle2
  return (
    <div role={multi ? 'group' : 'radiogroup'} aria-label={name} aria-invalid={error ? true : undefined}
      aria-describedby={error ? `${id}-error` : undefined} className="grid gap-1.5" data-testid={id}>
      {options.map((o, i) => {
        const on = chosen.has(o.key)
        const toggle = () => {
          if (!multi) return onChange(o.key)
          const n = new Set(chosen)
          on ? n.delete(o.key) : n.add(o.key)
          onChange(options.map((x) => x.key).filter((k) => n.has(k)))
        }
        return (
          <button key={o.key} type="button" role={multi ? 'checkbox' : 'radio'} aria-checked={on} disabled={disabled}
            id={i === 0 ? id : undefined} onClick={toggle} data-testid={`${id}-${o.key}`}
            className={`min-h-11 w-full rounded-lg border px-3 py-2 text-start text-sm flex items-center gap-2 transition focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/30 disabled:opacity-60 ${
              on ? 'border-brand-600 bg-brand-50 text-brand-900 font-medium' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}>
            {on ? <Icon size={16} className="text-brand-600 shrink-0" aria-hidden="true" />
              : multi ? <Square size={16} className="text-slate-400 shrink-0" aria-hidden="true" />
                : <span className="h-4 w-4 rounded-full border-2 border-slate-300 shrink-0" aria-hidden="true" />}
            <span className="min-w-0 break-words" dir="auto">{pickText(o.texts || o.text, lang)}</span>
          </button>
        )
      })}
    </div>
  )
}

/* ─────────────────────────────────────────────────────────────── results bits */

// A horizontal bar with the count and %: the words and numbers carry the meaning, the bar is extra
export function SpreadBar({ label, count, pct, tone = 'bg-brand-500', testid }) {
  const v = Math.max(0, Math.min(100, Number(pct) || 0))
  return (
    <div className="grid grid-cols-[minmax(0,8rem)_1fr_auto] sm:grid-cols-[minmax(0,11rem)_1fr_auto] items-center gap-2 text-sm" data-testid={testid}>
      <span className="truncate text-slate-700" dir="auto" title={label}>{label}</span>
      <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden" aria-hidden="true">
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${v}%` }} />
      </div>
      <span className="tabular-nums text-xs text-slate-600 w-16 text-end">{count} · {v}%</span>
    </div>
  )
}

export const enpsTone = (score) => (score == null ? 'text-slate-500' : score >= 30 ? 'text-emerald-700' : score >= 0 ? 'text-amber-700' : 'text-red-700')
export const enpsWords = (score) => (score == null ? '' : score >= 30 ? 'Good' : score >= 0 ? 'Fair' : 'Needs attention')
