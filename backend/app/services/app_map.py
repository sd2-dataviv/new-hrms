"""The app map for the AI Assistant: where each page is in the menu, what it is for and the steps of the common
jobs there, for one person (their permissions, the modules that are on).

  pages_for(db, user)            every page the person can open now (both=True: with its Manage place)
  find(db, user, text, limit)    the pages that fit a question best, each with the task that fits
  mentioned(pages, answer)       the pages an answer names, for the links under it

  app/ai/app_map.json    the menu as data, written by frontend/scripts/build-app-map.mjs (never by hand)
  app/ai/app_notes.json  by hand: what a page is for, other words people use for it, tasks and their steps.
                         A task with "needs" (a permission) is only for people who hold it, one with
                         "without" only for people who do not; neither key leaves this module.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from app.core.langs import WORD
from app.core.permissions import permissions_for_user

_DIR = Path(__file__).resolve().parent.parent / "ai"
SEP = " › "
LABEL, DO, WHAT = 3.0, 1.5, 1.0       # what a word counts for in a label or `words`, a task's `do`, `what`
PHRASE = 0.5                          # extra when all the words of a two-word entry of `words` are asked
KEEP = 0.4                            # a page stays when it scores this share of the best one
MINE = 1.2                            # "my payslip": the person's own page first


# ─────────────────────────────────────────────────────────────── the menu, as Sidebar.jsx builds it

def _has_case(db, user) -> bool:
    from app.services import discipline
    return bool(discipline.mine(db, user))


def _ai(db, user) -> bool:
    from app.services import ai_chat                    # here: ai_chat imports the agent, which reads this map
    return ai_chat.allowed(db, user)


# One rule for each `when` of the menu (useMenuShown in Sidebar.jsx); only the ones the map uses are run
WHEN = {"cases": _has_case, "ai": _ai}


def _plan(db, user) -> dict:
    """What GET /api/plan tells the menu: the modules off for the company and for the cloud plan."""
    from app.routers.cloud import my_plan
    return my_plan(db=db, me=user)


def _off(plan: dict | None) -> set[str]:
    if not plan:
        return set()
    return set(plan.get("company_off") or ()) | set((plan.get("modules_off") or ()) if plan.get("cloud") else ())


def _menu(perms, plan: dict | None = None, shown: dict | None = None) -> dict:
    """visibleMenu of Sidebar.jsx: {"me": [[group, [path]]], "manage": [[group, [path]]], "profile": [path]}."""
    menu, off, on = _data()["menu"], _off(plan), shown or {}

    def allowed(p: dict) -> bool:
        return ((not p.get("permission") or p["permission"] in perms)
                and (not p.get("without") or p["without"] not in perms)
                and (not p.get("when") or bool(on.get(p["when"])))
                and (not p.get("area") or "hr.custom" not in perms or f"area.{p['area']}.view" in perms)
                and (not p.get("cloud") or bool(plan and plan.get("cloud")))
                and not off.intersection(p.get("modules") or ()))

    ok = [p for p in menu["pages"] if allowed(p)]

    def space(key: str, extra) -> list:
        rows = [[g, [p["path"] for p in ok if p.get(key) == g and extra(p)]] for g, _label in menu["groups"][key]]
        return [r for r in rows if r[1]]

    return {"me": space("me", lambda p: True),
            "manage": space("manage", lambda p: not p.get("manage_needs") or p["manage_needs"] in perms),
            "profile": [p["path"] for p in ok if p.get("profile")]}


def _pages(db, user) -> list[dict]:
    """pages_for, with more: "manage", the page's place in the Manage space if the person has one, and each
    task as the notes have it."""
    if not getattr(user, "is_active", True):
        return []                                       # a former employee has /alumni only
    data = _data()
    menu = data["menu"]
    perms = permissions_for_user(user)
    seen = _menu(perms, _plan(db, user), {k: WHEN[k](db, user) for k in data["when"]})
    switch = any(g != "Home" for g, _ in seen["manage"])      # Sidebar.jsx: no Manage space without work in it
    names = {s: dict(menu["groups"][s]) for s in ("me", "manage")}
    out: dict[str, dict] = {}

    def add(path: str, where: str, manage: bool = False) -> None:
        if path not in out:
            note = data["notes"].get(path) or {}
            tasks = [t for t in note.get("tasks") or [] if (not t.get("needs") or t["needs"] in perms)
                     and (not t.get("without") or t["without"] not in perms)]
            out[path] = {"path": path, "label": data["labels"][path], "where": where, "what": note.get("what", ""),
                         "tasks": tasks, "words": list(note.get("words") or [])}
        if manage:
            out[path]["manage"] = where

    for s in ("me", "manage") if switch else ("me",):
        for g, paths in seen[s]:
            # the names of the two spaces are on the screen only for people who have both
            where = f"{menu['spaces'][s]}{SEP}{names[s][g]}" if switch else names[s][g]
            for path in paths:
                add(path, where, s == "manage")
    for path in seen["profile"]:
        add(path, menu["profile"])
    return list(out.values())


def _public(p: dict) -> dict:
    return {"path": p["path"], "label": p["label"], "where": p["where"], "what": p["what"],
            "tasks": [_task(t) for t in p["tasks"]], "words": p["words"]}


def _task(t: dict) -> dict:
    return {"do": t["do"], "how": t["how"]}


def pages_for(db, user, both: bool = False) -> list[dict]:
    """Every page this person can open now (their role, permissions, the modules that are on).
    Each: {"path": "/hr-policies", "label": "HR Policies", "where": "Manage › Workplace",
           "what": "one short line: what the page is for", "tasks": [{"do": "...", "how": "..."}],
           "words": ["policy", "niyam", ...]}
    `where` is the menu place the person sees: "My Space › Company" for people with both spaces, "Company" for
    the others, "Profile Menu" for the menu under their name. A page in both spaces: its My Space place.
    both=True adds "manage": the page's place in the Manage space for this person, or None."""
    return [_public(p) | ({"manage": p.get("manage")} if both else {}) for p in _pages(db, user)]


