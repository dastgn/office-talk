"""Uses the real test database. The breach service is faked, so nothing uses the internet."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from email.headerregistry import Address

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import auth
from app.main import app
from app.models import TermsAcceptance, User
from app.passwords import verify_password

pytestmark = pytest.mark.anyio

PASSWORD = "correct horse battery"
DETAILS = {
    "email": "fred@example.com",
    "name": "Fred",
    "password": PASSWORD,
    "date_of_birth": "2000-01-31",
    "country": "GB",
    "accept_terms": True,
}
# 17 all year round: old enough in the UK but not in the US.
SEVENTEEN = date(datetime.now(UTC).year - 17, 1, 1).isoformat()


@pytest.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    def no_breaches(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200)

    async def fake_breach_client() -> AsyncIterator[httpx.AsyncClient]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(no_breaches)) as fake:
            yield fake

    app.dependency_overrides[auth.get_http_client] = fake_breach_client
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


async def count(session: AsyncSession, table: type) -> int:
    return await session.scalar(select(func.count()).select_from(table))


async def test_saves_user_and_terms_acceptance(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    details = DETAILS | {"email": " Fred@Example.com ", "name": " Zoë O'Neil "}
    response = await client.post("/auth/sign-up", json=details)

    assert response.status_code == 202
    assert response.json() == {"status": "check_your_email"}
    user = (await session.scalars(select(User))).one()
    assert (user.email, user.name) == ("Fred@Example.com", "Zoë O'Neil")
    assert (user.date_of_birth, user.country) == (date(2000, 1, 31), "GB")
    assert user.email_verified_at is None
    assert await verify_password(user.password_hash, PASSWORD)
    acceptance = (await session.scalars(select(TermsAcceptance))).one()
    assert (acceptance.user_id, acceptance.terms_version) == (user.id, "draft-1")
    assert abs((datetime.now(UTC) - acceptance.accepted_at).total_seconds()) < 60


async def test_registered_email_gets_the_same_reply_and_changes_nothing(
    client: httpx.AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    hashed: list[str] = []

    async def counting_hash(password: str) -> str:
        hashed.append(password)
        return f"hash {len(hashed)}"

    monkeypatch.setattr(auth, "hash_password", counting_hash)
    again = {"email": "FRED@example.com", "name": "Someone else", "password": "another password"}

    first = await client.post("/auth/sign-up", json=DETAILS)
    second = await client.post("/auth/sign-up", json=DETAILS | again)

    assert (second.status_code, second.content) == (first.status_code, first.content)
    assert second.headers == first.headers
    # The slow step runs both times, so the response time doesn't give it away.
    assert hashed == [PASSWORD, "another password"]
    user = (await session.scalars(select(User))).one()
    assert (user.email, user.name, user.password_hash) == ("fred@example.com", "Fred", "hash 1")
    assert await count(session, TermsAcceptance) == 1


async def test_same_email_at_the_same_moment_creates_one_account(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    replies = await asyncio.gather(*(client.post("/auth/sign-up", json=DETAILS) for _ in range(5)))

    assert {reply.status_code for reply in replies} == {202}
    assert await count(session, User) == 1
    assert await count(session, TermsAcceptance) == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("email", "fred"),
        ("email", "fred@localhost"),
        ("email", "a@example.com, b@example.com"),
        ("email", "a@example.com\r\nBcc: b@example.com"),
        ("email", "a..b@example.com"),
        ("email", "a" * 243 + "@example.com"),  # 255 characters
        ("name", "   "),
        ("name", "a" * 101),
        ("name", "Fred\x00"),
        ("password", "1234567"),
        ("password", "secret\ud800"),  # Half a character, which can't be stored or sent back
        ("date_of_birth", "31/01/2000"),
        ("date_of_birth", "2999-01-01"),
        ("country", "UK"),
        ("accept_terms", False),
    ],
)
async def test_bad_details_are_refused(
    client: httpx.AsyncClient, session: AsyncSession, field: str, value: object
) -> None:
    # json.dumps, because httpx's json= can't send the half character.
    body = json.dumps(DETAILS | {field: value})
    response = await client.post(
        "/auth/sign-up", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert [error["loc"] for error in response.json()["detail"]] == [["body", field]]
    assert await count(session, User) == 0


async def test_age_limit_depends_on_country(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    details = DETAILS | {"date_of_birth": SEVENTEEN}

    refused = await client.post("/auth/sign-up", json=details | {"country": "US"})
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["msg"] == "You must be at least 18 to sign up."
    assert await count(session, User) == 0

    allowed = await client.post("/auth/sign-up", json=details)
    assert allowed.status_code == 202


async def test_errors_never_repeat_the_password(client: httpx.AsyncClient) -> None:
    # With a field missing, FastAPI's default error would send back everything else.
    details = {key: value for key, value in DETAILS.items() if key != "name"}
    response = await client.post("/auth/sign-up", json=details)

    assert response.status_code == 422
    assert PASSWORD not in response.text


@pytest.mark.parametrize("email", ["o'neil+work@mail.example.co.uk", "a" * 64 + "@example.com"])
async def test_accepted_emails_can_be_mailed(client: httpx.AsyncClient, email: str) -> None:
    response = await client.post("/auth/sign-up", json=DETAILS | {"email": email})

    assert response.status_code == 202
    assert Address(addr_spec=email).addr_spec == email
