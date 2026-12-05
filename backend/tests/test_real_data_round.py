"""2026-11-30: fixes from the real-data round on 5195 (a fictional company, every feature used in the browser).

    pytest tests/test_real_data_round.py -v
"""
import pytest

from app.routers.compliance import StatutoryIn
from test_punches import db  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def test_a_bank_name_keeps_its_spaces_and_case():
    s = StatutoryIn(bank_name="  State Bank   of India ", bank_ifsc="sbin 0753845", pan="esapb 6860x")
    assert s.bank_name == "State Bank of India"
    assert s.bank_ifsc == "SBIN0753845" and s.pan == "ESAPB6860X"            # the codes are still cleaned
    assert StatutoryIn(bank_name="   ").bank_name is None


def test_the_login_page_shows_the_demo_logins_as_they_are_now(db):
    from app.routers.auth import _demo_accounts
    from test_punches import make_employee
    carol = make_employee(db, "Carol Singh", role="manager")
    carol.email, carol.designation, carol.department = "carol@company.com", "Production Manager", "Production"
    alice = make_employee(db, "Alice Johnson", manager=carol)
    alice.email, alice.designation = "alice@company.com", "Quality Engineer"
    db.commit()
    rows = _demo_accounts(db)
    assert [r["email"] for r in rows] == ["carol@company.com", "alice@company.com"]
    assert rows[0]["detail"] == "Production Manager, Production · 1 report to them" and rows[0]["role"] == "manager"
    assert rows[1]["detail"] == "Quality Engineer" and "password" not in rows[1]


def test_letters_show_the_employee_code_and_the_company_prefix():
    from app.services import document_service, org_scope
    company = {"name": "Shreeji Auto Components Pvt. Ltd.", "address": "Chakan MIDC, Pune", "email": "", "phone": "",
               "website": "", "cin": ""}
    assert org_scope.initials(company) == "SAC" and org_scope.initials({"name": ""}) == "HR"
    ctx = {"company": company, "currency": "INR", "currency_label": "Rs.", "today": "1 December 2026",
           "ref_no": "SAC/EMP/2026/P1033", "manager_name": "Admin", "manager_designation": "HR Head",
           "employee": {"id": 34, "code": "P1033", "name": "Akash", "designation": "Fitter", "department": "Production",
                        "join_date": "1 April 2022", "email": "", "phone": "", "employment_type": "Full Time",
                        "monthly_salary": 20000}}
    html = document_service.render_html("employment_verification_letter", ctx)
    assert "P1033" in html and "EMP0034" not in html
    cert = document_service.render_html("award_certificate", {**ctx, "subject": "Safety Star", "message": "",
                                                              "effective_date": "Nov 2026", "position": "Pune Plant"})
    assert "Pvt. Ltd..</" not in cert and "Pvt. Ltd.</b></p>" in cert.replace("\n", "")


def test_the_message_log_never_shows_a_staff_sign_in_code():
    from datetime import datetime
    from app.models.messaging import MessageLog
    from app.routers.messaging import _log_view
    mk = lambda event, body: MessageLog(channel="sms", to="+919800000001", event=event, body=body, status="sent",
                                        provider="test", created_at=datetime(2026, 12, 1))
    v = _log_view(mk("login_code", "896242 is your code to sign in. It works for 5 minutes."))
    assert "896242" not in v["body"] and "is your code" in v["body"]
    assert _log_view(mk("candidate_otp", "123456 is your code"))["body"].startswith("123456")   # onboarding tests read it


def _tool(fn):
    return getattr(fn, "fn", fn)                     # a FastMCP tool wraps the function


