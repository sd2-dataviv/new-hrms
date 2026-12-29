"""The background jobs (APScheduler): reminders, payroll auto-run, retention, device health, ...

Stage 4: exactly one process runs them.
  - RUN_SCHEDULER=false: start_scheduler() does nothing. The production API containers
    (docker-compose.prod.yml `backend`, any number of uvicorn workers) run with this.
  - RUN_SCHEDULER=true (the default, for plain / dev runs): the process tries to take a
    PostgreSQL advisory lock (SCHEDULER_LOCK_KEY, held on its own connection). Only the holder
    adds the jobs. The others keep a one-job "standby" scheduler that retries the lock every
    LEADER_RETRY_SECONDS, so when the holder stops (its connection closes and PostgreSQL frees
    the lock) another process takes over within a minute. SQLite (unit tests) has no lock.
  - `python -m app.scheduler_main` (the production `scheduler` container) runs the scheduler
    alone, whatever RUN_SCHEDULER says, under the same lock.
Every job reports to services/monitoring.py: job_started(name) before, and
job_finished(name, ok, error) after (heartbeat, and an alert to IT when a job fails).
"""
import functools
import importlib
import threading
import traceback
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import settings

scheduler = BackgroundScheduler(timezone="Asia/Kolkata")

# Any fixed 64-bit number, the same in every HRMS process on this database ("HRMSSCHD").
SCHEDULER_LOCK_KEY = 0x48524D5353434844
LEADER_JOB_ID = "scheduler_leader"
LEADER_RETRY_SECONDS = 60

_lock = None             # the lock this process holds (see _PgLock / _NoLock), or None
_try_lock = None         # () -> a lock or None; set by start_scheduler (tests pass a fake)
_lock_engine = None
_state = threading.Lock()


# ── monitoring (services/monitoring.py, Stage 4 part 2) ────────────────────────
def _report(event: str, *args, **kwargs) -> None:
    """monitoring.job_started / job_finished, if that module exists. Never raises."""
    try:
        monitoring = importlib.import_module("app.services.monitoring")
    except ImportError:
        return
    fn = getattr(monitoring, event, None)
    if fn is None:
        return
    try:
        fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001  monitoring must never stop a job
        print(f"[SCHEDULER] monitoring.{event} failed: {e}")


