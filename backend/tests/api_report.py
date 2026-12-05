"""A Playwright-style HTML report for the API tests (2026-11-21). Nothing to install.

    pytest -m "not unit" --api-report=reports/api-report.html

One self-contained HTML file: totals you can click to filter (all / passed / failed / skipped), a
search box, the tests grouped by file, and for each test the HTTP calls it made (method, address,
status, time; the request and response bodies of a failed test and of any 4xx / 5xx answer), the
error, and what it printed. Every httpx call is recorded (the live-stack tests, MCP through
fastmcp, and FastAPI's TestClient in the in-process tests). Without --api-report nothing is
recorded and nothing changes.

Secrets stay out: no headers are kept, and query values and JSON fields named like a password,
token, secret, key or code are replaced by "***".
"""
from __future__ import annotations

import html
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import pytest

__all__ = ["pytest_addoption", "pytest_configure", "pytest_runtest_setup", "pytest_runtest_logreport",
           "pytest_sessionfinish"]

MAX_CALLS = 200          # per test
MAX_BODY = 2000          # characters kept of a request / response body
SECRET = re.compile(r"pass(word)?|token|secret|api[_-]?key|authorization|cookie|otp", re.I)
DIGITS = re.compile(r"^\d{4,8}$")      # a one-time code or PIN under a plain "code" / "pin" name


def _hidden(key, value) -> bool:
    k = str(key)
    return bool(SECRET.search(k)) or (k.lower() in ("code", "pin") and DIGITS.match(str(value or "")) is not None)

_state: dict = {"on": False, "calls": None, "tests": {}, "order": [], "started": None, "path": None}


# ───────────────────────────────────────────────────────────── recording the HTTP calls

def _redact_url(url) -> str:
    q = [(k, "***" if _hidden(k, v) else v) for k, v in url.params.multi_items()]
    path = url.raw_path.decode("ascii", "replace").split("?")[0]
    if q:
        path += "?" + "&".join(f"{k}={v}" for k, v in q)
    return f"{url.scheme}://{url.host}{':' + str(url.port) if url.port else ''}{path}"


def _redact_json(v):
    if isinstance(v, dict):
        return {k: ("***" if not isinstance(x, (dict, list)) and _hidden(k, x) else _redact_json(x))
                for k, x in v.items()}
    if isinstance(v, list):
        return [_redact_json(x) for x in v]
    return v


def _body(raw: bytes | None, ctype: str) -> str | None:
    if not raw:
        return None
    if "json" in ctype or raw[:1] in (b"{", b"["):
        try:
            return json.dumps(_redact_json(json.loads(raw)), ensure_ascii=False, indent=1)[:MAX_BODY]
        except ValueError:
            pass
    if "text" in ctype or "json" in ctype or "event-stream" in ctype or "x-www-form" in ctype:
        text = raw.decode("utf-8", "replace")
        if "x-www-form" in ctype:
            text = re.sub(r"((?:pass(?:word)?|token|secret|code|otp)[^=&]*)=[^&]*", r"\1=***", text, flags=re.I)
        return text[:MAX_BODY]
    return f"<{len(raw)} bytes, {ctype or 'binary'}>"


def _record(request, response, started: float, error: str | None = None):
    calls = _state["calls"]
    if calls is None or len(calls) >= MAX_CALLS:
        return
    req_body = None
    try:
        req_body = _body(request.content, request.headers.get("content-type", ""))
    except Exception:                       # noqa: BLE001  a streamed upload: no body to show
        pass
    res_body = None
    if response is not None:
        try:
            res_body = _body(response.content, response.headers.get("content-type", ""))
        except Exception:                   # noqa: BLE001  a streamed answer not read yet
            res_body = "<streamed>"
    calls.append({"method": request.method, "url": _redact_url(request.url),
                  "status": response.status_code if response is not None else None,
                  "ms": round((time.perf_counter() - started) * 1000), "error": error,
                  "req": req_body, "res": res_body})


