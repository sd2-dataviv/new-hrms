"""
A ZKTeco / eSSL attendance machine, simulated (ADMS "push" protocol, pushver 2.4.1).

It talks to the HRMS exactly as a real SpeedFace / iFace / eSSL machine does:
  1. GET  /iclock/cdata?SN=..&options=all&pushver=2.4.1     -> the server's options (GET OPTION FROM: ...)
  2. POST /iclock/cdata?SN=..&table=ATTLOG&Stamp=..         -> punches, PIN<TAB>time<TAB>status<TAB>verify...
                                                              the server answers "OK: <count>"
  3. GET  /iclock/getrequest?SN=..                          -> heartbeat; "OK" or C:<id>:<command> lines
  4. POST /iclock/devicecmd?SN=..                           -> command results; "OK"
Formats from open-source ADMS servers and ZKTeco's push protocol notes (see docs).

Use it to try the HRMS before a real machine arrives:

    python tools/simulators/zk_device.py --server http://localhost:8031 --sn CQZ7224460123 \\
        --punch 1001 --status in             # the machine's user 1001 checks in now
    python tools/simulators/zk_device.py --server http://localhost:8031 --sn CQZ7224460123 --heartbeat

The machine must be approved on Devices (new machines wait for HR) and the employee's
"Device user ID" must be the PIN.
"""
from __future__ import annotations

import argparse
from datetime import datetime

import httpx

STATUS = {"in": 0, "out": 1, "break_out": 2, "break_in": 3, "ot_in": 4, "ot_out": 5}
VERIFY = {"password": 0, "finger": 1, "card": 4, "face": 15, "palm": 25}


class ZKDevice:
    def __init__(self, server: str, sn: str, pushver: str = "2.4.1", client: httpx.Client | None = None,
                 crlf: bool = False):
        self.base = server.rstrip("/") + "/iclock"
        self.sn, self.pushver = sn, pushver
        self.http = client or httpx.Client(timeout=10, headers={"User-Agent": "iClock Proxy/1.09"})
        self.nl = "\r\n" if crlf else "\n"          # some firmware ends lines with CRLF
        self.stamp = 0
        self.options: dict[str, str] = {}

    def handshake(self) -> dict:
        r = self.http.get(f"{self.base}/cdata", params={"SN": self.sn, "options": "all", "pushver": self.pushver,
                                                         "language": "69", "DeviceType": "att"})
        r.raise_for_status()
        lines = [l for l in r.text.replace("\r\n", "\n").split("\n") if l]
        if not lines or not lines[0].startswith(f"GET OPTION FROM: {self.sn}"):
            raise ValueError(f"Not an ADMS options reply: {r.text[:80]!r}")
        self.options = dict(l.split("=", 1) for l in lines[1:] if "=" in l)
        return self.options

    def push(self, punches: list[tuple[str, datetime, str, str]]) -> int:
        """punches: (pin, local time, status key, verify key). Returns what the server counted."""
        self.stamp += 1
        body = self.nl.join(f"{pin}\t{at:%Y-%m-%d %H:%M:%S}\t{STATUS[st]}\t{VERIFY[vf]}\t0\t0\t0\t0\t0"
                            for pin, at, st, vf in punches) + self.nl
        r = self.http.post(f"{self.base}/cdata", params={"SN": self.sn, "table": "ATTLOG", "Stamp": str(self.stamp)},
                           content=body.encode(), headers={"Content-Type": "text/plain"})
        r.raise_for_status()
        if not r.text.startswith("OK"):
            raise ValueError(f"The server did not accept the punches: {r.text[:80]!r}")
        return int(r.text.split(":", 1)[1]) if ":" in r.text else len(punches)

    def push_operlog(self, pin: str, name: str) -> str:
        r = self.http.post(f"{self.base}/cdata", params={"SN": self.sn, "table": "OPERLOG", "Stamp": "1"},
                           content=f"USER PIN={pin}\tName={name}\tPri=0\tPasswd=\tCard=\tGrp=1{self.nl}".encode())
        return r.text

    def heartbeat(self, info: str | None = None) -> list[str]:
        params = {"SN": self.sn}
        if info:
            params["INFO"] = info
        r = self.http.get(f"{self.base}/getrequest", params=params)
        r.raise_for_status()
        return [] if r.text.strip() == "OK" else [l for l in r.text.splitlines() if l.startswith("C:")]

    def ping(self) -> str:
        return self.http.get(f"{self.base}/ping", params={"SN": self.sn}).text

    def command_result(self, cmd_id: str, cmd: str, ret: int = 0) -> str:
        return self.http.post(f"{self.base}/devicecmd", params={"SN": self.sn},
                              content=f"ID={cmd_id}&Return={ret}&CMD={cmd}".encode()).text


def main():
    ap = argparse.ArgumentParser(description="Simulate a ZKTeco / eSSL machine (ADMS push)")
    ap.add_argument("--server", default="http://localhost:8031")
    ap.add_argument("--sn", default="SIM0000000001")
    ap.add_argument("--punch", help="the machine user's PIN (the employee's Device user ID)")
    ap.add_argument("--status", default="in", choices=sorted(STATUS))
    ap.add_argument("--verify", default="face", choices=sorted(VERIFY))
    ap.add_argument("--at", help="YYYY-MM-DD HH:MM:SS, the machine's local time (default now)")
    ap.add_argument("--heartbeat", action="store_true")
    a = ap.parse_args()
    dev = ZKDevice(a.server, a.sn)
    print("options:", dev.handshake())
    if a.punch:
        at = datetime.strptime(a.at, "%Y-%m-%d %H:%M:%S") if a.at else datetime.now().replace(microsecond=0)
        print("accepted:", dev.push([(a.punch, at, a.status, a.verify)]))
    if a.heartbeat:
        print("commands:", dev.heartbeat("Ver 6.60,12,0,1,192.168.1.20"))


if __name__ == "__main__":
    main()
