"""
Roadmap 29 F: e-mail-in. Portal alerts and forwarded CVs become applicants and applications.

  ingest(db, raw, entity_id=None, via=...)   one mail (.eml bytes) → InboundMail (+ applicant, application)
  poll(db, account)                          read an IMAP mailbox (read-only: flags are not changed)
  poll_all(db)                               every enabled e-mail account (the scheduler, every 10 minutes)
  account_for_secret(db, secret)             the account a provider's inbound-parse webhook is for
  test(account)                              log in and open the folder

The vacancy: "+V-0003" in the To address (jobs+V-0003@...) or "V-0003" in the subject. The channel: the
sender's domain (naukri.com → naukri ...), else "email". Attachments (PDF / .docx) are the resume. The same
mail (Message-ID) is read once. A mail with no vacancy, or no phone / e-mail to reach the person, is kept with
status skipped / failed for HR to look at.
"""
from __future__ import annotations

import email
import hashlib
import hmac
import imaplib
import logging
import re
from datetime import date, timedelta
from email import policy
from email.utils import getaddresses, parseaddr

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.recruit import ChannelAccount, InboundMail, Vacancy
from app.services import recruit_channels as ch
from app.services import recruit_core as rc

log = logging.getLogger(__name__)

DOMAINS = {"naukri.com": "naukri", "naukrigulf.com": "naukrigulf", "indeed.com": "indeed",
           "indeedemail.com": "indeed", "linkedin.com": "linkedin", "bayt.com": "bayt", "apna.co": "apna",
           "workindia.in": "workindia"}
MAX_MAIL = 15 * 1024 * 1024
POLL_LIMIT = 50
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\d])(\+?\d[\d \-()]{8,16}\d)(?![\d])")
CODE_TO_RE = re.compile(r"\+(V-\d{3,})@", re.I)
CODE_SUBJECT_RE = re.compile(r"(?<![A-Za-z0-9])(V-\d{3,})(?![0-9])", re.I)

# tests replace it with a fake mailbox
imap_factory = lambda host, port, ssl: (imaplib.IMAP4_SSL(host, port, timeout=30) if ssl  # noqa: E731
                                        else imaplib.IMAP4(host, port, timeout=30))


def channel_of(sender: str | None) -> str:
    dom = (sender or "").rsplit("@", 1)[-1].lower().strip(">")
    for d, c in DOMAINS.items():
        if dom == d or dom.endswith("." + d):
            return c
    return "email"


def vacancy_code(to_addrs: list[str], subject: str | None) -> str | None:
    for a in to_addrs:
        m = CODE_TO_RE.search(a or "")
        if m:
            return m.group(1).upper()
    m = CODE_SUBJECT_RE.search(subject or "")
    return m.group(1).upper() if m else None


def _phone(text: str) -> str | None:
    for m in PHONE_RE.finditer(text or ""):
        d = rc.digits(m.group(1))
        if 10 <= len(d) <= 13:
            return ("+" if m.group(1).strip().startswith("+") else "") + d
    return None


def _email(text: str, skip: set[str]) -> str | None:
    for m in EMAIL_RE.finditer(text or ""):
        e = m.group(0).lower().strip(".")
        if e not in skip and channel_of(e) == "email" and not e.startswith(("noreply", "no-reply", "donotreply")):
            return e
    return None


def _name(text: str) -> str | None:
    for line in (text or "").splitlines()[:8]:
        s = line.strip()
        if 3 <= len(s) <= 60 and re.fullmatch(r"[A-Za-z][A-Za-z .'-]+", s) and len(s.split()) <= 5 \
                and s.lower() not in ("resume", "curriculum vitae", "cv", "profile"):
            return s.title() if s.isupper() else s
    return None


def _body(msg) -> str:
    try:
        part = msg.get_body(preferencelist=("plain", "html"))
        text = part.get_content() if part is not None else ""
    except Exception:  # noqa: BLE001
        text = ""
    return re.sub(r"<[^>]+>", " ", text or "")[:20000]


def message_id_of(raw: bytes, msg=None) -> str:
    msg = msg or email.message_from_bytes(raw, policy=policy.default)
    mid = str(msg.get("Message-ID") or "").strip()
    return mid[:300] if mid else "sha256:" + hashlib.sha256(raw).hexdigest()


