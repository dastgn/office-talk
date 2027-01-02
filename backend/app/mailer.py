"""Sending email. App code uses Mailer, so changing provider only touches this file."""

import asyncio
import os
import smtplib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.headerregistry import Address
from email.message import EmailMessage
from functools import lru_cache


@dataclass(frozen=True)
class Email:
    """A plain-text email to one person."""

    to: str
    subject: str
    body: str


class MailError(Exception):
    """The mail server couldn't be reached or refused the email."""


class Mailer(ABC):
    @abstractmethod
    async def send(self, email: Email) -> None:
        """Raises MailError if it can't be sent, or ValueError if the email itself is unsafe."""


class SmtpMailer(Mailer):
    """Sends over plain SMTP with no login or encryption, so only for the local mail catcher."""

    def __init__(self, host: str, port: int, sender: str, timeout: float = 10) -> None:
        self._host = host
        self._port = port
        self._sender = sender
        self._timeout = timeout

    async def send(self, email: Email) -> None:
        message = EmailMessage()
        message["From"] = self._sender
        # Address accepts exactly one address, so "a@x.com, b@x.com" can't add a recipient.
        message["To"] = Address(addr_spec=email.to)
        # EmailMessage refuses line breaks here, so a subject can't add extra headers.
        message["Subject"] = email.subject
        message.set_content(email.body)
        # smtplib blocks while it waits, so it runs in a thread to keep the app responsive.
        await asyncio.to_thread(self._deliver, message)

    def _deliver(self, message: EmailMessage) -> None:
        try:
            with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as smtp:
                smtp.send_message(message)
        except OSError as error:  # Includes every smtplib error.
            raise MailError(f"Couldn't send email through {self._host}:{self._port}") from error


@lru_cache
def get_mailer() -> Mailer:
    """The mailer set up by the MAIL_* environment variables. Endpoints use it with Depends."""
    return SmtpMailer(
        host=os.environ["MAIL_HOST"],
        port=int(os.environ["MAIL_PORT"]),
        sender=os.environ["MAIL_FROM"],
    )
