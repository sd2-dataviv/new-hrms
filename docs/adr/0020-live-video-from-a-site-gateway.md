# 0020. Live video from a site gateway: the HRMS answers the connection, the video goes around it

- **Status:** Accepted
- **Date:** 2026-12-28
- **Deciders:** HRMS owner (§78, phase 12); architecture review

## Context
Face attendance's live view relays the face model's frames (base64 JPEGs over a WebSocket) through the HRMS, and the
Devices page fetches a camera picture through the HRMS every second. The client's architecture asks that video stays
out of the HRMS: it is heavy, it is personal data, and the HRMS should hold events as data only. The face model is a
separate project; there is no media gateway today.

## Options considered
1. **Keep the relay** — works everywhere the HRMS is reachable, but every frame passes through the HRMS.
2. **A WebRTC (WHEP) gateway at the site** (for example MediaMTX on the face box) that pulls the cameras; the browser
   sends its connection offer to the HRMS, which checks the viewer's rights, audits the view and forwards the offer to
   the gateway with a stored credential; the video then flows from the gateway to the browser.
3. **The browser talks to the gateway directly** with a short-lived token signed by the HRMS — no HRMS hop at all,
   but each gateway's address must be added to the page's content policy and exposed to every browser.

## Decision
Option 2, chosen per install with a setting: `relay` (today, the default), `gateway` or `off`. Each face server can
have a gateway address and a sealed credential (never returned), each camera a stream name. With `gateway` or `off`
the relay refuses and the pages no longer fetch a picture every second; one picture for enrolment still goes
through the HRMS (it is stored as data). Only the short connection text passes the HRMS.

## Consequences
- Positive: video bytes leave the HRMS; viewer rights and the view audit stay in one place; any WHEP server works.
- Negative / trade-offs accepted: a site must run a gateway, and viewers must reach it for the media (on the site
  network, or through its public address or a TURN server); the gateway shows the camera, not the model's names
  drawn on the picture, unless the site publishes that stream to the gateway.
- Follow-up actions: each site installs the gateway (sample in `deploy/mediamtx/`), then HR switches the mode.

## References
- `backend/app/services/face_live.py`, `backend/app/routers/face_live.py`, `frontend/src/components/LivePlayer.jsx`,
  `deploy/mediamtx/mediamtx.yml.example`, `docs/RUNBOOK.md` (14), `docs/requirements/sop-leftovers-p12.md` (L)
