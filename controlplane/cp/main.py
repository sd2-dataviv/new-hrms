"""34 D: the HRMS control plane. Sign-up, one stack per client, plans, billing, updates, the operator console.

  /                      sign-up (public)              /status        the platform's status (public)
  /console               the operator console          /api/op/*      its API (session cookie + X-CP header)
  /api/client/<slug>/*   the client stack's Billing page (HMAC with the client's CLOUD_SECRET)
  /api/razorpay/webhook  Razorpay events (X-Razorpay-Signature)
"""
from __future__ import annotations

import json
import logging
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from cp import auth, billing, catalog, config, db as cpdb, signing, signup, stacks
from cp.db import Client, Event, Invoice, Signup, UpdateLog, now

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cp")
STATIC = Path(__file__).resolve().parent / "static"

docker = stacks.Docker()
pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cp-job")
jobs: dict[str, dict] = {}
_stop = threading.Event()


def session():
    s = cpdb.SessionLocal()
    try:
        yield s
    finally:
        s.close()


def run_job(kind: str, slug: str | None, fn, *args) -> str:
    """A long action (provision, update, export ...) in the background; GET /api/op/jobs/<id> for the result."""
    jid = secrets.token_hex(6)
    jobs[jid] = {"id": jid, "kind": kind, "client": slug, "status": "running", "started": now().isoformat() + "Z"}

    def work():
        s = cpdb.SessionLocal()
        try:
            c = s.query(Client).filter_by(slug=slug).first() if slug else None
            result = fn(s, c, *args) if slug else fn(s, *args)
            jobs[jid].update(status="done", result=result)
        except Exception as err:  # noqa: BLE001
            jobs[jid].update(status="failed", error=str(err)[:1000])
            log.warning("job %s (%s %s) failed: %s", jid, kind, slug, err)
        finally:
            s.close()
    pool.submit(work)
    return jid


# ─────────────────────────────────────────────────────────────── the watch: health, usage, dunning

def check_client(s, c: Client) -> dict:
    h = stacks.probe(c)
    c.health, c.health_at = {**h, "containers": stacks.containers(c, docker), "backups_bytes": stacks.disk_use(c.slug)}, now()
    if h["ok"]:
        try:
            r = stacks.call(s, c, "GET", "/api/cloud/usage")
            if r.status_code == 200:
                c.employees = r.json().get("employees")
        except Exception as err:  # noqa: BLE001
            log.info("%s: usage not read: %s", c.slug, type(err).__name__)
    s.commit()
    return c.health


def push(c: Client) -> None:
    s = cpdb.SessionLocal()
    try:
        stacks.push_plan(s, s.get(Client, c.id))
    finally:
        s.close()


def watch_once() -> None:
    s = cpdb.SessionLocal()
    try:
        for c in s.query(Client).filter(Client.status == "ready").all():
            check_client(s, c)
        billing.run_dunning(s, push=push)
    finally:
        s.close()


def watch_loop() -> None:
    while not _stop.wait(config.settings.watch_seconds):
        try:
            watch_once()
        except Exception as err:  # noqa: BLE001
            log.warning("watch: %s", err)


@asynccontextmanager
async def lifespan(app: FastAPI):
    cpdb.init()
    if config.settings.watch_seconds > 0:
        threading.Thread(target=watch_loop, name="cp-watch", daemon=True).start()
    yield
    _stop.set()