# ─────────────────────────────────────────────────────────────── words

_STOP = frozenset("""
a an and are as at be been by can could did do does for from has have how i if in into is it its me my of on or
our please shall should so than that the their them then there these they this to us was we were what when where
which who whom why will with would you your am any some want need like tell show see view find get got open go
look check know about also just now here
hi hello hey thanks thank thx ok okay bye good morning evening night yes no
hr company office app hrms system portal software page screen option menu tab button section link
kahan kaha kahaan kidhar kaise kese kaisay kya kyu kyun kab kaun kitna kitni kitne
hai hain h ho hoga hogi hota hoti tha thi hu hun hoon
ka ki ke ko mein mai main se par pe tak aur ya bhi toh na nahi nahin
mera meri mere mujhe mujhko hum hame hamein hamara hamari apna apni apne aap aapka
karna karni karne kare karein karu karun karo kar karta karti karte kiya krna kre kru
chahiye chahta chahti sakta sakti sakte milega milegi milta milti dekhna dekhe dekhu dekho batao bataye bata
wala wali wale yeh ye woh wo
""".split())
_MY = frozenset("my mine own mera meri mere apna apni apne".split())
_WEAK = frozenset({"help"})           # "help me apply for leave" is not about the Help page
_THANKS = frozenset("thanks thank thx thankyou shukriya dhanyavad dhanyawad".split())

# What people do, in every way they write it; the first word of a line stands for the rest.
# An action is on many pages: it helps to choose the task, never the page.
_ACTS = {
    "add": "create new make banana banaye banau banaun banao bana jodna jode jodu jodo naya nayi naye",
    "change": "update edit modify badle badalna badlna badal badlu badlun badlo badalni",
    "apply": "request ask application lena leni lene lu lun loon mangna mange maang maangna",
    "submit": "send fill enter dalna dale daalna dalu daalu dalun bharna bhare bharu bharun bharo bhejna bheje bhejo",
    "mark": "lagana lagani lagaye lagau lagaun lagao",
    "approve": "approval sanction manzoor manjoor manjur manzuri",
    "reject": "decline refuse",
    "download": "export print nikalna nikale nikalu nikalun nikalo nikal",
    "upload": "attach",
    "cancel": "withdraw cancellation wapas vapas",
    "remove": "delete hatana hataye hatao hata",
}
_ALIKE = {"correct": "correction regularise regularize regularisation regularization sudhar sudharna sudhare"}
_SAME = {v: k for group in (_ACTS, _ALIKE) for k, vs in group.items() for v in (k, *vs.split())}

# Two words people also write as one
_JOIN = [(re.compile(p), f" {to} ") for p, to in (
    (r"\b(?:salary|pay)[\s-]*slips?\b", "payslip"),
    (r"\b(?:check|clock)[\s-]*in\b", "checkin"),
    (r"\b(?:check|clock)[\s-]*out\b", "checkout"),
    (r"\b(?:1|one)\s*(?::|-|on|to)\s*(?:1|one)s?\b", "oneonone"),
    (r"\bhelp[\s-]+desk\b", "helpdesk"),
    (r"\b(?:sign|log)[\s-]*in\b", "signin"),
    (r"\be[\s-]*sign(?:ature|ing|ed)?s?\b", "esign"),
    (r"\bfull\s+(?:and|n)\s+final\b|\bf\s*(?:and|n)\s*f\b", "fnf"),
    (r"\bwork\s+from\s+home\b", "wfh"),
    (r"\bcomp(?:ensatory)?[\s-]*offs?\b", "compoff"),
    (r"\bform[\s-]*16\b", "form16"),
    (r"\btime[\s-]+sheets?\b", "timesheet"),
    (r"\bover[\s-]+time\b", "overtime"),
)]
_ODD = {"bonuses": "bonus", "statuses": "status", "news": "news"}


