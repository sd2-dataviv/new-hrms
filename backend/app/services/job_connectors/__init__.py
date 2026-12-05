"""Roadmap 29 F: job portal connectors (one interface: post / close / fetch_applicants / test).

  get(channel, account)   the connector for a channel with its account (or none: manual)
  MANUAL                  channels with no API: HR posts by hand with the kit (tracked link + QR)
"""
from app.services.job_connectors.base import Connector, Result, kit, qr_png  # noqa: F401
from app.services.job_connectors.bayt import Bayt
from app.services.job_connectors.indeed import Indeed
from app.services.job_connectors.linkedin import LinkedIn
from app.services.job_connectors.naukri import Naukri
from app.services.job_connectors.naukrigulf import Naukrigulf

CONNECTORS = {c.name: c for c in (Naukri, Naukrigulf, Indeed, LinkedIn, Bayt)}
MANUAL = ("apna", "workindia", "whatsapp", "qr", "other")


class Manual(Connector):
    """A channel with no API (Apna, WorkIndia, a WhatsApp group, a poster): always the kit."""
    def __init__(self, name: str):
        super().__init__(None, False)
        self.name, self.label = name, name.capitalize()


def get(channel: str, account=None) -> Connector:
    cls = CONNECTORS.get(channel)
    if cls is None:
        return Manual(channel)
    return cls(account.config if account is not None else None, bool(account is not None and account.enabled))