def _patch_httpx():
    """httpx (the live-stack tests, fastmcp) and httpx2 (Starlette 1.x's TestClient: the in-process tests)."""
    import importlib
    for name in ("httpx", "httpx2"):
        try:
            mod = importlib.import_module(name)
        except ImportError:
            continue
        if getattr(mod.Client.send, "_api_report", False):
            continue
        _wrap(mod.Client, mod.AsyncClient)


def _wrap(client_cls, async_cls):
    sync_send, async_send = client_cls.send, async_cls.send

    def send(self, request, *a, **k):
        t = time.perf_counter()
        try:
            response = sync_send(self, request, *a, **k)
        except Exception as err:            # noqa: BLE001
            _record(request, None, t, f"{type(err).__name__}: {err}")
            raise
        _record(request, response, t)
        return response

    async def asend(self, request, *a, **k):
        t = time.perf_counter()
        try:
            response = await async_send(self, request, *a, **k)
        except Exception as err:            # noqa: BLE001
            _record(request, None, t, f"{type(err).__name__}: {err}")
            raise
        _record(request, response, t)
        return response

    send._api_report = asend._api_report = True
    client_cls.send, async_cls.send = send, asend


# ───────────────────────────────────────────────────────────── pytest hooks

def pytest_addoption(parser):
    parser.addoption("--api-report", metavar="FILE.html", default=None,
                     help="write a Playwright-style HTML report of the tests and the HTTP calls they made")


def pytest_configure(config):
    path = config.getoption("--api-report", default=None)
    if not path or hasattr(config, "workerinput"):
        return
    _state.update(on=True, path=Path(path).resolve(), started=time.time())
    _patch_httpx()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    if not _state["on"]:
        return
    _state["calls"] = []
    if item.nodeid not in _state["tests"]:
        _state["order"].append(item.nodeid)
        file, _, name = item.nodeid.partition("::")
        _state["tests"][item.nodeid] = {"id": item.nodeid, "file": file.replace("\\", "/"), "name": name,
                                        "line": (item.location[1] or 0) + 1, "doc": (getattr(item.obj, "__doc__", None) or "").strip()[:400] if hasattr(item, "obj") else "",
                                        "markers": sorted({m.name for m in item.iter_markers()} - {"parametrize", "usefixtures"}),
                                        "outcome": "passed", "duration": 0.0, "error": None, "skip": None,
                                        "out": "", "calls": []}


def pytest_runtest_logreport(report):
    if not _state["on"]:
        return
    t = _state["tests"].get(report.nodeid)
    if t is None:                           # skipped at collection (e.g. the portal mode): still listed
        file, _, name = report.nodeid.partition("::")
        t = _state["tests"][report.nodeid] = {"id": report.nodeid, "file": file.replace("\\", "/"), "name": name,
                                              "line": (report.location[1] or 0) + 1, "doc": "", "markers": [],
                                              "outcome": "passed", "duration": 0.0, "error": None, "skip": None,
                                              "out": "", "calls": []}
        _state["order"].append(report.nodeid)
    t["duration"] += report.duration
    if report.failed:
        t["outcome"] = "failed"
        where = "" if report.when == "call" else f"[{report.when}] "
        t["error"] = (t["error"] + "\n\n" if t["error"] else "") + where + str(report.longrepr)
    elif report.skipped and t["outcome"] != "failed":
        t["outcome"] = "skipped"
        lr = report.longrepr
        t["skip"] = lr[2] if isinstance(lr, tuple) and len(lr) == 3 else str(lr)
    out = "".join(f"--- {name} ---\n{text}\n" for name, text in report.sections if text.strip())
    if out:
        t["out"] = (t["out"] + out)[-8000:]
    if report.when == "teardown":
        calls = _state["calls"] or []
        _state["calls"] = None
        if t["outcome"] != "failed":        # keep bodies only where they help: failures and 4xx / 5xx
            for c in calls:
                if c["status"] is not None and c["status"] < 400 and not c["error"]:
                    c["req"] = c["res"] = None
        t["calls"] = calls


