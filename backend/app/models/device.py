"""
Attendance devices (Phase 7 A): CCTV cameras first, then biometric machines.

  FaceServer        a face model (System Console -> Settings): its URL, API key, its own webhook secret; one is the
                    default (cameras and sites without their own model, the Face Attendance page)
  Camera            an IP camera: site, server, direction (entry / exit / both / watch), RTSP address
  DeviceOutage      a camera or machine that stopped sending: from when to when
  BiometricDevice   a ZKTeco / eSSL machine or turnstile pushing punches (ADMS), by serial number
  UnmatchedFace     a detection whose e-mail is no employee's: HR links it or ignores it
  FaceAlias         a face-model e-mail linked to an employee from the review list

Secrets (API keys, webhook secrets, RTSP addresses with passwords) are stored
encrypted (services/secretbox.py).
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base

DIRECTIONS = ("entry", "exit", "both", "watch")
DIRECTION_LABELS = {"entry": "Entry (check-in)", "exit": "Exit (check-out)", "both": "Both (by time of day)",
                    "watch": "Watch only (no attendance)"}


class FaceServer(Base):
    __tablename__ = "face_servers"

    id              = Column(Integer, primary_key=True, index=True)
    name            = Column(String(100), nullable=False, unique=True)
    url             = Column(String(300), nullable=False)
    api_key_enc     = Column(Text, nullable=True)
    secret_enc      = Column(Text, nullable=False)          # the X-Webhook-Secret this server sends
    location_ids    = Column(JSON, nullable=False, default=list)   # the sites it serves
    is_active       = Column(Boolean, nullable=False, default=True)
    online          = Column(Boolean, nullable=True)
    last_check_at   = Column(DateTime, nullable=True)
    last_error      = Column(String(300), nullable=True)
    info            = Column(JSON, nullable=True)           # its /api/v1/health answer
    is_default      = Column(Boolean, nullable=False, default=False)
    camera_url_enc  = Column(Text, nullable=True)           # a typed live-view camera (from before the camera list)
    live_camera_id  = Column(Integer, nullable=True)        # the live view's camera (Devices -> Cameras); none = CAMERA_URL
    aie_project_id  = Column(String(100), nullable=True)    # the watchdog restarts this AI Ecosystem project
    gateway_url     = Column(String(300), nullable=True)    # §78 L: the site's WHEP video gateway (e.g. MediaMTX)
    gateway_secret_enc = Column(Text, nullable=True)        # its sign-in ("user:password" or a token), sealed
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)


class Camera(Base):
    __tablename__ = "cameras"

    id              = Column(Integer, primary_key=True, index=True)
    name            = Column(String(100), nullable=False)
    server_id       = Column(Integer, ForeignKey("face_servers.id", ondelete="SET NULL"), nullable=True)
    location_id     = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    direction       = Column(String(6), nullable=False, default="both")
    url_enc         = Column(Text, nullable=True)           # the RTSP address (with its password)
    model_camera_id = Column(String(100), nullable=True, index=True)   # its id on the face-model server
    live_path       = Column(String(120), nullable=True)    # §78 L: its stream name on the video gateway
    is_active       = Column(Boolean, nullable=False, default=True)
    state           = Column(String(14), nullable=True)     # running / connecting / reconnecting / error / stopped / missing
    last_frame_at   = Column(DateTime, nullable=True)       # UTC
    people_now      = Column(JSON, nullable=True)
    last_error      = Column(String(300), nullable=True)
    last_error_code = Column(String(20), nullable=True)     # roadmap 25: unreachable / auth_failed / ... from the model
    next_try_at     = Column(DateTime, nullable=True)       # UTC; when the model tries a camera that won't open again
    offline_since   = Column(DateTime, nullable=True)       # UTC; set while an outage is open
    min_score       = Column(Float, nullable=True)          # §77: face match threshold here; null = the setting
    created_at      = Column(DateTime, nullable=False, default=datetime.utcnow)

    server   = relationship("FaceServer")
    location = relationship("Location")


class BiometricDevice(Base):
    __tablename__ = "biometric_devices"

    id            = Column(Integer, primary_key=True, index=True)
    serial        = Column(String(40), nullable=False, unique=True, index=True)   # the machine's SN
    name          = Column(String(100), nullable=True)
    kind          = Column(String(12), nullable=False, default="zkteco")         # zkteco / essl / turnstile / other
    location_id   = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    direction     = Column(String(6), nullable=False, default="both")
    is_active     = Column(Boolean, nullable=False, default=False)               # new machines wait for HR
    last_seen_at  = Column(DateTime, nullable=True)                              # UTC
    last_ip       = Column(String(60), nullable=True)
    attlog_stamp  = Column(String(30), nullable=True)                            # the machine's ATTLOG stamp
    offline_since = Column(DateTime, nullable=True)
    info          = Column(JSON, nullable=True)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)

    location = relationship("Location")


class DeviceOutage(Base):
    __tablename__ = "device_outages"

    id           = Column(Integer, primary_key=True, index=True)
    camera_id    = Column(Integer, ForeignKey("cameras.id", ondelete="CASCADE"), nullable=True, index=True)
    biometric_id = Column(Integer, ForeignKey("biometric_devices.id", ondelete="CASCADE"), nullable=True, index=True)
    location_id  = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True)
    started_at   = Column(DateTime, nullable=False)          # UTC: the last picture / heartbeat
    ended_at     = Column(DateTime, nullable=True)
    reason       = Column(String(300), nullable=True)

    camera    = relationship("Camera")
    biometric = relationship("BiometricDevice")


class UnmatchedFace(Base):
    __tablename__ = "unmatched_faces"

    id          = Column(Integer, primary_key=True, index=True)
    email       = Column(String(120), nullable=False, index=True)
    name        = Column(String(120), nullable=True)
    camera_id   = Column(Integer, ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    seen_at     = Column(DateTime(timezone=True), nullable=False)
    photo_path  = Column(String(400), nullable=True)
    status      = Column(String(8), nullable=False, default="open")     # open / linked / ignored
    # not "employee_id": an open one belongs to nobody yet, and the scope filter would hide it
    linked_employee_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    location_id = Column(Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)   # the camera's site
    decided_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)

    camera = relationship("Camera")


class FaceAlias(Base):
    __tablename__ = "face_aliases"

    id          = Column(Integer, primary_key=True, index=True)
    email       = Column(String(120), nullable=False, unique=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by  = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
