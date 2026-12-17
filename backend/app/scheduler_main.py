"""Run the background jobs on their own (Stage 4): the production `scheduler` container.

    python -m app.scheduler_main

The API containers run with RUN_SCHEDULER=false; this process runs the jobs under the same
PostgreSQL advisory lock as app/scheduler.py, so even a second copy of it (or an API process
left with RUN_SCHEDULER=true) never runs a job twice: it stands by and takes over if this one
stops. It ignores RUN_SCHEDULER: running the jobs is all it is for.

Health: while the scheduler runs, the file SCHEDULER_HEARTBEAT_FILE (default
/tmp/hrms-scheduler.alive) is touched every 30 s; the compose healthcheck checks its age.
On SIGTERM (docker stop) a running job is allowed to finish (compose stop_grace_period), then the
lock is freed.
"""
import os
import signal
import threading
import time
from pathlib import Path

HEARTBEAT_FILE = os.environ.get("SCHEDULER_HEARTBEAT_FILE", "/tmp/hrms-scheduler.alive")
HEARTBEAT_SECONDS = 30


def _touch(path: str) -> None:
    try:
        Path(path).write_text(str(int(time.time())))
    except OSError as e:
        print(f"[SCHEDULER] Could not write the heartbeat file {path}: {e}")


def main() -> None:
    # The same imports as the API (every model and service), so a job finds every table it joins.
    import app.main  # noqa: F401
    from app import scheduler as sched

    stop = threading.Event()

    def _on_signal(signum, _frame):
        print(f"[SCHEDULER] Signal {signum}: stopping after the running job (if any) finishes")
        stop.set()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    print("[SCHEDULER] Dedicated scheduler process starting")
    from app.services import key_check          # 48 A2
    key_check.run()
    sched.start_scheduler(force=True)
    try:
        while not stop.is_set():
            if sched.scheduler.running:
                _touch(HEARTBEAT_FILE)
            stop.wait(HEARTBEAT_SECONDS)
    finally:
        sched.stop_scheduler(wait=True)
        try:
            os.remove(HEARTBEAT_FILE)
        except OSError:
            pass


if __name__ == "__main__":
    main()
