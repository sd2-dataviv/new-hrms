"""Make the client's SOP settings (roadmap §82): hiring, probation, the onboarding steps, the exit interview form,
retirement ages and the yearly disclosures. It lists the changes first; nothing is saved without --apply, and
running it again changes nothing. Every applied area is in the audit log under the --by person.

On the server (docs/RUNBOOK.md section 13a):
    ./deploy/hrms.sh exec backend python scripts/sop_settings.py                                 # what would change
    ./deploy/hrms.sh exec backend python scripts/sop_settings.py --apply --by <full-HR person's email>
    --entity <id or name>   when the server has no Jamaican company or more than one
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The client's SOP settings: a dry run unless --apply.")
    ap.add_argument("--entity", help="the company's id or name (default: the only Jamaican one)")
    ap.add_argument("--by", help="email of the full-HR person the audit names (needed with --apply)")
    ap.add_argument("--apply", action="store_true", help="save the changes")
    a = ap.parse_args(argv)

    import app.models  # noqa: F401  (registers every table)
    from app.core.database import SessionLocal
    from app.services import sop_settings as sop

    db = SessionLocal()
    try:
        ent = sop.pick_entity(db, a.entity)
        out = sop.run(db, ent, sop.check_by(db, a.by) if a.apply else None)
    except ValueError as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 2
    finally:
        db.rollback()
        db.close()
    print(sop.report(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
