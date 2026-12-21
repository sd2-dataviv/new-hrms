"""Roadmap 51 (AI Assistant): the app map, so the assistant says where a page really is.

pages_for: what a person can open (employee, manager, HR; a module off; a person who left). find: the page and the
task that fit a question, in English or Hinglish, never a page or a step the person does not have. mentioned: the
pages an answer names. The menu rule is the real one: replayed against Sidebar.jsx by the generator (needs node).

    pytest tests/test_app_map.py -v
"""
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from app.core.permissions import permissions_for_user
from app.models.discipline import DisciplineCase, DisciplineEvent
from app.services import app_map, cloud_plan, company_kind
from test_company_kind_50e import company
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
SCRIPT = Path(__file__).resolve().parents[2] / "frontend" / "scripts" / "build-app-map.mjs"
PUBLIC = {"path", "label", "where", "what", "tasks", "words"}
POLICY = "where do I update the leave policy"


@pytest.fixture(autouse=True)
def fresh():
    cloud_plan.forget()
    company_kind.forget()
    yield
    cloud_plan.forget()
    company_kind.forget()


@pytest.fixture
def hr(db):  # noqa: F811
    return make_employee(db, "Hema", role="admin")


@pytest.fixture
def boss(db):  # noqa: F811
    return make_employee(db, "Mohan", role="manager")


@pytest.fixture
def emp(db, boss):  # noqa: F811
    return make_employee(db, "Esha", manager=boss)


def paths(rows) -> set:
    return {r["path"] for r in rows}


def page(rows, path) -> dict:
    return next(r for r in rows if r["path"] == path)


def does(p) -> list:
    return [t["do"] for t in p["tasks"]]


def best(db, user, text) -> tuple:  # noqa: F811
    """(path, where, the task's `do` or None) of the first page found."""
    row = app_map.find(db, user, text)[0]
    return row["path"], row["where"], (row["task"] or {}).get("do")


def named(pages, answer, **kw) -> list:
    return [p["path"] for p in app_map.mentioned(pages, answer, **kw)]


def read(name) -> dict:
    return json.loads((app_map._DIR / name).read_text(encoding="utf-8"))


# ─────────────────────────────────────────────────────────────── pages_for

def test_an_employee_gets_their_own_pages_and_plain_places(db, emp):  # noqa: F811
    pages = app_map.pages_for(db, emp)
    assert {"/leaves", "/payroll", "/hr-policies", "/help", "/my-profile", "/my-exit"} <= paths(pages)
    assert not paths(pages) & {"/employees", "/timesheets", "/audit-logs", "/workflow?tab=stand-in"}
    assert len(paths(pages)) == len(pages)
    assert all(set(p) == PUBLIC and p["label"] and p["what"] and p["words"] for p in pages)
    # no "My Space" / "Manage" on their screen: the group's name alone
    assert page(pages, "/hr-policies")["where"] == "Company"
    assert page(pages, "/leaves")["where"] == "My Work"
    assert page(pages, "/my-profile")["where"] == "Profile Menu"
    assert not any(app_map.SEP in p["where"] for p in pages)
    assert does(page(pages, "/hr-policies")) == ["Read and accept a company policy"]


def test_a_manager_gets_the_team_pages_and_both_spaces(db, boss, emp):  # noqa: F811
    pages, theirs = app_map.pages_for(db, boss), app_map.pages_for(db, emp)
    assert paths(theirs) < paths(pages)
    assert not paths(pages) & {"/employees", "/organisation", "/audit-logs"}
    assert page(pages, "/timesheets")["where"] == "Manage › Time & Attendance"
    assert page(pages, "/leaves")["where"] == "My Space › My Work"
    assert page(pages, "/workflow?tab=stand-in")["where"] == "Profile Menu"
    approve = "Approve or reject a leave request"
    assert approve in does(page(pages, "/leaves")) and approve not in does(page(theirs, "/leaves"))


def test_hr_gets_the_manage_pages(db, hr, boss):  # noqa: F811
    pages = app_map.pages_for(db, hr)
    assert paths(app_map.pages_for(db, boss)) < paths(pages)
    assert page(pages, "/employees")["where"] == "Manage › People"
    assert page(pages, "/factory")["where"] == "Manage › Home"
    # in both spaces: the My Space place here, the Manage place from find() with a task that needs the rights
    assert page(pages, "/hr-policies")["where"] == "My Space › Company"
    assert does(page(pages, "/hr-policies")) == ["Add a new policy", "Change or update a policy"]
    assert not paths(pages) & {"/my-cases", "/billing"}            # no case; not a cloud account


