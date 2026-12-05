"""Public sign-up: company, country, the admin's email and phone (each verified by a 6-digit code), a plan, a
14-day trial. Codes work 10 minutes, 5 wrong tries end the sign-up, a new code after 60 s."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from cp import catalog, config, notify, sealing
from cp.db import Client, Signup, now

CODE_TTL = timedelta(minutes=10)
TRIES = 5
GAP = 60
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[a-z]{2,}$", re.I)
PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")


class SignupError(Exception):
    def __init__(self, text: str, status: int = 422):
        super().__init__(text)
        self.status = status


def _hash(sid: str, kind: str, code: str) -> str:
    return hmac.new(sealing.derived("otp"), f"{sid}:{kind}:{code}".encode(), hashlib.sha256).hexdigest()


def _send(s: Signup, transport=None) -> None:
    ec, pc = f"{secrets.randbelow(10**6):06d}", f"{secrets.randbelow(10**6):06d}"
    s.email_hash, s.phone_hash = _hash(s.id, "email", ec), _hash(s.id, "phone", pc)
    s.sent_at, s.expires_at, s.tries = now(), now() + CODE_TTL, 0
    notify.email(s.email, "Your HRMS sign-up code", f"{ec} is your code to confirm this email. It works 10 minutes.")
    notify.sms_code(s.phone, pc, transport=transport)


def start(db, data: dict, transport=None) -> Signup:
    company = (data.get("company") or "").strip()
    country = (data.get("country") or "").strip().upper()
    email = (data.get("email") or "").strip().lower()
    phone = re.sub(r"[\s-]", "", data.get("phone") or "")
    plan = (data.get("plan") or "starter").strip()
    period = (data.get("period") or "monthly").strip()
    errors = {}
    if not 2 <= len(company) <= 120:
        errors["company"] = "Write the company's name"
    if country not in catalog.COUNTRIES:
        errors["country"] = "Choose a country"
    if not EMAIL_RE.match(email):
        errors["email"] = "Not a valid email address"
    if not PHONE_RE.match(phone):
        errors["phone"] = "The mobile number with the country code, e.g. +919876543210"
    if not 2 <= len((data.get("admin_name") or "").strip()) <= 120:
        errors["admin_name"] = "Write the admin's name"
    if plan not in catalog.PLANS or plan == "trial":
        errors["plan"] = "Choose a plan"
    if period not in ("monthly", "yearly"):
        errors["period"] = "monthly or yearly"
    if errors:
        raise SignupError("; ".join(f"{k}: {v}" for k, v in errors.items()))
    if db.query(Client.id).filter(Client.admin_email == email, Client.status != "deleted").first():
        raise SignupError("This email already has an account. Sign in to it, or write to support.", 409)
    recent = (db.query(Signup).filter(Signup.email == email, Signup.verified_at.is_(None))
              .order_by(Signup.created_at.desc()).first())
    if recent and recent.sent_at and (now() - recent.sent_at).total_seconds() < GAP:
        raise SignupError("A code was just sent. Wait a minute before asking for another.", 429)
    s = Signup(id=secrets.token_urlsafe(24), company=company, country=country,
               region=(data.get("region") or "").strip().upper()[:40] or None,
               tax_id=(data.get("tax_id") or "").strip().upper()[:40] or None,
               admin_name=data["admin_name"].strip(), email=email, phone=phone, plan=plan, period=period)
    db.add(s)
    _send(s, transport)
    db.commit()
    return s


def resend(db, sid: str, transport=None) -> None:
    s = db.get(Signup, sid)
    if s is None or s.verified_at:
        raise SignupError("Start again", 404)
    if s.sent_at and (now() - s.sent_at).total_seconds() < GAP:
        raise SignupError("A code was just sent. Wait a minute before asking for another.", 429)
    _send(s, transport)
    db.commit()


def verify(db, sid: str, email_code: str, phone_code: str) -> Client:
    from cp import stacks
    s = db.get(Signup, sid)
    if s is None or s.verified_at:
        raise SignupError("Start again", 404)
    if not s.expires_at or s.expires_at < now() or s.tries >= TRIES:
        raise SignupError("The codes ran out. Ask for new ones.", 410)
    ok_e = hmac.compare_digest(s.email_hash or "", _hash(s.id, "email", (email_code or "").strip()))
    ok_p = hmac.compare_digest(s.phone_hash or "", _hash(s.id, "phone", (phone_code or "").strip()))
    if not (ok_e and ok_p):
        s.tries += 1
        db.commit()
        raise SignupError("A code is not right" if s.tries < TRIES else "Too many wrong codes. Ask for new ones.")
    taken = lambda x: db.query(Client.id).filter_by(slug=x).first() is not None  # noqa: E731
    c = Client(slug=stacks.slug_for(s.company, taken), company=s.company, country=s.country, region=s.region,
               tax_id=s.tax_id, admin_name=s.admin_name, admin_email=s.email, admin_phone=s.phone, plan="trial",
               wanted_plan=s.plan, period=s.period, payment=catalog.payment_of(s.country), billing_state="trial",
               trial_ends=now() + timedelta(days=config.settings.trial_days), tag=config.settings.default_tag)
    db.add(c)
    db.flush()
    s.verified_at, s.client_id, s.email_hash, s.phone_hash = now(), c.id, None, None
    db.commit()
    stacks.event(db, c, "signed_up", f"{c.company} ({c.country}), wants {c.wanted_plan}")
    return c
