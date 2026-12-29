"""
Roadmap 29 F: one interface for every job portal: post / close / fetch_applicants / test.

Honest about what is real: a portal's API needs the client's account (Naukri's integration add-on, Indeed
partner access, LinkedIn certified partner, a Bayt contract). Without an enabled account with a base URL and a
key, post() returns status "manual" with a kit (text in the vacancy's languages, a tracked apply link, a QR)
for HR to post by hand. With one, an httpx call goes to the configured base URL with the documented-style
payload below; the exact path and fields are to be checked against the portal's partner docs when the
account arrives (each connector keeps them in one place: `endpoint_*` and `payload`).
"""
from __future__ import annotations

import base64
import io
import logging
from dataclasses import dataclass, field

import httpx

log = logging.getLogger(__name__)

TIMEOUT = 20.0
# tests replace it with an httpx.MockTransport client
client_factory = lambda: httpx.Client(timeout=TIMEOUT, follow_redirects=False)  # noqa: E731


@dataclass
class Result:
    status: str                       # live / manual / failed / closed / ok
    external_id: str | None = None
    url: str | None = None
    error: str | None = None
    kit: dict | None = None
    applicants: list = field(default_factory=list)
    message: str | None = None


def qr_png(text: str) -> str | None:
    """A QR as a base64 PNG (segno); None if it can't be drawn (the page draws it from the link)."""
    try:
        import segno
        buf = io.BytesIO()
        segno.make(text, error="m").save(buf, kind="png", scale=6, border=2)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001
        log.warning("recruit: QR not drawn", exc_info=True)
        return None


def kit(job: dict, channel: str, src: str | None = None) -> dict:
    """What HR pastes on a portal by hand: the text per language, the tracked link, a QR."""
    link = job["apply_url"] + ("&" if "?" in job["apply_url"] else "?") + f"src={src or channel}"
    texts = []
    for lang, t in job["texts"].items():
        share = f"{t['title']} — {job.get('site') or ''}".strip(" —")
        texts.append({"lang": lang, "title": t["title"], "description": t.get("description") or "",
                      "share": f"{share}. {t.get('pay') + '. ' if t.get('pay') else ''}Apply: {link}"})
    return {"channel": channel, "code": job["code"], "link": link, "qr_png": qr_png(link), "texts": texts}


