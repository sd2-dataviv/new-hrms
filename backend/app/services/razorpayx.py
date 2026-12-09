"""
Roadmap 26 A: the RazorpayX API (Business Banking), as documented at razorpay.com/docs (read 2026-11-27):

  POST /v1/contacts                 {name, email, contact, type: "employee", reference_id}      -> cont_...
  POST /v1/fund_accounts            {contact_id, account_type: "bank_account", bank_account{name, ifsc,
                                     account_number}}                                            -> fa_...
  POST /v1/payouts                  {account_number (ours), fund_account_id, amount (paise), currency "INR",
                                     mode NEFT|RTGS|IMPS, purpose "salary", queue_if_low_balance, reference_id
                                     (<= 40), narration (<= 30, letters / digits / space)}, header
                                     X-Payout-Idempotency (required; a retry: same key, same body)  -> pout_...
  GET  /v1/payouts/{id}
  GET  /v1/banking_balances         items[{account_number, amount, available_amount (paise)}]
  POST /v1/fund_accounts/validations   (penny drop; not available in test mode)
Webhooks: X-Razorpay-Signature = hex HMAC-SHA256 of the raw body with the webhook secret; the payout is at
payload.payout.entity. Basic auth key_id:key_secret. The base URL is settings.RAZORPAYX_API_URL (the test stacks
point it at the stub: no real money).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re

import httpx

from app.core.config import settings

TIMEOUT = 20.0
STATUS_LINE = {"processed": "paid", "processing": "processing", "queued": "processing", "pending": "processing",
               "scheduled": "processing", "reversed": "reversed", "rejected": "failed", "cancelled": "failed",
               "failed": "failed"}


class RazorpayXError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def contact_name(name: str) -> str:
    """3-50 characters of a-z A-Z 0-9 space ' - _ / ( ) . and not ending in a special character."""
    n = re.sub(r"[^A-Za-z0-9 '\-_/().]", " ", name or "").strip()
    n = re.sub(r"\s+", " ", n)[:50].rstrip(" '-_/(")
    return n if len(n) >= 3 else (n + " Employee")[:50]


def narration(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ]", " ", text or "")).strip()[:30] or "Salary"


def verify_signature(raw: bytes, signature: str | None, secret: str | None) -> bool:
    if not isinstance(signature, str) or not signature or not secret:
        return False
    want = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest().encode()
    return hmac.compare_digest(want, signature.strip().encode("utf-8", "replace"))   # bytes: any header text


class RazorpayX:
    def __init__(self, key_id: str, key_secret: str, account_number: str, client: httpx.Client | None = None):
        self.account_number = account_number
        token = base64.b64encode(f"{key_id}:{key_secret}".encode()).decode()
        self._headers = {"Authorization": f"Basic {token}"}
        self._client = client or httpx.Client(base_url=settings.RAZORPAYX_API_URL.rstrip("/"), timeout=TIMEOUT)

    def _call(self, method: str, path: str, **kw) -> dict:
        try:
            headers = {**self._headers, **(kw.pop("headers", None) or {})}
            r = self._client.request(method, path, headers=headers, **kw)
        except httpx.HTTPError as e:
            raise RazorpayXError(f"RazorpayX did not answer: {type(e).__name__}") from None
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code >= 400:
            err = (body.get("error") or {}) if isinstance(body, dict) else {}
            raise RazorpayXError(err.get("description") or f"RazorpayX answered {r.status_code}", r.status_code)
        return body

    def contact(self, name: str, email: str | None, phone: str | None, ref: str, ctype: str = "employee") -> str:
        body = {"name": contact_name(name), "type": ctype, "reference_id": ref[:40]}
        if email and "@" in email and not email.endswith(".internal"):
            body["email"] = email
        if phone:
            body["contact"] = re.sub(r"[^0-9+]", "", phone)[:15]
        return self._call("POST", "/v1/contacts", json=body)["id"]

    def fund_account(self, contact_id: str, name: str, ifsc: str, account: str) -> str:
        body = {"contact_id": contact_id, "account_type": "bank_account",
                "bank_account": {"name": contact_name(name), "ifsc": ifsc.upper(), "account_number": account}}
        return self._call("POST", "/v1/fund_accounts", json=body)["id"]

    def payout(self, fund_account_id: str, amount: float, mode: str, ref: str, text: str, key: str,
               purpose: str = "salary") -> dict:
        body = {"account_number": self.account_number, "fund_account_id": fund_account_id,
                "amount": int(round(float(amount) * 100)), "currency": "INR", "mode": mode, "purpose": purpose,
                "queue_if_low_balance": False, "reference_id": ref[:40], "narration": narration(text)}
        return self._call("POST", "/v1/payouts", json=body, headers={"X-Payout-Idempotency": key[:36]})

    def get_payout(self, payout_id: str) -> dict:
        return self._call("GET", f"/v1/payouts/{payout_id}")

    def balance(self) -> float | None:
        """The available balance of our account, in rupees (None if RazorpayX doesn't say)."""
        body = self._call("GET", "/v1/banking_balances")
        for it in body.get("items") or []:
            if str(it.get("account_number") or "") == str(self.account_number):
                v = it.get("available_amount", it.get("amount"))
                return round(float(v) / 100, 2) if v is not None else None
        return None

    def validate(self, fund_account_id: str) -> dict:
        return self._call("POST", "/v1/fund_accounts/validations",
                          json={"account_number": self.account_number, "fund_account": {"id": fund_account_id},
                                "amount": 100, "currency": "INR"})


def line_status(payout: dict) -> tuple[str, str | None, str | None]:
    """(our line status, UTR, the reason when it failed) from a payout object."""
    st = STATUS_LINE.get(str(payout.get("status") or ""), "processing")
    details = payout.get("status_details")
    details = details if isinstance(details, dict) else {}
    reason = (details.get("description") or payout.get("failure_reason")) if st in ("failed", "reversed") else None
    utr = payout.get("utr")
    return st, (utr[:40] if isinstance(utr, str) and utr else None), (str(reason)[:300] if reason else None)
