"""Uses the real test database. Emails go to the `outbox` list instead of being sent."""

import asyncio
import hashlib
import logging
import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.mailer import Email, Mailer, MailError, get_mailer
from app.main import app
from app.models import EmailToken, TermsAcceptance, User
from app.passwords import verify_password
from tests.test_sign_up import DETAILS, PASSWORD

pytestmark = pytest.mark.anyio

EMAIL = DETAILS["email"]


async def sign_up(client: httpx.AsyncClient, **changes: str) -> httpx.Response:
    response = await client.post("/auth/sign-up", json=DETAILS | changes)
    assert response.status_code == 202
    return response


async def resend(client: httpx.AsyncClient, email: str = EMAIL) -> httpx.Response:
    return await client.post("/auth/resend-verification", json={"email": email})


def token_in(email: Email) -> str:
    return re.search(r"http://localhost:8080/verify-email#token=(\S+)", email.body)[1]


def hash_in(email: Email) -> str:
    return hashlib.sha256(token_in(email).encode()).hexdigest()


async def saved_hashes(session: AsyncSession) -> list[str]:
    """A link whose hash isn't here is cancelled: nothing is left to check it against."""
    return list(await session.scalars(select(EmailToken.token_hash)))


async def a_minute_passes(session: AsyncSession) -> None:
    earlier = User.last_email_sent_at - timedelta(minutes=1)
    await session.execute(update(User).values(last_email_sent_at=earlier))
    await session.commit()


async def test_sign_up_emails_a_24_hour_link_and_saves_only_its_hash(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[Email]
) -> None:
    await sign_up(client, name="Visit evil.example")

    [email] = outbox
    assert email.to == EMAIL
    # A stranger could put any message in the name.
    assert "evil" not in email.subject + email.body
    link = (await session.execute(select(EmailToken.__table__))).one()
    assert link.token_hash == hash_in(email)
    assert link.type == "verify_email"
    user = (await session.execute(select(User.__table__))).one()
    assert token_in(email) not in f"{link} {user}"
    lifetime = link.expires_at - datetime.now(UTC)
    assert timedelta(hours=23, minutes=59) < lifetime <= timedelta(hours=24)


async def test_newer_sign_up_replaces_the_details_and_cancels_the_old_link(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[Email]
) -> None:
    await sign_up(client, name="Stranger", password="strangers password")
    await a_minute_passes(session)
    await sign_up(client, email="Fred@example.com", country="FR")

    old, new = outbox
    assert hash_in(old) != hash_in(new)
    assert await saved_hashes(session) == [hash_in(new)]
    user = (await session.scalars(select(User))).one()
    assert (user.email, user.name, user.country) == ("Fred@example.com", "Fred", "FR")
    assert await verify_password(user.password_hash, PASSWORD)
    assert len((await session.scalars(select(TermsAcceptance))).all()) == 1


async def test_resend_cancels_the_old_link(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[Email]
) -> None:
    await sign_up(client)
    await a_minute_passes(session)
    await resend(client, "FRED@example.com")

    old, new = outbox
    assert new.to == EMAIL
    assert hash_in(old) != hash_in(new)
    assert await saved_hashes(session) == [hash_in(new)]


async def test_one_email_a_minute_from_sign_up_and_resend(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[Email]
) -> None:
    await sign_up(client)
    await resend(client)
    # The limit stops the email, not the cancelling.
    assert await saved_hashes(session) == [hash_in(outbox[0])]
    await sign_up(client)
    assert await saved_hashes(session) == []
    assert len(outbox) == 1

    # The limit is per account.
    await sign_up(client, email="zoe@example.com")
    assert [email.to for email in outbox] == [EMAIL, "zoe@example.com"]

    await a_minute_passes(session)
    await asyncio.gather(*(resend(client) for _ in range(5)))
    assert [email.to for email in outbox[2:]] == [EMAIL]


async def test_replies_never_show_if_there_is_an_account(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[Email]
) -> None:
    replies = [await resend(client)]  # Unknown
    assert outbox == []
    replies += [await sign_up(client), await sign_up(client), await resend(client)]  # Unverified
    await session.execute(update(User).values(email_verified_at=func.now()))
    await session.commit()
    await a_minute_passes(session)
    replies += [await resend(client), await sign_up(client)]  # Verified

    assert outbox[-1].subject == "You already have an Office Talk account"
    assert "#token=" not in outbox[-1].body
    for reply in replies:
        assert (reply.status_code, reply.json()) == (202, {"status": "check_your_email"})
        assert reply.headers == replies[0].headers


async def test_email_goes_after_the_reply_and_logs_hold_no_secrets(
    session: AsyncSession, client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    events: list[str] = []
    sent: list[Email] = []

    class BrokenMailer(Mailer):
        async def send(self, email: Email) -> None:
            events.append("email")
            sent.append(email)
            raise MailError(f"Couldn't send to {email.to}")

    async def watched_app(scope, receive, send) -> None:
        async def watched_send(message) -> None:
            events.append(message["type"])
            await send(message)

        await app(scope, receive, watched_send)

    app.dependency_overrides[get_mailer] = BrokenMailer
    transport = httpx.ASGITransport(app=watched_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as watched:
        await sign_up(watched)
        await a_minute_passes(session)
        await resend(watched)

    reply_then_email = ["http.response.start", "http.response.body", "email"]
    assert events == reply_then_email * 2
    assert caplog.text.count("Account email not sent: MailError") == 2
    for secret in (token_in(sent[0]), token_in(sent[1]), PASSWORD, EMAIL):
        assert secret not in caplog.text