def _monitored(name: str, fn):
    """Wrap a job: heartbeat before, the outcome after; a failure is printed and reported, not raised."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        _report("job_started", name)
        try:
            result = fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            error = f"{type(e).__name__}: {e}"[:1000]
            print(f"[SCHEDULER] Job {name} failed: {error}")
            traceback.print_exc()
            _report("job_finished", name, ok=False, error=error)
            return None
        _report("job_finished", name, ok=True)
        return result
    return run


def _raise_if(errors: list[str]) -> None:
    """A job with independent parts runs them all, then fails if any part failed."""
    if errors:
        raise RuntimeError("; ".join(errors))


def _run_alerts_job():
    from app.core.database import SessionLocal
    from app.services.alert_service import run_all_alerts

    db = SessionLocal()
    try:
        run_all_alerts(db)
    finally:
        db.close()


def _year_end_job():
    """1 January: carry unused leave into the new year (leave_policy.run_year_end)."""
    from datetime import date

    from app.core.database import SessionLocal
    from app.services import leave_policy
    from app.services.audit_service import log_action

    db = SessionLocal()
    try:
        result = leave_policy.run_year_end(db, date.today().year)
        log_action(db, "leave_year_end", None, {**result, "by": "scheduler"},
                   resource_type="leave_balance", resource_id=result["year"])
    finally:
        db.close()


def _reports_job():
    """Every 5 minutes: e-mail the scheduled timesheet reports that are due."""
    from app.core.database import SessionLocal
    from app.services import timesheet_report

    db = SessionLocal()
    errors = []
    try:
        try:
            timesheet_report.run_due(db)
        except Exception as e:  # noqa: BLE001  (the saved reports below still run)
            db.rollback()
            errors.append(f"timesheet reports: {e}")
        try:
            from app.services import report_builder                # Phase 17 D: saved reports on a schedule
            report_builder.run_due(db)
        except Exception as e:  # noqa: BLE001
            db.rollback()
            errors.append(f"report builder schedules: {e}")
    finally:
        db.close()
    _raise_if(errors)


def _payroll_auto_job():
    """Run payroll: last month for everyone, as drafts for HR to check and finalise."""
    from app.core.database import SessionLocal
    from app.services import payroll_run

    db = SessionLocal()
    try:
        run = payroll_run.auto_run(db)
        print(f"[SCHEDULER] Payroll auto-run {run.month:02d}/{run.year}: {payroll_run.summary(run)}")
    finally:
        db.close()


def _cctv_job():
    """Every minute: CCTV alerts nobody acknowledged, cameras gone silent (roadmap 68)."""
    from app.core.database import SessionLocal
    from app.models.cctv import CctvSource
    from app.services import cctv_alerts

    db = SessionLocal()
    try:
        if db.query(CctvSource.id).first() is not None:
            cctv_alerts.run_minutely(db)
    finally:
        db.close()


def _supplies_job():
    """Daily: reorder points checked again, supplies reminders (§76); only when a store exists."""
    from app.core.database import SessionLocal
    from app.models.supplies import SupplyStore
    from app.services import supplies

    db = SessionLocal()
    try:
        if db.query(SupplyStore.id).execution_options(skip_scope=True).first() is not None:
            print(f"[SCHEDULER] Supplies: {supplies.run_daily(db)}")
    finally:
        db.close()


def _privacy_requests_job():
    """Daily: privacy requests due in 5 days or overdue, HR told once each (§77)."""
    from app.core.database import SessionLocal
    from app.services import privacy_requests

    db = SessionLocal()
    try:
        n = privacy_requests.run_daily(db)
        if n:
            print(f"[SCHEDULER] Privacy requests: {n} reminder(s)")
    finally:
        db.close()


def _devices_job():
    """Every minute: cameras and machines online / offline (Phase 7 A)."""
    from app.core.database import SessionLocal
    from app.services import device_service

    db = SessionLocal()
    try:
        device_service.check_health(db)
    finally:
        db.close()


def _webhooks_job():
    """Every minute: webhook deliveries whose next try is due; the daily dead-letter alert (§66 phase 6)."""
    from app.services import webhooks
    webhooks.retry_due()


def _exits_job():
    """Every 15 minutes: access off for exits whose last day has ended (site time). Phase 13."""
    from app.core.database import SessionLocal
    from app.services import exits

    db = SessionLocal()
    try:
        n = exits.run_due(db)
        if n:
            print(f"[SCHEDULER] Exits: access ended for {n}")
    finally:
        db.close()


def _dues_job():
    """Daily 07:15: the dues brought up to date, reminders (3 days before, on the day, every 3 days overdue),
    the April / October rates review. 26 B."""
    from app.core.database import SessionLocal
    from app.services import statutory_dues

    db = SessionLocal()
    try:
        n = statutory_dues.remind(db)
        if n:
            print(f"[SCHEDULER] Statutory dues: {n} reminder(s)")
        statutory_dues.remind_review(db)
        from app.services import tds_certificates                 # 26 C: May, and the missing ones after 15 June
        tds_certificates.remind(db)
    finally:
        db.close()


def _payouts_job():
    """Every 10 minutes: payouts still processing are asked again (a webhook may be missed). 26 A."""
    from app.core.database import SessionLocal
    from app.services import payouts

    db = SessionLocal()
    try:
        n = payouts.poll(db)
        if n:
            print(f"[SCHEDULER] Payouts: {n} status(es) read")
    finally:
        db.close()


def _gate_job():
    """Every 15 minutes: out on a gate pass past the shift's end (roadmap 33)."""
    from app.core.database import SessionLocal
    from app.services import gate

    db = SessionLocal()
    try:
        gate.check_not_back(db)
    finally:
        db.close()


def _field_job():
    """Every 5 minutes: no location on duty, today's km (roadmap 35 C)."""
    from app.core.database import SessionLocal
    from app.services import field_live

    db = SessionLocal()
    try:
        field_live.check_no_location(db)
    finally:
        db.close()


def _controls_job():
    """Daily after 00:00 UTC: seal the audit log day, snapshot the security checks, verify (roadmap 35 B)."""
    from app.core.database import SessionLocal
    from app.services import controls

    db = SessionLocal()
    try:
        controls.nightly(db)
    finally:
        db.close()


def _controls_catch_up_job():
    """Once after start: the nightly run, if the machine was off at 00:20 UTC (missed days stay missing)."""
    from app.core.database import SessionLocal
    from app.services import controls

    db = SessionLocal()
    try:
        if not controls.done_today(db):
            controls.nightly(db)
    finally:
        db.close()


def _helpdesk_job():
    """Every 15 minutes: helpdesk reminders, escalations, and closing solved tickets. Phase 14 B."""
    from app.core.database import SessionLocal
    from app.services import helpdesk

    db = SessionLocal()
    try:
        n = helpdesk.run_due(db)
        if any(n.values()):
            print(f"[SCHEDULER] Helpdesk: {n}")
    finally:
        db.close()


def _contract_labour_job():
    """Daily: contract labour licences, caps, work orders and the threshold. Roadmap 36 A."""
    from app.core.database import SessionLocal
    from app.services import contract_labour

    db = SessionLocal()
    try:
        n = contract_labour.daily_check(db)
        if n["open"] or n["resolved"]:
            print(f"[SCHEDULER] Contract labour: {n['open']} open, {n['resolved']} resolved")
    except Exception as e:  # noqa: BLE001
        db.rollback()
        print(f"[SCHEDULER] Contract labour check failed: {e}")
    finally:
        db.close()


