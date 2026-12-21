"""51: the app map's route and its MCP tool, on the real map (the service itself: test_app_map.py)."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai import agent
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.mcp import app_tools
from app.mcp.policy import policy_of
from app.routers import app_pages
from test_ai_agent import FakeBox, ScriptedModel, events, kinds, no_real_embeddings  # noqa: F401
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

SHOWN = {"path", "label", "where", "what"}


def client_for(db, user):  # noqa: F811
    app = FastAPI()
    app.include_router(app_pages.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def test_the_route_lists_my_pages_and_finds_them_by_words(db):  # noqa: F811
    hr = client_for(db, make_employee(db, "HR", role="admin"))
    every = hr.get("/api/app/pages").json()["items"]
    paths = {p["path"] for p in every}
    assert {"/hr-policies", "/leaves", "/employees", "/audit-logs"} <= paths
    assert all(set(p) == SHOWN and p["label"] and p["where"] for p in every)

    found = hr.get("/api/app/pages", params={"q": "I need help with updating the leave policy", "limit": 3}).json()["items"]
    assert found[0]["path"] == "/hr-policies" and found[0]["label"] == "HR Policies"
    assert set(found[0]) == SHOWN | {"task"} and set(found[0]["task"]) == {"do", "how"}
    assert len(found) <= 3
    assert hr.get("/api/app/pages", params={"q": "hello"}).json() == {"items": []}
    assert hr.get("/api/app/pages", params={"q": "  "}).json()["items"] == every
    assert hr.get("/api/app/pages", params={"limit": 0}).status_code == 422
    assert hr.get("/api/app/pages", params={"q": "x" * 301}).status_code == 422


def test_an_employee_gets_only_their_own_pages(db):  # noqa: F811
    worker = client_for(db, make_employee(db, "Sahil"))
    paths = {p["path"] for p in worker.get("/api/app/pages").json()["items"]}
    assert "/leaves" in paths and "/hr-policies" in paths
    assert not paths & {"/employees", "/audit-logs"}
    assert "/llm-query" in paths                    # plan G: the assistant is everyone's while HR keeps it so
    from app.services import ai_chat
    ai_chat.save_features(db, everyone=False)
    assert "/llm-query" not in {p["path"] for p in worker.get("/api/app/pages").json()["items"]}
    found = worker.get("/api/app/pages", params={"q": "audit logs kahan hai"}).json()["items"]
    assert "/audit-logs" not in {p["path"] for p in found}


def test_the_tool_asks_the_route_with_the_callers_token(monkeypatch):
    seen = []

    async def pages(token, params):
        seen.append((token, params))
        return {"items": [{"path": "/leaves", "label": "Leaves", "where": "My Work", "what": "Apply for leave"}]}
    monkeypatch.setattr(app_tools.client, "app_pages", pages)
    monkeypatch.setattr(app_tools, "_get_access_token", lambda ctx: "tok")
    out = asyncio.run(app_tools.search_app_pages("apply for leave", None, 50))
    assert seen == [("tok", {"q": "apply for leave", "limit": 20})]
    assert out["status"] == "SUCCESS" and out["data"][0]["path"] == "/leaves" and out["message"] == "1 page(s)"

    async def nothing(token, params):
        return {"items": []}
    monkeypatch.setattr(app_tools.client, "app_pages", nothing)
    out = asyncio.run(app_tools.search_app_pages("xyz", None))
    assert out["data"] == [] and "do not name one" in out["message"]


def test_the_tool_is_a_read_that_everyone_gets():
    assert policy_of("search_app_pages") == "read"
    assert "search_app_pages" in agent.EMPLOYEE_TOOLS


def test_a_question_gets_the_real_page_and_the_answer_links_it(db):  # noqa: F811
    """The user's case: "updating the leave policy" must end on HR Policies, never on a made-up section."""
    hr = make_employee(db, "HR", role="admin")
    model = ScriptedModel([{"text": "Open **HR Policies** and press Edit on the leave policy."}])
    evs = events(agent.stream("I need help with updating the leave policy", db, hr, [], "tok", toolbox=FakeBox(), llm=model))
    system = model.seen[0]["messages"][0]["content"]
    assert "- HR Policies (menu: Manage › Workplace):" in system and "To change or update a policy:" in system
    assert "never make up a page" in system
    assert kinds(evs)[-2:] == ["links", "done"]
    # the link carries the menu place the model was given (the Manage one for this task)
    assert evs[-2]["pages"] == [{"path": "/hr-policies", "label": "HR Policies", "where": "Manage › Workplace"}]
