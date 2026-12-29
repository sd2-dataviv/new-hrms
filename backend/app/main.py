from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.core.config import CORS_FIXED_ORIGINS, settings
from app.core.rate_limit import limiter

from app.routers import analytics, attendance, auth, audit, documents, employees, hr_policies, leaves, llm, payroll, reviews, platform_sso
from app.routers import alerts, attendance_webhook, analytics_me, tasks, notifications, team, goals, analytics_org, departments, access_requests, face
from app.routers import holidays, locations, shifts, corrections, timesheets, timeguard, ai_settings, kiosks, agencies, reports, org
from app.routers import compliance, overtime, gulf, devices, adms, messaging, shopfloor, imports, integrations, public_api, factory
from app.routers import inbox, custom_fields  # noqa: E402  Phase 10 B
from app.routers import workflow  # noqa: E402  Phase 10 C
from app.routers import leave_types as leave_types_router  # noqa: E402  38 A
from app.routers import journeys  # noqa: E402  Phase 11 A
from app.routers import candidates  # noqa: E402  Phase 11 B
from app.routers import app_info  # noqa: E402  34 E2
from app.routers import preboarding  # noqa: E402  Phase 11 C
from app.routers import exits  # noqa: E402  Phase 13
from app.routers import expenses  # noqa: E402  Phase 14 A
from app.routers import tax  # noqa: E402  Phase 14 E
from app.routers import helpdesk  # noqa: E402  Phase 14 B
from app.routers import assets  # noqa: E402  Phase 14 C
from app.routers import vault  # noqa: E402  Phase 14 D
from app.routers import profile  # noqa: E402  Phase 14 F
from app.routers import performance  # noqa: E402  Phase 15 B
from app.routers import okr  # noqa: E402  Phase 15 C
from app.routers import job_changes  # noqa: E402  Phase 15 D
from app.routers import salary  # noqa: E402  Roadmap 26 D
from app.routers import surveys  # noqa: E402  Phase 16 A
from app.routers import feed  # noqa: E402  Phase 16 B
from app.routers import security  # noqa: E402  Phase 17 A
from app.routers import system  # noqa: E402  roadmap 20
from app.routers import system_settings  # noqa: E402  roadmap 57
from app.routers import sso, scim  # noqa: E402  Phase 17 B
from app.routers import report_builder  # noqa: E402  Phase 17 D
from app.routers import privacy  # noqa: E402  Phase 17 C
from app.routers import hiring  # noqa: E402  Phase 11 D
from app.routers import probation  # noqa: E402  Phase 12
from app.routers import internships  # noqa: E402  internships (§11)
from app.routers import health  # noqa: E402  Go-live Stage 4
from app.routers import oauth as mcp_oauth_router  # noqa: E402  AI-3
from app.routers import ai_insights  # noqa: E402  AI-4
from app.routers import agents as agents_router  # noqa: E402  47 B
from app.routers import my_cards as my_cards_router  # noqa: E402  61
from app.routers import app_pages  # noqa: E402  51

# MCP server (thin proxy over this same API). Importing tool_loader registers
# every @mcp.tool() onto the shared `mcp` instance.
from app.mcp.server import mcp
from app.mcp import tool_loader  # noqa: F401  registers tools on `mcp`

# 34 S: with several workers a session kept in one process is unknown to the others
import os as _os  # noqa: E402
mcp_app = mcp.http_app(path="/", stateless_http=int(_os.environ.get("WEB_CONCURRENCY") or 1) > 1 or None)


def _adopt_face_model() -> None:
    """Once per database: the old default face model setting (or .env's) becomes a Face Models row."""
    from app.core.database import SessionLocal
    from app.services import face_model
    db = SessionLocal()
    try:
        if face_model.adopt_settings(db):
            print("[FACE] The default face model is now under System Console -> Settings")
    except Exception as err:  # noqa: BLE001 - never stops the start; tried again at the next one
        db.rollback()
        print(f"[FACE] Could not move the face model setting: {err}")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.scheduler import start_scheduler, stop_scheduler
    from app.core import log_redact             # tokens and link secrets kept out of the logs
    log_redact.install()
    import gc                                   # load test 34 L: GC was ~30 % of the 5,000-row pages
    gc.collect()
    gc.freeze()                                 # what startup loaded is never scanned again
    gc.set_threshold(50_000, 10, 10)
    if settings.is_production and not (settings.PUBLIC_APP_URL or "").strip():
        print("[SECURITY] PUBLIC_APP_URL is not set: links in messages use only an address CORS allows "
              "(CORS_ORIGIN_REGEX). Set PUBLIC_APP_URL to the address people open, e.g. https://hrms.example.com")
    from app.services import key_check          # 48 A2: the right encryption key for this database?
    key_check.run()
    _adopt_face_model()
    start_scheduler()
    # Run the MCP session-manager lifespan alongside the scheduler so the
    # mounted /mcp app is fully initialised.
    async with mcp_app.lifespan(app):
        yield
    stop_scheduler()


