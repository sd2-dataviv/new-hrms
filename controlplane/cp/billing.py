"""Billing: Razorpay subscriptions (India), invoices with bank transfer (the Gulf), GST / VAT, dunning.

Dunning, from the day the oldest unpaid invoice (or the trial) ran out:
  past_due   0 .. CP_DUNNING_GRACE_DAYS        reminders (day 0, 3, 6); everything works
  grace      .. CP_DUNNING_READ_ONLY_DAYS      a warning on every page
  read_only  .. CP_DUNNING_SUSPEND_DAYS        view and export only
  suspended  after that                        only sign-in and the Billing page
A cancel: the data is exported, the stack stopped, and deleted only after CP_DELETE_HOLD_DAYS with the operator's
typed confirmation. Razorpay is called only with the keys in the environment (test mode until the owner adds live
keys); the tests replace every HTTP call.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import datetime, timedelta

import httpx

from cp import catalog, config
from cp.db import Client, Invoice, Reminder, RzpPlan, WebhookEvent, now

log = logging.getLogger("cp.billing")
PERIOD_DAYS = {"monthly": 30, "yearly": 365}
TOTAL_COUNT = {"monthly": 120, "yearly": 10}


class BillingError(Exception):
    def __init__(self, text: str, status: int = 422):
        super().__init__(text)
        self.status = status


# ─────────────────────────────────────────────────────────────── Razorpay

class Razorpay:
    def __init__(self, transport: httpx.BaseTransport | None = None):
        s = config.settings
        if not (s.razorpay_key_id and s.razorpay_key_secret):
            raise BillingError("Online payment is not set up yet. Please write to support.", 503)
        self.client = httpx.Client(base_url=s.razorpay_api_url, auth=(s.razorpay_key_id, s.razorpay_key_secret),
                                   timeout=20, transport=transport)

    def _req(self, method: str, path: str, json: dict | None = None) -> dict:
        r = self.client.request(method, path, json=json)
        if r.status_code >= 400:
            try:
                why = r.json().get("error", {}).get("description")
            except ValueError:
                why = None
            raise BillingError(f"Razorpay refused {path}: {why or r.status_code}", 502)
        return r.json()

    def create_plan(self, code: str, period: str, currency: str, amount: int) -> str:
        p = catalog.PLANS[code]
        body = {"period": period, "interval": 1,
                "item": {"name": f"HRMS {p['label']} ({period})", "amount": amount, "currency": currency,
                         "description": f"Up to {p['max_employees']} employees, GST included"},
                "notes": {"plan": code}}
        return self._req("POST", "/v1/plans", body)["id"]

    def create_subscription(self, plan_id: str, period: str, notes: dict) -> dict:
        return self._req("POST", "/v1/subscriptions", {"plan_id": plan_id, "total_count": TOTAL_COUNT[period],
                                                        "quantity": 1, "customer_notify": True, "notes": notes})

    def cancel_subscription(self, sub_id: str) -> dict:
        return self._req("POST", f"/v1/subscriptions/{sub_id}/cancel", {"cancel_at_cycle_end": False})

    def fetch_subscription(self, sub_id: str) -> dict:
        return self._req("GET", f"/v1/subscriptions/{sub_id}")


def verify_webhook(body: bytes, signature: str | None, secret: str | None = None) -> bool:
    """X-Razorpay-Signature: hex HMAC-SHA256 of the raw body with the webhook secret."""
    secret = secret if secret is not None else config.settings.razorpay_webhook_secret
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


# ─────────────────────────────────────────────────────────────── invoices

def _number(db, at: datetime) -> str:
    prefix = f"INV-{at:%Y}-"
    last = db.query(Invoice.number).filter(Invoice.number.like(prefix + "%")).order_by(Invoice.number.desc()).first()
    n = int(last[0][len(prefix):]) + 1 if last else 1
    return f"{prefix}{n:05d}"


def amounts(client: Client, code: str, period: str, gross: int | None = None) -> dict:
    """subtotal + tax = total. gross: a total already paid (Razorpay charges the plan with GST included)."""
    s = config.settings
    currency = catalog.currency_of(client.country)
    subtotal = catalog.price(code, period, currency)
    t = catalog.tax(client.country, client.region, s.seller["state"], subtotal, s.gulf_vat)
    if gross is not None and gross != subtotal + t["tax"]:
        rate = sum(x["rate"] for x in t["lines"])
        subtotal = round(gross / (1 + rate / 100))
        t = catalog.tax(client.country, client.region, s.seller["state"], subtotal, s.gulf_vat)
        diff = gross - subtotal - t["tax"]
        if t["lines"] and diff:
            t["lines"][-1]["amount"] += diff
            t["tax"] += diff
    return {"currency": currency, "subtotal": subtotal, "tax": t["tax"], "total": subtotal + t["tax"],
            "tax_label": t["label"], "tax_lines": t["lines"]}


def issue_invoice(db, client: Client, code: str, period: str, method: str, at: datetime | None = None,
                  due_days: int | None = None, gross: int | None = None) -> Invoice:
    at = at or now()
    a = amounts(client, code, period, gross)
    inv = Invoice(client_id=client.id, number=_number(db, at), issued_at=at,
                  due_at=at + timedelta(days=config.settings.invoice_due_days if due_days is None else due_days),
                  plan=code, period=period, method=method, **a)
    db.add(inv)
    db.commit()
    return inv


def invoice_view(inv: Invoice) -> dict:
    return {"number": inv.number, "issued": inv.issued_at.isoformat() + "Z", "due": inv.due_at.isoformat() + "Z",
            "plan": inv.plan, "period": inv.period, "currency": inv.currency, "subtotal": inv.subtotal / 100,
            "tax": inv.tax / 100, "total": inv.total / 100, "tax_label": inv.tax_label, "tax_lines": [
                {**x, "amount": x["amount"] / 100} for x in (inv.tax_lines or [])],
            "status": inv.status, "method": inv.method, "paid_at": inv.paid_at.isoformat() + "Z" if inv.paid_at else None}


def mark_paid(db, inv: Invoice, ref: str, at: datetime | None = None) -> Client:
    """The operator saw the bank transfer (or Razorpay charged): the plan applies for the period."""
    at = at or now()
    if inv.status == "paid":
        return db.get(Client, inv.client_id)
    inv.status, inv.paid_at, inv.paid_ref = "paid", at, (ref or "")[:80]
    c = db.get(Client, inv.client_id)
    start = max(c.period_end or at, at) if c.plan == inv.plan else at
    c.plan, c.period, c.pending_plan = inv.plan, inv.period, None
    c.period_end = start + timedelta(days=PERIOD_DAYS[inv.period])
    db.commit()
    return c


# ─────────────────────────────────────────────────────────────── a plan change (the client's Billing page)

def upgrade(db, client: Client, code: str, period: str, rzp: Razorpay | None = None) -> dict:
    if code not in catalog.PLANS or not catalog.PLANS[code].get("price"):
        raise BillingError("Choose a paid plan")
    if period not in PERIOD_DAYS:
        raise BillingError("monthly or yearly")
    client.pending_plan = code
    if client.payment == "bank_transfer":
        inv = issue_invoice(db, client, code, period, "bank_transfer")
        return {"kind": "invoice", "invoice": invoice_view(inv), "bank": bank_details()}
    rzp = rzp or Razorpay()
    a = amounts(client, code, period)
    row = (db.query(RzpPlan).filter_by(code=code, period=period, currency=a["currency"], amount=a["total"]).first())
    if row is None:
        row = RzpPlan(code=code, period=period, currency=a["currency"], amount=a["total"],
                      plan_id=rzp.create_plan(code, period, a["currency"], a["total"]))
        db.add(row)
        db.commit()
    sub = rzp.create_subscription(row.plan_id, period, {"client": client.slug, "plan": code})
    client.pending_subscription_id, client.period = sub["id"], period
    db.commit()
    return {"kind": "razorpay", "url": sub.get("short_url"), "subscription": sub["id"]}


def bank_details() -> dict:
    return {k: v for k, v in config.settings.bank.items() if v}


# ─────────────────────────────────────────────────────────────── webhooks

def handle_webhook(db, body: dict, event_id: str | None) -> str:
    """One Razorpay event (signature already checked). Each event id is handled once."""
    kind = body.get("event") or ""
    if event_id:
        if db.query(WebhookEvent.id).filter_by(event_id=event_id).first():
            return "duplicate"
        db.add(WebhookEvent(event_id=event_id, kind=kind))
        db.commit()
    sub = ((body.get("payload") or {}).get("subscription") or {}).get("entity") or {}
    pay = ((body.get("payload") or {}).get("payment") or {}).get("entity") or {}
    if not kind.startswith("subscription.") or not sub.get("id"):
        return "ignored"
    slug = (sub.get("notes") or {}).get("client")
    c = (db.query(Client).filter((Client.subscription_id == sub["id"]) | (Client.pending_subscription_id == sub["id"]))
         .first()) or (db.query(Client).filter_by(slug=slug).first() if slug else None)
    if c is None:
        return "unknown subscription"
    plan_code = (sub.get("notes") or {}).get("plan") or c.pending_plan or c.plan
    if kind in ("subscription.authenticated", "subscription.activated"):
        c.subscription_id, c.pending_subscription_id = sub["id"], None
        db.commit()
    elif kind == "subscription.charged":
        c.subscription_id, c.pending_subscription_id = sub["id"], None
        if pay.get("id") and db.query(Invoice.id).filter_by(rzp_payment_id=pay["id"]).first():
            return "duplicate payment"
        period = c.period if c.period in PERIOD_DAYS else "monthly"
        inv = issue_invoice(db, c, plan_code, period, "razorpay", due_days=0, gross=pay.get("amount"))
        inv.rzp_payment_id = pay.get("id")
        mark_paid(db, inv, pay.get("id") or sub["id"])
        if sub.get("current_end"):
            c.period_end = datetime.utcfromtimestamp(int(sub["current_end"]))
        db.commit()
    elif kind in ("subscription.pending", "subscription.halted"):
        open_ = db.query(Invoice).filter_by(client_id=c.id, status="issued").first()
        if open_ is None:
            due = datetime.utcfromtimestamp(int(sub["charge_at"])) if sub.get("charge_at") and kind == "subscription.pending" else now()
            issue_invoice(db, c, plan_code, c.period if c.period in PERIOD_DAYS else "monthly", "razorpay",
                          at=min(due, now()), due_days=0)
    elif kind == "subscription.cancelled":
        if c.subscription_id == sub["id"] and not c.cancelled_at:
            c.cancelled_at = now()
            c.deletion_due = c.cancelled_at + timedelta(days=config.settings.delete_hold_days)
            db.commit()
            return "cancelled"
    return "ok"


# ─────────────────────────────────────────────────────────────── dunning

def overdue_since(db, c: Client, at: datetime) -> datetime | None:
    first = (db.query(Invoice).filter(Invoice.client_id == c.id, Invoice.status == "issued")
             .order_by(Invoice.due_at).first())
    since = first.due_at if first else None
    if c.plan == "trial" and c.trial_ends and c.trial_ends <= at:
        since = min(since, c.trial_ends) if since else c.trial_ends
    if c.plan != "trial" and c.period_end and c.period_end <= at and not c.subscription_id and first is None:
        since = c.period_end                       # a bank-transfer client whose paid period ran out
    return since if since and since <= at else None


def state_for(db, c: Client, at: datetime | None = None) -> str:
    at = at or now()
    s = config.settings
    if c.cancelled_at:
        return "cancelled"
    if c.operator_hold:
        return "suspended"
    since = overdue_since(db, c, at)
    if since is None:
        return "trial" if c.plan == "trial" else "active"
    days = (at - since).days
    if days >= s.dunning_suspend:
        return "suspended"
    if days >= s.dunning_read_only:
        return "read_only"
    if days >= s.dunning_grace:
        return "grace"
    return "past_due"


def plan_for(c: Client) -> dict:
    """What the HRMS gets: the plan's limits and modules, and the state (cancelled = suspended there)."""
    state = c.billing_state if c.billing_state in ("trial", "active", "past_due", "grace", "read_only") else "suspended"
    if c.operator_hold or c.cancelled_at:
        state = "suspended"
    notice = None
    if state == "trial" and c.trial_ends:
        notice = f"Trial until {c.trial_ends:%d %b %Y}. Choose a plan on the Billing page to keep going."
    return catalog.plan_payload(c.plan if c.plan in catalog.PLANS else "trial", state, notice, c.trial_ends,
                                c.period_end)


