// 34 F: every language the app knows. Locales end in -u-nu-latn so dates and amounts keep the digits 0-9.
export const ALL_LANGS = [
  { code: 'en', name: 'English', english: 'English', dir: 'ltr', locale: 'en-IN' },
  { code: 'hi', name: 'हिन्दी', english: 'Hindi', dir: 'ltr', locale: 'hi-IN' },
  { code: 'ar', name: 'العربية', english: 'Arabic', dir: 'rtl', locale: 'ar-AE-u-nu-latn' },
  { code: 'mr', name: 'मराठी', english: 'Marathi', dir: 'ltr', locale: 'mr-IN-u-nu-latn', beta: true },
  { code: 'ta', name: 'தமிழ்', english: 'Tamil', dir: 'ltr', locale: 'ta-IN-u-nu-latn', beta: true },
  { code: 'te', name: 'తెలుగు', english: 'Telugu', dir: 'ltr', locale: 'te-IN-u-nu-latn', beta: true },
  { code: 'kn', name: 'ಕನ್ನಡ', english: 'Kannada', dir: 'ltr', locale: 'kn-IN-u-nu-latn', beta: true },
  { code: 'bn', name: 'বাংলা', english: 'Bengali', dir: 'ltr', locale: 'bn-IN-u-nu-latn', beta: true },
  { code: 'ml', name: 'മലയാളം', english: 'Malayalam', dir: 'ltr', locale: 'ml-IN-u-nu-latn', beta: true },
  { code: 'ur', name: 'اردو', english: 'Urdu', dir: 'rtl', locale: 'ur-IN-u-nu-latn', beta: true },
]

// The beta languages whose texts are merged (the merge step fills this in); only these are offered
export const BETA_READY = ['mr', 'ta', 'te', 'kn', 'bn', 'ml', 'ur']

export const LANGS = ALL_LANGS.filter((l) => !l.beta || BETA_READY.includes(l.code))
export const isLang = (code) => LANGS.some((l) => l.code === code)
export const isRtl = (code) => ALL_LANGS.some((l) => l.code === code && l.dir === 'rtl')
export const dirOf = (code) => (isRtl(code) ? 'rtl' : 'ltr')
// "Hindi (हिन्दी)" for HR's lists of a person's language
export const langLabel = (code) => {
  const l = ALL_LANGS.find((x) => x.code === code)
  return !l ? code : l.code === 'en' ? l.english : `${l.english} (${l.name})`
}