def _singular(w: str) -> str:
    if w in _ODD:
        return _ODD[w]
    if len(w) > 3 and w.isascii():
        if w.endswith("ies"):
            return w[:-3] + "y"
        if w.endswith(("sses", "xes", "zes", "ches", "shes")):
            return w[:-2]
        if w.endswith("s") and not w.endswith(("ss", "us", "is")):
            return w[:-1]
    return w


def _base(w: str) -> str:
    """The word that is meant: "policies" is policy; "updating" and "badle" are change."""
    s = _singular(w)
    tries = [w, s]
    if w.endswith("ing"):
        tries += [w[:-3], w[:-3] + "e", w[:-4]]
    elif w.endswith("ied"):
        tries += [w[:-3] + "y"]
    elif w.endswith("ed"):
        tries += [w[:-2], w[:-1], w[:-3]]
    return next((_SAME[c] for c in tries if c in _SAME), s)


def _fold(w: str) -> str:
    """One spelling for a doubled letter: "chhutti" and "chutti", "sallary" and "salary"."""
    return re.sub(r"(.)\1+", r"\1", w)


def _keys(text: str) -> list[str]:
    """The words of a text that say something, in one form: lower case, singular, folded."""
    t = (text or "").lower().replace("&", " and ").replace("_", " ")
    for rx, to in _JOIN:
        t = rx.sub(to, t)
    return [_fold(_base(w)) for w in WORD.findall(t) if len(w) > 1 and w not in _STOP and _singular(w) not in _STOP]


_ACTIONS = frozenset(_fold(k) for k in _ACTS)


# ─────────────────────────────────────────────────────────────── the two files, read once

@lru_cache(maxsize=1)
def _data() -> dict:
    menu = json.loads((_DIR / "app_map.json").read_text(encoding="utf-8"))
    notes = json.loads((_DIR / "app_notes.json").read_text(encoding="utf-8"))["pages"]
    index: dict[str, dict] = {}
    seen_in: dict[str, int] = {}
    for n, p in enumerate(menu["pages"]):
        note = notes.get(p["path"]) or {}
        words = [frozenset(_keys(w)) for w in note.get("words") or []]
        label, what = frozenset(_keys(p["label"])), frozenset(_keys(note.get("what", "")))
        one = frozenset(k for w in words if len(w) == 1 for k in w)
        many = [w for w in words if len(w) > 1]
        do = {t["do"]: frozenset(_keys(t["do"])) for t in note.get("tasks") or []}
        index[p["path"]] = {"order": n, "label": label, "one": one, "many": many, "what": what, "do": do,
                            "name": re.compile(rf"(?<!\w){_phrase(p['label'])}(?!\w)", re.I)}
        for k in set().union(label, one, what, *many, *do.values()):
            seen_in[k] = seen_in.get(k, 0) + 1
    total = len(menu["pages"])
    return {"menu": menu, "notes": notes, "index": index,
            "labels": {p["path"]: p["label"] for p in menu["pages"]},
            "when": sorted({p["when"] for p in menu["pages"] if p.get("when")}),
            "rare": {k: math.log(1 + total / n) for k, n in seen_in.items()},     # a rare word says more
            "places": _places(menu)}


# ─────────────────────────────────────────────────────────────── find

def find(db, user, text: str, limit: int = 4) -> list[dict]:
    """The pages that fit these words best, best first: the dicts of pages_for plus "score" (> 0)
    and "task" (the one task that fits best, or None). [] when nothing fits. No network, no model: fast.
    A page in both spaces: its Manage place when the task needs manage rights."""
    data = _data()
    rare = data["rare"]
    said = WORD.findall((text or "").lower())
    asked = {k for k in _keys(text) if k in rare}
    if len(asked) > 1:
        asked = (asked - _WEAK) or asked
    if not asked - _ACTIONS or limit < 1 or (asked <= _WEAK and _THANKS.intersection(said)):
        return []                                       # small talk, or an action with nothing to do it on
    mine = any(w in _MY for w in said)
    found = []
    for p in _pages(db, user):
        ix = data["index"][p["path"]]
        strong = asked & (ix["label"] | ix["one"]) - _ACTIONS
        extra = 0.0
        for phrase in ix["many"]:
            if phrase <= asked:
                strong |= phrase - _ACTIONS
                extra += PHRASE * LABEL * sum(rare[k] for k in phrase)
        # the task that shares the most with the question, then the one with the fewest other words
        task, best = None, (0.0, 0)
        hit: frozenset[str] = frozenset()
        for t in p["tasks"]:
            do = ix["do"][t["do"]]
            got = asked & do
            fit = (sum(rare[k] for k in got), -len(do - got))
            if got - ix["label"] and fit > best:
                task, hit, best = t, got, fit
        got = strong | hit | (asked & ix["what"])
        if not got - _ACTIONS or (not strong and 2 * len(got - _ACTIONS) < len(asked - _ACTIONS)):
            continue                                    # not named, and less than half of the question
        score = extra + sum(rare[k] * (LABEL if k in strong else DO if k in hit else WHAT) for k in got)
        score *= math.sqrt(len(got) / len(asked))
        if mine and p["label"].startswith("My "):
            score *= MINE
        row = _public(p) | {"score": round(score, 2), "task": _task(task) if task else None}
        if task and task.get("needs") and p.get("manage"):
            row["where"] = p["manage"]
        named = len(p["label"]) if ix["name"].search(text) else 0     # the same score: the label as written first
        found.append((-score, -named, ix["order"], bool(strong), row))
    if any(f[3] for f in found):                        # a page named by its label or words: the others are noise
        found = [f for f in found if f[3]]
    found.sort(key=lambda f: f[:3])
    return [f[4] for f in found[:limit] if f[0] <= KEEP * found[0][0]]


