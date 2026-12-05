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
factory network or behind a VPN).
"""
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.device import BiometricDevice
from app.services import device_service

router = APIRouter(prefix="/iclock", tags=["Biometric machines (ADMS)"])


def _machine(db: Session, sn: str | None, request: Request) -> BiometricDevice | None:
    if not sn:
        return None
    sn = sn.strip()[:40]
    m = db.query(BiometricDevice).execution_options(skip_scope=True).filter(BiometricDevice.serial == sn).first()
    if m is None:
        m = BiometricDevice(serial=sn, name=f"Machine {sn}", is_active=False)
        db.add(m)
    m.last_seen_at = datetime.utcnow()
    m.last_ip = (request.headers.get("x-real-ip") or (request.client.host if request.client else None) or "")[:60]
    db.commit()
    return m


@router.get("/cdata", response_class=PlainTextResponse)
def handshake(request: Request, SN: str | None = None, db: Session = Depends(get_db)):  # noqa: N803
    m = _machine(db, SN, request)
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
    m = _machine(db, SN, request)
    if m is None:
        return PlainTextResponse("ERROR: no SN", status_code=400)
    body = (await request.body()).decode("utf-8", errors="replace")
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
    _machine(db, SN, request)
    return "OK"


@router.get("/getrequest", response_class=PlainTextResponse)
def heartbeat(request: Request, SN: str | None = None, INFO: str | None = None,  # noqa: N803
              db: Session = Depends(get_db)):
    m = _machine(db, SN, request)
    if m is not None and INFO:
        # INFO=firmware,users,fingerprints,punches,ip,...
        m.info = {**(m.info or {}), "device_info": INFO[:200]}
        db.commit()
    return "OK"


@router.post("/devicecmd", response_class=PlainTextResponse)
def command_result(request: Request, SN: str | None = None, db: Session = Depends(get_db)):  # noqa: N803
    _machine(db, SN, request)
    return "OK"
