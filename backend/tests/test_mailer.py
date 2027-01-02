"""These send real emails to Mailpit, the local mail catcher. Nothing leaves the machine."""

import os
import uuid

import httpx
import pytest

from app.mailer import Email, MailError, SmtpMailer, get_mailer

pytestmark = pytest.mark.anyio


def unique_address() -> str:
    return f"test-{uuid.uuid4().hex}@example.com"


def caught_emails(to: str) -> list[dict]:
    """Every email Mailpit has caught for this address, in full."""
    with httpx.Client(base_url=os.environ["MAILPIT_URL"]) as client:
        search = client.get("/api/v1/search", params={"query": f'to:"{to}"'}).raise_for_status()
        return [
            client.get(f"/api/v1/message/{found['ID']}").raise_for_status().json()
            for found in search.json()["messages"]
        ]


async def test_email_arrives_as_written() -> None:
    to = unique_address()

    await get_mailer().send(Email(to=to, subject="Café plan: £7", body="Hi Zoë,\n\nIt's £7.\n"))

    [email] = caught_emails(to)
    assert email["From"] == {"Name": "Office Talk", "Address": "no-reply@officetalk.test"}
    assert [person["Address"] for person in email["To"]] == [to]
    assert email["Subject"] == "Café plan: £7"
    assert email["Text"].replace("\r\n", "\n") == "Hi Zoë,\n\nIt's £7.\n"


async def test_line_break_in_subject_is_refused() -> None:
    to, victim = unique_address(), unique_address()

    with pytest.raises(ValueError):
        await get_mailer().send(Email(to=to, subject=f"Hi\r\nBcc: {victim}", body="Hi"))

    assert caught_emails(to) == []
    assert caught_emails(victim) == []


@pytest.mark.parametrize("separator", [", ", "\r\nBcc: "])
async def test_second_recipient_is_refused(separator: str) -> None:
    to, victim = unique_address(), unique_address()

    with pytest.raises(ValueError):
        await get_mailer().send(Email(to=f"{to}{separator}{victim}", subject="Hi", body="Hi"))

    assert caught_emails(to) == []
    assert caught_emails(victim) == []


async def test_unreachable_server_raises_mail_error() -> None:
    # Nothing listens on port 1.
    mailer = SmtpMailer(host="127.0.0.1", port=1, sender="no-reply@officetalk.test")

    with pytest.raises(MailError, match="127.0.0.1:1"):
        await mailer.send(Email(to="fred@example.com", subject="Hi", body="Hi"))
