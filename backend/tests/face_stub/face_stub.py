"""Test double for the face-attendance model's /api/v1 API (see app/services/face_model.py).

Used only by docker-compose.e2e.yml, so face punches can be tested end to end
without a GPU, a camera or registered faces.

Who the "photo" shows:
  1. An uploaded file whose bytes start with  FACE:<email>[:<score>[:<liveness>]]
     is that person (score defaults to 0.9). Lets a test pick the face per request.
  2. Otherwise the identity set with  POST /stub/identity  {"email", "name", "score",
     "liveness"} (a fake webcam frame carries no marker). {"email": null} = no face found.
  liveness (0-1) is the anti-spoof score the real model returns with LIVENESS=1;
  null (the default) = like a model without the check.

Never deploy this: it recognises whoever the caller says.
"""
from fastapi import FastAPI, File, Form, UploadFile
from pydantic import BaseModel

app = FastAPI(title="Face model stub (tests only)")

_identity: dict = {"email": None, "name": None, "score": 0.9, "liveness": None}
_people: dict[str, dict] = {}   # label -> {"label", "employee": {"email", "name"}}


class Identity(BaseModel):
    email: str | None = None
    name: str | None = None
    score: float = 0.9
    liveness: float | None = None


def _face(email: str, name: str | None, score: float, liveness: float | None = None) -> dict:
    face = {"label": email, "score": score, "recognised": True,
            "employee": {"email": email, "name": name or email.split("@")[0].title()}}
    if liveness is not None:
        face["liveness"] = {"score": liveness, "real": liveness >= 0.8}
    return face


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "stub": True}


@app.post("/stub/identity")
def set_identity(body: Identity):
    _identity.update(body.model_dump())
    return _identity


@app.get("/stub/identity")
def get_identity():
    return _identity


@app.post("/api/v1/recognize")
async def recognize(image: UploadFile = File(...)):
    data = await image.read()
    if data.startswith(b"FACE:"):
        parts = data[5:].split(b"\n", 1)[0].decode(errors="ignore").strip().split(":")
        email = parts[0]
        score = float(parts[1]) if len(parts) > 1 and parts[1] else 0.9
        live = float(parts[2]) if len(parts) > 2 and parts[2] else None
        return {"faces": [_face(email, None, score, live)]}
    if not _identity.get("email"):
        return {"faces": []}
    return {"faces": [_face(_identity["email"], _identity.get("name"), _identity.get("score", 0.9),
                            _identity.get("liveness"))]}


@app.get("/api/v1/people")
def people():
    return {"people": list(_people.values())}


@app.post("/api/v1/people")
async def register(email: str = Form(...), name: str = Form(...)):
    _people[email] = {"label": email, "employee": {"email": email, "name": name}}
    return {"registered": email}


@app.delete("/api/v1/people/{label}")
def delete(label: str):
    _people.pop(label, None)
    return {"deleted": label}


# ── CCTV cameras (Phase 7 A): added / removed like the real model's; their state
# (running / error, last frame) is set by the tests with POST /stub/cameras/{id}.
_cameras: dict[str, dict] = {}
# A 1x1 JPEG for snapshots
_JPEG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f"
                      "141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101"
                      "011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffc400b5100002010303020403"
                      "050504040000017d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a1617"
                      "18191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a83"
                      "8485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7"
                      "d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008010100003f00fbd3ffd9")


class CameraIn(BaseModel):
    name: str
    url: str


class CameraState(BaseModel):
    state: str | None = None
    last_frame_at: str | None = None     # ISO; "now" = this moment
    error: str | None = None
    people_now: list[str] | None = None
    # roadmap 25: the reason as a code / text, the next try ("+40" = in 40 s); can_retry false = an
    # older model (no error_code and no retry route)
    error_code: str | None = None
    reason: str | None = None
    next_try_at: str | None = None
    can_retry: bool | None = None


@app.get("/api/v1/cameras")
def cameras():
    return {"cameras": list(_cameras.values())}


@app.post("/api/v1/cameras")
def add_camera(body: CameraIn):
    import re
    import uuid
    from datetime import datetime, timezone
    cid = uuid.uuid4().hex[:10]
    _cameras[cid] = {"id": cid, "name": body.name, "url": re.sub(r"(//[^/:@]*:)[^@/]*@", r"\g<1>***@", body.url),
                     "state": "running", "error": None, "people_now": [], "error_code": None, "reason": None,
                     "checked": [], "next_try_at": None, "can_retry": True,
                     "last_frame_at": datetime.now(timezone.utc).isoformat()}
    return _cameras[cid]