app = FastAPI(
    title="AI HR Management System",
    description="FastAPI backend for AI-powered HR management",
    version="1.0.0",
    lifespan=lifespan,
)


app.state.limiter = limiter
# Phase 10 A: one error format (RFC 9457 problem details) and a request id on every call
from app.core import errors as app_errors  # noqa: E402
from app.core.idempotency import IdempotencyMiddleware  # noqa: E402

app_errors.install(app)
app.add_exception_handler(RateLimitExceeded, app_errors.rate_limited)
# Middleware order (the last added runs first): request id -> CORS -> NaN guard -> idempotency -> the app
from app.core.plan_gate import PlanGateMiddleware  # noqa: E402  34 D: cloud plan (no-op standalone)
app.add_middleware(PlanGateMiddleware)
app.add_middleware(IdempotencyMiddleware)
app.add_middleware(app_errors.NonFiniteJsonGuard)   # NaN / Infinity in JSON bodies are a 422

app.add_middleware(
    CORSMiddleware,

    allow_origins=list(CORS_FIXED_ORIGINS),     # LAN access, the server itself, vite dev ports (core/config.py)
    # The frontend calls the backend on whichever host served it, so any
    # localhost / private-LAN origin must be accepted — not one hard-coded IP.
    allow_origin_regex=settings.CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # The browser may read these on cross-origin calls (the reference shown on errors, edit versions, ...)
    expose_headers=["X-Request-ID", "ETag", "Retry-After", "Content-Disposition", "Idempotency-Replayed", "X-Reason",
                    "X-Live-Session",                                          # §78 L: the live video's hang-up
                    "X-Total-Count"],
)
app.add_middleware(app_errors.RequestIdMiddleware)
from app.services.recruit_core import RememberBase  # noqa: E402  29: link address without PUBLIC_APP_URL
app.add_middleware(RememberBase)