def _discipline_job():
    """Daily: disciplinary cases: alerts, subsistence allowance lines, closing after the appeal window. 43 B."""
    from app.core.database import SessionLocal
    from app.services import discipline

    db = SessionLocal()
    try:
        n = discipline.daily(db)
        if any(n.values()):
            print(f"[SCHEDULER] Disciplinary cases: {n}")
    except Exception as e:  # noqa: BLE001
        db.rollback()
        print(f"[SCHEDULER] Disciplinary cases failed: {e}")
    finally:
        db.close()


def _boards_job():
    """Daily: each team's month (43 D), leaderboard snapshots of closed periods and the top 3 to the feed; Mondays
    the KPI update summary and reminders. Roadmap 43 C + D."""
    from app.core.database import SessionLocal
    from app.services import kpi_updates, leaderboards

    db = SessionLocal()
    try:
        from app.services import team_efficiency
        try:
            print(f"[SCHEDULER] Team figures: {team_efficiency.nightly(db)}")                          # 43 D
        except Exception as e:  # noqa: BLE001
            db.rollback()
            print(f"[SCHEDULER] Team figures failed: {e}")
        n = leaderboards.month_end(db)
        if any(n.values()):
            print(f"[SCHEDULER] Leaderboards: {n}")
        today = leaderboards.today_of(db)
        try:
            from app.services import missed_day
            print(f"[SCHEDULER] Needs check: {missed_day.tell_needs_check(db, today)}")               # 47 A
        except Exception as e:  # noqa: BLE001
            db.rollback()
            print(f"[SCHEDULER] Needs check failed: {e}")
        if today.weekday() == 0:
            print(f"[SCHEDULER] KPI updates: {kpi_updates.weekly(db, today)}")
            from app.services import office_mode
            print(f"[SCHEDULER] No-punch week: {office_mode.no_punch_week(db, today)}")             # 45 D
    except Exception as e:  # noqa: BLE001
        db.rollback()
        print(f"[SCHEDULER] Leaderboards job failed: {e}")
    finally:
        db.close()


def _agents_job():
    """Daily 07:30: every enabled AI agent runs once, old approvals lapse, HR gets one digest. 47 B."""
    from app.core.database import SessionLocal
    from app.services import agent_runtime

    db = SessionLocal()
    try:
        print(f"[SCHEDULER] AI agents: {agent_runtime.run_due(db)}")
    except Exception as e:  # noqa: BLE001
        db.rollback()
        print(f"[SCHEDULER] AI agents failed: {e}")
    finally:
        db.close()


def _agents_site_hour_job():
    """Every half hour: a site-time AI agent (58, the Attendance Agent) for the sites where it is now its hour."""
    from app.core.database import SessionLocal
    from app.services import agent_runtime

    db = SessionLocal()
    try:
        out = agent_runtime.run_site_hour(db)
        if out:
            print(f"[SCHEDULER] AI agents (site time): {out}")
    except Exception as e:  # noqa: BLE001
        db.rollback()
        print(f"[SCHEDULER] AI agents (site time) failed: {e}")
    finally:
        db.close()


def _assets_job():
    """Daily: warranty / AMC ending, assets held by leavers, acknowledgements outstanding. Phase 14 C."""
    from app.core.database import SessionLocal
    from app.services import assets

    db = SessionLocal()
    try:
        n = assets.run_daily(db)
        if n["sent"]:
            print(f"[SCHEDULER] Assets: {n['sent']} alert(s)")
        from app.services import vault                       # Phase 14 D: document expiry, 60 / 30 / 0 days
        v = vault.run_daily(db)
        if v["sent"]:
            print(f"[SCHEDULER] Documents: {v['sent']} expiry reminder(s)")
        from app.services import salary_holds                # 26 F: holds open 60 days
        h = salary_holds.remind(db)
        if h:
            print(f"[SCHEDULER] Salary holds: {h} reminder(s)")
    finally:
        db.close()


def _recruit_retention_job():
    """Daily: applicants' deletion notices, then deletion when due (roadmap 29 C)."""
    from app.core.database import SessionLocal
    from app.services import recruit_applicants

    db = SessionLocal()
    try:
        n = recruit_applicants.run_retention(db)
        if n["noticed"] or n["erased"]:
            print(f"[SCHEDULER] Hiring retention: {n['noticed']} notice(s), {n['erased']} deleted")
    finally:
        db.close()


def _recruit_embed_job():
    """Hourly: talent pool embeddings for new / changed applicants (roadmap 29 C)."""
    from app.core.database import SessionLocal
    from app.services import talent_pool

    db = SessionLocal()
    try:
        talent_pool.refresh_embeddings(db)
    finally:
        db.close()


