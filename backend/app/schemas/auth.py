from typing import Optional

from pydantic import BaseModel, EmailStr, field_validator

from app.schemas.employee import _validate_phone


class LoginRequest(BaseModel):
    email: str          # an email, or (Phase 8 A) an employee code
    password: str
    # Phase 17 A: "remember this device" from an earlier two-step sign-in (skips the code)
    device_token: Optional[str] = None

    @field_validator("email")
    @classmethod
    def login_id(cls, v):
        v = (v or "").strip()
        if not v or len(v) > 100:
            raise ValueError("Give your email or employee code")
        return v.lower() if "@" in v else v.upper()


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int          # access-token lifetime in seconds
    employee_id: int
    role: str
    name: str
    must_change_password: bool = False     # Phase 8 A: a temporary password; change it first
    alumni: bool = False                   # Phase 13: a former employee's read-only login (payslips, letters)
    # Phase 17 A
    mfa_setup_due: Optional[str] = None    # HR: two-step sign-in is required from this day (ISO); set it up before
    device_token: Optional[str] = None     # "remember this device": the browser keeps it for the next sign-in
    recovery_codes: Optional[list[str]] = None   # only right after setting up two-step sign-in: shown once
    recovery_codes_left: Optional[int] = None    # after signing in with a recovery code
    verify_email: Optional[bool] = None    # roadmap 18 D: the email is not verified yet: ask (one code), don't block


class MfaChallenge(BaseModel):
    """Phase 17 A: the password was right; the code (or the set-up) comes next.
    Roadmap 18 A: which ways the person has and the one asked now; with "code" the code was sent."""
    mfa_required: bool = True
    mfa_token: str                         # 5 minutes; for /auth/mfa/verify or /auth/mfa/setup/*
    setup_required: bool = False           # HR without two-step sign-in yet: set it up now
    expires_in: int = 300
    name: str
    methods: list[str] = []                # app / code: the ways set up that work now, the default first
    method: Optional[str] = None           # the one asked now (null: only a recovery code is left)
    code_to: Optional[list[str]] = None    # method code: where it went, masked ("ra•••@dataviv.in", "•••• 0001")
    resend_after: Optional[int] = None     # seconds before a new code
    code_error: Optional[str] = None       # the code could not be sent now (a limit, no verified address)
    recovery: bool = False                 # recovery codes are left
    setup_methods: list[str] = []          # set-up: app, and code unless HR must use the authenticator
    contacts: Optional[dict] = None        # set-up by code: the masked email / phone on record, verified or not


class MfaTokenRequest(BaseModel):
    mfa_token: str


class MfaVerifyRequest(BaseModel):
    mfa_token: str
    code: Optional[str] = None             # 6 digits from the authenticator app (or the email / phone code)
    recovery_code: Optional[str] = None    # or one of the 10 recovery codes
    remember_device: bool = False
    method: Optional[str] = None           # roadmap 18: app / code (default: the authenticator when set up)

    @field_validator("method")
    @classmethod
    def method_known(cls, v):
        if v not in (None, "app", "code"):
            raise ValueError("app or code")
        return v


class MfaMethodRequest(BaseModel):
    """Roadmap 18 A: "Use another way" (and, for the code, "Send a new code")."""
    mfa_token: str
    method: str

    @field_validator("method")
    @classmethod
    def method_known(cls, v):
        if v not in ("app", "code"):
            raise ValueError("app or code")
        return v


class MfaCodeSetupSend(BaseModel):
    """Roadmap 18 A: HR setting up "code by email and phone" during sign-in: prove one address first."""
    mfa_token: str
    channel: str

    @field_validator("channel")
    @classmethod
    def channel_known(cls, v):
        if v not in ("email", "phone"):
            raise ValueError("email or phone")
        return v


class MfaCodeSetupConfirm(MfaCodeSetupSend):
    code: str
    remember_device: bool = False


class MfaSetupConfirmRequest(BaseModel):
    mfa_token: str
    code: str
    remember_device: bool = False


class RegisterRequest(BaseModel):
    """Self sign-up from the login page. Deliberately has no role, salary or
    manager field: those are HR decisions, made after the account exists."""
    name: str
    email: EmailStr
    password: str
    phone: Optional[str] = None
    department: Optional[str] = None
    designation: Optional[str] = None
    code: Optional[str] = None      # roadmap 18 D: the code sent to the email by /auth/register/start

    @field_validator("name")
    @classmethod
    def validate_name(cls, v):
        if not v.strip():
            raise ValueError("Name cannot be empty")
        return v.strip()

    @field_validator("password")
    @classmethod
    def validate_password(cls, v):
        return _validate_new_password(v)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v):
        return _validate_phone(v)


class RegisterStartRequest(BaseModel):
    """Roadmap 18 D: registration step 1, a code to the email typed."""
    email: EmailStr
    lang: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: str


def _validate_new_password(v: str) -> str:
    # Phase 17 A: at least 10 characters and not a commonly leaked one (new passwords only)
    from app.services.login_security import check_password
    return check_password(v)


class ChangePasswordRequest(BaseModel):
    """A signed-in person changing their own password."""
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v):
        return _validate_new_password(v)


class PasswordResetRequest(BaseModel):
    """An HR Head setting a new password for someone."""
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v):
        return _validate_new_password(v)


# ─────────────────────────────────────────────────────────────── roadmap 17: codes and forgot password

class CodeSendRequest(BaseModel):
    login: str                   # a mobile number, an employee code or an email
    purpose: str = "login"       # login / reset

    @field_validator("login")
    @classmethod
    def login_given(cls, v):
        v = (v or "").strip()
        if not v or len(v) > 100:
            raise ValueError("Enter your mobile number, employee code or email")
        return v

    @field_validator("purpose")
    @classmethod
    def purpose_known(cls, v):
        if v not in ("login", "reset"):
            raise ValueError("login or reset")
        return v


class CodeVerifyRequest(CodeSendRequest):
    code: str
    mfa_code: Optional[str] = None         # HR resetting a password: the authenticator code, or
    recovery_code: Optional[str] = None    # one of their recovery codes


class CodeChooseRequest(BaseModel):
    choice_token: str
    employee_id: int


class CodeResetRequest(BaseModel):
    reset_token: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v):
        return _validate_new_password(v)
