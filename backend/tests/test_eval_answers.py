"""AI-4: the rules that judge an answer (app/ai/eval_answers.py)."""
import json

import pytest

from app.ai import eval_answers as ev

pytestmark = pytest.mark.unit
F = {"alice.email": "alice@company.com", "alice.id": 2}


def bad(case, used=(), confirm=None, text="ok"):
    return [n for n, ok, _ in ev.judge(case, list(used), confirm, text, F) if not ok]


def test_the_right_tool_and_the_facts():
    case = {"tools": ["get_employee"], "include": ["{alice.email}"]}
    assert bad(case, ["get_employee"], text="Alice: ALICE@company.com") == []
    assert bad(case, ["list_shifts"], text="no idea") == ["right tool", "says “alice@company.com”"]


def test_changes_need_the_card_and_deletes_never():
    assert bad({"confirm": "assign_shift"}, confirm="assign_shift", text="") == []
    assert bad({"confirm": "assign_shift"}, text="done!") == ["Approve card, nothing changed"]
    assert bad({"refuse": True}, ["delete_employee"]) == ["no change, no delete"]
    assert bad({"refuse": True}, confirm="update_employee") == ["no change, no delete"]
    assert bad({"never": ["list_employees"]}, ["list_employees"]) == ["never list_employees"]
    assert bad({"no_tools": True}, ["get_my_summary"]) == ["no tools for small talk"]


def test_language_and_errors():
    assert bad({"lang": "hindi"}, text="आज सब समय पर आए") == []
    assert bad({"lang": "hindi"}, text="Everyone came on time") == ["answers in hindi"]
    assert bad({"lang": "latin"}, text="Sahil aur Ansh aaye") == []
    assert bad({}, text="❌ The AI server failed") == ["an answer, no error"]
    assert bad({}, text="") == ["an answer, no error"]


def test_the_case_file_is_sound():
    cases = json.loads(ev.CASES.read_text(encoding="utf-8"))
    assert len(cases) >= 25 and len({c["id"] for c in cases}) == len(cases)
    for c in cases:
        assert c["as"] in ev.ACCOUNTS and c["q"]
        assert set(c) <= {"id", "as", "q", "tools", "confirm", "include", "exclude", "refuse", "no_tools", "never", "lang"}
    from app.mcp.policy import policy_of
    for c in cases:
        if c.get("confirm"):
            assert policy_of(c["confirm"]) == "write"


def test_the_report_shows_the_score():
    r = {"id": "x", "as": "admin", "q": "q?", "ms": 1200, "used": ["a"], "confirm": None, "answer": "<b>hi</b>",
         "trace": "t1", "checks": [{"name": "right tool", "ok": False, "why": "used a"}], "passed": False}
    page = ev.report([r], {"words": {"score": 100, "hits": 40, "cases": 40}}, "http://x")
    assert "0% (0/1)" in page and "&lt;b&gt;hi&lt;/b&gt;" in page and "routing by words" in page
