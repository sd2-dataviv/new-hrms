import re
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings

# Stage 3 security: SECRET_KEY signs every token and derives the key that encrypts stored
# secrets (services/secretbox.py). Placeholders from the docs / test stacks, never for real data.
WEAK_SECRET_KEYS = {"your-secret-key-change-this-in-production", "e2e-only-secret-not-for-production",
                    "unit-test", "secret", "changeme", "change-me", "secret-key"}
MIN_SECRET_KEY_LENGTH = 32

# Stage 4: APP_ENV=production refuses these database passwords (the dev / test stacks' ones and the
# obvious ones) and anything shorter than MIN_DB_PASSWORD_LENGTH.
WEAK_DB_PASSWORDS = {"hr_password", "password", "postgres", "changeme", "change-me", "admin", "secret",
                     "hr_user", "hrms", "123456", "12345678"}
MIN_DB_PASSWORD_LENGTH = 12
# An origin no real deployment allows: a CORS_ORIGIN_REGEX that matches it lets any site in.
_FOREIGN_ORIGINS = ("https://attacker.invalid", "http://evil.example.com:8080")


class Settings(BaseSettings):
    DATABASE_URL: str
    # §66 phase 6: the running app's own login (hrms_runtime: owns nothing, can't change audit rows); DATABASE_URL
    # stays the owner (migrations, seed, app.db_roles). Empty = the app runs as DATABASE_URL (as before).
    RUNTIME_DB_PASSWORD: str = ""
    SECRET_KEY: str
    # 28 O: the key stored files are encrypted with (32 bytes, base64); keep a copy apart from the server
    FILES_KEY: str = ""
    FILES_KEY_OLD: str = ""
    EXTRA_FILE_ROOTS: str = ""
    # A6: the malware scanner (ClamAV, clamd); empty host = no scan
    CLAMAV_HOST: str = ""
    CLAMAV_PORT: int = 3310
    CLAMAV_TIMEOUT: int = 30
    # The AI (assistant, reviews, TimeGuard summary): an Ollama server. These
    # are only the starting values: an HR Head can change the server and pick
    # the model on the AI settings window (services/ai_model.py); no model
    # name is configured anywhere.
    OLLAMA_URL: str = ""
    OLLAMA_API_KEY: str = ""
    # The model to use when HR hasn't chosen one on AI settings; empty = Auto (the
    # largest model that can chat and use tools). The test stack sets a light,
    # fast one (qwen2.5:7b); production normally leaves it empty.
    OLLAMA_MODEL: str = ""
    EXPECTED_MONTHLY_HOURS: int = 160

    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    ALGORITHM: str = "HS256"

    # Rate limits (slowapi syntax). Login is the brute-force target.
    LOGIN_RATE_LIMIT: str = "10/minute"
    REFRESH_RATE_LIMIT: str = "30/minute"
    REGISTER_RATE_LIMIT: str = "5/minute"

    # Phase 17 A: HR-type accounts (role admin) must use an authenticator app.
    # Starting values only: HR changes both on Sign-in security. The requirement
    # starts MFA_GRACE_DAYS after it first applies to a person (until then they
    # are asked, not forced); the public DEMO_MODE demo logins are never forced.
    MFA_REQUIRED_FOR_HR: bool = True
    MFA_GRACE_DAYS: int = 7

    # Who may sign in to the web portal.
    #   hr_only   (default) — the HR team only. Employees and managers are
    #             records HR manages (payroll, attendance, documents); they
    #             cannot open the portal. The desktop attendance agent still
    #             works for them, but its token reaches nothing except
    #             attendance logging.
    #   all_roles — HR Head, Manager and Employee each sign in to their own view.
    PORTAL_MODE: str = "hr_only"

    # "Create account" / "Request access" on the login page.
    #   hr_only:   creates an access REQUEST; nobody gets in until an existing
    #              HR Head approves it (Employees page).
    #   all_roles: creates an Employee account and signs straight in.
    # Set false so only the HR Head can create accounts.
    ALLOW_SIGNUP: bool = True
    WEBHOOK_ALLOW_PRIVATE: bool = False      # 39 BUG-09: on-premise ERP on a private network

    @property
    def hr_only(self) -> bool:
        return self.PORTAL_MODE.strip().lower() != "all_roles"

    RATE_LIMIT_ENABLED: bool = True
    # Roadmap 22: one count for all workers (redis://redis:6379/0 in docker-compose.prod.yml); empty: per worker
    RATE_LIMIT_STORAGE_URI: str = ""

    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_NAME: str = "HR Manager"

    # Alert schedule (24-hour format)
    # 10:30 = the late cut-off (office opens 10:00), so "absent today" is not sent before people arrive.
    # Run payroll: on this day of the month (02:00 IST) last month is computed for everyone as drafts; 0 = off
    PAYROLL_AUTO_RUN_DAY: int = 1
    # Phase 7 A: devices. A camera / machine silent this long is offline (HR is told);
    # face pictures kept with punches this many days; a detection whose e-mail is no
    # employee's creates one only if this is on (else it waits on Devices -> Not matched);
    # the same direction again within this many minutes is one punch.
    DEVICE_OFFLINE_MINUTES: int = 10
    FACE_PHOTO_RETENTION_DAYS: int = 90
    CAMERA_AUTO_CREATE_EMPLOYEES: bool = False
    # 2026-11-24: keep a live WebSocket open on each face model's /ws/detections (services/model_link.py)
    MODEL_LINK_ENABLED: bool = True
    # Someone the live link reports who isn't an employee here: "domain" = Devices -> Not matched when their
    # e-mail is in this company's domains, "off" = always skipped (an HRMS sharing a model and a domain)
    MODEL_LINK_UNMATCHED: str = "domain"
    # AI-1 (2026-11-24): the AI Assistant is an MCP client of this HRMS's own /mcp
    MCP_SELF_URL: str = "http://127.0.0.1:8020/mcp/"
    # AI-3: outside AI apps sign in to /mcp with OAuth; its public address (default PUBLIC_APP_URL)
    MCP_PUBLIC_URL: str = ""
    MCP_CLIENT_CALLS_PER_MINUTE: int = 120
    # AI-4: traces of the AI Assistant (kept this many days) and the daily alert to HR
    AI_TRACE_DAYS: int = 30
    AI_ALERT_MIN_QUESTIONS: int = 5
    AI_ALERT_ERROR_RATE: float = 0.20
    AI_ALERT_P95_SECONDS: int = 60
    AI_MAX_TOOLS: int = 8              # tools offered to the model per question
    AI_TOOLS_PROMPT_CHARS: int = 6000  # their schemas together, so the prompt fits a small model's context
    AI_CALL_TIMEOUT_SECONDS: int = 100 # one model call (a CPU model on a long prompt can take long)
    AI_MAX_TOOL_CALLS: int = 6         # per question
    AI_TOOL_TIMEOUT_SECONDS: int = 30
    AI_TURN_TIMEOUT_SECONDS: int = 120
    AI_MAX_RUNS: int = 8               # assistant runs at once per API worker (each holds a DB connection)
    AI_MAX_RUNS_PER_PERSON: int = 2
    AI_RESULT_MAX_CHARS: int = 4000    # of one tool's answer, given to the model
    AI_APPROVAL_MINUTES: int = 10      # an Approve card lasts this long
    # AI-2: tools chosen by meaning (embeddings on the Ollama server); "" = by words only
    AI_EMBED_MODEL: str = "bge-m3"
    AI_EMBED_TIMEOUT_SECONDS: float = 3
    AI_ROUTE_MIN_SCORE: float = 0.30   # similarity (plus AI_ROUTE_BOOST when its words match) to offer a tool
    AI_ROUTE_BOOST: float = 0.15
    # 51: saved chats, files in a chat, and the places of the app the model is told about
    AI_CHAT_DAYS: int = 90             # a chat nobody went on with for this long is deleted; 0 = kept
    AI_CHAT_MAX: int = 300             # saved chats a person; the oldest go first
    AI_PLACES: int = 4                 # pages named to the model per question
    AI_ATTACH_MAX_MB: int = 8
    AI_ATTACH_MAX_FILES: int = 3       # in one message
    AI_ATTACH_PER_DAY: int = 60        # uploads a person a day
    AI_ATTACH_PROMPT_CHARS: int = 4500 # of the files' text, given to the model (a 4096-token context holds no more)
    AI_ATTACH_ORPHAN_HOURS: int = 24   # a file uploaded but never sent
    AI_ATTACH_OCR_PAGES: int = 3       # of a scanned PDF
    # Phase 9: where the WhatsApp Cloud API and Twilio live. Only the test stack changes
    # these (to its mock providers); never set them in production.
    META_GRAPH_URL: str = "https://graph.facebook.com"
    RAZORPAYX_API_URL: str = "https://api.razorpay.com"     # 26 A: payouts (the test stacks: the stub)
    TWILIO_API_URL: str = "https://api.twilio.com"
    MSG91_API_URL: str = "https://control.msg91.com"          # roadmap 24 (the e2e stacks use the stub)
    PUNCH_DEDUPE_MINUTES: int = 2
    ALERT_HOUR: int = 10
    ALERT_MINUTE: int = 30
    HR_ALERT_EMAIL: str = ""  # admin email for proactive alerts

    ATTENDANCE_WEBHOOK_SECRET: str = ""
    # Face model: a separate face recognition service (IP cameras), linked only by its address and the
    # API_KEY from its .env. HRMS turns its sightings into attendance. Set, these win over the Face Attendance page.
    FACE_MODEL_URL: str = ""
    FACE_MODEL_API_KEY: str = ""
    # Phase 4: an offline punch (taken without a connection) is accepted for this
    # many hours after it was taken; older ones need a correction request.
    OFFLINE_PUNCH_HOURS: int = 48
    # Payroll: a late day is paid this many hours less (per-day salary / shift
    # hours x this). 0 = no late deduction.
    LATE_DEDUCTION_HOURS: float = 2
    # Company policy: this many late days a month are allowed (no cut); the cut
    # applies from the next one on.
    LATE_ALLOWED_PER_MONTH: int = 3
    # Phase 5 leave rules
    SHORT_LEAVE_HOURS_PER_MONTH: float = 4      # hourly short leave allowed a month
    COMP_OFF_EXPIRY_DAYS: int = 60              # a comp-off credit expires this long after the day worked
    LEAVE_HR_APPROVAL_DAYS: float = 3           # longer leave (or unpaid) also needs HR after the manager
    LEAVE_CARRY_FORWARD: str = "earned:30,casual:0,sick:0"   # most days carried into the new year

    # Face-model watchdog (services/face_watchdog.py): the model runs on the AI
    # Ecosystem, which does not restart it when it stops. When its health check fails
    # FACE_WATCHDOG_FAILURES checks in a row, the HRMS signs in to the AI Ecosystem
    # and restarts the model's project there. Off until the three AIE_ values are set.
    AIE_API_URL: str = "https://api.instaviv.in/api"
    AIE_EMAIL: str = ""
    AIE_PASSWORD: str = ""
    AIE_PROJECT_ID: str = ""          # the Attendence project on the AI Ecosystem
    FACE_WATCHDOG_INTERVAL_SECONDS: int = 60
    FACE_WATCHDOG_FAILURES: int = 3
    FACE_WATCHDOG_RESTART_WAIT_SECONDS: int = 600   # the model needs time to load

    # First-run data (see seed.py). true: sample company with public demo
    # logins, listed on the login page. false: a real company; only the HR
    # Head below is created, and the login page shows no demo accounts.
    DEMO_MODE: bool = True
    INITIAL_ADMIN_NAME: str = "HR Head"
    INITIAL_ADMIN_EMAIL: str = ""
    INITIAL_ADMIN_PASSWORD: str = ""
    # DEMO_MODE=false: employees created with the first HR Head, as
    # "email|Name|Department|Designation" entries separated by ";". They get an
    # unusable random password: they sign in through WorkflowHub SSO, or an HR
    # Head sets one (Employees > Edit > Reset password).
    INITIAL_EMPLOYEES: str = ""

    # Browser origins allowed by CORS in addition to the fixed list in main.py:
    # localhost and private LAN ranges (10.x, 172.16-31.x, 192.168.x), any port.
    CORS_ORIGIN_REGEX: str = (
        r"https?://(localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+"
        r"|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|192\.168\.\d+\.\d+)(:\d+)?"
    )


    PLATFORM_LOGIN_URL: str = "http://172.21.0.1:5000/api/users/login"


    # Phase 11 B: where candidates open their links (e.g. https://hrms.example.com);
    # empty: the address the HR user is using
    PUBLIC_APP_URL: str  = ""
    # Roadmap 20: the system root (super user). On an empty system_users table the first root is
    # created from these and gets a "set your password" link (no password in any settings file).
    SYSTEM_ROOT_EMAIL: str = ""
    SYSTEM_ROOT_NAME: str  = "System Root"
    # Optional: only these addresses / networks may open the system console ("10.0.0.0/8, 203.0.113.7")
    SYSTEM_ALLOW_IPS: str  = ""
    COMPANY_NAME: str    = "Acme Technologies Pvt. Ltd."
    MIN_APP_VERSION: str = "1.0.0"   # 34 E2: older phone apps are asked to update
    # Letterhead fallbacks: a letter takes these from its entity (address, registration) first
    COMPANY_ADDRESS: str = ""
    COMPANY_EMAIL: str   = ""
    COMPANY_PHONE: str   = ""
    COMPANY_WEBSITE: str = ""
    COMPANY_CIN: str     = ""

    # How many proxies in front of the backend add to X-Forwarded-For (core/rate_limit.py):
    # 1 = the frontend's nginx; 2 = a TLS proxy (Caddy, a load balancer) in front of that nginx.
    TRUSTED_PROXY_HOPS: int = 1

    # Stage 4: the background jobs (reminders, payroll auto-run, retention, ...). Exactly one
    # process should run them. true: this process tries; a PostgreSQL advisory lock still lets
    # only one process at a time run the jobs (the others retry every minute and take over if
    # the holder stops). false: never (the API containers in production; the dedicated
    # `scheduler` container, python -m app.scheduler_main, runs them).
    RUN_SCHEDULER: bool = True
    # 34 S: connections per API worker (2 workers x (10 + 20) stays under Postgres' 100)
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    IT_ALERT_EMAIL: str = ""   # Stage 4: monitoring alerts (failed jobs, server errors, disk) by e-mail; empty = in-app only
    # 34 D: cloud mode (set by the control plane); empty = standalone
    CLOUD_SECRET: str = ""
    CLOUD_CLIENT: str = ""
    CONTROL_PLANE_URL: str = ""

    # Stage 4: dev (default) | production. production refuses to start with the unsafe
    # settings below (see _production_guard): demo data, open sign-up, a weak database
    # password, a CORS rule that lets any site in.
    APP_ENV: str = "dev"
    # Open sign-up ("Request access" / "Create account") in production needs this as well.
    ALLOW_SIGNUP_IN_PRODUCTION: bool = False

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.strip().lower() == "production"

    @model_validator(mode="after")
    def _production_guard(self):
        """APP_ENV=production: refuse to start with settings that are only safe on a test stack."""
        env = (self.APP_ENV or "").strip().lower()
        if env not in ("dev", "production"):
            raise ValueError(f"APP_ENV must be dev or production, not {self.APP_ENV!r}")
        if env != "production":
            return self
        problems = []
        if self.DEMO_MODE:
            problems.append("DEMO_MODE=true (the demo company and its public logins): set DEMO_MODE=false")
        if self.ALLOW_SIGNUP and not self.ALLOW_SIGNUP_IN_PRODUCTION:
            problems.append("ALLOW_SIGNUP=true: set ALLOW_SIGNUP=false (or, on purpose, also "
                            "ALLOW_SIGNUP_IN_PRODUCTION=true)")
        url = self.DATABASE_URL or ""
        if not url.startswith("sqlite"):
            try:
                password = urlsplit(url).password or ""
            except ValueError:
                password = ""
            if password.lower() in WEAK_DB_PASSWORDS or len(password) < MIN_DB_PASSWORD_LENGTH:
                problems.append(f"the database password in DATABASE_URL is a default or shorter than "
                                f"{MIN_DB_PASSWORD_LENGTH} characters: set a random POSTGRES_PASSWORD, "
                                f"e.g. openssl rand -hex 24")
        rt = self.RUNTIME_DB_PASSWORD or ""
        if rt and (rt.lower() in WEAK_DB_PASSWORDS or len(rt) < MIN_DB_PASSWORD_LENGTH):
            problems.append(f"RUNTIME_DB_PASSWORD is a default or shorter than {MIN_DB_PASSWORD_LENGTH} characters: "
                            f"e.g. openssl rand -hex 24")
        regex = self.CORS_ORIGIN_REGEX or ""
        try:
            wildcard = regex.strip() in ("*", ".*", ".+") or any(re.fullmatch(regex, o) for o in _FOREIGN_ORIGINS)
        except re.error:
            wildcard = False
            problems.append("CORS_ORIGIN_REGEX is not a valid regular expression")
        if wildcard:
            problems.append("CORS_ORIGIN_REGEX lets any web site call the API: list your own origins only, "
                            "e.g. https://hrms\\.example\\.com")
        if problems:
            raise ValueError("APP_ENV=production refuses to start: " + "; ".join(problems))
        return self

    @model_validator(mode="after")
    def _strong_secret_in_production(self):
        """A real company (DEMO_MODE=false) does not start with a short or placeholder key."""
        key = self.SECRET_KEY or ""
        if not self.DEMO_MODE and (len(key) < MIN_SECRET_KEY_LENGTH or key.strip().lower() in WEAK_SECRET_KEYS):
            raise ValueError(f"SECRET_KEY is too weak for production (DEMO_MODE=false): use a random value of at "
                             f"least {MIN_SECRET_KEY_LENGTH} characters, e.g. python -c \"import secrets; "
                             f"print(secrets.token_urlsafe(48))\"")
        return self

    # extra="ignore": a setting this version no longer has (e.g. an old .env's
    # GROQ_API_KEY) must not stop the backend from starting.
    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()

# CORS: these origins (main.py) and CORS_ORIGIN_REGEX
CORS_FIXED_ORIGINS = ("http://192.168.0.84:5175", "http://localhost:5175", "http://localhost:5173",
                      "http://localhost:5174")


def trusted_origin(value: str | None) -> str | None:
    """2026-12-08 sweep: scheme://host[:port] of an Origin / Referer / request address, only when CORS lets
    that origin in (the list above or CORS_ORIGIN_REGEX); else None. Links are made only from these."""
    m = re.match(r"^(https?://[^/?#\s]+)", (value or "").strip())
    origin = m.group(1).rstrip("/") if m else ""
    if not origin or "@" in origin:
        return None
    if origin in CORS_FIXED_ORIGINS:
        return origin
    try:
        return origin if settings.CORS_ORIGIN_REGEX and re.fullmatch(settings.CORS_ORIGIN_REGEX, origin) else None
    except re.error:
        return None