@app.delete("/api/v1/cameras/{cid}")
def remove_camera(cid: str):
    _cameras.pop(cid, None)
    return {"removed": cid}


@app.get("/api/v1/cameras/{cid}/snapshot")
def camera_snapshot(cid: str):
    from fastapi import HTTPException, Response
    if cid not in _cameras:
        raise HTTPException(404, "No such camera")
    return Response(_JPEG, media_type="image/jpeg")


@app.post("/stub/cameras/{cid}")
def set_camera(cid: str, body: CameraState):
    from datetime import datetime, timezone
    from fastapi import HTTPException
    if cid not in _cameras:
        raise HTTPException(404, "No such camera")
    data = body.model_dump(exclude_unset=True)
    if data.get("last_frame_at") == "now":
        data["last_frame_at"] = datetime.now(timezone.utc).isoformat()
    if str(data.get("next_try_at") or "").startswith("+"):
        from datetime import timedelta
        data["next_try_at"] = (datetime.now(timezone.utc) + timedelta(seconds=float(data["next_try_at"][1:]))).isoformat()
    if data.get("can_retry") is False:                     # an older model: none of the roadmap 25 fields
        for k in ("error_code", "reason", "next_try_at", "can_retry", "checked"):
            _cameras[cid].pop(k, None)
        data = {k: v for k, v in data.items() if k not in ("error_code", "reason", "next_try_at", "can_retry")}
    _cameras[cid].update(data)
    return _cameras[cid]


@app.post("/api/v1/cameras/{cid}/retry")
def retry_camera(cid: str):
    """Roadmap 25, like the real model: a waiting camera is tried now (here: shown as connecting)."""
    from fastapi import HTTPException
    if cid not in _cameras:
        raise HTTPException(404, "No camera '%s'." % cid)
    cam = _cameras[cid]
    if "can_retry" not in cam:
        raise HTTPException(404, "Not Found")              # an older model has no such route
    waiting = cam.get("state") in ("error", "reconnecting")
    if waiting:
        cam.update(state="connecting", next_try_at=None)
    return {"retried": waiting, **cam}


# ── Phase 8 B: a webhook receiver for the tests (nothing is sent to a real address).
# POST /stub/webhook/{name} keeps each delivery; ?status=500 answers with that code.
from fastapi import Request, Response  # noqa: E402

_webhooks: dict[str, list] = {}


@app.post("/stub/webhook/{name}")
async def receive_webhook(name: str, request: Request, status: int = 200):
    _webhooks.setdefault(name, []).append({"headers": {k.lower(): v for k, v in request.headers.items()},
                                           "body": (await request.body()).decode()})
    return Response(status_code=status)


@app.get("/stub/webhook/{name}")
def webhook_deliveries(name: str):
    return _webhooks.get(name, [])


# ── Phase 9: mock WhatsApp Cloud API and Twilio (shapes from Meta's and Twilio's docs) ──
# The test stack points the HRMS at these (META_GRAPH_URL / TWILIO_API_URL). Nothing
# reaches the real services. Approved templates: hrms_<event> in en / hi / ar.
import base64 as _b64
import re as _re
import uuid as _uuid
from datetime import datetime as _dt

META_TOKEN = "test-meta-token"
TWILIO_SID, TWILIO_TOKEN = "AC" + "0" * 32, "test-twilio-token"
TEMPLATE_PARAMS = {"payslip_ready": 3, "salary_paid": 3, "certificate_ready": 3, "leave_approved": 3, "leave_rejected": 3, "overtime_approved": 3,
                   "overtime_rejected": 3, "correction_approved": 2, "correction_rejected": 2, "shift_changed": 3,
                   "test": 1, "login_code": 1, "reset_code": 1}
AUTH_TEMPLATES = ("login_code", "reset_code")     # Meta "Authentication" templates: a "Copy code" button too
_meta_sent: list = []
_twilio_sent: list = []