def test_assistant_overtime_totals_use_the_report_builder(monkeypatch):
    import asyncio
    from app.mcp import attendance_tools, pay_tools
    sent = {}

    async def fake_call(ctx, method, path, **kw):
        sent.update(method=method, path=path, **kw)
        return {"rows": [["Omkar Joshi", 9.25, 10], ["Amol Jagtap", 8.5, 5]]}
    monkeypatch.setattr(pay_tools, "_call", fake_call)
    out = asyncio.run(_tool(attendance_tools.get_overtime_summary)(2026, 11, None, site="Pune Plant", top=5))
    d = sent["json"]["definition"]
    assert sent["path"] == "/report-builder/preview" and d["limit"] == 5 and d["group_by"] == [{"field": "employee_name"}]
    assert {"field": "site", "op": "in", "value": ["Pune Plant"]} in d["filters"]
    assert {"field": "date", "op": "between", "value": ["2026-11-01", "2026-11-30"]} in d["filters"]
    assert "Omkar Joshi" in str(out) and "9.25" in str(out)


def test_assistant_nda_search_by_department_and_an_empty_answer(monkeypatch):
    import asyncio
    from app.mcp import esign_tools
    reqs = {"items": [
        {"id": 1, "title": "NDA 2026: Bob", "status": "completed", "signers": [
            {"employee_id": 11, "name": "Bob", "party": "employee", "status": "signed"},
            {"employee_id": 5, "name": "Rajesh", "party": "company", "status": "signed"}]},
        {"id": 2, "title": "NDA 2026: Naveen", "status": "sent", "signers": [
            {"employee_id": 50, "name": "Naveen", "party": "employee", "status": "waiting"},
            {"employee_id": 5, "name": "Rajesh", "party": "company", "status": "pending"}]},
        {"id": 3, "title": "NDA 2026: Sunil", "status": "sent", "signers": [
            {"employee_id": 60, "name": "Sunil", "party": "employee", "status": "waiting"}]}]}
    people = [{"id": 11, "department": "Engineering"}, {"id": 50, "department": "Engineering"},
              {"id": 5, "department": "Engineering"}, {"id": 60, "department": "Production"}]

    async def fake_call(ctx, method, path, **kw):
        return people if path == "/employees" else reqs
    monkeypatch.setattr(esign_tools, "_call", fake_call)
    out = str(asyncio.run(_tool(esign_tools.list_sign_requests)(None, department="engineering")))
    assert "NDA 2026: Bob" in out and "NDA 2026: Naveen" in out and "Sunil" not in out and "Naveen" in out
    reqs["items"] = []
    empty = str(asyncio.run(_tool(esign_tools.list_sign_requests)(None, q="Engineering")))
    assert "nothing can be said about who signed" in empty


def test_every_timeguard_exception_can_be_reviewed():
    import re
    from pathlib import Path
    from app.routers.timeguard import KEY_PREFIXES
    src = (Path(__file__).parent.parent / "app" / "services" / "timeguard.py").read_text(encoding="utf-8")
    made = set(re.findall(r'_exc\("[a-z_]+", f"([a-z_]+:)', src))
    assert made and made <= set(KEY_PREFIXES), made - set(KEY_PREFIXES)      # OK / Actioned works on each kind


def test_my_data_export_has_my_performance_review(db):
    from datetime import date
    from app.models.performance import ReviewCycle, ReviewForm, ReviewTemplate
    from app.services.privacy import my_data_sections
    from test_punches import make_employee
    me, boss = make_employee(db, "Vaishali"), make_employee(db, "Meenal", role="manager")
    t = ReviewTemplate(name="Staff", scale=[{"value": n, "label": str(n)} for n in range(1, 6)])
    db.add(t)
    db.flush()
    c = ReviewCycle(name="Quality 2026", period_start=date(2026, 4, 1), period_end=date(2026, 9, 30), template_id=t.id,
                    manager_due=date(2026, 11, 30), status="closed")
    db.add(c)
    db.flush()
    db.add(ReviewForm(cycle_id=c.id, employee_id=me.id, template_id=t.id, manager_id=boss.id, status="released",
                      manager_comment="Good audits", final_rating=3, disagreed=True, ack_comment="I expected 4"))
    db.commit()
    data, _files = my_data_sections(db, me)
    forms = data["performance.json"]["review_forms"]
    assert len(forms) == 1 and forms[0]["final_rating"] == 3 and forms[0]["ack_comment"] == "I expected 4"
    assert data["performance.json"]["calibration_changes"] == [] and "pips" in data["performance.json"]
