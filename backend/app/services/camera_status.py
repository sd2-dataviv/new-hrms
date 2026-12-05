"""
A camera's state in plain words (roadmap 25): a short label, a tone, what is wrong and what to do.

The face model (from roadmap 25 on) sends `error_code` with each camera that isn't running:

    unreachable     the camera doesn't answer: off, unplugged, or not on the model's network
    port_closed     the device answers but its RTSP port is closed
    auth_failed     wrong user name / password (the model then waits 15 min: lockouts)
    path_not_found  the stream path is wrong
    bad_address     the address can't be read / the host name doesn't resolve
    stream_failed   the camera answers and accepts the login, but its video won't open
    video_lost      the video was running and stopped

An older model sends only its text ("Can't open the camera..."): shown as "Can't connect" with the
general checklist. The HRMS adds its own: server_down (the model server isn't answering) and
missing (the camera isn't on its model server any more).
"""
import re

OK, WARN, BAD, OFF = "ok", "warn", "bad", "off"

LOCAL_NETWORK = ("If the face model runs on a server elsewhere (in the cloud), it can't reach a 192.168.x / 10.x "
                 "camera: run the model on a computer at the site, or connect the site by VPN.")

# code: (label, tone, what to do)
CODES = {
    "unreachable": ("Offline", BAD,
                    "Check that the camera has power and its network cable or Wi-Fi is connected, and that its "
                    "address is right. " + LOCAL_NETWORK),
    "port_closed": ("Port closed", BAD,
                    "In the camera's own web page turn RTSP on (Network → Advanced settings → Integration "
                    "protocol / RTSP) and check the RTSP port, usually 554."),
    "auth_failed": ("Wrong password", BAD,
                    "Sign in to the camera's web page with the same user name and password, then correct the "
                    "address. After a few wrong tries cameras lock out for about 30 minutes, so the model now "
                    "waits 15 minutes between tries: press Retry now after fixing it."),
    "path_not_found": ("Wrong path", BAD,
                       "Use the camera maker's stream path. Hikvision / Prama: /Streaming/Channels/101 "
                       "(102 = sub-stream). Dahua / CP Plus: /cam/realmonitor?channel=1&subtype=0."),
    "bad_address": ("Wrong address", BAD,
                    "Correct the address, e.g. rtsp://user:password@192.168.0.12:554/Streaming/Channels/101."),
    "stream_failed": ("No video", BAD,
                      "In the camera's video settings use H.264 (not H.265) or a lower resolution, or use its "
                      "sub-stream (…/Channels/102)."),
    "video_lost": ("Video lost", WARN,
                   "The model reconnects by itself. If it keeps happening, check the camera's power and network "
                   "cable."),
    "cant_open": ("Can't connect", BAD,
                  "Check the camera has power and network, its address, user name and password. " + LOCAL_NETWORK
                  + " (An updated face model tells the exact reason.)"),
    "server_down": ("Model offline", BAD,
                    "The face-model server isn't answering, so nothing can read this camera (the camera itself "
                    "may be fine). Check the server on Devices → Face-model servers."),
    "missing": ("Not on its server", WARN,
                "The face-model server doesn't have this camera any more (it was removed there, or the server "
                "was reset). Edit the camera and save it to add it again."),
}

STATES = {
    "running": ("Connected", OK, ""),
    "connecting": ("Connecting", WARN, ""),
    "starting": ("Connecting", WARN, ""),
    "stopped": ("Stopped", OFF, ""),
}


def _code_from_text(state: str | None, text: str | None) -> str | None:
    """An older model (no error_code): what its text says."""
    t = (text or "").lower()
    if state == "reconnecting" or "no video from the camera" in t:
        return "video_lost"
    if state == "error" or "can't open" in t or "could not be opened" in t:
        return "cant_open"
    return None


def _strip_retry(text: str | None) -> str:
    return re.sub(r"\s*Trying again in [^.]*\.\s*$", "", (text or "").strip())


def describe(state: str | None, error_code: str | None = None, error: str | None = None,
             reason: str | None = None) -> dict:
    """{"code", "label", "tone", "text", "todo"} for a camera's state as the model / HRMS reports it."""
    state = state or "connecting"
    if state in ("server_down", "missing"):
        code = state
    elif state in STATES and not error_code:
        label, tone, todo = STATES[state]
        return {"code": state, "label": label, "tone": tone, "text": _strip_retry(reason or error), "todo": todo}
    else:
        code = error_code or _code_from_text(state, error) or "cant_open"
    if code not in CODES:
        code = "cant_open"
    label, tone, todo = CODES[code]
    text = reason or _strip_retry(error)
    if code == "server_down" and not text:
        text = "The face-model server isn't answering."
    return {"code": code, "label": label, "tone": tone, "text": text, "todo": todo}


def camera_key(url: str | None) -> str:
    """The same camera, however its address is written: no user / password, lower case, the default port."""
    u = (url or "").strip()
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*)://(?:.*@)?([^/?#]*)(.*)$", u)
    if not m:
        return u.lower()
    scheme, host, rest = m.group(1).lower(), m.group(2).lower(), m.group(3)
    if not re.search(r":\d+$", host):
        host += ":" + {"rtsp": "554", "rtsps": "322", "http": "80", "https": "443"}.get(scheme, "")
    return f"{scheme}://{host}{rest.rstrip('/').lower()}"


def same_cameras(items: list[tuple]) -> dict:
    """{id: [names of the other entries with the same camera]} for (id, name, url) items."""
    groups: dict[str, list] = {}
    for cid, name, url in items:
        if url:
            groups.setdefault(camera_key(url), []).append((cid, name))
    out = {}
    for members in groups.values():
        if len(members) > 1:
            for cid, _ in members:
                out[cid] = [n for other, n in members if other != cid]
    return out