def _resume_ocr_job():
    """Every 10 min: photo / scanned resumes the AI could not read yet (roadmap 30 A)."""
    from app.core.database import SessionLocal
    from app.services import resume_parse

    db = SessionLocal()
    try:
        resume_parse.retry_pending(db)
    finally:
        db.close()


def _bill_ocr_job():
    """Every 10 min: expense bills the AI could not read yet (roadmap 34 A)."""
    from app.core.database import SessionLocal
    from app.services import bill_ocr

    db = SessionLocal()
    try:
        bill_ocr.retry_pending(db)
    finally:
        db.close()


def _advances_job():
    """Daily: travel advances still open 30 days after the trip are recovered in payroll. Phase 14 A."""
    from app.core.database import SessionLocal
    from app.services import expenses

    db = SessionLocal()
    try:
        n = expenses.run_due(db)
        if n:
            print(f"[SCHEDULER] Travel advances: {n} sent to payroll recovery")
    finally:
        db.close()


def _journeys_job():
    """Hourly: journey steps that run themselves, due-day reminders, overdue escalations (Phase 11 A)."""
    from app.core.database import SessionLocal
    from app.services import journeys

    db = SessionLocal()
    try:
        out = journeys.run_daily(db)
        from app.services import candidates
        out["offers_expired"] = candidates.expire_offers(db)          # Phase 11 B
        from app.services import probation
        p = probation.run_daily(db)                                     # Phase 12
        out["probation"] = p if any(p.values()) else 0
        from app.services import internship
        n = internship.run_daily(db)                                    # internships (§11)
        out["internships"] = n if any(n.values()) else 0
        from app.services import performance
        pf = performance.run_daily(db)                                  # Phase 15 B: review / PIP reminders
        out["performance"] = pf if any(pf.values()) else 0
        from app.services import surveys
        sv = surveys.run_daily(db)                                      # Phase 16 A: close / next round / open / reminders
        out["surveys"] = sv if any(sv.values()) else 0
        from app.services import job_changes
        j = job_changes.run_daily(db)                                   # Phase 15 D: changes dated today
        out["job_changes"] = j if any(j.values()) else 0
        from app.services import okr
        k = okr.run_daily(db)                                           # Phase 15 C: check-in and 1:1 reminders
        out["okrs"] = k if any(k.values()) else 0
        from app.services import feed
        fd = feed.run_daily(db)                                         # Phase 16 B: birthdays, anniversaries, welcomes
        out["feed"] = fd if any(fd.values()) else 0
        from app.services import benefits
        bn = benefits.run_daily(db)                                     # 28 M: mandatory plans, leavers
        out["benefits"] = bn if any(bn.values()) else 0
        from app.services import learning
        ln = learning.run_daily(db)                                     # 34 J: rules, reminders, renewals
        out["learning"] = ln if any(ln.values()) else 0
        from app.services import access_review
        ar = access_review.run_daily(db)                                # 34 K: access review reminders
        out["access_review"] = ar if any(ar.values()) else 0
        from app.services import exit_playbooks
        xa = exit_playbooks.run_daily(db)                               # 69: absent with no word, retirement due
        out["exit_alerts"] = xa if any(xa.values()) else 0
        from app.services import joiner_documents
        jd = joiner_documents.run_daily(db)                             # Phase 5: overdue joiner documents
        out["joiner_documents"] = jd if any(jd.values()) else 0
        from app.services import disclosures
        dc = disclosures.run_daily(db)                                  # §80 D7: yearly rounds, joiners, reminders
        out["disclosures"] = dc if any(dc.values()) else 0
        if any(out.values()):
            print(f"[SCHEDULER] Journeys: {out}")
    finally:
        db.close()


def _lms_job():
    """Every 15 minutes: the outside LMS's sync when it is due or a retry is due (§75)."""
    from app.core.database import SessionLocal
    from app.services import lms

    db = SessionLocal()
    try:
        run = lms.tick(db)
        if run is not None:
            print(f"[SCHEDULER] LMS sync: {'ok' if run.ok else run.error} {run.counts}")
    finally:
        db.close()


def _day1_job():
    """Every 5 minutes: hire the ready joiners whose day has come (00:05 site time, Phase 11 D)."""
    from app.core.database import SessionLocal
    from app.services import hiring

    db = SessionLocal()
    try:
        out = hiring.run_due(db)
        if out["hired"] or out["failed"]:
            print(f"[SCHEDULER] Day 1: {out['hired']} hired, {out['failed']} not hired")
    finally:
        db.close()


def _interviews_job():
    """Every 10 minutes: interview reminders (day before, 2 h before) and walk-in drive no-shows (roadmap 29 E)."""
    from app.core.database import SessionLocal
    from app.services import recruit_interviews

    db = SessionLocal()
    try:
        out = recruit_interviews.run(db)
        if any(out.values()):
            print(f"[SCHEDULER] Interviews: {out}")
    finally:
        db.close()