# ─────────────────────────────────────────────────────────────── mentioned

_OPENS = "*_`\"'“‘["
_CLOSES = r"[*_`\"'”’\])]*"
_TAB = re.compile(_CLOSES + r"\s+tabs?\b", re.I)
_PART = re.compile(r"[ \t]+[A-Z][a-z]")
_CUE = re.compile(_CLOSES + r"\s*(?:[›»→>:(]|-+>|(?:page|screen|menu|section)\b|$)", re.I | re.M)
_BULLET = re.compile(r"^[\s\-•*#>\d.)]*")


def _phrase(label: str) -> str:
    return r"\s+".join(r"(?:&|and)" if w in ("&", "and") else re.escape(w) for w in label.split())


def _places(menu: dict):
    """The menu places in an answer ("Manage › Performance & Learning"): they name groups, not pages."""
    groups = sorted({label for s in ("me", "manage") for _g, label in menu["groups"][s]}, key=len, reverse=True)
    spaces = "|".join(_phrase(s) for s in menu["spaces"].values())
    return re.compile(rf"(?<!\w)(?:(?:{spaces})\s*(?:[›»→>/:]|-+>)\s*(?:{'|'.join(_phrase(g) for g in groups)})"
                      rf"|{'|'.join(_phrase(g) for g in groups if ' ' in g)})(?!\w)", re.I)


def _as_name(text: str, start: int, end: int) -> bool:
    """Is this one-word label written as the page's name, not as a common word that starts a sentence?"""
    after = text[end:end + 24]
    if _TAB.match(after) or _PART.match(after):
        return False                                    # "the Reports tab" of another page, its "Reports Library"
    line = text[text.rfind("\n", 0, start) + 1:start]
    lead = _BULLET.sub("", line).rstrip(_OPENS + " ")
    if lead and lead[-1] not in ".!?":
        return True                                     # inside a sentence, with its capital letter
    return text[start - 1:start] in tuple(_OPENS) or bool(_CUE.match(after))


def mentioned(pages: list[dict], answer: str, limit: int = 3) -> list[dict]:
    """The pages an answer names (label as a whole phrase, any letter case, or the path), in the order they
    appear, each once: [{"path", "label", "where"}]. Short labels that are common words (Home, Inbox, Reports…)
    count only when the answer writes them as a name (Title Case as in the label).
    A page given twice: the first one counts, so put the rows of find() before the rest."""
    text = _data()["places"].sub(lambda m: " " * len(m.group()), answer or "")
    at: dict[str, int] = {}
    for p in sorted(pages, key=lambda p: -len(p["label"])):         # "My Documents" before "Documents"
        one = len(p["label"].split()) == 1
        rx = re.compile(rf"(?<![\w/-]){_phrase(p['label'])}(?!-?\w)", 0 if one else re.I)
        for m in list(rx.finditer(text)):
            if not one or _as_name(text, m.start(), m.end()):
                at[p["path"]] = min(at.get(p["path"], m.start()), m.start())
            text = text[:m.start()] + " " * (m.end() - m.start()) + text[m.end():]
        path = re.search(rf"(?<![\w/.-]){re.escape(p['path'])}(?![\w-]|[/?]\w)", answer or "")
        if path:
            at[p["path"]] = min(at.get(p["path"], path.start()), path.start())
    first: dict[str, dict] = {}
    for p in pages:
        first.setdefault(p["path"], p)
    return [{"path": k, "label": first[k]["label"], "where": first[k]["where"]}
            for k in sorted(at, key=lambda k: at[k])[:max(limit, 0)]]