def _meta_error(status: int, code: int, message: str, details: str | None = None):
    from fastapi.responses import JSONResponse
    err = {"message": message, "type": "OAuthException", "code": code, "fbtrace_id": "Atest" + _uuid.uuid4().hex[:10]}
    if details:
        err["error_data"] = {"messaging_product": "whatsapp", "details": details}
    return JSONResponse({"error": err}, status_code=status)


@app.post("/mock/meta/{version}/{phone_id}/messages")
async def meta_send(version: str, phone_id: str, request: Request):
    if not _re.fullmatch(r"v\d+\.0", version):
        return _meta_error(400, 2635, "Unknown Graph API version")
    if request.headers.get("authorization") != f"Bearer {META_TOKEN}":
        return _meta_error(401, 190, "Invalid OAuth access token - Cannot parse access token")
    body = await request.json()
    if body.get("messaging_product") != "whatsapp" or body.get("type") != "template":
        return _meta_error(400, 100, "(#100) Invalid parameter")
    to = str(body.get("to") or "")
    if not _re.fullmatch(r"\d{8,15}", to):
        return _meta_error(400, 131009, "(#131009) Parameter value is not valid", "to must be digits, with the country code")
    t = body.get("template") or {}
    name, lang = t.get("name") or "", (t.get("language") or {}).get("code") or ""
    event = name.removeprefix("hrms_")
    if name == "hello_world":                # like Meta: its own pre-approved sample, en_US only, no values
        if lang != "en_US":
            return _meta_error(404, 132001, "(#132001) Template name does not exist in the translation",
                               f"template name ({name}) does not exist in {lang}")
        if t.get("components"):
            return _meta_error(400, 132000, "(#132000) Number of parameters does not match the expected number of params")
        wamid = "wamid.HBgM" + _b64.b64encode(_uuid.uuid4().bytes).decode().rstrip("=")
        _meta_sent.append({"phone_number_id": phone_id, "version": version, "to": to, "template": name,
                           "language": lang, "params": [], "id": wamid})
        return {"messaging_product": "whatsapp", "contacts": [{"input": to, "wa_id": to}],
                "messages": [{"id": wamid, "message_status": "accepted"}]}
    if not name.startswith("hrms_") or event not in TEMPLATE_PARAMS or lang not in ("en", "en_US", "hi", "ar"):
        return _meta_error(404, 132001, "(#132001) Template name does not exist in the translation",
                           f"template name ({name}) does not exist in {lang}")
    params = [p for c in t.get("components") or [] if c.get("type") == "body" for p in c.get("parameters") or []]
    if event in AUTH_TEMPLATES:            # like Meta: an authentication template needs its copy-code button
        btn = [c for c in t.get("components") or [] if c.get("type") == "button" and c.get("sub_type") == "url"]
        if not btn or not (btn[0].get("parameters") or [{}])[0].get("text"):
            return _meta_error(400, 131008, "(#131008) Required parameter is missing", "button: the code is required")
    if len(params) != TEMPLATE_PARAMS[event]:
        return _meta_error(400, 132000, "(#132000) Number of parameters does not match the expected number of params",
                           f"body: number of localizable_params ({len(params)}) does not match the expected number "
                           f"of params ({TEMPLATE_PARAMS[event]})")
    wamid = "wamid.HBgM" + _b64.b64encode(_uuid.uuid4().bytes).decode().rstrip("=")
    _meta_sent.append({"phone_number_id": phone_id, "version": version, "to": to, "template": name, "language": lang,
                       "params": [p.get("text") for p in params], "id": wamid})
    return {"messaging_product": "whatsapp", "contacts": [{"input": to, "wa_id": to}],
            "messages": [{"id": wamid, "message_status": "accepted"}]}


@app.get("/mock/meta/sent")
def meta_sent():
    return _meta_sent


def _twilio_error(status: int, code: int, message: str):
    from fastapi.responses import JSONResponse
    return JSONResponse({"code": code, "message": message, "more_info": f"https://www.twilio.com/docs/errors/{code}",
                         "status": status}, status_code=status)