def _recruit_mail_job():
    """Every 10 minutes: e-mail-in reads the enabled hiring mailboxes (roadmap 29 F)."""
    from app.core.database import SessionLocal
    from app.services import email_in

    db = SessionLocal()
    try:
        out = email_in.poll_all(db)
        if out["read"]:
            print(f"[SCHEDULER] E-mail-in: {out}")
    finally:
        db.close()


def _referral_bonus_job():
    """Daily: referral bonuses that are due become pay inputs; paid once that month is final (roadmap 29 F)."""
    from app.core.database import SessionLocal
    from app.services import referrals

    db = SessionLocal()
    try:
        out = referrals.run_due(db)
        if any(out.values()):
            print(f"[SCHEDULER] Referral bonuses: {out}")
    finally:
        db.close()


def _approval_sla_job():
    """Every 30 minutes: remind approvers and escalate overdue requests (Phase 10 C)."""
    from app.core.database import SessionLocal
    from app.services import workflow

    db = SessionLocal()
    try:
        out = workflow.run_sla(db)
        if out["reminders"] or out["escalations"]:
            print(f"[SCHEDULER] Approvals: {out['reminders']} reminder(s), {out['escalations']} escalation(s)")
    finally:
        db.close()


def _ai_traces_job():
    """AI-4, daily: traces older than AI_TRACE_DAYS go; yesterday's errors / slowness are told to HR."""
    from app.ai import tracing
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        n = tracing.purge(db)
        if n:
            print(f"[SCHEDULER] Deleted {n} AI trace(s) past AI_TRACE_DAYS")
        alert = tracing.check_health(db)
        if alert:
            print(f"[SCHEDULER] AI alert: {alert['text']}")
        from app.services import ai_chat                      # 51: old chats and files never sent
        gone = ai_chat.purge(db)
        if gone["chats"] or gone["files"]:
            print(f"[SCHEDULER] Deleted {gone['chats']} old AI chat(s) and {gone['files']} unsent file(s)")
    finally:
        db.close()


def _ai_actions_job():
    """60, hourly: AI change cards nobody decided in time are closed and their askers told."""
    from app.core.database import SessionLocal
    from app.services import ai_chat
    db = SessionLocal()
    try:
        r = ai_chat.expire_actions(db)
        if r["expired"] or r["cleared"]:
            print(f"[SCHEDULER] AI change cards: {r}")
    finally:
        db.close()


def _held_files_job():
    """A6: files held while the malware scanner was down are checked now (released, or deleted if infected)."""
    from app.services import filestore
    r = filestore.check_held()
    if r.get("released") or r.get("removed") or r.get("waiting"):
        print(f"[SCHEDULER] Held files: {r}")


def _employment_history_job():
    """§74: daily, each employee row against the employment history (a write that bypassed the ORM)."""
    from app.core.database import SessionLocal
    from app.services import employment_history
    db = SessionLocal()
    try:
        employment_history.reconcile(db)
    finally:
        db.close()


def _photo_retention_job():
    """Daily: delete face pictures older than the days HR set (and, Phase 10 A,
    idempotency records older than a day)."""
    from app.core.database import SessionLocal
    from app.core.idempotency import purge as purge_idempotency
    from app.services import device_service

    db = SessionLocal()
    errors = []
    try:
        try:
            purge_idempotency(db)
            n = device_service.purge_photos(db)
            if n:
                print(f"[SCHEDULER] Deleted {n} face picture(s) past the retention period")
        except Exception as e:  # noqa: BLE001  (the retention rules below still run)
            db.rollback()
            errors.append(f"photo retention: {e}")
        try:
            from app.services import retention                    # Phase 17 C: the data retention rules (legal holds skip)
            out = retention.run_daily(db)
            if any(v for k, v in out.items() if k != "errors"):
                print(f"[SCHEDULER] Retention: {out}")
        except Exception as e:  # noqa: BLE001
            db.rollback()
            errors.append(f"retention: {e}")
        try:
            from app.services import gate                          # 33: late returnables; visitors blanked after 90 days
            gate.check_overdue(db)
            n = gate.blank_old_visitors(db)
            if n:
                print(f"[SCHEDULER] Blanked {n} old visitor record(s)")
        except Exception as e:  # noqa: BLE001
            db.rollback()
            errors.append(f"gate: {e}")
        try:
            from app.services import field, field_live             # 34 I1: trail points past the keep days
            field_live.nightly_days(db)                            # 35 C: yesterday's km per person
            out = field.purge(db)
            if any(out.values()):
                print(f"[SCHEDULER] Field: {out}")
        except Exception as e:  # noqa: BLE001
            db.rollback()
            errors.append(f"field retention: {e}")
        try:
            from app.services import wa_selfservice                # 28 L: what workers typed, blanked after N days
            n = wa_selfservice.blank_old(db)
            if n:
                print(f"[SCHEDULER] Blanked {n} old WhatsApp message(s)")
        except Exception as e:  # noqa: BLE001
            db.rollback()
            errors.append(f"whatsapp retention: {e}")
        try:
            from app.services import candidates, esign             # 28 R: reminders every 3 days, expiry
            out = esign.daily(db, candidates.public_base(None))
            if any(out.values()):
                print(f"[SCHEDULER] E-sign: {out}")
        except Exception as e:  # noqa: BLE001
            db.rollback()
            errors.append(f"e-sign: {e}")
    finally:
        db.close()
    _raise_if(errors)




