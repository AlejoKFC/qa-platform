"""Long-running process that sends the daily reports (the `reporter` service in Docker).

It wakes up every minute and calls run_scheduled, which is idempotent. A loop is simpler to run
and debug than cron inside a container; in production this would be a cron job or a scheduled
cloud task calling `python -m app.cli send-reports`.
"""

import logging
import time

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.reports.mailer import EmailError, SmtpSender
from app.reports.service import run_scheduled

CHECK_EVERY_SECONDS = 60
log = logging.getLogger("reporter")


def run_forever() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = get_settings()
    log.info(
        "Daily reports at %s (%s). Checking every %ss.",
        settings.report_send_time,
        settings.report_timezone,
        CHECK_EVERY_SECONDS,
    )
    while True:
        try:
            sender = SmtpSender(settings)
            with SessionLocal() as db:
                for result in run_scheduled(db, sender, settings):
                    if result.outcome in ("sent", "failed", "gave_up"):
                        log.info("%s: %s", result.campaign, result.outcome)
        except EmailError as error:
            log.error("%s", error)
        except Exception:  # keep the process alive; the next minute retries
            log.exception("Report run failed")
        time.sleep(CHECK_EVERY_SECONDS)