@app.post("/mock/twilio/2010-04-01/Accounts/{sid}/Messages.json")
async def twilio_send(sid: str, request: Request):
    auth = request.headers.get("authorization", "")
    expected = "Basic " + _b64.b64encode(f"{TWILIO_SID}:{TWILIO_TOKEN}".encode()).decode()
    if sid != TWILIO_SID or auth != expected:
        return _twilio_error(401, 20003, "Authenticate")
    form = dict(await request.form())
    to, frm = form.get("To", ""), form.get("From", "")
    if not to:
        return _twilio_error(400, 21201, "No 'To' number is specified")
    if not frm and not form.get("MessagingServiceSid"):
        return _twilio_error(400, 21603, "A 'From' or 'MessagingServiceSid' parameter is required to send a message")
    if not (form.get("Body") or form.get("ContentSid") or form.get("MediaUrl")):
        return _twilio_error(400, 21619, "A text message body, media or Content SID is required")
    number = to.removeprefix("whatsapp:")
    if not _re.fullmatch(r"\+\d{8,15}", number):
        return _twilio_error(400, 21211, f"The 'To' number {number} is not a valid phone number.")
    if number == "+15005550009":
        return _twilio_error(400, 21614, "'To' number is not a valid mobile number")
    if form.get("ContentSid") and not _re.fullmatch(r"HX[0-9a-fA-F]{32}", form["ContentSid"]):
        return _twilio_error(400, 21656, "The ContentSid is invalid")
    msid = "SM" + _uuid.uuid4().hex
    now = _dt.utcnow().strftime("%a, %d %b %Y %H:%M:%S +0000")
    # A WhatsApp message without a template: accepted now, failed later with 63016 (outside the 24 h window)
    status = "queued"
    later = 63016 if to.startswith("whatsapp:") and not form.get("ContentSid") else None
    _twilio_sent.append({**form, "sid": msid, "later_error": later})
    from fastapi.responses import JSONResponse
    return JSONResponse({"account_sid": TWILIO_SID, "api_version": "2010-04-01", "body": form.get("Body", ""),
                         "date_created": now, "date_sent": None, "date_updated": now, "direction": "outbound-api",
                         "error_code": None, "error_message": None, "from": frm, "messaging_service_sid": None,
                         "num_media": "0", "num_segments": "1", "price": None, "price_unit": "USD", "sid": msid,
                         "status": status, "to": to,
                         "uri": f"/2010-04-01/Accounts/{TWILIO_SID}/Messages/{msid}.json"}, status_code=201)


@app.get("/mock/twilio/sent")
def twilio_sent():
    return _twilio_sent


# ─────────────────────────────────────────────────────────────── roadmap 23: a fake SMS phone
# "SMS Gateway for Android" local server: POST /messages (Basic auth sms / test-sms-pass) answers 202
# with the message state; GET /messages/{id} reads it back. +15005550009 fails; every other number is
# Delivered when read back. /mock/android/sent lists what it was asked to send.
_android_sent: list = []
_android_state: dict = {}
ANDROID_USER, ANDROID_PASS = "sms", "test-sms-pass"


def _android_auth_ok(request) -> bool:
    import base64 as _b
    h = request.headers.get("authorization") or ""
    if not h.lower().startswith("basic "):
        return False
    try:
        user, _, pw = _b.b64decode(h[6:]).decode().partition(":")
    except Exception:  # noqa: BLE001
        return False
    return (user, pw) == (ANDROID_USER, ANDROID_PASS)


@app.post("/mock/android/messages")
async def android_send(request: Request):
    from fastapi.responses import JSONResponse
    if not _android_auth_ok(request):
        return JSONResponse({"message": "Unauthorized"}, status_code=401)
    body = await request.json()
    mid = body.get("id") or _uuid.uuid4().hex[:20]
    numbers = body.get("phoneNumbers") or []
    text = (body.get("textMessage") or {}).get("text") or body.get("message")
    if not numbers or not text:
        return JSONResponse({"message": "phoneNumbers and textMessage.text are required"}, status_code=400)
    _android_sent.append({"id": mid, "to": numbers[0], "text": text})
    failed = numbers[0] == "+15005550009"
    _android_state[mid] = ("Failed", "RESULT_ERROR_GENERIC_FAILURE") if failed else ("Delivered", None)
    return JSONResponse({"id": mid, "deviceId": "mockphone", "state": "Pending",
                         "recipients": [{"phoneNumber": numbers[0], "state": "Pending"}]}, status_code=202)


