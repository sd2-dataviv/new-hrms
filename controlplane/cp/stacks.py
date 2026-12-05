"""Client stacks: the compose project from one template, ports, keys, start, health, backup, export, update with
roll back, delete. Docker and HTTP are passed in, so the logic is tested without them."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import socket
import subprocess
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import httpx

from cp import catalog, config, sealing, signing
from cp.db import Client, ClientSecret, Event, UpdateLog, now

log = logging.getLogger("cp.stacks")
TEMPLATES = Path(__file__).resolve().parent / "templates"
TIMEZONES = {"IN": "Asia/Kolkata", "AE": "Asia/Dubai", "SA": "Asia/Riyadh", "QA": "Asia/Qatar", "KW": "Asia/Kuwait",
             "OM": "Asia/Muscat", "BH": "Asia/Bahrain"}
SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,22}[a-z0-9]$")


class StackError(Exception):
    pass


def event(db, client: Client | None, kind: str, detail: str = "") -> None:
    db.add(Event(client_id=client.id if client else None, kind=kind, detail=detail[:2000]))
    db.commit()


# ─────────────────────────────────────────────────────────────── names and ports

def slug_for(company: str, taken: Callable[[str], bool]) -> str:
    words, base = re.sub(r"[^a-z0-9]+", " ", company.lower()).split(), ""
    for w in words:
        if base and len(base) + 1 + len(w) > 18:
            break
        base = f"{base}-{w}" if base else w[:18]
    base = base or "client"
    if not base[0].isalpha():
        base = "c-" + base
    base = base.ljust(3, "x")
    slug, n = base, 2
    while taken(slug):
        slug = f"{base[:18]}-{n}"
        n += 1
    return slug


def project(slug: str) -> str:
    return f"hrms-c-{slug}"


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) != 0


def allocate_port(db, free: Callable[[int], bool] = port_free) -> int:
    s = config.settings
    used = {p for (p,) in db.query(Client.port).filter(Client.port.isnot(None), Client.status != "deleted")}
    for port in range(s.port_from, s.port_to + 1):
        if port not in used and free(port):
            return port
    raise StackError(f"No free port left in {s.port_from}-{s.port_to}")


# ─────────────────────────────────────────────────────────────── keys

def store_keys(db, client: Client) -> None:
    if db.query(ClientSecret.id).filter_by(client_id=client.id).first():
        return
    for name, value in sealing.new_keys().items():
        db.add(ClientSecret(client_id=client.id, name=name, sealed=sealing.seal(value, aad=f"{client.slug}:{name}")))
    db.commit()
    log.info("%s: keys made and sealed (%s)", client.slug, ", ".join(sealing.KEYS))


def keys(db, client: Client) -> dict[str, str]:
    return {r.name: sealing.open_(r.sealed, aad=f"{client.slug}:{r.name}")
            for r in db.query(ClientSecret).filter_by(client_id=client.id)}


def secret_values(db, client: Client) -> list[str]:
    try:
        return [v for v in keys(db, client).values() if v]
    except sealing.SealError:
        return []


# ─────────────────────────────────────────────────────────────── the compose project

def client_dir(slug: str) -> Path:
    return config.settings.clients_dir / slug


def backup_dir(slug: str) -> Path:
    return config.settings.data_dir / "backups" / slug


def exports_dir() -> Path:
    return config.settings.data_dir / "exports"


def _yaml_text(value: str) -> str:
    return re.sub(r"[\x00-\x1f\"\\$]", " ", value or "").strip()


def backup_time(slug: str) -> str:
    n = int(hashlib.sha256(slug.encode()).hexdigest(), 16) % (4 * 6)       # 01:00-04:50, every 10 minutes
    return f"{1 + n // 6:02d}:{(n % 6) * 10:02d}"


def values(client: Client, tag: str) -> dict:
    s = config.settings
    return {"slug": client.slug, "tag": tag, "backend_image": s.backend_image, "frontend_image": s.frontend_image,
            "port": str(client.port), "bind": s.bind, "company": _yaml_text(client.company),
            "operator_email": s.operator_email, "public_url": s.client_public_url(client.port),
            "app_env": s.client_app_env, "portal_mode": s.client_portal_mode, "ollama_url": s.client_ollama_url,
            "smtp_host": s.smtp_host, "smtp_port": str(s.smtp_port), "cp_internal_url": s.internal_url,
            "backup_time": backup_time(client.slug), "timezone": TIMEZONES.get(client.country, "UTC"),
            "backup_dir": backup_dir(client.slug).as_posix()}


def render_text(client: Client, tag: str) -> str:
    out = (TEMPLATES / "client-compose.yml").read_text(encoding="utf-8")
    for k, v in values(client, tag).items():
        if not re.fullmatch(r"[^\n\"]*", v):
            raise StackError(f"bad value for {k}")
        out = out.replace("{{" + k + "}}", v)
    left = re.findall(r"\{\{(\w+)\}\}", out)
    if left:
        raise StackError(f"template values missing: {', '.join(sorted(set(left)))}")
    return out


def write_private(path: Path, text: str) -> None:
    """A file only the owner can read (600), written without a window where it is open to others."""
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.chmod(path, 0o600)


def render(db, client: Client, tag: str) -> Path:
    if not SLUG_RE.match(client.slug):
        raise StackError("bad client name")
    d = client_dir(client.slug)
    d.mkdir(parents=True, exist_ok=True)
    (d / "docker-compose.yml").write_text(render_text(client, tag), encoding="utf-8", newline="\n")
    for sub, src in (("initdb", TEMPLATES / "initdb"), ("backup-scripts", config.settings.hrms_backup_scripts)):
        dst = d / sub
        dst.mkdir(exist_ok=True)
        for f in Path(src).glob("*.sh"):
            (dst / f.name).write_bytes(f.read_bytes().replace(b"\r\n", b"\n"))
    (d / "empty_employees.json").write_text("[]\n", encoding="utf-8")
    k = keys(db, client)
    s = config.settings
    env = {**k, "SMTP_USER": s.smtp_user, "SMTP_PASSWORD": s.smtp_password}
    write_private(d / ".env", "".join(f"{n}={v}\n" for n, v in env.items()))
    backup_dir(client.slug).mkdir(parents=True, exist_ok=True)
    return d


# ─────────────────────────────────────────────────────────────── docker

class Docker:
    """docker compose for one client project. Output is returned with the client's keys blanked."""

    def __init__(self, run: Callable = subprocess.run):
        self._run = run

    def compose(self, slug: str, *args: str, stdout=None, timeout: int = 900, secrets=()) -> tuple[int, str]:
        d = client_dir(slug)
        cmd = ["docker", "compose", "-p", project(slug), "--env-file", str(d / ".env"),
               "-f", str(d / "docker-compose.yml"), *args]
        try:
            p = self._run(cmd, stdout=stdout if stdout is not None else subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, cwd=str(d) if d.exists() else None)
        except subprocess.TimeoutExpired:
            return 124, "timed out"
        out = (p.stdout.decode("utf-8", "replace") if isinstance(p.stdout, bytes) else "") + \
              (p.stderr.decode("utf-8", "replace") if isinstance(p.stderr, bytes) else "")
        return p.returncode, sealing.redact(out, secrets)