def pytest_sessionfinish(session, exitstatus):
    if not _state["on"]:
        return
    tests = [_state["tests"][i] for i in _state["order"]]
    meta = {"title": "API test report", "when": datetime.now().strftime("%d %b %Y, %H:%M"),
            "seconds": round(time.time() - _state["started"], 1),
            "target": os.environ.get("HR_API_URL", "in-process"),
            "args": " ".join(session.config.invocation_params.args)}
    path = _state["path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(meta, tests), encoding="utf-8")
    tr = session.config.pluginmanager.get_plugin("terminalreporter")
    if tr:
        tr.write_line(f"API report: {path}")


# ───────────────────────────────────────────────────────────── the page

def render(meta: dict, tests: list[dict]) -> str:
    data = json.dumps({"meta": meta, "tests": tests}, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.replace("__TITLE__", html.escape(meta["title"])).replace("__DATA__", data)


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--bg:#f6f8fa;--card:#fff;--text:#1f2328;--muted:#656d76;--line:#d0d7de;--hover:#f3f4f6;
--pass:#1a7f37;--passbg:#dafbe1;--fail:#cf222e;--failbg:#ffebe9;--skip:#9a6700;--skipbg:#fff8c5;--code:#f6f8fa;--accent:#0969da}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--card:#161b22;--text:#e6edf3;--muted:#8d96a0;--line:#30363d;--hover:#1f242c;
--pass:#3fb950;--passbg:#12261e;--fail:#f85149;--failbg:#2d1214;--skip:#d29922;--skipbg:#272115;--code:#0d1117;--accent:#4493f8}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 -apple-system,Segoe UI,Roboto,sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding:12px 16px}
.top{display:flex;flex-wrap:wrap;gap:10px;align-items:center;max-width:1100px;margin:0 auto}
h1{font-size:16px;margin:0 12px 0 0}.meta{color:var(--muted);font-size:12px;max-width:1100px;margin:6px auto 0}
.chip{border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:999px;padding:3px 10px;cursor:pointer;font:inherit;font-size:13px}
.chip b{font-weight:600}.chip.on{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent) inset}
.chip.p b{color:var(--pass)}.chip.f b{color:var(--fail)}.chip.s b{color:var(--skip)}
#q{flex:1;min-width:180px;border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:6px;padding:5px 10px;font:inherit}
main{max-width:1100px;margin:14px auto;padding:0 16px 40px}
.file{background:var(--card);border:1px solid var(--line);border-radius:8px;margin-bottom:10px;overflow:hidden}
.fh{display:flex;align-items:center;gap:8px;padding:8px 12px;cursor:pointer;font-weight:600;border-bottom:1px solid var(--line)}
.fh .n{margin-left:auto;font-weight:400;color:var(--muted);font-size:12px}.file.closed .fh{border-bottom:0}.file.closed .rows{display:none}
.row{display:flex;align-items:center;gap:8px;padding:6px 12px;cursor:pointer;border-top:1px solid var(--line)}
.row:first-child{border-top:0}.row:hover{background:var(--hover)}.row .t{flex:1;min-width:0;overflow-wrap:anywhere}
.row .d,.row .c{color:var(--muted);font-size:12px;white-space:nowrap}
.ic{width:16px;text-align:center;font-weight:700}.ic.passed{color:var(--pass)}.ic.failed{color:var(--fail)}.ic.skipped{color:var(--skip)}
.det{padding:10px 12px 14px 36px;border-top:1px dashed var(--line);display:none}.det.open{display:block}
.k{color:var(--muted);font-size:12px;margin:10px 0 4px;text-transform:uppercase;letter-spacing:.04em}
pre{margin:0;background:var(--code);border:1px solid var(--line);border-radius:6px;padding:8px 10px;overflow:auto;max-height:420px;font:12px/1.45 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
pre.err{border-color:var(--fail);background:var(--failbg)}
table{width:100%;border-collapse:collapse;font-size:12px}td{padding:4px 6px;border-top:1px solid var(--line);vertical-align:top}
td.u{font-family:ui-monospace,Consolas,monospace;overflow-wrap:anywhere}tr.call{cursor:pointer}tr.call:hover{background:var(--hover)}
.m{font-weight:700;font-family:ui-monospace,Consolas,monospace}.st{font-weight:700;border-radius:4px;padding:0 5px}
.s2{color:var(--pass);background:var(--passbg)}.s3{color:var(--accent)}.s4{color:var(--skip);background:var(--skipbg)}.s5,.sx{color:var(--fail);background:var(--failbg)}
.tag{font-size:11px;border:1px solid var(--line);border-radius:4px;padding:0 5px;color:var(--muted);margin-left:4px}
.empty{color:var(--muted);text-align:center;padding:40px}.bodies{display:none}.bodies.open{display:table-row}
@media (max-width:600px){.row .c{display:none}.det{padding-left:12px}}
</style></head><body>
<header><div class="top"><h1>__TITLE__</h1>
<button class="chip on" data-f="all">All <b id="nAll"></b></button>
<button class="chip p" data-f="passed">Passed <b id="nPassed"></b></button>
<button class="chip f" data-f="failed">Failed <b id="nFailed"></b></button>
<button class="chip s" data-f="skipped">Skipped <b id="nSkipped"></b></button>
<input id="q" type="search" placeholder="Search tests, files, URLs (e.g. /api/devices or 500)" aria-label="Search"></div>
<div class="meta" id="meta"></div></header>
<main id="list"></main>
<script type="application/json" id="data">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent)
const T = D.tests, $ = (s, r = document) => r.querySelector(s)
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e }
const ICON = { passed: '✓', failed: '✘', skipped: '–' }
const human = (n) => n.split('::').map((p) => p.replace(/^Test(?=[A-Z])/, '').replace(/^test_/, '')
  .replace(/([a-z])([A-Z])/g, '$1 $2')).join(' › ').replace(/\[(.*)\]$/, ' [$1]').replace(/_/g, ' ')
