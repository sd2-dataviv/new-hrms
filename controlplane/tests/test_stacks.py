"""Provisioning: the compose project from the template, ports, sealed keys (never in logs or output), update and
roll back (docker faked), the delete confirmation."""
import json
import os
from datetime import datetime, timedelta

import httpx
import pytest
import yaml

from cp import catalog, sealing, signing, stacks
from cp.db import Client, ClientSecret, Event, Invoice, UpdateLog
from conftest import FakeDocker, make_client


def healthy(_c):
    return {"ok": True, "status": "ok", "version": "x"}


def sick(_c):
    return {"ok": False, "status": "unreachable"}


def test_render_one_template(db, env):
    c = make_client(db, port=5301)
    stacks.store_keys(db, c)
    d = stacks.render(db, c, "v7")
    text = (d / "docker-compose.yml").read_text()
    compose = yaml.safe_load(text)
    assert compose["name"] == "hrms-c-acme"
    assert compose["services"]["backend"]["image"] == "hr-backend:v7"
    assert compose["services"]["frontend"]["image"] == "hr-frontend:v7"
    assert compose["services"]["frontend"]["ports"] == ["0.0.0.0:5301:5175"]
    be = compose["services"]["backend"]["environment"]
    assert be["DATABASE_URL"].startswith("postgresql://hrms_app:${APP_DB_PASSWORD}@db")
    assert be["CLOUD_CLIENT"] == "acme" and be["DEMO_MODE"] == "false" and be["SYSTEM_ROOT_EMAIL"] == "ops@example.com"
    assert set(compose["volumes"]) == {"pgdata", "stored_documents", "employee_documents"}
    assert "./empty_employees.json:/app/initial_employees.json:ro" in compose["services"]["backend"]["volumes"]
    assert (d / "empty_employees.json").read_text().strip() == "[]"
    assert compose["services"]["backup"]["environment"]["BACKUP_KEY"] == "${BACKUP_KEY:?missing}"
    assert "{{" not in text
    for v in stacks.keys(db, c).values():
        assert v not in text                                       # keys only in .env
    env_text = (d / ".env").read_text()
    assert all(f"{k}=" in env_text for k in sealing.KEYS)
    if os.name != "nt":
        assert oct(os.stat(d / ".env").st_mode & 0o777) == "0o600"
    assert (d / "initdb" / "10-app-user.sh").exists() and (d / "backup-scripts" / "backup.sh").exists()
    assert b"\r\n" not in (d / "backup-scripts" / "backup.sh").read_bytes()
    assert stacks.backup_time("acme") == stacks.backup_time("acme") and "01:00" <= stacks.backup_time("acme") <= "04:50"


def test_company_name_cannot_break_the_file(db):
    c = make_client(db, port=5301, company='Evil" ${SECRET_KEY}\nx: 1')
    text = stacks.render_text(c, "v1")
    assert yaml.safe_load(text)["services"]["backend"]["environment"]["COMPANY_NAME"].startswith("Evil")
    assert "${SECRET_KEY}\n" not in text


def test_slug_names():
    taken = {"acme-steel"}
    assert stacks.slug_for("Acme Steel Pvt. Ltd.", lambda s: False) == "acme-steel-pvt-ltd"
    assert stacks.slug_for("Acme Steel", lambda s: s in taken) == "acme-steel-2"
    assert stacks.slug_for("123 Works", lambda s: False).startswith("c-123")
    assert stacks.SLUG_RE.match(stacks.slug_for("A", lambda s: False))


def test_port_allocation(db):
    make_client(db, "one", port=5301)
    make_client(db, "gone", port=None, status="deleted")
    assert stacks.allocate_port(db, free=lambda p: True) == 5302
    assert stacks.allocate_port(db, free=lambda p: p != 5302) == 5303   # something else listens there
    make_client(db, "two", port=5302)
    make_client(db, "three", port=5303)
    with pytest.raises(stacks.StackError, match="No free port"):
        stacks.allocate_port(db, free=lambda p: True)


