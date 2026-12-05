"""34 F: the translation sources (docs/i18n_src) and their merge into the app's text tables.

  extract                      write en.json, hi.json, ar.json and meta.json from the code (English never changes)
  check  [--langs mr,ta]       validate docs/i18n_src/<lang>.json; writes nothing
  merge  [--langs] [--dry-run] [--force] [--root DIR] [--src DIR]
                               validate, then write the languages into every frontend message file and backend text table,
                               and add them to BETA_READY in frontend/src/i18n/langs.js so the picker offers them

Run with backend/.venv/Scripts/python. A language file is docs/i18n_src/<lang>.json, or the parts docs/i18n_src/<lang>/*.json.
Frontend ids: fe:<area>:<key>. Backend ids: be:<file under app>:<path of the table>[:<key>][#<index>].
"""
from __future__ import annotations

import argparse
import ast
import calendar
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD = ("en", "hi", "ar")
NEW = ("mr", "ta", "te", "kn", "bn", "ml", "ur")
ALL = OLD + NEW
SCRIPT = {
    "hi": "\u0900-\u097f", "mr": "\u0900-\u097f", "ta": "\u0b80-\u0bff", "te": "\u0c00-\u0c7f",
    "kn": "\u0c80-\u0cff", "bn": "\u0980-\u09ff", "ml": "\u0d00-\u0d7f",
    "ar": "\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff",
    "ur": "\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff",
}
NATIVE_DIGITS = re.compile("[\u0966-\u096f\u0be6-\u0bef\u0c66-\u0c6f\u0ce6-\u0cef\u09e6-\u09ef\u0d66-\u0d6f"
                           "\u0660-\u0669\u06f0-\u06f9]")
PLACEHOLDER = re.compile(r"\{\{|\}\}|\{[A-Za-z_][A-Za-z0-9_]*(?::[^{}]*)?\}")
TERMS = ("PF", "ESI", "UAN", "WPS", "OTP", "PAN", "IBAN", "TDS", "GST", "HRA", "CTC", "PDF", "QR", "ID", "HR", "AI",
         "WhatsApp", "SMS", "ITI", "LWF", "PT", "eNPS", "LOP")
DEVA, ARAB = re.compile("[\u0900-\u097f]"), re.compile("[\u0600-\u06ff]")
WIDTH = 118

# Not texts: fonts, the AI's language names, a function's own dict
EXCLUDE = {("services/payslip_pdf", "FONTS"), ("services/learning", "CERT_FONTS"), ("services/learning", "LANG_NAMES"),
           ("services/surveys", "_t")}
# WhatsApp: button titles 20, list row titles 24, row descriptions 72, interactive body 1024
WA_LIST_ROWS = ("m:", "dk:", "bl:")
WA_BUTTONS = ("lt:", "hd:", "rs:", "cf:", "ad:", "f:", "dn:", "gk:", "gd:", "vd:")
WA_DESCS = ("d:", "dd:", "bd:")
# English for the tables that keep only hi / ar (the callers pass the English)
EN_REF = {
    "services/messaging:TITLES": {
        "payslip_ready": "Payslip ready", "salary_paid": "Salary credited", "certificate_ready": "Your TDS certificate is ready",
        "advance_approved": "Salary advance approved", "advance_rejected": "Salary advance not approved",
        "advance_paid": "Salary advance paid", "leave_approved": "Leave approved", "leave_rejected": "Leave rejected",
        "overtime_approved": "Overtime approved", "overtime_rejected": "Overtime rejected",
        "correction_approved": "Attendance correction approved",
        "correction_rejected": "Attendance correction not approved", "shift_changed": "Shift changed",
        "gate_pass_approved": "Gate pass approved", "gate_pass_rejected": "Gate pass not approved",
        "visitor_at_gate": "A visitor at the gate to see you", "training_due": "Training to finish"},
    "services/messaging:IN_APP": {
        "compoff_approved#0": "Comp-off approved",
        "compoff_approved#1": "Your comp-off ({days} day(s)) for the work on {date} was approved.",
        "compoff_rejected#0": "Comp-off rejected",
        "compoff_rejected#1": "Your comp-off ({days} day(s)) for the work on {date} was not approved.",
        "doc_verified#0": "Document checked", "doc_verified#1": "{doc}: verified by HR.",
        "doc_rejected#0": "Document not accepted",
        "doc_rejected#1": "{doc}: HR could not accept it. Please add it again in the app.",
        "help_reply#0": "Reply on your ticket {number}", "help_reply#1": "HR replied on your ticket. Open it to read.",
        "help_solved#0": "Ticket {number} solved",
        "help_solved#1": "Tell us how it went (1–5), or reopen it if it isn't.",
        "help_waiting#0": "Your reply is needed on ticket {number}",
        "help_waiting#1": "HR needs some information from you. Open the ticket.",
        "sign_request#0": "A document to sign", "sign_request#1": "{doc} ({number})",
        "sign_reminder#0": "Reminder: a document to sign", "sign_reminder#1": "{doc} ({number})",
        "sign_done#0": "Signed by everyone", "sign_done#1": "{doc} ({number})"},
    "services/messaging:MONTHS": {f"#{i}": m for i, m in enumerate(calendar.month_abbr[1:])},
    "services/payslip_pdf:MONTHS": {f"#{i}": m for i, m in enumerate(calendar.month_name)},
}
WHERE = {  # backend file -> (where the text is read, who reads it)
    "mcp/titles": ("AI assistant: a tool's name", "assistant"),
    "services/wa_selfservice": ("WhatsApp self-service chat", "employee"),
    "services/messaging": ("WhatsApp / SMS message or in-app notification", "employee"),
    "services/push": ("phone push notification", "employee"),
    "services/payslip_pdf": ("payslip PDF", "employee"),
    "services/learning": ("training: app, WhatsApp, certificate PDF", "employee"),
    "services/surveys": ("employee survey", "employee"),
    "services/helpdesk": ("help desk category", "employee"),
    "services/privacy": ("privacy notice (HR's starting draft)", "employee"),
    "services/login_codes": ("email: sign-in / reset code", "employee"),
    "services/password_links": ("email: set your password", "employee"),
    "services/hiring": ("WhatsApp / SMS to a new joiner", "employee"),
    "services/careers": ("careers page and job application (candidates)", "candidate"),
    "services/meera": ("Meera, the hiring chat on WhatsApp / web (candidates)", "candidate"),
    "services/recruit_texts": ("messages to job candidates", "candidate"),
    "services/recruit_interviews": ("interview booking (candidates)", "candidate"),
    "services/recruit_applicants": ("messages to job candidates", "candidate"),
}