def base_url(client: Client) -> str:
    return f"http://{config.settings.stack_host}:{client.port}"


def probe(client: Client, transport=None) -> dict:
    try:
        with httpx.Client(timeout=10, transport=transport) as c:
            r = c.get(base_url(client) + "/api/health")
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        return {"ok": r.status_code == 200 and body.get("status") in ("ok", "degraded"), "code": r.status_code,
                "status": body.get("status") or f"HTTP {r.status_code}", "version": body.get("version"),
                "disk_free_pct": (body.get("disk") or {}).get("free_pct"),
                "backup": (body.get("backup") or {}).get("status"), "at": now().isoformat() + "Z"}
    except (httpx.HTTPError, ValueError) as err:
        return {"ok": False, "code": None, "status": "unreachable", "error": type(err).__name__,
                "at": now().isoformat() + "Z"}


def wait_healthy(client: Client, timeout: int | None = None, every: float = 5, check: Callable = probe,
                 sleep: Callable = time.sleep, clock: Callable = time.monotonic) -> dict:
    end = clock() + (timeout or config.settings.health_wait)
    h = check(client)
    while not h["ok"] and not h.get("give_up") and clock() < end:
        sleep(every)
        h = check(client)
    return h


def crashing(client: Client, docker: "Docker") -> bool:
    return any(r["service"] == "backend" and r["state"] in ("restarting", "exited", "dead")
               for r in containers(client, docker))


