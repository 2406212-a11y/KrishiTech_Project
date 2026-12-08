"""Email adapter: console (development), smtp (real provider, chosen in Phase 8) or off.

In console mode the message is logged and kept in an in-memory outbox (tests read it). It is
refused in production by Settings validation, so reset links never land in production logs.
"""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings, get_settings

log = logging.getLogger("krishitech.email")


@dataclass(frozen=True)
class OutgoingEmail:
    to: str
    subject: str
    text: str


class EmailSender(Protocol):
    def send(self, message: OutgoingEmail) -> bool: ...


class ConsoleEmailSender:
    outbox: list[OutgoingEmail] = []

    def send(self, message: OutgoingEmail) -> bool:
        ConsoleEmailSender.outbox.append(message)
        log.warning(
            "EMAIL_MODE=console (development only) to=%s subject=%s\n%s",
            message.to,
            message.subject,
            message.text,
        )
        return True


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        self.s = settings

    def send(self, message: OutgoingEmail) -> bool:
        msg = EmailMessage()
        msg["From"] = self.s.email_from
        msg["To"] = message.to
        msg["Subject"] = message.subject
        msg.set_content(message.text)
        try:
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                if self.s.smtp_username:
                    smtp.login(self.s.smtp_username, self.s.smtp_password)
                smtp.send_message(msg)
            return True
        except (OSError, smtplib.SMTPException):
            log.exception("email send failed")
            return False


class DisabledEmailSender:
    def send(self, message: OutgoingEmail) -> bool:
        log.info("EMAIL_MODE=off: email to %s not sent", message.to)
        return False


def get_email_sender() -> EmailSender:
    s = get_settings()
    if s.email_mode == "smtp":
        return SmtpEmailSender(s)
    if s.email_mode == "console":
        return ConsoleEmailSender()
    return DisabledEmailSender()
