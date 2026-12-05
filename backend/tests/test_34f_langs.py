"""34 F: one language list for the app, right to left, script detection, native digits, the privacy
filter in the new scripts, the merged texts, WhatsApp limits, and English for a text a language lacks.

    pytest tests/test_34f_langs.py -v
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

import re
from datetime import date
from types import SimpleNamespace

import pytest
from pydantic import BaseModel, ValidationError

from app.core import langs
from app.core.langs import DIGITS, LANGS, LETTERS, RTL, WORDS, Lang, direction, norm, script_lang
from app.mcp import titles
from app.services import careers, meera, messaging, payslip_pdf, recruit_texts, resume_parse, surveys, wa_selfservice

pytestmark = pytest.mark.unit

NEW = ("mr", "ta", "te", "kn", "bn", "ml", "ur")


def test_one_list_of_ten_languages():
    assert LANGS == ("en", "hi", "ar", *NEW)
    assert RTL == {"ar", "ur"}
    assert set(langs.NAMES) == set(LANGS)
    assert set(LANGS) - {"en"} <= set(langs.FONTS)
    assert direction("ur") == direction("ar") == "rtl"
    assert direction("hi") == direction("ta") == direction(None) == "ltr"
    assert norm("ml") == "ml" and norm("xx") == "en" and norm(None) == "en"


def test_validators_take_the_new_codes():
    class M(BaseModel):
        language: Lang

    assert M(language="bn").language == "bn"
    with pytest.raises(ValidationError):
        M(language="fr")


@pytest.mark.parametrize("text,saved,want", [
    ("வணக்கம், எனக்கு விடுப்பு வேண்டும்", None, "ta"),
    ("నాకు సెలవు కావాలి", None, "te"),
    ("ನನಗೆ ರಜೆ ಬೇಕು", None, "kn"),
    ("আমার ছুটি দরকার", None, "bn"),
    ("എനിക്ക് അവധി വേണം", None, "ml"),
    ("मुझे छुट्टी चाहिए", None, "hi"),
    ("मला रजा हवी आहे", "mr", "mr"),          # Devanagari: Marathi only when saved
    ("मला रजा हवी आहे", "hi", "hi"),
    ("أريد إجازة غدا", None, "ar"),
    ("أريد إجازة غدا", "ur", "ur"),           # Arabic script: Urdu when saved
    ("مجھے چھٹی چاہیے", None, "ur"),          # Urdu-only letters
    ("I need leave tomorrow", None, None),
    ("", None, None),
])
def test_script_detection(text, saved, want):
    assert script_lang(text, saved) == want


def test_meera_detects_by_script_then_english():
    assert meera.detect("எனக்கு வேலை வேண்டும்") == "ta"
    assert meera.detect("मला काम हवे आहे", "mr") == "mr"
    assert meera.detect("ملازمت چاہیے") == "ur"
    assert meera.detect("show me the jobs") == "en"
    assert meera.detect("ok") is None


def test_native_digits_become_0_to_9():
    for d in ("০১২৩৪৫৬৭৮৯", "௦௧௨௩௪௫௬௭௮௯", "౦౧౨౩౪౫౬౭౮౯", "೦೧೨೩೪೫೬೭೮೯", "൦൧൨൩൪൫൬൭൮൯",
              "०१२३४५६७८९", "٠١٢٣٤٥٦٧٨٩", "۰۱۲۳۴۵۶۷۸۹"):
        assert d.translate(DIGITS) == "0123456789"
    assert wa_selfservice._DIGITS is DIGITS


def test_words_keep_indic_vowel_signs():
    # \w alone splits these words at their vowel signs
    for w in ("விடுப்பு", "సెలవు", "ರಜೆ", "ছুটি", "അവധി", "छुट्टी", "چھٹی"):
        assert re.findall(rf"[\w{LETTERS}]+", w) == [w]
        assert langs.WORD.findall(f"{w}, ok") == [w, "ok"]


@pytest.mark.parametrize("line", [
    "जन्म तिथि: 01/01/1990", "जात: मराठा", "பிறந்த தேதி: 01-01-1990", "சாதி: xyz", "మతం: హిందూ",
    "ಜಾತಿ: abc", "ধর্ম: ইসলাম", "জন্ম তারিখ: ০১/০১/১৯৯০", "മതം: ക്രിസ്ത്യൻ", "ജനന തീയതി: 1990",
    "تاریخ پیدائش: 1990", "مذہب: اسلام", "تاريخ الميلاد: 1990", "Date of birth: 1 Jan 1990",
])
def test_protected_lines_go_in_every_script(line):
    out = resume_parse.redact(f"Ravi Kumar\n{line}\nWelder, 5 years")
    assert line not in out and "Welder, 5 years" in out and "Ravi Kumar" in out


def test_protected_words_do_not_eat_other_lines():
    text = "agency name: ABC\nذات خبرة في اللحام\nageing plant work"
    assert resume_parse.redact(text) == text


def test_whatsapp_keywords_in_the_new_languages():
    def cmd(text):
        words = set(re.findall(rf"[\w{LETTERS}-]+", text.lower()))
        return next((name for name, keys in wa_selfservice.KEYWORDS if words & keys), None)

    assert cmd("வணக்கம்") == "menu" and cmd("مینو") == "menu"
    assert cmd("సెలవు") == "m:apply" and cmd("ছুটি চাই") == "m:apply"
    assert cmd("ಸಂಬಳ") == "m:payslip" and cmd("تنخواہ") == "m:payslip"
    today = date(2026, 12, 4)
    assert wa_selfservice.parse_dates("இன்று", today) == (today, today)
    assert wa_selfservice.parse_dates("നാളെ", today) == (date(2026, 12, 5),) * 2
    assert careers.yes_no("ஆம்") == "yes" and careers.yes_no("হ্যাঁ") == "yes"
    assert careers.yes_no("ഇല്ല") == "no" and careers.yes_no("ہاں") == "yes"
    assert all(WORDS[k] for k in ("hello", "menu", "yes", "no", "today", "tomorrow", "payslip", "leave"))


def test_new_whatsapp_ids_in_every_language():
    for lang in LANGS:
        for k in ("lt:short", "try_again", "advance", *(f"month:{n}" for n in range(1, 13))):
            assert wa_selfservice.T[lang].get(k), (lang, k)
    assert wa_selfservice._t("en", "month:3") == "March"
    assert wa_selfservice._t("hi", "lt:short") == "छोटी"
    assert wa_selfservice._words(RuntimeError("x"), "ar") == wa_selfservice.T["ar"]["try_again"]
    for lang in NEW:  # the same month names as the payslip
        assert [wa_selfservice._t(lang, f"month:{n}") for n in range(1, 13)] == payslip_pdf.MONTHS[lang][1:]


WA_ROWS, WA_BUTTONS, WA_DESCS = ("m:", "dk:", "bl:"), ("lt:", "hd:", "rs:", "cf:", "ad:", "f:", "dn:", "gk:", "gd:", "vd:"),     ("d:", "dd:", "bd:")


@pytest.mark.parametrize("lang", LANGS)
def test_whatsapp_texts_fit_whatsapp_limits(lang):
    tbl = wa_selfservice.T[lang]
    assert set(wa_selfservice.T["en"]) <= set(tbl)
    for k, v in tbl.items():
        limit = 20 if k == "menu_button" else 24 if k.startswith(WA_ROWS) else 20 if k.startswith(WA_BUTTONS)             else 72 if k.startswith(WA_DESCS) else 1024
        assert len(v) <= limit, (lang, k, len(v), v)


@pytest.mark.parametrize("lang", NEW)
def test_the_seven_are_merged(lang):
    assert wa_selfservice._lang(SimpleNamespace(language=lang)) == lang
    assert wa_selfservice._t(lang, "try_again") != "please try again"
    for tbl in (messaging.TEXTS, recruit_texts.TEXTS, payslip_pdf.TEXTS):
        assert lang in tbl
    name, t = next(iter(titles.TITLES.items()))
    assert titles.title_of(name, lang) == t[LANGS.index(lang)] != t[0]


def test_visitor_message_names_the_approvals_option():
    for lang in LANGS:
        label = wa_selfservice._t(lang, "m:approvals")
        assert f"'{label}'" in messaging.TEXTS[lang]["visitor_at_gate"], lang


def test_a_text_missing_in_a_language_reads_english(monkeypatch):
    monkeypatch.setitem(wa_selfservice.T, "ta", {k: v for k, v in wa_selfservice.T["ta"].items() if k != "try_again"})
    assert wa_selfservice._t("ta", "try_again") == "please try again"
    monkeypatch.delitem(messaging.TEXTS, "ml")
    event = next(iter(messaging.TEXTS["en"]))
    assert messaging.render(event, "ml", {}) == messaging.render(event, "en", {})
    monkeypatch.delitem(recruit_texts.TEXTS, "ur")
    key = next(iter(recruit_texts.TEXTS["en"]))
    assert recruit_texts.t("ur", key) == recruit_texts.t("en", key)
    monkeypatch.setitem(titles.TITLES, "x_tool", ("X tool", "एक्स", "إكس"))
    assert titles.title_of("x_tool", "kn") == "X tool"


def test_survey_texts_take_three_or_ten_languages():
    three = surveys._t("Yes", "हाँ", "نعم")
    assert three == {"en": "Yes", "hi": "हाँ", "ar": "نعم"}
    ten = surveys._t(*[f"t{i}" for i in range(10)])
    assert list(ten) == list(LANGS) and ten["ur"] == "t9"
    assert surveys.pick(three, "ta") == "Yes"
    assert surveys.lang_of(SimpleNamespace(language="kn")) == "kn"
