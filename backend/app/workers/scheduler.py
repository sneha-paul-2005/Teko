"""Runs the pipeline automatically while the API is running.

One repeating job is enough: what must happen, and when, is already saved in Postgres
(actions.scheduled_for and cases.next_action_at), so nothing is lost on a restart.
"""
import logging
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import settings
from app.core.database import SessionLocal
from app.pipeline.run import find_problems, run_pipeline

log = logging.getLogger("uvicorn.error")


def run_cycle() -> None:
    with SessionLocal() as db:
        results = run_pipeline(db)
        done = {title: dict(counts) for title, counts in results.items() if counts}
        log.info("Pipeline run: %s", done or "nothing to do")
        problems = {name: number for name, number in find_problems(db).items() if number}
        if problems:
            log.warning("Consistency problems: %s", problems)


def start_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone=timezone.utc)
    scheduler.add_job(run_cycle, "interval", minutes=settings.scheduler_minutes,
                      next_run_time=datetime.now(timezone.utc),  # also run right at start-up
                      max_instances=1, coalesce=True)
    scheduler.start()
    return scheduler
