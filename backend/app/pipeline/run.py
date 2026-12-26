"""Runs the whole pipeline once, then checks that the data is consistent.

Run from the backend folder:
    python -m app.pipeline.run
    python -m app.pipeline.run --simulate 100 <merchant_id>     (add fake failures first)
"""
import argparse
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import Action, AuditLog, Case, Merchant
from app.models.enums import ActionStatus, AuditActor, AuditStage, CaseStatus
from app.pipeline.auditor import record
from app.pipeline.diagnosis import diagnose_pending, diagnose_unknown_with_ai
from app.pipeline.executor import execute_due
from app.pipeline.policy import decide_pending
from app.simulator.generate_failures import simulate


LOCK_ID = 7_451_001  # any fixed number; it names our lock inside Postgres


@contextmanager
def only_one_runner(db: Session):
    """Stops the scheduler and a manual run from processing the same cases at the same time."""
    engine = db.get_bind()
    if engine.dialect.name != "postgresql":
        yield True
        return
    with engine.connect() as connection:
        got_it = connection.scalar(text("SELECT pg_try_advisory_lock(:id)"), {"id": LOCK_ID})
        try:
            yield got_it
        finally:
            if got_it:
                connection.scalar(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})


def follow_up_unpaid(db: Session, now: datetime | None = None) -> Counter:
    """Cases we acted on, whose waiting time is over without payment, go back for a new decision.
    The policy engine closes them once the attempt limit is reached."""
    now = now or datetime.now(timezone.utc)
    cases = db.scalars(select(Case).where(Case.status == CaseStatus.acted,
                                          Case.next_action_at <= now)).all()
    for case in cases:
        case.status = CaseStatus.diagnosed
        case.next_action_at = None
        record(db, case, AuditStage.system, AuditActor.system, "follow_up",
               f"No payment after attempt {case.retry_count}")
    db.commit()
    return Counter({"unpaid": len(cases)}) if cases else Counter()


def run_pipeline(db: Session) -> dict[str, Counter]:
    with only_one_runner(db) as allowed:
        if not allowed:
            return {"Skipped": Counter({"another run is in progress": 1})}
        return {
            "Follow-ups": follow_up_unpaid(db),
            "Diagnosis (rules)": diagnose_pending(db),
            "Diagnosis (AI)": diagnose_unknown_with_ai(db),
            "Decisions": decide_pending(db),
            "Actions": execute_due(db),
        }


def find_problems(db: Session) -> dict[str, int]:
    """Each number should be zero."""
    def count(query) -> int:
        return db.scalar(select(func.count()).select_from(query.subquery()))

    def without_log(stage: AuditStage):
        logged = select(AuditLog.case_id).where(AuditLog.stage == stage, AuditLog.case_id.is_not(None))
        return select(Case.id).where(Case.id.not_in(logged))

    waiting = select(Action.case_id).where(Action.status == ActionStatus.scheduled)
    return {
        "cases stuck before a decision": count(select(Case.id).where(
            Case.status.in_((CaseStatus.received, CaseStatus.diagnosed)))),
        "cases missing an ingestion log": count(without_log(AuditStage.ingestion)),
        "cases missing a diagnosis log": count(without_log(AuditStage.diagnosis)),
        "cases missing a decision log": count(without_log(AuditStage.policy)),
        "cases with two actions waiting": count(waiting.group_by(Action.case_id).having(func.count() > 1)),
        "decided cases with nothing scheduled": count(select(Case.id).where(
            Case.status == CaseStatus.decided, Case.id.not_in(waiting))),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the recovery pipeline")
    parser.add_argument("merchant_id", nargs="?", type=uuid.UUID)
    parser.add_argument("--simulate", type=int, default=0, help="add this many fake failures first")
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.simulate:
            merchant = db.get(Merchant, args.merchant_id) if args.merchant_id else None
            if not merchant:
                raise SystemExit("Give a valid merchant ID to simulate failures")
            print(f"Simulated {args.simulate} events: {dict(simulate(db, merchant, args.simulate))}")

        for title, counts in run_pipeline(db).items():
            print(f"{title}: {sum(counts.values())}")
            for name, number in counts.most_common():
                print(f"    {name}: {number}")

        problems = {name: number for name, number in find_problems(db).items() if number}
        print("Checks: all passed" if not problems else f"Checks FAILED: {problems}")


if __name__ == "__main__":
    main()