def test_both_adds_the_manage_place(db, hr, emp):  # noqa: F811
    pages = app_map.pages_for(db, hr, both=True)
    assert all(set(p) == PUBLIC | {"manage"} for p in pages)
    payroll = page(pages, "/payroll")
    assert (payroll["where"], payroll["manage"]) == ("My Space › My Pay & Papers", "Manage › Pay & Compliance")
    assert page(pages, "/employees")["manage"] == "Manage › People"            # a Manage page: its `where` again
    assert page(pages, "/my-documents")["manage"] is None and page(pages, "/my-profile")["manage"] is None
    # an employee has no Manage space
    theirs = app_map.pages_for(db, emp, both=True)
    assert page(theirs, "/payroll")["manage"] is None and not any(p["manage"] for p in theirs)


def test_the_ai_rule_follows_who_may_use_the_assistant(db, emp, monkeypatch):  # noqa: F811
    from app.services import ai_chat
    for may in (True, False):
        monkeypatch.setattr(ai_chat, "allowed", lambda db, user, may=may: may)
        assert app_map.WHEN["ai"](db, emp) is may


def test_my_cases_shows_only_to_a_person_with_a_case(db, emp):  # noqa: F811
    assert "/my-cases" not in paths(app_map.pages_for(db, emp))
    case = DisciplineCase(number="DC-2026-0001", employee_id=emp.id, category="conduct",
                          incident_date=date(2026, 12, 1), description="Left the line without a word")
    case.events.append(DisciplineEvent(kind="show_cause"))
    db.add(case)
    db.commit()
    assert "/my-cases" in paths(app_map.pages_for(db, emp))


def test_a_module_the_company_switched_off_hides_its_pages(db, hr, emp):  # noqa: F811
    goals = {"/okrs", "/feedback", "/one-on-ones"}
    assert goals | {"/gate"} <= paths(app_map.pages_for(db, emp))
    assert best(db, emp, "goal set karna hai")[0] == "/okrs"
    company(db, "Acme", kind="office", off=["gate", "goals"], default=True)
    company_kind.forget()
    mine = paths(app_map.pages_for(db, emp))
    assert not mine & (goals | {"/gate"}) and "/leaves" in mine
    assert "/okrs" not in paths(app_map.find(db, emp, "goal set karna hai"))
    assert not paths(app_map.pages_for(db, hr)) & (goals | {"/gate", "/gate/desk"})


def test_a_module_the_plan_leaves_out_counts_on_the_cloud_only(db, hr, monkeypatch):  # noqa: F811
    plan = {"cloud": True, "modules_off": ["ai", "payroll"], "company_off": []}
    monkeypatch.setattr(app_map, "_plan", lambda db, user: plan)
    cloud = paths(app_map.pages_for(db, hr))
    assert not cloud & {"/llm-query", "/payroll", "/pay-grades"} and "/billing" in cloud
    assert "/payroll" not in paths(app_map.find(db, hr, "run payroll"))
    plan["cloud"] = False
    assert {"/llm-query", "/payroll", "/pay-grades"} <= paths(app_map.pages_for(db, hr))


def test_a_person_who_left_has_no_pages(db, emp):  # noqa: F811
    emp.is_active = False
    db.commit()
    assert app_map.pages_for(db, emp) == []
    assert app_map.find(db, emp, "my payslip") == []


def test_a_task_is_only_for_the_people_who_can_do_it(db, hr, boss, emp):  # noqa: F811
    for user in (hr, boss, emp):
        for p in app_map.pages_for(db, user):
            assert all(set(t) == {"do", "how"} for t in p["tasks"]), p["path"]     # "needs" / "without" stay inside
    assert does(page(app_map.pages_for(db, emp), "/payroll")) == ["See or download my payslip",
                                                                 "Ask for a salary advance"]
    # pay HR has the run screen on that page, not their own payslips
    assert does(page(app_map.pages_for(db, hr), "/payroll")) == ["Run the monthly payroll"]


# ─────────────────────────────────────────────────────────────── find

def test_hr_is_sent_to_hr_policies_to_update_the_leave_policy(db, hr, boss, emp):  # noqa: F811
    row = app_map.find(db, hr, POLICY)[0]
    assert (row["path"], row["label"], row["where"]) == ("/hr-policies", "HR Policies", "Manage › Workplace")
    assert row["task"]["do"] == "Change or update a policy" and "'Save Changes'" in row["task"]["how"]
    assert set(row) == PUBLIC | {"score", "task"} and set(row["task"]) == {"do", "how"} and row["score"] > 0
    assert best(db, hr, "policy kahan badle") == ("/hr-policies", "Manage › Workplace", "Change or update a policy")
    # the others read it under Company, and get no step they cannot do
    assert best(db, boss, POLICY) == ("/hr-policies", "My Space › Company", None)
    assert best(db, emp, POLICY) == ("/hr-policies", "Company", None)


