"""Email (SMTP) and SMS (MSG91) from the control plane. CP_DEV=true: nothing is sent; the text goes to the log."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

import httpx

from cp import config

log = logging.getLogger("cp.notify")


def email(to: str, subject: str, text: str) -> bool:
    s = config.settings
    if s.dev or not (s.smtp_user and s.smtp_password):
        log.info("(dev) email to %s: %s: %s", to, subject, text)
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = f"{s.smtp_from_name} <{s.smtp_user}>", to, subject
    msg.set_content(text)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
        smtp.starttls()
        smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)
    return True


def sms_code(phone: str, code: str, transport=None) -> bool:
    s = config.settings
    if s.dev or not (s.msg91_authkey and s.msg91_template):
        log.info("(dev) SMS code for %s: %s", phone, code)
        return False
    r = httpx.post(f"{s.msg91_url}/api/v5/flow", json={"template_id": s.msg91_template, "short_url": "0",
                                                       "recipients": [{"mobiles": phone.lstrip("+"), "otp": code}]},
                   headers={"authkey": s.msg91_authkey}, timeout=15, transport=transport)
    return r.status_code < 300
