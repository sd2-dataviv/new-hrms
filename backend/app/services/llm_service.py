"""One chat completion on the AI server HR chose (reviews, helpdesk, surveys, performance).

The AI Assistant's tools live in app/ai (an MCP client of this HRMS); the old built-in 7 tools were
removed in AI-2 (2026-11-24).
"""
from sqlalchemy.orm import Session

from app.services import ai_model


def complete(db: Session, **kwargs):
    """Raises ai_model.AIUnavailable or the openai client's errors; ai_model.describe_error() words them."""
    return ai_model.chat(db, **kwargs)