def test_my_payslip(db, hr, emp):  # noqa: F811
    for text in ("my payslip", "where is my salary slip", "pay slip download", "Payslip kahan milegi?"):
        assert best(db, emp, text) == ("/payroll", "My Pay & Papers", "See or download my payslip"), text
    assert best(db, hr, "my payslip") == ("/payroll", "My Space › My Pay & Papers", None)


@pytest.mark.parametrize("text, path, do", [
    ("chhutti kaise apply karu", "/leaves", "Apply for leave"),
    ("Chutti leni hai", "/leaves", "Apply for leave"),
    ("छुट्टी कैसे लें", "/leaves", None),
    ("company ke niyam kahan hai", "/hr-policies", None),
    ("tankhwah kab aayegi", "/payroll", None),
    ("hazri kaise lagaye", "/punch", None),
    ("kharcha claim kaise dale", "/expenses", "Claim an expense (reimbursement)"),
    ("shikayat kahan kare", "/help", None),
    ("naukri chhodna hai", "/my-exit", None),
])
def test_hinglish(db, emp, text, path, do):  # noqa: F811
    found = best(db, emp, text)
    assert (found[0], found[2]) == (path, do)


@pytest.mark.parametrize("text", ["hi", "Hello!", "thanks", "thank you", "Thanks for the help", "good morning", "ok",
                                  "kaise ho", "how are you", "what can you do", "", "   ", "update", "how do I add it"])
def test_small_talk_or_a_bare_action_finds_nothing(db, hr, text):  # noqa: F811
    assert app_map.find(db, hr, text) == []


def test_only_pages_and_steps_the_person_has(db, hr, emp):  # noqa: F811
    assert best(db, hr, "how do I add a new employee") == ("/employees", "Manage › People", "Add a new employee")
    mine = app_map.pages_for(db, emp)
    for text in ("how do I add a new employee", "run payroll", "approve leave", "add a camera", POLICY):
        for row in app_map.find(db, emp, text):
            assert row["path"] in paths(mine), text
            assert row["task"] is None or row["task"] in page(mine, row["path"])["tasks"], text
    assert app_map.find(db, emp, "audit log") == []
    assert best(db, emp, "run payroll") == ("/payroll", "My Pay & Papers", None)


def test_the_manage_place_comes_with_a_task_that_needs_the_rights(db, boss):  # noqa: F811
    approve = ("/leaves", "Manage › Time & Attendance", "Approve or reject a leave request")
    assert best(db, boss, "where do I approve leave") == approve
    assert best(db, boss, "team ki chhutti kaise approve kare") == approve
    assert best(db, boss, "chhutti kaise apply karu") == ("/leaves", "My Space › My Work", "Apply for leave")


def test_best_first_up_to_the_limit(db, hr):  # noqa: F811
    rows = app_map.find(db, hr, "offer letter kahan se banaye")
    assert rows[0]["path"] == "/documents" and 1 < len(rows) <= 4
    assert [r["score"] for r in rows] == sorted((r["score"] for r in rows), reverse=True)
    assert [r["path"] for r in app_map.find(db, hr, "offer letter kahan se banaye", limit=1)] == ["/documents"]
    assert app_map.find(db, hr, "offer letter kahan se banaye", limit=0) == []
    # the same score: the page whose label is written comes first
    assert app_map.find(db, hr, "Reports")[0]["path"] == "/reports"
    assert app_map.find(db, hr, "check documents")[0]["path"] == "/documents/check"


def test_a_label_finds_its_page(db, hr):  # noqa: F811
    for p in app_map.pages_for(db, hr):
        assert p["path"] in paths(app_map.find(db, hr, p["label"])), p["label"]


# ─────────────────────────────────────────────────────────────── mentioned

def test_mentioned_finds_a_label_in_any_letter_case(db, hr):  # noqa: F811
    pages = app_map.pages_for(db, hr)
    assert app_map.mentioned(pages, "You can read them on the hr policies page.") == [
        {"path": "/hr-policies", "label": "HR Policies", "where": "My Space › Company"}]
    assert named(pages, "Open Jobs and Referrals, then My Documents.") == ["/jobs", "/my-documents"]
    assert named(pages, "Use Report Builder or Performance Reviews.") == ["/report-builder", "/reviews"]
    assert named(pages, "Go to the Policy Management section.") == []          # no such page
    assert named(pages, "") == [] and named([], "Open Leaves.") == []


