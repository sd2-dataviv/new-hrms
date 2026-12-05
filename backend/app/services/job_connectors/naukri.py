"""Naukri (India): the client's Naukri subscription plus the integration add-on; Naukri issues the key."""
from app.services.job_connectors.base import Connector


class Naukri(Connector):
    name = "naukri"
    label = "Naukri"

    def payload(self, job: dict) -> dict:
        p = super().payload(job)
        p["experience"] = {"min": job.get("experience_min") or 0, "max": None}
        p["industry"], p["functionalArea"] = job.get("department"), job.get("designation")
        return p
