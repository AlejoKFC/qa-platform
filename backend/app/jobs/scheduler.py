"""Long-running process for the scheduled jobs (the `scheduler` service in Docker).

Every minute it checks, in order:
1. the nightly evaluation (EVALUATION_TIME, default 02:00);
2. Slack alerts for new high-severity cases (campaigns with a webhook);
3. the daily email report (REPORT_SEND_TIME, default 07:00).
Both are idempotent, so restarts and the one-minute loop never repeat work. A loop is simpler to
run and debug than cron inside a container; in production each job would be a scheduled task
calling the same functions.
"""

import logging
import time

from app.ai.providers import get_provider
from app.alerts import slack
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.jobs.nightly import run_nightly_evaluation
from app.reports.mailer import EmailError, SmtpSender
from app.reports.service import run_scheduled

CHECK_EVERY_SECONDS = 60
log = logging.getLogger("scheduler")


def tick() -> None:
    settings = get_settings()
    with SessionLocal() as db:
        run = run_nightly_evaluation(db, lambda: get_provider(settings), settings)
        if run is not None:
            log.info("Nightly evaluation %s: %s", run.status, run.summary)
    with SessionLocal() as db:
        posted = slack.notify_all(db, slack.HttpSlackSender(), settings.app_base_url)
        if posted:
            log.info("Slack alerts posted: %s", posted)
    try:
        sender = SmtpSender(settings)
    except EmailError as error:
        log.error("%s", error)
        return
    with SessionLocal() as db:
        for result in run_scheduled(db, sender, settings):
            if result.outcome in ("sent", "failed", "gave_up"):
                log.info("Daily report %s: %s", result.campaign, result.outcome)


def run_forever() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = get_settings()
    log.info(
        "Nightly evaluation at %s and daily reports at %s (%s). Checking every %ss.",
        settings.evaluation_time,
        settings.report_send_time,
        settings.report_timezone,
        CHECK_EVERY_SECONDS,
    )
    while True:
        try:
            tick()
        except Exception:  # keep the process alive; the next minute retries
            log.exception("Scheduler tick failed")
        time.sleep(CHECK_EVERY_SECONDS)
