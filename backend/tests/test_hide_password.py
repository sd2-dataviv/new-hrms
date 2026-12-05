"""secretbox.hide_password (2026-11-24): a camera password holding "@" must not show in pages / the audit log."""
import pytest

from app.services.secretbox import hide_password

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("url,shown", [
    ("rtsp://admin:pass123@192.168.0.12:554/Streaming/Channels/101", "rtsp://admin:***@192.168.0.12:554/Streaming/Channels/101"),
    ("rtsp://admin:Hik@2026@192.168.0.18:554/Streaming/Channels/101", "rtsp://admin:***@192.168.0.18:554/Streaming/Channels/101"),
    ("rtsp://admin:a/b@c@10.0.0.5/x", "rtsp://admin:***@10.0.0.5/x"),
    ("rtsp://admin@10.0.0.5/x", "rtsp://admin@10.0.0.5/x"),          # no password: nothing to hide
    ("rtsp://10.0.0.5/x", "rtsp://10.0.0.5/x"),
    ("", ""), (None, None),
])
def test_hide_password(url, shown):
    assert hide_password(url) == shown
    if url and "Hik@2026" in url:
        assert "2026@" not in hide_password(url) and "Hik" not in hide_password(url)