def watcher(docker: "Docker", times: int = 3) -> Callable:
    """A health check that gives up once the backend has been seen crashing a few times (no need to wait it out)."""
    seen = {"n": 0}

    def check(client: Client) -> dict:
        h = probe(client)
        if not h["ok"] and crashing(client, docker):
            seen["n"] += 1
            if seen["n"] >= times:
                return {**h, "give_up": True, "status": "the backend keeps stopping"}
        return h
    return check


def call(db, client: Client, method: str, path: str, payload=None, transport=None) -> httpx.Response:
    return signing.call(base_url(client), keys(db, client)["CLOUD_SECRET"], method, path, payload,
                        transport=transport)


# ─────────────────────────────────────────────────────────────── backup and export

def backup_now(db, client: Client, docker: Docker) -> str:
    code, out = docker.compose(client.slug, "exec", "-T", "backup", "bash", "/opt/hrms-backup/backup.sh",
                               secrets=secret_values(db, client), timeout=1800)
    if code != 0:
        raise StackError(f"the backup failed: {out[-500:]}")
    m = re.findall(r"(hrms-\d{8}-\d{6})", out)
    name = m[-1] if m else "?"
    event(db, client, "backup", name)
    return name


def export(db, client: Client, docker: Docker) -> Path:
    """The client's data for them: the database (pg_dump) and their documents, in one zip (600)."""
    stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    out_dir = exports_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / f".{client.slug}-{stamp}"
    work.mkdir()
    sec = secret_values(db, client)
    try:
        for name, args in (("db.dump", ("exec", "-T", "db", "pg_dump", "-U", "hr_user", "-Fc", "hr_manager")),
                           ("documents.tar.gz", ("exec", "-T", "backup", "tar", "-czf", "-", "-C", "/data",
                                                 "stored_documents", "employee_documents"))):
            with open(work / name, "wb") as fh:
                code, err = docker.compose(client.slug, *args, stdout=fh, secrets=sec, timeout=3600)
            if code != 0:
                raise StackError(f"the export failed at {name}: {err[-300:]}")
        target = out_dir / f"{client.slug}-{stamp}.zip"
        fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(work.iterdir()):
                z.write(f, f.name)
            z.writestr("README.txt", f"HRMS data of {client.company}, {stamp} UTC.\n"
                                     "db.dump: PostgreSQL 16 (pg_restore). documents.tar.gz: the stored files "
                                     "(encrypted at rest with the account's FILES_KEY).\n")
        os.chmod(target, 0o600)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    event(db, client, "export", target.name)
    return target


# ─────────────────────────────────────────────────────────────── provisioning

def push_plan(db, client: Client, transport=None) -> dict:
    from cp import billing
    payload = billing.plan_for(client)
    r = call(db, client, "POST", "/api/cloud/plan", {"plan": payload}, transport=transport)
    if r.status_code != 200:
        raise StackError(f"the plan was not taken ({r.status_code})")
    return payload


