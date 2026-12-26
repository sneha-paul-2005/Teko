"""Runs the whole pipeline once, then checks that the data is consistent.

Run from the backend folder:
    python -m app.pipeline.run
    python -m app.pipeline.run --simulate 100 <merchant_id>     (add fake failures first)
"""
import argparse
import uuid
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import Action, AuditLog, Case, Merchant
from app.models.enums import ActionStatus, AuditStage, CaseStatus
from app.pipeline.diagnosis import diagnose_pending, diagnose_unknown_with_ai
from app.pipeline.executor import execute_due
from app.pipeline.policy import decide_pending
from app.simulator.generate_failures import simulate


def run_pipeline(db: Session) -> dict[str, Counter]:
    return {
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
