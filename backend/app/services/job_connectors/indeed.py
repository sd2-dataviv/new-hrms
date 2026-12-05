"""Indeed: the Job Sync API (GraphQL, needs Indeed partner access). Without it the public XML feed
(/api/public/hiring/{entity_id}/indeed.xml) needs no account."""
from app.services.job_connectors.base import Connector

CREATE = ("mutation($input: CreateSourcedJobPostingsInput!) { jobsIngest { createSourcedJobPostings(input: $input) "
          "{ results { jobPosting { sourcedPostingId } } } } }")
EXPIRE = ("mutation($input: ExpireSourcedJobsBySourcedPostingIdInput!) { jobsIngest { "
          "expireSourcedJobsBySourcedPostingId(input: $input) { results { trackingKey } } } }")


class Indeed(Connector):
    name = "indeed"
    label = "Indeed"

    def endpoint_post(self):
        return "POST", "/graphql"

    def endpoint_close(self, external_id: str):
        return "POST", "/graphql"

    def endpoint_test(self):
        return "POST", "/graphql"

    def payload(self, job: dict) -> dict:
        p = super().payload(job)
        posting = {"body": {"title": p["title"], "description": p["description"],
                            "location": {"city": job.get("site"), "region": job.get("state"),
                                         "country": job.get("country")}},
                   "metadata": {"jobSource": {"companyName": job.get("company"), "sourceName": job.get("company"),
                                              "sourceType": "Employer"},
                                "jobPostingId": job["code"], "url": p["applyUrl"]}}
        return {"query": CREATE, "variables": {"input": {"jobPostings": [posting]}}}

    def close_payload(self, external_id: str) -> dict:
        return {"query": EXPIRE, "variables": {"input": {"sourcedPostingIds": [external_id]}}}

    def read_post(self, data: dict):
        try:
            res = data["data"]["jobsIngest"]["createSourcedJobPostings"]["results"][0]
            return res["jobPosting"]["sourcedPostingId"], None
        except (KeyError, IndexError, TypeError):
            return super().read_post(data)

    def _call(self, method, path, json=None):
        if json is None and path == "/graphql":
            json = {"query": "{ __typename }"}
        return super()._call(method, path, json)