def _sms_phone_job():
    """Roadmap 23: every 2 minutes, read back from the SMS phone which SMS were delivered / failed."""
    from app.core.database import SessionLocal
    from app.services import messaging
    db = SessionLocal()
    try:
        messaging.refresh_android(db)
    finally:
        db.close()


def _disk_job():
    """Hourly: warn IT / HR when the documents disk is under 10 % free (monitoring throttles to one
    alert a day). Stage 4."""
    try:
        monitoring = importlib.import_module("app.services.monitoring")
    except ImportError:
        return
    check = getattr(monitoring, "check_disk", None)
    if check is not None:
        check()


def _backup_check_job():
    """Hourly: alert when the nightly backup failed, is missing or did not restore (roadmap 31)."""
    try:
        monitoring = importlib.import_module("app.services.monitoring")
    except ImportError:
        return
    check = getattr(monitoring, "check_backup", None)
    if check is not None:
        check()


# ── which process runs the jobs ───────────────────────────────────────────────
class _NoLock:
    """SQLite (unit tests, a laptop): one process by nature, nothing to lock."""

    def alive(self) -> bool:
        return True

    def release(self) -> None:
        pass


class _PgLock:
    """A PostgreSQL session advisory lock, held for as long as its connection stays open."""

    def __init__(self, conn):
        self.conn = conn

    def alive(self) -> bool:
        try:
            self.conn.exec_driver_sql("SELECT 1")
            return True
        except Exception:  # noqa: BLE001  the connection is gone, and with it the lock
            return False

    def release(self) -> None:
        try:
            self.conn.exec_driver_sql(f"SELECT pg_advisory_unlock({SCHEDULER_LOCK_KEY})")
        except Exception:  # noqa: BLE001
            pass
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001
            pass


def _take_db_lock():
    """The scheduler lock, or None when another process holds it (or the database is unreachable)."""
    global _lock_engine
    url = settings.DATABASE_URL
    if url.startswith("sqlite"):
        return _NoLock()
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import NullPool

    if _lock_engine is None:
        # Its own connection, outside the app's pool; autocommit so it never sits "idle in transaction".
        _lock_engine = create_engine(url, poolclass=NullPool, isolation_level="AUTOCOMMIT",
                                     connect_args={"connect_timeout": 10})
    conn = _lock_engine.connect()
    try:
        got = conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": SCHEDULER_LOCK_KEY}).scalar()
    except Exception:
        conn.close()
        raise
    if got:
        return _PgLock(conn)
    conn.close()
    return None


def _leader_tick() -> None:
    """Every LEADER_RETRY_SECONDS: keep the lock (or take it), and run the jobs only while holding it."""
    global _lock
    with _state:
        if _lock is not None:
            if _lock.alive():
                return
            print("[SCHEDULER] Lost the scheduler lock (database connection closed): jobs paused")
            _lock.release()
            _lock = None
            _remove_jobs()
        try:
            lock = _try_lock()
        except Exception as e:  # noqa: BLE001  the database is down: try again next minute
            print(f"[SCHEDULER] Could not check the scheduler lock: {type(e).__name__}: {e}")
            return
        if lock is None:
            return
        _lock = lock
        _add_jobs()
        print("[SCHEDULER] This process runs the jobs (scheduler lock taken)")


def _remove_jobs() -> None:
    for job in scheduler.get_jobs():
        if job.id != LEADER_JOB_ID:
            job.remove()
    _stop_model_links()


def _model_link_job() -> None:
    """2026-11-24: keep a live WebSocket open on each face model (services/model_link.py)."""
    from app.services import model_link
    model_link.supervise()


def _stop_model_links() -> None:
    try:
        from app.services import model_link
        model_link.stop_all()
    except Exception as e:  # noqa: BLE001
        print(f"[SCHEDULER] Could not stop the model links: {type(e).__name__}: {e}")


def _add(fn, job_id: str, name: str | None = None, **kwargs) -> None:
    scheduler.add_job(_monitored(name or job_id, fn), id=job_id, replace_existing=True, **kwargs)