def test_keys_sealed_and_never_printed(db, env, caplog, capsys):
    caplog.set_level("DEBUG")
    c = make_client(db, port=5301, status="pending")
    seen = {}

    def stack(request: httpx.Request):
        secret = stacks.keys(db, c)["CLOUD_SECRET"]
        assert signing.valid(secret, request.headers["x-hrms-cloud-time"], request.headers["x-hrms-cloud-sig"],
                             request.method, request.url.path, request.content)
        seen[request.url.path] = json.loads(request.content)
        if request.url.path == "/api/cloud/bootstrap":
            return httpx.Response(200, json={"created": True, "invite": {"emailed": False,
                                  "url": "http://localhost:5301/set-password?token=abc"}})
        return httpx.Response(200, json={"plan": {}})
    fake = FakeDocker()
    stacks.provision(db, c, stacks.Docker(fake), wait=healthy, transport=httpx.MockTransport(stack))
    assert c.status == "ready", c.error
    assert seen["/api/cloud/plan"]["plan"]["plan"] == "trial" and seen["/api/cloud/plan"]["plan"]["state"] == "trial"
    assert seen["/api/cloud/bootstrap"]["admin_email"] == "asha@acme.example.com"
    rows = db.query(ClientSecret).filter_by(client_id=c.id).all()
    values = stacks.keys(db, c)
    assert {r.name for r in rows} == set(sealing.KEYS) and len(set(values.values())) == len(values)
    assert all(r.sealed.startswith("v1:") and values[r.name] not in r.sealed for r in rows)
    assert len(values["FILES_KEY"]) == 44 and len(values["SECRET_KEY"]) >= 60
    printed = caplog.text + capsys.readouterr().out + json.dumps([e.detail for e in db.query(Event)])
    printed += " ".join(" ".join(cmd) for cmd in fake.calls)
    for v in values.values():
        assert v not in printed
    assert "set-password?token=abc" in caplog.text                 # dev: the first Admin's link in the log
    with pytest.raises(sealing.SealError):                         # bound to the client and the name
        sealing.open_(rows[0].sealed, aad="other:" + rows[0].name)
    env.master_key = sealing.new_master_key()
    with pytest.raises(sealing.SealError):
        stacks.keys(db, c)


def test_docker_output_is_redacted(db):
    c = make_client(db, port=5301)
    stacks.store_keys(db, c)
    stacks.render(db, c, "v1")
    leak = stacks.keys(db, c)["POSTGRES_PASSWORD"]
    run = lambda cmd, **kw: __import__("subprocess").CompletedProcess(cmd, 1, f"error near {leak}".encode(), b"")  # noqa: E731
    code, out = stacks.Docker(run).compose("acme", "up", "-d", secrets=stacks.secret_values(db, c))
    assert code == 1 and leak not in out and "***" in out


def test_provision_failure_is_recorded(db):
    c = make_client(db, port=5301, status="pending")
    stacks.provision(db, c, stacks.Docker(FakeDocker()), wait=sick)
    assert c.status == "failed" and "did not become healthy" in c.error


def ready(db, slug="acme", port=5301):
    c = make_client(db, slug, port=port)
    stacks.store_keys(db, c)
    stacks.render(db, c, "v1")
    return c


def test_update_ok_takes_a_backup_first(db):
    c = ready(db)
    fake = FakeDocker()
    e = stacks.update(db, c, "v2", stacks.Docker(fake), wait=healthy)
    assert e.result == "ok" and e.backup_set == "hrms-20261204-013000"
    assert (c.tag, c.prev_tag) == ("v2", "v1")
    assert [a[:3] for a in fake.args()] == [["exec", "-T", "backup"], ["up", "-d"]]
    assert "hr-backend:v2" in (stacks.client_dir("acme") / "docker-compose.yml").read_text()