const dur = (s) => s < 1 ? `${Math.round(s * 1000)} ms` : `${s.toFixed(1)} s`
let filter = 'all', query = ''
const count = (o) => T.filter((t) => o === 'all' || t.outcome === o).length
$('#nAll').textContent = count('all'); $('#nPassed').textContent = count('passed')
$('#nFailed').textContent = count('failed'); $('#nSkipped').textContent = count('skipped')
$('#meta').textContent = `${D.meta.when} · ${dur(D.meta.seconds)} · against ${D.meta.target} · ${T.reduce((a, t) => a + t.calls.length, 0)} HTTP calls · pytest ${D.meta.args}`

function hay(t) { return (t.file + ' ' + t.name + ' ' + human(t.name) + ' ' + t.calls.map((c) => c.method + ' ' + c.url + ' ' + c.status).join(' ')).toLowerCase() }
T.forEach((t) => { t._hay = hay(t) })

function details(t) {
  const d = el('div', 'det')
  if (t.doc) { d.append(el('div', 'k', 'About')); d.append(el('div', null, t.doc)) }
  d.append(el('div', 'k', 'Where')); d.append(el('div', null, `${t.file}:${t.line}` + (t.markers.length ? '  ·  ' + t.markers.join(', ') : '')))
  if (t.error) { d.append(el('div', 'k', 'Error')); d.append(el('pre', 'err', t.error)) }
  if (t.skip) { d.append(el('div', 'k', 'Skipped because')); d.append(el('pre', null, t.skip)) }
  d.append(el('div', 'k', `HTTP calls (${t.calls.length})`))
  if (!t.calls.length) d.append(el('div', null, 'None'))
  else {
    const tb = el('table')
    t.calls.forEach((c, i) => {
      const tr = el('tr', 'call')
      tr.append(el('td', null, String(i + 1)))
      const m = el('td'); m.append(el('span', 'm', c.method)); tr.append(m)
      tr.append(el('td', 'u', c.url))
      const s = el('td'); const cls = c.status ? 's' + String(c.status)[0] : 'sx'
      s.append(el('span', 'st ' + cls, c.status ?? 'error')); tr.append(s)
      tr.append(el('td', null, `${c.ms} ms`))
      tb.append(tr)
      if (c.req || c.res || c.error) {
        const br = el('tr', 'bodies'), td = el('td'); td.colSpan = 5
        if (c.error) { td.append(el('div', 'k', 'Connection error')); td.append(el('pre', 'err', c.error)) }
        if (c.req) { td.append(el('div', 'k', 'Request body')); td.append(el('pre', null, c.req)) }
        if (c.res) { td.append(el('div', 'k', 'Response body')); td.append(el('pre', c.status >= 400 ? 'err' : null, c.res)) }
        br.append(td); tb.append(br)
        tr.title = 'Show the bodies'
        tr.onclick = () => br.classList.toggle('open')
        if ((c.status >= 400 || c.error) && t.outcome === 'failed') br.classList.add('open')
      }
    })
    d.append(tb)
  }
  if (t.out) { d.append(el('div', 'k', 'Output')); d.append(el('pre', null, t.out)) }
  return d
}