def known(db: Session, message_id: str) -> InboundMail | None:
    return (db.query(InboundMail).execution_options(skip_scope=True)
            .filter(InboundMail.message_id == message_id).first())


def ingest(db: Session, raw: bytes, entity_id: int | None = None, via: str = "upload",
           by=None) -> tuple[InboundMail, bool]:
    """(the mail's row, made now). A mail seen before comes back as it was (made False)."""
    if len(raw) > MAX_MAIL:
        raise HTTPException(413, "The mail is over 15 MB")
    msg = email.message_from_bytes(raw, policy=policy.default)
    mid = message_id_of(raw, msg)
    seen = known(db, mid)
    if seen is not None:
        return seen, False
    sender_name, sender = parseaddr(str(msg.get("From") or ""))
    subject = str(msg.get("Subject") or "")[:300]
    to = [a for h in ("To", "Cc", "Delivered-To", "X-Original-To") if msg.get(h)
          for _, a in getaddresses([str(msg.get(h))]) if a]
    row = InboundMail(message_id=mid, sender=(sender or "")[:200], subject=subject, entity_id=entity_id,
                      channel=channel_of(sender), status="new")
    db.add(row)
    try:
        _make(db, row, msg, to, sender_name, sender, entity_id, by)
    except HTTPException as e:
        row.status, row.error = "failed", str(e.detail)[:500]
    db.flush()
    from app.services.audit_service import log_action
    log_action(db, "inbound_mail", performed_by=getattr(by, "id", None), resource_type="inbound_mail",
               resource_id=row.id, details={"via": via, "status": row.status, "channel": row.channel})
    return row, True


def _make(db: Session, row: InboundMail, msg, to: list[str], sender_name: str, sender: str,
          entity_id: int | None, by) -> None:
    code = vacancy_code(to, row.subject)
    v = (db.query(Vacancy).execution_options(skip_scope=True).filter(Vacancy.code == code).first() if code else None)
    if v is not None and entity_id is not None and v.entity_id != entity_id:
        v = None                                        # another company's mailbox
    if v is None:
        row.status = "skipped"
        row.error = (f"No vacancy {code}" if code else "No vacancy tag (V-0003) in the To address or subject")
        return
    row.entity_id, row.vacancy_id = v.entity_id, v.id
    files = []
    for part in msg.iter_attachments():
        fn = part.get_filename() or ""
        if ch.resume_kind(fn):
            data = part.get_content()
            if isinstance(data, str):
                data = data.encode()
            files.append((fn, data, part.get_content_type()))
    body = _body(msg)
    text = "\n".join([ch.text_of(fn, data) for fn, data, _ in files] + [body])
    mine = {a.lower() for a in to}
    if row.channel == "email":                          # the person wrote (or forwarded) it
        mail = (sender or "").lower() or None
        name = sender_name or _name(text)
        phone = _phone(text)
    else:                                               # a portal's alert: the person is in the CV / body
        mail = _email(text, mine | {(sender or "").lower()})
        phone = _phone(text)
        name = _name(text) or (mail.split("@")[0] if mail else None)
    if not (mail or phone):
        row.status, row.error = "failed", "No phone or e-mail of the person in the mail or the resume"
        return
    a, _ = rc.upsert_applicant(db, v.entity_id, name=name or "Unknown", phone=phone, email=mail, source=row.channel,
                               source_detail=f"E-mail: {row.subject}"[:150], by=getattr(by, "id", None))
    row.applicant_id = a.id
    for fn, data, mime in files:
        try:
            ch.validate_resume(fn, data)
        except HTTPException:
            continue
        ch.store_resume(db, a, fn, data, mime)
    post = ch._post_row(db, v, row.channel) if row.channel != "email" else None
    _, new = rc.apply(db, a, v, source=row.channel, channel_post_id=post.id if post else None,
                      by=getattr(by, "id", None))
    if post is not None and post.status not in ch.LIVE + ("closed",):
        post.status = "manual"                          # applicants come from it: it is on that portal
    row.status = "made" if new else "duplicate"


# ─────────────────────────────────────────────── IMAP

