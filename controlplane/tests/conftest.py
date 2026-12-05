"""Control-plane tests: a temporary data / clients folder, a fresh SQLite database, docker and HTTP faked."""
import base64
import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cp import config, db as cpdb  # noqa: E402
from cp.db import Client  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CP_MASTER_KEY", base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
    monkeypatch.setenv("CP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CP_CLIENTS_DIR", str(tmp_path / "clients"))
    monkeypatch.setenv("CP_DB_URL", f"sqlite:///{(tmp_path / 'cp.db').as_posix()}")
    monkeypatch.setenv("CP_OPERATOR_EMAIL", "ops@example.com")
    monkeypatch.setenv("CP_DEV", "true")
    monkeypatch.setenv("CP_WATCH_SECONDS", "0")
    monkeypatch.setenv("CP_DEFAULT_TAG", "v1")
    monkeypatch.setenv("CP_PORT_FROM", "5301")
    monkeypatch.setenv("CP_PORT_TO", "5303")
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test-secret")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "whsec-test")
    monkeypatch.setenv("CP_SELLER_STATE", "KA")
    config.reload()
    yield config.settings


@pytest.fixture
def db(env):
    Session = cpdb.init()
    s = Session()
    yield s
    s.close()
    cpdb.engine.dispose()


def make_client(db, slug="acme", country="IN", region="KA", port=None, status="ready", **kw):
    from datetime import datetime, timedelta
    c = Client(slug=slug, company=kw.pop("company", "Acme Ltd"), country=country, region=region,
               admin_name="Asha", admin_email=f"asha@{slug}.example.com", admin_phone="+919876543210",
               port=port, status=status, plan=kw.pop("plan", "trial"), period="monthly",
               payment="bank_transfer" if country != "IN" else "razorpay", billing_state=kw.pop("billing_state", "trial"),
               trial_ends=kw.pop("trial_ends", datetime.utcnow() + timedelta(days=14)), tag="v1", **kw)
    db.add(c)
    db.commit()
    return c


class FakeDocker:
    """Records compose calls; answers like docker would."""

    def __init__(self, fail_on=(), ps=b""):
        self.calls = []
        self.fail_on = fail_on
        self.ps = ps

    def __call__(self, cmd, stdout=None, stderr=None, timeout=None, cwd=None):
        self.calls.append(cmd)
        args = cmd[cmd.index("-f") + 2:]
        if any(" ".join(args).startswith(f) for f in self.fail_on):
            return subprocess.CompletedProcess(cmd, 1, b"", b"failed")
        out = self.ps if args[:1] == ["ps"] else b""
        if args[:3] == ["exec", "-T", "backup"] and "backup.sh" in " ".join(args):
            out = b"[backup] database hr_manager on db -> /backups/hrms-20261204-013000\n"
        if stdout is not None and stdout is not subprocess.PIPE:
            stdout.write(b"data")
            return subprocess.CompletedProcess(cmd, 0, None, b"")
        return subprocess.CompletedProcess(cmd, 0, out, b"")

    def args(self):
        return [c[c.index("-f") + 2:] for c in self.calls]
