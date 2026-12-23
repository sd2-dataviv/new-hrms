"""48 A1: scripts/test_gate.py fails the run on a failure, a not-run test, a skip nobody allowed, or no result."""
import importlib.util
import json
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parents[2] / "scripts" / "test_gate.py"
pytestmark = [pytest.mark.unit, pytest.mark.skipif(not GATE.exists(), reason="the repo's scripts folder is needed")]


@pytest.fixture(scope="module")
def gate():
    spec = importlib.util.spec_from_file_location("test_gate", GATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def junit(tmp_path, body, name="r.xml"):
    p = tmp_path / name
    p.write_text(f"<testsuites><testsuite>{body}</testsuite></testsuites>", encoding="utf-8")
    return str(p)


def playwright(tmp_path, tests, errors=()):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"errors": list(errors), "suites": [{"file": "a.spec.js", "suites": [{"specs": [
        {"title": t, "tests": [{"projectName": "desktop", "status": s, "annotations": a}]} for t, s, a in tests]}]}]}),
        encoding="utf-8")
    return str(p)


OK = '<testcase classname="t.a" name="good"/>'


def test_green(gate, tmp_path):
    problems, c = gate.check([junit(tmp_path, OK), playwright(tmp_path, [("x", "expected", [])])], [])
    assert problems == [] and c == {"passed": 2, "failed": 0, "skipped": 0}


@pytest.mark.parametrize("tag", ["failure", "error"])
def test_a_failure_is_a_problem(gate, tmp_path, tag):
    problems, _ = gate.check([junit(tmp_path, OK + f'<testcase classname="t.a" name="bad"><{tag} message="m"/></testcase>')], ["*"])
    assert len(problems) == 1 and "t.a::bad" in problems[0]


def test_a_skip_needs_to_be_allowed(gate, tmp_path):
    path = junit(tmp_path, OK + '<testcase classname="t.a" name="later"><skipped message="why"/></testcase>')
    assert "why" in gate.check([path], [])[0][0]
    assert gate.check([path], ["t.a::later"])[0] == []


def test_playwright_failed_flaky_and_not_run(gate, tmp_path):
    path = playwright(tmp_path, [("good", "expected", []), ("bad", "unexpected", []), ("flaky", "flaky", []),
                                 ("after", "skipped", [])])
    problems, c = gate.check([path], [])
    assert c == {"passed": 1, "failed": 2, "skipped": 1}
    assert any("did not run" in p for p in problems)


def test_a_playwright_skip_is_allowed_for_every_project(gate, tmp_path):
    path = playwright(tmp_path, [("good", "expected", []), ("later", "skipped", [{"type": "skip", "description": "why"}])])
    assert gate.check([path], ["a.spec.js::later [*]"])[0] == []                   # "[" is a letter, not a set
    assert gate.check([path], ["a.spec.js::other [*]"])[0]


def test_no_file_nothing_ran_or_a_run_error(gate, tmp_path):
    assert "NO RESULT" in gate.check([str(tmp_path / "none.xml")], [])[0][0]
    assert "nothing ran" in gate.check([junit(tmp_path, "")], [])[0][0]
    assert gate.check([playwright(tmp_path, [("x", "expected", [])], [{"message": "boom"}])], [])[0]


def test_an_allowed_skip_needs_a_reason(gate, tmp_path):
    f = tmp_path / "allowed.txt"
    f.write_text("# note\na::* | only in December\n", encoding="utf-8")
    assert gate.allowed_skips(f) == ["a::*"]
    f.write_text("a::*\n", encoding="utf-8")
    with pytest.raises(ValueError):
        gate.allowed_skips(f)


def test_the_kept_list_is_readable(gate):
    assert isinstance(gate.allowed_skips(), list)