def _open(cfg: dict):
    m = imap_factory(cfg.get("host"), int(cfg.get("port") or (993 if cfg.get("ssl", True) else 143)),
                     bool(cfg.get("ssl", True)))
    m.login(cfg.get("user") or "", cfg.get("password") or "")
    typ, _ = m.select(cfg.get("folder") or "INBOX", readonly=True)
    if typ != "OK":
        raise imaplib.IMAP4.error(f"No folder {cfg.get('folder') or 'INBOX'}")
    return m


def test(acc: ChannelAccount | None) -> dict:
    cfg = (acc.config or {}) if acc else {}
    if not cfg.get("host"):
        return {"ok": False, "manual": True, "message": "No mailbox set: give the IMAP host, user and password "
                                                        "(or use the inbound webhook)"}
    try:
        m = _open(cfg)
        m.logout()
        return {"ok": True, "message": f"Signed in to {cfg.get('host')}; folder {cfg.get('folder') or 'INBOX'} opened"}
    except (imaplib.IMAP4.error, OSError) as e:
        return {"ok": False, "message": f"Could not read the mailbox: {str(e)[:200] or type(e).__name__}"}


def poll(db: Session, acc: ChannelAccount, days: int = 7) -> dict:
    """New mails of the last `days` (read-only); each committed on its own."""
    out = {"read": 0, "made": 0, "skipped": 0, "failed": 0}
    try:
        m = _open(acc.config or {})
    except (imaplib.IMAP4.error, OSError) as e:
        acc.status, acc.last_error = "error", f"Could not read the mailbox: {str(e)[:200] or type(e).__name__}"
        db.commit()
        return out
    try:
        since = (date.today() - timedelta(days=days)).strftime("%d-%b-%Y")
        typ, data = m.search(None, "SINCE", since)
        nums = (data[0] or b"").split()[-500:] if typ == "OK" and data else []
        for num in nums:
            if out["read"] >= POLL_LIMIT:
                break
            typ, h = m.fetch(num, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
            head = h[0][1] if typ == "OK" and h and isinstance(h[0], tuple) else b""
            mid = str(email.message_from_bytes(head, policy=policy.default).get("Message-ID") or "").strip()[:300]
            if mid and known(db, mid) is not None:
                continue
            typ, d = m.fetch(num, "(BODY.PEEK[])")
            if typ != "OK" or not d or not isinstance(d[0], tuple):
                continue
            out["read"] += 1
            try:
                row, made = ingest(db, d[0][1], entity_id=acc.entity_id, via="imap")
                db.commit()
            except Exception as e:  # noqa: BLE001  (one bad mail never stops the rest)
                db.rollback()
                log.warning("e-mail-in: a mail failed", exc_info=True)
                raw = d[0][1]
                if known(db, message_id_of(raw)) is None:
                    db.add(InboundMail(message_id=message_id_of(raw), entity_id=acc.entity_id, status="failed",
                                       error=f"{type(e).__name__}"[:500]))
                    db.commit()
                out["failed"] += 1
                continue
            if made:
                key = {"made": "made", "duplicate": "made", "skipped": "skipped"}.get(row.status, "failed")
                out[key] += 1
        acc.status, acc.last_error = "ok", None
        db.commit()
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass
    return out


def poll_all(db: Session) -> dict:
    total = {"accounts": 0, "read": 0, "made": 0, "skipped": 0, "failed": 0}
    accs = (db.query(ChannelAccount).execution_options(skip_scope=True)
            .filter(ChannelAccount.channel == "email", ChannelAccount.enabled == True).all())  # noqa: E712
    for acc in accs:
        if not (acc.config or {}).get("host"):
            continue
        total["accounts"] += 1
        for k, v in poll(db, acc).items():
            total[k] += v
    return total


def account_for_secret(db: Session, secret: str) -> ChannelAccount | None:
    """The enabled e-mail account whose webhook secret this is (compared in constant time)."""
    if not secret or len(secret) > 200:
        return None
    found = None
    for acc in (db.query(ChannelAccount).execution_options(skip_scope=True)
                .filter(ChannelAccount.channel == "email", ChannelAccount.enabled.is_(True))):
        want = str((acc.config or {}).get("webhook_secret") or "")
        if want and hmac.compare_digest(want.encode(), secret.encode()):
            found = acc
    return found