def _add_jobs() -> None:
    _add(_run_alerts_job, "daily_hr_alerts",
         trigger=CronTrigger(hour=settings.ALERT_HOUR, minute=settings.ALERT_MINUTE, timezone="Asia/Kolkata"))
    _add(_year_end_job, "leave_year_end",
         trigger=CronTrigger(month=1, day=1, hour=0, minute=30, timezone="Asia/Kolkata"))
    if settings.PAYROLL_AUTO_RUN_DAY:
        _add(_payroll_auto_job, "payroll_auto_run",
             trigger=CronTrigger(day=min(28, max(1, settings.PAYROLL_AUTO_RUN_DAY)), hour=2, minute=0,
                                 timezone="Asia/Kolkata"),
             max_instances=1, coalesce=True)
    _add(_held_files_job, "held_files_scan", trigger="interval", minutes=5, max_instances=1, coalesce=True)  # 49 A6
    _add(_ai_actions_job, "ai_change_cards", trigger="interval", minutes=60, max_instances=1, coalesce=True)  # 60
    _add(_exits_job, "exits", trigger="interval", minutes=15, max_instances=1, coalesce=True)          # Phase 13
    _add(_payouts_job, "payouts_poll", trigger="interval", minutes=10, max_instances=1, coalesce=True)  # 26 A
    _add(_dues_job, "statutory_dues", trigger=CronTrigger(hour=7, minute=15, timezone="Asia/Kolkata"))  # 26 B
    _add(_supplies_job, "supplies_daily", trigger=CronTrigger(hour=7, minute=0, timezone="Asia/Kolkata"))  # §76
    _add(_privacy_requests_job, "privacy_requests", trigger=CronTrigger(hour=7, minute=30, timezone="Asia/Kolkata"))  # §77
    _add(_journeys_job, "journeys", trigger="interval", minutes=60, max_instances=1, coalesce=True)    # Phase 11 A
    _add(_lms_job, "lms_sync", trigger="interval", minutes=15, max_instances=1, coalesce=True)         # §75
    # Phase 12: plans soon after a start. Timezone-aware: a naive now() is read in the scheduler's
    # zone (IST), so on a UTC server it was 5.5 h in the past and the run was skipped as missed.
    _add(_journeys_job, "journeys_on_start", name="journeys", trigger="date",
         run_date=datetime.now(timezone.utc) + timedelta(minutes=1))
    _add(_day1_job, "day1_hiring", trigger="interval", minutes=5, max_instances=1, coalesce=True)      # Phase 11 D
    _add(_interviews_job, "recruit_interviews", trigger="interval", minutes=10, max_instances=1, coalesce=True)  # 29 E
    _add(_recruit_mail_job, "recruit_email_in", trigger="interval", minutes=10, max_instances=1, coalesce=True)  # 29 F
    _add(_resume_ocr_job, "resume_ocr_retry", trigger="interval", minutes=10, max_instances=1, coalesce=True)  # 30 A
    _add(_bill_ocr_job, "bill_ocr_retry", trigger="interval", minutes=10, max_instances=1, coalesce=True)  # 34 A
    _add(_referral_bonus_job, "referral_bonus", trigger=CronTrigger(hour=6, minute=45, timezone="Asia/Kolkata"))
    _add(_approval_sla_job, "approval_sla", trigger="interval", minutes=30,
         max_instances=1, coalesce=True)                                                                # Phase 10 C
    _add(_devices_job, "device_health", trigger="interval", minutes=1, max_instances=1, coalesce=True)
    _add(_webhooks_job, "webhook_retries", trigger="interval", minutes=1, max_instances=1, coalesce=True)  # §66 6
    _add(_cctv_job, "cctv_minutely", trigger="interval", minutes=1, max_instances=1, coalesce=True)    # 68
    if settings.MODEL_LINK_ENABLED:
        _add(_model_link_job, "model_link", trigger="interval", seconds=15, max_instances=1,
             coalesce=True)                                                                            # 2026-11-24
    _add(_photo_retention_job, "photo_retention", trigger=CronTrigger(hour=3, minute=15, timezone="Asia/Kolkata"))
    _add(_employment_history_job, "employment_history_check",
         trigger=CronTrigger(hour=2, minute=30, timezone="Asia/Kolkata"), max_instances=1, coalesce=True)  # §74
    _add(_employment_history_job, "employment_history_on_start", name="employment_history_check", trigger="date",
         run_date=datetime.now(timezone.utc) + timedelta(minutes=1))                    # §74: seed.py, scripts
    _add(_ai_traces_job, "ai_traces", trigger=CronTrigger(hour=7, minute=30, timezone="Asia/Kolkata"))  # AI-4
    _add(_advances_job, "travel_advances",
         trigger=CronTrigger(hour=6, minute=30, timezone="Asia/Kolkata"))                              # Phase 14 A
    _add(_helpdesk_job, "helpdesk", trigger="interval", minutes=15, max_instances=1, coalesce=True)    # Phase 14 B
    _add(_gate_job, "gate", trigger="interval", minutes=15, max_instances=1, coalesce=True)            # 33
    _add(_field_job, "field_live", trigger="interval", minutes=5, max_instances=1, coalesce=True)     # 35 C
    _add(_controls_job, "security_controls", trigger=CronTrigger(hour=0, minute=20, timezone="UTC"),
         max_instances=1, coalesce=True, misfire_grace_time=6 * 3600)                                   # 35 B
    _add(_controls_catch_up_job, "security_controls_catch_up", trigger="date",
         run_date=datetime.now(timezone.utc) + timedelta(minutes=2))
    _add(_assets_job, "asset_alerts", trigger=CronTrigger(hour=7, minute=0, timezone="Asia/Kolkata"))  # Phase 14 C
    _add(_boards_job, "leaderboards", trigger=CronTrigger(hour=6, minute=50, timezone="Asia/Kolkata"))  # 43 C
    _add(_agents_job, "ai_agents", trigger=CronTrigger(hour=7, minute=30, timezone="Asia/Kolkata"))  # 47 B
    _add(_agents_site_hour_job, "ai_agents_site_time", trigger=CronTrigger(minute="0,30", timezone="UTC"))  # 58
    _add(_discipline_job, "discipline", trigger=CronTrigger(hour=7, minute=5, timezone="Asia/Kolkata"))  # 43 B
    _add(_contract_labour_job, "contract_labour",
         trigger=CronTrigger(hour=7, minute=10, timezone="Asia/Kolkata"))                              # 36 A
    _add(_recruit_retention_job, "recruit_retention",
         trigger=CronTrigger(hour=3, minute=45, timezone="Asia/Kolkata"))                              # 29 C
    _add(_recruit_embed_job, "recruit_embeddings", trigger="interval", minutes=60, max_instances=1,
         coalesce=True)                                                                                 # 29 C
    _add(_reports_job, "timesheet_reports", trigger="interval", minutes=5, max_instances=1, coalesce=True)
    _add(_disk_job, "disk_space", trigger="interval", minutes=60, max_instances=1, coalesce=True)  # Stage 4
    _add(_backup_check_job, "backup_check", trigger="interval", minutes=60, max_instances=1, coalesce=True)  # 31
    _add(_sms_phone_job, "sms_phone_states", trigger="interval", minutes=2, max_instances=1, coalesce=True)
    from app.services import face_watchdog
    if face_watchdog.signed_in():
        # each round reads the default model and its project, so a change on Face Models needs no restart
        _add(face_watchdog.check, "face_model_watchdog", trigger="interval",
             seconds=settings.FACE_WATCHDOG_INTERVAL_SECONDS,
             max_instances=1,      # a restart can take a while; never two at once
             coalesce=True)
    print(f"[SCHEDULER] Jobs on — daily alerts at {settings.ALERT_HOUR:02d}:{settings.ALERT_MINUTE:02d} IST")
    if face_watchdog.signed_in():
        print(f"[SCHEDULER] Face model watchdog every {settings.FACE_WATCHDOG_INTERVAL_SECONDS}s "
              "(for the default model's AI Ecosystem project)")
    else:
        print("[SCHEDULER] Face model watchdog off (set AIE_EMAIL, AIE_PASSWORD)")