@app.get("/mock/android/messages/{mid}")
def android_get(mid: str, request: Request):
    from fastapi.responses import JSONResponse
    if not _android_auth_ok(request):
        return JSONResponse({"message": "Unauthorized"}, status_code=401)
    if mid not in _android_state:
        return JSONResponse({"message": "Not found"}, status_code=404)
    state, err = _android_state[mid]
    return {"id": mid, "deviceId": "mockphone", "state": state,
            "recipients": [{"phoneNumber": "", "state": state, **({"error": err} if err else {})}]}


@app.get("/mock/android/sent")
def android_sent_list():
    return _android_sent


# ─────────────────────────────────────────────────────────────── roadmap 24: a fake MSG91 and a generic SMS API
_msg91_sent: list = []
_generic_sent: list = []
MSG91_KEY = "test-msg91-key"


@app.post("/mock/msg91/api/v5/flow")
async def msg91_flow(request: Request):
    from fastapi.responses import JSONResponse
    if request.headers.get("authkey") != MSG91_KEY:
        return JSONResponse({"type": "error", "message": "Authentication failure"}, status_code=401)
    body = await request.json()
    if not body.get("template_id") or not body.get("recipients"):
        return JSONResponse({"type": "error", "message": "template_id and recipients are required"}, status_code=400)
    rid = _uuid.uuid4().hex[:24]
    _msg91_sent.append({"request_id": rid, **body})
    return {"type": "success", "message": rid}


@app.get("/mock/msg91/sent")
def msg91_sent():
    return _msg91_sent


@app.api_route("/mock/sms-generic", methods=["GET", "POST"])
async def sms_generic(request: Request):
    body = (await request.body()).decode(errors="replace")
    _generic_sent.append({"method": request.method, "query": dict(request.query_params), "body": body})
    return {"status": "ok", "id": _uuid.uuid4().hex[:12]}


@app.get("/mock/sms-generic/sent")
def sms_generic_sent():
    return _generic_sent


# ── 2026-11-24: the live link, /ws/detections, as the model has it (utils/detections.py there) ─────────
# A test adds an identification with  POST /stub/detect {"email", "name", "camera_id", "camera_name",
# "seen_at"?, "score"?}: every connected HRMS gets it at once; one that connects later with
# after=<id> gets what it missed. No API key is asked (the test stack sets none).
import asyncio as _asyncio
from datetime import datetime as _dt, timedelta as _td, timezone as _tz

from fastapi import WebSocket as _WebSocket, WebSocketDisconnect as _WSDisconnect

_detections: list = []
_det_clients: set = set()
_DET_LOG_ID = "stub-log"


class Detect(BaseModel):
    email: str
    name: str | None = None
    camera_id: str | None = None
    camera_name: str | None = None
    seen_at: str | None = None
    score: float = 0.9


@app.post("/stub/detect")
async def stub_detect(d: Detect):
    item = {"type": "detection", "id": len(_detections) + 1, "email": d.email, "name": d.name or d.email,
            "label": d.name or d.email, "score": d.score, "camera_id": d.camera_id, "camera_name": d.camera_name,
            "seen_at": d.seen_at or _dt.now(_tz(_td(hours=5, minutes=30))).isoformat(timespec="seconds"),
            "photo": None, "identified_later": False}
    _detections.append(item)
    for ws in list(_det_clients):
        try:
            await ws.send_json(item)
        except Exception:                       # noqa: BLE001
            _det_clients.discard(ws)
    return {"id": item["id"], "connected": len(_det_clients)}


@app.get("/stub/detect")
def stub_detections():
    return {"connected": len(_det_clients), "items": _detections}


@app.websocket("/ws/detections")
async def stub_detection_stream(ws: _WebSocket):
    await ws.accept()
    raw = ws.query_params.get("after")
    after = int(raw) if raw not in (None, "") else None
    if ws.query_params.get("log_id") not in (None, _DET_LOG_ID):
        after = 0
    await ws.send_json({"type": "hello", "log_id": _DET_LOG_ID, "last_id": len(_detections),
                        "oldest_id": 1 if _detections else None, "kept": len(_detections)})
    if after is not None:
        for item in _detections:
            if item["id"] > after:
                await ws.send_json(item)
    _det_clients.add(ws)
    try:
        while True:
            try:
                await _asyncio.wait_for(ws.receive_text(), timeout=20)
            except _asyncio.TimeoutError:
                await ws.send_json({"type": "ping", "last_id": len(_detections)})
    except (_WSDisconnect, RuntimeError):
        pass
    finally:
        _det_clients.discard(ws)



