"""
A CCTV camera + face model, simulated: posts recognitions to the HRMS exactly like
the face model's attendance client (../Attendence/face utils/attendance_client.py).

  POST /api/attendance/detected     header X-Webhook-Secret
  {"email", "name", "confidence", "timestamp", "seen_at", "liveness", "camera_id", "camera_name", "photo"}

The camera_id must match a camera on Devices (its "model camera id"), which tells the
HRMS the site and whether the camera is an entry or an exit. An unknown face (an email
the HRMS doesn't know) lands in Devices → Unmatched faces.

    python tools/simulators/cctv_face_model.py --server http://localhost:8031 \\
        --secret e2e-webhook-secret --camera gate-1 --email alice@company.com
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone

import httpx

# A tiny valid JPEG (1x1 grey), standing in for the face crop
TINY_JPEG = base64.b64encode(bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a"
    "1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f"
    "0000010501010101010100000000000000000102030405060708090a0bffc400b5100002010303020403050504040000017d010203"
    "00041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a343536373839"
    "3a434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4"
    "a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9fa"
    "ffda0008010100003f00fbd3ffd9")).decode()


class FaceModel:
    def __init__(self, server: str, secret: str, client: httpx.Client | None = None):
        self.url = server.rstrip("/") + "/api/attendance/detected"
        self.secret = secret
        self.http = client or httpx.Client(timeout=10)

    def seen(self, email: str, camera_id: str, *, name: str | None = None, camera_name: str | None = None,
             at: datetime | None = None, confidence: float = 0.93, liveness: float | None = 0.97,
             photo: bool = True) -> httpx.Response:
        at = (at or datetime.now(timezone.utc)).astimezone(timezone.utc)
        body = {"email": email, "name": name, "confidence": confidence, "timestamp": at.isoformat(),
                "seen_at": at.isoformat(), "liveness": liveness, "camera_id": camera_id,
                "camera_name": camera_name or camera_id, "photo": TINY_JPEG if photo else None}
        return self.http.post(self.url, json=body, headers={"X-Webhook-Secret": self.secret})


def main():
    ap = argparse.ArgumentParser(description="Simulate a CCTV camera's face recognition")
    ap.add_argument("--server", default="http://localhost:8031")
    ap.add_argument("--secret", required=True, help="ATTENDANCE_WEBHOOK_SECRET or the face server's secret")
    ap.add_argument("--camera", required=True, help="the camera's model camera id (Devices page)")
    ap.add_argument("--email", required=True)
    ap.add_argument("--name")
    a = ap.parse_args()
    r = FaceModel(a.server, a.secret).seen(a.email, a.camera, name=a.name)
    print(r.status_code, r.text[:300])


if __name__ == "__main__":
    main()
