"""51 (2026-12-21): the AI Assistant's saved chats and the files people attach to them. A person's own only."""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base


class AiConversation(Base):
    __tablename__ = "ai_conversations"

    id          = Column(String(32), primary_key=True)                 # random: it is in the page's address
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    title       = Column(String(200), nullable=False, default="")
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at  = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class AiMessage(Base):
    __tablename__ = "ai_messages"

    id              = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(String(32), ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role            = Column(String(12), nullable=False)               # user / assistant / confirm / document
    content         = Column(Text, nullable=False, default="")
    data            = Column(JSON, nullable=True)                      # steps, links, the card, the files' names
    trace_id        = Column(String(32), nullable=True)
    action_id       = Column(String(32), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)


class AiAttachment(Base):
    __tablename__ = "ai_attachments"

    id              = Column(String(32), primary_key=True)             # random
    employee_id     = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(String(32), ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=True, index=True)
    message_id      = Column(Integer, nullable=True)                   # the question it was sent with
    name            = Column(String(200), nullable=False)
    kind            = Column(String(8), nullable=False)                # pdf / docx / txt / csv / xlsx / image
    mime            = Column(String(100), nullable=False)
    size            = Column(Integer, nullable=False, default=0)
    stored          = Column(String(80), nullable=False)               # the file's name on disk (encrypted)
    status          = Column(String(8), nullable=False, default="ready")   # ready / pending / held / failed
    text            = Column(Text, nullable=True)                      # what was read from it
    note            = Column(String(300), nullable=True)
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