def bootstrap(db, client: Client, transport=None) -> dict:
    r = call(db, client, "POST", "/api/cloud/bootstrap",
             {"company": client.company, "country": client.country, "admin_name": client.admin_name,
              "admin_email": client.admin_email}, transport=transport)
    if r.status_code != 200:
        raise StackError(f"the first Admin was not made ({r.status_code}): {r.text[:300]}")
    return r.json()


def tell_invite(client: Client, out: dict) -> None:
    invite = out.get("invite") or {}
    if invite.get("emailed"):
        log.info("%s: the set-password link was emailed to the first Admin", client.slug)
    elif invite.get("url") and config.settings.dev:
        log.info("%s: (dev) the first Admin's set-password link: %s", client.slug, invite["url"])
    else:
        log.info("%s: email is not set up; the operator console shows the link (Resend invite)", client.slug)


def provision(db, client: Client, docker: Docker, wait: Callable = wait_healthy, transport=None) -> Client:
    s = config.settings
    try:
        client.status, client.error = "provisioning", None
        client.step = "port"
        db.commit()
        if not client.port:
            client.port = allocate_port(db)
            db.commit()
        client.step = "keys"
        db.commit()
        store_keys(db, client)
        client.tag = client.tag or s.default_tag
        client.step = "render"
        db.commit()
        render(db, client, client.tag)
        client.step = "start"
        db.commit()
        code, out = docker.compose(client.slug, "up", "-d", secrets=secret_values(db, client))
        if code != 0:
            raise StackError(f"docker compose up failed: {out[-800:]}")
        client.step = "health"
        db.commit()
        h = wait(client)
        client.health, client.health_at = h, now()
        if not h["ok"]:
            raise StackError(f"the stack did not become healthy: {h.get('status')}")
        client.step = "plan"
        db.commit()
        push_plan(db, client, transport=transport)
        client.step = "admin"
        db.commit()
        out = bootstrap(db, client, transport=transport)
        tell_invite(client, out)
        client.invited_at = now()
        client.status, client.step = "ready", None
        db.commit()
        event(db, client, "provisioned", f"port {client.port}, tag {client.tag}")
    except Exception as err:  # noqa: BLE001
        db.rollback()
        client.status, client.error = "failed", sealing.redact(str(err), secret_values(db, client))[:2000]
        db.commit()
        event(db, client, "provision_failed", client.error)
        log.warning("%s: provisioning failed at %s: %s", client.slug, client.step, client.error)
    return client


# ─────────────────────────────────────────────────────────────── updates

def update(db, client: Client, tag: str, docker: Docker, wait: Callable | None = None) -> UpdateLog:
    """A backup, the new tag, a health check; on failure the previous tag again."""
    wait = wait or (lambda c: wait_healthy(c, check=watcher(docker)))
    entry = UpdateLog(client_id=client.id, from_tag=client.tag, to_tag=tag, result="aborted")
    db.add(entry)
    if client.status != "ready":
        entry.detail = f"the client is {client.status}"
        db.commit()
        return entry
    try:
        entry.backup_set = backup_now(db, client, docker)
    except StackError as err:
        entry.detail = f"no update: {err}"
        db.commit()
        return entry
    old, sec = client.tag, secret_values(db, client)
    render(db, client, tag)
    code, out = docker.compose(client.slug, "up", "-d", secrets=sec)
    h = wait(client) if code == 0 else {"ok": False, "status": f"up failed: {out[-300:]}"}
    if h["ok"]:
        client.prev_tag, client.tag = old, tag
        client.health, client.health_at = h, now()
        entry.result, entry.detail = "ok", f"healthy on {tag}"
        db.commit()
        return entry
    render(db, client, old)
    # a crash-looping container can't be replaced while it restarts: stop it first, and try twice
    docker.compose(client.slug, "stop", "backend", "frontend", secrets=sec)
    for attempt in (1, 2):
        code2, out2 = docker.compose(client.slug, "up", "-d", secrets=sec)
        if code2 == 0:
            break
        time.sleep(5 if attempt == 1 else 0)
    h2 = wait(client) if code2 == 0 else {"ok": False, "status": f"up failed: {out2[-300:].strip()}"}
    client.health, client.health_at = h2, now()
    entry.result = "rolled_back" if h2["ok"] else "failed"
    entry.detail = (f"{tag} was not healthy ({h.get('status')}); back on {old}"
                    + ("" if h2["ok"] else f", which is NOT healthy either ({h2.get('status')}): "
                                           f"restore backup {entry.backup_set}"))
    db.commit()
    event(db, client, "update_" + entry.result, entry.detail)
    return entry


