"""How often the right tool is offered to the model (AI-2, 2026-11-24): the routing score.

    python -m app.ai.eval_routing            (inside the backend: it uses the AI server for meanings)

For each question in routing_cases.json (English / Hindi / Hinglish, with a role) it checks whether one of
the expected tools is among those offered, by words only and by meaning (AI_EMBED_MODEL), and prints the
misses. The start of AI-4's evaluation set.
"""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

CASES = Path(__file__).with_name("routing_cases.json")


def mcp_tools() -> list[dict]:
    from app.ai.toolbox import _clean_schema, _short
    from app.mcp import tool_loader  # noqa: F401
    from app.mcp.policy import policy_from_annotations
    from app.mcp.server import mcp
    return [{"name": t.name, "description": _short(t.description), "parameters": _clean_schema(t.parameters or {}),
             "policy": policy_from_annotations(t.annotations)} for t in asyncio.run(mcp.list_tools())]


def run(db=None, use_meaning: bool = True, out=sys.stdout, client=None) -> dict:
    from app.ai import agent, routing
    tools = mcp_tools()
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    result = {}
    for mode in (["words", "meaning"] if use_meaning else ["words"]):
        hits, misses = 0, []
        for c in cases:
            user = SimpleNamespace(role=c["role"], name="Eval", id=0)
            allowed = [t for t in tools if agent.allowed_for(user, t)]
            sim = routing.scores(db, allowed, c["q"], client=client) if mode == "meaning" else None
            if mode == "meaning" and sim is None:
                print("meaning: the AI server's embeddings are not available", file=out)
                break
            offered = [t["name"] for t in agent.select_tools(allowed, user, c["q"], sim=sim)]
            if any(e in offered for e in c["expect"]):
                hits += 1
            else:
                misses.append((c["q"], c["expect"], offered[:5]))
        else:
            result[mode] = {"score": round(100 * hits / len(cases)), "hits": hits, "cases": len(cases), "misses": misses}
            print(f"{mode:8s} {hits}/{len(cases)} = {result[mode]['score']}%", file=out)
            for q, exp, got in misses:
                print(f"   miss: {q!r} expected {exp} offered {got}", file=out)
    return result


if __name__ == "__main__":
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        run(db)
    finally:
        db.close()
