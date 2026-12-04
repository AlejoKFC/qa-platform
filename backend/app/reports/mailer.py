"""Email delivery. The service depends on the EmailSender protocol, so tests use a fake sender
and production can swap SMTP for an API provider (SendGrid, SES) without touching the report."""

import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings
from app.reports.render import RenderedEmail


class EmailError(Exception):
    pass


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


def build_message(email: RenderedEmail, sender: str, recipients: list[str]) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = email.subject
    message["From"] = sender
    # Recipients go in Bcc so people outside the team never see each other's addresses.
    message["To"] = sender
    message["Bcc"] = ", ".join(recipients)
    message.set_content(email.text)
    message.add_alternative(email.html, subtype="html")
    return message


class SmtpSender:
    def __init__(self, settings: Settings) -> None:
        if not settings.smtp_host:
            raise EmailError("SMTP is not configured (set SMTP_HOST)")
        self._settings = settings

    def send(self, message: EmailMessage) -> None:
        s = self._settings
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds) as smtp:
                if s.smtp_starttls:
                    smtp.starttls()
                if s.smtp_username:
                    smtp.login(s.smtp_username, s.smtp_password)
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as error:
            # The message never includes the password; only the error type and host.
            raise EmailError(f"Could not send through {s.smtp_host}: {error}") from error
