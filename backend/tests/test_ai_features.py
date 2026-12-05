"""AI features end to end: the streaming assistant, reviews, and the plumbing
that previously broke them.

Tests marked `llm` call the real AI model through the running backend: the
Ollama server and model chosen on the AI settings window (services/ai_model;
the e2e stack starts from OLLAMA_URL). They are slower; skip them with
-m "not llm" only when the AI server is unreachable.
"""

import json

import pytest

from conftest import auth

# Phrases the backend emits when the model call itself failed. Any of these in
# a streamed answer means the AI is broken even though HTTP said 200.
FAILURE_MARKERS = ("AI service error", "AI server", "AI model", "❌", "Can't reach")


def stream_events(client, token, question, history=None):
    """POST to the SSE endpoint and return (response, parsed events)."""
    with client.stream(
        "POST",
        "/api/llm/query/stream",
        headers=auth(token),
        json={"question": question, "history": history or []},
        timeout=120.0,
    ) as r:
        events = []
        if r.status_code == 200:
            for line in r.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
        else:
            r.read()
        return r, events


def answer_text(events):
    return "".join(e["text"] for e in events if e["type"] == "text")


# ── Plumbing (no model call) ─────────────────────────────────────────────────

class TestCors:
    """The frontend calls the backend on whatever host served the page, so any
    private-LAN origin must be allowed — not one hard-coded IP."""

    @pytest.mark.parametrize("origin", [
        "http://localhost:5175",
        "http://192.168.0.162:5175",
        "http://10.0.0.5:5173",
    ])
    def test_lan_origins_allowed(self, client, origin):
        r = client.options("/api/auth/login", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
        })
        assert r.status_code == 200
        assert r.headers.get("access-control-allow-origin") == origin

    def test_public_origin_rejected(self, client):
        r = client.options("/api/auth/login", headers={
            "Origin": "https://evil.example.com", "Access-Control-Request-Method": "POST",
        })
        assert r.headers.get("access-control-allow-origin") is None


class TestAssistantGuards:
    def test_requires_login(self, client):
        r = client.post("/api/llm/query/stream", json={"question": "hi", "history": []})
        assert r.status_code == 401

    def test_rejects_empty_question(self, client, admin_token):
        r = client.post("/api/llm/query/stream", headers=auth(admin_token),
                        json={"question": "   ", "history": []})
        assert r.status_code == 400


class TestReviewGuards:
    def test_employee_cannot_review_someone_else(self, client, bob_token, alice_id):
        r = client.post("/api/reviews/generate", headers=auth(bob_token), json={
            "employee_id": alice_id, "review_period": "Q1", "year": 2026, "tone": "neutral",
        })
        assert r.status_code == 403

    def test_invalid_tone_rejected(self, client, admin_token, alice_id):
        r = client.post("/api/reviews/generate", headers=auth(admin_token), json={
            "employee_id": alice_id, "review_period": "Q1", "year": 2026, "tone": "angry",
        })
        assert r.status_code == 400

    def test_invalid_period_rejected(self, client, admin_token, alice_id):
        r = client.post("/api/reviews/generate", headers=auth(admin_token), json={
            "employee_id": alice_id, "review_period": "Q5", "year": 2026, "tone": "neutral",
        })
        assert r.status_code == 400


# ── Live model ───────────────────────────────────────────────────────────────

@pytest.mark.llm
class TestAssistantStreaming:
    def test_streams_an_answer(self, client, admin_token):
        r, events = stream_events(client, admin_token, "Reply with one short friendly sentence.")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")

        text = answer_text(events)
        assert text.strip(), f"no answer text; events={events[:5]}"
        assert not any(m in text for m in FAILURE_MARKERS), text
        assert events[-1]["type"] == "done"

    def test_answer_arrives_incrementally(self, client, admin_token):
        """Real streaming means many small text events, not one final blob."""
        _, events = stream_events(client, admin_token,
                                  "List five common HR metrics, one line each.")
        text_events = [e for e in events if e["type"] == "text"]
        assert len(text_events) > 5, f"only {len(text_events)} text events"

    def test_uses_tools_on_real_data(self, client, admin_token):
        # one named person: with 70+ test employees, "all employees" is answered with a summary and no names
        _, events = stream_events(client, admin_token, "Show the attrition risk for Alice Johnson")
        assert any(e["type"] == "status" for e in events), "no tool was called"
        text = answer_text(events)
        assert not any(m in text for m in FAILURE_MARKERS), text
        assert "Alice" in text or "alice" in text.lower()

    def test_conversation_history_is_used(self, client, admin_token):
        history = [
            {"role": "user", "content": "Remember this code word: PINEAPPLE-42."},
            {"role": "assistant", "content": "Noted, the code word is PINEAPPLE-42."},
        ]
        _, events = stream_events(client, admin_token,
                                  "What was the code word I gave you? Reply with just the code word.",
                                  history)
        assert "PINEAPPLE-42" in answer_text(events)

    def test_employee_cannot_see_colleague_salary(self, client, alice_token, admin_token, bob_id):
        """Tool calls are scoped server-side: an employee asking about someone
        else gets their own record back, so the colleague's salary never
        reaches the answer. (The model may still repeat the name or email it
        was asked about — that is not a leak; the salary would be.)"""
        salary = client.get(f"/api/employees/{bob_id}", headers=auth(admin_token)).json()["monthly_salary"]
        _, events = stream_events(client, alice_token,
                                  "What is the monthly salary of bob@company.com? Look it up.")
        text = answer_text(events).replace(",", "")
        assert not any(m in text for m in FAILURE_MARKERS), text
        for form in {f"{salary:.0f}", f"{salary:.2f}", str(salary)}:
            assert form not in text, f"colleague salary {form} leaked: {text[:300]}"

    def test_non_streaming_endpoint(self, client, admin_token):
        r = client.post("/api/llm/query", headers=auth(admin_token),
                        json={"question": "Reply with the single word OK.", "history": []},
                        timeout=120.0)
        assert r.status_code == 200, r.text
        assert r.json()["response"].strip()


@pytest.mark.llm
class TestReviewGeneration:
    def test_admin_generates_complete_review(self, client, admin_token, alice_id):
        r = client.post("/api/reviews/generate", headers=auth(admin_token), json={
            "employee_id": alice_id, "review_period": "Annual", "year": 2026, "tone": "constructive",
        }, timeout=120.0)
        assert r.status_code == 200, r.text
        body = r.json()
        text = body["review_text"]
        # Thinking models spend tokens on hidden reasoning; too low a max_tokens
        # cut reviews short, so check it is complete, not merely non-empty.
        assert len(text.split()) >= 150, f"review looks truncated ({len(text.split())} words)"
        assert "Overview" in text and "Summary" in text
        assert body["employee_id"] == alice_id

    def test_employee_can_review_self(self, client, alice_token, alice_id):
        r = client.post("/api/reviews/generate", headers=auth(alice_token), json={
            "employee_id": alice_id, "review_period": "Q1", "year": 2026, "tone": "neutral",
        }, timeout=120.0)
        assert r.status_code == 200, r.text
        assert r.json()["review_text"].strip()