function draw() {
  const list = $('#list'); list.textContent = ''
  const files = new Map()
  T.filter((t) => (filter === 'all' || t.outcome === filter) && (!query || t._hay.includes(query)))
   .forEach((t) => { if (!files.has(t.file)) files.set(t.file, []); files.get(t.file).push(t) })
  if (!files.size) { list.append(el('div', 'empty', 'No tests match.')); return }
  const sorted = [...files.entries()].sort((a, b) => (b[1].some((t) => t.outcome === 'failed') - a[1].some((t) => t.outcome === 'failed')))
  for (const [file, tests] of sorted) {
    const box = el('section', 'file'), head = el('div', 'fh')
    const bad = tests.filter((t) => t.outcome === 'failed').length
    head.append(el('span', 'ic ' + (bad ? 'failed' : 'passed'), bad ? ICON.failed : ICON.passed), el('span', null, file))
    head.append(el('span', 'n', `${tests.length} test${tests.length > 1 ? 's' : ''}${bad ? ' · ' + bad + ' failed' : ''} · ${dur(tests.reduce((a, t) => a + t.duration, 0))}`))
    head.onclick = () => box.classList.toggle('closed')
    const rows = el('div', 'rows')
    for (const t of tests) {
      const r = el('div', 'row')
      r.append(el('span', 'ic ' + t.outcome, ICON[t.outcome]), el('span', 't', human(t.name)))
      if (t.calls.some((c) => c.status >= 500 || c.error)) r.append(el('span', 'tag', '5xx'))
      r.append(el('span', 'c', `${t.calls.length} call${t.calls.length === 1 ? '' : 's'}`), el('span', 'd', dur(t.duration)))
      const d = details(t)
      r.onclick = () => d.classList.toggle('open')
      if (t.outcome === 'failed') d.classList.add('open')
      rows.append(r, d)
    }
    box.append(head, rows); list.append(box)
  }
}
document.querySelectorAll('.chip').forEach((b) => b.onclick = () => {
  filter = b.dataset.f; document.querySelectorAll('.chip').forEach((x) => x.classList.toggle('on', x === b)); draw()
})
$('#q').oninput = (e) => { query = e.target.value.trim().toLowerCase(); draw() }
if (count('failed')) $('.chip.f').click(); else draw()
</script></body></html>
"""
