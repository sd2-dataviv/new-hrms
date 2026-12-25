# CCTV cash-handling monitoring: discovery checklist

- **Date:** 2026-12-24
- **For:** the client's Security leadership, IT / network, Legal / privacy and Operations
- **Purpose:** the answers decide which events the AI watches for, which cameras go first, how alerts reach your
  team, and how evidence is kept. Please answer what you can; we go through the rest together in one workshop.

## 1. What should raise an alert
1. Which situations around cash and the vault do you want flagged? For each, a short example from a past case helps.
   Examples to react to: cash left unattended on a counter; a cash drawer or safe open with nobody at it; the vault
   door open outside opening hours; one person alone where two must be present; cash handled outside the counter area.
2. For each situation: how urgent is it (low, medium, high, critical) and who must see it first?
3. At what hours do the rules apply (opening hours, after hours, always)?
4. Which situations must never raise an alert (e.g. cleaning staff after hours, cash-in-transit pickups)?

## 2. Cameras and video system
1. How many cameras cover cash and vault areas, at which sites? Which 5 to 10 should go first in a pilot?
2. Which video management system (VMS) do you use (make, version)? Can it give a link to a clip for a time and camera?
3. Camera make and model, resolution, frame rate; is there enough light at night?
4. Can a detection server inside your network read the streams (RTSP or the VMS's own API)? Is there a GPU server, or
   should we size one?
5. How long does the VMS keep video today?

## 3. People and process
1. Who watches the alerts, at what hours, from where (control room screens, phones)?
2. Who supervises and receives escalations? How fast must a high alert be acknowledged?
3. What happens after an alert today (call the site, review footage, open an investigation)? Who closes a case?
4. Who may export evidence, and to whom is it given (management, police, insurers)?

## 4. Accuracy you need
1. How many false alerts per camera per day can your team handle?
2. How quickly must an alert appear after the event (seconds)?
3. Can we use some past footage (with your approval) to measure accuracy before go-live?

## 5. Privacy and law
1. Who approves monitoring for this purpose (Legal, privacy officer, HR, works council or union)?
2. Is signage and notice to staff in place at these areas?
3. How long may alert pictures be kept (we suggest 30 days, longer only when a case is open)?
4. We will not use face recognition or identify people for this use case unless you separately decide to. Please
   confirm.

## 6. Systems and hosting
1. Where should the system run (your servers or cloud), and are there data-residency rules?
2. Which sign-in do your staff use (Microsoft, Google, other)? Should security staff sign in the same way?
3. Does your identity provider use SAML or OpenID Connect, and which of its groups should give HR roles?
4. Recovery: are 15 minutes of data loss at most (RPO), 4 hours to be back (RTO) and 99.9 % availability firm
   requirements? Where should the backup copies go off the server?

## What happens next
After your answers: a one-hour workshop, then a pilot plan (cameras, events, accuracy targets, dates) for your
approval. Nothing is switched on without your Security and Legal sign-off.
