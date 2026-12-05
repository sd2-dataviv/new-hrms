"""AI-4 (2026-11-26): one row per AI Assistant question (or Approve / Decline, or an outside app's MCP call),
with its steps; 👍 / 👎 feedback; questions HR turned into evaluation cases. Kept AI_TRACE_DAYS days.

Step and summary fields follow the OpenTelemetry GenAI names (gen_ai.request.model, gen_ai.usage.*) so the
traces can be exported later without renaming."""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, SmallInteger, String, Text

from app.core.database import Base


class AiTrace(Base):
    __tablename__ = "ai_traces"

    id            = Column(String(32), primary_key=True)
    kind          = Column(String(8), nullable=False, default="ask")      # ask / resume / mcp
    employee_id   = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=True, index=True)
    client_id     = Column(String(64), nullable=True)                      # mcp: the outside app
    parent_id     = Column(String(32), nullable=True)                      # resume: the question it continues
    action_id     = Column(String(32), nullable=True)                      # the Approve card
    question      = Column(Text, nullable=True)
    answer        = Column(Text, nullable=True)
    model         = Column(String(120), nullable=True)                     # gen_ai.request.model
    offered       = Column(JSON, nullable=False, default=list)             # tool names given to the model
    routing       = Column(JSON, nullable=False, default=dict)             # top similarity scores
    steps         = Column(JSON, nullable=False, default=list)             # [{kind, name, ms, ok, ...}]
    outcome       = Column(String(12), nullable=False, default="answered") # answered / approval / error / timeout / cancelled
    error         = Column(String(300), nullable=True)
    input_tokens  = Column(Integer, nullable=False, default=0)             # gen_ai.usage.input_tokens
    output_tokens = Column(Integer, nullable=False, default=0)             # gen_ai.usage.output_tokens
    ms            = Column(Integer, nullable=False, default=0)
    started_at    = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    rating        = Column(SmallInteger, nullable=True)                    # 1 / -1
    rating_note   = Column(String(500), nullable=True)
    rated_at      = Column(DateTime, nullable=True)


class AiEvalCase(Base):
    """A question HR wants the assistant checked on (often from a 👎)."""
    __tablename__ = "ai_eval_cases"

    id           = Column(Integer, primary_key=True)
    question     = Column(Text, nullable=False)
    role         = Column(String(20), nullable=False, default="admin")
    expect_tools = Column(JSON, nullable=False, default=list)      # one of these must be used (or proposed)
    must_include = Column(JSON, nullable=False, default=list)      # words the answer must contain
    note         = Column(String(500), nullable=True)
    trace_id     = Column(String(32), nullable=True)
    created_by   = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at   = Column(DateTime, nullable=False, default=datetime.utcnow)
