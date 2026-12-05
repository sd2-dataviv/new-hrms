"""TimeGuard's AI summary (compact prompt, capped answer, streamed) and the
repeated-lateness rule following the company's late-day allowance.

The AI model is replaced by a fake that records how it was called.

    pytest tests/test_timeguard_summary.py -v
"""
import time as _time
from datetime import date
from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services import ai_model, timeguard
from test_timesheets import TODAY, admin, alice, boss, clock, day_log, db, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
NOV = (date(2026, 11, 1), date(2026, 11, 30))


def exc(name, title, day, severity="medium", detail="details"):
    return {"employee_name": name, "title": title, "date": day, "severity": severity, "detail": detail,
            "rule": "x", "key": f"{name}{title}{day}"}


class FakeAI:
    """Stands in for the model: streams `pieces`, `delay` seconds apart, or raises `fail`."""

    def __init__(self, monkeypatch, pieces=("- Alice ", "was late."), delay=0.0, fail=None):
        self.calls, self.pieces, self.delay, self.fail = [], pieces, delay, fail
        monkeypatch.setattr(ai_model, "choose", lambda db, force=False: SimpleNamespace(model="fake", thinking=False))
        monkeypatch.setattr(ai_model, "model_kwargs", lambda choice: {"model": "fake"})
        monkeypatch.setattr(ai_model, "client_for", lambda choice: SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=self.create))))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise self.fail

        def stream():
            for p in self.pieces:
                _time.sleep(self.delay)
                yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=p))])
        return stream()


# ── The prompt ───────────────────────────────────────────────────────────────

def test_prompt_has_one_line_per_person_and_rule():
    items = [exc("Alice", "Repeated lateness", f"2026-11-0{d}", detail=f"late {d}") for d in range(2, 8)]
    items += [exc("Bob", "Missing check-out", "2026-11-03", severity="high")]
    user = timeguard.summary_prompt(items, *NOV)[1]["content"]
    lines = [l for l in user.splitlines() if l.startswith("- ")]
    assert len(lines) == 2
    assert "Alice: Repeated lateness x6 (02 Nov, 03 Nov, 04 Nov, 05 Nov +2 more days). E.g. late 2" in lines[0]
    assert "7 open exceptions" in user


def test_prompt_is_capped_to_the_most_serious_groups():
    items = [exc(f"P{i}", "Missing check-out", "2026-11-03") for i in range(timeguard.SUMMARY_GROUPS + 10)]
    user = timeguard.summary_prompt(items, *NOV)[1]["content"]
    assert len([l for l in user.splitlines() if l.startswith("- ")]) == timeguard.SUMMARY_GROUPS
    assert f"the {timeguard.SUMMARY_GROUPS} most serious of {timeguard.SUMMARY_GROUPS + 10} shown" in user


# ── Calling the model ────────────────────────────────────────────────────────

def test_summary_streams_with_a_capped_answer(db, monkeypatch):
    ai = FakeAI(monkeypatch)
    out = timeguard.summarise(db, [exc("Alice", "Repeated lateness", "2026-11-02")], *NOV)
    assert out == {"summary": "- Alice was late.", "ai": True}
    [call] = ai.calls
    assert call["stream"] is True and call["max_tokens"] == timeguard.SUMMARY_TOKENS == 300


def test_stream_sends_the_words_as_they_come(db, monkeypatch):
    FakeAI(monkeypatch)
    events = list(timeguard.summarise_stream(db, [exc("Alice", "Repeated lateness", "2026-11-02")], *NOV))
    assert events == ['data: {"type": "text", "text": "- Alice "}\n\n', 'data: {"type": "text", "text": "was late."}\n\n',
                      'data: {"type": "done", "ai": true}\n\n']


def test_stream_keeps_the_connection_alive_while_the_model_loads(db, monkeypatch):
    monkeypatch.setattr(timeguard, "KEEPALIVE_SECONDS", 0.05)
    FakeAI(monkeypatch, pieces=("late",), delay=0.3)
    events = list(timeguard.summarise_stream(db, [exc("Alice", "Repeated lateness", "2026-11-02")], *NOV))
    assert events[0] == ": keep-alive\n\n" and '"text": "late"' in events[-2]


def test_stream_falls_back_to_the_rules_when_the_ai_fails(db, monkeypatch):
    FakeAI(monkeypatch, fail=RuntimeError("504 Gateway Timeout"))
    events = list(timeguard.summarise_stream(db, [exc("Alice", "Repeated lateness", "2026-11-02")], *NOV))
    assert '"type": "fallback"' in events[0] and "1 open exceptions" in events[0]
    assert events[-1] == 'data: {"type": "done", "ai": false}\n\n'


def test_stream_with_nothing_to_summarise(db, monkeypatch):
    ai = FakeAI(monkeypatch)
    events = list(timeguard.summarise_stream(db, [], *NOV))
    assert "No open attendance exceptions" in events[0] and ai.calls == []


# ── Repeated lateness follows the allowance ──────────────────────────────────

def _lates(db, who, n):
    for d in range(2, 2 + n):
        day_log(db, who, date(2026, 11, d), login="10:45", logout="19:00")


def _lateness(db):
    return [e for e in timeguard.find_exceptions(db, None, date(2026, 11, 1), TODAY, TODAY)
            if e["rule"] == "repeated_lateness"]


def test_three_late_days_are_allowed(db, alice):
    _lates(db, alice, 3)
    assert _lateness(db) == []


def test_the_fourth_late_day_is_repeated_lateness(db, alice):
    _lates(db, alice, 4)
    [e] = _lateness(db)
    assert "Late on 4 days in November 2026 (3 allowed)" in e["detail"]


def test_lateness_follows_the_setting(db, alice, monkeypatch):
    monkeypatch.setattr(settings, "LATE_ALLOWED_PER_MONTH", 1)
    _lates(db, alice, 2)
    assert len(_lateness(db)) == 1 and timeguard.lateness_days() == 2


def test_a_slow_ai_answer_falls_back_to_the_rules(monkeypatch):
    """Go-live Stage 1: the one-reply summary never waits longer than SUMMARY_TIMEOUT in total."""
    from datetime import date
    from app.services import timeguard
    clock = iter([0.0, 1.0, 100.0, 200.0])
    monkeypatch.setattr("time.monotonic", lambda: next(clock))
    monkeypatch.setattr(timeguard, "_ai_text", lambda *a, **k: iter(["slow ", "slower ", "slowest"]))
    exc = [{"severity": "high", "title": "Late", "employee_name": "Alice", "date": "2026-11-10", "employee_id": 1, "rule": "late"}]
    out = timeguard.summarise(None, exc, date(2026, 11, 10), date(2026, 11, 10))
    assert out["ai"] is False and out["summary"]
