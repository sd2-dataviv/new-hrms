"""
Roadmap 28 K: the areas a custom HR role is built from, and what each HR route needs.

    AREAS                          key -> label, what it covers, the API prefixes in it
    SWITCHES                       approve, download and the four sensitive-field switches
    area_for_path(path)            the area of an API path (longest prefix), or None
    need(method, path)             (area, "view" | "change", switch or None) for an HR route
    TEMPLATES                      the built-in sub-roles as areas + switches, to copy

An HR route (one behind require_admin, an HR area or an HR permission) with no area is refused to a
custom role: a new screen is closed until it is put in an area here (a unit test lists every route).
"""
from __future__ import annotations

import re

LEVELS = ("none", "view", "change")
_RANK = {"none": 0, "view": 1, "change": 2}

# key: (label, covers, API prefixes)
AREAS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "employees": ("Employees", "Profiles, profile changes, custom fields, imports, sign-in requests, search",
                  ("/api/employees", "/api/custom-fields", "/api/imports", "/api/profile", "/api/access-requests",
                   "/api/org/employees", "/api/org/nationals", "/api/team", "/api/search")),
    "joining": ("Joining and leaving", "Joiners, pre-boarding, probation, job changes, exits, internships, "
                "manpower plan, journeys",
                ("/api/preboarding", "/api/probation", "/api/job-changes", "/api/exits", "/api/internships",
                 "/api/manpower", "/api/journeys")),
    "attendance": ("Attendance", "Attendance, punches, corrections, shifts, roster, timesheets, overtime, "
                   "TimeGuard, devices, kiosks, face, field and GPS, shop floor, AI agents",
                   ("/api/attendance", "/api/shifts", "/api/timesheets", "/api/overtime", "/api/timeguard",
                    "/api/devices", "/api/kiosks", "/api/face", "/api/field", "/api/shopfloor", "/api/factory",
                    "/api/agents")),
    "leave": ("Leave and holidays", "Leave approvals and balances, holidays, leave policy",
              ("/api/leaves", "/api/holidays")),
    "payroll": ("Payroll", "Payroll runs, salary, structures, grades, revisions, holds, inputs, off-cycle, "
                "advances, payouts, payees, contractor agencies, tax, benchmarks, incentives",
                ("/api/payroll", "/api/salary", "/api/pay-grades", "/api/pay-revisions", "/api/advances",
                 "/api/payouts", "/api/payees", "/api/tax", "/api/benchmarks", "/api/agencies", "/api/incentives")),
    "expenses": ("Expenses", "Claims and reimbursements", ("/api/expenses",)),
    "compliance": ("Compliance", "Statutory files, dues and challans, PT and LWF, minimum wages, Gulf WPS, "
                   "contract labour", ("/api/compliance", "/api/gulf", "/api/contract-labour",
                                       "/api/jamaica")),                  # §79
    "benefits": ("Benefits", "Plans and enrolment", ("/api/benefits",)),
    "documents": ("Documents", "Letters, vault, e-sign and agreements",
                  ("/api/documents", "/api/vault", "/api/agreements", "/api/esign")),
    "hiring": ("Hiring", "Jobs, candidates, interviews, offers, channels, hiring agencies",
               ("/api/recruit", "/api/candidates", "/api/hiring", "/api/offers", "/api/interviews")),
    "performance": ("Performance", "Cycles, reviews, goals, OKRs, feedback, awards, tasks, AI review write-up",
                    ("/api/performance", "/api/goals", "/api/okrs", "/api/feedback", "/api/awards",
                     "/api/reviews", "/api/one-on-ones", "/api/tasks", "/api/leaderboards", "/api/kpi-updates")),
    "succession": ("Succession", "Critical roles, successor slates and talent reviews (restricted: §74)",
                   ("/api/succession",)),
    "disclosures": ("Disclosures", "Yearly disclosure forms and people's answers (restricted: §80)",
                    ("/api/disclosures",)),
    "learning": ("Learning and surveys", "Courses, rules, surveys, HR policies, the feed",
                 ("/api/learning", "/api/surveys", "/api/hr-policies", "/api/feed")),
    "helpdesk": ("Helpdesk", "Other people's tickets, helpdesk set-up", ("/api/help",)),
    "relations": ("Employment Relations", "Disciplinary cases: notices, inquiries, penalties, appeals",
                  ("/api/discipline",)),
    "gate_assets": ("Gate and assets", "Gate desk, visitors, material passes, assets", ("/api/gate", "/api/assets")),
    "supplies": ("Supplies", "Catalogue, stores, stock, requests, orders, budgets and reports (§76)", ("/api/supplies",)),
    "reports": ("Reports and AI", "Dashboards, analytics, report builder, scheduled reports, alerts, AI assistant",
                ("/api/analytics", "/api/reports", "/api/report-builder", "/api/alerts", "/api/ai", "/api/llm",
                 "/api/team-efficiency")),
    "organisation": ("Organisation", "Entities, sites, departments, workflows, integrations, messaging, "
                     "notifications, billing, setup checklist",
                     ("/api/org", "/api/locations", "/api/departments", "/api/workflow", "/api/integrations",
                      "/api/messaging", "/api/notifications", "/api/billing", "/api/health", "/api/calendar-feeds",
                      "/api/sso", "/api/setup-checklist")),
    "privacy": ("Privacy", "Consent, retention, legal holds, breaches", ("/api/privacy",)),
    "security": ("Security and audit", "Audit log, security controls and registers, access reviews, "
                 "evidence pack, sign-in security",
                 ("/api/audit", "/api/security-controls", "/api/access-reviews", "/api/evidence-pack",
                  "/api/security", "/api/hr-access-roles")),
    "cctv": ("CCTV Alerts setup", "Zones, cameras, rules, detection sources and CCTV staff (68); the alerts "
             "themselves are for CCTV staff only", ("/api/cctv/setup",)),
}

