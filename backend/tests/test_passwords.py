"""The breach service is faked here, so the tests never use the internet."""

import asyncio
import hashlib
import logging
from collections.abc import Callable

import httpx
import pytest

from app import passwords
from app.passwords import (
    PasswordError,
    check_new_password,
    hash_password,
    is_breached,
    verify_password,
)

pytestmark = pytest.mark.anyio

PASSWORD = "correct horse battery"
SHA1 = hashlib.sha1(PASSWORD.encode()).hexdigest().upper()
PREFIX, SUFFIX = SHA1[:5], SHA1[5:]


def fake_service(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def replies(body: str = "", status: int = 200) -> httpx.AsyncClient:
    return fake_service(lambda request: httpx.Response(status, text=body))


async def test_hash_is_argon2id_and_verifies() -> None:
    password_hash = await hash_password(PASSWORD)

    assert password_hash.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert await verify_password(password_hash, PASSWORD)
    assert not await verify_password(password_hash, PASSWORD + " ")


async def test_same_password_gets_a_different_hash_each_time() -> None:
    assert await hash_password(PASSWORD) != await hash_password(PASSWORD)


async def test_longest_password_fits_the_database_column() -> None:
    from app.models import User

    password_hash = await hash_password("é" * 128)

    assert len(password_hash) <= User.__table__.c.password_hash.type.length


async def test_accents_match_however_the_device_encodes_them() -> None:
    password_hash = await hash_password("caf\u00e9 au lait")

    assert await verify_password(password_hash, "cafe\u0301 au lait")


@pytest.mark.parametrize("password", ["a" * 8, "a" * 128, "é" * 128, " " * 8])
async def test_allowed_lengths(password: str) -> None:
    await check_new_password(password, replies())


@pytest.mark.parametrize(
    ("password", "message"), [("a" * 7, "at least 8"), ("a" * 129, "no more than 128")]
)
async def test_refused_lengths(password: str, message: str) -> None:
    with pytest.raises(PasswordError, match=message):
        await check_new_password(password, replies())


async def test_breached_password_is_refused() -> None:
    with pytest.raises(PasswordError, match="data breach"):
        await check_new_password(PASSWORD, replies(f"{'0' * 35}:4\r\n{SUFFIX}:12\r\n"))


@pytest.mark.parametrize("body", ["", f"{'0' * 35}:4", f"{SUFFIX}:0"])
async def test_other_hashes_and_padding_are_not_breaches(body: str) -> None:
    assert not await is_breached(PASSWORD, replies(body))


async def test_only_five_hash_characters_are_sent() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200)

    await is_breached(PASSWORD, fake_service(handler))

    [request] = requests
    assert str(request.url) == f"https://api.pwnedpasswords.com/range/{PREFIX}"
    assert request.headers["Add-Padding"] == "true"
    assert request.content == b""


def no_connection(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"Couldn't open {request.url}")


@pytest.mark.parametrize("client", [fake_service(no_connection), replies(status=503)])
async def test_service_down_allows_password_and_logs_it(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    await check_new_password(PASSWORD, client)

    assert "Breached-password check skipped" in caplog.text
    assert PASSWORD not in caplog.text
    assert PREFIX not in caplog.text


async def test_slow_service_is_given_up_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def never_answers(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(60)
        return httpx.Response(200)

    monkeypatch.setattr(passwords, "BREACH_TIMEOUT_SECONDS", 0.01)
    client = httpx.AsyncClient(transport=httpx.MockTransport(never_answers))

    assert not await is_breached(PASSWORD, client)
    assert "TimeoutError" in caplog.text
