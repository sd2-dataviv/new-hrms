"""Bayt (Gulf): by contract with Bayt; they give the endpoint and key."""
from app.services.job_connectors.base import Connector


class Bayt(Connector):
    name = "bayt"
    label = "Bayt"

    def endpoint_post(self):
        return "POST", "/job-postings"

    def endpoint_close(self, external_id: str):
        return "DELETE", f"/job-postings/{external_id}"

    def endpoint_applicants(self, external_id: str):
        return "GET", f"/job-postings/{external_id}/applications"