def runs_jobs() -> bool:
    """True when this process is the one running the jobs."""
    return _lock is not None and scheduler.running


def start_scheduler(try_lock=None, force: bool = False) -> bool:
    """Start the scheduler in this process (see the module docstring). True if this process runs the jobs.

    try_lock: tests pass a fake; the default is the PostgreSQL advisory lock.
    force: python -m app.scheduler_main, which exists only to run the jobs, ignores RUN_SCHEDULER.
    """
    global _try_lock
    if not (force or settings.RUN_SCHEDULER):
        print("[SCHEDULER] Off in this process (RUN_SCHEDULER=false)")
        return False
    _try_lock = try_lock or _take_db_lock
    scheduler.add_job(_leader_tick, trigger="interval", seconds=LEADER_RETRY_SECONDS, id=LEADER_JOB_ID,
                      replace_existing=True, max_instances=1, coalesce=True)
    if not scheduler.running:
        scheduler.start()
    _leader_tick()                     # now, not in a minute
    if _lock is None:
        print(f"[SCHEDULER] Standing by: another process runs the jobs (this one takes over if it "
              f"stops; checked every {LEADER_RETRY_SECONDS} s)")
    return _lock is not None


def stop_scheduler(wait: bool = False):
    """Stop, and free the lock so another process can take over. wait=True lets a running job finish first."""
    global _lock
    _stop_model_links()
    if scheduler.running:
        scheduler.shutdown(wait=wait)
        print("[SCHEDULER] Stopped")
    with _state:
        if _lock is not None:
            _lock.release()
            _lock = None