def _remind_once(db, c: Client, key: str, text: str, send) -> bool:
    if db.query(Reminder.id).filter_by(client_id=c.id, key=key).first():
        return False
    db.add(Reminder(client_id=c.id, key=key))
    db.commit()
    send(c, text)
    return True


def renew_bank_transfer(db, c: Client, at: datetime) -> Invoice | None:
    """A Gulf client: the next invoice CP_INVOICE_DUE_DAYS before the paid period ends."""
    if c.payment != "bank_transfer" or c.plan == "trial" or not c.period_end or c.cancelled_at:
        return None
    if c.period_end - at > timedelta(days=config.settings.invoice_due_days):
        return None
    if db.query(Invoice.id).filter(Invoice.client_id == c.id, Invoice.status == "issued").first():
        return None
    inv = issue_invoice(db, c, c.plan, c.period, "bank_transfer", at=at)
    inv.due_at = c.period_end
    db.commit()
    return inv


def run_dunning(db, at: datetime | None = None, send=None, push=None) -> dict[str, tuple[str, str]]:
    """Every live client: renewals, the state, reminders; a changed state is pushed to the stack."""
    at = at or now()
    send = send or (lambda c, text: log.info("%s: reminder: %s", c.slug, text))
    changed = {}
    for c in db.query(Client).filter(Client.status.in_(("ready", "stopped", "provisioning"))):
        renew_bank_transfer(db, c, at)
        new = state_for(db, c, at)
        since = overdue_since(db, c, at)
        if new == "past_due" and since:
            day = (at - since).days
            for d in (0, 3, 6):
                if day >= d:
                    _remind_once(db, c, f"{since:%Y%m%d}:due:{d}", "A payment is due: please pay on the Billing page.", send)
        if new != c.billing_state:
            old, c.billing_state = c.billing_state, new
            db.commit()
            changed[c.slug] = (old, new)
            if new in ("grace", "read_only", "suspended"):
                _remind_once(db, c, f"{since:%Y%m%d}:{new}" if since else f"state:{new}",
                             f"The account is now {new.replace('_', '-')}.", send)
            if push:
                try:
                    push(c)
                except Exception as err:  # noqa: BLE001
                    log.warning("%s: the new state was not pushed: %s", c.slug, err)
    return changed
