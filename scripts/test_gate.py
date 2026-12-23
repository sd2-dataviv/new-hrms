"""Reads the runners' result files and decides pass or fail (roadmap 48 A1). Exit 0 only when every file is there,
tests ran, none failed, and every skipped or not-run test is listed in scripts/allowed_skips.txt.

    python scripts/test_gate.py unit.xml e2e.json ...      .xml: pytest JUnit, .json: Playwright JSON
"""
import fnmatch
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ALLOWED = Path(__file__).with_name("allowed_skips.txt")


def allowed_skips(path=ALLOWED):
    """Lines "test pattern | reason"; a line without a reason is refused."""
    out = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pattern, _, reason = line.partition("|")
        if not reason.strip():
            raise ValueError(f"{path}:{n}: a reason is needed after '|'")
        out.append(pattern.strip())
    return out


def read_junit(path):
    for case in ET.parse(path).getroot().iter("testcase"):
        name = f"{case.get('classname', '')}::{case.get('name', '')}"
        bad = case.find("failure") if case.find("failure") is not None else case.find("error")
        skip = case.find("skipped")
        if bad is not None:
            yield name, "failed", (bad.get("message") or "")[:200]
        elif skip is not None:
            yield name, "skipped", (skip.get("message") or "")[:200]
        else:
            yield name, "passed", ""


def read_playwright(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for e in data.get("errors") or []:
        yield "playwright", "failed", (e.get("message") or "a run error")[:200]

    def walk(suite, file):
        file = suite.get("file") or file
        for spec in suite.get("specs") or []:
            for t in spec.get("tests") or []:
                name = f"{file}::{spec.get('title')} [{t.get('projectName')}]"
                why = next((a.get("description") or "" for a in t.get("annotations") or []
                            if a.get("type") in ("skip", "fixme")), None)
                if t.get("status") == "expected":
                    yield name, "passed", ""
                elif t.get("status") == "skipped":
                    yield name, "skipped", why if why is not None else "did not run (an earlier test failed)"
                else:                                         # unexpected, flaky
                    yield name, "failed", t.get("status") or ""
        for child in suite.get("suites") or []:
            yield from walk(child, file)
    for suite in data.get("suites") or []:
        yield from walk(suite, "")


def check(paths, patterns):
    """(problems, counts) over the result files."""
    problems, counts = [], {"passed": 0, "failed": 0, "skipped": 0}
    for path in paths:
        ran = 0
        try:
            for name, state, note in (read_playwright if str(path).endswith(".json") else read_junit)(path):
                counts[state] += 1
                ran += state != "skipped"
                if state == "failed":
                    problems.append(f"FAILED   {name}  {note}")
                elif state == "skipped" and not any(fnmatch.fnmatchcase(name, p.replace("[", "[[]")) for p in patterns):  # "[" is literal
                    problems.append(f"SKIPPED  {name}  {note}")
        except (OSError, ET.ParseError, ValueError) as e:
            problems.append(f"NO RESULT {path}: {type(e).__name__} {e}")
            continue
        if not ran:
            problems.append(f"NO TESTS  {path}: nothing ran")
    return problems, counts


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    problems, c = check(argv, allowed_skips())
    print("\n".join(problems))
    print(f"{'NOT OK' if problems else 'ALL GREEN'}: {c['passed']} passed, {c['failed']} failed, {c['skipped']} skipped")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