# ───────────────────────────────────────────────────────────── frontend

def fe_dir(root: Path) -> Path:
    return root / "frontend" / "src" / "i18n" / "messages"


NODE_LOAD = """
import { pathToFileURL } from 'node:url'
const files = JSON.parse(process.env.I18N_FILES)
const out = {}
for (const f of files) out[f] = (await import(pathToFileURL(f).href + '?v=' + Date.now())).default
process.stdout.write(JSON.stringify(out))
"""


def node_load(files: list[Path]) -> dict:
    node = shutil.which("node")
    if not node:
        sys.exit("node is needed to read the frontend message files")
    env = {**os.environ, "I18N_FILES": json.dumps([str(f) for f in files])}
    r = subprocess.run([node, "--input-type=module", "-e", NODE_LOAD], env=env, capture_output=True, timeout=120)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-2000:])
    return {Path(k).stem: v for k, v in json.loads(r.stdout.decode("utf-8")).items()}


def fe_items(root: Path) -> dict[str, dict[str, dict[str, str]]]:
    """{area: {lang: {key: text}}}"""
    return node_load(sorted(fe_dir(root).glob("*.js")))


def js_str(s: str) -> str:
    out = s.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return "'" + re.sub(r"[\x00-\x1f\u2028\u2029]", lambda m: f"\\u{ord(m.group()):04x}", out) + "'"


BLOCK = re.compile(r"^  ([a-z]{2}): \{\s*$")


def fe_render(src: str, blocks: dict[str, list[tuple[str, str]]]) -> str:
    """The message file with each language's block (one key a line) put in, or replaced."""
    lines = src.split("\n")
    spans = {}
    i = 0
    while i < len(lines):
        m = BLOCK.match(lines[i])
        if m:
            j = i + 1
            while j < len(lines) and not re.match(r"^  \},?\s*$", lines[j]):
                j += 1
            spans[m.group(1)] = (i, j)
            i = j
        i += 1
    if "en" not in spans:
        raise ValueError("no '  en: {' block")

    # the new languages' blocks: taken out, then put back after the last other block in NEW's order
    kept = {x: lines[a:b + 1] for x, (a, b) in spans.items() if x in NEW}
    for x in sorted(kept, key=lambda x: -spans[x][0]):
        a, b = spans[x]
        del lines[a:b + 1]
    for x in blocks:
        kept[x] = [f"  {x}: {{"] + [f"    {js_str(k)}: {js_str(v)}," for k, v in blocks[x]] + ["  },"]
    if kept:
        end = max(i for i, ln in enumerate(lines) if ln.strip() == "}")
        prev = end - 1
        while not lines[prev].strip():
            prev -= 1
        if lines[prev].rstrip() == "  }":
            lines[prev] = "  },"
        lines[prev + 1:prev + 1] = [ln for x in NEW if x in kept for ln in kept[x]]
    return "\n".join(lines)


# ───────────────────────────────────────────────────────────── backend: finding the tables

