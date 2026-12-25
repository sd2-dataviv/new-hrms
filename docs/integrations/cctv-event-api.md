# CCTV event API (for detection services)

The HRMS receives detections from your service and turns them into alerts that security staff review. Video stays
with you and the client's VMS; send only event data, up to 3 still pictures and, if you can, a link to the clip.

- **Base address:** the client's HRMS address, e.g. `https://hrms.example.com`
- **Version:** `v: 1` in every body
- **Credentials:** HR creates a "detection source" under CCTV Setup and gives you its **source id** and **secret**
  (shown once; HR can rotate it). Each camera you send must be registered there under the same camera name.

## Signing every request

Send three headers:

| Header | Value |
|---|---|
| `X-Cctv-Source` | the source id, e.g. `3` |
| `X-Timestamp` | Unix time in seconds; requests more than 5 minutes off are refused |
| `X-Signature` | `sha256=` + hex HMAC-SHA256 of `"<X-Timestamp>." + <raw body bytes>` with the secret |

Sign the exact bytes you send. Python example:

```python
import hashlib, hmac, json, time, requests

body = json.dumps(event).encode()
ts = str(int(time.time()))
sig = "sha256=" + hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
requests.post(f"{base}/api/cctv/events", data=body, timeout=10, headers={
    "Content-Type": "application/json", "X-Cctv-Source": str(source_id), "X-Timestamp": ts, "X-Signature": sig})
```

## POST /api/cctv/events

```json
{
  "v": 1,
  "event_id": "your-unique-id-123",
  "camera": "vault-cam-01",
  "type": "cash_unattended",
  "confidence": 0.91,
  "occurred_at": "2026-12-24T10:15:03+05:30",
  "model": {"name": "cashnet", "version": "1.4.2"},
  "snapshots": ["<base64 JPEG>", "<base64 JPEG>"],
  "clip_url": "https://vms.example/clip/abc"
}
```

| Field | Rule |
|---|---|
| `event_id` | unique per source, 1-100 characters; a retry with the same id gets the first answer and is not counted again |
| `camera` | the camera's name as registered under CCTV Setup |
| `type` | an event code the client agreed with you (lowercase letters, digits, `_ . -`) |
| `confidence` | 0 to 1 |
| `occurred_at` | ISO 8601 with its offset; within the last 48 hours |
| `model` | optional; if the client approved model versions, other versions are kept but raise no alert |
| `snapshots` | 0 to 3 JPEG pictures, base64, at most 300 KB each; kept only when the event raises or joins an alert |
| `clip_url` | optional link into the VMS |

Whole body at most 1.5 MB.

**Answer 202:**

```json
{"event_id": "your-unique-id-123", "outcome": "alerted", "alert_id": 812, "reason": null}
```

`outcome` is `alerted` (a new alert), `merged` (joined an open alert of the same camera and type within the rule's
window) or `not_alerted` with a `reason`: `no_rule`, `zone_off`, `low_confidence`, `outside_hours`, `inside_hours`,
`model_not_approved`, `rate_limited` (more than 30 events a minute from one camera).

**Errors** (`application/problem+json` with a `code`):

| Status | `code` | Meaning | Retry? |
|---|---|---|---|
| 401 | `bad_signature`, `stale_signature` | wrong source, secret or clock | fix first |
| 409 | `module_off` | the client switched CCTV Alerts off | no |
| 413 | `too_big` | a picture over 300 KB or a body over 1.5 MB | send smaller |
| 422 | `unknown_camera` or field errors | camera not registered, bad JPEG, bad field | fix first |
| 5xx | - | the HRMS had a problem | yes, with the same `event_id` and backoff |

## POST /api/cctv/heartbeat

Every minute, the state of your cameras (signed the same way):

```json
{"v": 1, "cameras": [{"camera": "vault-cam-01", "state": "online"},
                     {"camera": "counter-cam-02", "state": "error", "error": "No video for 30 s"}]}
```

`state` is `online`, `offline` or `error`. A camera with no heartbeat and no event for 10 minutes is marked offline
and its supervisors are told. Answer 200 with the counts and any camera names the HRMS does not know.

## Testing

The test stacks have a simulator: `POST /stub/cctv/emit` on the face stub
(`{"source_id", "secret", "camera", "type"?, "confidence"?}`) sends a signed event with a sample picture.