def test_update_rolls_back_on_a_failing_tag(db):
    c = ready(db)
    tags = iter([False, True])
    wait = lambda cl: {"ok": next(tags), "status": "x"}  # noqa: E731
    fake = FakeDocker()
    e = stacks.update(db, c, "broken", stacks.Docker(fake), wait=wait)
    assert e.result == "rolled_back" and "back on v1" in e.detail
    assert c.tag == "v1" and "hr-backend:v1" in (stacks.client_dir("acme") / "docker-compose.yml").read_text()
    assert [a[:2] for a in fake.args()] == [["exec", "-T"], ["up", "-d"], ["stop", "backend"], ["up", "-d"]]
    both_bad = stacks.update(db, c, "broken", stacks.Docker(FakeDocker()), wait=sick)
    assert both_bad.result == "failed" and "restore backup hrms-20261204-013000" in both_bad.detail
    assert db.query(UpdateLog).count() == 2


def test_no_update_without_a_backup(db):
    c = ready(db)
    fake = FakeDocker(fail_on=("exec -T backup",))
    e = stacks.update(db, c, "v2", stacks.Docker(fake), wait=healthy)
    assert e.result == "aborted" and "backup failed" in e.detail and c.tag == "v1"
    assert len(fake.calls) == 1                                    # nothing started


def test_rollout_pilot_first(db):
    pilot, other = ready(db, "pilot", 5301), ready(db, "other", 5302)
    bad = stacks.rollout(db, "broken", "pilot", stacks.Docker(FakeDocker()), wait=lambda c: {"ok": c.tag == "v1" and False, "status": "x"})
    assert [u.client_id for u in bad] == [pilot.id]                # the others are not touched
    good = stacks.rollout(db, "v2", "pilot", stacks.Docker(FakeDocker()), wait=healthy)
    assert [u.result for u in good] == ["ok", "ok"] and other.tag == "v2"


def test_delete_needs_cancel_hold_and_typed_confirmation(db, env):
    c = ready(db)
    db.add(Invoice(client_id=c.id, number="INV-2026-00001", due_at=datetime.utcnow(), plan="starter", period="monthly",
                   currency="INR", subtotal=100, tax=18, total=118, method="razorpay"))
    db.commit()
    fake = FakeDocker()
    d = stacks.Docker(fake)
    assert "Type" in stacks.deletion_check(c, "delete")
    assert "Cancel the account first" in stacks.deletion_check(c, "delete acme")
    c.cancelled_at = datetime.utcnow()
    c.deletion_due = c.cancelled_at + timedelta(days=env.delete_hold_days)
    db.commit()
    assert "kept until" in stacks.deletion_check(c, "delete acme")
    with pytest.raises(stacks.StackError):
        stacks.delete(db, c, "delete acme", d)
    assert fake.calls == []
    later = c.deletion_due + timedelta(minutes=1)
    assert stacks.deletion_check(c, "delete acmE", later)                        # exact text only
    stacks.delete(db, c, "delete acme", d, at=later)
    assert fake.args() == [["down", "-v", "--remove-orphans"]]
    assert c.status == "deleted" and c.port is None and not stacks.client_dir("acme").exists()
    assert db.query(ClientSecret).count() == 0 and db.query(Invoice).count() == 1    # invoices are kept


def test_export_zip(db, env):
    c = ready(db)
    path = stacks.export(db, c, stacks.Docker(FakeDocker()))
    import zipfile
    assert sorted(zipfile.ZipFile(path).namelist()) == ["README.txt", "db.dump", "documents.tar.gz"]
    if os.name != "nt":
        assert oct(os.stat(path).st_mode & 0o777) == "0o600"


def test_catalog_plans_have_modules():
    for code, p in catalog.PLANS.items():
        assert set(p["modules"]) == set(catalog.MODULES)


def test_a_crashing_backend_is_not_waited_out(db, monkeypatch):
    c = ready(db)
    ps = b'{"Service":"backend","State":"restarting","Health":""}\n{"Service":"db","State":"running","Health":"healthy"}\n'
    monkeypatch.setattr(stacks, "probe", lambda cl, transport=None: {"ok": False, "status": "HTTP 502"})
    ticks = iter(range(10_000))
    h = stacks.wait_healthy(c, timeout=600, check=stacks.watcher(stacks.Docker(FakeDocker(ps=ps))),
                            sleep=lambda s: None, clock=lambda: next(ticks))
    assert h["give_up"] and h["status"] == "the backend keeps stopping" and next(ticks) < 10