def rollout(db, tag: str, pilot: str, docker: Docker, wait: Callable | None = None) -> list[UpdateLog]:
    """The pilot client first; the others only when the pilot is healthy on the new tag."""
    first = db.query(Client).filter_by(slug=pilot).first()
    if first is None:
        raise StackError("no such pilot client")
    done = [update(db, first, tag, docker, wait)]
    if done[0].result != "ok":
        return done
    for c in db.query(Client).filter(Client.status == "ready", Client.id != first.id).order_by(Client.id):
        done.append(update(db, c, tag, docker, wait))
    return done


# ─────────────────────────────────────────────────────────────── stop, delete

def stop(db, client: Client, docker: Docker) -> None:
    code, out = docker.compose(client.slug, "stop", secrets=secret_values(db, client))
    if code != 0:
        raise StackError(f"stop failed: {out[-300:]}")
    client.status = "stopped"
    db.commit()


def start(db, client: Client, docker: Docker) -> None:
    code, out = docker.compose(client.slug, "up", "-d", secrets=secret_values(db, client))
    if code != 0:
        raise StackError(f"start failed: {out[-300:]}")
    client.status = "ready"
    db.commit()


def deletion_check(client: Client, confirm: str, at: datetime | None = None) -> str | None:
    """Why the client can't be deleted now, or None."""
    at = at or now()
    if (confirm or "").strip() != f"delete {client.slug}":
        return f'Type "delete {client.slug}" to confirm'
    if client.status == "deleted":
        return "Already deleted"
    if not client.cancelled_at:
        return "Cancel the account first (its data is exported then)"
    due = client.deletion_due or client.cancelled_at + timedelta(days=config.settings.delete_hold_days)
    if at < due:
        return f"The data is kept until {due:%Y-%m-%d} ({config.settings.delete_hold_days} days after the cancel)"
    return None


def delete(db, client: Client, confirm: str, docker: Docker, at: datetime | None = None) -> None:
    why = deletion_check(client, confirm, at)
    if why:
        raise StackError(why)
    if client_dir(client.slug).exists():
        code, out = docker.compose(client.slug, "down", "-v", "--remove-orphans", secrets=secret_values(db, client))
        if code != 0:
            raise StackError(f"docker compose down failed: {out[-300:]}")
    shutil.rmtree(client_dir(client.slug), ignore_errors=True)
    shutil.rmtree(backup_dir(client.slug), ignore_errors=True)
    for f in exports_dir().glob(f"{client.slug}-*.zip") if exports_dir().exists() else []:
        f.unlink()
    db.query(ClientSecret).filter_by(client_id=client.id).delete()
    client.status, client.deleted_at, client.port = "deleted", now(), None
    db.commit()
    event(db, client, "deleted", "stack, volumes, keys, backups and exports removed; invoices kept")


def containers(client: Client, docker: Docker) -> list[dict]:
    import json
    code, out = docker.compose(client.slug, "ps", "-a", "--format", "json")
    if code != 0:
        return []
    rows = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            rows.append({"service": r.get("Service"), "state": r.get("State"), "health": r.get("Health")})
    return rows


def disk_use(slug: str) -> int:
    total = 0
    for root in (backup_dir(slug),):
        if root.exists():
            total += sum(f.stat().st_size for f in root.rglob("*") if f.is_file())
    return total