SWITCHES: dict[str, str] = {
    "approve": "Approve and pay (finalise payroll, bank files, payouts, instant reimbursements, advances)",
    "download": "Download files (exports and downloads)",
    "sens_pay": "See pay (salary, rate)",
    "sens_bank": "See bank details",
    "sens_tax": "See tax ids (PAN, UAN, ESIC, PF)",
    "sens_personal": "See personal details (date of birth, address, phone, ID numbers)",
    "sens_full_ids": "See full ID numbers and accounts (Show; each Show is logged)",          # §66 phase 6
    "ai_insights": "See AI Insights (people's AI questions and answers)",
    "sens_restricted": "See restricted documents (e.g. medical, police record)",
}

# money leaves the company: needs the approve switch (and Change on the area)
_APPROVE = re.compile(r"^/api/(payroll/finalise$|payroll/off-cycle/[^/]+/finalise$"
                      r"|payouts/batches/[^/]+/(approve|send-code|file)$|payroll/holds/[^/]+/release$"
                      r"|payroll/new-hires/([^/]+/approve|approve-many)$"
                      r"|expenses/claims/[^/]+/pay-now$|advances/[^/]+/approve$"
                      r"|incentives/(runs|lines)/[^/]+/approve$"
                      r"|payouts/lines/[^/]+/retry$|expenses/travel/[^/]+/(advance-paid|recover)$)")
# a POST that only reads (a preview, a search, a question)
_READ_POST = re.compile(r"^/api/(report-builder/(preview|builtin/[^/]+/preview)"
                        r"|llm/query(/stream)?|recruit/pool/search|benchmarks/offer-check"
                        r"|face/live/[0-9]+/whep|face/live/session"          # §78 L: watching a camera
                        r"|compliance/settlements/preview|[a-z0-9/_-]+/reveal)$")
# a POST that reads and hands over a file (a report export)
_FILE_POST = re.compile(r"^/api/(report-builder/(run|builtin/[^/]+/run)|compliance/draft-report)$")
# a GET that hands over a file (the same rule the export log uses)
_FILE = re.compile(r"(\.(xlsx|xls|csv|pdf|txt|zip|sif|json)$)|-sif$|/(export|download|file|files|proof|preboarding)(/|$)"
                   r"|/jamaica/p24/\d+$")                          # §79: the P24 preview is a PDF
_SAFE = frozenset({"GET", "HEAD", "OPTIONS"})

_PREFIXES = sorted(((p, k) for k, (_, _, ps) in AREAS.items() for p in ps), key=lambda x: -len(x[0]))


def area_for_path(path: str) -> str | None:
    for p, k in _PREFIXES:
        if path == p or path.startswith(p + "/"):
            return k
    return None


def need(method: str, path: str) -> tuple[str | None, str, str | None]:
    """What an HR route needs: (area, level, switch)."""
    area = area_for_path(path)
    if _APPROVE.match(path):
        return area, "change", "approve"
    m = method.upper()
    if m in _SAFE:
        return area, "view", ("download" if _FILE.search(path) else None)
    if _READ_POST.match(path):
        return area, "view", None
    if _FILE_POST.match(path):
        return area, "view", "download"
    return area, "change", None


def level_ok(have: str | None, want: str) -> bool:
    return _RANK.get(have or "none", 0) >= _RANK[want]


def clean(areas: dict | None, switches: dict | None) -> tuple[dict, dict]:
    """Only known areas with view / change, only known switches set to true."""
    a = {k: v for k, v in (areas or {}).items() if k in AREAS and v in ("view", "change")}
    s = {k: True for k, v in (switches or {}).items() if k in SWITCHES and v is True}
    return a, s


_ALL = list(AREAS)
_SENS = ("sens_pay", "sens_bank", "sens_tax", "sens_personal")
# the built-in sub-roles (17 C), as areas + switches, to copy into a new role
TEMPLATES: dict[str, dict] = {
    "full": {"areas": {k: "change" for k in _ALL},
             "switches": {"approve": True, "download": True, "ai_insights": True, "sens_restricted": True,
                          "sens_full_ids": True, **{k: True for k in _SENS}}},
    "assistant": {"areas": {**{k: "change" for k in _ALL if k not in ("payroll", "compliance", "privacy",
                                                                      "relations")},
                            "privacy": "view"},
                  "switches": {"download": True, "sens_personal": True}},
    "payroll": {"areas": {**{k: "change" for k in _ALL if k not in ("performance", "helpdesk", "privacy",
                                                                    "relations", "cctv")},
                          "privacy": "view"},
                "switches": {"approve": True, "download": True, "sens_full_ids": True, **{k: True for k in _SENS}}},
    "auditor": {"areas": {k: "view" for k in _ALL if k != "relations"},
                "switches": {"download": True, "sens_full_ids": True, **{k: True for k in _SENS}}},
}
for _t in ("assistant", "payroll", "auditor"):                 # §74: succession is full HR's unless given
    TEMPLATES[_t]["areas"].pop("succession", None)
    TEMPLATES[_t]["areas"].pop("disclosures", None)            # §80: and so are disclosures