def be_files(root: Path) -> list[Path]:
    app = root / "backend" / "app"
    # core/langs: language names, fonts and match words, not texts to translate
    return sorted(p for p in app.rglob("*.py") if "__pycache__" not in p.parts and p != app / "core" / "langs.py")


def rel(root: Path, p: Path) -> str:
    return p.relative_to(root / "backend" / "app").with_suffix("").as_posix()


def _s(n) -> bool:
    return isinstance(n, ast.Constant) and isinstance(n.value, str)


def _fname(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else "call"


class Slot:
    """A text per language: "dict" {"en": v, "hi": v, ...} or "pos" ("en", "hi", "ar", ...) / _t(...) in ALL's order."""

    def __init__(self, file, path, node, kind):
        self.file, self.path, self.node, self.kind = file, path, node, kind
        self.id = f"be:{file}:{path}"

    def langs(self) -> dict:
        if self.kind == "pos":
            elts = self.node.elts if isinstance(self.node, ast.Tuple) else self.node.args
            return {ALL[i]: e for i, e in enumerate(elts)}
        return {k.value: v for k, v in zip(self.node.keys, self.node.values)}

    def shape(self) -> ast.AST:
        ls = self.langs()
        return ls.get("en") or ls.get("hi") or ls.get("ar")

    def items(self, value: ast.AST) -> dict[str, str]:
        """{suffix: text} of one language's value; suffix "" for a single text."""
        if _s(value):
            return {"": value.value}
        if isinstance(value, (ast.List, ast.Tuple)):
            return {f"#{i}": e.value for i, e in enumerate(value.elts) if _s(e)}
        if isinstance(value, ast.Dict):
            out = {}
            for k, v in zip(value.keys, value.values):
                if _s(v):
                    out[k.value] = v.value
                elif isinstance(v, ast.Tuple):
                    out.update({f"{k.value}#{i}": e.value for i, e in enumerate(v.elts) if _s(e)})
            return out
        return {}

    def texts(self, lang: str) -> dict[str, str]:
        v = self.langs().get(lang)
        return {} if v is None else self.items(v)

    def en_texts(self) -> tuple[dict[str, str], bool]:
        """English and whether it is only a reference (the table keeps no English)."""
        if "en" in self.langs():
            return self.texts("en"), False
        ref = EN_REF.get(f"{self.file}:{self.path}")
        if ref is None:
            ref = en_ref_auto(self)
        return {k: ref.get(k, "") for k in self.texts("hi")}, True

    def ok(self) -> bool:
        s = self.shape()
        if self.kind == "pos":
            return True
        if _s(s):
            return True
        if isinstance(s, (ast.List, ast.Tuple)):
            return all(_s(e) for e in s.elts)
        if isinstance(s, ast.Dict):
            return all(_s(k) for k in s.keys) and all(
                _s(v) or (isinstance(v, ast.Tuple) and all(_s(e) for e in v.elts)) for v in s.values)
        return False


def en_ref_auto(slot: Slot) -> dict[str, str]:
    root = slot.root
    if slot.file == "services/messaging" and slot.path == "DOC_LABELS":
        tree = ast.parse((root / "backend/app/models/org.py").read_text(encoding="utf-8"))
        for n in tree.body:
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "ID_DOCUMENT_LABELS":
                return ast.literal_eval(n.value)
    if slot.file == "services/helpdesk" and slot.path.startswith("DEFAULT_I18N."):
        tree = ast.parse((root / "backend/app/services/helpdesk.py").read_text(encoding="utf-8"))
        for n in tree.body:
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DEFAULT_CATEGORIES":
                cats = {c.elts[0].value: c.elts[2].value for c in n.value.elts}
                name = slot.path.split(".", 1)[1]
                return {"#0": name, "#1": cats.get(name, "")}
    return {}


def find_slots(root: Path, path: Path, src: str | None = None) -> list[Slot]:
    src = src if src is not None else path.read_text(encoding="utf-8")
    if not (DEVA.search(src) or '"hi"' in src):
        return []
    tree = ast.parse(src)
    file = rel(root, path)
    out: list[Slot] = []

    def add(node, segs, kind):
        p = ".".join(segs) or "_"
        if (file, segs[0] if segs else "") in EXCLUDE:
            return
        s = Slot(file, p, node, kind)
        s.root = root
        out.append(s)

    def is_lang_dict(n):
        if not isinstance(n, ast.Dict) or not n.keys or not all(_s(k) for k in n.keys):
            return False
        ks = {k.value for k in n.keys}
        return ks <= set(ALL) and ("hi" in ks or "ar" in ks)

    def is_pos(elts):
        return (len(elts) in (3, len(ALL)) and all(_s(e) for e in elts) and not DEVA.search(elts[0].value)
                and not ARAB.search(elts[0].value) and DEVA.search(elts[1].value) and ARAB.search(elts[2].value))

    def walk(n, segs):
        if isinstance(n, (ast.Compare, ast.comprehension)):  # words a message is matched against
            return
        if is_lang_dict(n):
            add(n, segs, "dict")
            return
        if isinstance(n, ast.Tuple) and is_pos(n.elts):
            add(n, segs, "pos")
            return
        if isinstance(n, ast.Call) and _fname(n) == "_t" and is_pos(n.args):
            add(n, segs, "pos")
            return
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            t = n.targets[0] if isinstance(n, ast.Assign) else n.target
            if n.value is not None:
                walk(n.value, segs + [t.id] if isinstance(t, ast.Name) else segs)
            return
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for c in n.body:
                walk(c, segs + [n.name])
            return
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                walk(v, segs + [str(k.value) if _s(k) else "?"])
            return
        if isinstance(n, (ast.List, ast.Tuple)):
            for i, e in enumerate(n.elts):
                walk(e, segs + [str(i)])
            return
        if isinstance(n, ast.Call):
            f = _fname(n)
            for i, a in enumerate(n.args):
                walk(a, segs + ([f] if len(n.args) == 1 and not n.keywords else [f"{f}.{i}"]))
            for kw in n.keywords:
                walk(kw.value, segs + [f"{f}.{kw.arg}"])
            return
        for c in ast.iter_child_nodes(n):
            walk(c, segs)

    walk(tree, [])
    seen = Counter()
    for s in out:
        seen[s.id] += 1
        if seen[s.id] > 1:
            s.path += f"~{seen[s.id]}"
            s.id = f"be:{s.file}:{s.path}"
    return out


def be_slots(root: Path, sources: dict[Path, str] | None = None) -> list[Slot]:
    out = []
    for p in be_files(root):
        out += find_slots(root, p, (sources or {}).get(p))
    return out


def sid(slot: Slot, suffix: str) -> str:
    return slot.id + (f":{suffix}" if suffix and not suffix.startswith("#") else suffix)


# ───────────────────────────────────────────────────────────── extract

def wa_max(key: str) -> int:
    if key == "menu_button":
        return 20
    if key.startswith(WA_LIST_ROWS):
        return 24
    if key.startswith(WA_BUTTONS):
        return 20
    if key.startswith(WA_DESCS):
        return 72
    return 1024


def acronym_only(text: str) -> bool:
    words = re.findall(r"[A-Za-z]+", PLACEHOLDER.sub(" ", text))
    return all(len(w) < 2 or w.isupper() for w in words)


def placeholders(text: str) -> list[str]:
    return sorted(PLACEHOLDER.findall(text))


def collect(root: Path) -> tuple[dict, dict, dict, dict, list[str]]:
    en, hi, ar, meta, notes = {}, {}, {}, {}, []
    for area, langs in sorted(fe_items(root).items()):
        for k, v in langs.get("en", {}).items():
            i = f"fe:{area}:{k}"
            en[i], hi[i], ar[i] = v, langs.get("hi", {}).get(k, ""), langs.get("ar", {}).get(k, "")
            meta[i] = {"max": None, "where": f"app screen ({area})", "employee_facing": True}
    for s in be_slots(root):
        if not s.ok():
            notes.append(f"skipped (not plain texts): {s.id}")
            continue
        e, is_ref = s.en_texts()
        h, a = s.texts("hi"), s.texts("ar")
        where, who = WHERE.get(s.file, ("server text", "employee"))
        for suf, text in e.items():
            if text == "" and h.get(suf, "") == "":
                continue
            i = sid(s, suf)
            if not text:
                notes.append(f"no English for {i}")
            en[i], hi[i], ar[i] = text, h.get(suf, ""), a.get(suf, "")
            m = {"max": None, "where": where, "employee_facing": who != "assistant"}
            if who == "candidate":
                m["audience"] = "job candidates"
            if s.file == "services/wa_selfservice":
                m["max"] = wa_max(suf)
            if is_ref:
                m["en_ref"], m["note"] = True, "the English is a reference: the table keeps only the translations"
            meta[i] = m
    for i, text in en.items():
        m = meta[i]
        m["placeholders"] = placeholders(text)
        if not text.strip():
            m["note"] = "empty in English (word order): put what your language needs here, or leave it empty"
        elif acronym_only(text) or (hi[i] and not DEVA.search(hi[i]) and ar[i] and not ARAB.search(ar[i])):
            m["latin_ok"] = True
        for lang, ref in (("hi", hi[i]), ("ar", ar[i])):
            if ref and placeholders(ref) != m["placeholders"]:
                notes.append(f"{lang} placeholders differ from English: {i}")
            if ref and m["max"] and len(ref) > m["max"]:
                notes.append(f"{lang} over {m['max']} characters today: {i}")
    for f, lines in loose_hindi(root).items():
        notes.append(f"Hindi in code, not in a table (words a message is matched against?): {f} lines {lines}")
    return en, hi, ar, meta, notes


def loose_hindi(root: Path) -> dict[str, list[int]]:
    out = {}
    for p in be_files(root):
        src = p.read_text(encoding="utf-8")
        if not DEVA.search(src):
            continue
        tree = ast.parse(src)
        inside = {(n.lineno, n.col_offset) for s in find_slots(root, p, src) for n in ast.walk(s.node)
                  if hasattr(n, "lineno")}
        lines = sorted({n.lineno for n in ast.walk(tree) if _s(n) and DEVA.search(n.value)
                        and (n.lineno, n.col_offset) not in inside})
        if lines:
            out[rel(root, p)] = lines
    return out


def cmd_extract(args) -> int:
    root, src = Path(args.root), Path(args.src)
    en, hi, ar, meta, notes = collect(root)
    src.mkdir(parents=True, exist_ok=True)
    for name, data in (("en", en), ("hi", hi), ("ar", ar)):
        (src / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    rows = ",\n".join(f" {json.dumps(i)}: {json.dumps(m, ensure_ascii=False)}" for i, m in meta.items())
    (src / "meta.json").write_text("{\n" + rows + "\n}\n", encoding="utf-8")
    fe = sum(1 for i in en if i.startswith("fe:"))
    print(f"ids {len(en)}: frontend {fe}, backend {len(en) - fe}, with a length limit "
          f"{sum(1 for m in meta.values() if m['max'])}, English only a reference "
          f"{sum(1 for m in meta.values() if m.get('en_ref'))}")
    for n in notes:
        print("  note:", n)
    return 0


# ───────────────────────────────────────────────────────────── validate

def load_lang(src: Path, lang: str) -> dict | None:
    f, d = src / f"{lang}.json", src / lang
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    if d.is_dir():
        out = {}
        for p in sorted(d.glob("*.json")):
            out.update(json.loads(p.read_text(encoding="utf-8")))
        return out
    return None


def validate(lang: str, tr: dict, en: dict, meta: dict, refs: dict) -> tuple[list, list]:
    errors, warns = [], []
    script = re.compile(f"[{SCRIPT[lang]}]")
    for i, text in en.items():
        m = meta.get(i, {})
        if i not in tr:
            errors.append(("missing", i, ""))
            continue
        v = tr[i]
        if not isinstance(v, str) or (not v.strip() and text.strip()):
            errors.append(("empty", i, repr(v)))
            continue
        if not text.strip():  # English has nothing here (word order): any text, or none
            continue
        if placeholders(v) != placeholders(text):
            errors.append(("placeholders", i, f"{placeholders(text)} vs {placeholders(v)}"))
        if m.get("max") and len(v) > m["max"]:
            errors.append(("too long", i, f"{len(v)} > {m['max']}"))
        if not m.get("latin_ok") and not script.search(PLACEHOLDER.sub("", v)):
            errors.append(("not in the language's script", i, v[:60]))
        if NATIVE_DIGITS.search(v):
            errors.append(("native digits (keep 0-9)", i, v[:60]))
        if v.count("\n") != text.count("\n"):
            warns.append(("line breaks differ", i, ""))
        nums = Counter(re.findall(r"\d+", PLACEHOLDER.sub("", text)))
        if nums - Counter(re.findall(r"\d+", PLACEHOLDER.sub("", v))):
            warns.append(("a number of the English is missing", i, v[:60]))
        for term in TERMS:
            if re.search(rf"\b{term}\b", text) and term not in v and len(term) > 2:
                warns.append((f"{term} not kept", i, v[:60]))
        if v == text and not m.get("latin_ok"):
            errors.append(("left in English", i, v[:60]))
        ref = refs.get("hi" if lang == "mr" else "ar" if lang == "ur" else "", {}).get(i)
        if ref and v == ref and len(v) > 25:
            warns.append((f"same as {'Hindi' if lang == 'mr' else 'Arabic'}", i, v[:60]))
    for i in tr:
        if i not in en:
            warns.append(("unknown id (ignored)", i, ""))
    return errors, warns


def report(lang, errors, warns, limit=8):
    print(f"[{lang}] {'OK' if not errors else f'{len(errors)} error(s)'}, {len(warns)} warning(s)")
    for title, rows in (("error", errors), ("warning", warns)):
        by = {}
        for kind, i, extra in rows:
            by.setdefault(kind, []).append((i, extra))
        for kind, xs in by.items():
            print(f"   {title}: {kind}: {len(xs)}")
            for i, extra in xs[:limit]:
                print(f"      {i}  {extra}")


def run_checks(src: Path, langs: list[str]) -> tuple[dict, dict, dict, bool]:
    en = json.loads((src / "en.json").read_text(encoding="utf-8"))
    meta = json.loads((src / "meta.json").read_text(encoding="utf-8"))
    refs = {x: json.loads((src / f"{x}.json").read_text(encoding="utf-8")) for x in ("hi", "ar")
            if (src / f"{x}.json").exists()}
    trs, ok = {}, True
    for lang in langs:
        tr = load_lang(src, lang)
        if tr is None:
            print(f"[{lang}] no {lang}.json (or {lang}/*.json) in {src}")
            ok = False
            continue
        errors, warns = validate(lang, tr, en, meta, refs)
        report(lang, errors, warns)
        ok = ok and not errors
        trs[lang] = tr
    return en, meta, trs, ok


def cmd_check(args) -> int:
    _en, _meta, _trs, ok = run_checks(Path(args.src), args.langs)
    return 0 if ok else 1


# ───────────────────────────────────────────────────────────── backend: writing

def py_str(s: str) -> str:
    out = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return '"' + re.sub(r"[\x00-\x1f]", lambda m: f"\\x{ord(m.group()):02x}", out) + '"'


def wrap_str(s: str, col: int) -> str:
    """A string literal starting at column col; over WIDTH it becomes ("..." "...") over several lines."""
    lit = py_str(s)
    if col + len(lit) <= WIDTH:
        return lit
    room = max(40, WIDTH - col - 4)
    parts, cur = [], ""
    for w in re.findall(r"\S+\s*|\s+", s):
        if cur and len(py_str(cur + w)) > room:
            parts.append(cur)
            cur = ""
        cur += w
    parts.append(cur)
    return "(" + ("\n" + " " * (col + 1)).join(py_str(p) for p in parts) + ")"


def wrap_seq(items: list[str], col: int, open_: str, close: str) -> str:
    lits = [py_str(x) for x in items]
    one = open_ + ", ".join(lits) + close
    if col + len(one) <= WIDTH:
        return one
    lines, cur = [], open_
    for i, lit in enumerate(lits):
        piece = lit + ("," if i < len(lits) - 1 else close)
        if cur.strip() not in ("", open_) and col + len(cur) + 1 + len(piece) > WIDTH:
            lines.append(cur.rstrip())
            cur = " " * len(open_) + piece
        else:
            cur += ("" if cur.strip() in ("", open_) else " ") + piece
    lines.append(cur)
    return ("\n" + " " * col).join(lines)


def render_value(shape: ast.Dict, vals: dict[str, str], col: int) -> str:
    """A {key: text | (texts)} value shaped like the table's English (or Hindi) one; keys without a text left out."""
    ind = " " * (col + 4)
    rows = []
    for k, v in zip(shape.keys, shape.values):
        head = f"{ind}{py_str(k.value)}: "
        if isinstance(v, ast.Tuple):
            items = [vals.get(f"{k.value}#{i}") for i in range(len(v.elts))]
            if None not in items:
                rows.append(head + wrap_seq(items, len(head), "(", ")") + ",")
        elif k.value in vals:
            rows.append(head + wrap_str(vals[k.value], len(head)) + ",")
    return "{\n" + "\n".join(rows) + "\n" + " " * col + "}"


class Src:
    """A file's text with AST (line, byte column) positions turned into string offsets."""

    def __init__(self, text: str):
        self.text = text
        self.starts, pos = [], 0
        for ln in text.splitlines(keepends=True):
            self.starts.append(pos)
            pos += len(ln)
        self.starts.append(pos)

    def off(self, line: int, col: int) -> int:
        start = self.starts[line - 1]
        ln = self.text[start:self.starts[line]]
        return start + len(ln.encode("utf-8")[:col].decode("utf-8"))

    def col(self, line: int, col: int) -> int:
        return self.off(line, col) - self.starts[line - 1]

    def end(self, node: ast.AST) -> int:
        """Where the node's text ends, with the parentheses around it ("..." "..." over lines)."""
        a, b = self.off(node.lineno, node.col_offset), self.off(node.end_lineno, node.end_col_offset)
        while True:
            i, j = a - 1, b
            while i >= 0 and self.text[i].isspace():
                i -= 1
            while j < len(self.text) and self.text[j].isspace():
                j += 1
            if i < 0 or j >= len(self.text) or self.text[i] != "(" or self.text[j] != ")":
                return b
            if i > 0 and (self.text[i - 1].isalnum() or self.text[i - 1] in "_)]"):
                return b  # a call's parentheses
            a, b = i, j + 1

    def first_on_line(self, line: int, col: int) -> bool:
        return not self.text[self.starts[line - 1]:self.off(line, col)].strip()


def slot_edits(slot: Slot, src: Src, tr: dict[str, dict], en_of: dict[str, str]) -> list[tuple[int, int, str]]:
    """(start, end, text) edits that put tr[lang] (id -> text) into the slot."""
    langs = slot.langs()
    if slot.kind == "pos":
        elts = list(langs.values())
        vals = [tr.get(lang, {}).get(slot.id) or (langs[lang].value if lang in langs else en_of[slot.id])
                for lang in NEW]
        col = src.col(elts[0].lineno, elts[0].col_offset)
        body = ",\n" + " " * col + wrap_seq(vals, col, "", "")
        start = src.end(elts[2])
        if len(elts) == 3:
            return [(start, start, body)]
        if len(elts) == len(ALL):
            return [(start, src.end(elts[-1]), body)]
        raise ValueError(f"{slot.id}: {len(elts)} positions (3 or {len(ALL)} expected)")
    shape = slot.shape()
    keys = {k.value: k for k in slot.node.keys}
    last_key = max(slot.node.keys, key=lambda k: (k.lineno, k.col_offset))
    last_val = slot.node.values[slot.node.keys.index(last_key)]
    anchor = keys.get("ar") or keys.get("hi")
    if not src.first_on_line(anchor.lineno, anchor.col_offset):
        anchor = slot.node.keys[0]
    col = src.col(anchor.lineno, anchor.col_offset)
    edits, inserts = [], {}
    for lang in NEW:
        if lang not in tr:
            continue
        vals = {suf: tr[lang][sid(slot, suf)] for suf in slot.items(shape) if sid(slot, suf) in tr[lang]}
        if not vals:
            continue
        head = f"{py_str(lang)}: "
        if _s(shape):
            entry = head + wrap_str(vals[""], col + len(head))
        elif isinstance(shape, (ast.List, ast.Tuple)):
            seq = [vals.get(f"#{i}", en_of.get(sid(slot, f"#{i}"), "")) for i in range(len(shape.elts))]
            entry = head + wrap_seq(seq, col + len(head), *("[]" if isinstance(shape, ast.List) else "()"))
        else:
            entry = head + render_value(shape, vals, col)
        if lang in keys:
            k = keys[lang]
            v = slot.node.values[slot.node.keys.index(k)]
            edits.append((src.off(k.lineno, k.col_offset), src.end(v), entry))
        else:  # after the language before it in ALL's order
            prev = max((x for x in keys if ALL.index(x) < ALL.index(lang)), key=ALL.index, default=None)
            inserts.setdefault(prev, []).append(entry)
    for prev, entries in inserts.items():
        v = slot.node.values[slot.node.keys.index(keys[prev])] if prev else last_val
        at = src.end(v)
        edits.append((at, at, "".join(",\n" + " " * col + e for e in entries)))
    return edits


def apply(text: str, edits: list[tuple[int, int, str]]) -> str:
    for start, end, new in sorted(edits, key=lambda e: -e[0]):
        text = text[:start] + new + text[end:]
    return text


# ───────────────────────────────────────────────────────────── merge

def cmd_merge(args) -> int:
    root, src = Path(args.root), Path(args.src)
    en, meta, trs, ok = run_checks(src, args.langs)
    if not ok and not args.force:
        print("\nNot written: fix the errors above (or --force to write what is valid; missing texts stay English).")
        return 1
    bad = set()
    if not ok:  # --force: leave out what failed
        for lang, tr in trs.items():
            errors, _w = validate(lang, tr, en, meta, {})
            bad |= {(lang, i) for _k, i, _x in errors}
    tr_ok = {lang: {i: v for i, v in tr.items() if i in en and (lang, i) not in bad} for lang, tr in trs.items()}

    changed: dict[Path, str] = {}
    stale = []
    # frontend
    fe = fe_items(root)
    for area, langs in sorted(fe.items()):
        keys = list(langs.get("en", {}))
        missing = [k for k in keys if f"fe:{area}:{k}" not in en]
        if missing:
            stale.append(f"frontend {area}: {len(missing)} key(s) not in en.json (run extract): {missing[:3]}")
        blocks = {}
        for lang, tr in tr_ok.items():
            blocks[lang] = [(k, tr[f"fe:{area}:{k}"]) for k in keys if f"fe:{area}:{k}" in tr]
        path = fe_dir(root) / f"{area}.js"
        old = path.read_text(encoding="utf-8")
        new = fe_render(old, blocks)
        if new != old:
            changed[path] = new
    # backend
    by_file: dict[Path, list[Slot]] = {}
    for s in be_slots(root):
        if s.ok():
            by_file.setdefault(root / "backend" / "app" / f"{s.file}.py", []).append(s)
    seen = set()
    for path, slots in by_file.items():
        text = path.read_text(encoding="utf-8")
        srcf = Src(text)
        edits = []
        for s in slots:
            e_texts, _ref = s.en_texts()
            for suf, t in e_texts.items():
                i = sid(s, suf)
                seen.add(i)
                if i not in en and not (t == "" and s.texts("hi").get(suf, "") == ""):
                    stale.append(f"backend: {i} not in en.json (run extract)")
                elif i in en and en[i] != t:
                    stale.append(f"English changed since extract: {i}")
            en_of = {sid(s, suf): t for suf, t in e_texts.items()}
            edits += slot_edits(s, srcf, tr_ok, en_of)
        new = apply(text, edits)
        if new != text:
            changed[path] = new
    gone = [i for i in en if i.startswith("be:") and i not in seen]
    if gone:
        stale.append(f"{len(gone)} backend id(s) in en.json no longer in the code, e.g. {gone[:3]}")

    # check what would be written: Python compiles and reads back; the JS loads in node and reads back
    problems = verify(root, changed, tr_ok, fe)
    # the picker offers a beta language once its texts are in
    if not problems:
        lp = fe_dir(root).parent / "langs.js"
        old = lp.read_text(encoding="utf-8")
        m = re.search(r"export const BETA_READY = \[(.*?)\]", old)
        if not m:
            problems.append("langs.js: no BETA_READY list")
        else:
            have = set(re.findall(r"'(\w+)'", m.group(1))) | {x for x, t in tr_ok.items() if t}
            ready = ", ".join(f"'{x}'" for x in NEW if x in have)
            new = old[:m.start()] + f"export const BETA_READY = [{ready}]" + old[m.end():]
            if new != old:
                changed[lp] = new
    for s in stale:
        print("  stale:", s)
    for p in problems:
        print("  PROBLEM:", p)
    print(f"\n{len(changed)} file(s) {'would change' if args.dry_run else 'changed'}:")
    for p in sorted(changed):
        print("  ", p.relative_to(root).as_posix())
    if problems:
        print("Not written: the result did not check out.")
        return 1
    if args.dry_run:
        return 0
    for p, text in changed.items():
        crlf = b"\r\n" in p.read_bytes()  # keep the file's own line endings
        p.write_text(text, encoding="utf-8", newline="\r\n" if crlf else "\n")
    return 0


def verify(root: Path, changed: dict[Path, str], tr: dict[str, dict], fe_before: dict) -> list[str]:
    problems = []
    py = {p: t for p, t in changed.items() if p.suffix == ".py"}
    for p, t in py.items():
        try:
            compile(t, str(p), "exec")
        except SyntaxError as e:
            problems.append(f"{p.name}: {e}")
    if problems:
        return problems
    before = {s.id: [s.texts(x) for x in OLD] for s in be_slots(root) if s.ok()}
    after = be_slots(root, py)
    if {s.id: [s.texts(x) for x in OLD] for s in after if s.ok()} != before:
        problems.append("backend: an English, Hindi or Arabic text (or a table) changed")
    for s in after:
        if not s.ok():
            continue
        e_texts = s.en_texts()[0]
        for lang in tr:
            got = s.texts(lang)
            for suf in e_texts:
                want = tr[lang].get(sid(s, suf))
                if want is not None and got.get(suf) != want:
                    problems.append(f"{sid(s, suf)} [{lang}] reads back {got.get(suf)!r}")
    js = {p: t for p, t in changed.items() if p.suffix == ".js"}
    if js:
        with tempfile.TemporaryDirectory() as d:
            files = []
            for p, t in js.items():
                f = Path(d) / p.name
                f.write_text(t, encoding="utf-8")
                files.append(f)
            back = node_load(files)
        for area, langs in back.items():
            for lang in OLD:
                if langs.get(lang) != fe_before[area].get(lang):
                    problems.append(f"{area}.js: the {lang} block changed")
            for lang, items in tr.items():
                for k in fe_before[area].get("en", {}):
                    want = items.get(f"fe:{area}:{k}")
                    if want is not None and langs.get(lang, {}).get(k) != want:
                        problems.append(f"fe:{area}:{k} [{lang}] reads back different")
    return problems[:50]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("extract", "check", "merge"))
    ap.add_argument("--root", default=str(ROOT), help="the repository to read / write (default: this one)")
    ap.add_argument("--src", default=None, help="the folder of <lang>.json (default: <root>/docs/i18n_src)")
    ap.add_argument("--langs", default=",".join(NEW), help="comma-separated, default all seven")
    ap.add_argument("--dry-run", action="store_true", help="validate and show what would change; write nothing")
    ap.add_argument("--force", action="store_true", help="write the valid texts even when some failed")
    args = ap.parse_args(argv)
    args.src = args.src or str(Path(args.root) / "docs" / "i18n_src")
    args.langs = [x.strip() for x in args.langs.split(",") if x.strip()]
    if unknown := [x for x in args.langs if x not in NEW]:
        ap.error(f"unknown language(s) {unknown}; these are {', '.join(NEW)}")
    return {"extract": cmd_extract, "check": cmd_check, "merge": cmd_merge}[args.cmd](args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
