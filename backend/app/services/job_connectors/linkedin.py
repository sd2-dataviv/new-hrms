"""LinkedIn: the Job Posting API, for certified Talent Solutions partners only (longest lead time)."""
import time

from app.services.job_connectors.base import Connector


class LinkedIn(Connector):
    name = "linkedin"
    label = "LinkedIn"
    fields = ("base_url", "token", "account_id")

    def headers(self) -> dict:
        h = super().headers()
        h["X-Restli-Protocol-Version"] = "2.0.0"
        return h

    def endpoint_post(self):
        return "POST", "/simpleJobPostings"

    def endpoint_close(self, external_id: str):
        return "POST", "/simpleJobPostings"

    def _element(self, job: dict | None, external_id: str, op: str) -> dict:
        e = {"integrationContext": f"urn:li:organization:{self.config.get('account_id') or ''}",
             "externalJobPostingId": external_id, "jobPostingOperationType": op}
        if job is not None:
            p = super().payload(job)
            e.update({"title": p["title"], "description": p["description"], "companyApplyUrl": p["applyUrl"],
                      "listedAt": int(time.time() * 1000), "location": job.get("site") or "",
                      "employmentStatus": {"full_time": "FULL_TIME", "part_time": "PART_TIME", "contract": "CONTRACT",
                                           "intern": "INTERNSHIP"}.get(job.get("employment_type"), "FULL_TIME")})
        return e

    def payload(self, job: dict) -> dict:
        return {"elements": [self._element(job, job["code"], "CREATE")]}

    def close_payload(self, external_id: str) -> dict:
        return {"elements": [self._element(None, external_id, "CLOSE")]}

    def read_post(self, data: dict):
        try:
            el = data["elements"][0]
            if int(el.get("status", 201)) >= 400:
                return None, None
            return str(el.get("id") or el.get("externalJobPostingId") or ""), None
        except (KeyError, IndexError, TypeError):
            return super().read_post(data)
