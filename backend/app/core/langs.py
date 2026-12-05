"""34 F: the app's languages, one list for every validator, right-to-left check, script and digit rule."""
import re
from typing import Literal

LANGS = ("en", "hi", "ar", "mr", "ta", "te", "kn", "bn", "ml", "ur")
Lang = Literal["en", "hi", "ar", "mr", "ta", "te", "kn", "bn", "ml", "ur"]
RTL = frozenset({"ar", "ur"})
# Texts HR writes per language (help categories, vacancies, surveys, privacy notices, courses): en / hi / ar for now
CONTENT_LANGS = ("en", "hi", "ar")
NAMES = {"en": "English", "hi": "Hindi", "ar": "Arabic", "mr": "Marathi", "ta": "Tamil", "te": "Telugu",
         "kn": "Kannada", "bn": "Bengali", "ml": "Malayalam", "ur": "Urdu"}
# PDF fonts (backend/app/fonts/<name>-Regular.ttf / -Bold.ttf) and their HarfBuzz script / language tags
FONTS = {"hi": ("NotoSansDevanagari", "deva", "hin"), "mr": ("NotoSansDevanagari", "deva", "mar"),
         "ar": ("NotoNaskhArabic", "arab", "ara"), "ur": ("NotoNaskhArabic", "arab", "urd"),
         "ta": ("NotoSansTamil", "taml", "tam"), "te": ("NotoSansTelugu", "telu", "tel"),
         "kn": ("NotoSansKannada", "knda", "kan"), "bn": ("NotoSansBengali", "beng", "ben"),
         "ml": ("NotoSansMalayalam", "mlym", "mal")}

# Letters and marks of each script (danda and Arabic punctuation left out); Python's \w misses Indic vowel signs
SCRIPTS = {
    "deva": "ऀ-ॣ०-ॿ", "beng": "ঀ-৿", "taml": "஀-௿", "telu": "ఀ-౿",
    "knda": "ಀ-೿", "mlym": "ഀ-ൿ",
    "arab": "ؐ-ؚؠ-ٟ٠-٩ٮ-ۓە-ۿݐ-ݿ",
}
LETTERS = "".join(SCRIPTS.values()) + "‌‍"
WORD = re.compile(rf"[\w{LETTERS}]+")
SCRIPT_LANG = {"beng": "bn", "taml": "ta", "telu": "te", "knda": "kn", "mlym": "ml"}
URDU_ONLY = re.compile("[ٹڈڑںھہےۓ]")   # ٹ ڈ ڑ ں ھ ہ ے ۓ
_SCRIPT_RE = {k: re.compile(f"[{v}]") for k, v in SCRIPTS.items()}

# Native digits to 0-9: Devanagari, Bengali, Tamil, Telugu, Kannada, Malayalam, Arabic-Indic, Extended Arabic-Indic
DIGITS = str.maketrans("०१२३४५६७८९০১২৩৪৫৬৭৮৯௦௧௨௩௪௫௬௭௮௯౦౧౨౩౪౫౬౭౮౯೦೧೨೩೪೫೬೭೮೯൦൧൨൩൪൫൬൭൮൯٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
                       "0123456789" * 8)

# A few words people type, by meaning (the WhatsApp menu, yes / no, dates); en / hi / ar stay where they were
WORDS = {
    "hello": {"नमस्कार", "வணக்கம்", "నమస్కారం", "నమస్తే", "ನಮಸ್ಕಾರ", "ನಮಸ್ತೆ", "নমস্কার", "হ্যালো", "আদাব",
              "നമസ്കാരം", "ഹലോ", "سلام", "ہیلو", "آداب"},
    "menu": {"मेनू", "மெனு", "మెనూ", "మెను", "ಮೆನು", "মেনু", "മെനു", "مینو"},
    "yes": {"हो", "होय", "ஆம்", "சரி", "అవును", "సరే", "ಹೌದು", "ಸರಿ", "হ্যাঁ", "হাঁ", "അതെ", "ശരി", "ہاں", "جی"},
    "no": {"नाही", "नको", "இல்லை", "வேண்டாம்", "లేదు", "వద్దు", "ಇಲ್ಲ", "ಬೇಡ", "না", "ഇല്ല", "വേണ്ട", "نہیں"},
    "today": {"आज", "இன்று", "ఈరోజు", "ಇಂದು", "ಇವತ್ತು", "আজ", "ഇന്ന്", "آج"},
    "tomorrow": {"उद्या", "நாளை", "రేపు", "ನಾಳೆ", "আগামীকাল", "কাল", "നാളെ", "کل"},
    "payslip": {"पगार", "சம்பளம்", "జీతం", "ಸಂಬಳ", "বেতন", "ശമ്പളം", "تنخواہ"},
    "leave": {"रजा", "விடுப்பு", "லீவு", "సెలవు", "లీవ్", "ರಜೆ", "ছুটি", "അവധി", "ലീവ്", "چھٹی"},
}


def norm(lang: str | None, default: str = "en") -> str:
    return lang if lang in LANGS else default


def is_rtl(lang: str | None) -> bool:
    return lang in RTL


def direction(lang: str | None) -> str:
    return "rtl" if lang in RTL else "ltr"


def script_lang(text: str | None, saved: str | None = None) -> str | None:
    """The language a text is written in, by its script; Devanagari / Arabic script use the saved mr / ur."""
    counts = {k: len(r.findall(text or "")) for k, r in _SCRIPT_RE.items()}
    script, n = max(counts.items(), key=lambda kv: kv[1])
    if not n:
        return None
    if script == "deva":
        return "mr" if saved == "mr" else "hi"
    if script == "arab":
        return "ur" if saved == "ur" or URDU_ONLY.search(text or "") else "ar"
    return SCRIPT_LANG[script]