app.include_router(auth.router, prefix="/api")
# Platform SSO: the password-less twin of /auth/login. Same prefix, so it
# lands at /api/auth/platform-session alongside it.
app.include_router(platform_sso.router, prefix="/api")
app.include_router(employees.router, prefix="/api")
app.include_router(attendance.router, prefix="/api")
app.include_router(attendance_webhook.router, prefix="/api")
from app.routers import offcycle, pay_inputs, salary_holds, payroll_checks  # noqa: E402  Roadmap 26 G, F, E (before payroll: its /payroll/{employee_id})
app.include_router(pay_inputs.router, prefix="/api")
app.include_router(salary_holds.router, prefix="/api")
app.include_router(payroll_checks.router, prefix="/api")   # Phase 5 (ONB-06)
app.include_router(offcycle.router, prefix="/api")
from app.routers import payouts  # noqa: E402  Roadmap 26 A
app.include_router(payouts.router, prefix="/api")
from app.routers import incentives  # noqa: E402  Phase 7 (§66)
app.include_router(incentives.router, prefix="/api")
from app.routers import dues  # noqa: E402  Roadmap 26 B
app.include_router(dues.router, prefix="/api")
from app.routers import tds_certificates  # noqa: E402  Roadmap 26 C
app.include_router(tds_certificates.router, prefix="/api")
from app.routers import payees  # noqa: E402  Roadmap 28 H
app.include_router(payees.router, prefix="/api")
app.include_router(payees.public, prefix="/api")
from app.routers import advances  # noqa: E402  Roadmap 28 I
app.include_router(advances.router, prefix="/api")
from app.routers import benefits  # noqa: E402  Roadmap 28 M
app.include_router(benefits.router, prefix="/api")
from app.routers import calendar_feeds  # noqa: E402  Roadmap 28 P
app.include_router(calendar_feeds.router, prefix="/api")
app.include_router(calendar_feeds.public, prefix="/api")
from app.routers import benchmarks  # noqa: E402  Roadmap 28 Q
app.include_router(benchmarks.router, prefix="/api")
from app.routers import wa_selfservice  # noqa: E402  Roadmap 28 L
app.include_router(wa_selfservice.router, prefix="/api")
from app.routers import esign  # noqa: E402  Roadmap 28 R
app.include_router(esign.router, prefix="/api")
app.include_router(esign.public, prefix="/api")
from app.routers import public_tasks  # noqa: E402  Phase 5: an outside vendor's step
app.include_router(public_tasks.public, prefix="/api")
from app.routers import accounting_apps  # noqa: E402  Roadmap 28 P
app.include_router(accounting_apps.router, prefix="/api")
app.include_router(accounting_apps.public, prefix="/api")
from app.routers import careers, interviews, recruit, recruit_channels, recruit_reports  # noqa: E402  Roadmap 29
app.include_router(recruit.router, prefix="/api")
app.include_router(interviews.router, prefix="/api")
app.include_router(interviews.public, prefix="/api")
app.include_router(careers.router, prefix="/api")
app.include_router(careers.public, prefix="/api")
app.include_router(app_info.public, prefix="/api")  # 34 E2: the phone app
app.include_router(recruit_channels.router, prefix="/api")
app.include_router(recruit_channels.public, prefix="/api")
app.include_router(recruit_reports.router, prefix="/api")
from app.routers import recruit_campaigns  # noqa: E402  §78 K
app.include_router(recruit_campaigns.router, prefix="/api")
from app.routers import gate as gate_router  # noqa: E402  Roadmap 33
app.include_router(gate_router.router, prefix="/api")
from app.routers import supplies as supplies_router  # noqa: E402  §76 (§66 phase 10)
app.include_router(supplies_router.router, prefix="/api")
from app.routers import cctv as cctv_router  # noqa: E402  Roadmap 68
app.include_router(cctv_router.router, prefix="/api")
from app.routers import manpower as manpower_router  # noqa: E402  34 B
app.include_router(manpower_router.router, prefix="/api")
from app.routers import letters as letters_router  # noqa: E402  48 A5
app.include_router(letters_router.router, prefix="/api")
from app.routers import learning as learning_router  # noqa: E402  34 J
app.include_router(learning_router.router, prefix="/api")
app.include_router(learning_router.public, prefix="/api")
from app.routers import learning_nudges as learning_nudges_router, system_lms  # noqa: E402  §75
app.include_router(learning_nudges_router.router, prefix="/api")
app.include_router(system_lms.router, prefix="/api")
from app.routers import push as push_router  # noqa: E402  Roadmap 34 E1
app.include_router(push_router.router, prefix="/api")
from app.routers import field as field_router  # noqa: E402  34 I1
app.include_router(field_router.router, prefix="/api")
from app.routers import access_reviews as access_reviews_router  # noqa: E402  34 K
app.include_router(access_reviews_router.router, prefix="/api")
app.include_router(access_reviews_router.evidence, prefix="/api")
from app.routers import security_controls as security_controls_router  # noqa: E402  35 B
app.include_router(security_controls_router.router, prefix="/api")
from app.routers import hr_access_roles as hr_access_roles_router  # noqa: E402  28 K
app.include_router(hr_access_roles_router.router, prefix="/api")
from app.routers import contract_labour as contract_labour_router  # noqa: E402  36
app.include_router(contract_labour_router.router, prefix="/api")
from app.routers import leaderboards as leaderboards_router  # noqa: E402  43 C
app.include_router(leaderboards_router.router, prefix="/api")
from app.routers import team_efficiency as team_efficiency_router  # noqa: E402  43 D
app.include_router(team_efficiency_router.router, prefix="/api")
from app.routers import discipline as discipline_router  # noqa: E402  43 B
app.include_router(discipline_router.router, prefix="/api")
from app.routers import case_access as case_access_router  # noqa: E402  §78 C
app.include_router(case_access_router.router, prefix="/api")
from app.routers import succession as succession_router  # noqa: E402  §74
app.include_router(succession_router.router, prefix="/api")
from app.routers import disclosures as disclosures_router  # noqa: E402  §80 D7
app.include_router(disclosures_router.router, prefix="/api")
from app.routers import contract_wages as contract_wages_router  # noqa: E402  36 C
app.include_router(contract_wages_router.router, prefix="/api")
from app.routers import contract_registers as contract_registers_router  # noqa: E402  36 D
app.include_router(contract_registers_router.router, prefix="/api")
app.include_router(payroll.router, prefix="/api")
app.include_router(documents.router, prefix="/api")
app.include_router(analytics.router, prefix="/api")
# Registered after /analytics so the admin routes keep their paths; /analytics/me/*
# is a distinct prefix and cannot shadow them.
app.include_router(analytics_me.router, prefix="/api")
app.include_router(llm.router, prefix="/api")
app.include_router(audit.router, prefix="/api")
app.include_router(alerts.router, prefix="/api")
app.include_router(leave_types_router.router, prefix="/api")   # 38 A: before /leaves/{id}
app.include_router(leaves.router,       prefix="/api")
app.include_router(hr_policies.router,  prefix="/api")
app.include_router(reviews.router,      prefix="/api")
app.include_router(tasks.router,         prefix="/api")
app.include_router(notifications.router, prefix="/api")
app.include_router(team.router,          prefix="/api")
app.include_router(goals.router,         prefix="/api")
app.include_router(analytics_org.router, prefix="/api")
from app.routers import analytics_workforce  # noqa: E402  §74
app.include_router(analytics_workforce.router, prefix="/api")
app.include_router(departments.router,   prefix="/api")
app.include_router(access_requests.router, prefix="/api")
app.include_router(face.router,           prefix="/api")
from app.routers import face_live as _face_live_router  # noqa: E402  §78 L
app.include_router(_face_live_router.router, prefix="/api")
app.include_router(locations.router,      prefix="/api")
app.include_router(holidays.router,       prefix="/api")
app.include_router(shifts.router,         prefix="/api")
app.include_router(corrections.router,    prefix="/api")
app.include_router(timesheets.router,     prefix="/api")
app.include_router(timeguard.router,      prefix="/api")
app.include_router(ai_settings.router,    prefix="/api")
app.include_router(kiosks.admin_router,   prefix="/api")
app.include_router(kiosks.device_router,  prefix="/api")
app.include_router(agencies.router,       prefix="/api")
app.include_router(reports.router,        prefix="/api")
app.include_router(org.router,            prefix="/api")
app.include_router(compliance.router,     prefix="/api")
app.include_router(overtime.router,       prefix="/api")
app.include_router(gulf.router,           prefix="/api")
from app.routers import jamaica as jamaica_router  # noqa: E402  §79
app.include_router(jamaica_router.router, prefix="/api")
app.include_router(devices.router,        prefix="/api")
app.include_router(devices.photos_router, prefix="/api")
app.include_router(messaging.router,      prefix="/api")
app.include_router(shopfloor.router,      prefix="/api")
app.include_router(imports.router,        prefix="/api")
app.include_router(integrations.router,   prefix="/api")
app.include_router(public_api.router,     prefix="/api")   # /api/v1: the ERP, with an API key
app.include_router(factory.router,        prefix="/api")
app.include_router(inbox.router,          prefix="/api")
app.include_router(custom_fields.router,  prefix="/api")
app.include_router(workflow.router,       prefix="/api")
app.include_router(journeys.router,       prefix="/api")
app.include_router(candidates.router,     prefix="/api")
app.include_router(candidates.public,     prefix="/api")
app.include_router(preboarding.router,    prefix="/api")
app.include_router(preboarding.public,    prefix="/api")
app.include_router(exits.router,          prefix="/api")
app.include_router(expenses.router,       prefix="/api")       # Phase 14 A
app.include_router(tax.router,            prefix="/api")       # Phase 14 E
app.include_router(helpdesk.router,       prefix="/api")       # Phase 14 B
app.include_router(assets.router,         prefix="/api")       # Phase 14 C
app.include_router(vault.router,          prefix="/api")       # Phase 14 D
app.include_router(profile.router,        prefix="/api")       # Phase 14 F
app.include_router(performance.router,    prefix="/api")       # Phase 15 B
app.include_router(okr.router,            prefix="/api")       # Phase 15 C
from app.routers import employment_history as _employment_history_router  # noqa: E402  §74
app.include_router(_employment_history_router.router, prefix="/api")
app.include_router(job_changes.router,    prefix="/api")       # Phase 15 D
app.include_router(salary.router,         prefix="/api")       # Roadmap 26 D
app.include_router(surveys.router,        prefix="/api")       # Phase 16 A
app.include_router(feed.router,           prefix="/api")       # Phase 16 B
app.include_router(security.router,       prefix="/api")       # Phase 17 A: MFA, sessions, sign-ins
app.include_router(system.router,         prefix="/api")       # roadmap 20: the system root
app.include_router(system.links_router,   prefix="/api")       # roadmap 20: set-password links
app.include_router(system_settings.router, prefix="/api")      # roadmap 57: Central Settings (root)
app.include_router(sso.router,            prefix="/api")       # Phase 17 B: OIDC single sign-on
app.include_router(report_builder.router, prefix="/api")       # Phase 17 D
app.include_router(privacy.router,        prefix="/api")       # Phase 17 C: consent, my data, retention, breaches
app.include_router(scim.router,           prefix="/api")       # Phase 17 B: SCIM 2.0 (Entra / Okta): https://<host>/api/scim/v2
app.include_router(hiring.router,         prefix="/api")       # Phase 11 D
app.include_router(probation.router,      prefix="/api")       # Phase 12
app.include_router(internships.router,    prefix="/api")       # internships (§11)
app.include_router(health.router, prefix="/api")   # Stage 4: /api/health (public), /api/health/details (HR)
app.include_router(mcp_oauth_router.router, prefix="/api")   # AI-3: consent page, connected apps, AI apps
app.include_router(ai_insights.router, prefix="/api")   # AI-4: AI Insights, evaluation cases
app.include_router(agents_router.router, prefix="/api")   # 47 B: AI agents, Agent Inbox
app.include_router(my_cards_router.router, prefix="/api")   # 61: the employee's assistant cards
app.include_router(app_pages.router, prefix="/api")   # 51: the app map (where things are)
from app.routers import cloud as cloud_router  # noqa: E402  34 D
from app.services import cloud_plan as _cloud_plan  # noqa: E402
app.include_router(cloud_router.router, prefix="/api")
from app.routers import setup_checklist  # noqa: E402  53 S3
app.include_router(setup_checklist.router, prefix="/api")
_cloud_plan.install_limit()
from app.services import company_limits as _company_limits  # noqa: E402  56 C2
_company_limits.install()
from app.services import employment_history as _employment_history, recruit_stage_history as _stage_history  # noqa: E402  §74
_employment_history.install()
_stage_history.install()
# ZKTeco / eSSL machines call /iclock/... on the server root (and /api/iclock behind the frontend)
app.include_router(adms.router)
app.include_router(adms.router,           prefix="/api")


# Mount the MCP server. Tools are reachable over streamable HTTP at /mcp; each calls the API above as the
# caller (AI-3: OAuth for outside AI apps, /mcp/authorize, /mcp/token, /mcp/register, /mcp/revoke).
app.mount("/mcp", mcp_app)
# AI-3: OAuth discovery lives on the server root (RFC 8414 / RFC 9728)
_wk = mcp.auth.get_well_known_routes(mcp_path="/")
_wk += [r for r in mcp.auth.get_routes(mcp_path="/") if r.path == "/.well-known/oauth-authorization-server"]
for _r in _wk:
    app.router.routes.insert(0, _r)


class _McpNoSlash:
    """/mcp (the advertised resource) is served by the mount at /mcp/, without a redirect."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = {**scope, "path": "/mcp/", "raw_path": b"/mcp/"}
        await self.inner(scope, receive, send)


app.add_middleware(_McpNoSlash)
from app.services.mcp_oauth import RegisterLimit  # noqa: E402  2026-12-08: app registrations per address
app.add_middleware(RegisterLimit)


@app.get("/")
def root():
    return {"message": "AI HR Management System API", "docs": "/docs", "mcp": "/mcp"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8020, reload=True)