app = FastAPI(title="HRMS control plane", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def no_store(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("Cache-Control", "no-store")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    return resp


def page(name: str) -> HTMLResponse:
    return HTMLResponse((STATIC / name).read_text(encoding="utf-8"))


@app.get("/", include_in_schema=False)
def signup_page():
    return page("signup.html")


@app.get("/console", include_in_schema=False)
def console_page():
    return page("console.html")


@app.get("/status", include_in_schema=False)
def status_page():
    return page("status.html")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/status")
def status(s=Depends(session)):
    """Counts only: no client names on the public page."""
    rows = s.query(Client).filter(Client.status.in_(("ready", "provisioning", "failed", "stopped"))).all()
    up = sum(1 for c in rows if c.status == "ready" and (c.health or {}).get("ok"))
    ready = sum(1 for c in rows if c.status == "ready")
    return {"control_plane": "ok", "stacks": ready, "healthy": up,
            "status": "ok" if up == ready else ("degraded" if up else ("ok" if not ready else "down")),
            "time": now().isoformat() + "Z"}


# ─────────────────────────────────────────────────────────────── sign-up

def _signup_err(err: signup.SignupError):
    return HTTPException(err.status, str(err))


@app.get("/api/plans")
def plans(country: str = "IN"):
    country = country.upper()
    return {"country": country, "currency": catalog.currency_of(country), "trial_days": config.settings.trial_days,
            "plans": catalog.paid_plans(catalog.currency_of(country)), "countries": catalog.COUNTRIES,
            "payment": catalog.payment_of(country)}


@app.post("/api/signup/start")
def signup_start(data: dict, s=Depends(session)):
    try:
        sg = signup.start(s, data)
    except signup.SignupError as err:
        raise _signup_err(err)
    return {"signup": sg.id, "email": sg.email, "phone": sg.phone[:4] + "•••" + sg.phone[-2:]}


@app.post("/api/signup/{sid}/resend")
def signup_resend(sid: str, s=Depends(session)):
    try:
        signup.resend(s, sid)
    except signup.SignupError as err:
        raise _signup_err(err)
    return {"ok": True}


class VerifyIn(BaseModel):
    email_code: str = Field(..., max_length=10)
    phone_code: str = Field(..., max_length=10)


@app.post("/api/signup/{sid}/verify")
def signup_verify(sid: str, payload: VerifyIn, s=Depends(session)):
    try:
        c = signup.verify(s, sid, payload.email_code, payload.phone_code)
    except signup.SignupError as err:
        raise _signup_err(err)
    run_job("provision", c.slug, lambda s2, c2: stacks.provision(s2, c2, docker).status)
    return {"client": c.slug, "status": c.status}


@app.get("/api/signup/{sid}/status")
def signup_status(sid: str, s=Depends(session)):
    sg = s.get(Signup, sid)
    if sg is None or not sg.client_id:
        raise HTTPException(404, "Not found")
    c = s.get(Client, sg.client_id)
    out = {"status": c.status, "step": c.step, "trial_ends": c.trial_ends.isoformat() + "Z"}
    if c.status == "ready":
        out["url"] = config.settings.client_public_url(c.port)
    if c.status == "failed":
        out["message"] = "Something went wrong while setting up. We have been told and will write to you."
    return out


# ─────────────────────────────────────────────────────────────── the client stack's Billing page

async def client_call(slug: str, request: Request, s) -> Client:
    body = await request.body()
    c = s.query(Client).filter_by(slug=slug).first()
    if c is None or c.status == "deleted":
        raise HTTPException(404, "Not found")
    try:
        secret = stacks.keys(s, c).get("CLOUD_SECRET", "")
    except Exception:  # noqa: BLE001
        secret = ""
    if not secret or not signing.valid(secret, request.headers.get("x-hrms-cloud-time"),
                                       request.headers.get("x-hrms-cloud-sig"), request.method, request.url.path, body):
        raise HTTPException(401, "Bad signature")
    request.state.body = body
    return c


def billing_view(s, c: Client) -> dict:
    p = catalog.PLANS.get(c.plan, catalog.PLANS["trial"])
    invs = s.query(Invoice).filter_by(client_id=c.id).order_by(Invoice.issued_at.desc()).limit(24).all()
    out = {"client": {"slug": c.slug, "company": c.company, "country": c.country},
           "plan": {"code": c.plan, "label": p["label"], "max_employees": p["max_employees"],
                    "modules": p["modules"], "period": c.period},
           "state": c.billing_state, "notice": billing.plan_for(c).get("notice"),
           "trial_ends": c.trial_ends.isoformat() + "Z" if c.trial_ends else None,
           "period_end": c.period_end.isoformat() + "Z" if c.period_end else None,
           "usage": {"employees": c.employees, "max_employees": p["max_employees"]},
           "invoices": [billing.invoice_view(i) for i in invs], "payment": c.payment,
           "plans": catalog.paid_plans(catalog.currency_of(c.country))}
    if c.payment == "bank_transfer":
        out["bank"] = billing.bank_details()
    return out


@app.get("/api/client/{slug}/billing")
async def client_billing(slug: str, request: Request, s=Depends(session)):
    c = await client_call(slug, request, s)
    return billing_view(s, c)


@app.post("/api/client/{slug}/upgrade")
async def client_upgrade(slug: str, request: Request, s=Depends(session)):
    c = await client_call(slug, request, s)
    try:
        data = json.loads(request.state.body or b"{}")
        out = billing.upgrade(s, c, str(data.get("plan")), str(data.get("period") or "monthly"))
    except billing.BillingError as err:
        raise HTTPException(err.status, str(err))
    except ValueError as err:
        raise HTTPException(422, str(err))
    stacks.event(s, c, "upgrade_asked", f"{data.get('plan')} {data.get('period')} by {data.get('by')}")
    return out


# ─────────────────────────────────────────────────────────────── Razorpay

@app.post("/api/razorpay/webhook")
async def razorpay_webhook(request: Request, s=Depends(session)):
    body = await request.body()
    if not billing.verify_webhook(body, request.headers.get("x-razorpay-signature")):
        raise HTTPException(400, "Bad signature")
    try:
        data = json.loads(body)
    except ValueError:
        raise HTTPException(400, "Not JSON")
    result = billing.handle_webhook(s, data, request.headers.get("x-razorpay-event-id"))
    if result == "cancelled":
        slug = (((data.get("payload") or {}).get("subscription") or {}).get("entity") or {}).get("notes", {}).get("client")
        c = s.query(Client).filter_by(slug=slug).first() if slug else None
        if c is not None:
            run_job("cancel", c.slug, lambda s2, c2: cancel(s2, c2, from_razorpay=True))
    billing.run_dunning(s, push=push)
    return {"result": result}


# ─────────────────────────────────────────────────────────────── the operator

class LoginIn(BaseModel):
    email: str = Field(..., max_length=160)
    password: str = Field(..., max_length=200)


@app.post("/api/op/login")
def op_login(payload: LoginIn, request: Request, response: Response):
    token = auth.login(payload.email, payload.password, request.client.host if request.client else "?")
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True, samesite="strict",
                        secure=config.settings.public_url.startswith("https://"), path="/")
    return {"ok": True}


@app.post("/api/op/logout")
def op_logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@app.get("/api/op/me")
def op_me(who: str = Depends(auth.operator)):
    s = config.settings
    return {"email": who, "dev": s.dev, "razorpay": "live" if s.razorpay_live else
            ("test" if s.razorpay_key_id else "not set"), "ports": f"{s.port_from}-{s.port_to}",
            "default_tag": s.default_tag}


def client_view(c: Client) -> dict:
    h = c.health or {}
    return {"slug": c.slug, "company": c.company, "country": c.country, "status": c.status, "step": c.step,
            "error": c.error, "plan": c.plan, "period": c.period, "billing_state": c.billing_state,
            "hold": c.operator_hold, "payment": c.payment, "port": c.port,
            "url": config.settings.client_public_url(c.port) if c.port else None, "tag": c.tag,
            "prev_tag": c.prev_tag, "pilot": c.pilot, "employees": c.employees,
            "max_employees": catalog.PLANS.get(c.plan, {}).get("max_employees"),
            "health": h.get("status"), "healthy": h.get("ok"), "disk_free_pct": h.get("disk_free_pct"),
            "version": h.get("version"), "health_at": c.health_at.isoformat() + "Z" if c.health_at else None,
            "trial_ends": c.trial_ends.isoformat() + "Z" if c.trial_ends else None,
            "period_end": c.period_end.isoformat() + "Z" if c.period_end else None,
            "admin": {"name": c.admin_name, "email": c.admin_email, "phone": c.admin_phone},
            "cancelled_at": c.cancelled_at.isoformat() + "Z" if c.cancelled_at else None,
            "deletion_due": c.deletion_due.isoformat() + "Z" if c.deletion_due else None,
            "created_at": c.created_at.isoformat() + "Z"}


def _client(s, slug: str) -> Client:
    c = s.query(Client).filter_by(slug=slug).first()
    if c is None:
        raise HTTPException(404, "No such client")
    return c


@app.get("/api/op/clients")
def op_clients(deleted: bool = False, s=Depends(session), _=Depends(auth.operator)):
    q = s.query(Client)
    if not deleted:
        q = q.filter(Client.status != "deleted")
    return [client_view(c) for c in q.order_by(Client.created_at.desc())]


@app.get("/api/op/clients/{slug}")
def op_client(slug: str, s=Depends(session), _=Depends(auth.operator)):
    c = _client(s, slug)
    return {**client_view(c), "health_detail": c.health,
            "invoices": [billing.invoice_view(i) for i in
                         s.query(Invoice).filter_by(client_id=c.id).order_by(Invoice.issued_at.desc())],
            "updates": [update_view(u) for u in
                        s.query(UpdateLog).filter_by(client_id=c.id).order_by(UpdateLog.at.desc()).limit(50)],
            "events": [{"at": e.at.isoformat() + "Z", "kind": e.kind, "detail": e.detail} for e in
                       s.query(Event).filter_by(client_id=c.id).order_by(Event.at.desc()).limit(100)],
            "exports": sorted(f.name for f in stacks.exports_dir().glob(f"{c.slug}-*.zip"))
            if stacks.exports_dir().exists() else []}


def update_view(u: UpdateLog) -> dict:
    return {"at": u.at.isoformat() + "Z", "client_id": u.client_id, "from": u.from_tag, "to": u.to_tag,
            "result": u.result, "backup": u.backup_set, "detail": u.detail}


def cancel(s, c: Client, from_razorpay: bool = False) -> dict:
    """The data exported, the stack stopped; deleted only after the hold, with a typed confirmation."""
    if c.subscription_id and not from_razorpay:
        try:
            billing.Razorpay().cancel_subscription(c.subscription_id)
        except billing.BillingError as err:
            stacks.event(s, c, "razorpay_cancel_failed", str(err))
    c.cancelled_at = c.cancelled_at or now()
    c.deletion_due = c.cancelled_at + timedelta(days=config.settings.delete_hold_days)
    c.billing_state = "cancelled"
    s.commit()
    out = {"export": None}
    if c.status == "ready":
        try:
            stacks.push_plan(s, c)
        except Exception as err:  # noqa: BLE001
            log.info("%s: plan not pushed on cancel: %s", c.slug, err)
        out["export"] = stacks.export(s, c, docker).name
        stacks.stop(s, c, docker)
    stacks.event(s, c, "cancelled", f"export {out['export']}; delete from {c.deletion_due:%Y-%m-%d}")
    return out


def resume(s, c: Client) -> dict:
    c.operator_hold = False
    if c.cancelled_at:
        c.cancelled_at = c.deletion_due = None
    if c.status == "stopped":
        stacks.start(s, c, docker)
        stacks.wait_healthy(c)
    c.billing_state = billing.state_for(s, c)
    s.commit()
    stacks.push_plan(s, c)
    stacks.event(s, c, "resumed", c.billing_state)
    return {"billing_state": c.billing_state}


def push_if_ready(s, c: Client) -> None:
    if c.status == "ready":
        try:
            stacks.push_plan(s, c)
        except Exception as err:  # noqa: BLE001
            raise HTTPException(502, f"Saved, but the stack did not take the plan: {err}")


class ActionIn(BaseModel):
    tag: str | None = Field(None, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    plan: str | None = Field(None, max_length=20)
    period: str | None = Field(None, max_length=10)
    confirm: str | None = Field(None, max_length=60)
    ref: str | None = Field(None, max_length=80)


@app.post("/api/op/clients/{slug}/{action}")
def op_action(slug: str, action: str, payload: ActionIn | None = None, s=Depends(session),
              who: str = Depends(auth.operator)):
    c = _client(s, slug)
    p = payload or ActionIn()
    stacks.event(s, c, f"op_{action}", f"by {who}")
    if action == "suspend":
        c.operator_hold = True
        c.billing_state = billing.state_for(s, c)
        s.commit()
        push_if_ready(s, c)
        return client_view(c)
    if action == "resume":
        return {"job": run_job("resume", slug, resume)}
    if action == "check":
        check_client(s, c)
        return client_view(c)
    if action == "backup":
        return {"job": run_job("backup", slug, lambda s2, c2: stacks.backup_now(s2, c2, docker))}
    if action == "export":
        return {"job": run_job("export", slug, lambda s2, c2: stacks.export(s2, c2, docker).name)}
    if action == "update":
        if not p.tag:
            raise HTTPException(422, "Give the image tag")
        return {"job": run_job("update", slug, lambda s2, c2: update_view(stacks.update(s2, c2, p.tag, docker)))}
    if action == "plan":
        if p.plan not in catalog.PLANS:
            raise HTTPException(422, "No such plan")
        c.plan = p.plan
        if p.period in billing.PERIOD_DAYS:
            c.period = p.period
        c.billing_state = billing.state_for(s, c)
        s.commit()
        push_if_ready(s, c)
        return client_view(c)
    if action == "invoice":
        try:
            inv = billing.issue_invoice(s, c, p.plan or c.plan, p.period or c.period, c.payment)
        except KeyError as err:
            raise HTTPException(422, str(err))
        return billing.invoice_view(inv)
    if action == "invite":
        out = stacks.bootstrap(s, c)
        return {"invite": out.get("invite"), "note": out.get("note")}
    if action == "pilot":
        c.pilot = not c.pilot
        s.commit()
        return client_view(c)
    if action == "provision":
        if c.status not in ("failed", "pending"):
            raise HTTPException(409, f"The client is {c.status}")
        return {"job": run_job("provision", slug, lambda s2, c2: stacks.provision(s2, c2, docker).status)}
    if action == "cancel":
        return {"job": run_job("cancel", slug, cancel)}
    if action == "delete":
        why = stacks.deletion_check(c, p.confirm or "")
        if why:
            raise HTTPException(409, why)
        return {"job": run_job("delete", slug, lambda s2, c2: stacks.delete(s2, c2, p.confirm or "", docker))}
    raise HTTPException(404, "No such action")


@app.post("/api/op/invoices/{number}/paid")
def op_invoice_paid(number: str, payload: ActionIn, s=Depends(session), who: str = Depends(auth.operator)):
    inv = s.query(Invoice).filter_by(number=number).first()
    if inv is None:
        raise HTTPException(404, "No such invoice")
    if not (payload.ref or "").strip():
        raise HTTPException(422, "The bank reference of the transfer")
    c = billing.mark_paid(s, inv, payload.ref.strip())
    c.billing_state = billing.state_for(s, c)
    s.commit()
    stacks.event(s, c, "invoice_paid", f"{number} ({payload.ref}) by {who}")
    push_if_ready(s, c)
    return billing.invoice_view(inv)


class RolloutIn(BaseModel):
    tag: str = Field(..., max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    pilot: str = Field(..., max_length=24)


@app.post("/api/op/rollout")
def op_rollout(payload: RolloutIn, _=Depends(auth.operator)):
    return {"job": run_job("rollout", None, lambda s2: [update_view(u) for u in
                                                        stacks.rollout(s2, payload.tag, payload.pilot, docker)])}


@app.get("/api/op/updates")
def op_updates(s=Depends(session), _=Depends(auth.operator)):
    names = {c.id: c.slug for c in s.query(Client)}
    return [{**update_view(u), "client": names.get(u.client_id)}
            for u in s.query(UpdateLog).order_by(UpdateLog.at.desc()).limit(200)]


@app.get("/api/op/jobs/{jid}")
def op_job(jid: str, _=Depends(auth.operator)):
    j = jobs.get(jid)
    if j is None:
        raise HTTPException(404, "No such job")
    return j


@app.post("/api/op/dunning")
def op_dunning(s=Depends(session), _=Depends(auth.operator)):
    return billing.run_dunning(s, push=push)


@app.post("/api/op/watch")
def op_watch(_=Depends(auth.operator)):
    watch_once()
    return {"ok": True}


@app.get("/api/op/exports/{name}")
def op_export_file(name: str, _=Depends(auth.operator)):
    f = stacks.exports_dir() / name
    if "/" in name or "\\" in name or not name.endswith(".zip") or not f.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(f, filename=name, media_type="application/zip")


@app.exception_handler(stacks.StackError)
async def stack_error(_request: Request, err: stacks.StackError):
    return JSONResponse({"detail": str(err)}, status_code=409)