def test_a_one_word_label_counts_only_as_a_name(db, hr):  # noqa: F811
    pages = app_map.pages_for(db, hr)
    assert named(pages, "Go to Leaves and press 'Apply for Leave'.") == ["/leaves"]
    assert named(pages, "Open **Payroll**, then the Reports tab.") == ["/payroll"]
    assert named(pages, "- Payroll\n- Expenses: your claims") == ["/payroll", "/expenses"]
    assert named(pages, "Report Builder has the Reports Library.") == ["/report-builder"]
    for plain in ("Leaves are approved by your manager.", "You have 3 leaves left and the payroll is not run yet.",
                  "I can help with that.", "Attendance Report is a tab there."):
        assert named(pages, plain) == [], plain
    home = [{"path": "/home", "label": "Home", "where": "My Space"}]
    assert named(home, "You can work from home on Friday. Home is where the heart is.") == []
    assert named(home, "Then open Home.") == ["/home"]


def test_mentioned_reads_a_path(db, hr):  # noqa: F811
    pages = app_map.pages_for(db, hr)
    assert named(pages, "It is at /hr-policies, and leave is at /leaves.") == ["/hr-policies", "/leaves"]
    assert named(pages, "Go to /gate/desk for the desk.") == ["/gate/desk"]
    assert named(pages, "Open /workflow?tab=stand-in to set it.") == ["/workflow?tab=stand-in"]
    assert named(pages, "See https://example.test/leaves-old and /leavesx.") == []


def test_a_menu_place_is_not_a_page(db, hr):  # noqa: F811
    pages = app_map.pages_for(db, hr)
    assert named(pages, "See Manage › Performance & Learning for the list.") == []
    assert named(pages, "Time & Attendance is a group of the menu.") == []
    assert named(pages, "Open HR Policies (Manage › Workplace) and press 'Edit'.") == ["/hr-policies"]
    assert named(pages, "Open Shifts (Manage > Time & Attendance).") == ["/shifts"]


def test_in_the_order_of_the_answer_each_once_up_to_the_limit(db, hr):  # noqa: F811
    pages = app_map.pages_for(db, hr)
    answer = "Open Payroll, then Leaves. In Payroll again, see Expenses and Attendance."
    assert named(pages, answer) == ["/payroll", "/leaves", "/expenses"]
    assert named(pages, answer, limit=1) == ["/payroll"]
    assert named(pages, answer, limit=9) == ["/payroll", "/leaves", "/expenses", "/attendance"]
    assert named(pages, answer, limit=0) == []


def test_the_first_page_given_counts_so_find_goes_first(db, hr):  # noqa: F811
    pages = app_map.find(db, hr, POLICY) + app_map.pages_for(db, hr)
    assert app_map.mentioned(pages, "Open HR Policies and press the pencil.") == [
        {"path": "/hr-policies", "label": "HR Policies", "where": "Manage › Workplace"}]


# ─────────────────────────────────────────────────────────────── the two files

def test_every_page_has_a_note_that_can_be_used(db, hr):  # noqa: F811
    menu, notes = read("app_map.json"), read("app_notes.json")["pages"]
    assert set(notes) == {p["path"] for p in menu["pages"]}
    assert set(menu["when"]) <= set(app_map.WHEN)
    held = set(permissions_for_user(hr))
    for path, note in notes.items():
        assert 0 < len(note["what"]) <= 120 and note["words"], path
        assert len(note.get("tasks", [])) <= 3, path
        for w in note["words"]:
            assert set(app_map._keys(w)) - app_map._ACTIONS, (path, w)         # it can find the page
        for t in note.get("tasks", []):
            assert t["do"] and t["how"] and set(t) <= {"do", "how", "needs", "without"}, (path, t)
            assert {t.get("needs"), t.get("without")} - {None} <= held, (path, t)


def node(*args) -> subprocess.CompletedProcess:
    if not shutil.which("node") or not SCRIPT.exists():
        pytest.skip("needs node and frontend/scripts/build-app-map.mjs")
    return subprocess.run(["node", str(SCRIPT), *args], cwd=SCRIPT.parent.parent, capture_output=True, text=True,
                          encoding="utf-8", timeout=120)


def test_the_map_is_the_menu_of_today():
    done = node("--check")
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_menu_rule_is_the_one_of_the_sidebar():
    done = node("--cases")
    assert done.returncode == 0, done.stderr
    cases = json.loads(done.stdout)
    assert len(cases) > 20
    for c in cases:
        assert app_map._menu(set(c["perms"]), c.get("plan"), c.get("shown")) == c["menu"], c["name"]
