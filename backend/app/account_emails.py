"""Verification links and the emails that sign-up and "Resend" send. Never log a token."""

import hashlib
import logging
import os
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.mailer import Email, Mailer, MailError
from app.models import EmailToken, User

# Where people open the site. Links in emails start with this.
APP_URL = os.environ["APP_URL"]

VERIFY_EMAIL = "verify_email"
LINK_LIFETIME = timedelta(hours=24)
EMAIL_GAP = timedelta(minutes=1)

logger = logging.getLogger(__name__)


def hash_token(token: str) -> str:
    """A fast hash is enough: unlike a password, 32 random bytes can't be guessed."""
    return hashlib.sha256(token.encode()).hexdigest()


async def cancel_links(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Lock the user's row first. Everything that changes links does, so they can't clash."""
    await session.execute(
        delete(EmailToken).where(EmailToken.user_id == user_id, EmailToken.type == VERIFY_EMAIL)
    )


async def send_account_email(address: str, mailer: Mailer) -> None:
    """Sends a new verification link, or "you already have an account" if it's verified.

    Does nothing if there's no account or it was emailed in the last minute. Runs after the
    reply, so neither the reply nor its timing shows which of these happened.
    """
    async with SessionLocal() as session:
        # One statement checks the limit and uses it up, so two requests can't both send.
        # It also locks the user's row until the commit.
        user = await session.scalar(
            update(User)
            .where(
                func.lower(User.email) == func.lower(address),
                or_(
                    User.last_email_sent_at.is_(None),
                    User.last_email_sent_at <= func.now() - EMAIL_GAP,
                ),
            )
            .values(last_email_sent_at=func.now())
            .returning(User)
        )
        if user is None:
            return
        if user.email_verified_at is not None:
            email = already_registered_email(user.email)
        else:
            token = secrets.token_urlsafe(32)
            await cancel_links(session, user.id)
            session.add(
                EmailToken(
                    user_id=user.id,
                    type=VERIFY_EMAIL,
                    token_hash=hash_token(token),
                    expires_at=func.now() + LINK_LIFETIME,
                )
            )
            email = verification_email(user.email, token)
        await session.commit()

    try:
        await mailer.send(email)
    except MailError as error:
        # The person can ask for another one with "Resend".
        logger.warning("Account email not sent: %s", type(error).__name__)


# Neither email includes the name from sign-up. Anyone can sign up with someone else's address,
# so a name could be used to send that person a message of their choice.


def verification_email(to: str, token: str) -> Email:
    # Browsers never send the part after # to a server, so the token stays out of access logs.
    return Email(
        to=to,
        subject="Verify your email for Office Talk",
        body=(
            "To finish signing up, open this link and enter the password you chose:\n\n"
            f"{APP_URL}/verify-email#token={token}\n\n"
            "The link works once and lasts 24 hours.\n\n"
            "If you didn't sign up for Office Talk, ignore this email.\n"
        ),
    )


def already_registered_email(to: str) -> Email:
    return Email(
        to=to,
        subject="You already have an Office Talk account",
        body=(
            "Someone tried to sign up for Office Talk with this email address, or asked for a\n"
            "new verification link. You already have an account, so you can just sign in:\n\n"
            f"{APP_URL}/login\n\n"
            "If this wasn't you, ignore this email. Nothing about your account has changed.\n"
        ),
    )
