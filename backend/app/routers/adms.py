"""
ZKTeco / eSSL "ADMS" push (Phase 7 A): biometric machines and turnstiles send
their punches here by themselves. Set the machine's "Cloud server" / ADMS
address to this server (port 80/443, or the HRMS address) and it calls:

  GET  /iclock/cdata?SN=...&options=all      first contact: we answer the machine's options
  POST /iclock/cdata?SN=...&table=ATTLOG     punches, one per line (PIN, time, status, verify, ...)
  POST /iclock/cdata?SN=...&table=OPERLOG    operator log (ignored)
  GET  /iclock/getrequest?SN=...             heartbeat; we have no commands ("OK")
  GET  /iclock/ping?SN=...                   backup heartbeat during big uploads ("OK")
  POST /iclock/devicecmd?SN=...              command results ("OK")

A machine HRMS doesn't know is added as *waiting* (Devices -> Biometric):
nothing it sends counts until HR gives it a site and turns it on; it then
sends its punches again from its last stamp. The protocol has no password, so
only a known, active serial number is accepted (keep the machines on the
factory network or behind a VPN). New serials are capped: at most MAX_WAITING
waiting at once (seen in the last day) and NEW_PER_IP_PER_HOUR from one address;
a new serial is letters, digits, '.', '_' or '-'; refusals are logged.
"""
import logging
import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limit import client_ip
from app.models.device import BiometricDevice
from app.services import device_service

router = APIRouter(prefix="/iclock", tags=["Biometric machines (ADMS)"])
logger = logging.getLogger(__name__)

MAX_WAITING = 20                 # unknown machines waiting for HR at once
WAITING_FRESH = timedelta(hours=24)   # a real machine polls every few seconds; older ones don't fill the cap
SERIAL = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
NEW_PER_IP_PER_HOUR = 5          # new serials one address may announce in an hour
MAX_BODY_BYTES = 10 * 1024 * 1024
_new_by_ip: dict[str, deque] = {}
_lock = threading.Lock()


class Refused(Exception):
    pass


def _may_add(ip: str) -> bool:
    now = time.monotonic()
    with _lock:
        seen = _new_by_ip.setdefault(ip, deque())
        while seen and now - seen[0] > 3600:
            seen.popleft()
        if len(seen) >= NEW_PER_IP_PER_HOUR:
            return False
        seen.append(now)
        return True


def _machine(db: Session, sn: str | None, request: Request) -> BiometricDevice | None:
    """The machine by serial; an unknown one is added as waiting (within the caps), else Refused."""
    if not sn:
        return None
    sn = sn.strip()[:40]
    ip = (client_ip(request) or "")[:60]
    m = db.query(BiometricDevice).execution_options(skip_scope=True).filter(BiometricDevice.serial == sn).first()
    if m is None:
        if not SERIAL.match(sn):
            logger.warning("ADMS: refused malformed serial %r from %s", sn, ip)
            raise Refused()
        waiting = (db.query(func.count(BiometricDevice.id)).execution_options(skip_scope=True)
                   .filter(BiometricDevice.is_active == False, BiometricDevice.location_id.is_(None),  # noqa: E712
                           BiometricDevice.last_seen_at >= datetime.utcnow() - WAITING_FRESH).scalar())
        if waiting >= MAX_WAITING or not _may_add(ip):
            logger.warning("ADMS: refused unknown serial %r from %s (%d waiting)", sn, ip, waiting)
            raise Refused()
        logger.info("ADMS: new machine %r from %s, waiting for HR", sn, ip)
        m = BiometricDevice(serial=sn, name=f"Machine {sn}", is_active=False)
        db.add(m)
    m.last_seen_at = datetime.utcnow()
    m.last_ip = ip
    db.commit()
    return m


def _refused() -> PlainTextResponse:
    return PlainTextResponse("ERROR: unknown machine", status_code=403)


@router.get("/cdata", response_class=PlainTextResponse)
def handshake(request: Request, SN: str | None = None, db: Session = Depends(get_db)):  # noqa: N803
    try:
        m = _machine(db, SN, request)
    except Refused:
        return _refused()
    if m is None:
        return PlainTextResponse("ERROR: no SN", status_code=400)
    stamp = m.attlog_stamp if m.is_active and m.attlog_stamp else "0" if m.is_active else "9999"
    lines = [f"GET OPTION FROM: {m.serial}", f"ATTLOGStamp={stamp}", "OPERLOGStamp=9999", "ATTPHOTOStamp=None",
             "ErrorDelay=60", "Delay=30", "TransTimes=00:00;14:05", "TransInterval=1",
             "TransFlag=TransData AttLog", "Realtime=1", "Encrypt=None",
             "ServerVer=2.4.1", "PushProtVer=2.4.1"]       # Phase 9: pushver 2.4 firmware needs ServerVer
    return "\n".join(lines) + "\n"


@router.post("/cdata", response_class=PlainTextResponse)
async def upload(request: Request, SN: str | None = None, table: str | None = None,  # noqa: N803
                 Stamp: str | None = None, db: Session = Depends(get_db)):  # noqa: N803
    try:
        m = _machine(db, SN, request)
    except Refused:
        return _refused()
    if m is None:
        return PlainTextResponse("ERROR: no SN", status_code=400)
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        logger.warning("ADMS: refused a %d-byte upload from %s", len(raw), m.serial)
        return PlainTextResponse("ERROR: too large", status_code=413)
    body = raw.decode("utf-8", errors="replace")
    if (table or "").upper() != "ATTLOG":
        return "OK"
    rows = device_service.parse_attlog(body)
    if not m.is_active:                     # waiting for HR: not counted (the machine resends later)
        info = dict(m.info or {})
        info["waiting_punches"] = int(info.get("waiting_punches") or 0) + len(rows)
        m.info = info
        db.commit()
        return f"OK: {len(rows)}"
    for r in sorted(rows, key=lambda r: r["at"]):
        device_service.machine_punch(db, m, r["pin"], r["at"], device_service.ZK_STATUS.get(r["status"]))
    if Stamp:
        m.attlog_stamp = Stamp[:30]
    db.commit()
    return f"OK: {len(rows)}"


@router.get("/ping", response_class=PlainTextResponse)
def ping(request: Request, SN: str | None = None, db: Session = Depends(get_db)):  # noqa: N803
    """Phase 9: the backup heartbeat some firmware sends during a big upload (no commands here)."""
    try:
        _machine(db, SN, request)
    except Refused:
        return _refused()
    return "OK"


@router.get("/getrequest", response_class=PlainTextResponse)
def heartbeat(request: Request, SN: str | None = None, INFO: str | None = None,  # noqa: N803
              db: Session = Depends(get_db)):
    try:
        m = _machine(db, SN, request)
    except Refused:
        return _refused()
    if m is not None and INFO:
        # INFO=firmware,users,fingerprints,punches,ip,...
        m.info = {**(m.info or {}), "device_info": INFO[:200]}
        db.commit()
    return "OK"


@router.post("/devicecmd", response_class=PlainTextResponse)
def command_result(request: Request, SN: str | None = None, db: Session = Depends(get_db)):  # noqa: N803
    try:
        _machine(db, SN, request)
    except Refused:
        return _refused()
    return "OK"