# ─────────────────────────────────────────────────────────────── 26 A: a fake RazorpayX (no real money)
# Basic auth: any key id / secret. Payouts are "processed" at once with a UTR, unless the amount's paise are 13
# on the first attempt (key ending -0): a way for tests to see a failure, then a retry that works). Same X-Payout-Idempotency key = the same payout.
_rzp = {"contacts": {}, "fund_accounts": {}, "payouts": {}, "by_key": {}, "seq": 0}


def _rzp_id(prefix: str) -> str:
    _rzp["seq"] += 1
    return f"{prefix}_{_rzp['seq']:014d}"


def _rzp_error(status: int, text: str):
    from fastapi.responses import JSONResponse
    return JSONResponse({"error": {"code": "BAD_REQUEST_ERROR", "description": text}}, status_code=status)


def _rzp_auth(request: Request) -> bool:
    return request.headers.get("authorization", "").startswith("Basic ")


@app.post("/mock/razorpayx/v1/contacts")
async def rzp_contact(request: Request):
    if not _rzp_auth(request):
        return _rzp_error(401, "The api key provided is invalid")
    body = await request.json()
    if not (3 <= len(body.get("name") or "") <= 50):
        return _rzp_error(400, "The name must be between 3 and 50 characters")
    cid = _rzp_id("cont")
    _rzp["contacts"][cid] = {"id": cid, "entity": "contact", **body}
    return _rzp["contacts"][cid]


@app.post("/mock/razorpayx/v1/fund_accounts")
async def rzp_fund_account(request: Request):
    if not _rzp_auth(request):
        return _rzp_error(401, "The api key provided is invalid")
    body = await request.json()
    bank = body.get("bank_account") or {}
    if body.get("contact_id") not in _rzp["contacts"] or len(bank.get("ifsc") or "") != 11:
        return _rzp_error(400, "The contact or the IFSC is not valid")
    fid = _rzp_id("fa")
    _rzp["fund_accounts"][fid] = {"id": fid, "entity": "fund_account", **body}
    return _rzp["fund_accounts"][fid]


@app.post("/mock/razorpayx/v1/payouts")
async def rzp_payout(request: Request):
    if not _rzp_auth(request):
        return _rzp_error(401, "The api key provided is invalid")
    key = request.headers.get("x-payout-idempotency")
    if not key:
        return _rzp_error(400, "X-Payout-Idempotency header is required")
    body = await request.json()
    if key in _rzp["by_key"]:
        return _rzp["payouts"][_rzp["by_key"][key]]
    if body.get("fund_account_id") not in _rzp["fund_accounts"] or int(body.get("amount") or 0) < 100:
        return _rzp_error(400, "The fund account or the amount is not valid")
    pid = _rzp_id("pout")
    failed = int(body["amount"]) % 100 == 13 and key.endswith("-0")          # paise 13: the first attempt fails
    p = {"id": pid, "entity": "payout", **body, "status": "failed" if failed else "processed",
         "utr": None if failed else f"UTR{_rzp['seq']:012d}",
         "status_details": {"description": "The beneficiary bank is down" if failed else "Payout is processed",
                            "source": "beneficiary_bank" if failed else "internal",
                            "reason": "beneficiary_bank_down" if failed else "payout_processed"}}
    _rzp["payouts"][pid] = p
    _rzp["by_key"][key] = pid
    return p


@app.get("/mock/razorpayx/v1/payouts/{pid}")
def rzp_get_payout(pid: str, request: Request):
    if pid not in _rzp["payouts"]:
        return _rzp_error(404, "The id provided does not exist")
    return _rzp["payouts"][pid]


@app.get("/mock/razorpayx/v1/banking_balances")
def rzp_balances(request: Request):
    return {"entity": "collection", "count": 1,
            "items": [{"entity": "banking_balance", "currency": "INR", "account_number": "2323230000000001",
                       "account_type": "current_account", "amount": 10_000_000_00, "available_amount": 10_000_000_00}]}


@app.get("/mock/razorpayx/sent")
def rzp_sent():
    return list(_rzp["payouts"].values())


