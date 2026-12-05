"""Secrets kept out of the server logs: tokens and codes in query strings, and the secret part of link paths
(a sign / offer / pre-boarding link, a calendar feed, a payee certificate) become "***" in uvicorn's lines."""
import logging
import re

_QUERY = re.compile(r"(?i)([?&](?:token|access_token|refresh_token|code|key|api_key|session)=)[^&\s\"']+")
_PATH = re.compile(r"(/(?:api/)?(?:public/)?(?:sign|offer|join|calendar|payee-certificates)/)"
                   r"(?!pdf\b|check\b|mine\b|meta\b|templates\b|send-many\b|starters\b)([A-Za-z0-9_\-]{16,})")


def redact(text: str) -> str:
    return _PATH.sub(r"\1***", _QUERY.sub(r"\1***", text))


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and record.args:
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.msg, str) and not record.args:
            record.msg = redact(record.msg)
        return True


def install() -> None:
    f = RedactFilter()
    for name in ("uvicorn.access", "uvicorn.error", "uvicorn"):
        lg = logging.getLogger(name)
        if not any(isinstance(x, RedactFilter) for x in lg.filters):
            lg.addFilter(f)