class Connector:
    name = "base"
    label = "Portal"
    secret_keys = ("api_key", "client_secret", "token", "password")
    fields = ("base_url", "api_key", "account_id")

    def __init__(self, config: dict | None, enabled: bool = False):
        self.config = config or {}
        self.enabled = enabled

    # what counts as "connected"
    def has_credentials(self) -> bool:
        return bool(self.enabled and self.config.get("base_url") and (self.config.get("api_key")
                                                                      or self.config.get("token")))

    def headers(self) -> dict:
        key = self.config.get("api_key") or self.config.get("token")
        h = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
        if self.config.get("account_id"):
            h["X-Account-Id"] = str(self.config["account_id"])
        return h

    def url(self, path: str) -> str:
        return self.config["base_url"].rstrip("/") + path

    # ── the portal's API (documented style); subclasses change these
    def endpoint_post(self) -> tuple[str, str]:
        return "POST", "/jobs"

    def endpoint_close(self, external_id: str) -> tuple[str, str]:
        return "POST", f"/jobs/{external_id}/close"

    def endpoint_applicants(self, external_id: str) -> tuple[str, str]:
        return "GET", f"/jobs/{external_id}/applicants"

    def endpoint_test(self) -> tuple[str, str]:
        return "GET", "/me"

    def payload(self, job: dict) -> dict:
        en = job["texts"].get("en") or next(iter(job["texts"].values()))
        return {"referenceCode": job["code"], "title": en["title"], "description": en.get("description") or "",
                "location": {"name": job.get("site"), "state": job.get("state"), "country": job.get("country")},
                "employmentType": job.get("employment_type"), "openings": job.get("openings"),
                "experience": {"min": job.get("experience_min")},
                "salary": {"min": job.get("pay_min"), "max": job.get("pay_max"), "currency": job.get("currency"),
                           "basis": job.get("pay_basis"), "visible": job.get("pay_visible", False)},
                "applyUrl": job["apply_url"] + ("&" if "?" in job["apply_url"] else "?") + f"src={self.name}",
                "validThrough": job.get("closes_on"), "accountId": self.config.get("account_id")}

    def read_post(self, data: dict) -> tuple[str | None, str | None]:
        data = data if isinstance(data, dict) else {}
        ext = data.get("id") or data.get("jobId") or data.get("job_id")
        return (str(ext) if ext is not None else None), (data.get("url") or data.get("jobUrl"))

    def read_applicants(self, data) -> list[dict]:
        if isinstance(data, dict):
            rows = data.get("applicants") or data.get("items") or []
        else:
            rows = data or []
        out = []
        for r in rows:
            out.append({"name": r.get("name") or " ".join(filter(None, [r.get("firstName"), r.get("lastName")])),
                        "phone": r.get("phone") or r.get("mobile"), "email": r.get("email"),
                        "external_id": str(r.get("id") or "") or None, "resume_url": r.get("resumeUrl")})
        return out

    # ── the interface
    def _call(self, method: str, path: str, json: dict | None = None) -> httpx.Response:
        with client_factory() as c:
            return c.request(method, self.url(path), headers=self.headers(), json=json)

    @staticmethod
    def _why(r: httpx.Response) -> str:
        try:
            body = r.json()
            msg = body.get("message") or body.get("error") or body.get("detail") if isinstance(body, dict) else None
        except ValueError:
            msg = None
        return f"The portal answered {r.status_code}" + (f": {str(msg)[:300]}" if msg else "")

    def post(self, job: dict) -> Result:
        if not self.has_credentials():
            return Result("manual", kit=kit(job, self.name),
                          message=f"No {self.label} account connected: post it by hand with this text and link")
        method, path = self.endpoint_post()
        try:
            r = self._call(method, path, self.payload(job))
        except httpx.HTTPError as e:
            return Result("failed", error=f"Could not reach {self.label}: {type(e).__name__}")
        if not r.is_success:
            return Result("failed", error=self._why(r))
        try:
            ext, url = self.read_post(r.json())
        except ValueError:
            ext, url = None, None
        return Result("live", external_id=ext, url=url)

    def close(self, external_id: str | None) -> Result:
        if not self.has_credentials() or not external_id:
            return Result("closed", message="Closed here; remove it from the portal by hand if it was posted there")
        method, path = self.endpoint_close(external_id)
        try:
            r = self._call(method, path, self.close_payload(external_id))
        except httpx.HTTPError as e:
            return Result("failed", error=f"Could not reach {self.label}: {type(e).__name__}")
        if not r.is_success and r.status_code != 404:
            return Result("failed", error=self._why(r))
        return Result("closed")

    def close_payload(self, external_id: str) -> dict | None:
        return None

    def fetch_applicants(self, external_id: str | None) -> Result:
        if not self.has_credentials() or not external_id:
            return Result("manual", message="No account connected: their applicants come in by e-mail-in")
        method, path = self.endpoint_applicants(external_id)
        try:
            r = self._call(method, path)
        except httpx.HTTPError as e:
            return Result("failed", error=f"Could not reach {self.label}: {type(e).__name__}")
        if not r.is_success:
            return Result("failed", error=self._why(r))
        return Result("ok", applicants=self.read_applicants(r.json()))

    def test(self) -> Result:
        if not self.has_credentials():
            return Result("manual", message=f"{self.label}: no account connected (enable it with the base URL and "
                                            "key the portal gave you); posts are made by hand meanwhile")
        method, path = self.endpoint_test()
        try:
            r = self._call(method, path)
        except httpx.HTTPError as e:
            return Result("failed", error=f"Could not reach {self.label}: {type(e).__name__}")
        return Result("ok", message=f"{self.label} answered") if r.is_success else Result("failed", error=self._why(r))