# ── Roadmap 68: a CCTV detection source, for demos and the browser specs ──
import hashlib as _hl  # noqa: E402
import hmac as _hmac  # noqa: E402
import io as _io  # noqa: E402
import json as _json  # noqa: E402
import time as _time  # noqa: E402

import httpx as _httpx  # noqa: E402


class CctvEmitIn(BaseModel):
    source_id: int
    secret: str
    camera: str
    type: str = "cash_unattended"
    confidence: float = 0.92
    backend: str = "http://backend:8020"
    clip_url: str | None = None


def _cctv_jpeg(text: str) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (480, 270), (40, 44, 52))
    d = ImageDraw.Draw(im)
    d.rectangle([150, 90, 330, 200], outline=(250, 200, 60), width=4)
    d.text((20, 20), text, fill=(255, 255, 255))
    buf = _io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return buf.getvalue()


@app.post("/stub/cctv/emit")
def cctv_emit(body: CctvEmitIn):
    """One signed event to the HRMS, as a detection source sends it (X-Cctv-Source, X-Timestamp, X-Signature)."""
    now = _dt.now(_tz.utc).replace(microsecond=0)
    event = {"v": 1, "event_id": f"stub-{_uuid.uuid4().hex}", "camera": body.camera, "type": body.type,
             "confidence": body.confidence, "occurred_at": now.isoformat(), "model": {"name": "stub", "version": "1.0"},
             "snapshots": [_b64.b64encode(_cctv_jpeg(f"{body.camera} {now:%H:%M:%S} UTC")).decode()],
             "clip_url": body.clip_url}
    raw = _json.dumps(event).encode()
    ts = str(int(_time.time()))
    sig = "sha256=" + _hmac.new(body.secret.encode(), f"{ts}.".encode() + raw, _hl.sha256).hexdigest()
    r = _httpx.post(f"{body.backend.rstrip('/')}/api/cctv/events", content=raw, timeout=20,
                    headers={"Content-Type": "application/json", "X-Cctv-Source": str(body.source_id),
                             "X-Timestamp": ts, "X-Signature": sig})
    is_json = r.headers.get("content-type", "").startswith(("application/json", "application/problem+json"))
    return {"status": r.status_code, "answer": r.json() if is_json else r.text}


# ─────────────────────────────────────────────────────────────── §78 L: a fake WHEP video gateway (MediaMTX's shape)
# POST /<stream>/whep (application/sdp) -> 201, a small fixed SDP answer and Location /<stream>/whep/<id>;
# DELETE that address -> 200. GET /stub/whep: what came in (the sign-in's kind and user name, never a password).
_WHEP_ANSWER = ("v=0\r\no=- 0 0 IN IP4 127.0.0.1\r\ns=stub-gateway\r\nt=0 0\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\n"
                "c=IN IP4 0.0.0.0\r\na=mid:0\r\na=sendonly\r\na=rtpmap:96 H264/90000\r\n")
_whep: list[dict] = []


def _whep_auth(request: Request) -> dict:
    kind, _, value = (request.headers.get("authorization") or "").partition(" ")
    if kind == "Basic":
        return {"auth": "Basic", "user": _b64.b64decode(value).decode(errors="ignore").partition(":")[0]}
    return {"auth": kind or None}


@app.post("/{stream:path}/whep")
async def whep_offer(stream: str, request: Request):
    offer = (await request.body()).decode(errors="ignore")
    if not request.headers.get("content-type", "").startswith("application/sdp") or not offer.startswith("v=0"):
        return Response(status_code=400, content='{"status": "error", "error": "not an SDP offer"}',
                        media_type="application/json")
    sid = _uuid.uuid4().hex
    _whep.append({"method": "POST", "stream": stream, "session": sid, **_whep_auth(request)})
    return Response(status_code=201, content=_WHEP_ANSWER, media_type="application/sdp",
                    headers={"Location": f"/{stream}/whep/{sid}"})


@app.delete("/{stream:path}/whep/{sid}")
def whep_hang_up(stream: str, sid: str, request: Request):
    _whep.append({"method": "DELETE", "stream": stream, "session": sid, **_whep_auth(request)})
    return Response(status_code=200)


@app.get("/stub/whep")
def whep_calls():
    return _whep[-50:]
