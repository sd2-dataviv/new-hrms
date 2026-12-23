"""Roadmap 60: who sees AI Insights, AI change cards nobody decided, each company's AI policy and own AI server."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.ai import agent, tracing
from app.core.permissions import AI_INSIGHTS, permissions_for_user
from app.models.ai_action import AiPendingAction
from app.models.ai_trace import AiTrace
from app.models.audit_log import AuditLog
from app.models.notification import Notification
from app.routers import ai_insights
from app.services import ai_chat, ai_model, ai_policy, org_scope
from test_camera_errors import app_for
from test_company_kind_50e import company, env, fresh, hr_for, person, site  # noqa: F401  (fixtures)
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit


def hr(sub=None, areas=None, switches=None):
    role = SimpleNamespace(areas=areas or {}, switches=switches or {}) if areas is not None else None
    return SimpleNamespace(role="admin", hr_role=sub, hr_access_role_id=1 if role else None, hr_access_role=role,
                           gate_location_id=None)


# ── who sees AI Insights ─────────────────────────────────────────────────────

def test_only_full_hr_or_a_role_with_the_switch_sees_ai_insights():
    assert AI_INSIGHTS in permissions_for_user(hr())
    for sub in ("assistant", "payroll", "auditor"):
        assert AI_INSIGHTS not in permissions_for_user(hr(sub))
    assert AI_INSIGHTS not in permissions_for_user(hr(areas={"reports": "view"}))
    assert AI_INSIGHTS in permissions_for_user(hr(areas={"reports": "view"}, switches={"ai_insights": True}))
    assert AI_INSIGHTS not in permissions_for_user(hr(areas={}, switches={"ai_insights": True}))   # no Reports
    assert AI_INSIGHTS not in permissions_for_user(SimpleNamespace(role="manager", gate_location_id=None))


def test_the_route_and_the_health_alert_follow_the_permission(db):
    full, helper = make_employee(db, "Hema", role="admin"), make_employee(db, "Ishan", role="admin")
    helper.hr_role = "assistant"
    db.commit()
    assert app_for(db, helper, (ai_insights.router, "/api")).get("/api/ai/insights").status_code == 403
    assert app_for(db, full, (ai_insights.router, "/api")).get("/api/ai/insights").status_code == 200
    start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    for i in range(12):
        db.add(AiTrace(id=f"t{i}", kind="ask", employee_id=full.id, outcome="error", started_at=start + timedelta(hours=1)))
    db.commit()
    assert tracing.check_health(db) is not None
    told = {n.employee_id for n in db.query(Notification).filter(Notification.title == "AI Assistant needs a look")}
    assert told == {full.id}


def test_hr_over_one_company_sees_only_its_peoples_questions(db):
    a, b = company(db, "Alpha", default=True), company(db, "Beta")
    ravi, sara = person(db, "Ravi", site(db, a, "A1")), person(db, "Sara", site(db, b, "B1"))
    db.add_all([AiTrace(id="ra", kind="ask", employee_id=ravi.id, question="leave?"),
                AiTrace(id="sa", kind="ask", employee_id=sara.id, question="pay?")])
    db.commit()
    boss = hr_for(db, "Bina", b)
    org_scope.apply(db, boss)
    assert [t["id"] for t in tracing.traces(db)] == ["sa"]
    assert tracing.insights(db)["questions"] == 1
    db.info.pop(org_scope.SCOPE_KEY, None)


# ── AI change cards nobody decided ───────────────────────────────────────────

def card(db, emp, minutes_left, status="pending", age_days=0, title="Request leave"):
    now = datetime.utcnow()
    a = AiPendingAction(id=f"{emp.id}{minutes_left}{status}"[:32], employee_id=emp.id, tool="request_leave", args={},
                        summary=f'{{"title": "{title}"}}', state={"messages": [{"role": "user", "content": "x"}]},
                        status=status, created_at=now - timedelta(days=age_days),
                        expires_at=now + timedelta(minutes=minutes_left))
    db.add(a)
    db.commit()
    return a


def test_a_lapsed_card_is_closed_and_its_asker_told_once(db):
    pat = make_employee(db, "Pat")
    lapsed, live = card(db, pat, -5), card(db, pat, 5)
    old = card(db, pat, -60 * 24 * 9, status="approved", age_days=9)
    assert ai_chat.expire_actions(db) == {"expired": 1, "cleared": 1}
    db.refresh(lapsed), db.refresh(live), db.refresh(old)
    assert (lapsed.status, live.status, old.status) == ("expired", "pending", "approved")
    assert old.state == {} and live.state
    [n] = db.query(Notification).filter_by(employee_id=pat.id).all()
    assert n.title == "AI Request Not Done" and '"Request leave"' in n.message
    assert ai_chat.expire_actions(db) == {"expired": 0, "cleared": 0}       # told once


# ── each company's AI policy ─────────────────────────────────────────────────

READ = {"name": "get_leave_balance", "policy": "read"}
WRITE = {"name": "request_leave", "policy": "write"}
PAY = {"name": "get_my_salary_structure", "policy": "read"}


def test_a_company_can_keep_the_assistant_to_reading_and_away_from_pay(db):
    a = company(db, "Alpha", default=True)
    ravi = person(db, "Ravi", site(db, a, "A1"))
    pol = ai_policy.for_user(db, ravi)
    assert pol == {"changes": True, "pay": True}
    assert all(agent.allowed_for(ravi, t, pol) for t in (READ, WRITE, PAY))
    assert {"get_my_salary_structure", "list_payroll_runs", "get_my_tax"} <= ai_policy.pay_tools()
    ai_policy.save(a, changes=False, pay=False)
    db.commit()
    pol = ai_policy.for_user(db, ravi)
    assert agent.allowed_for(ravi, READ, pol)
    assert not agent.allowed_for(ravi, WRITE, pol) and not agent.allowed_for(ravi, PAY, pol)


def test_a_companys_own_ai_server(db, monkeypatch):
    a, b = company(db, "Alpha", default=True), company(db, "Beta")
    central = ai_model.get_config(db)
    ai_policy.save(a, url="https://ai.alpha.example/", api_key="alpha-secret-key", model="qwen3")
    db.commit()
    assert "alpha-secret-key" not in str(a.rules)                          # sealed
    assert ai_model.get_config(db, a) == {"url": "https://ai.alpha.example", "api_key": "alpha-secret-key",
                                          "model": "qwen3", "env_model": ""}
    assert ai_model.get_config(db, b) == central and ai_model.get_config(db) == central
    assert ai_policy.view(a)["server"] == {"url": "https://ai.alpha.example", "model": "qwen3", "api_key_set": True,
                                          "api_key_hint": "…-key"}
    ai_policy.save(a, url="https://ai.alpha.example")                       # the same server: the key stays
    assert ai_policy.server_of(a)["api_key"] == "alpha-secret-key"
    ai_policy.save(a, url="https://other.example")                          # another server: the key goes
    assert ai_policy.server_of(a) == {"url": "https://other.example", "api_key": "", "model": ""}
    ai_policy.save(a, url="")
    assert ai_policy.server_of(a) is None
    seen = {}
    monkeypatch.setattr(ai_model, "list_models", lambda url, key="", force=False: seen.update(url=url) or [
        {"name": "m1", "usable": True, "thinking": False, "params_b": 8, "context_length": 1}])
    ai_policy.save(b, url="https://ai.beta.example")
    ravi = person(db, "Ravi", site(db, b, "B1"))
    agent._model(db, None, ravi)
    assert seen["url"] == "https://ai.beta.example"


def test_the_root_sets_a_companys_ai(db, env, monkeypatch):  # noqa: F811
    c = env["c"]
    co = company(db, "Alpha", default=True)
    monkeypatch.setattr(ai_model, "list_models", lambda url, key="", force=False: [
        {"name": "qwen3", "usable": True, "thinking": False, "params_b": 8, "context_length": 1},
        {"name": "embed", "usable": False, "thinking": False, "params_b": 1, "context_length": 1}])
    r = c.put(f"/api/system/companies/{co.id}/ai", json={"changes": False, "url": "https://ai.alpha.example",
                                                          "api_key": "k-1234567890", "model": "qwen3"})
    assert r.status_code == 200, r.text
    assert r.json()["ai"] == {"changes": False, "pay": True, "server": {
        "url": "https://ai.alpha.example", "model": "qwen3", "api_key_set": True, "api_key_hint": "…7890"}}
    row = db.query(AuditLog).filter_by(action="company_ai_changed").one()
    assert "k-1234567890" not in str(row.details) and row.details["changes"] == {"from": True, "to": False}
    bad = c.put(f"/api/system/companies/{co.id}/ai", json={"model": "embed"})
    assert bad.status_code == 400 and "can chat with tools" in bad.json()["detail"]
    assert c.put(f"/api/system/companies/{co.id}/ai", json={"url": "ftp://x"}).status_code == 400
    t = c.post(f"/api/system/companies/{co.id}/ai/test").json()
    assert t == {"ok": True, "model": "qwen3", "auto": False, "own": True}
    assert c.put("/api/system/companies/999/ai", json={}).status_code == 404
