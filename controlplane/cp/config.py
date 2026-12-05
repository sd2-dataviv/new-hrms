"""The control plane's settings, all from the environment (CP_*, RAZORPAY_*). Secrets are never logged."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _bool(name: str, default: bool = False) -> bool:
    v = _env(name)
    return default if not v else v.lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    v = _env(name)
    return int(v) if v else default


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("CP_DATA_DIR", str(HERE.parent / "data"))).resolve())
    clients_dir: Path = field(default_factory=lambda: Path(_env("CP_CLIENTS_DIR", str(HERE.parent / "clients"))).resolve())
    db_url: str = field(default_factory=lambda: _env("CP_DB_URL"))
    master_key: str = field(default_factory=lambda: _env("CP_MASTER_KEY"))
    dev: bool = field(default_factory=lambda: _bool("CP_DEV"))
    operator_email: str = field(default_factory=lambda: _env("CP_OPERATOR_EMAIL").lower())
    operator_password_hash: str = field(default_factory=lambda: _env("CP_OPERATOR_PASSWORD_HASH"))
    port_from: int = field(default_factory=lambda: _int("CP_PORT_FROM", 5301))
    port_to: int = field(default_factory=lambda: _int("CP_PORT_TO", 5399))
    bind: str = field(default_factory=lambda: _env("CP_BIND", "0.0.0.0"))
    backend_image: str = field(default_factory=lambda: _env("CP_BACKEND_IMAGE", "hr-backend"))
    frontend_image: str = field(default_factory=lambda: _env("CP_FRONTEND_IMAGE", "hr-frontend"))
    default_tag: str = field(default_factory=lambda: _env("CP_DEFAULT_TAG", "latest"))
    hrms_backup_scripts: Path = field(default_factory=lambda: Path(_env(
        "CP_HRMS_BACKUP_SCRIPTS", str(HERE.parent.parent / "deploy" / "backup"))).resolve())
    stack_host: str = field(default_factory=lambda: _env("CP_STACK_HOST", "127.0.0.1"))
    public_host: str = field(default_factory=lambda: _env("CP_PUBLIC_HOST", "localhost"))
    client_url: str = field(default_factory=lambda: _env("CP_CLIENT_URL", "http://{host}:{port}"))
    internal_url: str = field(default_factory=lambda: _env("CP_INTERNAL_URL", "http://host.docker.internal:7100"))
    public_url: str = field(default_factory=lambda: _env("CP_PUBLIC_URL", "http://localhost:7100").rstrip("/"))
    client_app_env: str = field(default_factory=lambda: _env("CP_CLIENT_APP_ENV", "production"))
    client_portal_mode: str = field(default_factory=lambda: _env("CP_CLIENT_PORTAL_MODE", "hr_only"))
    client_ollama_url: str = field(default_factory=lambda: _env("CP_CLIENT_OLLAMA_URL"))
    smtp_host: str = field(default_factory=lambda: _env("CP_SMTP_HOST", "smtp.gmail.com"))
    smtp_port: int = field(default_factory=lambda: _int("CP_SMTP_PORT", 587))
    smtp_user: str = field(default_factory=lambda: _env("CP_SMTP_USER"))
    smtp_password: str = field(default_factory=lambda: _env("CP_SMTP_PASSWORD"))
    smtp_from_name: str = field(default_factory=lambda: _env("CP_SMTP_FROM_NAME", "HRMS Cloud"))
    msg91_authkey: str = field(default_factory=lambda: _env("CP_MSG91_AUTHKEY"))
    msg91_template: str = field(default_factory=lambda: _env("CP_MSG91_TEMPLATE_ID"))
    msg91_url: str = field(default_factory=lambda: _env("CP_MSG91_URL", "https://control.msg91.com"))
    trial_days: int = field(default_factory=lambda: _int("CP_TRIAL_DAYS", 14))
    delete_hold_days: int = field(default_factory=lambda: _int("CP_DELETE_HOLD_DAYS", 30))
    health_wait: int = field(default_factory=lambda: _int("CP_HEALTH_WAIT_SECONDS", 420))
    watch_seconds: int = field(default_factory=lambda: _int("CP_WATCH_SECONDS", 300))
    invoice_due_days: int = field(default_factory=lambda: _int("CP_INVOICE_DUE_DAYS", 7))
    dunning_grace: int = field(default_factory=lambda: _int("CP_DUNNING_GRACE_DAYS", 7))
    dunning_read_only: int = field(default_factory=lambda: _int("CP_DUNNING_READ_ONLY_DAYS", 14))
    dunning_suspend: int = field(default_factory=lambda: _int("CP_DUNNING_SUSPEND_DAYS", 30))
    gulf_vat: str = field(default_factory=lambda: _env("CP_GULF_VAT", "charge"))
    razorpay_key_id: str = field(default_factory=lambda: _env("RAZORPAY_KEY_ID"))
    razorpay_key_secret: str = field(default_factory=lambda: _env("RAZORPAY_KEY_SECRET"))
    razorpay_webhook_secret: str = field(default_factory=lambda: _env("RAZORPAY_WEBHOOK_SECRET"))
    razorpay_api_url: str = field(default_factory=lambda: _env("RAZORPAY_API_URL", "https://api.razorpay.com").rstrip("/"))
    seller: dict = field(default_factory=lambda: {
        "name": _env("CP_SELLER_NAME", "HRMS Cloud"), "address": _env("CP_SELLER_ADDRESS"),
        "gstin": _env("CP_SELLER_GSTIN"), "state": _env("CP_SELLER_STATE", "KA"), "trn": _env("CP_SELLER_TRN")})
    bank: dict = field(default_factory=lambda: {
        "account_name": _env("CP_BANK_ACCOUNT_NAME"), "bank": _env("CP_BANK_NAME"), "account": _env("CP_BANK_ACCOUNT"),
        "iban": _env("CP_BANK_IBAN"), "swift": _env("CP_BANK_SWIFT"), "ifsc": _env("CP_BANK_IFSC")})

    @property
    def database_url(self) -> str:
        return self.db_url or f"sqlite:///{(self.data_dir / 'cp.db').as_posix()}"

    @property
    def razorpay_live(self) -> bool:
        return self.razorpay_key_id.startswith("rzp_live_")

    def client_public_url(self, port: int) -> str:
        return self.client_url.format(host=self.public_host, port=port).rstrip("/")


settings = Settings()


def reload() -> Settings:
    global settings
    settings = Settings()
    return settings
